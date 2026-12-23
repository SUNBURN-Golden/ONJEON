"""Spend limits (tools/r2_budget.py): run control, admission, reservation ledger, settlement, meter.

Ledger logic runs on a local write-once store; end-to-end runs use an in-process S3 stub (s3_stub.py)
that logs every HTTP request, so the tests compare what the server received with what the ledger
recorded. What must hold:
- before any read, a run is admitted by a durable record; every request it makes before reserving
  is bounded by the admission limits; an admission whose run never settles counts against the caps,
  so a refused run that is repeated is paid for each time;
- once the month's admissions are used up, a run stops after two HEADs (none on a machine that has
  seen the closure); a second run on the same machine is refused without any request;
- a reservation counts in full until its run settles; a settlement counts the worst case of its own
  write (every attempt), so a retried settlement never under-reports;
- a ledger that cannot be listed, read or verified stops the run; every request outside the job or
  over a limit is refused before it is sent.
"""
import hashlib
import io
import json
import os
import signal
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import r2_budget as b  # noqa: E402
import source_archive as sa  # noqa: E402

try:
    import boto3  # noqa: F401
    from botocore.stub import Stubber
    _model = boto3.client("s3", region_name="auto", aws_access_key_id="k",
                          aws_secret_access_key="s").meta.service_model
    HAVE_BOTO = "IfNoneMatch" in _model.operation_model("PutObject").input_shape.members
except ImportError:
    HAVE_BOTO = False

