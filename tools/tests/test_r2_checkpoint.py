"""Ledger checkpoints (tools/r2_budget.py, infra/r2/checkpoint/DESIGN.md) and the bucket lock rules (O14).

What must hold:
- usage computed from a checkpoint plus the records after it equals usage computed from every record
  (settled, unsettled, stale, old months, pre-ledger, admissions of settled and unsettled runs), for
  one checkpoint and for a chain of two;
- a run's reads after a checkpoint do not grow with the ledger (one GET for the checkpoint, one per later
  record, one for the checkpoint's own last record when nothing follows it), and the record limit applies
  to the records after the checkpoint;
- a checkpoint that is malformed, from another policy or genesis, not the ledger's, or that understates
  the ledger is not trusted: runs stop, and `audit` recomputes it from the raw records;
- two checkpoint writers cannot diverge (write-once key); a checkpoint too big for the status profile is
  not written; the meter lets the ledger role touch checkpoint/ but still not HEAD it;
- a run settles correctly even when a checkpoint was written during the run;
- the lock rule file has no indefinite lock, is a proposal (nothing applied), and the checker rejects
  indefinite, unbounded or unapproved variants; nothing under infra/r2/checkpoint holds a secret.
"""
import copy
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import r2_budget as b  # noqa: E402
import source_archive as sa  # noqa: E402
import test_r2_budget as base  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent.parent
CP_DIR = ROOT / "infra/r2/checkpoint"
MONTH = base.MONTH
DIMS = b.DIMENSIONS


def amounts(**kw):
    a = {d: 0 for d in DIMS}
    a.update(kw)
    return a


class Counting(sa.LocalStore):
    """Wraps a local store and records what a run asks of it."""

    def __init__(self, st):
        super().__init__(st.root)
        self.st, self.gets, self.lists = st, [], []

    def get(self, key):
        self.gets.append(key)
        return self.st.get(key)

    def list(self, prefix):
        self.lists.append(prefix)
        return self.st.list(prefix)

    def put_new(self, key, body, ctype):
        return self.st.put_new(key, body, ctype)

    def exists(self, key):
        return self.st.exists(key)


class LedgerFixture(base.Fixture):
    def setUp(self):
        super().setUp()
        self.write_policy(per_month_global=50, class_a=10**7)
        self.write_job(admissions_per_month=50, class_a=10**7, put_bytes=10**9)
        self.policy, self.job = self.load()
        self.ledger = b.Ledger(self.ledger_store, self.policy)

    def runs(self, n, ledger=None, settle=True, first=0, at=None, job_id="t", month=MONTH):
        """n runs appended directly (reserve, then settle). Returns the run ids."""
        ledger = ledger or self.ledger
        ledger.load_base()
        count, prev = ledger.tail() if self.ledger_store.list(b.LEDGER_PREFIX) else (0, None)
        ids = []
        for i in range(first, first + n):
            run = f"run{i:04d}"
            at_i = at or f"{month}-09T00:00:{i % 60:02d}Z"
            rec, prev = ledger.append({"kind": "reservation", "job_id": job_id, "run_id": run, "at": at_i,
                                       "amounts": amounts(class_a=30, class_b=20, put_bytes=1000, get_bytes=500,
                                                          retries=2, seconds=60)}, count, prev)
            count += 1
            if settle:
                _rec, prev = ledger.append({"kind": "settlement", "job_id": job_id, "run_id": run,
                                            "reservation_seq": rec["seq"], "at": at_i,
                                            "amounts": amounts(class_a=2 + i % 5, class_b=3, put_bytes=100 + i,
                                                               get_bytes=50, seconds=5)}, count, prev)
                count += 1
            ids.append(run)
        return ids

    def fresh(self, store=None):
        return b.Ledger(store or self.ledger_store, self.policy)

    def checkpoint(self, at=None, store=None):
        led = self.fresh(store)
        out = b.write_checkpoint(led, at)
        return led, out


class Equivalence(LedgerFixture):
    """The checkpoint is a summary: it must not change what the caps see."""

    def scenario(self):
        led = self.ledger
        # pre-ledger usage first, like the real ledger, then a month long gone, then this month
        led.append({"kind": "pre_ledger_usage", "job_id": "t", "run_id": "pre-ledger", "at": "2001-01-05T00:00:00Z",
                    "amounts": amounts(put_bytes=5000, class_a=9, class_b=9, get_bytes=77, seconds=3)}, 0, None)
        self.runs(3, month="2001-01", first=0)                      # settled, old month
        self.runs(2, month=MONTH, first=10)                         # settled, this month
        self.runs(1, settle=False, month=MONTH, first=20)           # unsettled and recent
        self.runs(1, settle=False, at="2001-02-01T00:00:00Z", first=21)  # unsettled and dead for years
        self.runs(2, job_id="other", month=MONTH, first=30)         # another job
        self.runs(2, month=MONTH, first=40)
        records, _ = self.fresh().read(full=True)
        # the stale one belongs to an old month; the recent one is stamped with the real clock below
        for r in records:
            if r.get("run_id") == "run0020":
                r["at"] = f"{MONTH}-09T00:00:30Z"
        admissions = [(m, j, run) for run, m, j in [
            ("run0000", "2001-01", "t"), ("run0010", MONTH, "t"), ("run0011", MONTH, "t"), ("run0020", MONTH, "t"),
            ("run0021", "2001-02", "t"), ("run0030", MONTH, "other"), ("run0040", MONTH, "t")]]
        admissions += [(MONTH, "t", "refused1"), ("2001-01", "t", "refused2"), (MONTH, "other", "refused3"),
                       ("2001-03", "other", "refused4")]  # runs that never reserved
        return records, admissions

    def usage(self, records, month, admissions, base_cp=None):
        return b.Ledger.usage(records, "t", month, admissions, base.ADMISSION, base_cp)

    @staticmethod
    def soon_after(record):
        """A checkpoint is written shortly after the last record it covers."""
        return (b.dt.datetime.strptime(record["at"], "%Y-%m-%dT%H:%M:%SZ") + b.dt.timedelta(hours=1)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")

    def cp(self, prev_cp, records, admissions, upto, at):
        return {"month": b.month_of(at), "seq": upto, "state": b.checkpoint_state(prev_cp, records, admissions, at)}

    def test_checkpoint_plus_tail_equals_all_records(self):
        records, admissions = self.scenario()
        for read_month in (MONTH, "2099-01"):
            want = self.usage(records, read_month, admissions)
            for cut in range(1, len(records)):
                cp = self.cp(None, records[:cut], admissions, cut, self.soon_after(records[cut - 1]))
                got = self.usage(records[cut:], read_month, admissions, cp)
                self.assertEqual(got, want, f"cut {cut} read month {read_month}")

    def test_a_chain_of_two_checkpoints_equals_all_records(self):
        records, admissions = self.scenario()
        want = self.usage(records, MONTH, admissions)
        for c1 in range(1, len(records) - 2, 3):
            cp1 = self.cp(None, records[:c1], admissions, c1, self.soon_after(records[c1 - 1]))
            for c2 in range(c1 + 1, len(records), 4):
                cp2 = self.cp(cp1, records[c1:c2], admissions, c2, self.soon_after(records[c2 - 1]))
                self.assertEqual(self.usage(records[c2:], MONTH, admissions, cp2), want, (c1, c2))

    def test_months_before_the_checkpoint_are_folded_into_job_totals(self):
        records, admissions = self.scenario()
        state = b.checkpoint_state(None, records, admissions, b.stamp())
        self.assertTrue(any(t["month"] == "past" for t in state["totals"]))
        self.assertTrue(all(t["month"] in ("past", MONTH) for t in state["totals"]))
        self.assertLess(len(json.dumps(state)), b.CHECKPOINT_BYTES)

    def test_open_reservation_settles_after_the_checkpoint(self):
        self.runs(2)
        self.runs(1, settle=False, at=b.stamp(), first=5)       # run0005: open at the checkpoint
        records, prev = self.fresh().read(full=True)
        cp = self.cp(None, records, [], len(records), b.stamp())
        self.assertEqual([r["run_id"] for r in cp["state"]["open"]], ["run0005"])
        self.ledger.append({"kind": "settlement", "job_id": "t", "run_id": "run0005",
                            "reservation_seq": records[-1]["seq"], "at": b.stamp(),
                            "amounts": amounts(class_a=1)}, len(records), prev)
        after, _ = self.fresh().read(full=True)
        got = self.usage(after[len(records):], MONTH, [], cp)
        self.assertEqual(got, self.usage(after, MONTH, []))
        self.assertEqual(got[1]["class_a"], 2 + 3 + 1)           # two settled runs (2 and 3) and the late one (1)

    def test_a_late_settlement_of_a_dead_reservation_is_ignored(self):
        self.runs(1, settle=False, at="2001-02-01T00:00:00Z")
        records, _ = self.fresh().read(full=True)
        cp = self.cp(None, records, [], 1, b.stamp())
        self.assertEqual(cp["state"]["open"], [])
        late = {"kind": "settlement", "run_id": "run0000", "reservation_seq": 1, "amounts": amounts(class_a=1)}
        full = self.usage(records, MONTH, [])
        self.assertEqual(self.usage([dict(late, seq=2)], MONTH, [], cp)[1]["class_a"], 30)
        self.assertEqual(full[1]["class_a"], 30)


class Reads(LedgerFixture):
    def test_no_checkpoint_behaves_as_before(self):
        self.runs(3)
        records, _ = self.fresh().read()
        self.assertEqual(len(records), 6)
        self.runs(47, first=3)                           # exactly 100 records
        with self.assertRaises(b.BudgetError) as cm:
            self.fresh().read()
        self.assertIn("checkpoint before running", str(cm.exception))

    def test_checkpoint_then_more_records(self):
        self.runs(49)
        led, out = self.checkpoint()
        self.assertEqual(out["status"], "written")
        self.assertEqual(out["seq"], 98)
        self.runs(30, first=49)                          # records 99..158
        counting = Counting(self.ledger_store)
        led = self.fresh(counting)
        records, prev = led.read()
        self.assertEqual((led.base_seq, len(records), records[0]["seq"], records[-1]["seq"]), (98, 60, 99, 158))
        self.assertEqual(sum(k.startswith(b.LEDGER_PREFIX) for k in counting.gets), 60)
        self.assertEqual(sum(k.startswith(b.CHECKPOINT_PREFIX) for k in counting.gets), 1)
        self.assertIn(b.CHECKPOINT_PREFIX, counting.lists)
        rec, _sha, _left = b.reserve(led, self.policy, self.job, "next", MONTH, [])
        self.assertEqual(rec["seq"], 159)
        self.assertEqual(led.tail()[0], 159)

    def test_reads_do_not_grow_with_the_age_of_the_ledger(self):
        self.runs(49)
        self.checkpoint()
        self.runs(1, first=49)
        gets = []
        for extra in (0, 3):
            self.runs(extra, first=100 + extra)
            counting = Counting(self.ledger_store)
            self.fresh(counting).read()
            gets.append(len(counting.gets))
        self.assertEqual(gets[0] + 2 * 3, gets[1])       # only the records after the checkpoint cost a GET

    def test_nothing_after_the_checkpoint_costs_two_gets(self):
        self.runs(5)
        self.checkpoint()
        counting = Counting(self.ledger_store)
        led = self.fresh(counting)
        records, prev = led.read()
        self.assertEqual(records, [])
        self.assertEqual(prev, led.base["tail_sha256"])
        self.assertEqual(len(counting.gets), 2)          # the checkpoint and its last ledger record

    def test_record_limit_applies_after_the_checkpoint(self):
        self.runs(49)
        self.checkpoint()
        self.runs(50, first=49)                          # exactly 100 more records
        with self.assertRaises(b.BudgetError) as cm:
            self.fresh().read()
        self.assertIn("after the last checkpoint", str(cm.exception))

    def test_append_limit_uses_checkpoint_offset_and_audit_can_read_full_history(self):
        self.runs(49)
        self.checkpoint()                              # checkpoint covers records 1..98
        self.runs(49, first=49)                         # 98 more records
        led = self.fresh()
        records, prev = led.read()
        self.assertEqual((led.base_seq, len(records)), (98, 98))
        rec, _, _ = b.reserve(led, self.policy, self.job, "last", MONTH, [])
        self.assertEqual(rec["seq"], 197)                # 99 after checkpoint
        with self.assertRaisesRegex(b.BudgetError, "99.*two slots.*checkpoint before running"):
            b.reserve(self.fresh(), self.policy, self.job, "overflow", MONTH, [])
        count, prev = led.tail()
        last, prev = led.append({"kind": "settlement", "job_id": "t", "run_id": "last",
                                 "reservation_seq": rec["seq"], "at": b.stamp(),
                                 "amounts": amounts(class_a=1)}, count, prev)
        self.assertEqual(last["seq"], 198)               # 100 after checkpoint
        with mock.patch.object(self.ledger_store, "put_new") as put:
            with self.assertRaisesRegex(b.BudgetError, "100.*>= 100"):
                led.append({"kind": "reservation"}, 198, prev)
        put.assert_not_called()
        with self.assertRaisesRegex(b.BudgetError, "100.*>= 100"):
            self.fresh().read()
        full, _ = self.fresh().read(full=True)
        self.assertEqual(len(full), 198)
        self.assertEqual(b.audit_checkpoints(self.fresh())["records"], 198)

    def test_listing_follows_full_blocks(self):
        def fake(keys):
            class S:
                lists = []

                def list(self, prefix):
                    self.lists.append(prefix)
                    return sorted(k for k in keys if k.startswith(prefix))
            return S()
        key = lambda i: f"{b.LEDGER_PREFIX}{i:010d}.json"  # noqa: E731
        led = b.Ledger(fake([key(i) for i in range(1, 1006)]), self.policy)
        led.base, led.base_seq = {"tail_sha256": "x"}, 998
        keys = led._segment_keys()
        self.assertEqual((keys[0], keys[-1], len(keys)), (key(999), key(1005), 7))
        self.assertEqual(led.st.lists, [f"{b.LEDGER_PREFIX}0000000", f"{b.LEDGER_PREFIX}0000001"])
        led2 = b.Ledger(fake([key(i) for i in range(1, 15)]), self.policy)
        led2.base, led2.base_seq = {"tail_sha256": "x"}, 10
        self.assertEqual(len(led2._segment_keys()), 4)
        self.assertEqual(led2.st.lists, [f"{b.LEDGER_PREFIX}0000000"])

    def test_audit_preserves_session_checkpoint_offset_for_settlement(self):
        self.runs(49)
        self.checkpoint()                              # checkpoint at 98
        self.runs(30, first=49)                         # tail at 158, 60 after checkpoint
        session = b.Session(self.job_path, ledger_store=self.ledger_store,
                            policy_path=self.policy_path, gate_dir=self.gate_dir)
        session.open()
        try:
            result = b.audit_checkpoints(session.ledger)
            self.assertEqual(result["records"], 159)
            self.assertEqual(session.ledger.base_seq, 98)
        finally:
            settled = session.settle("ok")
        self.assertEqual(settled["seq"], 160)
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 160)

    def test_listing_stops_when_the_tail_ends_at_a_block_boundary(self):
        # "Full" is judged from the block just listed, not from the accumulated keys: a tail ending at
        # seq % 1000 == 999 must still stop after the next (empty) block, not list blocks forever.
        def fake(keys):
            class S:
                lists = []

                def list(self, prefix):
                    self.lists.append(prefix)
                    return sorted(k for k in keys if k.startswith(prefix))
            return S()
        key = lambda i: f"{b.LEDGER_PREFIX}{i:010d}.json"  # noqa: E731
        led = b.Ledger(fake([key(i) for i in range(1, 2000)]), self.policy)
        led.base, led.base_seq = {"tail_sha256": "x"}, 1500
        keys = led._segment_keys()
        self.assertEqual((keys[0], keys[-1], len(keys)), (key(1501), key(1999), 499))
        self.assertEqual(led.st.lists, [f"{b.LEDGER_PREFIX}0000001", f"{b.LEDGER_PREFIX}0000002"])
        led2 = b.Ledger(fake([key(i) for i in range(1, 2000)]), self.policy)
        led2.base, led2.base_seq = {"tail_sha256": "x"}, 1999      # checkpoint at the tail itself
        self.assertEqual(led2._segment_keys(), [])
        self.assertEqual(led2.st.lists, [f"{b.LEDGER_PREFIX}0000002"])
        led3 = b.Ledger(fake([key(i) for i in range(1, 2000)]), self.policy)
        led3.base, led3.base_seq = {"tail_sha256": "x"}, 1990      # same edge with a read limit
        self.assertEqual(len(led3._segment_keys(limit=100)), 9)
        self.assertEqual(led3.st.lists, [f"{b.LEDGER_PREFIX}0000001", f"{b.LEDGER_PREFIX}0000002"])


