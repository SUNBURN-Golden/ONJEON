#!/usr/bin/env python3
"""Content-addressed archive of public source originals and their derived outputs (ADR-0015/0016).

Two stores, never mixed:
  raw     public disclosure originals (PDF, HTML, price tables) exactly as fetched
  derived extraction and OCR outputs computed from a raw object

Raw store layout:
  objects/sha256/<h0h1>/<h2h3>/<sha256>        the bytes; the key is the SHA-256 of the bytes
  observations/<source_id>/<observed_at>_<sha256[:16]>.json
                                               one record per fetch: url, time, hash, size, type
Derived store layout:
  derived/<raw sha256>/<kind>/<tool>@<version>/<name>
  derived/<raw sha256>/manifests/<sha256 of manifest>.json   (outputs: key + sha256)

Rules enforced by the archive tool (see infra/r2/ for storage controls):
- a key is written once; an existing key is never overwritten (S3: If-None-Match: *;
  local: refuse). Re-archiving identical bytes is a no-op that is verified, not a rewrite.
- a changed document at the same URL is a new object plus a new observation; the old object and
  its observations stay.
- observation extras must be a JSON object and cannot replace source_id, url, observed_at,
  sha256, bytes, content_type or object_key, even with the same value.
- local keys must be canonical relative paths; resolved paths (including symlinks) must stay
  inside the store root. Unsafe keys are rejected, never rewritten into a different key.
- samples.csv must have exactly one sha256 column with 64 lowercase hexadecimal characters per row.
- sample bytes must match samples.csv before any archive write or restored-file write.
- there is no delete command.
- personal policy, health, family history or DNA data never enter these stores
  (only rows from docs/blueprint/validation/samples.csv or explicit public-source arguments).

Targets: file:///abs/dir or s3://bucket[/prefix]. The s3:// target requires an S3 API endpoint from
--endpoint-url or ONJEON_S3_ENDPOINT. Cloudflare R2 (infra/r2/) requires HTTPS, a budget job
(--job), region "auto", and credentials from R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY. R2 encrypts
every object at rest. For local testing, HTTP(S) on localhost, localhost., or 127.0.0.1 uses the SDK
credential chain and requires --emulator before the subcommand. Emulator requests connect directly
to 127.0.0.1 with path-style bucket addressing.
HTTPS emulator certificates must be valid for 127.0.0.1. AWS S3 and other remote endpoints are
unsupported. R2 hostnames are normalized to lowercase without the DNS root dot.
Never pass keys on the command line, never print them.

Usage (pass --job before the subcommand for R2):
  source_archive.py archive-samples --cache DIR --raw T --derived T [--derived-src DIR]
  source_archive.py add-observation --file F --source-id ID --url U --observed-at TS --raw T
  source_archive.py fetch --raw T --out DIR          # restore samples.csv originals by hash (cache_path must stay inside DIR)
  source_archive.py copy --src file:///bundle/raw --dst s3://bucket   # no overwrite, conflicts abort
  source_archive.py verify --raw T [--report out.json]
  source_archive.py listing --src T --out listing.json   # key -> sha256 of every object (no content)
  source_archive.py verify-copy (--src T | --expected listing.json) --dst s3://bucket [--report out.json]
                                                     # download every key back and compare bytes
Exit codes: 0 ok, 1 failed check, 3 conflict, 4 budget stop, 5 storage (botocore) error. On 5 only the
exception type is printed: botocore messages and tracebacks contain the endpoint URL (R2 account id).
"""
import argparse
import base64
import csv
import datetime as dt
import hashlib
import json
import mimetypes
import os
import re
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))  # r2_budget; -I leaves the script directory off sys.path
import source_metadata as sm  # noqa: E402

SAMPLES = ROOT / "docs/blueprint/validation/samples.csv"
SAFE_ID = re.compile(r"[a-z0-9_-]+")
OBSERVATION_FIELDS = frozenset({"source_id", "url", "observed_at", "sha256", "bytes", "content_type", "object_key"})


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def object_key(digest):
    try:
        sm.check_sha256(digest)
    except ValueError as e:
        raise UnsafeStoreKey(str(e)) from e
    return f"objects/sha256/{digest[0:2]}/{digest[2:4]}/{digest}"


