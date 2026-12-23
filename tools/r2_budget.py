#!/usr/bin/env python3
"""Spend limits for the S3-API archive (Cloudflare R2; also AWS). ADR-0017, infra/r2/BUDGET.md.

A runaway mitigation for runs of this tool: per-run limits plus the cumulative use recorded in the
ledger. It is not an account-wide spending cap and does not bound requests made outside this tool;
some of this tool's own requests are not recorded either (infra/r2/BUDGET.md section 5). R2 has no
hard spending cap; a Cloudflare budget alert only sends an email. This client checks requests before
sending them and counts GET body bytes as they are read (with at most one boundary-probe byte):

  policy     infra/r2/budget_policy.json   global caps (per UTC month; stored bytes for all time),
                                           admission limits, local gate
  job        infra/r2/jobs/<job>.json      what one job may touch (buckets, operations, the exact
                                           keys and their SHA-256), its caps, per-run profiles
  ledger     s3://<ledger>/ledger/v1/<seq>.json      write-once, hash-chained reservations and
                                                     settlements; genesis hash pinned in the policy
  admission  s3://<ledger>/admission/v1/<YYYY-MM>/<job>/<run>.json
                                                     one per run, written before any read
  closed     s3://<ledger>/closed/v1/<YYYY-MM>/<job | _global>.json
                                                     admissions for the month used up
  checkpoint s3://<ledger>/checkpoint/v1/<predecessor>.next.json
                                                     write-once summary of ledger records 1..seq
                                                     (infra/r2/checkpoint/DESIGN.md); a run reads the
                                                     newest checkpoint plus the records after it

Run control, in this order (each step before any later request):
  1. local gate (no network): one run at a time on this machine, a runs-per-hour limit, and a
     remembered closure. Refused runs send nothing.
  2. closure check: two HEADs. Closed -> stop. These two are the only requests a blocked run sends.
  3. admission: a conditional PUT of a unique record, with a confirming GET on conflict. Until
     reservation the meter enforces the policy's admission limits, so the record bounds the spend
     before reserving (listing and reading the ledger, the reservation write, retries). An admission
     whose run never settles counts against the caps at those limits, so a refused run that is
     repeated is paid for every time. The last allowed admission for the job (or in total) writes
     and remembers closure before reading the ledger, whether or not its reservation succeeds.
  4. reservation: the run's whole per-run profile, only if it fits under the caps after leaving
     room for every admission still allowed this month. Then archive requests may start.
  5. settlement: what the run measured since step 3 plus the worst case of the settlement PUT
     and a confirming GET on conflict (attempts, bytes, retries, timeouts), never more than reserved. A run
     that never settles keeps its admission and its whole reservation.

Ledger size: records are never deleted, so a run reads the newest checkpoint plus the records after it
(`checkpoint` writes one, `audit` recomputes all of them from the raw records, `lock-rules` checks the
bucket lock proposal offline; infra/r2/checkpoint/DESIGN.md). Ordinary runs need two slots after
the newest checkpoint for their reservation and settlement within per_request.max_ledger_records. The
checkpoint command and archive preflight may read past the cap for recovery. Preflight rotates
above 80 records and requires a settled checkpoint before archive work. Recovery must persist the
checkpoint under admission limits before appending its reservation. Failed checkpoint writes leave
only an admission, so retries cannot grow the backlog. Every session keeps the append cap. Audits
keep both cap checks so repeated audits cannot consume the admission headroom needed for recovery
(infra/r2/checkpoint/DESIGN.md).

Every request goes through Meter (botocore event hooks): only Get/Head/Put/ListObjectsV2, only the
job's buckets and the ledger prefixes, only pinned keys and pinned bytes, Standard storage only;
every HTTP attempt (retries included) is charged as Class A or B, with request bytes, response
bytes, retries and wall time.
"""
import datetime as dt
import hashlib
import json
import os
import re
import signal
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER_PREFIX = "ledger/v1/"
ADMISSION_PREFIX = "admission/v1/"
CLOSED_PREFIX = "closed/v1/"
CHECKPOINT_PREFIX = "checkpoint/v1/"
CONTROL_PREFIXES = (LEDGER_PREFIX, ADMISSION_PREFIX, CLOSED_PREFIX, CHECKPOINT_PREFIX)
DIMENSIONS = ("put_bytes", "get_bytes", "class_a", "class_b", "retries", "seconds")
CLASS_A = {"PutObject", "ListObjectsV2"}
CLASS_B = {"GetObject", "HeadObject"}
ALLOWED_OPS = CLASS_A | CLASS_B
MONTHLY = ("get_bytes", "class_a", "class_b", "retries", "seconds")  # put_bytes is all-time (storage)
RECORD_BYTES = 4096  # upper bound for one ledger, admission or closure record
CHECKPOINT_BYTES = 8192  # per-object bound; the admission meter also charges the checkpoint PUT
OPEN_GRACE_S = 86400  # an unsettled reservation older than this is a dead run; a checkpoint folds it in full
LEDGER_BLOCK = 1000  # ledger keys are listed by block of 1000 sequence numbers once a checkpoint exists
CHECKPOINT_FORMAT = "onjeon-budget-checkpoint-v1"
ROTATE_AFTER = 80  # verified records since the last checkpoint, before a budgeted archive workload
PAST = "1970-01-01T00:00:00Z"  # stands for "a month before the checkpoint's month": only all-time sums count
CONNECT_TIMEOUT, READ_TIMEOUT = 10, 120  # also used by source_archive.S3Store


class BudgetError(SystemExit):
    """Stops the run. Exit code 4: limit reached, run refused, or ledger not verifiable."""

    def __init__(self, msg):
        super().__init__(f"budget: {msg}")
        self.code = 4


class HistoryScanAdvanced(Exception):
    """History was indexed or a checkpoint cursor saved. Resume with a fresh admission."""


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def month_of(ts):
    return ts[:7]  # "YYYY-MM" from an ISO timestamp


def stamp():
    return now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")