class Distrust(LedgerFixture):
    def setUp(self):
        super().setUp()
        self.runs(5)
        self.led, _ = self.checkpoint()
        self.cp_key = f"{b.CHECKPOINT_PREFIX}0000000000.next.json"
        self.cp_path = self.ledger_store.root / self.cp_key

    def edit(self, fn):
        doc = json.loads(self.cp_path.read_text())
        fn(doc)
        self.cp_path.write_text(json.dumps(doc))

    def refuses(self, text):
        with self.assertRaises(b.BudgetError) as cm:
            self.fresh().read()
        self.assertIn(text, str(cm.exception))

    def test_good_checkpoint_is_read(self):
        self.assertEqual(self.fresh().read()[0], [])

    def test_malformed(self):
        self.cp_path.write_text("not json")
        self.refuses("not JSON")
        self.cp_path.write_text(json.dumps({"format": "x"}))
        self.refuses("malformed")

    def test_key_and_document_must_agree(self):
        # Legacy checkpoints encode the covered sequence in the key.
        self.cp_path = self.cp_path.rename(self.ledger_store.root / f"{b.CHECKPOINT_PREFIX}{10:010d}.json")
        self.edit(lambda d: d.__setitem__("seq", 9))
        self.refuses("malformed")

    def test_key_and_predecessor_must_agree(self):
        self.edit(lambda d: d.__setitem__("prev_checkpoint", {"seq": 9, "sha256": "1" * 64}))
        self.refuses("malformed")

    def test_unknown_policy(self):
        self.edit(lambda d: d.__setitem__("policy_sha256", "0" * 64))
        self.refuses("unknown policy")

    def test_genesis_pin(self):
        policy = dict(self.policy, ledger_genesis_sha256="1" * 64)
        with self.assertRaises(b.BudgetError) as cm:
            b.Ledger(self.ledger_store, policy).read()
        self.assertIn("genesis", str(cm.exception))

    def test_foreign_key_among_checkpoints(self):
        self.ledger_store.put_new(f"{b.CHECKPOINT_PREFIX}notes.txt", b"x", "text/plain")
        self.refuses("foreign key")

    def test_the_last_record_replaced_or_removed_after_the_checkpoint(self):
        last = self.ledger_store.root / f"{b.LEDGER_PREFIX}{10:010d}.json"
        original = last.read_bytes()
        last.write_bytes(original + b" ")
        self.refuses("missing or was replaced")
        last.unlink()
        self.refuses("unreadable")

    def test_a_record_after_the_checkpoint_must_chain_to_it(self):
        self.led.append({"kind": "reservation", "job_id": "t", "run_id": "x", "at": b.stamp(), "amounts": amounts()},
                        10, "f" * 64)
        self.refuses("chain broken")

    def test_checkpoint_ahead_of_the_ledger(self):
        (self.ledger_store.root / f"{b.LEDGER_PREFIX}{10:010d}.json").unlink()
        (self.ledger_store.root / f"{b.LEDGER_PREFIX}{9:010d}.json").unlink()
        self.refuses("unreadable")

    def test_audit_accepts_an_honest_chain_and_catches_an_understating_checkpoint(self):
        self.runs(5, first=5)
        self.checkpoint()                                  # second checkpoint at 20
        out = b.audit_checkpoints(self.fresh())
        self.assertEqual((out["checkpoints"], out["records"], out["last_checkpoint_seq"]), (2, 20, 20))
        second = self.ledger_store.root / f"{b.CHECKPOINT_PREFIX}0000000010.next.json"
        doc = json.loads(second.read_text())
        for t in doc["state"]["totals"]:
            t["amounts"] = [0] * len(DIMS)                 # a checkpoint that hides all usage
        second.write_text(json.dumps(doc))
        with self.assertRaises(b.BudgetError) as cm:
            b.audit_checkpoints(self.fresh())
        self.assertIn("summary differs", str(cm.exception))

    def test_audit_catches_a_broken_chain_and_a_wrong_tail(self):
        self.runs(2, first=5)
        self.checkpoint()
        second = self.ledger_store.root / f"{b.CHECKPOINT_PREFIX}0000000010.next.json"
        doc = json.loads(second.read_text())
        good = json.dumps(doc)
        doc["prev_checkpoint"]["sha256"] = "2" * 64
        second.write_text(json.dumps(doc))
        with self.assertRaises(b.BudgetError) as cm:
            b.audit_checkpoints(self.fresh())
        self.assertIn("chain broken", str(cm.exception))
        doc = json.loads(good)
        doc["tail_sha256"] = "3" * 64
        second.write_text(json.dumps(doc))
        with self.assertRaises(b.BudgetError) as cm:
            b.audit_checkpoints(self.fresh())
        self.assertIn("tail hash", str(cm.exception))