class Exists(Exception):
    pass


class UnsafeCachePath(ValueError):
    """A samples.csv cache_path would leave the cache/output directory (absolute path, `..`, symlink)."""


def confined_path(base, rel):
    """base/rel, resolved, only if it stays strictly inside base; else UnsafeCachePath.

    samples.csv is data, not code: a row such as `../../x` or `/etc/x` must not make a tool read or
    write outside the directory it was given. Symlinks are resolved before the check.
    """
    root = Path(base).resolve()
    dest = (root / rel).resolve()
    if dest == root or root not in dest.parents:
        raise UnsafeCachePath(f"cache_path {rel!r} escapes {str(base)!r}")
    return dest


ABSENT = object()  # stored_sha256(): the key does not exist


class Conflict(Exception):
    """A key already holds different bytes. Nothing was overwritten; the run must stop."""


def put_once(st, key, body, content_type):
    """Write a key once. Same bytes already there: 'already_present'. Different bytes: Conflict.

    Every write in this module goes through here, so a re-run can never silently keep an old
    object while reporting the hash of a new input.
    """
    stored = st.stored_sha256(key) if hasattr(st, "stored_sha256") else ABSENT
    if stored is not ABSENT:  # S3: the key exists; decide without uploading the bytes again
        if stored is None:  # no checksum recorded: compare by downloading
            stored = sha256_bytes(st.get(key))
        if stored != sha256_bytes(body):
            raise Conflict(f"{key}: stored sha256 {stored[:16]}… differs from new input "
                           f"{sha256_bytes(body)[:16]}…; not overwritten")
        return "already_present"
    try:
        st.put_new(key, body, content_type)
        return "stored"
    except Exists:
        existing = st.get(key)
        if sha256_bytes(existing) != sha256_bytes(body):
            raise Conflict(f"{key}: stored sha256 {sha256_bytes(existing)[:16]}… differs from new input "
                           f"{sha256_bytes(body)[:16]}…; not overwritten")
        return "already_present"


class UnsafeStoreKey(ValueError):
    """An archive key is not canonical or would access a path outside the local store."""


def checked_sample_rows(rows):
    """Validate all original digests before any row supplies a key or filename."""
    rows = list(rows)
    for row in rows:
        try:
            sm.check_sha256(row.get("sha256"))
        except ValueError as e:
            raise UnsafeStoreKey(f"samples.csv: {row.get('sample_id')!r}: {e}") from e
    return rows


def read_sample_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        try:
            sm.check_sample_sha256_header(reader.fieldnames)
        except sm.SampleCsvHeaderError as e:
            raise UnsafeStoreKey(str(e)) from e
        return list(reader)


def load_samples():
    return checked_sample_rows(read_sample_csv(SAMPLES))


