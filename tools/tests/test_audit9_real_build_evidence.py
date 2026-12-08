"""Audit 9: the plan must require real builds and a deployed rehearsal environment.

Baseline finding: every acceptance command was a unit/widget test, `web-coverage`
stopped at `cargo test ... coverage_status` plus `check_i17.py`, and T-OP-07 was a
synthetic rehearsal whose only write grant was `docs/rehearsal/**`.

These tests pin the repaired task contract and exercise the static checker with
mutations. They do not run a build or a deployment and are not release evidence.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))
import check_build_evidence as B  # noqa: E402

BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
SPEC = BUNDLE / "03_작업명세.md"
REGISTRY = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
TASKS = {task["id"]: task for task in REGISTRY["tasks"]}
FEATURES = {feature["id"]: feature for feature in REGISTRY["feature_registry"]}


class RealBuildAcceptance(unittest.TestCase):
    def test_web_acceptance_requires_next_build_and_a_rendered_coverage_route(self):
        self.assertIn("cd apps/web && npx next build", TASKS["T-WB-01"]["tests"])
        self.assertIn("cd apps/web && npm test -- coverage", TASKS["T-WB-01"]["tests"])
        for fid in ("web-static", "web-coverage", "web-releases", "web-legal"):
            with self.subTest(feature=fid):
                self.assertTrue(any("next build" in test for test in FEATURES[fid]["acceptance_tests"]))
        self.assertTrue(any("next build" in text for text in TASKS["T-WB-01"]["done_criteria"]))

    def test_mobile_acceptance_requires_a_real_flutter_build(self):
        self.assertIn("cd apps/mobile && flutter build apk --debug", TASKS["T-MB-03"]["tests"])
        for fid in ("entry-points", "screen-states"):
            with self.subTest(feature=fid):
                self.assertTrue(any("flutter build" in test for test in FEATURES[fid]["acceptance_tests"]))
        self.assertTrue(any("flutter build" in text for text in TASKS["T-MB-03"]["done_criteria"]))

    def test_web_coverage_is_not_backend_only(self):
        acceptance = FEATURES["web-coverage"]["acceptance_tests"]
        self.assertIn("cargo test -p onjeon-api coverage_status", acceptance)
        self.assertIn("python3 -I tools/ci/check_i17.py", acceptance)
        self.assertTrue(any("next build" in test for test in acceptance))
        self.assertTrue(any("npm test -- coverage" in test for test in acceptance))
        self.assertIn("next build", FEATURES["web-coverage"]["evidence"])


class RehearsalEnvironment(unittest.TestCase):
    def test_a_real_environment_task_exists_and_precedes_the_rehearsal(self):
        environment = TASKS["T-OP-11"]
        rehearsal = TASKS["T-OP-07"]
        self.assertIn("T-OP-11", rehearsal["prereq_tasks"])
        self.assertIn("path:tools/rehearsal/**", rehearsal["consumes"])
        self.assertTrue(any("deploy" in test and "rehearsal" in test for test in environment["tests"]))
        self.assertTrue(any("build" in text and "배포" in text for text in environment["done_criteria"]))
        self.assertTrue(any("리허설 환경" in text and "배포" in text for text in rehearsal["done_criteria"]))
        self.assertIn("T-OP-11", FEATURES["rehearsal"]["tasks"])

    def test_the_environment_task_is_gated_by_the_operations_environment_decision(self):
        self.assertEqual(["D-03"], TASKS["T-OP-11"]["decision_gates"]["start"])
        self.assertIn("T-OP-11", REGISTRY["decision_index"]["D-03"]["start"])

    def test_t_op_07_records_the_deployed_commit_and_artifact_hashes(self):
        criteria = " ".join(TASKS["T-OP-07"]["done_criteria"])
        for phrase in ("T-OP-11", "next build", "flutter build", "산출물 해시"):
            self.assertIn(phrase, criteria)


class SpecDocument(unittest.TestCase):
    """The generated spec tables must stay well formed and match the registry."""

    @staticmethod
    def _section(heading):
        lines = SPEC.read_text(encoding="utf-8").splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith(heading))
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        return lines[start:end]

    def test_change_table_rows_are_two_cells_and_not_split(self):
        lines = self._section("## 3.")
        header = next(i for i, line in enumerate(lines) if line.startswith("| 지적"))
        rows = []
        index = header
        while index < len(lines) and lines[index].startswith("|"):
            rows.append(lines[index])
            index += 1
        self.assertEqual([], [line for line in lines[index:] if line.startswith("|")],
                         "a blank line must not terminate the change table")
        for row in rows:
            with self.subTest(row=row[:40]):
                self.assertEqual(2, len(row.strip().strip("|").split("|")))
        labels = [row.strip().strip("|").split("|")[0].strip() for row in rows[2:]]
        self.assertIn("Audit 9 실제 빌드·리허설 환경", labels)
        self.assertIn("제품 목적 대응표(09) 연결", labels)

    def test_web_task_paths_match_the_registry(self):
        row = next(line for line in SPEC.read_text(encoding="utf-8").splitlines()
                   if line.startswith("| T-WB-01 |") and "공개 웹 전 경로" in line)
        cells = row.strip().strip("|").split("|")
        self.assertEqual(12, len(cells))
        for path in TASKS["T-WB-01"]["allowed_paths"]:
            with self.subTest(path=path):
                self.assertIn(path, cells[8])


class StaticChecker(unittest.TestCase):
    def test_live_contract_passes(self):
        self.assertEqual([], B.check(REGISTRY))

    def test_removing_real_builds_or_the_deploy_fails(self):
        cases = [
            ("BUILD-WEB", lambda r: next(t for t in r["tasks"] if t["id"] == "T-WB-01")["tests"].remove("cd apps/web && npx next build")),
            ("BUILD-MOBILE", lambda r: next(t for t in r["tasks"] if t["id"] == "T-MB-03")["tests"].remove("cd apps/mobile && flutter build apk --debug")),
            ("DEPLOY-REHEARSAL", lambda r: next(t for t in r["tasks"] if t["id"] == "T-OP-07")["prereq_tasks"].remove("T-OP-11")),
            ("DEPLOY-REHEARSAL", lambda r: next(t for t in r["tasks"] if t["id"] == "T-OP-11")["tests"].__setitem__(slice(None), ["시험 (운영 기록)"])),
        ]
        for expected, mutate in cases:
            with self.subTest(rule=expected):
                registry = copy.deepcopy(REGISTRY)
                mutate(registry)
                self.assertIn(expected, {finding.rule for finding in B.check(registry)})


if __name__ == "__main__":
    unittest.main()
