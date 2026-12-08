"""Audit 9: past editions, the two-path denominator survey, an independent I17
denominator basis, and M3's daily check achievement rate must be in the plan.

Baseline finding: no task covered past or discontinued editions (P01, BLUEPRINT §7.1);
the two-agent AI denominator survey required by ADR-0006 §6 was absent, so I17's
"전수" had only a self-referential denominator; and "일일 확인 달성률" appeared nowhere.
These tests pin the repaired task contract and exercise the static checker with
mutations. They do not run a survey, collect data or measure anything.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))
import check_history_denominator as H  # noqa: E402

BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
SPEC = BUNDLE / "03_작업명세.md"
PURPOSE = BUNDLE / "09_제품목적_대응표.md"
REGISTRY = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
TASKS = {task["id"]: task for task in REGISTRY["tasks"]}
FEATURES = {feature["id"]: feature for feature in REGISTRY["feature_registry"]}


class HistoryEditions(unittest.TestCase):
    def test_past_and_discontinued_editions_are_explicit_task_scope(self):
        task = TASKS["T-DT-04"]
        for phrase in ("판매 중지", "과거 판본", "개정 이력"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, task["name"] + " ".join(task["done_criteria"]))
        self.assertIn("history-editions-enumerated", task["required_test_ids"])
        self.assertTrue(any(test.startswith("시험 history-editions-enumerated") for test in task["tests"]))
        criteria = " ".join(task["done_criteria"])
        self.assertIn("판매 상태", criteria)
        self.assertIn("conflicting", criteria)

    def test_history_rows_stay_in_the_scope_and_denominator_features(self):
        self.assertIn("T-DT-04", FEATURES["scope"]["tasks"])
        self.assertIn("T-DT-04", FEATURES["denominator"]["tasks"])
        self.assertIn("history-editions-enumerated", FEATURES["scope"]["acceptance_tests"])


class TwoPathDenominatorSurvey(unittest.TestCase):
    def test_the_survey_task_uses_two_paths_and_a_comparison_agent(self):
        task = TASKS["T-DT-07"]
        criteria = " ".join(task["done_criteria"])
        for phrase in ("조사 에이전트 둘", "서로 다른 경로", "대조 에이전트", "DiscoveryManifest"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, criteria)
        self.assertIn("T-DT-04", task["prereq_tasks"])
        self.assertIn("T-KN-03", task["prereq_tasks"])
        self.assertIn("T-DT-07", FEATURES["denominator"]["tasks"])

    def test_agreement_and_capture_estimates_do_not_prove_completeness(self):
        criteria = " ".join(TASKS["T-DT-07"]["done_criteria"])
        for phrase in ("포획", "완전성", "전수", "자기 참조"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, criteria)
        for test_id in ("denominator-two-path-survey", "denominator-agreement-not-completeness"):
            self.assertIn(test_id, TASKS["T-DT-07"]["required_test_ids"])
            self.assertTrue(any(test.startswith(f"시험 {test_id}") for test in TASKS["T-DT-07"]["tests"]))


class IndependentDenominatorBasis(unittest.TestCase):
    def test_coverage_status_requires_an_independent_basis_and_keeps_i17(self):
        task = TASKS["T-AP-04"]
        criteria = " ".join(task["done_criteria"])
        for phrase in ("서로 다른 두 조사 경로", "DiscoveryManifest", "자기 참조", "전수", "모든 상품"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, criteria)
        self.assertIn("T-DT-07", task["prereq_tasks"])
        self.assertIn("coverage-denominator-basis-independent", task["required_test_ids"])
        self.assertTrue(any("check_i17" in test for test in task["tests"]))

    def test_web_coverage_accepts_the_independent_basis_test(self):
        self.assertIn("coverage-denominator-basis-independent", FEATURES["web-coverage"]["acceptance_tests"])
        self.assertIn("python3 -I tools/ci/check_i17.py", FEATURES["web-coverage"]["acceptance_tests"])

    def test_contract_exposes_denominator_basis_and_rejects_self_reference(self):
        contract = (BUNDLE / "02_구현계약.md").read_text(encoding="utf-8")
        row = next(line for line in contract.splitlines() if line.startswith("| `GET /v1/coverage-status`"))
        for phrase in ("denominator_basis", "독립 경로", "자기 참조", "전수", "daily_check_rate"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)


class DailyCheckAchievementRate(unittest.TestCase):
    def test_the_daily_rate_is_defined_with_separate_failures(self):
        task = TASKS["T-DT-05"]
        text = task["name"] + " " + " ".join(task["done_criteria"])
        self.assertIn("일일 확인 달성률", text)
        self.assertIn("성공 확인 소스", text)
        self.assertIn("확인 대상", text)
        self.assertIn("실패", text)
        self.assertIn("미시도", text)
        self.assertIn("daily-check-achievement-rate", task["required_test_ids"])
        self.assertTrue(any(test.startswith("시험 daily-check-achievement-rate") for test in task["tests"]))

    def test_daily_ops_and_system_contract_keep_the_rate(self):
        self.assertIn("daily-check-achievement-rate", FEATURES["daily-ops"]["acceptance_tests"])
        self.assertIn("일일 확인 달성률", FEATURES["daily-ops"]["evidence"])
        system = (ROOT / "docs/blueprint/SYSTEM_CONTRACT.md").read_text(encoding="utf-8")
        section = system.split("### 6.2", 1)[1].split("### 6.3", 1)[0]
        for phrase in ("일일 확인 달성률", "성공 확인 소스 수", "실패·미시도·차단"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)


class PurposeAndSpecDocs(unittest.TestCase):
    def test_p01_links_the_new_tasks_and_evidence(self):
        line = next(line for line in PURPOSE.read_text(encoding="utf-8").splitlines()
                    if line.startswith("| P01 |"))
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        self.assertLessEqual({"T-DT-04", "T-DT-07", "T-AP-04"}, set(cells[6].split(", ")))
        for phrase in ("판매 중지", "과거 판본", "DiscoveryManifest", "일일 확인 달성률"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, cells[7])

    def test_section_six_registers_the_new_acceptance_ids(self):
        text = PURPOSE.read_text(encoding="utf-8")
        section = text.split("## 6.", 1)[1].split("## 7.", 1)[0]
        for test_id in H.HISTORY_TEST, *H.SURVEY_TESTS, H.BASIS_TEST, H.DAILY_TEST:
            with self.subTest(test_id=test_id):
                self.assertIn(f"`{test_id}`", section)

    def test_work_spec_rows_match_the_registry(self):
        lines = SPEC.read_text(encoding="utf-8").splitlines()
        for section, row in (("## 6.", lambda t: "| %s |" % t["id"]),
                             ("## 7.", lambda t: "| %s | path:" % t["id"])):
            start = next(i for i, line in enumerate(lines) if line.startswith(section))
            table = "\n".join(lines[start:]).split("\n## ", 1)[0]
            for tid in ("T-DT-04", "T-DT-05", "T-DT-07", "T-AP-04"):
                with self.subTest(section=section, task=tid):
                    self.assertTrue(any(line.startswith(row(TASKS[tid])) for line in table.splitlines()))
        table7 = next(line for line in lines if line.startswith("| T-DT-07 | path:"))
        cells = [cell.strip() for cell in table7.strip("|").split("|")]
        self.assertEqual(set(TASKS["T-DT-07"]["required_test_ids"]), set(cells[-1].split(", ")))
        self.assertEqual("; ".join(TASKS["T-DT-07"]["done_criteria"]), cells[-2])

    def test_task_count_stays_current(self):
        self.assertEqual(len(TASKS), len(REGISTRY["tasks"]))
        for filename, pattern in (("README.md", "과제 69개"), ("그록봇_인계/README.md", "과제 69개")):
            with self.subTest(file=filename):
                self.assertIn(pattern, (BUNDLE / filename).read_text(encoding="utf-8"))


class StaticChecker(unittest.TestCase):
    def test_live_contract_passes(self):
        docs = {"purpose": PURPOSE.read_text(encoding="utf-8"),
                "contract": (BUNDLE / "02_구현계약.md").read_text(encoding="utf-8"),
                "system": (ROOT / "docs/blueprint/SYSTEM_CONTRACT.md").read_text(encoding="utf-8")}
        self.assertEqual([], H.check(REGISTRY, docs))

    def test_selftest_plants_one_violation_per_rule(self):
        self.assertEqual(0, H.selftest())

    def test_removing_a_required_piece_fails_for_its_rule(self):
        docs = {"purpose": PURPOSE.read_text(encoding="utf-8"),
                "contract": (BUNDLE / "02_구현계약.md").read_text(encoding="utf-8"),
                "system": (ROOT / "docs/blueprint/SYSTEM_CONTRACT.md").read_text(encoding="utf-8")}

        def task(registry, tid):
            return next(t for t in registry["tasks"] if t["id"] == tid)

        cases = [
            ("HISTORY-EDITIONS", lambda r, d: task(r, "T-DT-04")["required_test_ids"].remove(H.HISTORY_TEST)),
            ("AI-DENOM-SURVEY", lambda r, d: r.__setitem__(
                "tasks", [t for t in r["tasks"] if t["id"] != "T-DT-07"])),
            ("DENOM-BASIS", lambda r, d: task(r, "T-AP-04")["required_test_ids"].remove(H.BASIS_TEST)),
            ("DAILY-RATE", lambda r, d: task(r, "T-DT-05")["required_test_ids"].remove(H.DAILY_TEST)),
            ("PURPOSE-P01", lambda r, d: d.__setitem__("purpose", d["purpose"].replace("T-DT-07, ", ""))),
        ]
        for rule, mutate in cases:
            with self.subTest(rule=rule):
                registry, documents = copy.deepcopy(REGISTRY), copy.deepcopy(docs)
                mutate(registry, documents)
                rules = {finding.rule for finding in H.check(registry, documents)}
                self.assertIn(rule, rules)


if __name__ == "__main__":
    unittest.main()