def load_policy(path=ROOT / "infra/r2/budget_policy.json"):
    p = Path(path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    for k in ("ledger_bucket", "caps", "per_request", "admission", "local_gate"):
        if k not in doc:
            raise BudgetError(f"policy {p} lacks {k}")
    for part in ("caps", "admission"):
        src = doc[part] if part == "caps" else doc["admission"]["limits"]
        for d in DIMENSIONS:
            if not isinstance(src.get(d), int) or src[d] < 0:
                raise BudgetError(f"policy {part} {d} must be a non-negative integer")
    doc["_sha256"] = sha256_file(p)
    doc["_accepted_sha256"] = {doc["_sha256"], *doc.get("previous_policy_sha256", [])}
    return doc


def settlement_worst_case(policy, *, reconciliation=True):
    """Requests after the snapshot: PUT and, on an ambiguous conflict, a confirming GET.

    The ordinary profile minimum excludes this optional GET. If reconciliation cannot fit
    the remaining request/byte/retry allowance, settlement fails closed like any other read.
    """
    n = policy["per_request"]["max_attempts"]
    reads = int(reconciliation)
    return {"put_bytes": n * RECORD_BYTES, "get_bytes": reads * RECORD_BYTES,
            "class_a": n, "class_b": reads * n,
            "retries": (1 + reads) * (n - 1),
            "seconds": (1 + reads) * n * (CONNECT_TIMEOUT + READ_TIMEOUT)}


def profile_minimum(policy):
    """Ordinary path minimum: admission, tail read and worst-case PUT; no conflict confirmation."""
    adm = policy["admission"]["limits"]
    settle = settlement_worst_case(policy, reconciliation=False)
    n = policy["per_request"]["max_attempts"]
    tail = {"put_bytes": 0, "get_bytes": n * RECORD_BYTES, "class_a": n, "class_b": n, "retries": 2 * (n - 1),
            "seconds": 0}
    return {d: adm[d] + tail[d] + settle[d] for d in DIMENSIONS}


def rotation_threshold(policy):
    limit = policy["per_request"]["max_ledger_records"]
    if limit < 4:
        raise BudgetError("preflight needs room for a checkpoint run and a workload run (four ledger slots)")
    return min(ROTATE_AFTER, limit - 2)


def load_job(spec, policy=None):
    """spec = path[#profile]; the profile picks the per-run reservation (default: verify)."""
    path, _, profile = str(spec).partition("#")
    profile = profile or "verify"
    p = Path(path)
    job = json.loads(p.read_text(encoding="utf-8"))
    for k in ("job_id", "buckets", "job_caps", "run_profiles", "admissions_per_month"):
        if k not in job:
            raise BudgetError(f"job {p} lacks {k}")
    if profile not in job["run_profiles"]:
        raise BudgetError(f"job {p} has no run profile {profile!r} (has {sorted(job['run_profiles'])})")
    job["per_run"] = job["run_profiles"][profile]
    job["_profile"] = profile
    for d in DIMENSIONS:
        for part in ("job_caps", "per_run"):
            if not isinstance(job[part].get(d), int) or job[part][d] < 0:
                raise BudgetError(f"job {part}.{d} must be a non-negative integer")
        if job["per_run"][d] > job["job_caps"][d]:
            raise BudgetError(f"job per_run.{d} exceeds job_caps.{d}")
    if policy is not None:  # a profile that cannot pay for its own control records would lose them
        need = profile_minimum(policy)
        short = [d for d in DIMENSIONS if job["per_run"][d] < need[d]]
        if short:
            raise BudgetError(f"run profile {profile!r} cannot pay for admission, reservation and settlement: "
                              + ", ".join(f"{d} {job['per_run'][d]} < {need[d]}" for d in short))
    allowed = {}
    for bucket, bspec in job["buckets"].items():
        listing = json.loads((ROOT / bspec["listing"]).read_text(encoding="utf-8"))
        if listing.get("listing_rule") != "key-sha256-v1":
            raise BudgetError(f"{bspec['listing']}: unknown listing rule")
        if bspec.get("listing_sha256") != sha256_file(ROOT / bspec["listing"]):
            raise BudgetError(f"{bspec['listing']}: listing changed since the job was pinned")
        allowed[bucket] = listing["objects"]
    job["_allowed"] = allowed
    job["_sha256"] = sha256_file(p)
    return job


def request_size(request):
    """Bytes this HTTP attempt sends. botocore may wrap the body in a stream, so the declared
    Content-Length is authoritative; an unknown size is refused rather than counted as zero."""
    length = (request.headers or {}).get("Content-Length")
    if length is not None:
        return int(length)
    if isinstance(request.body, (bytes, bytearray)):
        return len(request.body)
    if request.body is None:
        return 0
    raise BudgetError("upload size unknown (no Content-Length); refusing to send")


class Meter:
    """Counts and limits every S3 API request of one run, from its first request to its last."""

    def __init__(self, policy, job, limits, deadline_s):
        self.policy, self.job = policy, job
        self.limits = dict(limits)
        self.used = {d: 0 for d in DIMENSIONS}
        self.start = time.monotonic()
        self.deadline_s = deadline_s
        self.calls = 0
        self.attempts_in_call = 0
        self.current_op = None
        self.max_object = policy["per_request"]["max_object_bytes"]
        self.archive_allowed = True

    def _charge(self, dim, n):
        if self.used[dim] + n > self.limits[dim]:
            raise BudgetError(f"{dim} would reach {self.used[dim] + n} > limit {self.limits[dim]} "
                              f"(job {self.job['job_id']}); stopped before the request")
        self.used[dim] += n

    def _check_time(self):
        elapsed = int(time.monotonic() - self.start)
        if self.deadline_s is not None and elapsed > self.deadline_s:
            raise BudgetError(f"run time {elapsed}s exceeds limit {self.deadline_s}s")
        self.used["seconds"] = elapsed

    def charge_get_bytes(self, n):
        # These bytes have already been read, so retain them even when they cross the limit.
        self.used["get_bytes"] += int(n)
        if self.used["get_bytes"] > self.limits["get_bytes"]:
            raise BudgetError(f"get_bytes read {self.used['get_bytes']} > limit {self.limits['get_bytes']} "
                              f"(job {self.job['job_id']}); stopped reading the response")

    def check_call(self, op, params, role):
        self._check_time()
        if op not in ALLOWED_OPS:
            raise BudgetError(f"operation {op} is not allowed")
        bucket = params.get("Bucket")
        if role == "ledger":
            if bucket != self.policy["ledger_bucket"]:
                raise BudgetError(f"ledger client used for bucket {bucket}")
            key = params.get("Key", params.get("Prefix", ""))
            if not key.startswith(CONTROL_PREFIXES):
                raise BudgetError(f"ledger access outside {CONTROL_PREFIXES}: {op} {key}")
            if op == "HeadObject" and not key.startswith(CLOSED_PREFIX):
                raise BudgetError(f"ledger HEAD outside {CLOSED_PREFIX}: {key}")
        else:
            if not self.archive_allowed:
                raise BudgetError("archive request before a reservation")
            allowed = self.job["_allowed"].get(bucket)
            if allowed is None:
                raise BudgetError(f"bucket {bucket} is not in job {self.job['job_id']}")
            if op in ("GetObject", "HeadObject", "PutObject"):
                key = params.get("Key")
                if key not in allowed:
                    raise BudgetError(f"key {key} is not in the pinned listing of job {self.job['job_id']}")
                if op == "PutObject":
                    body = params.get("Body", b"")
                    if not isinstance(body, (bytes, bytearray)):
                        raise BudgetError("PutObject body must be bytes (no streaming uploads)")
                    if hashlib.sha256(body).hexdigest() != allowed[key]:
                        raise BudgetError(f"{key}: bytes differ from the pinned SHA-256")
        if op == "PutObject":
            if params.get("StorageClass") not in (None, "STANDARD"):
                raise BudgetError(f"storage class {params.get('StorageClass')} is not allowed")
            if len(params.get("Body", b"")) > self.max_object:
                raise BudgetError(f"object larger than {self.max_object} bytes")
        self.current_op = op
        self.calls += 1
        self.attempts_in_call = 0

    def on_send(self, request):
        """Every HTTP attempt, including botocore retries, is a billable request."""
        self._check_time()
        op = self.current_op
        if op is None:
            raise BudgetError("request without a checked operation")
        self.attempts_in_call += 1
        if self.attempts_in_call > 1:
            self._charge("retries", 1)
        self._charge("class_a" if op in CLASS_A else "class_b", 1)
        if op == "PutObject":
            self._charge("put_bytes", request_size(request))

    def attach(self, client, role):
        events = client.meta.events

        def provide(params, model, **kw):
            self.check_call(model.name, params, role)

        # A caller may inject the same client into consecutive admissions.
        for event, handler in (("provide-client-params.s3.*", provide),
                               ("before-send.s3.*", lambda request, **kw: self.on_send(request))):
            hook = f"onjeon-meter-{role}-{event}"
            events.unregister(event, unique_id=hook)
            events.register(event, handler, unique_id=hook)

    def snapshot(self):
        self._check_time()
        return dict(self.used)


class LocalGate:
    """Run control on this machine, before any network request: one run at a time, at most
    max_runs_per_hour starts, and a remembered closure (month, job) once a run has seen one."""

    def __init__(self, policy, job_id, gate_dir=None):
        self.max_per_hour = policy["local_gate"]["max_runs_per_hour"]
        self.job_id = job_id
        d = Path(gate_dir or os.environ.get("ONJEON_GATE_DIR") or Path.home() / ".cache/onjeon")
        d.mkdir(parents=True, exist_ok=True)
        self.state_path = d / "r2_gate.json"
        self.lock_path = d / "r2_gate.lock"
        self._lock = None

    def _state(self):
        if not self.state_path.exists():
            return {"starts": [], "closed": []}
        try:
            s = json.loads(self.state_path.read_text(encoding="utf-8"))
            assert isinstance(s["starts"], list) and isinstance(s["closed"], list)
            return s
        except Exception:
            raise BudgetError(f"local gate state {self.state_path} unreadable; not running")

    def _write(self, s):
        tmp = self.state_path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(s), encoding="utf-8")
        tmp.replace(self.state_path)

    def enter(self):
        import fcntl
        self._lock = open(self.lock_path, "a+")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lock.close()
            self._lock = None
            raise BudgetError("another budgeted run is in progress on this machine")
        try:
            s = self._state()
            month = now_utc().strftime("%Y-%m")
            if f"{month}/{self.job_id}" in s["closed"] or f"{month}/_global" in s["closed"]:
                raise BudgetError(f"admissions for {month} are closed (remembered on this machine); nothing was sent")
            now = time.time()
            s["starts"] = [t for t in s["starts"] if now - t < 3600]
            if len(s["starts"]) >= self.max_per_hour:
                raise BudgetError(f"{self.max_per_hour} budgeted runs started on this machine in the last hour; "
                                  "nothing was sent")
            s["starts"].append(now)
            self._write(s)
        except BaseException:
            self.leave()
            raise

    def remember_closed(self, scope):
        s = self._state()
        tag = f"{now_utc().strftime('%Y-%m')}/{scope}"
        if tag not in s["closed"]:
            s["closed"].append(tag)
            self._write(s)

    def leave(self):
        if self._lock is not None:
            import fcntl
            fcntl.flock(self._lock, fcntl.LOCK_UN)
            self._lock.close()
            self._lock = None


LEDGER_KEY = re.compile(r"^ledger/v1/(\d{10})\.json$")
CHECKPOINT_KEY = re.compile(r"^checkpoint/v1/([0-9]{10})(\.next)?\.json$")


