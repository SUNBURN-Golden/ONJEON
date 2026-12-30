"""audit10-final-gate-depends-on-daemon: release is gated on product evidence.

Finding: 09 §5 calls the daemon (T-OP-00/T-OP-09) a development tool, but the
final gate was described as requiring those tasks and a real-VM rerun. The live
``tasks.json`` contract never made that dependency; the stale claim survived in
prose in several older decision records. These tests pin the contract, the
09 §5/§6 prose, the corrected decision records, and the daemon freeze that the
pause answer relies on.

Scope note: T-OP-09 lists T-OP-00 (its own internal daemon prerequisite). The
"no task depends on the daemon" rule in ``test_pr_policy`` is therefore really
"no *non-daemon* task", and the assertions here state that scope explicitly.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from ci.bootstrap_sample.prune import keep_set, load_tasks  # noqa: E402

BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
TASKS = BUNDLE / "tasks.json"
PURPOSE = BUNDLE / "09_제품목적_대응표.md"
DECISIONS = ROOT / "docs/decisions"
RECORD = DECISIONS / "audit10-final-gate-depends-on-daemon.md"
AUDIT1 = DECISIONS / "audit1-serial-daemon-prerequisite.md"
AUDIT5 = DECISIONS / "audit5-product-freeze-vs-daemon-gate.md"
AUDIT7 = DECISIONS / "audit7-daemon-investment-cap.md"
AUDIT8 = DECISIONS / "audit8-daemon-freeze-vs-s1-slice.md"
BLUEPRINT = ROOT / "docs/BLUEPRINT.md"

DAEMON = {"T-OP-00", "T-OP-09"}
FINAL_AUDIT = "T-OP-08"
DIRECT = {"T-OP-07", "T-KN-14", "T-CT-07", "T-CT-09"}
AXIS5 = {"tools/daemon/reports/dry_run.log", "docs/vm_check/**",
         "tools/evidence/T-OP-00/**", "tools/evidence/T-OP-09/**"}


def read(path):
    return path.read_text(encoding="utf-8")


class FinalGatePrerequisites(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = load_tasks(TASKS)
        cls.gate = cls.tasks[FINAL_AUDIT]
        cls.purpose = read(PURPOSE)

    def test_final_gate_requires_only_product_work(self):
        self.assertIs(True, self.gate["final_gate"])
        self.assertCountEqual(DIRECT, self.gate["prereq_tasks"])
        self.assertFalse(DAEMON & set(self.gate["prereq_tasks"]))
        for gate, values in self.gate["decision_gates"].items():
            with self.subTest(gate=gate):
                self.assertFalse(DAEMON & set(values))

    def test_every_product_task_is_upstream_and_the_daemon_is_not(self):
        # keep_set includes the root; spec_check.py G4b computes the final
        # gate's ancestors without it and then subtracts the gate again.
        ancestors = keep_set(self.tasks, FINAL_AUDIT) - {FINAL_AUDIT}
        non_product = DAEMON | {"T-DT-08"}
        self.assertEqual(set(self.tasks) - non_product - {FINAL_AUDIT}, ancestors)
        self.assertFalse(DAEMON & ancestors)
        self.assertEqual(non_product, set(self.tasks) - ancestors - {FINAL_AUDIT})

    def test_daemon_reports_are_axis_five_sources_not_prerequisites(self):
        self.assertEqual(AXIS5, set(self.gate["axis5_record_sources"]))
        self.assertIn("axis5_record_sources", " ".join(self.gate["inputs"]))
        self.assertIn("기다리지 않는다", self.gate["notes"])

    def test_no_non_daemon_task_gains_a_daemon_prerequisite(self):
        dependants = {tid for tid, task in self.tasks.items()
                      if tid not in DAEMON and DAEMON & set(task["prereq_tasks"])}
        self.assertEqual(set(), dependants)
        # The one edge into either daemon task is T-OP-09 -> T-OP-00. Pinning
        # it keeps the "no task" shorthand from hiding a product dependency.
        daemon_dependants = {tid for tid, task in self.tasks.items()
                             if DAEMON & set(task["prereq_tasks"])}
        self.assertEqual({"T-OP-09"}, daemon_dependants)
        self.assertEqual(["T-OP-00"], self.tasks["T-OP-09"]["prereq_tasks"])

    def test_purpose_table_keeps_the_daemon_out_of_product_completion(self):
        five = self.purpose.split("## 5. ", 1)[1].split("## 6. ", 1)[0]
        six = self.purpose.split("## 6. ", 1)[1].split("## 7. ", 1)[0]
        row = next(line for line in five.splitlines()
                   if "자동 개발 데몬" in line and "T-OP-00" in line)
        for phrase in ("개발 도구", "출시 완성품의 일부가 아니다",
                       "기존 보고서와 미검증 항목", "누락으로 기록"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)
        direct = next(line for line in six.splitlines() if "직접 선행" in line)
        self.assertEqual(DIRECT,
                         set(re.findall(r"T-[A-Z]{2}-\d{2}", direct)) - {FINAL_AUDIT})
        self.assertIn("병합 상태와 관계없이 축 5에 기록", six)


class DecisionProse(unittest.TestCase):
    def setUp(self):
        self.record = read(RECORD)
        self.audit1 = read(AUDIT1)
        self.audit5 = read(AUDIT5)
        self.audit7 = read(AUDIT7)
        self.audit8 = read(AUDIT8)

    def test_stale_audit1_claim_is_corrected_not_reasserted(self):
        for stale in ("T-OP-08 keeps T-OP-00 and T-OP-09 in prereq_tasks",
                      "no product task lists T-OP-00 or T-OP-09 as a prerequisite except"):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, self.audit1)
        for phrase in ("Audit 10 correction (2026-12-09)",
                       "lists only T-OP-07, T-KN-14, T-CT-07 and T-CT-09",
                       "axis5_record_sources",
                       "audit10-final-gate-depends-on-daemon.md"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.audit1)

    def test_stale_audit5_claim_is_corrected_not_reasserted(self):
        for stale in ("only for the final release audit T-OP-08",
                      "appears in exactly one prerequisite list",
                      "other than T-OP-08 depends on T-OP-00/T-OP-09",
                      "prerequisite of any task"):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, self.audit5)
        for phrase in ("2026-12-09 update",
                       "prerequisite of any product (non-daemon) task",
                       "T-OP-09's internal prerequisite on T-OP-00",
                       "lists only T-OP-07, T-KN-14, T-CT-07 and T-CT-09",
                       "axis5_record_sources",
                       "audit10-final-gate-depends-on-daemon.md"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.audit5)

    def test_stale_audit7_and_audit8_claims_are_corrected_not_reasserted(self):
        stale = ("제품 작업에서 이 기록을 선행으로 요구하는 곳은 T-OP-08 최종 감리뿐이다",
                 "데몬 검증을 선행으로 요구하는 작업은 최종 감리 T-OP-08뿐이므로 기각했다")
        for name, text in (("audit7", self.audit7), ("audit8", self.audit8)):
            for sentence in stale:
                with self.subTest(record=name, stale=sentence):
                    self.assertNotIn(sentence, text)
            for phrase in ("2026-12-09 정정",
                           "Audit 9의 2026-12-01 갱신",
                           "audit10-final-gate-depends-on-daemon.md"):
                with self.subTest(record=name, phrase=phrase):
                    self.assertIn(phrase, text)

    def test_record_states_the_release_gate_and_the_freeze(self):
        for phrase in (
            "NOT blocked on dev-tool verification",
            "product-evidence-only",
            "T-OP-00 and T-OP-09 are axis-5 operational-record sources only",
            "missing/unverified items",
            "Keep new daemon work frozen",
            "V1 is still unpassed (8/14 reproduction)",
            "T-DT-01/02 -> T-KN-04-07 -> T-AP-01-03 -> T-MB-01/02",
            "4.8x ratio is not reproducible",
            "no non-daemon task depends on either daemon task",
            "T-OP-09's own internal prerequisite on T-OP-00",
            "all tasks except T-OP-08 itself and the two daemon tasks",
            "audit1, audit5, audit7, audit8",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.record)

    def test_record_links_and_revisit_conditions_resolve(self):
        for link in re.findall(r"\]\(([^)]+)\)", self.record):
            if "://" in link or link.startswith("#"):
                continue
            with self.subTest(link=link):
                target = (RECORD.parent / link.split("#", 1)[0]).resolve()
                self.assertTrue(target.is_relative_to(ROOT))
                self.assertTrue(target.exists(), f"missing target: {link}")
        for phrase in ("Revisit if:", "reproducible evidence",
                       "tasks.json revision adds T-OP-00 or T-OP-09",
                       "05 §7 sign-off", "4.8x metric"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.record)

    def test_freeze_decisions_and_v1_status_support_the_pause(self):
        self.assertIn("완전 재현 8/14", read(BLUEPRINT))
        for name, phrase in (
            ("audit6-stop-daemon-investment.md", "데몬 신규 기능"),
            ("audit7-daemon-investment-cap.md", "동결"),
            ("audit8-daemon-freeze-vs-s1-slice.md", "동결한다"),
        ):
            with self.subTest(record=name):
                self.assertIn(phrase, read(DECISIONS / name))


if __name__ == "__main__":
    unittest.main()