class Writing(LedgerFixture):
    def test_nothing_new_writes_nothing(self):
        self.runs(2)
        self.checkpoint()
        _, out = self.checkpoint()
        self.assertEqual(out, {"status": "nothing_new", "seq": 4})
        self.assertEqual(len(self.ledger_store.list(b.CHECKPOINT_PREFIX)), 1)

    def test_checkpoint_is_write_once_and_a_second_writer_may_agree_but_not_diverge(self):
        self.runs(3)
        first, second, third = self.fresh(), self.fresh(), self.fresh()
        stale, stale_prev = second.read()                    # both read the ledger before the first wrote
        seen, seen_prev = third.read()
        self.assertEqual(b.write_checkpoint(first)["status"], "written")
        with mock.patch.object(second, "read", return_value=(stale, stale_prev)):
            self.assertEqual(b.write_checkpoint(second)["status"], "already_present")
        liar = seen[:-1] + [dict(seen[-1], amounts=amounts(class_a=1))]   # a writer that saw other history
        with mock.patch.object(third, "read", return_value=(liar, seen_prev)):
            with self.assertRaises(b.BudgetError) as cm:
                b.write_checkpoint(third)
        self.assertIn("different checkpoint", str(cm.exception))
        self.assertEqual(len(self.ledger_store.list(b.CHECKPOINT_PREFIX)), 1)

    def test_competing_rotations_at_different_tails_share_one_successor(self):
        self.runs(40)
        self.runs(1, settle=False, first=40)
        first, second = self.fresh(), self.fresh()
        first_tail = first.read()
        self.runs(1, settle=False, first=41)
        second_tail = second.read()
        self.assertEqual([len(first_tail[0]), len(second_tail[0])], [81, 82])

        self.assertEqual(b.write_checkpoint(first, known=first_tail)["seq"], 81)
        with self.assertRaisesRegex(b.BudgetError, "checkpoint advanced during rotation"):
            b.write_checkpoint(second, known=second_tail)
        self.assertEqual(b.audit_checkpoints(self.fresh()),
                         {"checkpoints": 1, "records": 82, "last_checkpoint_seq": 81})
        self.assertEqual(b.write_checkpoint(second)["seq"], 82)
        self.assertEqual(b.audit_checkpoints(self.fresh()),
                         {"checkpoints": 2, "records": 82, "last_checkpoint_seq": 82})

    def test_a_checkpoint_too_big_for_the_profile_is_not_written(self):
        self.runs(3)
        with mock.patch.object(b, "CHECKPOINT_BYTES", 200):
            with self.assertRaises(b.BudgetError) as cm:
                b.write_checkpoint(self.fresh())
        self.assertIn("nothing was written", str(cm.exception))
        self.assertEqual(self.ledger_store.list(b.CHECKPOINT_PREFIX), [])

    def test_realistic_state_fits_with_room_to_spare(self):
        self.runs(20, month="2026-01")
        self.runs(20, month=MONTH, first=20, job_id="other")
        self.runs(10, month=MONTH, first=40, settle=False, at=b.stamp())
        out = b.write_checkpoint(self.fresh())
        self.assertLess(out["bytes"], b.CHECKPOINT_BYTES // 2)

    def test_second_checkpoint_chains_to_the_first(self):
        self.runs(2)
        led, _ = self.checkpoint()
        self.runs(2, first=2)
        led, out = self.checkpoint()
        doc = json.loads(self.ledger_store.get(f"{b.CHECKPOINT_PREFIX}0000000004.next.json"))
        self.assertEqual(doc["prev_checkpoint"]["seq"], 4)
        self.assertEqual(doc["prev_checkpoint"]["sha256"], led.base_sha)
        self.assertEqual(doc["seq"], 8)


class Lockout(LedgerFixture):
    """At the record cap the ledger used to lock for good: `checkpoint`, the command that shrinks the
    backlog, could itself neither read nor write past max_ledger_records. Only `checkpoint` sessions
    pass the cap; audits must leave the backlog small enough for checkpoint admission to succeed."""

    def session(self, purpose=None, tag="g"):
        session = b.Session(str(self.job_path), ledger_store=self.ledger_store,
                            policy_path=self.policy_path, gate_dir=self.root / tag, purpose=purpose)
        self.addCleanup(session._restore_alarm)
        self.addCleanup(session.gate.leave)
        return session

    def test_checkpoint_must_fit_admission_before_any_request(self):
        policy = json.loads(self.policy_path.read_text())
        policy["admission"]["limits"]["put_bytes"] = b.CHECKPOINT_BYTES - 1
        self.policy_path.write_text(json.dumps(policy))
        for purpose in ("checkpoint", "preflight"):
            with self.subTest(purpose=purpose), self.assertRaisesRegex(b.BudgetError, "cannot pay for a checkpoint"):
                self.session(purpose)

    def test_normal_session_stays_refused_at_the_cap(self):
        self.runs(50)                                       # records 1..100: the cap
        s = self.session()
        with self.assertRaisesRegex(b.BudgetError, "checkpoint before running"):
            s.open()
        self.assertIsNone(s.gate._lock)                     # the local lock was released
        self.assertIsNone(s.reservation)
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)
        # the refused run is still recorded: its admission counts against the month's admissions
        self.assertEqual(len(self.ledger_store.list(b.ADMISSION_PREFIX)), 1)

    def test_clock_rollback_stops_reservation_and_checkpoint_before_writing(self):
        self.runs(1, at=b.stamp())
        original, _ = self.fresh().read()
        with mock.patch.object(b, "now_utc", return_value=base.NOW.replace(hour=11)):
            for purpose in (None, "checkpoint"):
                with self.subTest(purpose=purpose):
                    s = self.session(purpose, tag=f"clock-{purpose}")
                    with self.assertRaisesRegex(b.BudgetError, "clock.*earlier than the last ledger record"):
                        s.open()
                    self.assertIsNone(s.reservation)
                    self.assertIsNone(s.gate._lock)
            with self.assertRaisesRegex(b.BudgetError, "clock.*earlier than the last ledger record"):
                self.checkpoint()
        self.assertEqual(self.fresh().read()[0], original)
        self.assertEqual(self.ledger_store.list(b.CHECKPOINT_PREFIX), [])
        self.assertEqual(len(self.ledger_store.list(b.ADMISSION_PREFIX)), 2)

    def test_clock_checks_the_record_covered_by_a_legacy_checkpoint(self):
        self.runs(1, at=b.stamp())
        ledger = self.fresh()
        records, prev = ledger.read()
        # Old writers could persist a checkpoint timestamp earlier than the record it covers.
        cp = b.build_checkpoint(ledger, records, prev, [], f"{MONTH}-09T11:00:00Z")
        self.ledger_store.put_new(f"{b.CHECKPOINT_PREFIX}0000000002.json", json.dumps(cp).encode(),
                                  "application/json")
        with mock.patch.object(b, "now_utc", return_value=base.NOW.replace(hour=11, minute=30)):
            with self.assertRaisesRegex(b.BudgetError, "clock.*earlier than the last ledger record"):
                self.session().open()
        _, out = self.checkpoint()  # an exact timestamp match is allowed
        self.assertEqual(out, {"status": "nothing_new", "seq": 2})

    def test_clock_before_checkpoint_also_stops_the_run(self):
        self.runs(1)  # both ledger records precede the rolled-back clock
        self.checkpoint()
        with mock.patch.object(b, "now_utc", return_value=base.NOW.replace(hour=11)):
            with self.assertRaisesRegex(b.BudgetError, "clock.*earlier than the checkpoint"):
                self.session().open()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 2)

    def test_unverifiable_last_timestamp_stops_reservation(self):
        self.runs(1, at="invalid")
        with self.assertRaisesRegex(b.BudgetError, "last ledger record has an invalid timestamp"):
            self.session().open()
        self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 2)

    def test_clock_rollback_at_settlement_leaves_full_reservation(self):
        s = self.session()
        s.open()
        with mock.patch.object(b, "now_utc", return_value=base.NOW.replace(hour=11)):
            self.assertEqual(s.settle("ok"), {"settlement_failed": "BudgetError"})
        records, _ = self.fresh().read()
        self.assertEqual(records, [s.reservation])
        admissions = s.ledger.admissions()
        _, used = b.Ledger.usage(records, "t", MONTH, admissions, base.ADMISSION)
        self.assertEqual(used, {dim: base.PER_RUN[dim] + base.ADMISSION[dim] for dim in DIMS})
        self.assertIsNone(s.gate._lock)

    def test_checkpoint_session_clears_a_full_ledger(self):
        self.runs(50)                                       # records 1..100, no checkpoint
        s = self.session("checkpoint")
        s.open()
        try:
            self.assertEqual(s.reservation["seq"], 101)     # persisted checkpoint frees reservation space
            out = s.checkpoint_result
            self.assertEqual((out["status"], out["seq"], out["records_summarised"]),
                             ("written", 100, 100))
        finally:
            settled = s.settle("ok")
        self.assertEqual(settled["seq"], 102)
        nxt = self.session(tag="n")
        nxt.open()
        try:
            self.assertEqual(nxt.ledger.base_seq, 100)      # checkpoint precedes the recovery reservation
            records, _ = nxt.ledger.read()                  # recovery records and own reservation follow
            self.assertEqual([r["seq"] for r in records], [101, 102, 103])
        finally:
            self.assertEqual(nxt.settle("ok")["seq"], 104)
        self.assertEqual(b.audit_checkpoints(self.fresh())["checkpoints"], 1)

    def test_checkpoint_session_at_99_persists_before_its_reservation(self):
        self.runs(49)
        self.runs(1, settle=False, first=49)                # 99 records
        s = self.session("checkpoint")
        s.open()
        try:
            self.assertEqual(s.reservation["seq"], 100)
            out = s.checkpoint_result
            self.assertEqual(out["seq"], 99)               # checkpoint precedes the run's reservation
        finally:
            settled = s.settle("ok")
        self.assertEqual(settled["seq"], 101)
        records, _ = self.fresh().read()
        self.assertEqual([r["seq"] for r in records], [100, 101])

    def test_checkpoint_session_clears_a_full_segment_after_a_checkpoint(self):
        self.runs(49)
        self.checkpoint()                                   # checkpoint covers 1..98
        self.runs(50, first=49)                             # records 99..198: full again
        with self.assertRaises(b.BudgetError):
            self.fresh().read()
        s = self.session("checkpoint")
        s.open()
        try:
            self.assertEqual(s.reservation["seq"], 199)
            out = s.checkpoint_result
            self.assertEqual((out["status"], out["seq"], out["records_summarised"]),
                             ("written", 198, 100))
        finally:
            settled = s.settle("ok")
        self.assertEqual(settled["seq"], 200)
        nxt = self.fresh()
        records, _ = nxt.read()
        self.assertEqual((nxt.base_seq, [r["seq"] for r in records]), (198, [199, 200]))
        self.assertEqual(b.audit_checkpoints(self.fresh())["checkpoints"], 2)

    def test_checkpoint_command_flow_via_start_and_finish(self):
        self.runs(50)
        s = b.start(str(self.job_path), ledger_store=self.ledger_store,
                    policy_path=self.policy_path, gate_dir=self.root / "g", purpose="checkpoint")
        try:
            self.assertTrue(s.ledger.over_limit_ok)
            self.assertEqual(s.checkpoint_result["seq"], 100)
        finally:
            summary = b.finish("ok")
        self.assertEqual(summary["settlement"], 102)
        self.assertIsNone(b.ACTIVE)

    def test_checkpoint_cli_failure_retries_and_success_write_once(self):
        self.runs(50)
        doc = json.loads(self.job_path.read_text())
        doc["run_profiles"]["status"] = dict(base.PER_RUN)
        self.job_path.write_text(json.dumps(doc))
        real_session, real_put = b.Session, self.ledger_store.put_new
        sessions = []

        def session(job_path, endpoint, _store, _policy, _gate, purpose, *, emulator):
            s = real_session(job_path, endpoint, ledger_store=self.ledger_store,
                             policy_path=self.policy_path, gate_dir=self.gate_dir, purpose=purpose,
                             emulator=emulator)
            sessions.append(s)
            return s

        def fail_checkpoint(key, body, ctype):
            if key.startswith(b.CHECKPOINT_PREFIX):
                raise OSError("checkpoint unavailable")
            return real_put(key, body, ctype)

        with mock.patch.object(b, "Session", side_effect=session), \
                mock.patch.object(b, "load_policy", return_value=self.policy), \
                mock.patch.object(sys, "argv", ["r2_budget.py", "checkpoint", "--job", str(self.job_path)]), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as stdout, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            with mock.patch.object(self.ledger_store, "put_new", side_effect=fail_checkpoint):
                for _ in range(5):
                    with self.assertRaisesRegex(b.BudgetError, "checkpoint write failed"):
                        b._cli()
                    self.assertIsNone(b.ACTIVE)
                    self.assertIsNone(sessions[-1].reservation)
                    self.assertIsNone(sessions[-1].gate._lock)
                    self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)
            self.assertEqual(b._cli(), 0)
        self.assertEqual(json.loads(stdout.getvalue())["seq"], 100)
        self.assertEqual(json.loads(stderr.getvalue().removeprefix("budget "))["settlement"], 102)
        self.assertEqual(len(self.ledger_store.list(b.CHECKPOINT_PREFIX)), 1)
        self.assertEqual(len(self.ledger_store.list(b.ADMISSION_PREFIX)), 6)
        self.assertIsNone(b.ACTIVE)
        self.assertIsNone(sessions[-1].gate._lock)

    def test_failed_checkpoint_size_check_keeps_backlog_and_reservation_unchanged(self):
        self.runs(50)
        for i in range(5):
            s = self.session("checkpoint", tag=f"oversize{i}")
            with mock.patch.object(b, "CHECKPOINT_BYTES", 1):
                with self.assertRaisesRegex(b.BudgetError, "nothing was written"):
                    s.open()
            self.assertIsNone(s.reservation)
            self.assertIsNone(s.settle("error"))
            self.assertIsNone(s.gate._lock)
            self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)
        s = self.session("checkpoint")
        s.open()
        self.assertEqual(s.checkpoint_result["seq"], 100)
        self.assertEqual(s.settle("ok")["seq"], 102)

    def test_checkpoint_reservation_race_rereads_from_the_new_base(self):
        self.runs(50)
        real_put = self.ledger_store.put_new
        raced = False

        def put(key, body, ctype):
            nonlocal raced
            if key == f"{b.LEDGER_PREFIX}{101:010d}.json" and not raced:
                raced = True
                # Another writer wins the first reservation slot after the new checkpoint.
                other = json.loads(body)
                other["run_id"] = "racing-run"
                real_put(key, json.dumps(other).encode(), ctype)
                raise sa.Exists(key)
            return real_put(key, body, ctype)

        s = self.session("checkpoint")
        with mock.patch.object(self.ledger_store, "put_new", side_effect=put):
            s.open()
        try:
            self.assertEqual(s.checkpoint_result["seq"], 101)
            self.assertEqual(s.reservation["seq"], 102)
        finally:
            self.assertEqual(s.settle("ok")["seq"], 103)
        self.assertEqual(b.audit_checkpoints(self.fresh())["checkpoints"], 2)

    def test_checkpoint_session_on_empty_or_already_summarised_ledger(self):
        for i in range(2):
            if i:
                self.checkpoint()
            s = self.session("checkpoint", tag=f"nothing{i}")
            s.open()
            try:
                self.assertEqual(s.checkpoint_result, {"status": "nothing_new", "seq": 2 * i})
                self.assertEqual(s.reservation["seq"], 2 * i + 1)
            finally:
                self.assertEqual(s.settle("ok")["seq"], 2 * i + 2)

    def test_repeated_audits_preserve_checkpoint_recovery_headroom(self):
        self.runs(45)                                      # five audits can fill the last ten slots
        for i in range(5):
            s = self.session("audit", tag=f"audit{i}")
            s.open()
            try:
                self.assertFalse(s.ledger.over_limit_ok)
                self.assertEqual(b.audit_checkpoints(s.ledger)["records"], 91 + 2 * i)
            finally:
                self.assertEqual(s.settle("ok")["seq"], 92 + 2 * i)
        for i in range(6):
            s = self.session("audit", tag=f"refused{i}")
            with self.assertRaisesRegex(b.BudgetError, "checkpoint before running"):
                s.open()
            self.assertIsNone(s.reservation)
            self.assertIsNone(s.gate._lock)
            self.assertEqual(len(self.ledger_store.list(b.LEDGER_PREFIX)), 100)
        self.assertEqual(len(self.ledger_store.list(b.ADMISSION_PREFIX)), 11)
        s = self.session("checkpoint")
        s.open()
        try:
            self.assertEqual(s.checkpoint_result["seq"], 100)
        finally:
            self.assertEqual(s.settle("ok")["seq"], 102)
        records, _ = self.fresh().read()
        self.assertEqual([r["seq"] for r in records], [101, 102])
        # Auditing full history still works after recovery, including the checkpoint itself.
        s = self.session("audit", tag="after")
        s.open()
        try:
            out = b.audit_checkpoints(s.ledger)
            self.assertEqual((out["records"], out["last_checkpoint_seq"]), (103, 100))
        finally:
            self.assertEqual(s.settle("ok")["seq"], 104)

    def test_over_limit_flag_is_scoped_to_recovery_ledgers(self):
        self.runs(50)
        flagged = b.Ledger(self.ledger_store, self.policy, over_limit_ok=True)
        records, prev = flagged.read()
        self.assertEqual(len(records), 100)
        with mock.patch.object(self.ledger_store, "put_new") as put:
            with self.assertRaisesRegex(b.BudgetError, "checkpoint before writing"):
                flagged.append({"kind": "reservation"}, 100, prev)
        put.assert_not_called()
        with self.assertRaisesRegex(b.BudgetError, "checkpoint before running"):
            self.fresh().read()
        with mock.patch.object(self.ledger_store, "put_new") as put:
            with self.assertRaisesRegex(b.BudgetError, "checkpoint before writing"):
                self.fresh().append({"kind": "settlement"}, 100, prev)
        put.assert_not_called()

    def test_recovery_session_still_obeys_the_budget_caps(self):
        self.runs(50)                                       # the flag lifts the record cap, not the money caps
        doc = json.loads(self.policy_path.read_text())
        doc["previous_policy_sha256"] = [b.sha256_file(self.policy_path)]
        doc["caps"]["class_a"] = 10
        self.policy_path.write_text(json.dumps(doc))
        s = self.session("checkpoint")
        with self.assertRaisesRegex(b.BudgetError, "global class_a"):
            s.open()
        self.assertIsNone(s.gate._lock)