class Ledger:
    """Write-once control records in the ledger bucket (S3Store or LocalStore). With a checkpoint
    (CHECKPOINT_PREFIX) a run reads the newest checkpoint plus the records after it; self.base is that
    checkpoint (None before the first one) and self.base_seq the last record it covers.
    over_limit_ok permits a checkpoint or archive preflight to read a backlog at the cap. The meter
    still bounds every request and recovery must write its checkpoint before reserving. Every ledger
    keeps the append cap, so failed recovery attempts cannot grow an uncheckpointed backlog."""

    def __init__(self, st, policy, over_limit_ok=False):
        self.st, self.policy = st, policy
        self.base, self.base_seq, self.base_sha, self.genesis_sha = None, 0, None, None
        self.base_key = None
        self.hashes = {}  # seq -> SHA-256 of every record read (audit compares checkpoints with these)
        self.last_at = None  # timestamp of the last record seen by read() or tail()
        self.over_limit_ok = over_limit_ok
        self.checkpoint_result = None
        self.admission_cache = None
        self.checkpoint_cache = None

    def _list(self, prefix):
        try:
            return self.st.list(prefix)
        except BudgetError:
            raise
        except Exception as e:  # cannot see the records -> cannot know what is left
            raise BudgetError(f"ledger list failed ({type(e).__name__}); not running")

    def _get(self, key, what):
        try:
            return self.st.get(key)
        except BudgetError:
            raise
        except Exception as e:
            raise BudgetError(f"{what} {key} unreadable ({type(e).__name__})")

    def _put_record(self, key, body, what):
        """A committed PUT can return 412 on retry if its original response was lost."""
        import source_archive as sa
        try:
            self.st.put_new(key, body, "application/json")
        except sa.Exists:
            if self._get(key, what) != body:
                raise

    def successor_key(self):
        # Every writer extending this base must contend for the same key, even at different tails.
        return f"{CHECKPOINT_PREFIX}{self.base_seq:010d}.next.json"

    def _checkpoint_pages(self, after=None):
        import source_archive as sa
        try:
            if isinstance(self.st, sa.S3Store):
                pages = self.st.list_pages(CHECKPOINT_PREFIX, start_after=after)
            else:
                keys = sorted(self._list(CHECKPOINT_PREFIX))
                pages = [(keys if after is None else [key for key in keys if key > after], False)]
            for keys, more in pages:
                for key in keys:
                    if not CHECKPOINT_KEY.fullmatch(key):
                        raise BudgetError(f"foreign key in checkpoints: {key}")
                yield keys, more
        except Exception as e:
            raise BudgetError(f"ledger list failed ({type(e).__name__}); not running") from None

    def checkpoints(self):
        return [key for page, _ in self._checkpoint_pages() for key in page]

    def load_checkpoint(self, key):
        import source_archive as sa
        raw = self._get(key, "checkpoint")
        try:
            cp = json.loads(raw)
        except ValueError:
            raise BudgetError(f"checkpoint {key} is not JSON")
        check_checkpoint(cp, key, self.policy)
        self.base, self.base_seq, self.base_sha, self.genesis_sha = cp, cp["seq"], sa.sha256_bytes(raw), cp["genesis_sha256"]
        self.base_key = key
        if self.checkpoint_cache is not None:
            try:
                tmp = self.checkpoint_cache.with_suffix(".tmp")
                tmp.write_text(key, encoding="ascii")
                tmp.replace(self.checkpoint_cache)
            except OSError as e:
                raise BudgetError(f"checkpoint cursor unavailable ({type(e).__name__}); not running") from None
        return cp

    def load_base(self, *, for_reservation=False):
        """Find the newest checkpoint using the last known key as a LIST lower bound."""
        after = self.base_key
        if after is None and self.checkpoint_cache is not None:
            try:
                after = self.checkpoint_cache.read_text(encoding="ascii")
            except FileNotFoundError:
                pass
            except (OSError, UnicodeError) as e:
                raise BudgetError(f"checkpoint cursor unavailable ({type(e).__name__}); not running") from None
            if after is not None and not CHECKPOINT_KEY.fullmatch(after):
                raise BudgetError("invalid local checkpoint cursor; not running")
        latest = after
        for keys, more in self._checkpoint_pages(after):
            if keys:
                latest = keys[-1]
            if more and for_reservation and self.checkpoint_cache is not None:
                meter = self.st.meter
                # Leave Class A room for the ledger tail LIST, checkpoint PUT and reservation PUT.
                if meter.used["class_a"] >= meter.limits["class_a"] - 3:
                    if latest == after:
                        raise BudgetError("checkpoint listing did not advance; not running")
                    self.load_checkpoint(latest)
                    raise HistoryScanAdvanced("advanced_checkpoint_cursor")
        return self.load_checkpoint(latest) if latest is not None else None

    def checkpoint_advanced(self):
        """One LIST detects any checkpoint published above this reservation's verified base."""
        keys, more = next(self._checkpoint_pages(self.base_key))
        return bool(keys or more)

    def _list_block(self, block):
        import source_archive as sa
        prefix = f"{LEDGER_PREFIX}{block:07d}"
        if isinstance(self.st, sa.LocalStore):  # LocalStore lists directories, not key prefixes
            return [k for k in self._list(LEDGER_PREFIX) if k.startswith(prefix)]
        return self._list(prefix)

    def _segment_keys(self, limit=None):
        """Keys after the checkpoint. S3 can start after its exact key across block boundaries.
        Other stores use 1000-sequence blocks. limit stops after enough keys to reject a full tail."""
        if not self.base:
            return sorted(self._list(LEDGER_PREFIX))
        import source_archive as sa
        if isinstance(self.st, sa.S3Store):
            after = f"{LEDGER_PREFIX}{self.base_seq:010d}.json"
            found = []
            try:
                for page, _ in self.st.list_pages(LEDGER_PREFIX, start_after=after):
                    found.extend(page)
                    if limit is not None and len(found) > limit:
                        break
            except BudgetError:
                raise
            except Exception as e:
                raise BudgetError(f"ledger list failed ({type(e).__name__}); not running")
            return found
        found, block = [], (self.base_seq + 1) // LEDGER_BLOCK
        while True:
            last = None
            for k in self._list_block(block):
                m = LEDGER_KEY.match(k)
                if not m:
                    raise BudgetError(f"ledger gap or foreign key at {k}")
                seq = int(m.group(1))
                if seq > self.base_seq:
                    found.append(k)
                last = seq if last is None else max(last, seq)
            found.sort()
            # A block holds seqs block*1000..block*1000+999; only when the block just listed reached its
            # last slot can a later block hold more records. An empty or short block is the tail.
            full = last is not None and last % LEDGER_BLOCK == LEDGER_BLOCK - 1
            if not full or (limit is not None and len(found) > limit):
                return found
            block += 1

    @staticmethod
    def _decode_record(raw, key):
        try:
            rec = json.loads(raw)
        except ValueError:
            raise BudgetError(f"ledger record {key} unreadable (not JSON)")
        if not isinstance(rec, dict):
            raise BudgetError(f"ledger record {key} unreadable (not a JSON object)")
        return rec

    def _covered_tail(self):
        """Verify and return the record covered by a checkpoint with no later records."""
        import source_archive as sa
        key = f"{LEDGER_PREFIX}{self.base_seq:010d}.json"
        raw = self._get(key, "ledger record")
        if sa.sha256_bytes(raw) != self.base["tail_sha256"]:
            raise BudgetError("the checkpoint's last ledger record is missing or was replaced; not running")
        return self._decode_record(raw, key)

    def check_clock(self, at):
        for label, floor in (("last ledger record", self.last_at),
                             ("checkpoint", self.base and self.base["at"])):
            if floor is None:
                continue
            try:
                earlier = _age_seconds(at, floor) < 0
            except (TypeError, ValueError):
                raise BudgetError(f"{label} has an invalid timestamp; not writing")
            if earlier:
                raise BudgetError(f"clock {at} is earlier than the {label} at {floor}; not writing")

    def read(self, known=None, full=False, *, for_reservation=False):
        """All sequence records after the checkpoint (all of them with full=True, which ignores
        checkpoints and the record limit: audit only), verified. With known=(records, prev) only newer
        records are fetched. A recovery session (over_limit_ok) also ignores the record limit: it reads
        the backlog it exists to shrink, and the meter still bounds every request it makes.
        for_reservation requires room for both writes on ordinary ledgers."""
        import source_archive as sa
        if full:
            self.base, self.base_seq, self.base_sha, self.base_key, self.hashes = None, 0, None, None, {}
        elif known is None:
            self.load_base(for_reservation=for_reservation)
        limit = self.policy["per_request"]["max_ledger_records"]
        first = self.base_seq + 1
        records, prev = (list(known[0]), known[1]) if known else ([], self.base and self.base["tail_sha256"])
        keys = self._verified_keys(first, limit, full, for_reservation, len(records))
        for i, key in enumerate(keys[len(records):], first + len(records)):
            raw = self._get(key, "ledger record")
            rec = self._decode_record(raw, key)
            if rec.get("seq") != i or rec.get("prev_sha256") != prev:
                raise BudgetError(f"ledger chain broken at {key}")
            if rec.get("policy_sha256") not in self.policy["_accepted_sha256"]:
                raise BudgetError(f"ledger record {key} was written under an unknown policy")
            if i == 1:
                self.genesis_sha = sa.sha256_bytes(raw)
                if self.policy.get("ledger_genesis_sha256") not in (None, self.genesis_sha):
                    raise BudgetError("ledger does not start with the genesis record pinned in the policy; not running")
            prev = sa.sha256_bytes(raw)
            self.hashes[i] = prev
            records.append(rec)
        if self.policy.get("ledger_genesis_sha256") and not records and not self.base:
            raise BudgetError("ledger is empty but the policy pins a genesis record; not running")
        last = records[-1] if records else None
        if last is None and self.base:
            last = self._covered_tail()
        self.last_at = (last.get("at") or "") if last is not None else None
        return records, prev

    def _verified_keys(self, first, limit, full, for_reservation, known_count):
        keys = self._segment_keys(None if (full or self.over_limit_ok) else limit)
        if not full and not self.over_limit_ok and len(keys) >= limit:
            raise BudgetError(f"ledger has {len(keys)} records after the last checkpoint >= {limit}; "
                              "checkpoint before running")
        if not full and not self.over_limit_ok and for_reservation and len(keys) + 2 > limit:
            raise BudgetError(f"ledger has {len(keys)} records after the last checkpoint; "
                              f"reservation and settlement need two slots within {limit}; checkpoint before running")
        for i, key in enumerate(keys, start=first):
            if key != f"{LEDGER_PREFIX}{i:010d}.json":
                raise BudgetError(f"ledger gap or foreign key at {key} (expected seq {i})")
        if len(keys) < known_count:
            raise BudgetError("ledger lost records while this run was reading it")
        return keys

    def tail(self):
        """Last sequence number and hash, also refreshing last_at in the same GET. The LIST covers
        only the records after the checkpoint this ledger last read."""
        import source_archive as sa
        keys = self._segment_keys()
        first = self.base_seq + 1
        if not keys:
            if self.base:
                self.last_at = self._covered_tail().get("at") or ""
                return self.base_seq, self.base["tail_sha256"]
            raise BudgetError("ledger tail is not contiguous")
        if keys != [f"{LEDGER_PREFIX}{i:010d}.json" for i in range(first, first + len(keys))]:
            raise BudgetError("ledger tail is not contiguous")
        key = keys[-1]
        raw = self._get(key, "ledger record")
        self.last_at = self._decode_record(raw, key).get("at") or ""
        return first + len(keys) - 1, sa.sha256_bytes(raw)

    @staticmethod
    def admission_rows(keys):
        out = []
        for key in keys:
            parts = key[len(ADMISSION_PREFIX):].split("/")
            if (not key.startswith(ADMISSION_PREFIX) or len(parts) != 3
                    or not parts[2].endswith(".json") or len(parts[0]) != 7):
                raise BudgetError(f"foreign key in admissions: {key}")
            out.append((parts[0], parts[1], parts[2][:-5]))
        return out

    def admissions(self, month=None):
        prefix = ADMISSION_PREFIX if month is None else f"{ADMISSION_PREFIX}{month}/"
        return self.admission_rows(self._list(prefix))

    @staticmethod
    def _index_key(last):
        return CLOSED_PREFIX + "_admission-index/" + hashlib.sha256(last.encode()).hexdigest()

    def _save_admission_index(self, past):
        import source_archive as sa
        raw = json.dumps(past, ensure_ascii=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(raw).digest()
        key = self._index_key(past[-1])
        try:
            self.st.put_new(key, digest, "application/octet-stream")
        except sa.Exists:
            if self._get(key, "admission index") != digest:
                raise BudgetError("conflicting admission history at the same cursor")
        tmp = self.admission_cache.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.replace(self.admission_cache)

    def run_admissions(self, month, cutoff, check_month=None):
        """Load indexed expired keys and list the suffix. A cold index builds under paid admissions."""
        if self.admission_cache is None:
            return self.admissions()
        # Archive only UTC months that ended at least a day ago. The closure HEADs
        # check R2's date before admitting a writer, and the admission deadline bounds in-flight writes.
        try:
            past = []
            if self.admission_cache.exists():
                raw = self.admission_cache.read_bytes()
                past = json.loads(raw)
                digest = self._get(self._index_key(past[-1]), "admission index")
                if hashlib.sha256(raw).digest() != digest:
                    raise BudgetError("local admission index differs from its ledger digest")
                if past[-1] >= f"{ADMISSION_PREFIX}{cutoff}/":
                    raise BudgetError("clock precedes the indexed admission history")
            cursor = past[-1] if past else None
            rows = self.admission_rows(past)
            indexing = False
            for page, more in self.st.list_pages(ADMISSION_PREFIX, start_after=cursor):
                parsed = self.admission_rows(page)
                expired = [key for key, row in zip(page, parsed) if row[0] < cutoff]
                if check_month and not indexing and more and expired:
                    check_month(month, self.admissions(month))
                    indexing = True
                if not indexing:
                    rows.extend(parsed)
                    continue
                past.extend(expired)
                meter = self.st.meter
                if (not more or len(expired) < len(page)
                        or meter.used["class_a"] >= meter.limits["class_a"] - 1):
                    # Commit the remote witness before publishing the disposable local copy.
                    self._save_admission_index(past)
                    raise HistoryScanAdvanced("indexed_admissions")
            return rows
        except (BudgetError, HistoryScanAdvanced):
            raise
        except Exception as e:
            raise BudgetError(f"admission history unavailable ({type(e).__name__}); not running")

    def admit(self, job, run_id, month):
        rec = {"format": "onjeon-budget-admission-v1", "job_id": job["job_id"], "profile": job["_profile"],
               "run_id": run_id, "at": stamp(), "policy_sha256": self.policy["_sha256"],
               "limits": self.policy["admission"]["limits"]}
        body = json.dumps(rec, sort_keys=True).encode()
        key = f"{ADMISSION_PREFIX}{month}/{job['job_id']}/{run_id}.json"
        self._put_record(key, body, "conflicting admission")

    def close(self, month, scope, reason):
        import source_archive as sa
        body = json.dumps({"format": "onjeon-budget-closed-v1", "scope": scope, "at": stamp(),
                           "reason": reason}, sort_keys=True).encode()
        try:
            self.st.put_new(f"{CLOSED_PREFIX}{month}/{scope}.json", body, "application/json")
        except sa.Exists:
            pass

    def closed(self, month, job_id, utc_day=None):
        import source_archive as sa
        clock_check = {}
        if isinstance(self.st, sa.S3Store) and self.st.provider == "r2":
            today = utc_day or now_utc().date()
            if today.strftime("%Y-%m") != month:
                raise BudgetError("UTC month changed during admission")
            clock_check["utc_day"] = today
        for scope in ("_global", job_id):
            if self.st.exists(f"{CLOSED_PREFIX}{month}/{scope}.json", **clock_check):
                return scope
        return None

    @staticmethod
    def usage(records, job_id, month, admissions=(), admission_limits=None, base=None):
        """A reservation counts in full until its own run settles it; then it counts what the run
        measured (never more than reserved). An admission whose run never settled counts at the
        admission limits. Re-running or running in parallel therefore counts against the caps (as far as
        this ledger sees; unrecorded requests are listed in infra/r2/BUDGET.md section 5).
        With base (a checkpoint) records are only those after it; the checkpoint supplies the rest and
        the result equals the one computed from all records (infra/r2/checkpoint/DESIGN.md)."""
        records = list(records)
        acct = {}
        if base:
            state = base["state"]
            valid = {r["seq"] for r in state["open"]} | {r["seq"] for r in records if r.get("kind") == "reservation"}
            records = ([{"kind": "pre_ledger_usage", "job_id": t["job"], "at": PAST if t["month"] == "past"
                         else f"{t['month']}-01T00:00:00Z", "amounts": dict(zip(DIMENSIONS, t["amounts"]))}
                        for t in state["totals"]]
                       + [dict(r, kind="reservation") for r in state["open"]]
                       + [r for r in records if r.get("kind") != "settlement" or r.get("reservation_seq") in valid])
            acct = {(a["month"], a["job"]): a["count"] for a in state["settled_runs"]}
        settled = {}
        for r in records:
            if r.get("kind") == "settlement":
                key = (r.get("reservation_seq"), r.get("run_id"))
                prev = settled.get(key, {})
                settled[key] = {d: max(int(r["amounts"].get(d, 0)), prev.get(d, 0)) for d in DIMENSIONS}
        settled_runs = set()
        glob = {d: 0 for d in DIMENSIONS}
        job = {d: 0 for d in DIMENSIONS}

        def add(amounts, at, rec_job, n=1):
            for d in DIMENSIONS:
                v = int(amounts.get(d, 0)) * n
                if d not in MONTHLY or month_of(at) == month:
                    glob[d] += v
                if rec_job == job_id:
                    job[d] += v

        for r in records:
            if r.get("kind") not in ("reservation", "pre_ledger_usage"):
                continue
            actual = settled.get((r["seq"], r.get("run_id"))) if r["kind"] == "reservation" else None
            if actual:
                settled_runs.add(r["run_id"])
            amounts = {d: min(int(r["amounts"].get(d, 0)), actual[d]) if actual else int(r["amounts"].get(d, 0))
                       for d in DIMENSIONS}
            add(amounts, r["at"], r.get("job_id"))
        unsettled = {}
        for adm_month, adm_job, run_id in admissions:
            if run_id not in settled_runs:
                grp = ("past" if base and adm_month < base["month"] else adm_month, adm_job)
                unsettled[grp] = unsettled.get(grp, 0) + 1
        for (grp_month, grp_job), n in unsettled.items():  # runs settled before the checkpoint are in acct
            n = max(n - acct.get((grp_month, grp_job), 0), 0)
            add(admission_limits, PAST if grp_month == "past" else f"{grp_month}-01T00:00:00Z", grp_job, n)
        return glob, job

    def append(self, record_body, count, prev):
        """Write record count+1; reconcile Exists against the exact bytes we tried to write.
        A committed PUT whose response was lost can return 412 on its HTTP retry. Only a
        different stored record is a lost sequence race. The record cap counts records
        after the checkpoint this ledger last read. Recovery only bypasses the read cap; it must
        persist a checkpoint before appending a reservation at the cap."""
        import source_archive as sa
        limit = self.policy["per_request"]["max_ledger_records"]
        if count - self.base_seq >= limit:
            raise BudgetError(f"ledger has {count - self.base_seq} records after the last checkpoint >= {limit}; "
                              "checkpoint before writing")
        seq = count + 1
        rec = dict(record_body, seq=seq, prev_sha256=prev, policy_sha256=self.policy["_sha256"])
        body = json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=1).encode() + b"\n"
        if len(body) > RECORD_BYTES:
            raise BudgetError(f"ledger record exceeds {RECORD_BYTES} bytes; refusing to write")
        key = f"{LEDGER_PREFIX}{seq:010d}.json"
        self._put_record(key, body, "conflicting ledger record")
        return rec, sa.sha256_bytes(body)


