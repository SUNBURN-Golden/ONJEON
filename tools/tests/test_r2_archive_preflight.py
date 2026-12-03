"""Audit 9 CLI regressions using the real admission, hash chain, reservation and settlement paths."""
import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from unittest import mock

import test_r2_checkpoint as fixture

b, sa, base = fixture.b, fixture.sa, fixture.base


class ArchivePreflight(fixture.LedgerFixture):
    def setUp(self):
        super().setUp()
        job = json.loads(self.job_path.read_text())
        job["run_profiles"]["status"] = base.PER_RUN
        self.job_path.write_text(json.dumps(job))
        self.archive = sa.LocalStore(self.root / "archive")
        self.archive.put_new(base.KEY, base.BODY, "application/octet-stream")
        self.report = self.root / "verification.json"
        start = partial(b.start, ledger_store=self.ledger_store, policy_path=self.policy_path, gate_dir=self.gate_dir)
        self.enterContext(mock.patch.object(b, "start", side_effect=start))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.err = self.enterContext(redirect_stderr(io.StringIO()))

    def verify(self):
        args = ["source_archive.py", "--job", str(self.job_path), "verify-copy", "--dst", self.archive.root.as_uri(),
                "--expected", str(self.listing), "--report", str(self.report)]
        with mock.patch.object(sys, "argv", args):
            return sa.main()

    def budget_cli(self, cmd):
        with mock.patch.object(sys, "argv", ["r2_budget.py", cmd, "--job", str(self.job_path)]):
            return b.main()

    def collide(self, attempts):
        # Commit a different, hash-chained record at each attempted settlement's sequence.
        put = self.ledger_store.put_new
        collisions = []

        def raced(key, body, content_type):
            if key.startswith(b.LEDGER_PREFIX) and len(collisions) < attempts:
                competitor = json.loads(body)
                if competitor["kind"] == "settlement":
                    collisions.append(key)
                    competitor["reservation_seq"] = -1
                    put(key, json.dumps(competitor).encode(), content_type)
            return put(key, body, content_type)

        self.enterContext(mock.patch.object(self.ledger_store, "put_new", side_effect=raced))
        return collisions

    def test_successful_verify_recovers_from_one_collision(self):
        collisions = self.collide(1)
        self.assertEqual(self.verify(), 0)
        self.assertEqual(len(collisions), 1)
        self.assertEqual(self.fresh().read()[0][-1]["reservation_seq"], 1)

    def test_successful_verify_exits_four_when_both_settlement_attempts_lose(self):
        collisions = self.collide(2)
        self.assertEqual(self.verify(), 4)
        self.assertEqual(json.loads(self.report.read_text())["summary"], {"byte_identical": 1})
        self.assertEqual(len(collisions), 2)
        self.assertIn("settlement_failed", self.err.getvalue())
        ledger = self.fresh()
        _, used = ledger.usage(ledger.read()[0], "t", base.MONTH, ledger.admissions(), base.ADMISSION)
        self.assertEqual(used, {d: base.PER_RUN[d] + base.ADMISSION[d] for d in b.DIMENSIONS})

    def test_verify_mismatch_preserves_exit_one_when_settlement_fails(self):
        (self.archive.root / base.KEY).write_bytes(b"corrupt")
        self.collide(2)
        self.assertEqual(self.verify(), 1)
        self.assertEqual(json.loads(self.report.read_text())["summary"], {"hash_mismatch": 1})
        self.assertIn("settlement_failed", self.err.getvalue())

    def test_archive_exception_survives_failed_settlement(self):
        self.collide(2)
        original = ValueError("archive workload")
        with mock.patch.object(sa, "cmd_verify_copy", side_effect=original), self.assertRaises(ValueError) as raised:
            self.verify()
        self.assertIs(raised.exception, original)
        self.assertIn("settlement_failed", self.err.getvalue())

    def test_control_clis_exit_four_after_successful_work_with_failed_settlement(self):
        for cmd in ("status", "checkpoint", "audit"):
            with self.subTest(cmd=cmd):
                collisions = self.collide(2)
                self.assertEqual(self.budget_cli(cmd), 4)
                self.assertEqual(len(collisions), 2)
                self.assertIn("settlement_failed", self.err.getvalue().splitlines()[-1])

    def test_audit_failure_survives_failed_settlement(self):
        self.collide(2)
        original = b.BudgetError("original audit failure")
        with mock.patch.object(b, "audit_checkpoints", side_effect=original), self.assertRaises(b.BudgetError) as raised:
            self.budget_cli("audit")
        self.assertIs(raised.exception, original)
        self.assertIn("settlement_failed", self.err.getvalue())
        self.assertEqual(self.fresh().read()[0][-1]["outcome"], "error")

    def test_exact_threshold_uses_one_admission_then_rotates_before_next_verify(self):
        self.runs(40)  # 80 records, no checkpoint due yet
        self.assertEqual(self.verify(), 0)
        self.assertEqual(self.ledger_store.list(b.CHECKPOINT_PREFIX), [])
        self.assertEqual(len(self.ledger.admissions()), 1)
        verify_copy = sa.cmd_verify_copy

        def verify_after_settlement(args):
            ledger = self.fresh()
            records, _ = ledger.read()
            self.assertEqual(ledger.base_seq, 82)
            maintenance, settlement, workload = records
            self.assertEqual(maintenance["checkpoint_seq"], 82)
            self.assertEqual((settlement["reservation_seq"], settlement["run_id"], settlement["outcome"]),
                             (maintenance["seq"], maintenance["run_id"], "ok"))
            self.assertEqual(workload, b.ACTIVE.reservation)
            return verify_copy(args)

        with mock.patch.object(sa, "cmd_verify_copy", side_effect=verify_after_settlement):
            self.assertEqual(self.verify(), 0)
        self.assertEqual(len(self.ledger.admissions()), 3)
        self.assertEqual(b.audit_checkpoints(self.fresh())["records"], 86)

    def test_failed_checkpoint_save_stops_before_verification_at_full_segment(self):
        self.runs(50)
        with mock.patch.object(b, "write_checkpoint", side_effect=b.BudgetError("write failed")):
            self.assertEqual(self.verify(), 4)
        self.assertFalse(self.report.exists())
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)
        self.assertEqual(self.verify(), 0)
        self.assertEqual(b.audit_checkpoints(self.fresh())["last_checkpoint_seq"], 100)

    def test_minimum_put_profile_can_rotate_and_verify(self):
        job = json.loads(self.job_path.read_text())
        job["run_profiles"]["verify"]["put_bytes"] = 24_576
        self.job_path.write_text(json.dumps(job))
        self.runs(41)
        self.assertEqual(self.verify(), 0)
        self.assertEqual(b.audit_checkpoints(self.fresh())["last_checkpoint_seq"], 82)
        self.assertEqual(len(self.ledger.admissions()), 2)

    def test_reservation_race_with_unsettled_checkpoint_repeats_preflight(self):
        self.runs(2)
        put = self.ledger_store.put_new

        def compete(key, body, content_type):
            if key == f"{b.LEDGER_PREFIX}0000000005.json":
                ledger = self.fresh()
                records, prev = ledger.read()
                b.write_checkpoint(ledger, known=(records, prev), require_settlement=True)
                winner = dict(json.loads(body), run_id="maintenance", checkpoint_seq=4)
                put(key, json.dumps(winner).encode(), content_type)
            return put(key, body, content_type)

        verify = sa.cmd_verify_copy

        def after_settlement(args):
            ledger = self.fresh()
            records, _ = ledger.read()
            self.assertFalse(b.pending_checkpoint(ledger.base, records))
            self.assertEqual(records[-1], b.ACTIVE.reservation)
            self.assertEqual(records[-2]["outcome"], "ok")
            return verify(args)

        with mock.patch.object(self.ledger_store, "put_new", side_effect=compete), \
                mock.patch.object(sa, "cmd_verify_copy", side_effect=after_settlement):
            self.assertEqual(self.verify(), 0)

    def test_checkpoint_advanced_between_base_and_tail_reads_stops_work(self):
        self.runs(2)
        segment = b.Ledger._segment_keys
        winner = self.fresh()
        records, prev = winner.read()

        def competing_list(ledger, limit):
            b.write_checkpoint(winner, known=(records, prev), require_settlement=True)
            winner.append({"kind": "reservation", "checkpoint_seq": 4, "run_id": "other",
                           "job_id": "t", "at": b.stamp(), "amounts": base.PER_RUN}, 4, prev)
            return segment(ledger, limit)

        with mock.patch.object(b.Ledger, "_segment_keys", competing_list):
            self.assertEqual(self.verify(), 4)
        self.assertIn("checkpoint advanced", self.err.getvalue())
        self.assertFalse(self.report.exists())
        self.assertEqual(len(self.fresh().read()[0]), 1)

    def test_unsettled_checkpoint_stops_work_and_a_new_invocation_settles_before_verifying(self):
        self.runs(41)
        self.collide(2)
        self.assertEqual(self.verify(), 4)
        self.assertFalse(self.report.exists())
        ledger = self.fresh()
        records, _ = ledger.read()
        self.assertTrue(b.pending_checkpoint(ledger.base, records))
        self.assertEqual(len(ledger.admissions()), 1)
        self.assertEqual(self.verify(), 0)
        records, _ = ledger.read()
        self.assertFalse(b.pending_checkpoint(ledger.base, records))
        self.assertEqual(len(ledger.admissions()), 3)
        self.assertEqual([r["kind"] for r in records], ["reservation", "settlement", "reservation", "settlement"])

    def test_checkpoint_saved_but_not_confirmed_is_settled_on_retry(self):
        self.runs(41)
        original_get = self.ledger_store.get

        def fail_checkpoint_readback(key):
            if key == f"{b.CHECKPOINT_PREFIX}0000000000.next.json":
                raise OSError("read-back failed")
            return original_get(key)

        with mock.patch.object(self.ledger_store, "get", side_effect=fail_checkpoint_readback):
            self.assertEqual(self.verify(), 4)
        self.assertFalse(self.report.exists())
        self.assertIn("unreadable", self.err.getvalue())
        ledger = self.fresh()
        self.assertEqual(ledger.read()[0], [])
        self.assertTrue(b.pending_checkpoint(ledger.base, []))
        self.assertEqual(self.verify(), 0)
        records, _ = ledger.read()
        self.assertEqual(ledger.base_seq, 82)  # settle against the existing checkpoint
        self.assertEqual(records[0]["checkpoint_seq"], 82)
        self.assertEqual(records[1]["reservation_seq"], records[0]["seq"])
        self.assertFalse(b.pending_checkpoint(ledger.base, records))

    def test_final_monthly_admission_may_rotate_but_cannot_start_work(self):
        self.runs(41)
        job = json.loads(self.job_path.read_text())
        job["admissions_per_month"] = 1
        self.job_path.write_text(json.dumps(job))
        self.assertEqual(self.verify(), 4)
        self.assertFalse(self.report.exists())
        self.assertEqual(len(self.ledger.admissions()), 1)
        records, _ = self.fresh().read()
        self.assertEqual([r["kind"] for r in records], ["reservation", "settlement"])
        self.assertEqual(records[-1]["outcome"], "ok")

    def test_31_days_of_three_verifications_use_96_admissions_and_preserve_job_totals(self):
        self.write_policy(per_month_global=96, class_a=10**7)
        self.write_job(admissions_per_month=96, class_a=10**7, put_bytes=10**9)
        self.policy, self.job = self.load()
        self.ledger = self.fresh()
        self.runs(41, month="2025-12")  # first verification is already due for rotation
        for day in range(1, 32):
            with mock.patch.object(b, "now_utc", return_value=base.NOW.replace(day=day)):
                for _ in range(3):
                    self.assertEqual(self.verify(), 0)
        ledger = self.fresh()
        tail, _ = ledger.read()
        admissions = ledger.admissions()
        self.assertEqual(len(admissions), 96)
        self.assertEqual(len(ledger.checkpoints()), 3)
        full, _ = self.fresh().read(full=True)
        for month in (base.MONTH, "2026-02"):
            args = ("t", month, admissions, base.ADMISSION)
            self.assertEqual(ledger.usage(tail, *args, ledger.base), ledger.usage(full, *args))
        global_feb, job_feb = ledger.usage(tail, "t", "2026-02", admissions, base.ADMISSION, ledger.base)
        self.assertEqual(global_feb["class_a"], 0)
        self.assertEqual(job_feb, ledger.usage(tail, "t", base.MONTH, admissions, base.ADMISSION, ledger.base)[1])
        self.assertGreater(job_feb["class_a"], 0)