R2 = "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com"
FAKE = {"R2_ACCESS_KEY_ID": "k" * 32, "R2_SECRET_ACCESS_KEY": "s" * 64}
EMU = {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing"}
BODY = b"pinned original"
KEY = sa.object_key(hashlib.sha256(BODY).hexdigest())
NOW = datetime(2026, 1, 9, 12, tzinfo=timezone.utc)
MONTH = NOW.strftime("%Y-%m")
ADMISSION = {"put_bytes": 12288, "get_bytes": 100000, "class_a": 8, "class_b": 110, "retries": 3, "seconds": 120}
PER_RUN = {"put_bytes": 40000, "get_bytes": 200000, "class_a": 30, "class_b": 200, "retries": 12, "seconds": 600}


class Fixture(unittest.TestCase):
    def setUp(self):
        # Keep expected months and ledger/session timestamps on the same clock,
        # even if the real UTC month changes after this module was imported.
        clock = mock.patch.object(b, "now_utc", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.gate_dir = self.root / "gate"
        listing = self.root / "listing.json"
        listing.write_text(json.dumps({"listing_rule": "key-sha256-v1", "keys": 1,
                                       "objects": {KEY: hashlib.sha256(BODY).hexdigest()}}))
        self.listing = listing
        self.policy_path = self.root / "policy.json"
        self.write_policy()
        self.job_path = self.root / "job.json"
        self.write_job()
        self.ledger_store = sa.LocalStore(self.root / "ledger")

    def write_policy(self, per_month_global=0, max_runs_per_hour=1000, **caps):
        c = {"put_bytes": 10**9, "get_bytes": 10**9, "class_a": 1000, "class_b": 10**6, "retries": 1000,
             "seconds": 10**6}
        c.update(caps)
        self.policy_path.write_text(json.dumps({
            "ledger_bucket": "ledger", "caps": c,
            "per_request": {"max_object_bytes": 1024, "max_attempts": 3, "reserve_attempts": 2,
                            "max_ledger_records": 100},
            "admission": {"limits": ADMISSION, "per_month_global": per_month_global},
            "local_gate": {"max_runs_per_hour": max_runs_per_hour}}))

    def write_job(self, admissions_per_month=0, **caps):
        jc = {"put_bytes": 10**7, "get_bytes": 10**8, "class_a": 90, "class_b": 10**5, "retries": 10**3,
              "seconds": 10**5}  # class_a is the dimension the tests exhaust
        jc.update(caps)
        self.job_path.write_text(json.dumps({
            "job_id": "t", "admissions_per_month": admissions_per_month,
            "buckets": {"raw": {"listing": str(self.listing), "listing_sha256": b.sha256_file(self.listing)}},
            "job_caps": jc, "run_profiles": {"verify": PER_RUN}}))

    def tearDown(self):
        b.ACTIVE = None
        self.tmp.cleanup()

    def load(self):
        policy = b.load_policy(self.policy_path)
        return policy, b.load_job(self.job_path, policy)

    def reserve(self, store=None, run_id="run", admissions=()):
        policy, job = self.load()
        return b.reserve(b.Ledger(store or self.ledger_store, policy), policy, job, run_id, MONTH, list(admissions))

    def settle(self, ledger, rec, run_id, **amounts):
        count, prev = ledger.tail()
        a = {d: 0 for d in b.DIMENSIONS}
        a.update(amounts)
        ledger.append({"kind": "settlement", "job_id": "t", "run_id": run_id, "reservation_seq": rec["seq"],
                       "at": b.stamp(), "amounts": a}, count, prev)


class StatusCli(Fixture):
    def run_cli(self):
        return b.main()

    def cli(self):
        return mock.patch.object(sys, "argv", ["r2_budget.py", "status", "--job", str(self.job_path)])

    @unittest.skipUnless(HAVE_BOTO, "requires botocore")
    def test_storage_errors_withhold_endpoint_and_message(self):
        from botocore.exceptions import ClientError, EndpointConnectionError
        errors = [EndpointConnectionError(endpoint_url=R2),
                  ClientError({"Error": {"Code": "AccessDenied", "Message": R2}}, "ListObjectsV2")]
        for phase in ("start", "read"):
            for error in errors:
                with self.subTest(phase=phase, error=type(error).__name__):
                    session = mock.Mock()
                    if phase == "read":
                        session.ledger.read.side_effect = error
                    out, err = io.StringIO(), io.StringIO()
                    with self.cli(), redirect_stdout(out), redirect_stderr(err), \
                            mock.patch.object(b, "start", side_effect=error if phase == "start" else None,
                                              return_value=session), \
                            mock.patch.object(b, "finish", return_value=None) as finish:
                        self.assertEqual(self.run_cli(), 5)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn(f"storage error: {type(error).__name__} (message and endpoint withheld)",
                                  err.getvalue())
                    for sensitive in (R2, R2.split("//")[1].split(".")[0], "Traceback", "AccessDenied"):
                        self.assertNotIn(sensitive, out.getvalue() + err.getvalue())
                    self.assertEqual(finish.call_count, int(phase == "read"))

    def test_budget_refusal_keeps_exit_code(self):
        error = b.BudgetError("test limit")
        with self.cli(), mock.patch.object(b, "start", side_effect=error), \
                mock.patch.object(b, "finish") as finish, self.assertRaises(b.BudgetError) as cm:
            self.run_cli()
        self.assertIs(cm.exception, error)
        self.assertEqual(cm.exception.code, 4)
        finish.assert_not_called()

    def test_unexpected_error_is_not_hidden(self):
        with self.cli(), mock.patch.object(b, "start", side_effect=ValueError("invalid fixture")), \
                self.assertRaisesRegex(ValueError, "invalid fixture"):
            self.run_cli()

    def test_success_preserves_status_json_and_settlement(self):
        self.write_policy(per_month_global=1)
        self.write_job(admissions_per_month=1)
        doc = json.loads(self.job_path.read_text())
        doc["run_profiles"]["status"] = PER_RUN
        self.job_path.write_text(json.dumps(doc))
        start = b.start
        out, err = io.StringIO(), io.StringIO()
        with self.cli(), redirect_stdout(out), redirect_stderr(err), \
                mock.patch.object(b, "start", side_effect=lambda path, endpoint, **kwargs: start(
                    path, **kwargs, ledger_store=self.ledger_store, policy_path=self.policy_path,
                    gate_dir=self.gate_dir)):
            self.assertEqual(self.run_cli(), 0)
        status = json.loads(out.getvalue())
        self.assertEqual(status["records"], 1)
        self.assertEqual(status["month"], MONTH)
        self.assertEqual(status["admissions_this_month"], 1)
        summary = json.loads(err.getvalue().removeprefix("budget "))
        self.assertEqual(summary["settlement"], 2)
        records, _ = b.Ledger(self.ledger_store, b.load_policy(self.policy_path)).read()
        self.assertEqual(records[-1]["outcome"], "ok")
        self.assertIsNone(b.ACTIVE)


class Reservation(Fixture):
    def test_fixture_keeps_reservations_in_one_month_across_utc_rollover(self):
        with mock.patch.object(b.dt, "datetime", wraps=datetime) as wall_clock:
            wall_clock.now.side_effect = [
                datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
                datetime(2027, 1, 1, tzinfo=timezone.utc),
            ]
            first, _, _ = self.reserve(run_id="r1")
            second, _, _ = self.reserve(run_id="r2")
        self.assertEqual(b.month_of(first["at"]), MONTH)
        self.assertEqual(b.month_of(second["at"]), MONTH)
        policy, _ = self.load()
        records, _ = b.Ledger(self.ledger_store, policy).read()
        glob, job = b.Ledger.usage(records, "t", MONTH)
        self.assertEqual(glob["class_a"], 60)
        self.assertEqual(job["class_a"], 60)

    def test_reservation_is_written_before_work(self):
        rec, _, remaining = self.reserve()
        self.assertEqual((rec["seq"], rec["kind"], rec["amounts"]["class_a"]), (1, "reservation", 30))
        self.assertEqual(remaining["class_a"], 1000 - 30)

    def test_reruns_stop_at_the_job_cap(self):
        for i in range(3):
            self.reserve(run_id=f"r{i}")
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("job t", str(cm.exception))
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 3)

    def test_global_cap_applies_across_jobs(self):
        self.write_policy(class_a=45)
        self.reserve()
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("global class_a", str(cm.exception))

    def test_reservations_leave_room_for_the_admissions_still_allowed(self):
        self.write_job(admissions_per_month=3)  # 3 x 8 class A must stay free: 90 - 24 = 66 -> 2 runs
        self.reserve(run_id="r1")
        self.reserve(run_id="r2")
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve(run_id="r3")
        self.assertIn("admission room", str(cm.exception))

    def test_settlement_returns_unused_allowance_only_up_to_the_reservation(self):
        policy, job = self.load()
        ledger = b.Ledger(self.ledger_store, policy)
        rec, _, _ = b.reserve(ledger, policy, job, "r1", MONTH, [])
        self.settle(ledger, rec, "r1", class_a=2)
        rec2, _, _ = b.reserve(ledger, policy, job, "r2", MONTH, [])
        self.settle(ledger, rec2, "r2", class_a=999)  # a settlement above the reservation is capped
        records, _ = ledger.read()
        _, used = b.Ledger.usage(records, "t", MONTH)
        self.assertEqual(used["class_a"], 2 + 30)

    def test_unsettled_runs_count_in_full_and_settlements_must_match_their_run(self):
        policy, job = self.load()
        ledger = b.Ledger(self.ledger_store, policy)
        b.reserve(ledger, policy, job, "r1", MONTH, [])  # crashed: never settled
        rec2, _, _ = b.reserve(ledger, policy, job, "r2", MONTH, [])
        self.settle(ledger, rec2, "someone-else")       # wrong run id: ignored
        records, _ = ledger.read()
        _, used = b.Ledger.usage(records, "t", MONTH)
        self.assertEqual(used["class_a"], 60)

    def test_unsettled_admissions_count_at_the_admission_limits_in_every_month(self):
        admissions = [(MONTH, "t", "a1"), ("2001-01", "t", "a2"), (MONTH, "other", "a3"), (MONTH, "t", "settled")]
        records = [{"kind": "reservation", "seq": 1, "run_id": "settled", "job_id": "t", "at": f"{MONTH}-09T00:00:00Z",
                    "amounts": {d: 1 for d in b.DIMENSIONS}},
                   {"kind": "settlement", "seq": 2, "run_id": "settled", "reservation_seq": 1, "job_id": "t",
                    "amounts": {d: 1 for d in b.DIMENSIONS}}]
        glob, job = b.Ledger.usage(records, "t", MONTH, admissions, ADMISSION)
        self.assertEqual(job["class_a"], 1 + 2 * ADMISSION["class_a"])        # a1 and last month's a2
        self.assertEqual(glob["class_a"], 1 + 2 * ADMISSION["class_a"])       # a1 and a3; a2 is another month
        self.assertEqual(glob["put_bytes"], 1 + 3 * ADMISSION["put_bytes"])   # storage is all-time

    def test_parallel_run_loses_the_race_and_rechecks(self):
        self.reserve(run_id="r1")
        self.reserve(run_id="r2")  # one reservation left in the job
        policy, job = self.load()
        store = self.ledger_store
        other = {"done": False}

        class Racing:
            def list(self, prefix):
                return store.list(prefix)

            def get(self, key):
                return store.get(key)

            def put_new(self, key, body, ctype):
                if not other["done"]:  # the competing run writes the same seq first
                    other["done"] = True
                    b.reserve(b.Ledger(store, policy), policy, job, "other", MONTH, [])
                return store.put_new(key, body, ctype)

        with self.assertRaises(b.BudgetError) as cm:
            b.reserve(b.Ledger(Racing(), policy), policy, job, "run", MONTH, [])
        self.assertIn("job t", str(cm.exception))
        self.assertEqual(len(store.list(b.LEDGER_PREFIX)), 3)

    def test_lost_race_relists_admissions(self):
        """A retry reads fresh records; admissions made meanwhile must be counted too, or two racing
        runs both reserve past the cap (another job's unsettled admission counts globally)."""
        self.write_policy(class_a=65)  # 30 + 30 fits; 30 + 30 + one admission of 8 does not
        policy, job = self.load()
        store = self.ledger_store
        other = {"done": False}

        class Racing:
            def list(self, prefix):
                return store.list(prefix)

            def get(self, key):
                return store.get(key)

            def put_new(self, key, body, ctype):
                if not other["done"]:  # a competitor is admitted (other job) and reserves first
                    other["done"] = True
                    b.Ledger(store, policy).admit(dict(job, job_id="other"), "other-run", MONTH)
                    b.reserve(b.Ledger(store, policy), policy, job, "other", MONTH, [])
                return store.put_new(key, body, ctype)

        with self.assertRaises(b.BudgetError) as cm:
            b.reserve(b.Ledger(Racing(), policy), policy, job, "run", MONTH, [])
        self.assertIn("global class_a", str(cm.exception))
        self.assertEqual(len(store.list(b.LEDGER_PREFIX)), 1)  # only the competitor reserved

    def test_local_create_is_atomic(self):
        self.ledger_store.put_new("ledger/v1/x", b"a", "x")
        with self.assertRaises(sa.Exists):
            self.ledger_store.put_new("ledger/v1/x", b"b", "x")
        self.assertEqual(self.ledger_store.get("ledger/v1/x"), b"a")


class LedgerRecordCap(Fixture):
    def setUp(self):
        super().setUp()
        self.write_policy(per_month_global=100, class_a=10**7)
        self.write_job(admissions_per_month=100, class_a=10**7)
        self.policy, self.job = self.load()
        self.ledger = b.Ledger(self.ledger_store, self.policy)

    def seed(self, count):
        prev = None
        for i in range(count):
            _, prev = self.ledger.append(
                {"kind": "pre_ledger_usage", "job_id": "t", "at": b.stamp(),
                 "amounts": {d: 0 for d in b.DIMENSIONS}}, i, prev)
        return prev

    def test_99_records_allow_read_but_refuse_a_reservation(self):
        self.seed(99)
        records, _ = self.ledger.read()
        self.assertEqual(len(records), 99)
        with mock.patch.object(self.ledger_store, "get") as get, \
                mock.patch.object(self.ledger_store, "put_new") as put:
            with self.assertRaisesRegex(b.BudgetError, "99.*two slots.*checkpoint before running"):
                b.reserve(self.ledger, self.policy, self.job, "overflow", MONTH, [])
        get.assert_not_called()
        put.assert_not_called()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 99)

    def test_100_records_refuse_reservation_before_record_get_or_put(self):
        self.seed(100)
        with mock.patch.object(self.ledger_store, "get", wraps=self.ledger_store.get) as get, \
                mock.patch.object(self.ledger_store, "put_new") as put:
            with self.assertRaisesRegex(b.BudgetError, "100.*>= 100"):
                b.reserve(self.ledger, self.policy, self.job, "overflow", MONTH, [])
        get.assert_not_called()
        put.assert_not_called()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)

    def test_append_refuses_records_101_and_102_before_put(self):
        prev = self.seed(100)
        with mock.patch.object(self.ledger_store, "put_new") as put:
            for count in (100, 101):
                with self.subTest(next_seq=count + 1):
                    with self.assertRaisesRegex(b.BudgetError, "checkpoint before writing"):
                        self.ledger.append({"kind": "settlement"}, count, prev)
        put.assert_not_called()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)

    def test_append_cap_is_checkpoint_relative_even_for_recovery(self):
        self.seed(50)
        b.write_checkpoint(self.ledger)
        self.ledger.load_base()
        _, prev = self.ledger.read()
        for count in range(50, 150):
            _, prev = self.ledger.append({"kind": "pre_ledger_usage", "job_id": "t",
                                          "at": b.stamp(), "amounts": {}}, count, prev)
        with mock.patch.object(self.ledger_store, "put_new") as put:
            for recovery in (False, True):
                self.ledger.over_limit_ok = recovery
                for kind in ("reservation", "settlement"):
                    with self.subTest(recovery=recovery, kind=kind):
                        with self.assertRaisesRegex(b.BudgetError, "100.*>= 100"):
                            self.ledger.append({"kind": kind}, 150, prev)
        put.assert_not_called()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 150)

    def test_tail_reads_the_cap_but_append_cannot_extend_it(self):
        """tail() reports the true tail for settlement; append() is the write guard that stops the
        101st record, so an ordinary ledger can never pass 100 records after the last checkpoint."""
        prev = self.seed(100)
        count, tail_prev = self.ledger.tail()
        self.assertEqual((count, tail_prev), (100, prev))
        with mock.patch.object(self.ledger_store, "put_new") as put:
            with self.assertRaisesRegex(b.BudgetError, "checkpoint before writing"):
                self.ledger.append({"kind": "settlement"}, count, tail_prev)
        put.assert_not_called()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)

    def test_session_at_98_records_reserves_and_settles_to_100(self):
        self.seed(98)
        session = b.Session(self.job_path, ledger_store=self.ledger_store,
                            policy_path=self.policy_path, gate_dir=self.gate_dir)
        session.open()
        try:
            self.assertEqual(session.reservation["seq"], 99)
        finally:
            settled = session.settle("ok")
        self.assertEqual(settled["seq"], 100)
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)

    def test_race_for_last_pair_rechecks_cap_before_retrying(self):
        self.seed(98)
        put = self.ledger_store.put_new
        won = False

        def race(key, body, ctype):
            nonlocal won
            if not won:
                won = True
                b.reserve(b.Ledger(self.ledger_store, self.policy), self.policy,
                          self.job, "winner", MONTH, [])
            return put(key, body, ctype)

        with mock.patch.object(self.ledger_store, "put_new", side_effect=race):
            with self.assertRaisesRegex(b.BudgetError, "99.*two slots.*checkpoint before running"):
                b.reserve(self.ledger, self.policy, self.job, "loser", MONTH, [])
        records, _ = self.ledger.read(full=True)
        self.assertEqual(len(records), 99)
        self.assertEqual(records[-1]["run_id"], "winner")