class LocalStore:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _path(self, key, *, listing=False):
        # Bucket keys are opaque strings. Reject aliases rather than normalizing them:
        # e.g. a/../b and b must never silently map to the same local archive object.
        if not isinstance(key, str):
            raise UnsafeStoreKey("store key must be a string")
        if listing and key == "":
            return self.root
        rel = key[:-1] if listing and key.endswith("/") else key
        if (not rel or "\\" in rel or "\x00" in rel or PureWindowsPath(rel).drive
                or any(part in ("", ".", "..") for part in rel.split("/"))):
            raise UnsafeStoreKey(f"noncanonical key: {key!r}")
        path = (self.root / rel).resolve()
        if self.root not in path.parents:
            raise UnsafeStoreKey(f"key leaves local store: {key!r}")
        return path

    def put_new(self, key, body, content_type):
        p = self._path(key)
        if p.exists():
            raise Exists(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive random staging names cannot follow a planted .partial symlink.
        with tempfile.NamedTemporaryFile(dir=p.parent, suffix=".partial", delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(body)
            except BaseException:
                tmp.unlink()
                raise
        try:
            os.link(tmp, p)  # atomic create-if-absent: a concurrent writer gets Exists, never an overwrite
        except FileExistsError:
            raise Exists(key)
        finally:
            tmp.unlink()

    def get(self, key):
        return self._path(key).read_bytes()

    def exists(self, key):
        return self._path(key).exists()

    def list(self, prefix):
        base = self._path(prefix, listing=True)
        if not base.exists():
            return []
        keys = []
        for p in base.rglob("*"):
            key = p.relative_to(self.root).as_posix()
            # Validate directory and dangling symlinks too, before probing their targets.
            path = self._path(key)
            if path.is_file() and not p.name.endswith(".partial"):
                keys.append(key)
        return sorted(keys)


R2_HOST_SUFFIX = ".r2.cloudflarestorage.com"


def provider_of(endpoint_url, *, emulator=False):
    """Classify R2 or allowlisted local emulators; refuse missing or other endpoints."""
    provider, _ = _s3_endpoint(endpoint_url, emulator=emulator)
    return provider


def _s3_endpoint(endpoint_url, *, emulator=False):
    """Return the provider and the endpoint URL to pass to the SDK."""
    if not endpoint_url:
        raise SystemExit("S3 API endpoint is required for s3:// targets; set --endpoint-url or ONJEON_S3_ENDPOINT")
    refused = "unsupported S3 endpoint; use HTTPS R2 or a loopback endpoint with --emulator"
    try:
        u = urlsplit(endpoint_url)
        host = u.hostname or ""
        port = u.port
    except ValueError:
        raise SystemExit(refused) from None
    # The SDK can treat a backslash as the end of the authority; urlsplit does not.
    if "\\" in u.netloc or u.username is not None:
        raise SystemExit(refused)
    # A final dot is a DNS root marker. Require an exact match for the IP literal.
    dns_host = host.removesuffix(".")
    port_suffix = "" if port is None else f":{port}"
    if dns_host.endswith(R2_HOST_SUFFIX):
        if u.scheme != "https":
            raise SystemExit("R2 endpoint must be https")
        return "r2", u._replace(netloc=dns_host + port_suffix).geturl()
    if emulator is True and u.scheme in ("http", "https") and (dns_host == "localhost" or host == "127.0.0.1"):
        # Pin the SDK authority so even localhost. never relies on host resolution.
        return "emulator", u._replace(netloc="127.0.0.1" + port_suffix).geturl()
    raise SystemExit(refused)


class S3Store:
    def __init__(self, url, endpoint_url=None, ledger=False, *, budget=None, emulator=False):
        rest = url[len("s3://"):]
        self.bucket, _, prefix = rest.partition("/")
        self.prefix = prefix.strip("/")
        endpoint_url = endpoint_url or os.environ.get("ONJEON_S3_ENDPOINT") or None
        self.provider, endpoint_url = _s3_endpoint(endpoint_url, emulator=emulator)
        import r2_budget
        # The session opens its ledger before ACTIVE is set. Use that session's
        # policy and meter from construction, including the admission requests.
        budget = budget if budget is not None else r2_budget.ACTIVE
        if self.provider == "r2" and budget is None and not ledger:
            raise SystemExit("r2 access needs a budget job (--job infra/r2/jobs/<job>.json); nothing was sent")
        kw = {}
        if self.provider == "r2":
            key, secret = os.environ.get("R2_ACCESS_KEY_ID"), os.environ.get("R2_SECRET_ACCESS_KEY")
            if ledger and os.environ.get("R2_LEDGER_ACCESS_KEY_ID"):
                key, secret = os.environ.get("R2_LEDGER_ACCESS_KEY_ID"), os.environ.get("R2_LEDGER_SECRET_ACCESS_KEY")
            if not (key and secret):  # never fall back to the AWS chain for R2
                raise SystemExit("R2 endpoint selected but R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY are not set")
            kw = {"aws_access_key_id": key, "aws_secret_access_key": secret}
        import boto3  # only needed for s3:// targets
        from botocore.config import Config
        # checksums only when we send one ourselves (SHA-256 below); keeps S3-compatible stores working
        attempts = budget.policy["per_request"]["max_attempts"] if budget else 3
        # Config.max_attempts counts retries; the policy counts the initial attempt too.
        base = {"signature_version": "s3v4", "retries": {"total_max_attempts": attempts, "mode": "standard"},
                "connect_timeout": r2_budget.CONNECT_TIMEOUT, "read_timeout": r2_budget.READ_TIMEOUT}
        if self.provider == "emulator":
            # Connect directly to the approved host and keep the bucket in the request path.
            base.update(proxies={}, s3={"addressing_style": "path"})
        try:  # botocore >= 1.36 adds default CRC checksums; older versions have neither the default nor the option
            cfg = Config(**base, request_checksum_calculation="when_required",
                         response_checksum_validation="when_required")
        except TypeError:
            cfg = Config(**base)
        # Preserve the signing region used by existing loopback emulators.
        self.s3 = boto3.client("s3", region_name="auto" if self.provider == "r2" else "ap-northeast-2",
                               endpoint_url=endpoint_url, config=cfg, **kw)
        put = self.s3.meta.service_model.operation_model("PutObject").input_shape.members
        if "IfNoneMatch" not in put:  # botocore before 1.35 cannot send a conditional put: never write unguarded
            import botocore
            raise SystemExit(f"botocore {botocore.__version__} cannot send If-None-Match on PutObject; "
                             "install boto3>=1.35 (tested with 1.43.100)")
        self.meter = budget.meter if budget else None
        if self.meter and not ledger:
            self.meter.attach(self.s3, "archive")

    def _k(self, key):
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_new(self, key, body, content_type):
        from botocore.exceptions import ClientError
        try:
            self.s3.put_object(
                Bucket=self.bucket, Key=self._k(key), Body=body, ContentType=content_type,
                IfNoneMatch="*",
                ChecksumSHA256=base64.b64encode(hashlib.sha256(body).digest()).decode(),
            )
        except ClientError as e:
            if e.response["Error"]["Code"] in ("PreconditionFailed", "ConditionalRequestConflict") \
                    or e.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 412:
                raise Exists(key)
            raise

    def get(self, key):
        r = self.s3.get_object(Bucket=self.bucket, Key=self._k(key))
        body = r["Body"]
        try:
            if not self.meter:
                return body.read()
            chunks = []
            self.meter.charge_get_bytes(0)  # an already exceeded limit permits no further read
            while True:
                remaining = self.meter.limits["get_bytes"] - self.meter.used["get_bytes"]
                # ContentLength can be absent or wrong. At the boundary, one byte distinguishes
                # EOF from an oversized body; charge that byte too and stop immediately.
                chunk = body.read(min(64 * 1024, remaining + 1))
                self.meter.charge_get_bytes(len(chunk))
                if not chunk:
                    return b"".join(chunks)
                chunks.append(chunk)
        finally:
            body.close()

    def stored_sha256(self, key):
        """HEAD (Class B): ABSENT, the SHA-256 recorded at upload, or None if it exists without one."""
        from botocore.exceptions import ClientError
        try:
            h = self.s3.head_object(Bucket=self.bucket, Key=self._k(key), ChecksumMode="ENABLED")
        except ClientError as e:
            if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return ABSENT
            raise
        c = h.get("ChecksumSHA256")
        return base64.b64decode(c).hex() if c and "-" not in c else None

    def exists(self, key, *, utc_day=None):
        from botocore.exceptions import ClientError
        try:
            response = self.s3.head_object(Bucket=self.bucket, Key=self._k(key))
            found = True
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("404", "NoSuchKey", "NotFound"):
                raise
            found, response = False, e.response
        if utc_day is not None:
            from email.utils import parsedate_to_datetime
            from r2_budget import BudgetError
            date_header = response.get("ResponseMetadata", {}).get("HTTPHeaders", {}).get("date", "")
            try:
                remote = parsedate_to_datetime(date_header)
            except (TypeError, ValueError, OverflowError):
                raise BudgetError("ledger service returned an invalid date; not admitting") from None
            if remote.tzinfo is None or remote.astimezone(dt.timezone.utc).date() != utc_day:
                raise BudgetError("local UTC date disagrees with the ledger service; not admitting")
        return found

    def list_pages(self, prefix, *, start_after=None):
        token = None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": self._k(prefix)}
            if token:
                kw["ContinuationToken"] = token
            elif start_after is not None:
                kw["StartAfter"] = self._k(start_after)
            r = self.s3.list_objects_v2(**kw)
            more = bool(r.get("IsTruncated"))
            yield [o["Key"][len(self.prefix) + 1:] if self.prefix else o["Key"] for o in r.get("Contents", [])], more
            if not more:
                return
            token = r["NextContinuationToken"]

    def list(self, prefix):
        return sorted(key for page, _ in self.list_pages(prefix) for key in page)


def describe(st, target):
    """Store label for reports: file, or provider plus bucket (never the endpoint, which names the account)."""
    if isinstance(st, S3Store):
        return f"{st.provider}:{st.bucket}" + (f"/{st.prefix}" if st.prefix else "")
    return target.split("://")[0]


def store(target, endpoint_url=None, *, emulator=False):
    if target.startswith("file://"):
        return LocalStore(target[len("file://"):])
    if target.startswith("s3://"):
        return S3Store(target, endpoint_url, emulator=emulator)
    raise SystemExit(f"target must be file:///dir or s3://bucket[/prefix], got {target}")


def store_from_args(target, args):
    return store(target, args.endpoint_url, emulator=getattr(args, "emulator", False))


def put_raw(raw, body, content_type):
    """Write the bytes under their own hash. Returns (digest, 'stored'|'already_present')."""
    digest = sha256_bytes(body)
    return digest, put_once(raw, object_key(digest), body, content_type)


class InvalidObservationExtra(ValueError):
    """Additional metadata is not an object or attempts to replace observation provenance."""


def validate_observation_extra(extra):
    if not isinstance(extra, dict):
        raise InvalidObservationExtra("observation extra must be a JSON object")
    reserved = OBSERVATION_FIELDS.intersection(extra)
    if reserved:
        raise InvalidObservationExtra("observation extra contains reserved keys: " + ", ".join(sorted(reserved)))
    return extra


def put_observation(raw, source_id, url, observed_at, digest, size, content_type, extra=None):
    extra = validate_observation_extra({} if extra is None else extra)
    if not SAFE_ID.fullmatch(source_id):
        raise SystemExit(f"source_id must match [a-z0-9_-]+: {source_id}")
    stamp = re.sub(r"[^0-9TZ]", "", observed_at)
    key = f"observations/{source_id}/{stamp}_{digest[:16]}.json"
    core = {"source_id": source_id, "url": url, "observed_at": observed_at, "sha256": digest,
            "bytes": size, "content_type": content_type, "object_key": object_key(digest)}
    rec = {**extra, **core}  # Provenance wins independently of reserved-key validation.
    # Keep historical core-first JSON ordering: immutable records compare exact bytes on rerun.
    ordered_rec = {field: rec[field] for field in (*core, *extra)}
    body = (json.dumps(ordered_rec, ensure_ascii=False, indent=2) + "\n").encode()
    return key, put_once(raw, key, body, "application/json")


def content_type_of(path, fmt):
    if fmt == "html":
        return "text/html"
    return mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def cmd_archive_samples(a):
    rows = load_samples()
    raw = store_from_args(a.raw, a)
    derived = store_from_args(a.derived, a) if a.derived else None
    results = []
    for r in rows:
        try:
            p = confined_path(a.cache, r["cache_path"])
        except UnsafeCachePath:
            results.append({"sample_id": r["sample_id"], "status": "unsafe_cache_path"})
            continue
        if not p.exists():
            results.append({"sample_id": r["sample_id"], "status": "missing_in_cache"})
            continue
        # Validate this snapshot before any write; pass the same bytes to put_raw,
        # since the cache file may change after the comparison.
        body = p.read_bytes()
        digest = sha256_bytes(body)
        if digest != r["sha256"]:
            results.append({"sample_id": r["sample_id"], "status": "hash_differs_from_samples_csv", "sha256": digest})
            continue
        ctype = content_type_of(p, r["format"])
        digest, state = put_raw(raw, body, ctype)
        extra = {"sample_id": r["sample_id"], "doc_role": r["doc_role"], "format": r["format"]}
        okey, ostate = put_observation(raw, r["sample_id"], r["url"], r["retrieved_at"], digest, len(body), ctype, extra)
        results.append({"sample_id": r["sample_id"], "sha256": digest, "object": state, "observation": ostate})
        if derived and a.derived_src:
            try:
                parent = Path(r["cache_path"]).parent
                src = confined_path(a.derived_src, parent) if parent.parts else Path(a.derived_src)
                results[-1]["derived"] = put_derived_for(derived, src, digest, r)
            except UnsafeCachePath:
                results[-1]["status"] = "unsafe_derived_path"
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all("status" not in x and x.get("object") in ("stored", "already_present") for x in results) else 1


# Extraction outputs produced in the V1 session, with the tool that produced them.
DERIVED_FILES = [
    (r".*\.layout\.txt$", "text", "poppler-pdftotext-layout@24.02.0"),
    (r".*\.raw\.txt$", "text", "poppler-pdftotext-reading-order@24.02.0"),
    (r".*\.plumber_selected\.txt$", "text", "pdfplumber@0.11.10-x1.5-y3-selected-pages"),
    (r".*\.tables\.txt$", "text", "html-table-serializer@v1-session"),
    (r".*page\.text\.txt$", "text", "html-text@v1-session"),
    (r"ocr_all\.txt$", "ocr", "tesseract@5.3.4-kor-psm3-300dpi-gray"),
    (r"ocr/.*\.txt$", "ocr", "tesseract@5.3.4-kor-psm3-300dpi-gray"),
]


def belongs_to(rel, row):
    """Is this derived file an output of this sample's original? Two samples can share a
    directory (the two KLIA pages), so the file name must start with the original's stem."""
    stem = Path(row["cache_path"]).name.split(".")[0]
    if row.get("format") == "scanned_pdf" and (rel.startswith("ocr/") or rel == "ocr_all.txt"):
        return True
    return Path(rel).name.split(".")[0] == stem


def put_derived_for(derived, src_dir, digest, row):
    done = []
    if not src_dir.exists():
        return {"outputs": 0, "manifest_sha256": None}
    for f in sorted(src_dir.rglob("*.txt")):
        rel = str(f.relative_to(src_dir))
        if not belongs_to(rel, row):
            continue
        for pat, kind, tool in DERIVED_FILES:
            if re.search(pat, rel):
                key = f"derived/{digest}/{kind}/{tool}/{rel.replace('/', '__')}"
                body = confined_path(src_dir, rel).read_bytes()
                state = put_once(derived, key, body, "text/plain; charset=utf-8")
                done.append({"key": key, "sha256": sha256_bytes(body), "state": state})
                break
    if done:
        # content-addressed manifest: outputs (key, sha256) only, no per-run state or time
        manifest = {"raw_sha256": digest, "sample_id": row["sample_id"],
                    "outputs": sorted(({"key": x["key"], "sha256": x["sha256"]} for x in done), key=lambda x: x["key"])}
        body = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        put_once(derived, f"derived/{digest}/manifests/{sha256_bytes(body)}.json", body, "application/json")
        return {"outputs": len(done), "manifest_sha256": sha256_bytes(body)}
    return {"outputs": 0, "manifest_sha256": None}


def cmd_add_observation(a):
    extra = validate_observation_extra(json.loads(a.extra) if a.extra else {})
    raw = store_from_args(a.raw, a)
    body = Path(a.file).read_bytes()
    ctype = a.content_type or content_type_of(Path(a.file), "html" if a.file.endswith(".html") else "")
    digest, state = put_raw(raw, body, ctype)
    okey, ostate = put_observation(raw, a.source_id, a.url, a.observed_at, digest, len(body), ctype, extra)
    print(json.dumps({"sha256": digest, "object": state, "observation": okey, "observation_state": ostate}, indent=2))
    return 0


def cmd_fetch(a):
    rows = load_samples()
    raw = store_from_args(a.raw, a)
    out = Path(a.out)
    for r in rows:
        dest = confined_path(out, r["cache_path"])  # before any fetch or write; a bad row aborts the restore
        key = object_key(r["sha256"])
        body = raw.get(key)
        # R2 has no bucket write-once policy: even a hash-addressed key can be overwritten.
        # Hash the downloaded bytes ourselves before touching the destination; metadata is not proof.
        digest = sha256_bytes(body)
        if digest != r["sha256"]:
            print(f"{r['sample_id']}: hash_mismatch: {key}: expected {r['sha256']}, downloaded {digest}", file=sys.stderr)
            return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
    print(f"restored originals into {out}")
    return 0


def cmd_verify(a):
    rows = load_samples()
    raw = store_from_args(a.raw, a)
    results = []
    for r in rows:
        key = object_key(r["sha256"])
        try:
            body = raw.get(key)
        except Exception as e:  # missing object or access error: report, never treat as verified
            results.append({"sample_id": r["sample_id"], "status": "not_retrievable", "detail": type(e).__name__})
            continue
        got = sha256_bytes(body)
        obs = raw.list(f"observations/{r['sample_id']}/")
        results.append({"sample_id": r["sample_id"], "status": "byte_identical" if got == r["sha256"] else "hash_mismatch",
                        "sha256_recorded": r["sha256"], "sha256_downloaded": got, "bytes": len(body),
                        "observations": len(obs)})
    summary = {}
    for x in results:
        summary[x["status"]] = summary.get(x["status"], 0) + 1
    report = {"checked_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "store": describe(raw, a.raw), "summary": summary, "results": results}
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if a.report:
        Path(a.report).write_text(text, encoding="utf-8")
    print(json.dumps(summary))
    return 0 if summary.get("byte_identical") == len(results) else 1


def cmd_copy(a):
    """Copy every key of one store into another without overwriting (local bundle -> S3)."""
    src, dst = store_from_args(a.src, a), store_from_args(a.dst, a)
    counts = {"stored": 0, "already_present": 0}
    for key in src.list(""):
        body = src.get(key)
        if key.startswith("objects/sha256/") and sha256_bytes(body) != key.rsplit("/", 1)[1]:
            raise SystemExit(f"source store corruption: {key}")
        ctype = "application/json" if key.endswith(".json") else ("text/plain; charset=utf-8" if key.endswith(".txt") else "application/octet-stream")
        counts[put_once(dst, key, body, ctype)] += 1
    print(json.dumps(counts))
    return 0


def listing_of(st):
    return {key: sha256_bytes(st.get(key)) for key in st.list("")}


def cmd_listing(a):
    """Write every key of a store with the SHA-256 of its bytes (no content), to pin a store in Git."""
    src = store_from_args(a.src, a)
    keys = listing_of(src)
    doc = {"listing_rule": "key-sha256-v1", "keys": len(keys), "objects": keys}
    Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"keys": len(keys)}))
    return 0


