"""Bind the study IDs to the shared DEC-D-16 judge. Never fall back to examples."""
from datetime import datetime, timezone
from pathlib import Path
import runpy
import subprocess
import unittest


TEST_IDS = [
    ("ux-prereg-frozen", "Study.test_frozen"),
    ("ux-confirmation-round-passed", "Study.test_confirmation"),
    ("ux-u7-explanation-vs-source", "Study.test_source_comparison"),
    ("user-comprehension-evidence", "Study.test_evidence"),
]
ROOT = Path(__file__).resolve().parents[3]
RESULT = ROOT / "docs/release-readiness/evidence/T-UX-01/confirmation-round.json"
PREREG = Path("docs/ux-tests/PREREG.md")
UX = runpy.run_path(str(ROOT / "tools/ci/ux_result.py"))


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Study(unittest.TestCase):
    def validated(self):
        self.assertTrue(RESULT.is_file() and RESULT.resolve() == RESULT,
                        "actual confirmation-round.json is missing or indirect")
        data = UX["load"](RESULT)
        copy = RESULT.parent / data["prereg"]["path"]
        self.assertTrue(copy.resolve() == copy and copy.is_relative_to(RESULT.parent)
                        and copy.is_file(), "missing or indirect frozen copy")
        return UX["validate"](data, RESULT.parent)

    def test_frozen(self):
        data = self.validated()
        prereg = data["prereg"]
        original = ROOT / PREREG
        self.assertTrue(original.is_file() and original.resolve() == original)
        committed = subprocess.check_output(["git", "show", f"HEAD:{PREREG}"], cwd=ROOT)
        self.assertEqual(original.read_bytes(), committed, "uncommitted preregistration change")
        self.assertEqual((RESULT.parent / prereg["path"]).read_bytes(), committed,
                         "frozen copy differs from committed PREREG")
        for task in UX["TASK_IDS"]:
            self.assertRegex(committed.decode(), rf"(?<![A-Za-z0-9]){task}(?![A-Za-z0-9])")
        last_change = subprocess.check_output(
            ["git", "log", "-1", "--format=%cI", "HEAD", "--", str(PREREG)],
            cwd=ROOT, text=True,
        ).strip()
        started = instant(data["round"]["started_at"])
        self.assertLess(instant(last_change), started, "PREREG changed after the recorded start")
        self.assertLess(instant(prereg["frozen_at"]), started)
        self.assertLessEqual(started, datetime.now(timezone.utc))

    def test_confirmation(self):
        data = self.validated()
        self.assertEqual(data["round"]["kind"], "confirmation")
        self.assertIs(data["round"]["round_1_included"], False)
        self.assertEqual(set(data["tasks"]), set(UX["TASK_IDS"]))
        for row in data["tasks"].values():
            self.assertEqual(row["n"], data["round"]["fresh_participants"])

    def test_source_comparison(self):
        u7 = self.validated()["tasks"]["U7"]
        self.assertEqual(u7["kind"], "explanation_vs_source")
        numerator, denominator = UX["THRESHOLDS"]["U7"]
        self.assertGreaterEqual(u7["k"] * denominator, u7["n"] * numerator)
        self.assertLess(u7["same_misunderstanding_max"], UX["SAME_MISUNDERSTANDING_LIMIT"])

    def test_evidence(self):
        data = self.validated()
        self.assertTrue(data["reporting"]["k_of_n"])
        self.assertIs(data["reporting"]["claims_before_confirmation"], False)
        for args in (["--contract"], ["--result", str(RESULT.relative_to(ROOT))]):
            result = subprocess.run(["python3", "-I", "tools/ci/check_ux_test_result.py", *args],
                                    cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("DEC-D-16", result.stdout)