class FailClosed(Fixture):
    def test_shipped_policy_accepts_ledger_written_before_reservation_attempt_fix(self):
        previous_sha = "6d9e33cab2227c6d53e9838c6043b73911fc38802fe54895f6f13ce98325efc9"
        policy = b.load_policy()
        # Keep the shipped accepted policy hashes; only the fixture's genesis differs.
        policy["ledger_genesis_sha256"] = None
        old_policy = dict(policy, _sha256=previous_sha)
        b.Ledger(self.ledger_store, old_policy).append({"kind": "pre-ledger"}, 0, None)
        records, _ = b.Ledger(self.ledger_store, policy).read()
        self.assertEqual(records[0]["policy_sha256"], previous_sha)

    def test_list_failure_stops(self):
        class Broken:
            def list(self, prefix):
                raise OSError("network")
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve(Broken())
        self.assertIn("ledger list failed", str(cm.exception))

    def test_unreadable_record_stops(self):
        self.reserve()
        (self.root / "ledger/ledger/v1/0000000001.json").write_bytes(b"{not json")
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("unreadable", str(cm.exception))

    def test_deleted_record_is_a_gap(self):
        self.reserve(run_id="r1")
        self.reserve(run_id="r2")
        (self.root / "ledger/ledger/v1/0000000001.json").unlink()
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("gap", str(cm.exception))

    def test_edited_record_breaks_the_chain(self):
        self.reserve(run_id="r1")
        self.reserve(run_id="r2")
        p = self.root / "ledger/ledger/v1/0000000001.json"
        rec = json.loads(p.read_text())
        rec["amounts"]["class_a"] = 0  # someone lowers recorded usage
        p.write_text(json.dumps(rec, sort_keys=True, indent=1) + "\n")
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("chain broken", str(cm.exception))

    def test_record_under_unknown_policy_stops(self):
        self.reserve()
        self.write_policy(class_a=999)  # policy changed without listing the old hash
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("unknown policy", str(cm.exception))

    def test_emptied_or_replaced_ledger_is_refused_once_genesis_is_pinned(self):
        self.reserve()
        genesis = hashlib.sha256((self.root / "ledger/ledger/v1/0000000001.json").read_bytes()).hexdigest()
        doc = json.loads(self.policy_path.read_text())
        old_sha = b.sha256_file(self.policy_path)
        doc.update(ledger_genesis_sha256=genesis, previous_policy_sha256=[old_sha])
        self.policy_path.write_text(json.dumps(doc))
        self.reserve(run_id="r2")  # same ledger: fine
        import shutil
        shutil.rmtree(self.root / "ledger")  # someone deletes every record
        with self.assertRaises(b.BudgetError) as cm:
            self.reserve()
        self.assertIn("genesis", str(cm.exception))

    def test_profile_that_cannot_pay_for_its_control_records_is_rejected(self):
        doc = json.loads(self.job_path.read_text())
        doc["run_profiles"]["verify"]["class_a"] = 13  # needs admission 8 + tail 3 + settlement 3 = 14
        self.job_path.write_text(json.dumps(doc))
        with self.assertRaises(b.BudgetError) as cm:
            b.load_job(self.job_path, b.load_policy(self.policy_path))
        self.assertIn("class_a 13 < 14", str(cm.exception))

    def test_changed_listing_invalidates_the_job(self):
        self.listing.write_text(self.listing.read_text().replace("}}", "}, \"extra\": 1}"))
        with self.assertRaises(b.BudgetError):
            b.load_job(self.job_path)

    def test_initialised_ledger_refuses_init_without_any_request(self):
        """init-pre-ledger used to read the whole ledger before refusing, with nothing recorded."""
        with mock.patch.object(sys, "argv", ["r2_budget.py", "init-pre-ledger", "--job", str(self.job_path),
                                             "--amounts", "x.json"]), \
                mock.patch.object(sa, "S3Store", side_effect=AssertionError("no store may be created")):
            with self.assertRaises(b.BudgetError) as cm:
                b._cli()  # the repository policy pins the genesis record
        self.assertIn("nothing was sent", str(cm.exception))


class LocalGateChecks(Fixture):
    def gate(self, **kw):
        self.write_policy(**kw)
        return b.LocalGate(b.load_policy(self.policy_path), "t", self.gate_dir)

    def test_second_run_on_the_same_machine_is_refused(self):
        g1, g2 = self.gate(), self.gate()
        g1.enter()
        with self.assertRaises(b.BudgetError) as cm:
            g2.enter()
        self.assertIn("in progress", str(cm.exception))
        g1.leave()
        g2.enter()
        g2.leave()

    def test_runs_per_hour(self):
        for _ in range(2):
            g = self.gate(max_runs_per_hour=2)
            g.enter()
            g.leave()
        with self.assertRaises(b.BudgetError) as cm:
            self.gate(max_runs_per_hour=2).enter()
        self.assertIn("last hour", str(cm.exception))

    def test_remembered_closure_and_corrupt_state(self):
        g = self.gate()
        g.remember_closed("t")
        with self.assertRaises(b.BudgetError) as cm:
            self.gate().enter()
        self.assertIn("remembered", str(cm.exception))
        (self.gate_dir / "r2_gate.json").write_text("{broken")
        with self.assertRaises(b.BudgetError) as cm:
            self.gate().enter()
        self.assertIn("unreadable", str(cm.exception))