def this_month(admissions, month, job_id=None):
    return sum(1 for m, j, _ in admissions if m == month and (job_id is None or j == job_id))


def headroom(policy, job, admissions, job_id, month):
    """Room that must stay free for the admissions still allowed this month (global and job)."""
    lim = policy["admission"]["limits"]
    left_glob = max(policy["admission"]["per_month_global"] - this_month(admissions, month), 0)
    left_job = max(job["admissions_per_month"] - this_month(admissions, month, job_id), 0)
    return {d: left_glob * lim[d] for d in DIMENSIONS}, {d: left_job * lim[d] for d in DIMENSIONS}


def reserve(ledger, policy, job, run_id, month, admissions, attempts=None, checkpoint=False,
            preflight=False, refresh_admissions=None):
    """Reserve the job's per-run allowance; raises BudgetError if any cap would be exceeded."""
    import source_archive as sa
    attempts = attempts or policy["per_request"]["reserve_attempts"]
    known = None
    conflicted_seq = 0
    for attempt in range(attempts):
        if attempt:  # a lost race means other runs were admitted meanwhile: the headroom must see them
            admissions = refresh_admissions() if refresh_admissions else ledger.admissions()
        # An S3 workload retry uses its remaining Class A requests for admissions, ledger LIST
        # and the conditional PUT. Session._open checks for a newer checkpoint before archive access.
        retry_s3_workload = preflight and attempt > 0 and known is not None and isinstance(ledger.st, sa.S3Store)
        if preflight and attempt and not retry_s3_workload:
            known = None
        records, prev = ledger.read(known, for_reservation=True)
        known = (records, prev)
        count = ledger.base_seq + len(records)
        if count < conflicted_seq:
            raise BudgetError(f"conflicting ledger record at seq {conflicted_seq} disappeared; not running")
        if preflight and any(r.get("checkpoint_seq", 0) > ledger.base_seq for r in records):
            raise BudgetError("checkpoint advanced during the ledger read; repeat preflight")
        at = stamp()
        ledger.check_clock(at)
        glob, used_job = Ledger.usage(records, job["job_id"], month, admissions, policy["admission"]["limits"],
                                      ledger.base)
        room_glob, room_job = headroom(policy, job, admissions, job["job_id"], month)
        want = job["per_run"]
        for d in DIMENSIONS:
            if glob[d] + want[d] + room_glob[d] > policy["caps"][d]:
                raise BudgetError(f"global {d}: used {glob[d]} + reservation {want[d]} + admission room "
                                  f"{room_glob[d]} > cap {policy['caps'][d]}"
                                  + (f" this month ({month})" if d in MONTHLY else " (all time)"))
            if used_job[d] + want[d] + room_job[d] > job["job_caps"][d]:
                raise BudgetError(f"job {job['job_id']} {d}: used {used_job[d]} + reservation {want[d]} + "
                                  f"admission room {room_job[d]} > job cap {job['job_caps'][d]}")
        if preflight and (len(records) > rotation_threshold(policy) or pending_checkpoint(ledger.base, records)):
            if retry_s3_workload:
                raise BudgetError("checkpoint needed after reservation race; repeat preflight")
            checkpoint = True  # keep this a maintenance run even after a sequence retry
        if checkpoint:
            # The admission pays for every request up to the reservation. Persist the checkpoint
            # first: if this fails, neither reservation nor settlement can grow the backlog. Reuse
            # the verified read and admissions so a full backlog still fits the admission meter.
            key = ledger.successor_key()
            ledger.checkpoint_result = write_checkpoint(ledger, at, known=(records, prev), admissions=admissions,
                                                        require_settlement=True)
            if records:
                ledger.load_checkpoint(key)
            if ledger.base_seq != count or (count and ledger.base["tail_sha256"] != prev):
                raise BudgetError("could not confirm the saved checkpoint at the verified tail")
            ledger.check_clock(at)
            known = None  # a reservation race must reread relative to the new checkpoint
        body = {"format": "onjeon-budget-ledger-v1", "kind": "reservation", "job_id": job["job_id"],
                "job_sha256": job["_sha256"], "profile": job["_profile"], "run_id": run_id,
                "at": at, "amounts": dict(want)}
        if checkpoint:
            body["checkpoint_seq"] = count
        try:
            rec, rec_sha = ledger.append(body, count, prev)
            return rec, rec_sha, {d: policy["caps"][d] - glob[d] - want[d] for d in DIMENSIONS}
        except sa.Exists:
            conflicted_seq = count + 1
            continue  # lost the race: read the newer records, re-list admissions, re-check
        except BudgetError:
            raise
        except Exception as e:
            raise BudgetError(f"ledger write failed ({type(e).__name__}); not running")
    raise BudgetError(f"could not reserve after {attempts} attempts (concurrent runs)")