def cmd_verify_copy(a):
    """Download every key of the destination back and compare it with the source, byte for byte.
    Covers what verify does not: extra originals, every observation, derived outputs and manifests.
    The source is a store (--src) or a pinned listing (--expected, from the listing command).
    Keys in the destination that the source does not have (leaked objects) fail the check unless --allow-extra."""
    dst = store_from_args(a.dst, a)
    if getattr(a, "expected", None):
        expected = json.loads(Path(a.expected).read_text(encoding="utf-8"))["objects"]
        src_label = "listing"
    else:
        src = store_from_args(a.src, a)
        expected, src_label = listing_of(src), describe(src, a.src)
    src_keys, dst_keys = sorted(expected), set(dst.list(""))
    results, summary = [], {}
    for key in src_keys:
        want = expected[key]
        if key not in dst_keys:
            st, got = "missing", None
        else:
            got = sha256_bytes(dst.get(key))
            st = "byte_identical" if got == want else "hash_mismatch"
        if st == "byte_identical" and key.startswith("objects/sha256/") and got != key.rsplit("/", 1)[1]:
            st = "hash_mismatch"
        results.append({"key": key, "status": st, "sha256_source": want, "sha256_downloaded": got})
        summary[st] = summary.get(st, 0) + 1
    extra = sorted(dst_keys - set(src_keys))
    if extra:
        summary["extra_in_destination"] = len(extra)
    report = {"checked_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "source": src_label, "destination": describe(dst, a.dst),
              "summary": summary, "extra_in_destination": extra, "results": results}
    if a.report:
        Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary))
    identical = bool(src_keys) and summary.get("byte_identical", 0) == len(src_keys)
    return 0 if identical and (a.allow_extra or not extra) else 1


