"""Routed widget regressions plus separate seven-screen and device gates."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[3]
MOBILE = ROOT / "apps/mobile"
EVIDENCE = ROOT / "docs/release-readiness/evidence/T-MB-03"
SCREENS = {"home", "coverage", "comparison", "what_if", "actual_event", "my_design", "plan_diff"}
TEST_IDS = [
    ("first-view-priority", "MobileRelease.test_first_view"),
    ("decisive-conditions-not-hidden", "MobileRelease.test_decisive_conditions"),
    ("no-composite-score", "MobileRelease.test_no_score"),
    ("mobile-screen-accessibility", "MobileRelease.test_accessibility"),
]


def score_fields(node):
    """Inspect field names, including camelCase in nested request/response models."""
    if isinstance(node, list):
        for item in node:
            yield from score_fields(item)
    elif isinstance(node, dict):
        for key, item in node.items():
            tokens = re.sub(r"([a-z])([A-Z])", r"\1_\2", key).lower()
            if re.search(r"(^|[_-])(score|rank|ranking|recommendation|best)($|[_-])", tokens):
                yield key
            yield from score_fields(item)


class MobileRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_widgets = subprocess.run(
            ["flutter", "test", "--no-pub", "--reporter", "expanded", "--concurrency=1",
             "test/mobile_release_test.dart", "test/coverage_detail_test.dart",
             "test/actual_event", "test/my_design", "test/accessibility_test.dart",
             "test/states_test.dart", "compare/first_view_test.dart"],
            cwd=MOBILE, capture_output=True, text=True, timeout=180,
            env={**os.environ, "CI": "true", "FLUTTER_SUPPRESS_ANALYTICS": "true",
                 "DART_SUPPRESS_ANALYTICS": "true"},
        )

    def widgets(self, criterion, *other_cases):
        result = self.run_widgets
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        passed = re.findall(r"(?m)^\d+:\d+ \+(\d+): All tests passed!$", result.stdout)
        self.assertEqual(len(passed), 1, result.stdout)
        self.assertGreaterEqual(int(passed[0]), 43)
        self.assertNotRegex(result.stdout, r"\+\d+ [~-]\d+|\[E\]")
        self.assertIn("mobile_release_test.dart: MB03 " + criterion + " ", result.stdout)
        for title in other_cases:
            self.assertIn(".dart: " + title, result.stdout)
        # Extract actual routed observations only. A standalone panel or test
        # title cannot satisfy the screen inventory.
        observed = set(re.findall(rf"(?m)^MB03 observed {criterion} (\w+)$", result.stdout))
        self.assertIn("home", observed)
        with self.subTest(criterion=criterion, scope="seven routed screens"):
            self.assertEqual(observed, SCREENS, f"unverified routes: {sorted(SCREENS - observed)}")

    def test_first_view(self):
        self.widgets("first-view-priority", "first-view-priority • amount, exclusion",
                     "MB03 distinct source keeps its own one-tap link")
        # Separate first-viewport comparison evidence from a source navigation
        # screenshot, which may already have been scrolled.
        catalog = EVIDENCE / "first-view.json"
        self.assertTrue(catalog.is_file(), "missing seven-screen reference and capture comparisons")
        rows = json.loads(catalog.read_text(encoding="utf-8"))
        self.assertEqual(set(rows), SCREENS)
        for screen, row in rows.items():
            self.assertEqual(set(row["initial_view"]), {"situation", "coverage", "differences", "questions"})
            for visible in row["initial_view"].values():
                self.assertIs(visible, True)
            for metric, maximum in (("position_error_dp", 2), ("delta_e", 3)):
                self.assertIn(type(row[metric]), (float, int))
                self.assertTrue(0 <= row[metric] <= maximum)
            for kind in ("reference", "capture"):
                file = EVIDENCE / f"{screen}-{kind}.png"
                self.assertTrue(file.is_file() and not file.is_symlink(), file.name)
                data = file.read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n") and b"IDAT" in data)
                self.assertEqual(hashlib.sha256(data).hexdigest(), row[kind + "_sha256"])

    def test_decisive_conditions(self):
        self.widgets("decisive-conditions-not-hidden",
                     "decisive-conditions-not-hidden • all conditions precede coverage amounts",
                     "actual_event decisive conditions precede a gated undetermined result",
                     "actual_event mutation hides each decisive condition and fails review")
        self.assertIn("MB03 observed decisive-conditions-not-hidden what_if", self.run_widgets.stdout)

    def test_no_score(self):
        schemas = ROOT / "packages/schemas"
        files = [*schemas.glob("json/*.schema.json"), *schemas.glob("openapi/*.v1.yaml")]
        self.assertTrue({"public.v1.yaml", "personal.v1.yaml", "console.v1.yaml",
                         "coverage_detail.schema.json", "compare_view.schema.json",
                         "plan_view.schema.json", "public_scenario_result.schema.json"}
                        <= {file.name for file in files})
        for path in [*files, ROOT / "docs/gates/s1/mock/api.json"]:
            self.assertEqual(list(score_fields(json.loads(path.read_text(encoding="utf-8")))), [], path.name)
        mutation = {"allOf": [{"properties": {"compositeScore": {}, "rank": {}}}]}
        self.assertCountEqual(score_fields(mutation), ["compositeScore", "rank"])
        self.widgets("no-composite-score", "no-composite-score • all diff labels are factual",
                     "plan-diff-displays-losses • every reduction is explicit before any gain")
        self.assertIn("MB03 observed no-composite-score what_if", self.run_widgets.stdout)

    def test_accessibility(self):
        self.widgets("mobile-screen-accessibility",
                     "tabs expose names, selected state and working screen-reader actions",
                     "entry heading and choices follow the visible reading order",
                     "entry, banner and all four tabs fit and work at 360 px and 200% text",
                     "frames fit a 360px width at 200% text without overflow")
        for reader, platform in (("TalkBack", "Android"), ("VoiceOver", "iOS")):
            with self.subTest(reader=reader):
                record = EVIDENCE / f"{reader}.json"
                self.assertTrue(record.is_file(), f"missing {reader} device execution record")
                run = json.loads(record.read_text(encoding="utf-8"))
                self.assertEqual(run["platform"], platform)
                self.assertEqual(run["reader"], reader)
                for key in ("device", "os_version", "app_build", "executed_at"):
                    self.assertIsInstance(run[key], str)
                    self.assertTrue(run[key].strip())
                self.assertEqual(set(run["screens"]), SCREENS)
                for result in run["screens"].values():
                    for key in ("utterance", "reading_order", "activation_result"):
                        self.assertIsInstance(result[key], str)
                        self.assertTrue(result[key].strip())
                    self.assertIs(result["passed"], True)
