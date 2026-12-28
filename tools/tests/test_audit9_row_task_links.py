"""Audit 9: purpose rows must cite tasks and tests that implement their evidence.

Baseline finding: P01 cited Q10 evidence without T-TW-01, P02's cited tests were
not always owned by its row, P03 lacked the mobile detail task T-MB-02, P14
lacked the S1 (b) gate task T-OP-02, P17 described `unknown` as a need verdict
instead of `review_add`, and P10 said four holdings states while the vocabulary
defines five.

These tests pin the repaired links and exercise the static checker with
mutations. They do not execute a test, observe a screen or close any row.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))
import check_row_task_links as L  # noqa: E402

BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
PURPOSE = BUNDLE / "09_제품목적_대응표.md"
REGISTRY = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
TASKS = {task["id"]: task for task in REGISTRY["tasks"]}
VOCABULARY = json.loads((ROOT / "packages/schemas/vocabulary.json").read_text(encoding="utf-8"))


def purpose_row(row):
    line = next(line for line in PURPOSE.read_text(encoding="utf-8").splitlines()
                if line.startswith(f"| {row} |"))
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def axis_codes(axis):
    entry = next(item for item in VOCABULARY["axes"] if item["id"] == axis)
    return tuple(value["code"] for value in entry["values"])


class LiveRowLinks(unittest.TestCase):
    def test_p01_q10_evidence_links_the_input_link_task(self):
        cells = purpose_row("P01")
        self.assertIn("T-TW-01", cells[6].split(", "))
        self.assertIn("Q10", cells[7])
        self.assertIn("Q10", " ".join(TASKS["T-TW-01"]["done_criteria"]))

    def test_p02_test_owners_are_in_its_row(self):
        cells = purpose_row("P02")
        row_tasks = set(cells[6].split(", "))
        for owner, test_id in (("T-DT-04", "acquisition-reason-not-counted"),
                               ("T-AP-04", "coverage-status-counts-acquired-only")):
            with self.subTest(owner=owner):
                self.assertIn(owner, row_tasks)
                self.assertIn(test_id, TASKS[owner]["required_test_ids"])
                self.assertIn(test_id, cells[7])

    def test_p03_renders_release_and_correction_display_in_both_clients(self):
        cells = purpose_row("P03")
        self.assertLessEqual({"T-WB-01", "T-MB-02"}, set(cells[6].split(", ")))

    def test_p14_cites_the_s1_real_data_gate_task(self):
        cells = purpose_row("P14")
        self.assertIn("T-OP-02", cells[6].split(", "))
        self.assertIn("T-OP-02", cells[7])
        self.assertIn("S1 (b)", cells[7])

    def test_p17_need_flow_covers_the_verdict_vocabulary(self):
        verdicts = set(axis_codes("need_verdict"))
        test_id = "need-flow-keep-addnone-hold-reviewadd"
        self.assertIn(test_id, TASKS["T-AP-09"]["required_test_ids"])
        description = next(test for test in TASKS["T-AP-09"]["tests"]
                           if test.startswith(f"시험 {test_id}"))
        for verdict in verdicts:
            with self.subTest(verdict=verdict):
                self.assertIn(f"({verdict})", description)
        self.assertNotIn("(unknown)", description)
        self.assertIn("statement_kind=unknown", description)

    def test_p10_names_every_canonical_holdings_state(self):
        cells = purpose_row("P10")
        states = axis_codes("policy_holdings_status")
        self.assertEqual(5, len(states))
        self.assertIn("가입내역 상태 다섯 가지", cells[2])
        self.assertIn("가입내역 상태 다섯 가지", cells[7])
        for state in states:
            with self.subTest(state=state):
                self.assertIn(state, cells[7])
        home = next(feature for feature in REGISTRY["feature_registry"] if feature["id"] == "home")
        self.assertIn("가입내역 상태 다섯 가지", home["evidence"])
        self.assertIn("integration_test home_states_5", home["acceptance_tests"])

    def test_no_authoritative_old_identity_or_four_state_claim_remains(self):
        bundle_files = [PURPOSE, BUNDLE / "tasks.json", BUNDLE / "03_작업명세.md",
                        BUNDLE / "07_수정대응표.md", BUNDLE / "08_요구추적표.md",
                        BUNDLE / "검증/spec_check.py"]
        for path in bundle_files:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                self.assertNotIn("need-flow-keep-addnone-hold-unknown", text)
                self.assertNotIn("가입내역 상태 네 가지", text)
                self.assertNotIn("home_states_4", text)


class ReadinessVocabulary(unittest.TestCase):
    def test_readiness_derives_p10_states_from_the_vocabulary(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "row_link_readiness", ROOT / "tools/release_readiness/check.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        states = axis_codes("policy_holdings_status")
        self.assertEqual(states, module.POLICY_HOLDINGS_STATES)
        self.assertEqual(set(states), set(module.holdings_state_expected("result-1")))
        self.assertEqual(f"integration_test home_states_{len(states)}",
                         module.ROW_CHECKS["P10"][0])
        self.assertLessEqual({"holdings_states_api", "holdings_states_screens"},
                             set(module.ROW_CHECKS["P10"][1]))


class StaticChecker(unittest.TestCase):
    def test_live_contract_passes(self):
        self.assertEqual([], L.check(ROOT))

    def test_selftest_plants_one_violation_per_rule(self):
        self.assertEqual(0, L.selftest())

    def test_each_repaired_defect_fails_for_its_rule(self):
        purpose = PURPOSE.read_text(encoding="utf-8")
        tasks = (BUNDLE / "tasks.json").read_text(encoding="utf-8")
        readiness = (ROOT / "tools/release_readiness/check.py").read_text(encoding="utf-8")
        p01 = purpose_row("P01")
        p14 = purpose_row("P14")
        cases = [
            ("ROW-EVIDENCE-TASK",
             dict(purpose_path=purpose.replace(
                 "T-AP-02, T-TW-05, T-MB-02, T-OP-02", "T-AP-02, T-TW-05, T-MB-02"))),
            ("ROW-EVIDENCE-TEST",
             dict(tasks_path=tasks.replace(
                 "acquisition-reason-not-counted", "retired-acquisition-test"))),
            ("ROW-Q10", dict(purpose_path=purpose.replace(
                p01[6], p01[6].replace(", T-TW-01", "")))),
            ("ROW-NEED-VERDICT", dict(tasks_path=tasks.replace(
                "(review_add) 기준 적용 범위", "(unknown) 기준 적용 범위"))),
            ("ROW-HOLDINGS-STATES", dict(purpose_path=purpose.replace(
                "가입내역 상태 다섯 가지", "가입내역 상태 네 가지"))),
            ("ROW-HOLDINGS-STATES", dict(readiness_path=readiness.replace(
                'f"integration_test home_states_{len(POLICY_HOLDINGS_STATES)}"',
                '"integration_test home_states_4"', 1))),
        ]
        self.assertIn("T-OP-02", p14[6])
        for rule, changed in cases:
            with self.subTest(rule=rule, changed=tuple(changed)):
                with tempfile.TemporaryDirectory() as tmp:
                    paths = {}
                    for name, value in changed.items():
                        path = Path(tmp) / name.replace("_path", ".txt")
                        path.write_text(value, encoding="utf-8")
                        paths[name] = path
                    findings = L.check(ROOT, **paths)
                self.assertIn(rule, {finding.rule for finding in findings})

    def test_malformed_row_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            purpose = Path(tmp) / "purpose.md"
            purpose.write_text("| # | 구현 작업 | 완료 증거 |\n|---|---|---|\n| P01 | T-TW-01 | Q10 |\n",
                               encoding="utf-8")
            # A missing implementation-task cell makes the row unreadable, not clean.
            purpose.write_text("| # | 완료 증거 |\n|---|---|\n| P01 | Q10 |\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                L.check(ROOT, purpose_path=purpose)


if __name__ == "__main__":
    unittest.main()