def check_checkpoint(cp, key, policy):
    """A checkpoint this run is willing to rely on: its shape, its place, and the policy's genesis pin."""
    m = CHECKPOINT_KEY.match(key)
    state = cp.get("state") if isinstance(cp, dict) else None
    if (not isinstance(state, dict) or cp.get("format") != CHECKPOINT_FORMAT or not m
            or type(cp.get("seq")) is not int or cp["seq"] < 1 or "prev_checkpoint" not in cp
            or not all(isinstance(cp.get(k), str) for k in ("tail_sha256", "genesis_sha256", "month", "at"))
            or not all(isinstance(state.get(k), list) for k in ("totals", "open", "settled_runs"))):
        raise BudgetError(f"checkpoint {key} is malformed")
    key_seq = int(m.group(1))
    if m.group(2):
        prev = cp["prev_checkpoint"]
        if (cp["seq"] <= key_seq or (key_seq == 0 and prev is not None)
                or (key_seq > 0 and (not isinstance(prev, dict) or prev.get("seq") != key_seq
                                     or not isinstance(prev.get("sha256"), str)))):
            raise BudgetError(f"checkpoint {key} is malformed")
    elif cp["seq"] != key_seq:
        raise BudgetError(f"checkpoint {key} is malformed")
    if cp.get("policy_sha256") not in policy["_accepted_sha256"]:
        raise BudgetError(f"checkpoint {key} was written under an unknown policy")
    if policy.get("ledger_genesis_sha256") not in (None, cp["genesis_sha256"]):
        raise BudgetError(f"checkpoint {key} does not start from the genesis record pinned in the policy")