class MeterChecks(Fixture):
    def meter(self, **limits):
        policy, job = self.load()
        lim = dict(job["per_run"])
        lim.update(limits)
        return b.Meter(policy, job, lim, lim["seconds"])

    def test_only_job_operations_buckets_keys_and_bytes(self):
        m = self.meter()
        bad = [("DeleteObject", {"Bucket": "raw", "Key": KEY}, "operation"),
               ("CreateMultipartUpload", {"Bucket": "raw", "Key": KEY}, "operation"),
               ("GetObject", {"Bucket": "other", "Key": KEY}, "bucket other"),
               ("GetObject", {"Bucket": "raw", "Key": "objects/sha256/00/00/x"}, "pinned listing"),
               ("PutObject", {"Bucket": "raw", "Key": KEY, "Body": b"other bytes"}, "pinned SHA-256"),
               ("PutObject", {"Bucket": "raw", "Key": KEY, "Body": BODY, "StorageClass": "STANDARD_IA"},
                "storage class")]
        for op, params, why in bad:
            with self.assertRaises(b.BudgetError, msg=op) as cm:
                m.check_call(op, params, "archive")
            self.assertIn(why, str(cm.exception))
        m.check_call("PutObject", {"Bucket": "raw", "Key": KEY, "Body": BODY}, "archive")

    def test_no_archive_request_before_a_reservation(self):
        m = self.meter()
        m.archive_allowed = False
        with self.assertRaises(b.BudgetError) as cm:
            m.check_call("GetObject", {"Bucket": "raw", "Key": KEY}, "archive")
        self.assertIn("before a reservation", str(cm.exception))

    def test_ledger_role_is_confined(self):
        m = self.meter()
        with self.assertRaises(b.BudgetError):
            m.check_call("PutObject", {"Bucket": "ledger", "Key": "objects/x", "Body": b""}, "ledger")
        with self.assertRaises(b.BudgetError):
            m.check_call("GetObject", {"Bucket": "raw", "Key": "ledger/v1/1"}, "ledger")
        with self.assertRaises(b.BudgetError):
            m.check_call("HeadObject", {"Bucket": "ledger", "Key": "ledger/v1/1"}, "ledger")
        m.check_call("ListObjectsV2", {"Bucket": "ledger", "Prefix": "ledger/v1/"}, "ledger")
        m.check_call("HeadObject", {"Bucket": "ledger", "Key": "closed/v1/2026-10/t.json"}, "ledger")

    def test_every_attempt_is_charged_and_retries_are_capped(self):
        m = self.meter(class_b=3, retries=1)
        req = mock.Mock(body=b"")
        m.check_call("GetObject", {"Bucket": "raw", "Key": KEY}, "archive")
        m.on_send(req)
        m.on_send(req)  # botocore retry: second attempt of the same call
        self.assertEqual((m.used["class_b"], m.used["retries"]), (2, 1))
        with self.assertRaises(b.BudgetError) as cm:
            m.on_send(req)  # a second retry would exceed retries=1
        self.assertIn("retries", str(cm.exception))

    def test_class_a_and_put_bytes(self):
        m = self.meter(put_bytes=len(BODY) * 2 - 1)
        m.check_call("PutObject", {"Bucket": "raw", "Key": KEY, "Body": BODY}, "archive")
        m.on_send(mock.Mock(body=BODY, headers={}))
        self.assertEqual((m.used["class_a"], m.used["put_bytes"]), (1, len(BODY)))
        m.check_call("PutObject", {"Bucket": "raw", "Key": KEY, "Body": BODY}, "archive")
        with self.assertRaises(b.BudgetError):
            m.on_send(mock.Mock(body=BODY, headers={}))

    def test_streamed_body_is_counted_from_content_length(self):
        """Found on the emulator: botocore sent the body as a stream and bytes were counted as 0."""
        import io
        m = self.meter()
        m.check_call("PutObject", {"Bucket": "raw", "Key": KEY, "Body": BODY}, "archive")
        m.on_send(mock.Mock(body=io.BytesIO(BODY), headers={"Content-Length": str(len(BODY))}))
        self.assertEqual(m.used["put_bytes"], len(BODY))
        m.check_call("PutObject", {"Bucket": "raw", "Key": KEY, "Body": BODY}, "archive")
        with self.assertRaises(b.BudgetError) as cm:
            m.on_send(mock.Mock(body=io.BytesIO(BODY), headers={}))
        self.assertIn("size unknown", str(cm.exception))

    def test_get_bytes_and_deadline(self):
        m = self.meter(get_bytes=10)
        with self.assertRaises(b.BudgetError):
            m.charge_get_bytes(11)
        self.assertEqual(m.used["get_bytes"], 11)
        m = self.meter()
        m.start -= 601
        with self.assertRaises(b.BudgetError) as cm:
            m.check_call("GetObject", {"Bucket": "raw", "Key": KEY}, "archive")
        self.assertIn("run time", str(cm.exception))


class GetBytes(Fixture):
    """Exercise response streams independently of ContentLength and of the HTTP parser."""

    meter = MeterChecks.meter

    def store(self, body, limit, declared=None):
        st = object.__new__(sa.S3Store)
        st.bucket, st.prefix = "raw", ""
        st.meter = self.meter(get_bytes=limit)
        response = {"Body": body}
        if declared is not None:
            response["ContentLength"] = declared
        st.s3 = mock.Mock()
        st.s3.get_object.return_value = response
        return st

    def test_counts_actual_bytes_with_missing_zero_short_and_long_headers(self):
        payload = b"x" * (64 * 1024 + 7)
        for declared in (None, 0, 1, len(payload), len(payload) * 2):
            with self.subTest(declared=declared):
                body = mock.Mock(wraps=io.BytesIO(payload))
                st = self.store(body, len(payload), declared)
                self.assertEqual(st.get(KEY), payload)
                self.assertEqual(st.meter.used["get_bytes"], len(payload))
                self.assertTrue(all(0 < c.args[0] <= 64 * 1024 for c in body.read.call_args_list))
                body.close.assert_called_once_with()

    def test_over_limit_stops_after_one_extra_byte_and_counts_it(self):
        for declared in (None, 0, 1, 10**9):
            with self.subTest(declared=declared):
                body = mock.Mock(wraps=io.BytesIO(b"x" * 200000))
                st = self.store(body, 65540, declared)
                with self.assertRaisesRegex(b.BudgetError, "get_bytes read 65541 > limit 65540"):
                    st.get(KEY)
                self.assertEqual(st.meter.used["get_bytes"], 65541)
                self.assertEqual(body.read.call_args_list, [mock.call(65536), mock.call(5)])
                body.close.assert_called_once_with()

    def test_empty_body_and_zero_limit_boundary(self):
        for payload in (b"", b"x"):
            with self.subTest(payload=payload):
                body = mock.Mock(wraps=io.BytesIO(payload))
                st = self.store(body, 0)
                if payload:
                    with self.assertRaises(b.BudgetError):
                        st.get(KEY)
                else:
                    self.assertEqual(st.get(KEY), b"")
                self.assertEqual(st.meter.used["get_bytes"], len(payload))
                body.close.assert_called_once_with()

    def test_partial_reads_are_counted_and_preserved_on_stream_failure(self):
        body = mock.Mock()
        body.read.side_effect = [b"ab", b"c", OSError("stream interrupted")]
        st = self.store(body, 10, 100)
        with self.assertRaisesRegex(OSError, "stream interrupted"):
            st.get(KEY)
        self.assertEqual(st.meter.used["get_bytes"], 3)
        body.close.assert_called_once_with()

    def test_short_reads_continue_until_eof(self):
        body = mock.Mock()
        body.read.side_effect = [b"ab", b"c", b""]
        st = self.store(body, 10)
        self.assertEqual(st.get(KEY), b"abc")
        self.assertEqual(st.meter.used["get_bytes"], 3)
        body.close.assert_called_once_with()

    def test_unmetered_emulator_read_closes_body(self):
        body = mock.Mock(wraps=io.BytesIO(BODY))
        st = self.store(body, 10)
        st.meter = None
        self.assertEqual(st.get(KEY), BODY)
        body.close.assert_called_once_with()

    def test_already_exceeded_limit_permits_no_more_body_reads(self):
        body = mock.Mock(wraps=io.BytesIO(BODY))
        st = self.store(body, 0)
        st.meter.used["get_bytes"] = 1
        with self.assertRaises(b.BudgetError):
            st.get(KEY)
        body.read.assert_not_called()
        body.close.assert_called_once_with()

    @unittest.skipUnless(HAVE_BOTO, "botocore not installed")
    def test_incomplete_stream_keeps_bytes_returned_before_parser_error(self):
        from botocore.exceptions import IncompleteReadError
        from botocore.response import StreamingBody
        raw = io.BytesIO(BODY)
        st = self.store(StreamingBody(raw, len(BODY) + 1), 100, len(BODY) + 1)
        with self.assertRaises(IncompleteReadError):
            st.get(KEY)
        self.assertEqual(st.meter.used["get_bytes"], len(BODY))
        self.assertTrue(raw.closed)