class MeterAndProfiles(LedgerFixture):
    def test_ledger_role_may_touch_checkpoints_but_not_head_them(self):
        policy, job = self.load()
        m = b.Meter(policy, job, job["per_run"], 600)
        m.check_call("GetObject", {"Bucket": "ledger", "Key": f"{b.CHECKPOINT_PREFIX}{1:010d}.json"}, "ledger")
        m.check_call("ListObjectsV2", {"Bucket": "ledger", "Prefix": b.CHECKPOINT_PREFIX}, "ledger")
        m.check_call("PutObject", {"Bucket": "ledger", "Key": f"{b.CHECKPOINT_PREFIX}{1:010d}.json", "Body": b"{}"},
                     "ledger")
        with self.assertRaises(b.BudgetError):
            m.check_call("HeadObject", {"Bucket": "ledger", "Key": f"{b.CHECKPOINT_PREFIX}{1:010d}.json"}, "ledger")
        with self.assertRaises(b.BudgetError):
            m.check_call("GetObject", {"Bucket": "ledger", "Key": "checkpoints/v1/x"}, "ledger")

    def test_shipped_status_profile_can_pay_for_a_checkpoint_write(self):
        policy = b.load_policy()
        job = b.load_job(str(ROOT / "infra/r2/jobs/initial-119.json#status"), policy)
        need = (policy["admission"]["limits"]["put_bytes"] + b.settlement_worst_case(policy)["put_bytes"]
                + b.CHECKPOINT_BYTES)
        self.assertGreaterEqual(job["per_run"]["put_bytes"], need)
        self.assertGreaterEqual(policy["admission"]["limits"]["put_bytes"], b.CHECKPOINT_BYTES)
        self.assertGreaterEqual(job["per_run"]["put_bytes"], b.profile_minimum(policy)["put_bytes"])
        self.assertLessEqual(policy["admission"]["limits"]["class_a"] + 3 + 1, job["per_run"]["class_a"])