def _age_seconds(now, then):
    parse = lambda t: dt.datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    return (parse(now) - parse(then)).total_seconds()


def checkpoint_state(base, records, admissions, at):
    """The summary of the ledger up to the last of records, on top of the checkpoint base (None = from
    the start). Reservations that settled count what they measured; open ones (younger than
    OPEN_GRACE_S) are carried so a later settlement can still find them; older ones count in full for
    good. Months before at's month are folded into job totals (only all-time sums can use them)."""
    month = month_of(at)
    prior = base["state"] if base else {"totals": [], "open": [], "settled_runs": []}
    totals = {(t["month"], t["job"]): list(t["amounts"]) for t in prior["totals"]}
    acct = {(a["month"], a["job"]): a["count"] for a in prior["settled_runs"]}
    reservations = [dict(r) for r in prior["open"]] + [r for r in records if r.get("kind") == "reservation"]
    valid = {r["seq"] for r in reservations}
    settled = {}
    for r in records:
        if r.get("kind") == "settlement" and r.get("reservation_seq") in valid:
            key = (r["reservation_seq"], r.get("run_id"))
            prev = settled.get(key, {})
            settled[key] = {d: max(int(r["amounts"].get(d, 0)), prev.get(d, 0)) for d in DIMENSIONS}
    admitted = {run: (m, job) for m, job, run in admissions}

    def put(m, job, amounts):
        row = totals.setdefault((m, job), [0] * len(DIMENSIONS))
        for i, d in enumerate(DIMENSIONS):
            row[i] += int(amounts.get(d, 0))

    open_now = []
    for r in reservations:
        actual = settled.get((r["seq"], r.get("run_id")))
        if actual:
            put(month_of(r["at"]), r["job_id"], {d: min(int(r["amounts"].get(d, 0)), actual[d]) for d in DIMENSIONS})
            if r.get("run_id") in admitted:
                m, job = admitted[r["run_id"]]
                acct[(m, job)] = acct.get((m, job), 0) + 1
        elif _age_seconds(at, r["at"]) > OPEN_GRACE_S:
            put(month_of(r["at"]), r["job_id"], r["amounts"])
        else:
            open_now.append({k: r[k] for k in ("seq", "run_id", "job_id", "at", "amounts")})
    for r in records:
        if r.get("kind") == "pre_ledger_usage":
            put(month_of(r["at"]), r["job_id"], r["amounts"])
    folded, folded_acct = {}, {}
    for (m, job), row in totals.items():
        k = ("past" if m < month else m, job)
        folded[k] = [a + b for a, b in zip(folded.get(k, [0] * len(DIMENSIONS)), row)]
    for (m, job), n in acct.items():
        k = ("past" if m < month else m, job)
        folded_acct[k] = folded_acct.get(k, 0) + n
    return {"totals": [{"month": m, "job": j, "amounts": folded[(m, j)]} for m, j in sorted(folded)],
            "open": sorted(open_now, key=lambda r: r["seq"]),
            "settled_runs": [{"month": m, "job": j, "count": folded_acct[(m, j)]} for m, j in sorted(folded_acct)]}


def build_checkpoint(ledger, records, prev, admissions, at):
    """records/prev as returned by ledger.read(): everything after ledger.base, verified."""
    return {"format": CHECKPOINT_FORMAT, "seq": ledger.base_seq + len(records), "tail_sha256": prev, "at": at,
            "month": month_of(at), "policy_sha256": ledger.policy["_sha256"], "genesis_sha256": ledger.genesis_sha,
            "prev_checkpoint": {"seq": ledger.base_seq, "sha256": ledger.base_sha} if ledger.base else None,
            "state": checkpoint_state(ledger.base, records, admissions, at)}


def pending_checkpoint(base, records):
    """A previous process may have stopped after saving its checkpoint but before settling it."""
    if not base or not base.get("requires_settlement"):
        return False  # existing checkpoints predate this preflight
    reservations = {(r["seq"], r["run_id"]) for r in records
                    if r.get("kind") == "reservation" and r.get("checkpoint_seq") == base["seq"]}
    return not any(r.get("kind") == "settlement" and r.get("outcome") == "ok"
                   and (r.get("reservation_seq"), r.get("run_id")) in reservations for r in records)


def write_checkpoint(ledger, at=None, *, known=None, admissions=None, require_settlement=False):
    """Publish the write-once successor of the verified base, covering records through the tail.
    known/admissions reuse the verified reservation preflight without repeating metered reads."""
    import source_archive as sa
    records, prev = ledger.read() if known is None else known
    at = at or stamp()
    ledger.check_clock(at)
    if not records:
        return {"status": "nothing_new", "seq": ledger.base_seq}
    cp = build_checkpoint(ledger, records, prev, ledger.admissions() if admissions is None else admissions,
                          at)
    if require_settlement:
        cp["requires_settlement"] = True
    body = json.dumps(cp, ensure_ascii=False, sort_keys=True, indent=1).encode() + b"\n"
    if len(body) > CHECKPOINT_BYTES:
        raise BudgetError(f"checkpoint would be {len(body)} bytes > {CHECKPOINT_BYTES}; nothing was written")
    key = ledger.successor_key()
    try:
        ledger.st.put_new(key, body, "application/json")
    except sa.Exists:
        try:
            other = json.loads(ledger._get(key, "checkpoint"))
        except ValueError:
            raise BudgetError(f"checkpoint {key} is not JSON")
        check_checkpoint(other, key, ledger.policy)
        if other["seq"] != cp["seq"]:
            raise BudgetError("checkpoint advanced during rotation; repeat preflight")
        if {k: v for k, v in other.items() if k != "at"} != {k: v for k, v in cp.items() if k != "at"}:
            raise BudgetError(f"{key} already holds a different checkpoint; run audit")
        return {"status": "already_present", "seq": cp["seq"]}
    except BudgetError:
        raise
    except Exception as e:
        raise BudgetError(f"checkpoint write failed ({type(e).__name__})")
    return {"status": "written", "seq": cp["seq"], "bytes": len(body), "records_summarised": len(records)}


def audit_checkpoints(ledger):
    """Recompute every checkpoint from the raw records and compare. The records are never deleted by
    this tool, so a checkpoint that understates the ledger (or any replaced record) shows here."""
    import source_archive as sa
    keys = ledger.checkpoints()
    # A full read resets its reader's checkpoint offset. Keep the session's offset for settlement.
    reader = Ledger(ledger.st, ledger.policy)
    records, _ = reader.read(full=True)
    admissions = ledger.admissions()
    base, prev_raw_sha = None, None
    for key in keys:
        raw = ledger._get(key, "checkpoint")
        cp = json.loads(raw)
        check_checkpoint(cp, key, ledger.policy)
        lo = base["seq"] if base else 0
        if cp["seq"] > len(records):
            raise BudgetError(f"{key}: covers records the ledger does not have")
        if cp["seq"] <= lo:
            raise BudgetError(f"{key}: checkpoint sequence did not advance")
        if reader.hashes[cp["seq"]] != cp["tail_sha256"]:
            raise BudgetError(f"{key}: tail hash differs from ledger record {cp['seq']}")
        if cp["genesis_sha256"] != reader.hashes[1]:
            raise BudgetError(f"{key}: genesis hash differs from ledger record 1")
        want_prev = {"seq": lo, "sha256": prev_raw_sha} if base else None
        if cp["prev_checkpoint"] != want_prev:
            raise BudgetError(f"{key}: checkpoint chain broken")
        expect = checkpoint_state(base, records[lo:cp["seq"]], admissions, cp["at"])
        if expect != cp["state"]:
            raise BudgetError(f"{key}: summary differs from the ledger records it covers")
        base, prev_raw_sha = cp, sa.sha256_bytes(raw)
    return {"checkpoints": len(keys), "records": len(records), "last_checkpoint_seq": base and base["seq"]}


LOCK_RULES = ROOT / "infra/r2/checkpoint/lock_rules.json"
LOCK_BUCKETS = ("onjeon-raw-sources", "onjeon-derived-sources", "onjeon-budget-ledger")
MAX_LOCK_DAYS = 3650  # a finite period; anything longer is an indefinite lock by another name