def add_endpoint_args(parser):
    parser.add_argument("--endpoint-url", help="S3 API endpoint for s3:// targets; defaults to ONJEON_S3_ENDPOINT")
    parser.add_argument("--emulator", action="store_true", help="allow a localhost/127.0.0.1 S3 test endpoint")


def main():
    ap = argparse.ArgumentParser()
    add_endpoint_args(ap)
    ap.add_argument("--job", help="budget job (infra/r2/jobs/*.json); required for R2 targets")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("archive-samples")
    s.add_argument("--cache", required=True)
    s.add_argument("--raw", required=True)
    s.add_argument("--derived")
    s.add_argument("--derived-src")
    s = sub.add_parser("add-observation")
    for k in ("--file", "--source-id", "--url", "--observed-at", "--raw"):
        s.add_argument(k, required=True)
    s.add_argument("--content-type")
    s.add_argument("--extra", help="JSON object of additional metadata; observation fields are reserved")
    s = sub.add_parser("fetch")
    s.add_argument("--raw", required=True)
    s.add_argument("--out", required=True)
    s = sub.add_parser("copy")
    s.add_argument("--src", required=True)
    s.add_argument("--dst", required=True)
    s = sub.add_parser("verify")
    s.add_argument("--raw", required=True)
    s.add_argument("--report")
    s = sub.add_parser("listing")
    s.add_argument("--src", required=True)
    s.add_argument("--out", required=True)
    s = sub.add_parser("verify-copy")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--src")
    g.add_argument("--expected", help="pinned listing JSON (key -> sha256) instead of a source store")
    s.add_argument("--dst", required=True)
    s.add_argument("--report")
    s.add_argument("--allow-extra", action="store_true",
                   help="report keys only present in the destination but do not fail on them")
    a = ap.parse_args()
    return with_budget(a.job, a.endpoint_url, lambda: run(a), emulator=a.emulator)