class DailyAdmissions(base.Fixture):
    def test_initial_job_rejects_daily_capacity_offline(self):
        job = b.ROOT / "infra/r2/jobs/initial-119.json"
        with mock.patch.object(b, "start") as start:
            for runs, required in ((1, 32), (3, 96)):
                argv = ["r2_budget.py", "daily-admissions", "--job", str(job), "--runs-per-day", str(runs)]
                with self.subTest(runs=runs), mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(b.main(), 4)
                    self.assertEqual(json.loads(out.getvalue()),
                                     {"workload_runs": 31 * runs, "checkpoint_runs": required - 31 * runs,
                                      "required_admissions": required, "job_admissions_per_month": 20,
                                      "global_admissions_per_month": 100})
            start.assert_not_called()

    def test_exact_capacity_and_global_shortfall(self):
        self.write_job(admissions_per_month=32, class_a=1000)
        argv = ["r2_budget.py", "daily-admissions", "--job", str(self.job_path), "--runs-per-day", "1"]
        for cap, code in ((32, 0), (31, 4)):
            self.write_policy(per_month_global=cap)
            with self.subTest(cap=cap), mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()), \
                    mock.patch.object(b, "load_policy", return_value=b.load_policy(self.policy_path)):
                self.assertEqual(b.main(), code)

    def test_invalid_daily_rate_is_rejected(self):
        argv = ["r2_budget.py", "daily-admissions", "--job", str(self.job_path), "--runs-per-day", "0"]
        with mock.patch.object(sys, "argv", argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            b.main()
        self.assertEqual(err.exception.code, 2)