def check_lock_rules(doc):
    """Problems in a bucket lock rule file (O14). Never indefinite; periods are decided by the owner,
    so a rule file with an unset period is a proposal and may not claim to be approved or applied."""
    bad = []
    if doc.get("format") != "onjeon-bucket-lock-rules-v1":
        bad.append("unknown format")
    status = doc.get("status")
    if status not in ("proposed_not_applied", "approved", "applied"):
        bad.append(f"unknown status {status!r}")
    rules = doc.get("rules")
    if not isinstance(rules, list) or not rules:
        return bad + ["no rules"]
    ids = [r.get("id") for r in rules]
    if len(set(ids)) != len(ids):
        bad.append("duplicate rule id")
    unset = []
    for r in rules:
        rid = r.get("id")
        cond = r.get("condition") or {}
        if r.get("bucket") not in LOCK_BUCKETS:
            bad.append(f"{rid}: bucket outside the three archive buckets")
        if not str(r.get("prefix", "")).endswith("/"):
            bad.append(f"{rid}: prefix must name a directory ending in /")
        if cond.get("type") != "Age":
            bad.append(f"{rid}: only Age conditions are allowed (no Indefinite, no fixed Date)")
        days = cond.get("max_age_days")
        if days is None:
            unset.append(rid)
        elif not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= MAX_LOCK_DAYS:
            bad.append(f"{rid}: max_age_days must be an integer from 1 to {MAX_LOCK_DAYS} (no indefinite lock)")
        if r.get("enabled") is not False and status == "proposed_not_applied":
            bad.append(f"{rid}: a proposal must not be enabled")
    if status in ("approved", "applied"):
        if unset:
            bad.append(f"status {status} but periods are unset: {', '.join(unset)}")
        appr = doc.get("approval") or {}
        if not (appr.get("by") and appr.get("at") and appr.get("record")):
            bad.append(f"status {status} needs approval.by, approval.at and approval.record")
    elif doc.get("approval") is not None:
        bad.append("a proposal carries no approval")
    return bad


class Session:
    """One budgeted run: run control, admission, reservation, metered requests, settlement.
    Checkpoint and archive preflight sessions can read past the record cap to persist a checkpoint
    under admission limits before reserving. Audit sessions keep both cap checks:
    they add records without shrinking the backlog and must leave checkpoint admission headroom intact."""

    def __init__(self, job_path, endpoint_url=None, ledger_store=None, policy_path=None, gate_dir=None,
                 purpose=None, *, emulator=False):
        self.policy = load_policy(policy_path) if policy_path else load_policy()
        self.job = load_job(job_path, self.policy)
        # The checkpoint PUT is metered inside admission. load_job already
        # requires the profile to fund admission plus settlement.
        if purpose in ("checkpoint", "preflight") and self.policy["admission"]["limits"]["put_bytes"] < CHECKPOINT_BYTES:
            raise BudgetError("admission cannot pay for a checkpoint write")
        self._new_admission()
        self.endpoint_url = endpoint_url
        self.emulator = emulator
        self._ledger_store = ledger_store
        self.gate = LocalGate(self.policy, self.job["job_id"], gate_dir)
        self.reservation = None
        self.checkpoint_result = None
        self.purpose = purpose
        self._alarm_installed = False  # True while our SIGALRM handler is in place
        self._prev_alarm_handler = None

    def _new_admission(self):
        self.run_id = f"{now_utc().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        limits = self.policy["admission"]["limits"]
        self.meter = Meter(self.policy, self.job, limits, limits["seconds"])
        self.meter.archive_allowed = False
        self.admitted = False

    def _close_if_exhausted(self, month, admissions):
        """Close at N, while the last admitted run may still reserve and settle.

        Remember locally first so a failed remote closure cannot allow another admission on this
        machine. Global closure covers every job, including a simultaneous job-limit boundary.
        """
        job_n = this_month(admissions, month, self.job["job_id"])
        if this_month(admissions, month) >= self.policy["admission"]["per_month_global"]:
            scope, reason = "_global", "global admissions for the month used up"
        elif job_n >= self.job["admissions_per_month"]:
            scope, reason = self.job["job_id"], "job admissions for the month used up"
        else:
            return
        self.gate.remember_closed(scope)
        try:
            self.ledger.close(month, scope, reason)
        except BudgetError:
            raise
        except Exception as e:
            raise BudgetError(f"closure write failed ({type(e).__name__}); not running")
        if (this_month(admissions, month) > self.policy["admission"]["per_month_global"]
                or job_n > self.job["admissions_per_month"]):
            raise BudgetError(f"admissions for {month} used up; this run is recorded and refused")

    def open(self):
        while True:
            try:
                return self._open()
            except HistoryScanAdvanced as progress:
                print("budget " + json.dumps({str(progress): True, "run_id": self.run_id,
                                              "used": self.meter.used}), file=sys.stderr)
                self._new_admission()

    def _open(self):
        import source_archive as sa
        if self.policy["admission"]["per_month_global"] <= 0 or self.job["admissions_per_month"] <= 0:
            raise BudgetError("admissions are disabled by a zero cap; nothing was sent")
        self.gate.enter()
        try:
            st = self._ledger_store
            if st is None:
                st = sa.S3Store(f"s3://{self.policy['ledger_bucket']}", self.endpoint_url,
                                ledger=True, budget=self, emulator=self.emulator)
            if isinstance(st, sa.S3Store):
                # The ledger is opened before ACTIVE exists, and is also read after finish clears it.
                # Bind GET body accounting as well as the request hooks before any ledger access.
                st.meter = self.meter
                self.meter.attach(st.s3, "ledger")
            self.ledger = Ledger(st, self.policy, over_limit_ok=self.purpose in ("checkpoint", "preflight"))
            admitted_at = now_utc()
            month = admitted_at.strftime("%Y-%m")
            cutoff = (admitted_at - dt.timedelta(days=1)).strftime("%Y-%m")
            if isinstance(st, sa.S3Store):
                namespace = [st.s3.meta.endpoint_url, st.bucket, st.prefix, self.policy.get("ledger_genesis_sha256")]
                digest = hashlib.sha256(json.dumps(namespace).encode()).hexdigest()
                self.ledger.admission_cache = self.gate.state_path.parent / f"r2_admissions_{digest}.json"
                self.ledger.checkpoint_cache = self.gate.state_path.parent / f"r2_checkpoint_{digest}.key"
            scope = self.ledger.closed(month, self.job["job_id"], admitted_at.date())
            if scope:
                self.gate.remember_closed(scope)
                raise BudgetError(f"admissions for {month} are closed ({scope}); no further request was sent")
            try:
                self.ledger.admit(self.job, self.run_id, month)
            except BudgetError:
                raise
            except Exception as e:
                raise BudgetError(f"admission write failed ({type(e).__name__}); not running")
            self.admitted = True

            def refresh_admissions():
                rows = self.ledger.run_admissions(month, cutoff, self._close_if_exhausted)
                self._close_if_exhausted(month, rows)
                return rows

            admissions = refresh_admissions()
            rec, _sha, remaining = reserve(self.ledger, self.policy, self.job, self.run_id, month, admissions,
                                          checkpoint=self.purpose == "checkpoint", preflight=self.purpose == "preflight",
                                          refresh_admissions=refresh_admissions)
            self.reservation = rec
            self.checkpoint_result = self.ledger.checkpoint_result
            self.meter.limits = dict(self.job["per_run"])  # counters keep everything since admission
            self.meter.deadline_s = self.job["per_run"]["seconds"]
            if self.purpose == "preflight":
                self.ledger.over_limit_ok = False
                # A checkpoint can be published without a maintenance reservation. Check again
                # after the workload reservation wins its slot, before allowing any archive call.
                if self.checkpoint_result is None and self.ledger.checkpoint_advanced():
                    raise BudgetError("checkpoint advanced during reservation; repeat preflight")
            self.meter.archive_allowed = self.checkpoint_result is None
        except BaseException:
            if self.reservation is None:
                self.gate.leave()
            else:
                print("budget " + json.dumps(self.settle_and_summarize("error")), file=sys.stderr)
            raise
        if hasattr(signal, "SIGALRM"):  # wall clock limit even while no request is in flight
            def alarm(signum, frame):
                raise BudgetError(f"run time limit {self.job['per_run']['seconds']}s reached")
            self._prev_alarm_handler = signal.signal(signal.SIGALRM, alarm)
            self._alarm_installed = True
            signal.alarm(self.job["per_run"]["seconds"])
        return remaining

    def _restore_alarm(self):
        """Stop our timer first, then put back the handler that was there before open()."""
        if not self._alarm_installed:
            return
        signal.alarm(0)
        prev = self._prev_alarm_handler
        # signal.signal() returns None for a handler that was not installed from Python
        signal.signal(signal.SIGALRM, signal.SIG_DFL if prev is None else prev)
        self._alarm_installed = False
        self._prev_alarm_handler = None

    def settle(self, outcome):
        """Record the measured use plus the worst case of this very write, capped at the reservation.
        Settlement and the final summary still record elapsed time but bypass the run deadline.
        If this fails the admission and the reservation simply keep counting in full."""
        try:
            self._restore_alarm()
        except BaseException:
            pass  # never let the handler restore block the settlement itself
        # The meter starts before reservation, while SIGALRM starts after it. Even a successful
        # run may reach this point past the meter's deadline. Keep all other limits enforced.
        self.meter.deadline_s = None
        try:
            if self.reservation is None:
                return None
            import source_archive as sa
            attempts = self.policy["per_request"]["reserve_attempts"]
            for _attempt in range(attempts):
                count, prev = self.ledger.tail()
                at = stamp()
                self.ledger.check_clock(at)
                used = self.meter.snapshot()
                worst = settlement_worst_case(self.policy)
                used = {d: min(used[d] + worst[d], self.job["per_run"][d]) for d in DIMENSIONS}
                body = {"format": "onjeon-budget-ledger-v1", "kind": "settlement", "job_id": self.job["job_id"],
                        "run_id": self.run_id, "reservation_seq": self.reservation["seq"], "outcome": outcome,
                        "at": at, "amounts": used, "includes_settlement_worst_case": worst}
                try:
                    rec, _ = self.ledger.append(body, count, prev)
                    return rec
                except sa.Exists:
                    continue  # fresh tail and snapshot include the failed PUT and confirming GET
            raise BudgetError(f"could not settle after {attempts} attempts (concurrent runs)")
        except BaseException as e:
            return {"settlement_failed": type(e).__name__}
        finally:
            self.gate.leave()

    def summary(self):
        return {"job_id": self.job["job_id"], "run_id": self.run_id,
                "reservation_seq": self.reservation and self.reservation["seq"],
                "limits": self.meter.limits, "used": self.meter.snapshot(), "requests": self.meter.calls}

    def settle_and_summarize(self, outcome):
        settled = self.settle(outcome)
        summary = {**self.summary(), "settlement": settled and settled.get("seq", settled)}
        if self.purpose == "preflight" and self.checkpoint_result is not None:
            summary["checkpoint"] = self.checkpoint_result
        return summary