@unittest.skipUnless(base.HAVE_BOTO, "boto3>=1.35 needed")
class EndToEnd(base.Fixture):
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
        self.env = mock.patch.dict(os.environ, base.EMU, clear=False)
        self.env.start()
        self.write_policy(per_month_global=50, class_a=10**7)
        self.write_job(admissions_per_month=50, class_a=10**7, put_bytes=10**9)

    def tearDown(self):
        self.env.stop()
        self.stub.stop()
        super().tearDown()

    def run_session(self, n, checkpoint=False, tag="g"):
        out = []
        for i in range(n):
            s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                          gate_dir=self.root / f"{tag}{i}")
            s.open()
            if checkpoint:
                out.append(b.write_checkpoint(s.ledger))
            s.settle("ok")
        return out

    def ledger_gets(self, before):
        return [x[2] for x in self.stub.log[before:] if x[0] == "get" and x[3] == 200 and x[2].startswith(b.LEDGER_PREFIX)]

    def test_runs_after_a_checkpoint_read_only_what_follows_it(self):
        self.run_session(8)                                    # records 1..16
        out = self.run_session(1, checkpoint=True, tag="c")    # reservation 17, checkpoint 17, settlement 18
        self.assertEqual(out[0]["status"], "written")
        self.assertEqual(out[0]["seq"], 17)
        before = len(self.stub.log)
        self.run_session(1, tag="n")
        gets = self.ledger_gets(before)
        self.assertTrue(all(int(g[-15:-5]) > 17 for g in gets), gets)   # nothing at or before the checkpoint
        self.assertLessEqual(len(gets), 4)

    def test_settlement_after_a_checkpoint_written_during_the_run(self):
        self.run_session(3)
        s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path, gate_dir=self.root / "g")
        s.open()
        out = b.write_checkpoint(s.ledger)
        rec = s.settle("ok")
        self.assertEqual((out["seq"], rec["seq"]), (7, 8))
        led = b.Ledger(sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True), s.policy)
        records, _ = led.read()
        self.assertEqual([r["seq"] for r in records], [8])
        _, used = b.Ledger.usage(records, "t", MONTH, [], base.ADMISSION, led.base)
        self.assertLess(used["class_a"], 4 * base.PER_RUN["class_a"])      # settled runs count what they measured
        self.assertEqual(b.audit_checkpoints(led)["checkpoints"], 1)

    def test_meter_charges_the_checkpoint_write(self):
        self.run_session(2)
        s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path, gate_dir=self.root / "g")
        s.open()
        before_put = s.meter.snapshot()["put_bytes"]
        out = b.write_checkpoint(s.ledger)
        self.assertEqual(s.meter.snapshot()["put_bytes"] - before_put, out["bytes"])
        s.settle("ok")

    def seed_full_ledger(self, runs=50, run_month=None):
        """Seed a synthetic history, including backlogs written before the append guard."""
        policy, _ = self.load()
        policy["per_request"]["max_ledger_records"] = 2 * runs
        led = b.Ledger(self.ledger_store, policy)
        prev = None
        for i in range(runs):
            month = run_month(i) if run_month else MONTH
            run, at = f"seed{i:03d}", f"{month}-09T00:{i // 60:02d}:{i % 60:02d}Z"
            rec, prev = led.append({"kind": "reservation", "job_id": "t", "run_id": run, "at": at,
                                    "amounts": {d: 1 for d in b.DIMENSIONS}}, 2 * i, prev)
            _s, prev = led.append({"kind": "settlement", "job_id": "t", "run_id": run,
                                   "reservation_seq": rec["seq"], "at": at,
                                   "amounts": {d: 1 for d in b.DIMENSIONS}}, 2 * i + 1, prev)
        for key in self.ledger_store.list(""):
            self.stub.objects[("ledger", key)] = self.ledger_store.get(key)

    def test_checkpoint_session_at_the_cap_stays_metered_and_clears_it(self):
        self.write_policy(per_month_global=50, class_a=10**7)
        self.write_job(admissions_per_month=50, class_a=10**7)
        doc = json.loads(self.job_path.read_text())
        doc["run_profiles"]["verify"]["class_b"] = 400    # the recovery run reads the whole backlog
        self.job_path.write_text(json.dumps(doc))
        self.seed_full_ledger()
        original = dict(self.stub.objects)
        before = len(self.stub.log)
        s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                      gate_dir=self.root / "g", purpose="checkpoint")
        s.open()
        # every request before the reservation still fits the admission limits: 2 HEADs + 100 record
        # GETs + checkpoint GET of class B, 3 LISTs + 3 PUTs of class A
        self.assertEqual((s.meter.used["class_a"], s.meter.used["class_b"]), (6, 103))
        for d in ("class_a", "class_b"):
            self.assertLessEqual(s.meter.used[d], base.ADMISSION[d], d)
        out = s.checkpoint_result
        self.assertEqual(out["seq"], 100)
        rec = s.settle("ok")
        self.assertEqual(rec["seq"], 102)
        self.assertEqual(rec["reservation_seq"], 101)
        # 102 is retained history, not a 102-record backlog: the checkpoint
        # must be stored and verified before the two recovery records are sent.
        log = self.stub.log[before:]
        cp_key = f"{b.CHECKPOINT_PREFIX}0000000000.next.json"
        reservation_key = f"{b.LEDGER_PREFIX}0000000101.json"
        positions = [next(i for i, entry in enumerate(log)
                          if entry[:4] == (kind, "ledger", key, 200))
                     for kind, key in (("put", cp_key), ("get", cp_key), ("put", reservation_key))]
        self.assertEqual(positions, sorted(positions))
        records, _ = b.Ledger(sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True), s.policy).read()
        self.assertEqual([r["seq"] for r in records], [101, 102])
        self.assertEqual(sum(key.startswith(b.LEDGER_PREFIX) for bucket, key in self.stub.objects), 102)
        for key, raw in original.items():
            self.assertEqual(self.stub.objects[key], raw)
        for d in ("class_a", "class_b", "put_bytes"):
            self.assertLessEqual(s.meter.used[d], s.meter.limits[d], d)
        before2 = len(self.stub.log)
        s2 = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                       gate_dir=self.root / "n")
        s2.open()
        self.assertEqual(s2.ledger.base_seq, 100)
        s2.settle("ok")
        # an ordinary run reads the two recovery records and its own reservation tail
        self.assertEqual(len(self.ledger_gets(before2)), 3)

    def test_checkpoint_cli_recovers_legacy_102_record_backlog(self):
        self.seed_full_ledger(runs=51)
        job = json.loads(self.job_path.read_text())
        job["run_profiles"]["status"] = dict(base.PER_RUN)
        self.job_path.write_text(json.dumps(job))
        args = ["--endpoint-url", self.stub.endpoint, "checkpoint", "--job", str(self.job_path)]
        before = len(self.stub.log)
        with mock.patch.dict(os.environ, {"ONJEON_GATE_DIR": str(self.gate_dir)}), \
                mock.patch.object(b, "load_policy", return_value=b.load_policy(self.policy_path)), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as stdout, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            with mock.patch.object(sys, "argv", ["r2_budget.py", *args]):
                with self.assertRaisesRegex(SystemExit, "--emulator"):
                    b.main()
            self.assertEqual(len(self.stub.log), before)
            with mock.patch.object(sys, "argv", ["r2_budget.py", "--emulator", *args]):
                self.assertEqual(b.main(), 0)
        self.assertEqual(json.loads(stdout.getvalue())["seq"], 102)
        self.assertEqual(json.loads(stderr.getvalue().removeprefix("budget "))["settlement"], 104)
        policy = b.load_policy(self.policy_path)
        ledger = b.Ledger(sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True), policy)
        records, _ = ledger.read()
        self.assertEqual((ledger.base_seq, [r["seq"] for r in records]), (102, [103, 104]))

    def test_verify_copy_cli_sends_first_archive_request_after_checkpoint_settlement(self):
        self.seed_full_ledger()
        self.stub.objects[("raw", base.KEY)] = base.BODY
        argv = ["source_archive.py", "--emulator", "--endpoint-url", self.stub.endpoint, "--job", str(self.job_path),
                "verify-copy", "--expected", str(self.listing), "--dst", "s3://raw"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.dict(os.environ, {"ONJEON_GATE_DIR": str(self.gate_dir)}), \
                mock.patch.object(b, "load_policy", return_value=b.load_policy(self.policy_path)), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(sa.main(), 0)
        self.assertEqual(json.loads(out.getvalue()), {"byte_identical": 1})
        maintenance, workload = [json.loads(line.removeprefix("budget ")) for line in err.getvalue().splitlines()]
        self.assertEqual((maintenance["checkpoint"]["seq"], maintenance["settlement"], workload["settlement"]),
                         (100, 102, 104))
        self.assertNotIn("checkpoint", workload)
        events = [entry[:3] for entry in self.stub.log]
        checkpoint = f"{b.CHECKPOINT_PREFIX}0000000000.next.json"
        ordered = [events.index(("put", "ledger", checkpoint)), events.index(("get", "ledger", checkpoint))]
        ordered.extend(events.index(("put", "ledger", f"{b.LEDGER_PREFIX}{seq:010d}.json")) for seq in (101, 102, 103))
        ordered.append(next(i for i, (_, bucket, _) in enumerate(events) if bucket == "raw"))
        self.assertEqual(ordered, sorted(ordered))

    def large_admission_history(self):
        # A legacy checkpoint at 960 leaves an 82-record tail on both sides of 1000.
        def month_for(i):
            year, month = divmod(i // 100, 12)
            return f"{2021 + year}-{month + 1:02d}"

        self.write_policy(per_month_global=100, class_a=10**7)
        self.write_job(admissions_per_month=100, class_a=10**7, put_bytes=10**9)
        job = json.loads(self.job_path.read_text())
        job["run_profiles"]["verify"]["put_bytes"] = b.profile_minimum(self.load()[0])["put_bytes"]
        job["run_profiles"]["status"] = job["run_profiles"]["verify"]
        job["job_caps"]["seconds"] = 10**6
        job["job_caps"]["class_b"] = 10**6
        job["job_caps"]["get_bytes"] = 10**9
        job["job_caps"]["retries"] = 10**5
        self.job_path.write_text(json.dumps(job))
        self.seed_full_ledger(runs=521, run_month=month_for)
        policy, _ = self.load()
        ledger = b.Ledger(self.ledger_store, policy)
        records, _ = ledger.read(full=True)
        admissions = []
        for i in range(3000):
            date = month_for(i)
            run = f"seed{i:03d}" if i < 521 else f"refused{i}"
            owner = "t" if i < 1500 else "other"
            self.stub.objects["ledger", f"{b.ADMISSION_PREFIX}{date}/{owner}/{run}.json"] = b"{}"
            admissions.append((date, owner, run))
        cp = b.build_checkpoint(ledger, records[:960], ledger.hashes[960], admissions, records[959]["at"])
        self.stub.objects["ledger", f"{b.CHECKPOINT_PREFIX}{960:010d}.json"] = json.dumps(cp).encode()
        self.stub.objects["raw", base.KEY] = base.BODY
        return policy, admissions

    def check_large_history_rotation(self, manual):
        policy, original = self.large_admission_history()
        verify = ["source_archive.py", "--emulator", "--endpoint-url", self.stub.endpoint, "--job", str(self.job_path),
                  "verify-copy", "--expected", str(self.listing), "--dst", "s3://raw"]
        with mock.patch.dict(os.environ, {"ONJEON_GATE_DIR": str(self.gate_dir)}), \
                mock.patch.object(b, "load_policy", return_value=policy), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            if manual:
                cmd = ["r2_budget.py", "--emulator", "--endpoint-url", self.stub.endpoint, "checkpoint", "--job", str(self.job_path)]
                with mock.patch.object(sys, "argv", cmd):
                    self.assertEqual(b.main(), 0)
                self.assertEqual(json.loads(out.getvalue())["seq"], 1042)
                out.seek(0)
                out.truncate()
            with mock.patch.object(sys, "argv", verify):
                self.assertEqual(sa.main(), 0)
            self.assertEqual(json.loads(out.getvalue()), {"byte_identical": 1})
        index, rotated, workload = [json.loads(line.removeprefix("budget ")) for line in err.getvalue().splitlines()]
        self.assertTrue(index["indexed_admissions"])
        self.assertEqual((rotated["settlement"], workload["settlement"]), (1044, 1046))
        events = [entry[:3] for entry in self.stub.log]
        admissions = [i for i, (op, _, key) in enumerate(events) if op == "put" and key.startswith(b.ADMISSION_PREFIX)]
        reserve = [events.index(("put", "ledger", f"{b.LEDGER_PREFIX}{seq:010d}.json")) for seq in (1043, 1045)]
        self.assertEqual(len(admissions), 3)
        for start, stop in zip(admissions, [admissions[1], reserve[0] + 1, reserve[1] + 1]):
            class_a = sum(op in ("put", "list") for op, _, _ in events[start:stop])
            self.assertLessEqual(class_a, policy["admission"]["limits"]["class_a"])
        self.assertEqual(events[admissions[-1]:].count(("list", "ledger", b.ADMISSION_PREFIX)), 1)
        self.assertGreater(next(i for i, (_, bucket, _) in enumerate(events) if bucket == "raw"), reserve[1])
        # Every refused admission and each successful run remain attributable to their job.
        ledger = b.Ledger(self.ledger_store, policy)
        for (bucket, key), raw in self.stub.objects.items():
            if bucket == "ledger" and not self.ledger_store.exists(key):
                self.ledger_store.put_new(key, raw, "application/json")
        rows = ledger.admissions()
        self.assertEqual(len(rows), len(original) + 3)
        full, _ = ledger.read(full=True)
        tail, _ = ledger.read()
        for job in ("t", "other"):
            args = (job, MONTH, rows, base.ADMISSION)
            self.assertEqual(ledger.usage(tail, *args, ledger.base), ledger.usage(full, *args))
        self.assertEqual(b.audit_checkpoints(ledger)["last_checkpoint_seq"], 1042)
        job = json.loads(self.job_path.read_text())
        job["job_caps"]["put_bytes"] = 3_000_000  # fits the current month, not t's old refused admissions
        self.job_path.write_text(json.dumps(job))
        denied = b.Session(self.job_path, self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                           gate_dir=self.gate_dir, purpose="preflight")
        with self.assertRaisesRegex(b.BudgetError, "job t put_bytes"):
            denied.open()
        self.assertIsNone(denied.reservation)

    def test_manual_rotation_with_3000_historical_admissions(self):
        self.check_large_history_rotation(manual=True)

    def test_preflight_rotation_with_3000_historical_admissions(self):
        self.check_large_history_rotation(manual=False)

    def check_checkpoint_history_rotation(self, checkpoints, history_admissions):
        policy, _ = self.load()
        ledger = b.Ledger(self.ledger_store, policy)
        prev = None
        at = b.stamp()
        tail = checkpoints + 82
        for seq in range(1, tail + 1):
            rec = {"seq": seq, "kind": "pre_ledger_usage", "job_id": "t", "run_id": "seed",
                   "at": at, "amounts": amounts(), "prev_sha256": prev, "policy_sha256": policy["_sha256"]}
            raw = json.dumps(rec).encode()
            self.stub.objects["ledger", f"{b.LEDGER_PREFIX}{seq:010d}.json"] = raw
            prev = sa.sha256_bytes(raw)
            if seq == 1:
                ledger.genesis_sha = prev
            if seq <= checkpoints:
                cp = b.build_checkpoint(ledger, [rec], prev, [], at)
                raw = json.dumps(cp).encode()
                self.stub.objects["ledger", f"{b.CHECKPOINT_PREFIX}{seq:010d}.json"] = raw
                ledger.base, ledger.base_seq, ledger.base_sha = cp, seq, sa.sha256_bytes(raw)

        def preflight(gate_dir):
            return b.Session(self.job_path, self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                             gate_dir=gate_dir, purpose="preflight")

        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            maintenance = preflight(self.gate_dir)
            maintenance.open()
        self.assertEqual(len(err.getvalue().splitlines()), history_admissions)
        if history_admissions:
            self.assertIn("advanced_checkpoint_cursor", err.getvalue())
        self.assertEqual(maintenance.checkpoint_result["seq"], tail)
        self.assertEqual(maintenance.reservation["checkpoint_seq"], tail)
        self.assertFalse(maintenance.meter.archive_allowed)

        events = [entry[:3] for entry in self.stub.log]
        starts = [i for i, (op, _, key) in enumerate(events) if op == "put" and key.startswith(b.ADMISSION_PREFIX)]
        self.assertEqual(len(starts), history_admissions + 1)
        for start, stop in zip(starts, starts[1:] + [len(events)]):
            span = events[start:stop]
            self.assertEqual(span.count(("list", "ledger", b.CHECKPOINT_PREFIX)), 3)
            self.assertLessEqual(sum(op in ("put", "list") for op, _, _ in span), base.ADMISSION["class_a"])
        cp_key = f"{b.CHECKPOINT_PREFIX}{checkpoints:010d}.next.json"
        self.assertEqual(events[-3:], [("put", "ledger", cp_key), ("get", "ledger", cp_key),
                                       ("put", "ledger", f"{b.LEDGER_PREFIX}{tail + 1:010d}.json")])
        self.assertEqual(maintenance.settle("ok")["seq"], tail + 2)

        before = len(self.stub.log)
        workload = preflight(self.gate_dir)
        workload.open()
        self.assertTrue(workload.meter.archive_allowed)
        self.assertEqual(workload.ledger.base_seq, tail)
        self.assertEqual(sum(entry[:3] == ("list", "ledger", b.CHECKPOINT_PREFIX)
                             for entry in self.stub.log[before:]), 2)  # one page each for discovery and guard
        self.assertEqual(workload.settle("ok")["seq"], tail + 4)

    def test_preflight_rotates_with_2001_checkpoints_in_one_admission(self):
        self.check_checkpoint_history_rotation(2001, history_admissions=0)

    def test_preflight_resumes_checkpoint_discovery_in_a_fresh_admission(self):
        self.check_checkpoint_history_rotation(5001, history_admissions=1)

    def test_metered_retry_rechecks_checkpoint_published_without_reservation(self):
        policy_doc = json.loads(self.policy_path.read_text())
        policy_doc["per_request"]["max_object_bytes"] = b.load_policy()["per_request"]["max_object_bytes"]
        self.policy_path.write_text(json.dumps(policy_doc))
        self.seed_full_ledger(runs=2)
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        policy, _ = self.load()
        reservation_key = f"{b.LEDGER_PREFIX}{5:010d}.json"
        cp_key = f"{b.CHECKPOINT_PREFIX}0000000000.next.json"
        put, pages = store.put_new, store.list_pages
        checkpoint_lists = 0
        ledger_lists = 0

        def race(key, raw, content_type):
            if key == reservation_key:
                other = json.dumps(dict(json.loads(raw), run_id="other-workload")).encode()
                self.ledger_store.put_new(key, other, content_type)
                self.stub.objects["ledger", key] = other
                b.write_checkpoint(b.Ledger(self.ledger_store, policy), require_settlement=True)
            return put(key, raw, content_type)

        def publish_after_retry_list(prefix, *, start_after=None):
            nonlocal checkpoint_lists, ledger_lists
            for page in pages(prefix, start_after=start_after):
                if prefix == b.CHECKPOINT_PREFIX:
                    checkpoint_lists += 1
                elif prefix == b.LEDGER_PREFIX:
                    ledger_lists += 1
                    if ledger_lists == 2:
                        self.assertNotIn(("ledger", cp_key), self.stub.objects)
                        self.stub.objects["ledger", cp_key] = self.ledger_store.get(cp_key)
                yield page

        def preflight():
            return b.Session(self.job_path, ledger_store=store, policy_path=self.policy_path,
                             gate_dir=self.gate_dir, purpose="preflight")

        loser = preflight()
        verify = mock.Mock(return_value=0)
        with mock.patch.object(store, "put_new", side_effect=race), \
                mock.patch.object(store, "list_pages", side_effect=publish_after_retry_list), \
                mock.patch.object(b, "Session", return_value=loser), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(sa.with_budget(self.job_path, self.stub.endpoint, verify, emulator=True), 4)
        verify.assert_not_called()
        self.assertEqual(checkpoint_lists, 2)
        self.assertFalse(loser.meter.archive_allowed)
        summary, error = err.getvalue().splitlines()
        self.assertIn("checkpoint advanced during reservation", error)
        self.assertEqual(json.loads(summary.removeprefix("budget "))["settlement"], 7)
        settlement = json.loads(self.stub.objects["ledger", f"{b.LEDGER_PREFIX}{7:010d}.json"])
        self.assertEqual((settlement["reservation_seq"], settlement["outcome"]), (6, "error"))

        repair = preflight()
        repair.open()
        self.assertFalse(repair.meter.archive_allowed)
        self.assertEqual(repair.reservation["checkpoint_seq"], 7)
        self.assertEqual(repair.settle("ok")["seq"], 9)
        workload = preflight()
        workload.open()
        self.assertTrue(workload.meter.archive_allowed)
        self.assertEqual(workload.settle("ok")["seq"], 11)

    def test_checkpoint_cache_pointer_must_resolve_in_the_ledger(self):
        self.seed_full_ledger(runs=2)

        def session():
            return b.Session(self.job_path, self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                             gate_dir=self.gate_dir, purpose="checkpoint")

        first = session()
        first.open()
        self.assertEqual(first.settle("ok")["seq"], 6)
        cursor = first.ledger.checkpoint_cache
        cursor.write_text(f"{b.CHECKPOINT_PREFIX}{9:010d}.json")  # no matching remote object
        refused = session()
        with self.assertRaisesRegex(b.BudgetError, "checkpoint .* unreadable"):
            refused.open()
        self.assertIsNone(refused.reservation)

        cursor.unlink()
        recovery = session()
        recovery.open()
        self.assertEqual(recovery.checkpoint_result["seq"], 6)
        self.assertEqual(recovery.settle("ok")["seq"], 8)

    def test_metered_retry_stops_at_competitors_pending_checkpoint(self):
        self.seed_full_ledger(runs=2)
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        policy, _ = self.load()
        b.write_checkpoint(b.Ledger(self.ledger_store, policy), require_settlement=True)
        key = f"{b.CHECKPOINT_PREFIX}0000000000.next.json"
        put = store.put_new

        def race(record, raw, content_type):
            if record == f"{b.LEDGER_PREFIX}{5:010d}.json":
                winner = dict(json.loads(raw), checkpoint_seq=4, run_id="other-maintenance")
                self.stub.objects["ledger", key] = self.ledger_store.get(key)
                self.stub.objects["ledger", record] = json.dumps(winner).encode()
            return put(record, raw, content_type)

        def preflight():
            return b.Session(self.job_path, ledger_store=store, policy_path=self.policy_path,
                             gate_dir=self.gate_dir, purpose="preflight")

        loser = preflight()
        with mock.patch.object(store, "put_new", side_effect=race), \
                self.assertRaisesRegex(b.BudgetError, "checkpoint advanced during the ledger read"):
            loser.open()
        self.assertIsNone(loser.reservation)
        self.assertFalse(loser.meter.archive_allowed)
        self.assertLessEqual(self.stub.counts()["class_a"], 8)
        self.assertNotIn(("ledger", f"{b.LEDGER_PREFIX}{6:010d}.json"), self.stub.objects)

        repair = preflight()
        repair.open()
        self.assertEqual(repair.reservation["checkpoint_seq"], 5)
        self.assertFalse(repair.meter.archive_allowed)
        self.assertEqual(repair.settle("ok")["seq"], 7)
        workload = preflight()
        workload.open()
        self.assertTrue(workload.meter.archive_allowed)
        self.assertEqual(workload.settle("ok")["seq"], 9)

    def test_metered_retry_refuses_a_gap_before_writing_or_opening_archive(self):
        self.seed_full_ledger(runs=1)
        keys = [f"{b.LEDGER_PREFIX}{seq:010d}.json" for seq in range(1, 5)]
        del self.stub.objects["ledger", keys[1]]
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        put = store.put_new

        def race(key, raw, content_type):
            if key == keys[1]:
                winner = dict(json.loads(raw), run_id="other")
                winner_raw = json.dumps(winner).encode()
                missing = dict(winner, seq=3, prev_sha256=sa.sha256_bytes(winner_raw))
                later = dict(winner, seq=4, prev_sha256=sa.sha256_bytes(json.dumps(missing).encode()))
                self.stub.objects["ledger", keys[1]] = winner_raw
                self.stub.objects["ledger", keys[3]] = json.dumps(later).encode()
            return put(key, raw, content_type)

        loser = b.Session(self.job_path, ledger_store=store, policy_path=self.policy_path,
                          gate_dir=self.gate_dir, purpose="preflight")
        verify = mock.Mock(return_value=0)
        with mock.patch.object(store, "put_new", side_effect=race), \
                mock.patch.object(b, "Session", return_value=loser), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(sa.with_budget(self.job_path, self.stub.endpoint, verify, emulator=True), 4)
        self.assertIn("ledger gap", err.getvalue())
        verify.assert_not_called()
        self.assertIsNone(loser.reservation)
        self.assertFalse(loser.meter.archive_allowed)
        self.assertNotIn(("ledger", keys[2]), self.stub.objects)
        writes = [entry[:4] for entry in self.stub.log if entry[0] == "put" and entry[2].startswith(b.LEDGER_PREFIX)]
        self.assertEqual(writes, [("put", "ledger", keys[1], 412)])
        self.assertLessEqual(loser.meter.used["class_a"], base.ADMISSION["class_a"])

    def test_metered_retry_refuses_a_disappearing_conflict_slot(self):
        self.seed_full_ledger(runs=1)
        key = f"{b.LEDGER_PREFIX}0000000003.json"
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        put, get = store.put_new, store.get

        def race(record_key, raw, content_type):
            if record_key == key:
                self.stub.objects["ledger", key] = json.dumps(dict(json.loads(raw), run_id="other")).encode()
            return put(record_key, raw, content_type)

        def delete_after_conflict_read(record_key):
            raw = get(record_key)
            if record_key == key:
                del self.stub.objects["ledger", key]
            return raw

        loser = b.Session(self.job_path, ledger_store=store, policy_path=self.policy_path,
                          gate_dir=self.gate_dir, purpose="preflight")
        with mock.patch.object(store, "put_new", side_effect=race), \
                mock.patch.object(store, "get", side_effect=delete_after_conflict_read), \
                self.assertRaisesRegex(b.BudgetError, "conflicting ledger record at seq 3 disappeared"):
            loser.open()
        self.assertIsNone(loser.reservation)
        self.assertNotIn(("ledger", key), self.stub.objects)

    def test_metered_retry_defers_newly_required_rotation_to_the_next_preflight(self):
        self.seed_full_ledger(runs=40)
        key = f"{b.LEDGER_PREFIX}0000000081.json"
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        put = store.put_new

        def race(record_key, raw, content_type):
            if record_key == key:
                self.stub.objects["ledger", key] = json.dumps(dict(json.loads(raw), run_id="other")).encode()
            return put(record_key, raw, content_type)

        def preflight():
            return b.Session(self.job_path, ledger_store=store, policy_path=self.policy_path,
                             gate_dir=self.gate_dir, purpose="preflight")

        loser = preflight()
        with mock.patch.object(store, "put_new", side_effect=race), \
                self.assertRaisesRegex(b.BudgetError, "checkpoint needed after reservation race"):
            loser.open()
        self.assertIsNone(loser.reservation)
        self.assertFalse(any(key.startswith(b.CHECKPOINT_PREFIX) for _, key in self.stub.objects))
        maintenance = preflight()
        maintenance.open()
        self.assertFalse(maintenance.meter.archive_allowed)
        self.assertEqual(maintenance.checkpoint_result["seq"], 81)
        self.assertEqual(maintenance.settle("ok")["seq"], 83)

    def test_index_rebuild_verifies_digest_and_keeps_rollover_month_live(self):
        self.stub.page_size = 3
        for n in range(19):
            self.stub.objects["ledger", f"{b.ADMISSION_PREFIX}2025-11/t/old{n:02}.json"] = b"{}"

        def run():
            session = b.Session(self.job_path, self.stub.endpoint, emulator=True, policy_path=self.policy_path, gate_dir=self.gate_dir)
            session.open()
            self.addCleanup(session._restore_alarm)
            self.addCleanup(session.gate.leave)
            self.assertEqual(session.settle("ok")["kind"], "settlement")
            return session.ledger

        with mock.patch.object(b, "now_utc", return_value=base.NOW.replace(day=1)), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            ledger = run()
            # Two bounded admissions built the cold index. The second resumes after the first cursor.
            self.assertEqual(len(err.getvalue().splitlines()), 2)
            cache = ledger.admission_cache
            cached = json.loads(cache.read_bytes())
            self.assertEqual(len(cached), 19)
            late = f"{b.ADMISSION_PREFIX}2025-12/t/late.json"
            self.stub.objects["ledger", late] = b"{}"
            rows = ledger.run_admissions(MONTH, "2025-12")
            self.assertIn(("2025-12", "t", "late"), rows)
            self.assertEqual(sum(m == "2025-11" for m, _, _ in rows), 19)

            cache.write_text(json.dumps(cached[1:]))  # same cursor, a refused run omitted
            with self.assertRaisesRegex(b.BudgetError, "differs from its ledger digest"):
                run()
            cache.unlink()
            before = len(self.stub.log)
            run()
            self.assertEqual(json.loads(cache.read_bytes()), cached)
            self.assertTrue(any(op == "put" and code == 412 and "_admission-index/" in key
                                for op, _, key, code, _ in self.stub.log[before:]))

    def test_r2_closure_date_must_match_before_admission_is_written(self):
        from botocore.exceptions import ClientError
        store = sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True)
        store.provider = "r2"
        for date, allowed in (("Fri, 09 Jan 2026 12:00:00 GMT", True),
                              ("Thu, 08 Jan 2026 12:00:00 GMT", False), ("invalid", False), ("", False)):
            metadata = {"HTTPHeaders": {"date": date} if date else {}}
            missing = ClientError({"Error": {"Code": "404"}, "ResponseMetadata": metadata}, "HeadObject")
            with self.subTest(date=date), mock.patch.object(store.s3, "head_object", side_effect=missing):
                session = b.Session(self.job_path, ledger_store=store, policy_path=self.policy_path,
                                    gate_dir=self.gate_dir)
                before = len(self.stub.log)
                if allowed:
                    session.open()
                    self.assertEqual(session.settle("ok")["kind"], "settlement")
                else:
                    with self.assertRaisesRegex(b.BudgetError, "not admitting"):
                        session.open()
                    self.assertFalse(session.admitted)
                    self.assertEqual(len(self.stub.log), before)

    def test_history_index_admission_respects_monthly_closure(self):
        self.write_job(admissions_per_month=1)
        self.stub.page_size = 2
        for n in range(3):
            self.stub.objects["ledger", f"{b.ADMISSION_PREFIX}2025-11/t/old{n}.json"] = b"{}"
        session = b.Session(self.job_path, self.stub.endpoint, emulator=True, policy_path=self.policy_path, gate_dir=self.gate_dir)
        with mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaisesRegex(b.BudgetError, "closed"):
            session.open()
        self.assertIsNone(session.reservation)
        self.assertIn(("ledger", f"{b.CLOSED_PREFIX}{MONTH}/t.json"), self.stub.objects)
        admitted = [k for _, k in self.stub.objects if k.startswith(f"{b.ADMISSION_PREFIX}{MONTH}/")]
        self.assertEqual(len(admitted), 1)

    def test_ordinary_sessions_enforce_ledger_cap_before_http_writes(self):
        self.seed_full_ledger()
        seeded = dict(self.stub.objects)
        for count in (98, 99, 100):
            with self.subTest(records=count):
                self.stub.objects = {k: v for k, v in seeded.items()
                                     if int(k[1][-15:-5]) <= count}
                original = dict(self.stub.objects)
                before = len(self.stub.log)
                s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                              gate_dir=self.root / f"cap-{count}")
                self.addCleanup(s._restore_alarm)
                self.addCleanup(s.gate.leave)
                if count >= 99:
                    with self.assertRaisesRegex(b.BudgetError, "checkpoint before running"):
                        s.open()
                    self.assertIsNone(s.reservation)
                    self.assertEqual(self.ledger_gets(before), [])
                else:
                    s.open()
                    try:
                        self.assertEqual(s.reservation["seq"], count + 1)
                    finally:
                        settled = s.settle("ok")
                    self.assertEqual(settled["seq"], 100)
                writes = [entry[2] for entry in self.stub.log[before:]
                          if entry[0] == "put" and entry[2].startswith(b.LEDGER_PREFIX)]
                expected = [f"{b.LEDGER_PREFIX}{seq:010d}.json" for seq in (99, 100)] if count == 98 else []
                self.assertEqual(writes, expected)
                records = [json.loads(raw) for (bucket, key), raw in sorted(self.stub.objects.items())
                           if key.startswith(b.LEDGER_PREFIX)]
                self.assertEqual(len(records), count + len(expected))
                for key, raw in original.items():
                    self.assertEqual(self.stub.objects[key], raw)
                admissions = s.ledger.admissions()
                self.assertEqual(len(admissions), 1)
                if count == 99:
                    baseline = [json.loads(raw) for raw in original.values()]
                    _, old = b.Ledger.usage(baseline, "t", MONTH)
                    _, used = b.Ledger.usage(records, "t", MONTH, admissions, base.ADMISSION)
                    self.assertEqual(used, {d: old[d] + base.ADMISSION[d] for d in b.DIMENSIONS})
                self.assertIsNone(s.gate._lock)
                self.assertIsNone(b.ACTIVE)
                s.gate.enter()
                s.gate.leave()

    def test_repeated_audits_at_cap_leave_metered_checkpoint_admission_possible(self):
        # Use the shipped admission request limits, rather than increasing them to mask the lockout.
        doc = json.loads(self.policy_path.read_text())
        doc["admission"]["limits"] = b.load_policy()["admission"]["limits"]
        self.policy_path.write_text(json.dumps(doc))
        doc = json.loads(self.job_path.read_text())
        shipped = json.loads((ROOT / "infra/r2/jobs/initial-119.json").read_text())
        doc["run_profiles"] = {name: shipped["run_profiles"][name] for name in ("verify", "status")}
        doc["job_caps"]["get_bytes"] = 10**9
        self.job_path.write_text(json.dumps(doc))
        self.seed_full_ledger()
        for i in range(6):
            before = len(self.stub.log)
            s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                          gate_dir=self.root / f"audit{i}", purpose="audit")
            with self.assertRaisesRegex(b.BudgetError, "checkpoint before running"):
                s.open()
            self.assertIsNone(s.reservation)
            self.assertIsNone(s.gate._lock)
            self.assertEqual(s.meter.used["class_b"], 2)  # cap rejection precedes record GETs
            self.assertEqual(self.ledger_gets(before), [])
            self.assertEqual(sum(bucket == "ledger" and key.startswith(b.LEDGER_PREFIX)
                                 for bucket, key in self.stub.objects), 100)
        self.assertEqual(sum(bucket == "ledger" and key.startswith(b.ADMISSION_PREFIX)
                             for bucket, key in self.stub.objects), 6)
        s = b.Session(f"{self.job_path}#status", self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                      gate_dir=self.root / "checkpoint", purpose="checkpoint")
        s.open()
        try:
            self.assertEqual(s.meter.used["class_b"], 103)
            self.assertLess(s.meter.used["class_b"], s.policy["admission"]["limits"]["class_b"])
            self.assertEqual(s.checkpoint_result["seq"], 100)
        finally:
            self.assertEqual(s.settle("ok")["seq"], 102)
        before = len(self.stub.log)
        s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                      gate_dir=self.root / "ordinary")
        s.open()
        try:
            self.assertEqual(s.ledger.base_seq, 100)
        finally:
            self.assertEqual(s.settle("ok")["seq"], 104)
        self.assertEqual(len(self.ledger_gets(before)), 3)

    @mock.patch.object(b, "time", wraps=b.time)
    def test_checkpoint_admission_deadline_rejects_before_sending_requests(self, clock):
        clock.monotonic.return_value = 1000.0
        s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                      gate_dir=self.root / "expired", purpose="checkpoint")
        # The exact boundary is allowed; one second beyond it must stop admission.
        clock.monotonic.return_value += s.meter.deadline_s
        s.meter._check_time()
        self.assertEqual(s.meter.used["seconds"], s.meter.deadline_s)
        clock.monotonic.return_value += 1
        with self.assertRaisesRegex(b.BudgetError, "run time 121s exceeds limit 120s"):
            s.open()
        self.assertEqual(self.stub.log, [])
        self.assertIsNone(s.reservation)
        self.assertIsNone(s.gate._lock)
        self.assertFalse(s.meter.archive_allowed)

    @mock.patch.object(b, "time", wraps=b.time)
    def test_failed_checkpoint_retries_do_not_grow_backlog_or_block_recovery(self, clock):
        # This tests request accounting and recovery, independent of CI scheduling.
        # Replace only r2_budget's clock reference, not botocore/server timeouts.
        # Deadline enforcement is covered separately above; production caps stay intact.
        clock.monotonic.return_value = 1000.0
        # Keep the shipped request limits and profiles; isolate only monetary caps and fixtures.
        doc = json.loads(self.policy_path.read_text())
        doc["admission"]["limits"] = b.load_policy()["admission"]["limits"]
        self.policy_path.write_text(json.dumps(doc))
        doc = json.loads(self.job_path.read_text())
        shipped = json.loads((ROOT / "infra/r2/jobs/initial-119.json").read_text())
        doc["run_profiles"] = {name: shipped["run_profiles"][name] for name in ("verify", "status")}
        doc["job_caps"]["get_bytes"] = 10**9
        self.job_path.write_text(json.dumps(doc))
        self.seed_full_ledger()
        for i in range(5):
            self.stub.faults.append(("PUT", b.CHECKPOINT_PREFIX, 403))
            before = len(self.stub.log)
            s = b.Session(f"{self.job_path}#status", self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                          gate_dir=self.root / f"failed{i}", purpose="checkpoint")
            with self.assertRaisesRegex(b.BudgetError, "checkpoint write failed"):
                try:
                    s.open()
                    b.write_checkpoint(s.ledger)
                finally:
                    s.settle("error")
            self.assertIsNone(s.gate._lock)
            self.assertEqual(sum(bucket == "ledger" and key.startswith(b.LEDGER_PREFIX)
                                 for bucket, key in self.stub.objects), 100, f"failed attempt {i + 1}")
            self.assertFalse(any(key.startswith(b.CHECKPOINT_PREFIX) for _, key in self.stub.objects))
            self.assertIsNone(s.reservation)
            self.assertFalse(s.meter.archive_allowed)
            self.assertEqual(s.meter.limits, s.policy["admission"]["limits"])
            for dim, actual in self.stub.counts(before).items():
                self.assertEqual(s.meter.used[dim], actual, dim)
                self.assertLessEqual(actual, s.policy["admission"]["limits"][dim], dim)
            self.assertEqual(sum(key.startswith(b.ADMISSION_PREFIX) for _, key in self.stub.objects), i + 1)
        s = b.Session(f"{self.job_path}#status", self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                      gate_dir=self.root / "recovered", purpose="checkpoint")
        s.open()
        try:
            self.assertEqual(s.checkpoint_result["seq"], 100)
            self.assertEqual(s.reservation["seq"], 101)
        finally:
            self.assertEqual(s.settle("ok")["seq"], 102)
        # Failed admissions still count in full, before and after checkpoint compaction.
        led = b.Ledger(sa.S3Store("s3://ledger", self.stub.endpoint, ledger=True, emulator=True), s.policy)
        records, _ = led.read()
        admissions = led.admissions()
        compact = b.Ledger.usage(records, "t", MONTH, admissions, s.policy["admission"]["limits"], led.base)
        full, _ = led.read(full=True)
        self.assertEqual(compact, b.Ledger.usage(full, "t", MONTH, admissions, s.policy["admission"]["limits"]))
        self.assertGreaterEqual(compact[1]["put_bytes"], 5 * s.policy["admission"]["limits"]["put_bytes"])
        s = b.Session(str(self.job_path), self.stub.endpoint, emulator=True, policy_path=self.policy_path,
                      gate_dir=self.root / "ordinary-after-failures")
        s.open()
        try:
            self.assertEqual(s.ledger.base_seq, 100)
        finally:
            self.assertEqual(s.settle("ok")["seq"], 104)
        self.assertEqual(b.audit_checkpoints(led)["last_checkpoint_seq"], 100)