@unittest.skipUnless(HAVE_BOTO, "boto3 >= 1.35 not installed")
class EndToEnd(Fixture):
    """Real botocore requests against the S3 stub; the server log is the ground truth."""

    def setUp(self):
        super().setUp()
        # These tests check request/byte accounting, not wall time. On a loaded host the stub's
        # HTTP can stall past the admission's seconds limit and fail a run for reasons unrelated
        # to what is verified here. Freeze only r2_budget's clock reference, not botocore/server
        # timeouts; the deadline tests below advance the clock explicitly.
        clock = mock.patch.object(b, "time", wraps=b.time)
        clock.start().monotonic.return_value = 1000.0
        self.addCleanup(clock.stop)
        from s3_stub import S3Stub
        self.stub = S3Stub()
        self.env = mock.patch.dict(os.environ, EMU, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.stub.stop()
        super().tearDown()

    def session(self, gate_dir=None):
        return b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                         gate_dir=gate_dir or self.gate_dir)

    def run_once(self, gate_dir):
        before = len(self.stub.log)
        with self.assertRaises(b.BudgetError) as cm:
            self.session(gate_dir).open()
        return str(cm.exception), self.stub.counts(before), self.stub.log[before:]

    def seed_ledger(self, checkpoint=False):
        policy, _ = self.load()
        self.reserve(run_id="seed")
        if checkpoint:
            b.write_checkpoint(b.Ledger(self.ledger_store, policy))
        for key in self.ledger_store.list(""):
            self.stub.objects[("ledger", key)] = self.ledger_store.get(key)

    def get_bytes_seen(self, before):
        return sum(len(self.stub.objects[(bucket, key)])
                   for kind, bucket, key, status, _ in self.stub.log[before:]
                   if kind == "get" and status == 200)

    def check_shipped_reservation_races(self, exhaust, purpose=None):
        # Use the shipped request/admission limits: the general fixture's larger
        # request allowance must not hide an unreachable reservation attempt.
        shipped = b.load_policy()
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5, class_a=1000)
        doc = json.loads(self.policy_path.read_text())
        doc["per_request"] = shipped["per_request"]
        doc["admission"]["limits"] = shipped["admission"]["limits"]
        self.policy_path.write_text(json.dumps(doc))
        job = json.loads(self.job_path.read_text())
        job["run_profiles"]["verify"]["get_bytes"] = 2000000
        self.job_path.write_text(json.dumps(job))
        attempts = shipped["per_request"]["reserve_attempts"]
        losses = attempts if exhaust else attempts - 1
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        session = b.Session(str(self.job_path), policy_path=self.policy_path,
                            gate_dir=self.gate_dir, ledger_store=store, purpose=purpose)
        put = store.put_new
        raced = 0

        def race(key, body, ctype):
            nonlocal raced
            if key.startswith(b.LEDGER_PREFIX) and raced < losses:
                # Another writer wins this sequence just before our conditional
                # PUT. The next attempt must read and verify its actual record.
                winner = json.loads(body)
                winner["run_id"] = f"winner{raced}"
                with self.stub.lock:
                    self.stub.objects[("ledger", key)] = json.dumps(winner).encode()
                raced += 1
            return put(key, body, ctype)

        before = len(self.stub.log)
        with ExitStack() as cleanup:
            with mock.patch.object(store, "put_new", side_effect=race):
                if exhaust:
                    with self.assertRaisesRegex(b.BudgetError,
                                                f"could not reserve after {attempts} attempts "):
                        session.open()
                else:
                    session.open()
                    cleanup.callback(session.settle, "ok")
                    self.assertEqual(session.reservation["seq"], attempts)
            self.assertEqual(raced, losses)
            log = self.stub.log[before:]
            writes = [entry for entry in log if entry[0] == "put" and entry[2].startswith(b.LEDGER_PREFIX)]
            self.assertEqual([entry[3] for entry in writes],
                             [412] * losses + ([] if exhaust else [200]))
            seen = self.stub.counts(before)
            guard = int(purpose == "preflight" and not exhaust)
            self.assertEqual(seen["class_a"], 5 + 3 * (attempts - 1) + guard)
            self.assertEqual(session.meter.used["class_a"], seen["class_a"])
            for dimension, actual in seen.items():
                self.assertLessEqual(actual - (guard if dimension == "class_a" else 0),
                                     shipped["admission"]["limits"][dimension], dimension)
            if guard:
                self.assertEqual(log[-1][:3], ("list", "ledger", b.CHECKPOINT_PREFIX))
            if exhaust:
                self.assertIsNone(session.reservation)
                self.assertFalse(session.meter.archive_allowed)
                # Failed reservations still have a durable admission and release the gate.
                self.assertTrue(any(key.startswith(b.ADMISSION_PREFIX) for bucket, key in self.stub.objects))
                session.gate.enter()
                session.gate.leave()

    def test_shipped_policy_reserves_on_final_attempt_within_admission(self):
        self.check_shipped_reservation_races(exhaust=False)

    def test_archive_preflight_reserves_on_final_attempt_within_admission(self):
        self.check_shipped_reservation_races(exhaust=False, purpose="preflight")

    def test_shipped_policy_reports_concurrency_when_all_reservation_attempts_lose(self):
        self.check_shipped_reservation_races(exhaust=True)

    def check_ledger_read_accounting(self, checkpoint):
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5, class_a=1000)
        self.seed_ledger(checkpoint)
        for injected in (False, True):
            with self.subTest(injected=injected, checkpoint=checkpoint):
                self.assertIsNone(b.ACTIVE)
                st = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True) if injected else None
                before = len(self.stub.log)
                s = b.start(str(self.job_path), self.stub.endpoint, emulator=True, ledger_store=st,
                            policy_path=self.policy_path, gate_dir=self.root / f"meter-{injected}")
                self.addCleanup(s._restore_alarm)
                self.addCleanup(s.gate.leave)
                try:
                    self.assertIs(s.ledger.st.meter, s.meter)
                    admission_bytes = self.get_bytes_seen(before)
                    self.assertGreater(admission_bytes, 0)
                    self.assertEqual(s.meter.used["get_bytes"], admission_bytes)
                    self.assertEqual(s.meter.limits, PER_RUN)
                    self.stub.objects[("raw", KEY)] = BODY
                    self.assertEqual(sa.S3Store("s3://raw", self.stub.endpoint, emulator=True).get(KEY), BODY)
                    self.assertEqual(s.meter.used["get_bytes"], admission_bytes + len(BODY))
                finally:
                    summary = b.finish("ok")  # clears ACTIVE before the settlement tail GET
                self.assertIsNone(b.ACTIVE)
                self.assertIsInstance(summary["settlement"], int, summary)
                seen = self.get_bytes_seen(before)
                self.assertGreater(seen, admission_bytes + len(BODY))
                rec = json.loads(self.stub.objects[("ledger", f"{b.LEDGER_PREFIX}{summary['settlement']:010d}.json")])
                self.assertEqual(rec["amounts"]["get_bytes"], seen + b.RECORD_BYTES)
                self.assertEqual(summary["used"]["get_bytes"], seen)

    def test_ledger_admission_archive_and_settlement_reads_are_charged(self):
        self.check_ledger_read_accounting(checkpoint=False)

    def test_checkpoint_admission_archive_and_settlement_reads_are_charged(self):
        self.check_ledger_read_accounting(checkpoint=True)

    def test_ledger_get_uses_policy_total_attempts_before_active_is_set(self):
        for attempts in (1, 2, 3, 4):
            for exhausted in (False, True):
                with self.subTest(attempts=attempts, exhausted=exhausted):
                    self.write_policy(per_month_global=10)
                    self.write_job(admissions_per_month=5, class_a=1000)
                    policy = json.loads(self.policy_path.read_text())
                    policy["per_request"]["max_attempts"] = attempts
                    self.policy_path.write_text(json.dumps(policy))
                    job = json.loads(self.job_path.read_text())
                    job["run_profiles"]["verify"]["seconds"] = 1200
                    self.job_path.write_text(json.dumps(job))
                    self.stub.objects.clear()
                    self.stub.faults.clear()
                    self.ledger_store = sa.LocalStore(self.root / f"seed-{attempts}-{exhausted}")
                    self.seed_ledger()
                    key = f"{b.LEDGER_PREFIX}0000000001.json"
                    failures = attempts if exhausted else attempts - 1
                    # An extra attempt after the queued 503s would get the seeded record.
                    self.stub.faults.extend([("GET", key, 503)] * failures)
                    before = len(self.stub.log)
                    s = self.session(self.root / f"retry-{attempts}-{exhausted}")
                    self.addCleanup(s._restore_alarm)
                    self.addCleanup(s.gate.leave)
                    self.assertIsNone(b.ACTIVE)
                    # Skip only retry backoff; botocore still sends every real HTTP attempt.
                    with mock.patch("botocore.endpoint.time.sleep", return_value=None):
                        if exhausted:
                            with self.assertRaisesRegex(b.BudgetError, "unreadable.*ClientError"):
                                s.open()
                        else:
                            s.open()
                    reads = [entry for entry in self.stub.log[before:]
                             if entry[:3] == ("get", "ledger", key)]
                    self.assertEqual([entry[3] for entry in reads],
                                     [503] * failures + ([] if exhausted else [200]))
                    self.assertEqual(len(reads), attempts)
                    self.assertEqual(s.ledger.st.s3.meta.config.retries["total_max_attempts"], attempts)
                    self.assertIs(s.ledger.st.meter, s.meter)
                    self.assertEqual(s.meter.used["retries"], attempts - 1)
                    self.assertEqual(s.meter.used["get_bytes"],
                                     0 if exhausted else len(self.stub.objects[("ledger", key)]))
                    for dim, actual in self.stub.counts(before).items():
                        self.assertEqual(s.meter.used[dim], actual, dim)
                    if exhausted:
                        self.assertIsNone(s.reservation)
                        self.assertFalse(s.meter.archive_allowed)
                        self.assertIsNone(s.gate._lock)
                        self.assertTrue(s.admitted)
                        admission = f"{b.ADMISSION_PREFIX}{MONTH}/{s.job['job_id']}/{s.run_id}.json"
                        self.assertEqual(set(self.stub.objects), {("ledger", key), ("ledger", admission)})
                    else:
                        self.assertIsInstance(s.settle("ok").get("seq"), int)

    def test_policy_attempts_cover_archive_and_settlement_after_active_is_cleared(self):
        for attempts in (1, 2, 4):
            with self.subTest(attempts=attempts):
                self.write_policy(per_month_global=10)
                self.write_job(admissions_per_month=5, class_a=1000)
                policy = json.loads(self.policy_path.read_text())
                policy["per_request"]["max_attempts"] = attempts
                self.policy_path.write_text(json.dumps(policy))
                job = json.loads(self.job_path.read_text())
                job["run_profiles"]["verify"]["seconds"] = 1200
                self.job_path.write_text(json.dumps(job))
                self.stub.objects.clear()
                self.stub.objects[("raw", KEY)] = BODY
                before = len(self.stub.log)
                s = b.start(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                            gate_dir=self.root / f"settlement-retry-{attempts}")
                self.addCleanup(s._restore_alarm)
                self.addCleanup(s.gate.leave)
                try:
                    archive = sa.S3Store("s3://raw", self.stub.endpoint, emulator=True)
                    self.assertEqual(archive.s3.meta.config.retries["total_max_attempts"], attempts)
                    self.stub.faults.extend([("GET", KEY, 503)] * (attempts - 1))
                    with mock.patch("botocore.endpoint.time.sleep", return_value=None):
                        self.assertEqual(archive.get(KEY), BODY)
                    reads = [entry[3] for entry in self.stub.log[before:]
                             if entry[:3] == ("get", "raw", KEY)]
                    self.assertEqual(reads, [503] * (attempts - 1) + [200])
                    self.stub.faults.extend([("PUT", f"{b.LEDGER_PREFIX}0000000002.json", 503)]
                                           * (attempts - 1))
                finally:
                    with mock.patch("botocore.endpoint.time.sleep", return_value=None):
                        summary = b.finish("ok")
                self.assertIsNone(b.ACTIVE)
                self.assertEqual(summary["settlement"], 2)
                writes = [entry[3] for entry in self.stub.log[before:]
                          if entry[:3] == ("put", "ledger", f"{b.LEDGER_PREFIX}0000000002.json")]
                self.assertEqual(writes, [503] * (attempts - 1) + [200])
                rec = json.loads(self.stub.objects[("ledger", f"{b.LEDGER_PREFIX}0000000002.json")])
                self.assertEqual(rec["includes_settlement_worst_case"], b.settlement_worst_case(s.policy))
                self.assertEqual(summary["used"]["get_bytes"], self.get_bytes_seen(before))
                self.assertEqual(rec["amounts"]["get_bytes"], summary["used"]["get_bytes"] + b.RECORD_BYTES)
                self.assertEqual(summary["used"]["retries"], 2 * (attempts - 1))
                self.assertEqual(rec["amounts"]["retries"],
                                 summary["used"]["retries"] + attempts - 1)
                for dim, actual in self.stub.counts(before).items():
                    self.assertEqual(summary["used"][dim], actual, dim)
                    self.assertGreaterEqual(rec["amounts"][dim], actual, dim)

    @mock.patch.object(b, "time", wraps=b.time)
    def test_successful_run_settles_between_meter_and_alarm_deadlines(self, clock):
        clock.monotonic.return_value = 100
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5)
        reserve = b.reserve

        def slow_reservation(*args, **kwargs):
            rec = reserve(*args, **kwargs)
            clock.monotonic.return_value += 30  # admission time precedes the reservation's alarm
            return rec

        before = len(self.stub.log)
        with mock.patch.object(b, "reserve", side_effect=slow_reservation):
            s = b.start(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                        gate_dir=self.gate_dir)
        self.addCleanup(s._restore_alarm)
        self.addCleanup(s.gate.leave)
        try:
            clock.monotonic.return_value = s.meter.start + PER_RUN["seconds"] + 1
            # The workload succeeded in the gap before SIGALRM would fire.
        finally:
            summary = b.finish("ok")
        self.assertIsNone(b.ACTIVE)
        self.assertIsNone(s.gate._lock)
        self.assertEqual(summary["settlement"], 2)
        self.assertEqual(summary["used"]["seconds"], PER_RUN["seconds"] + 1)
        rec = json.loads(self.stub.objects[("ledger", f"{b.LEDGER_PREFIX}0000000002.json")])
        self.assertEqual(rec["outcome"], "ok")
        self.assertEqual(rec["reservation_seq"], s.reservation["seq"])
        self.assertEqual(rec["amounts"]["seconds"], PER_RUN["seconds"])
        seen = self.stub.counts(before)
        for dim, count in seen.items():
            self.assertGreaterEqual(rec["amounts"][dim], count, dim)
        self.assertEqual(summary["used"]["get_bytes"], self.get_bytes_seen(before))
        self.assertGreater(summary["used"]["get_bytes"], 0)  # settlement's tail GET

    @unittest.skipUnless(hasattr(signal, "SIGALRM"), "SIGALRM not available")
    @mock.patch.object(b, "time", wraps=b.time)
    def test_timeout_still_settles_and_preserves_the_original_error(self, clock):
        clock.monotonic.return_value = 100
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5)
        s = b.start(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                    gate_dir=self.gate_dir)
        self.addCleanup(s._restore_alarm)
        self.addCleanup(s.gate.leave)
        with self.assertRaisesRegex(b.BudgetError, "run time limit 600s reached"):
            try:
                clock.monotonic.return_value = s.meter.start + PER_RUN["seconds"] + 1
                with self.assertRaisesRegex(b.BudgetError, "run time 601s exceeds limit 600s"):
                    sa.S3Store("s3://raw", self.stub.endpoint, emulator=True).get(KEY)
                signal.getsignal(signal.SIGALRM)(signal.SIGALRM, None)
            finally:
                summary = b.finish("failed")
        self.assertEqual(summary["settlement"], 2)
        self.assertEqual(summary["used"]["seconds"], 601)
        rec = json.loads(self.stub.objects[("ledger", f"{b.LEDGER_PREFIX}0000000002.json")])
        self.assertEqual(rec["outcome"], "failed")
        self.assertEqual(rec["amounts"]["seconds"], PER_RUN["seconds"])
        self.assertIsNone(b.ACTIVE)
        self.assertIsNone(s.gate._lock)
        self.assertEqual(signal.alarm(0), 0)

    def test_ledger_get_exhausts_admission_before_reservation(self):
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5, class_a=1000)
        doc = json.loads(self.policy_path.read_text())
        doc["admission"]["limits"]["get_bytes"] = 1
        self.policy_path.write_text(json.dumps(doc))
        self.seed_ledger(checkpoint=True)
        seeded = dict(self.stub.objects)
        for checkpoint in (False, True):
            for injected in (False, True):
                with self.subTest(checkpoint=checkpoint, injected=injected):
                    self.stub.objects = {k: v for k, v in seeded.items()
                                         if checkpoint or not k[1].startswith(b.CHECKPOINT_PREFIX)}
                    st = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True) if injected else None
                    s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, ledger_store=st,
                                  policy_path=self.policy_path,
                                  gate_dir=self.root / f"exhaust-{checkpoint}-{injected}")
                    self.addCleanup(s._restore_alarm)
                    self.addCleanup(s.gate.leave)
                    before = len(self.stub.log)
                    with self.assertRaisesRegex(b.BudgetError, "get_bytes read 2 > limit 1"):
                        s.open()
                    self.assertEqual(s.meter.used["get_bytes"], 2)
                    for dim, count in self.stub.counts(before).items():
                        self.assertEqual(s.meter.used[dim], count, dim)
                    reads = [key for kind, _, key, status, _ in self.stub.log[before:]
                             if kind == "get" and status == 200]
                    key = (f"{b.CHECKPOINT_PREFIX}0000000000.next.json" if checkpoint
                           else f"{b.LEDGER_PREFIX}0000000001.json")
                    self.assertEqual(reads, [key])
                    self.assertIsNone(s.reservation)
                    self.assertIsNone(s.gate._lock)
                    self.assertIsNone(b.ACTIVE)
                    self.assertTrue(s.admitted)
                    self.assertEqual(s.meter.limits, doc["admission"]["limits"])
                    self.assertEqual(len([key for bucket, key in self.stub.objects
                                          if key.startswith(b.ADMISSION_PREFIX)]), 1)
                    self.assertEqual(len([key for bucket, key in self.stub.objects
                                          if key.startswith(b.LEDGER_PREFIX)]), 1)

    @mock.patch.object(b, "time", wraps=b.time)
    def test_settlement_get_exhausts_remaining_bytes_after_active_is_cleared(self, clock):
        clock.monotonic.return_value = 100
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5, class_a=1000)
        self.seed_ledger()
        seeded = dict(self.stub.objects)
        for injected in (False, True):
            with self.subTest(injected=injected):
                clock.monotonic.return_value = 100
                self.stub.objects = dict(seeded)
                st = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True) if injected else None
                s = b.start(str(self.job_path), self.stub.endpoint, emulator=True, ledger_store=st,
                            policy_path=self.policy_path, gate_dir=self.root / f"settle-{injected}")
                self.addCleanup(s._restore_alarm)
                self.addCleanup(s.gate.leave)
                try:
                    downloaded = s.meter.used["get_bytes"]
                    self.assertGreater(downloaded, 0)
                    # Exhaust the remaining allowance before finish() reads the reservation tail.
                    s.meter.limits["get_bytes"] = downloaded
                finally:
                    clock.monotonic.return_value = s.meter.start + 601
                    summary = b.finish("ok")
                self.assertIsNone(b.ACTIVE)
                self.assertEqual(summary["settlement"], {"settlement_failed": "BudgetError"})
                self.assertEqual(summary["used"]["seconds"], 601)
                self.assertEqual(summary["used"]["get_bytes"], downloaded + 1)
                self.assertIsNone(s.gate._lock)
                records = [json.loads(raw) for (_, key), raw in self.stub.objects.items()
                           if key.startswith(b.LEDGER_PREFIX)]
                self.assertEqual(len(records), 2)  # seed and current reservation; no settlement
                self.assertTrue(all(r["kind"] == "reservation" for r in records))
                _, used = b.Ledger.usage(records, "t", MONTH)
                self.assertEqual(used["get_bytes"], 2 * PER_RUN["get_bytes"])

    def test_repeated_refused_runs_are_recorded_then_closed(self):
        """Finding 1: a run refused after reading the ledger left no trace, so repeating it was free.
        Now each refused run is admitted first and counted; when the job's admissions are used up a
        closure marker stops further runs after two HEADs, and none at all on a machine that saw it."""
        self.write_policy(per_month_global=100)
        self.write_job(admissions_per_month=4, class_a=40)  # 30 per run + 4 x 8 admission room never fits
        observed = []
        for i in range(4):
            msg, c, _log = self.run_once(self.root / f"gate{i}")  # a fresh machine each time
            self.assertIn("job t class_a", msg)
            observed.append(c)
        admissions = [k for (bk, k) in self.stub.objects if bk == "ledger" and k.startswith(b.ADMISSION_PREFIX)]
        self.assertEqual(len(admissions), 4)  # every refused run left a durable record
        self.assertIn(("ledger", f"{b.CLOSED_PREFIX}{MONTH}/t.json"), self.stub.objects)
        for c in observed:  # what each refused run really sent is within what its admission counts
            for d in ("class_a", "class_b", "put_bytes"):
                self.assertLessEqual(c[d], ADMISSION[d], d)
        policy, job = self.load()
        ledger = b.Ledger(sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True), policy)
        glob, used = b.Ledger.usage([], "t", MONTH, ledger.admissions(), ADMISSION)
        for d in ("class_a", "class_b", "put_bytes"):
            self.assertGreaterEqual(used[d], sum(c[d] for c in observed), d)
        for i in range(3):  # after closure: two HEADs, nothing else, nothing written
            msg, c, log = self.run_once(self.root / f"late{i}")
            self.assertIn("closed", msg)
            self.assertEqual([k for k, *_ in log], ["head", "head"])
        msg, c, log = self.run_once(self.root / "late0")  # this machine has seen the closure
        self.assertIn("remembered", msg)
        self.assertEqual(log, [])
        self.assertEqual(len([k for (bk, k) in self.stub.objects if k.startswith(b.ADMISSION_PREFIX)]), 4)

    def test_successful_last_admission_closes_before_reserving(self):
        for global_limit, job_limit, scope in ((3, 2, "t"), (2, 3, "_global"), (2, 2, "_global")):
            with self.subTest(global_limit=global_limit, job_limit=job_limit):
                self.stub.objects.clear()
                self.write_policy(per_month_global=global_limit)
                self.write_job(admissions_per_month=job_limit, class_a=1000)
                gate = self.root / f"last-{global_limit}-{job_limit}"
                for i in range(2):
                    before = len(self.stub.log)
                    session = self.session(gate)
                    session.open()
                    settled = session.settle("ok")
                    self.assertEqual(settled["seq"], 2 * (i + 1))
                    seen = self.stub.counts(before)
                    for d, actual in seen.items():
                        self.assertGreaterEqual(settled["amounts"][d], actual, d)
                log = self.stub.log[before:]
                close_key = f"{b.CLOSED_PREFIX}{MONTH}/{scope}.json"
                puts = [key for kind, _, key, _, _ in log if kind == "put"]
                self.assertEqual(puts[1:], [close_key, f"{b.LEDGER_PREFIX}0000000003.json",
                                          f"{b.LEDGER_PREFIX}0000000004.json"])
                # The Nth successful run wrote and remembered closure; N+1 spends no admission.
                _, _, same = self.run_once(gate)
                self.assertEqual(same, [])
                _, _, fresh = self.run_once(gate / "fresh")
                self.assertEqual([entry[0] for entry in fresh],
                                 ["head"] if scope == "_global" else ["head", "head"])
                self.assertEqual(len([k for _, k in self.stub.objects
                                      if k.startswith(b.ADMISSION_PREFIX)]), 2)
                self.assertEqual(len([k for _, k in self.stub.objects
                                      if k.startswith(b.LEDGER_PREFIX)]), 4)

    def test_last_admission_closes_before_ledger_read_failure(self):
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=1)
        self.stub.faults.append(("GET", b.CHECKPOINT_PREFIX, 403))  # checkpoint LIST
        msg, _, log = self.run_once(self.gate_dir)
        self.assertIn("ledger list failed", msg)
        close_key = f"{b.CLOSED_PREFIX}{MONTH}/t.json"
        self.assertIn(("ledger", close_key), self.stub.objects)
        close_index = next(i for i, entry in enumerate(log) if entry[:3] == ("put", "ledger", close_key))
        read_index = next(i for i, entry in enumerate(log)
                          if entry[:3] == ("list", "ledger", b.CHECKPOINT_PREFIX))
        self.assertLess(close_index, read_index)
        self.assertFalse(any(key.startswith(b.LEDGER_PREFIX) for _, key in self.stub.objects))
        _, _, late = self.run_once(self.gate_dir / "fresh")
        self.assertEqual([entry[0] for entry in late], ["head", "head"])

    def test_failed_closure_is_remembered_and_stops_before_reservation(self):
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=1)
        self.stub.faults.append(("PUT", b.CLOSED_PREFIX, 403))
        session = self.session()
        before = len(self.stub.log)
        with self.assertRaisesRegex(b.BudgetError, "closure write failed"):
            session.open()
        self.assertIsNone(session.reservation)
        self.assertFalse(session.meter.archive_allowed)
        self.assertIsNone(session.gate._lock)
        for dimension, actual in self.stub.counts(before).items():
            self.assertEqual(session.meter.used[dimension], actual, dimension)
            self.assertLessEqual(actual, ADMISSION[dimension], dimension)
        _, _, log = self.run_once(self.gate_dir)
        self.assertEqual(log, [])
        self.assertEqual(len([k for _, k in self.stub.objects if k.startswith(b.ADMISSION_PREFIX)]), 1)

    def test_job_closure_allows_other_job_until_global_cap(self):
        self.write_policy(per_month_global=2)
        self.write_job(admissions_per_month=1)
        first = self.session()
        first.open()
        self.assertEqual(first.settle("ok")["seq"], 2)
        # Share the same local gate and global ledger with a distinct job.
        doc = json.loads(self.job_path.read_text())
        doc["job_id"] = "other"
        self.job_path.write_text(json.dumps(doc))
        second = self.session()
        second.open()
        self.assertEqual(second.settle("ok")["seq"], 4)
        self.assertIn(("ledger", f"{b.CLOSED_PREFIX}{MONTH}/_global.json"), self.stub.objects)
        self.assertEqual(len([k for _, k in self.stub.objects if k.startswith(b.ADMISSION_PREFIX)]), 2)
        _, _, log = self.run_once(self.gate_dir)
        self.assertEqual(log, [])

    def test_zero_admission_cap_sends_nothing(self):
        for global_limit, job_limit in ((0, 1), (1, 0)):
            with self.subTest(global_limit=global_limit, job_limit=job_limit):
                self.write_policy(per_month_global=global_limit)
                self.write_job(admissions_per_month=job_limit)
                _, _, log = self.run_once(self.gate_dir)
                self.assertEqual(log, [])

    def test_month_rollover_allows_admission_after_successful_closure(self):
        self.write_policy(per_month_global=1)
        self.write_job(admissions_per_month=1, class_a=1000)
        for month in (1, 2):
            with mock.patch.object(b, "now_utc", return_value=datetime(2026, month, 9, tzinfo=timezone.utc)):
                session = self.session()
                session.open()
                self.assertEqual(session.settle("ok")["seq"], 2 * month)
        self.assertEqual(len([k for _, k in self.stub.objects if k.startswith(b.ADMISSION_PREFIX)]), 2)

    def test_settlement_retry_is_counted_in_the_settlement(self):
        """Finding 2: the settlement added one Class A for its own PUT; a retried PUT was missing."""
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5)
        before = len(self.stub.log)
        s = self.session()
        s.open()
        self.stub.faults.append(("PUT", f"{b.LEDGER_PREFIX}0000000002.json", 503))  # settlement's first try
        rec = s.settle("ok")
        self.assertEqual(rec.get("seq"), 2, rec)
        log = self.stub.log[before:]
        put_attempts = [x for x in log if x[0] == "put" and x[2].endswith("0000000002.json")]
        self.assertEqual([x[3] for x in put_attempts], [503, 200])  # failed once, then succeeded
        seen = self.stub.counts(before)
        for d in ("class_a", "class_b", "put_bytes"):
            self.assertGreaterEqual(rec["amounts"][d], seen[d], d)
        self.assertGreaterEqual(rec["amounts"]["retries"], 1)
        records, _ = b.Ledger(sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True), self.load()[0]).read()
        _, used = b.Ledger.usage(records, "t", MONTH)
        self.assertGreaterEqual(used["class_a"], seen["class_a"])

    def test_admitted_run_spends_within_its_admission_before_reserving(self):
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5)
        before = len(self.stub.log)
        s = self.session()
        s.open()
        seen = self.stub.counts(before)
        for d in ("class_a", "class_b", "put_bytes"):
            self.assertLessEqual(seen[d], ADMISSION[d], d)
        kinds = [k for k, *_ in self.stub.log[before:]]
        self.assertEqual(kinds[:3], ["head", "head", "put"])  # closure check, then the admission, then reads
        s.settle("ok")