ACTIVE = None  # the Session of this process; source_archive.store() refuses R2 without it


def start(job_path, endpoint_url=None, ledger_store=None, policy_path=None, gate_dir=None, purpose=None, *,
          emulator=False):
    global ACTIVE
    if ACTIVE is not None:
        raise BudgetError("a budget session is already open in this process")
    s = Session(job_path, endpoint_url, ledger_store, policy_path, gate_dir, purpose, emulator=emulator)
    s.open()
    ACTIVE = s
    return s


def finish(outcome):
    global ACTIVE
    s, ACTIVE = ACTIVE, None
    return s.settle_and_summarize(outcome) if s is not None else None


def finish_cli(outcome):
    """Report settlement even on workload failure. The caller preserves any earlier error."""
    summary = finish(outcome)
    print("budget " + (json.dumps(summary) if summary else "no reservation made; no archive request was sent"),
          file=sys.stderr)
    return 0 if summary and isinstance(summary.get("settlement"), int) else 4


def start_archive(job_path, endpoint_url, *, emulator=False):
    """Use the admitted ledger read as preflight. Only a rotation costs a separate budgeted run."""
    while True:
        s = start(job_path, endpoint_url, purpose="preflight", emulator=emulator)
        if s.checkpoint_result is None:
            return s
        if finish_cli("ok"):
            raise BudgetError("checkpoint settlement failed; stopping before archive work")


def budget_status(s, path):
    now = now_utc()
    month = now.strftime("%Y-%m")
    records, _ = s.ledger.read()
    admissions = s.ledger.run_admissions(month, (now - dt.timedelta(days=1)).strftime("%Y-%m"))
    lim = s.policy["admission"]["limits"]
    glob, used_job = Ledger.usage(records, s.job["job_id"], month, admissions, lim, s.ledger.base)
    verify = load_job(f"{path}#verify", s.policy)["per_run"]
    room_glob, room_job = headroom(s.policy, s.job, admissions, s.job["job_id"], month)
    return {"records": s.ledger.base_seq + len(records), "after_checkpoint": len(records),
            "month": month,
            "admissions_this_month": this_month(admissions, month),
            "global_used": glob, "global_caps": s.policy["caps"],
            "job_used_including_this_status": used_job, "job_caps": s.job["job_caps"],
            "admission_room_job": room_job,
            "verify_runs_left": min((s.job["job_caps"][d] - used_job[d] - room_job[d]) // verify[d]
                                    for d in DIMENSIONS if verify[d])}


def _cli():
    """status: what is left (a budgeted run itself). init-pre-ledger: first record of a new ledger."""
    import argparse
    sys.path.insert(0, str(ROOT / "tools"))
    import source_archive as sa
    ap = argparse.ArgumentParser()
    sa.add_endpoint_args(ap)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("--job", required=True)
    s = sub.add_parser("checkpoint", help="summarise the ledger records written since the last checkpoint")
    s.add_argument("--job", required=True)
    s = sub.add_parser("audit", help="recompute every checkpoint from the raw ledger records")
    s.add_argument("--job", required=True)
    s = sub.add_parser("daily-admissions", help="count workload and ledger rotation admissions for 31 days (offline)")
    s.add_argument("--job", required=True)
    s.add_argument("--runs-per-day", required=True, type=int, help="number of budgeted workload sessions per day")
    s = sub.add_parser("lock-rules", help="check infra/r2/checkpoint/lock_rules.json (no request)")
    s.add_argument("--file", default=str(LOCK_RULES))
    s = sub.add_parser("init-pre-ledger")
    s.add_argument("--job", required=True)
    s.add_argument("--amounts", required=True, help="JSON file: amounts per dimension and a note")
    a = ap.parse_args()
    if a.cmd == "daily-admissions":
        if a.runs_per_day < 1:
            ap.error("--runs-per-day must be positive")
        policy = load_policy()
        job = load_job(a.job, policy)
        runs = 31 * a.runs_per_day
        # Allow for rotation on day one. Its own two records start the next segment.
        interval = rotation_threshold(policy) // 2
        rotations = (runs + interval - 1) // interval
        required = runs + rotations
        global_cap = policy["admission"]["per_month_global"]
        print(json.dumps({"workload_runs": runs, "checkpoint_runs": rotations, "required_admissions": required,
                          "job_admissions_per_month": job["admissions_per_month"],
                          "global_admissions_per_month": global_cap}))
        return 0 if required <= min(job["admissions_per_month"], global_cap) else 4
    if a.cmd == "lock-rules":
        doc = json.loads(Path(a.file).read_text(encoding="utf-8"))
        problems = check_lock_rules(doc)
        print(json.dumps({"status": doc.get("status"), "rules": len(doc.get("rules", [])), "problems": problems}))
        return 1 if problems else 0
    if a.cmd in ("status", "checkpoint", "audit"):
        path = a.job.partition("#")[0]
        profile = "verify" if a.cmd == "audit" else "status"
        s = start(f"{path}#{profile}", a.endpoint_url, purpose=a.cmd, emulator=a.emulator)
        outcome = "error"
        try:
            if a.cmd == "checkpoint":
                out = s.checkpoint_result
            elif a.cmd == "audit":
                out = audit_checkpoints(s.ledger)
            else:
                out = budget_status(s, path)
            print(json.dumps(out, indent=1))
            outcome = "ok"
        finally:
            settlement_code = finish_cli(outcome)
        return settlement_code
    policy = load_policy()
    if policy.get("ledger_genesis_sha256"):  # decided without any request
        raise BudgetError("the ledger is initialised (genesis pinned in the policy); nothing was sent")
    job = load_job(a.job)
    meter = Meter(policy, job, policy["admission"]["limits"], policy["admission"]["limits"]["seconds"])
    from types import SimpleNamespace
    st = sa.S3Store(f"s3://{policy['ledger_bucket']}", a.endpoint_url, ledger=True,
                    budget=SimpleNamespace(policy=policy, meter=meter), emulator=a.emulator)
    meter.attach(st.s3, "ledger")
    ledger = Ledger(st, policy)
    records, prev = ledger.read()
    if records:
        raise BudgetError("pre-ledger usage can only be the first record")
    spec = json.loads(Path(a.amounts).read_text(encoding="utf-8"))
    body = {"format": "onjeon-budget-ledger-v1", "kind": "pre_ledger_usage", "job_id": job["job_id"],
            "job_sha256": job["_sha256"], "run_id": "pre-ledger", "at": spec["at"],
            "amounts": {d: int(spec["amounts"][d]) for d in DIMENSIONS}, "note": spec["note"]}
    rec, rec_sha = ledger.append(body, 0, None)
    print(json.dumps({"written_seq": rec["seq"], "record_sha256": rec_sha, "requests": meter.snapshot()}))
    return 0


def main():
    try:
        return _cli()
    except Exception as e:
        import source_archive as sa
        if not isinstance(e, sa.boto_errors()):
            raise
        # Match source_archive: botocore messages and tracebacks contain the R2 account endpoint.
        print(f"storage error: {type(e).__name__} (message and endpoint withheld)", file=sys.stderr)
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