class LockRules(unittest.TestCase):
    def doc(self):
        return json.loads((CP_DIR / "lock_rules.json").read_text(encoding="utf-8"))

    def test_shipped_rules_are_a_proposal_without_any_indefinite_lock(self):
        d = self.doc()
        self.assertEqual(b.check_lock_rules(d), [])
        self.assertEqual(d["status"], "proposed_not_applied")
        self.assertIsNone(d["approval"])
        for r in d["rules"]:
            self.assertEqual(r["condition"]["type"], "Age", r["id"])
            self.assertFalse(r["enabled"], r["id"])
            days = r["condition"]["max_age_days"]
            self.assertTrue(days is None or 1 <= days <= b.MAX_LOCK_DAYS, r["id"])

    def test_proposal_covers_the_o14_targets(self):
        pairs = {(r["bucket"], r["prefix"]) for r in self.doc()["rules"]}
        for want in [("onjeon-raw-sources", "objects/"), ("onjeon-raw-sources", "observations/"),
                     ("onjeon-budget-ledger", "ledger/v1/"), ("onjeon-budget-ledger", "checkpoint/v1/")]:
            self.assertIn(want, pairs)

    def test_checker_rejects_indefinite_and_unbounded_locks(self):
        for cond in ({"type": "Indefinite"}, {"type": "Date", "date": "2030-01-01"},
                     {"type": "Age", "max_age_days": 0}, {"type": "Age", "max_age_days": -1},
                     {"type": "Age", "max_age_days": b.MAX_LOCK_DAYS + 1}, {"type": "Age", "max_age_days": True},
                     {"type": "Age", "max_age_days": "forever"}, {}):
            d = self.doc()
            d["rules"][0]["condition"] = cond
            self.assertTrue(b.check_lock_rules(d), cond)

    def test_checker_rejects_unapproved_or_incomplete_approval(self):
        d = self.doc()
        d["status"] = "approved"
        self.assertTrue(any("unset" in p for p in b.check_lock_rules(d)))
        for r in d["rules"]:
            r["condition"]["max_age_days"] = 30
        self.assertTrue(any("approval" in p for p in b.check_lock_rules(d)))
        d["approval"] = {"by": "owner", "at": "2026-11-01", "record": "docs/decisions/x.md"}
        d["status"] = "approved"
        self.assertEqual(b.check_lock_rules(d), [])
        p = self.doc()
        p["approval"] = {"by": "owner", "at": "x", "record": "y"}
        self.assertTrue(b.check_lock_rules(p))

    def test_checker_rejects_enabled_proposal_foreign_bucket_and_bad_prefix(self):
        for edit in (lambda d: d["rules"][0].__setitem__("enabled", True),
                     lambda d: d["rules"][0].__setitem__("bucket", "somewhere-else"),
                     lambda d: d["rules"][0].__setitem__("prefix", "objects"),
                     lambda d: d["rules"].append(copy.deepcopy(d["rules"][0])),
                     lambda d: d.__setitem__("rules", [])):
            d = self.doc()
            edit(d)
            self.assertTrue(b.check_lock_rules(d))

    def test_cli_checks_the_shipped_file_without_a_request(self):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "tools/r2_budget.py"), "lock-rules"],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual((out["status"], out["problems"]), ("proposed_not_applied", []))
        with tempfile.TemporaryDirectory() as t:
            bad = self.doc()
            bad["rules"][0]["condition"] = {"type": "Indefinite"}
            p = Path(t) / "bad.json"
            p.write_text(json.dumps(bad))
            r = subprocess.run([sys.executable, "-I", str(ROOT / "tools/r2_budget.py"), "lock-rules", "--file", str(p)],
                               capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(r.returncode, 1)


class RecordsAndDocs(unittest.TestCase):
    SECRET = re.compile(r"[0-9a-f]{32}\.r2\.cloudflarestorage|cfut_[A-Za-z0-9]|AKIA[0-9A-Z]{12}|"
                        r"(?i:secret[_ ]?access[_ ]?key)\s*[:=]\s*[A-Za-z0-9/+]{20,}|"
                        r"(?i:access[_ ]?key[_ ]?id)\s*[:=]\s*[A-Za-z0-9]{16,}|claude-(?:fable|opus|sonnet|haiku)-\d")

    def test_files_exist(self):
        for name in ("README.md", "DESIGN.md", "LOCK_RULES.md", "lock_rules.json", "TOKENS.md", "CONCURRENCY.md",
                     "VERIFICATION.md", "real_r2_record.json"):
            self.assertTrue((CP_DIR / name).is_file(), name)

    def test_no_secret_endpoint_or_model_id_under_the_checkpoint_directory(self):
        for p in CP_DIR.rglob("*"):
            if p.is_file():
                self.assertIsNone(self.SECRET.search(p.read_text(encoding="utf-8")), p.name)

    def test_real_r2_record_is_honest(self):
        rec = json.loads((CP_DIR / "real_r2_record.json").read_text(encoding="utf-8"))
        self.assertIn(rec["status"], ("not_run", "executed_with_failures", "done"))
        ids = [c["id"] for c in rec["checks"]]
        self.assertEqual(len(ids), len(set(ids)))
        results = [c["result"] for c in rec["checks"]]
        self.assertTrue(set(results) <= {"pass", "fail", "not_run"})
        self.assertTrue(rec["reason"])
        for c in rec["checks"]:
            if c["result"] != "not_run":
                self.assertTrue(c.get("evidence"), c["id"])
        if rec["status"] == "not_run":
            self.assertTrue(all(r == "not_run" for r in results))
            self.assertIsNone(rec.get("run_at"))
        else:  # something was run: when, where, and with what credential scope
            for k in ("run_at", "environment", "token_scope_record"):
                self.assertTrue(rec.get(k), k)
            self.assertTrue(any(r != "not_run" for r in results))
            for c in rec["checks"]:
                if c["result"] == "not_run":  # a skipped check names why
                    self.assertIn("미확인", c["evidence"], c["id"])
        if rec["status"] == "done":  # a single failure or unverified item keeps it from done
            self.assertTrue(all(r == "pass" for r in results))
            self.assertTrue(rec.get("target_sha"))
        else:
            self.assertTrue(any(r != "pass" for r in results) or rec["status"] == "not_run")

    def test_real_r2_record_and_verification_doc_agree(self):
        rec = json.loads((CP_DIR / "real_r2_record.json").read_text(encoding="utf-8"))
        doc = (CP_DIR / "VERIFICATION.md").read_text(encoding="utf-8")
        for c in rec["checks"]:
            self.assertIn(f"`{c['id']}`", doc, c["id"])
        self.assertIn(f"`status: {rec['status']}`", doc)
        failed = [c["id"] for c in rec["checks"] if c["result"] == "fail"]
        for cid in failed:
            self.assertRegex(doc, rf"`{cid}`[^\n]*fail", cid)

    def test_no_indefinite_lock_and_none_applied(self):
        rules = json.loads((CP_DIR / "lock_rules.json").read_text(encoding="utf-8"))
        self.assertEqual(b.check_lock_rules(rules), [])
        rec = json.loads((CP_DIR / "real_r2_record.json").read_text(encoding="utf-8"))
        lock = next(c for c in rec["checks"] if c["id"] == "bucket-lock-not-applied-without-approval")
        self.assertNotEqual(lock["result"], "fail")

    def test_record_checks_are_the_o17_verification_items(self):
        rec = json.loads((CP_DIR / "real_r2_record.json").read_text(encoding="utf-8"))
        want = {"admission-before-read", "closure-after-limit", "local-gate-one-at-a-time", "reservation-race-412",
                "settlement-worst-case", "conditional-write-412", "ledger-tail-and-checkpoint", "checkpoint-write-once",
                "meter-matches-server-count", "token-scope-no-admin", "bucket-lock-not-applied-without-approval"}
        self.assertEqual({c["id"] for c in rec["checks"]}, want)


if __name__ == "__main__":
    unittest.main()