@unittest.skipUnless(hasattr(signal, "SIGALRM"), "SIGALRM not available")
class AlarmHandler(Fixture):
    """The wall clock limit uses SIGALRM; settle() must give the process its previous handler back."""

    def setUp(self):
        super().setUp()
        self.write_policy(per_month_global=10)
        self.write_job(admissions_per_month=5)
        self.before = signal.getsignal(signal.SIGALRM)
        self.addCleanup(signal.signal, signal.SIGALRM, self.before)
        self.addCleanup(signal.alarm, 0)

    def session(self):
        return b.Session(str(self.job_path), policy_path=self.policy_path, gate_dir=self.gate_dir,
                         ledger_store=self.ledger_store)

    def test_settle_restores_a_previous_python_handler(self):
        def mine(signum, frame):
            pass
        signal.signal(signal.SIGALRM, mine)
        s = self.session()
        s.open()
        self.assertIsNot(signal.getsignal(signal.SIGALRM), mine)  # ours is in place during the run
        self.assertGreater(signal.alarm(0), 0)                    # and its timer is armed
        rec = s.settle("ok")
        self.assertEqual(rec.get("kind"), "settlement", rec)
        self.assertIs(signal.getsignal(signal.SIGALRM), mine)
        self.assertEqual(signal.alarm(0), 0)  # no timer left behind

    def test_settle_restores_the_default_handler(self):
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        s = self.session()
        s.open()
        s.settle("ok")
        self.assertEqual(signal.getsignal(signal.SIGALRM), signal.SIG_DFL)

    def test_settle_restores_when_the_previous_handler_was_not_set_from_python(self):
        with mock.patch.object(b.signal, "signal", wraps=signal.signal) as sig:
            s = self.session()
            s.open()
            s._prev_alarm_handler = None  # signal.signal() returns None for a C-level handler
            s.settle("ok")
        self.assertEqual(sig.call_args_list[-1].args, (signal.SIGALRM, signal.SIG_DFL))
        self.assertEqual(signal.getsignal(signal.SIGALRM), signal.SIG_DFL)

    def test_settle_restores_even_when_the_settlement_write_fails(self):
        def mine(signum, frame):
            pass
        signal.signal(signal.SIGALRM, mine)
        s = self.session()
        s.open()
        with mock.patch.object(s.ledger, "append", side_effect=OSError("down")):
            rec = s.settle("ok")
        self.assertEqual(rec, {"settlement_failed": "OSError"})
        self.assertIs(signal.getsignal(signal.SIGALRM), mine)

    @mock.patch.object(b.time, "monotonic", return_value=100)
    def test_expired_run_still_summarizes_when_settlement_write_fails(self, clock):
        s = self.session()
        self.addCleanup(s._restore_alarm)
        self.addCleanup(s.gate.leave)
        s.open()
        # Control the start too: (real_start + 601) - real_start can round below 601.
        clock.return_value = s.meter.start + 601
        with mock.patch.object(s.ledger, "append", side_effect=OSError("down")):
            rec = s.settle("ok")
            summary = s.summary()
        self.assertEqual(rec, {"settlement_failed": "OSError"})
        self.assertEqual(summary["used"]["seconds"], 601)
        records, _ = s.ledger.read()
        self.assertEqual(len(records), 1)
        _, used = b.Ledger.usage(records, "t", MONTH)
        self.assertEqual(used, PER_RUN)
        self.assertIsNone(s.gate._lock)
        self.assertIs(signal.getsignal(signal.SIGALRM), self.before)

    def test_settle_twice_does_not_clobber_a_handler_installed_after_the_first(self):
        s = self.session()
        s.open()
        s.settle("ok")
        def later(signum, frame):
            pass
        signal.signal(signal.SIGALRM, later)
        s.settle("ok")
        self.assertIs(signal.getsignal(signal.SIGALRM), later)

    def test_a_refused_open_never_touches_the_handler(self):
        def mine(signum, frame):
            pass
        signal.signal(signal.SIGALRM, mine)
        self.write_job(admissions_per_month=5, class_a=40)  # a run never fits: refused before the handler is set
        with self.assertRaises(b.BudgetError):
            self.session().open()
        self.assertIs(signal.getsignal(signal.SIGALRM), mine)

    def test_the_run_time_limit_still_fires_during_the_run(self):
        s = self.session()
        s.open()
        handler = signal.getsignal(signal.SIGALRM)
        with self.assertRaises(b.BudgetError) as cm:
            handler(signal.SIGALRM, None)
        self.assertIn("run time limit", str(cm.exception))
        s.settle("ok")