def boto_errors():
    """botocore's exception bases; empty when botocore is not installed (file:// targets never need it)."""
    try:
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:
        return ()
    return (BotoCoreError, ClientError)


def with_budget(job, endpoint_url, fn, *, emulator=False):
    """Run fn inside a budget session when a job is given; always settle; print the usage."""
    import r2_budget
    outcome, code = "error", 1
    session = None
    settlement_code = 0
    try:
        if job:
            session = r2_budget.start_archive(job, endpoint_url, emulator=emulator)
        code = fn()
        outcome = "ok" if code == 0 else f"exit_{code}"
    except Conflict as e:
        print(f"conflict: {e}", file=sys.stderr)
        outcome, code = "conflict", 3
    except UnsafeCachePath as e:
        print(f"unsafe cache_path: {e}", file=sys.stderr)
        outcome, code = "unsafe_cache_path", 1
    except UnsafeStoreKey as e:
        print(f"unsafe store key: {e}", file=sys.stderr)
        outcome, code = "unsafe_store_key", 1
    except InvalidObservationExtra as e:
        print(f"invalid observation extra: {e}", file=sys.stderr)
        outcome, code = "invalid_observation_extra", 1
    except r2_budget.BudgetError as e:
        print(str(e), file=sys.stderr)
        outcome, code = "budget_stop", 4
    except Exception as e:
        if not isinstance(e, boto_errors()):
            raise
        # Type only: a botocore message and traceback carry the endpoint URL (R2 account id).
        print(f"storage error: {type(e).__name__} (message and endpoint withheld)", file=sys.stderr)
        outcome, code = "storage_error", 5
    finally:
        if session is not None:
            settlement_code = r2_budget.finish_cli(outcome)
    return code or settlement_code


def run(a):
    return {"archive-samples": cmd_archive_samples, "add-observation": cmd_add_observation,
            "fetch": cmd_fetch, "copy": cmd_copy, "verify": cmd_verify,
            "verify-copy": cmd_verify_copy, "listing": cmd_listing}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