@unittest.skipUnless(HAVE_BOTO, "boto3 >= 1.35 not installed")
class StoreNeedsBudget(Fixture):
    def test_r2_without_a_job_sends_nothing(self):
        with mock.patch.dict(os.environ, FAKE, clear=False):
            with self.assertRaises(SystemExit) as cm:
                sa.S3Store("s3://raw", R2)
        self.assertIn("budget job", str(cm.exception))

    def test_metered_store_refuses_before_the_request(self):
        policy, job = self.load()
        session = mock.Mock(policy=policy, meter=b.Meter(policy, job, job["per_run"], 60))
        b.ACTIVE = session
        with mock.patch.dict(os.environ, FAKE, clear=False):
            st = sa.S3Store("s3://raw", R2)
        with Stubber(st.s3) as stub:  # no response queued: any request that got through would fail
            with self.assertRaises(b.BudgetError):
                st.s3.delete_object(Bucket="raw", Key=KEY)
            with self.assertRaises(b.BudgetError):
                st.s3.get_object(Bucket="raw", Key="not/pinned")
            stub.assert_no_pending_responses()
        self.assertEqual(session.meter.calls, 0)

    def test_trailing_dot_store_keeps_the_budget_meter(self):
        policy, job = self.load()
        session = mock.Mock(policy=policy, meter=b.Meter(policy, job, job["per_run"], 60))
        with mock.patch.object(b, "ACTIVE", session), mock.patch.dict(os.environ, FAKE):
            st = sa.S3Store("s3://raw", R2 + ".", emulator=True)
        self.addCleanup(st.s3.close)
        self.assertEqual(st.provider, "r2")
        self.assertEqual(st.s3.meta.endpoint_url, R2)
        self.assertIs(st.meter, session.meter)
        # No responses queued: reaching botocore's request layer would fail the test.
        with Stubber(st.s3) as stub:
            with self.assertRaises(b.BudgetError):
                st.s3.get_object(Bucket="raw", Key="not/pinned")
            with self.assertRaises(b.BudgetError):
                st.s3.delete_object(Bucket="raw", Key=KEY)
            stub.assert_no_pending_responses()
        self.assertEqual(session.meter.calls, 0)


if __name__ == "__main__":
    unittest.main()
