"""Replay the example screens, including real HTTP and the isolated plan-diff widget."""
from pathlib import Path
import subprocess
import unittest

TEST_IDS = [
    ("first-view-priority", "Design.test_first_view"),
    ("decisive-conditions-not-hidden", "Design.test_conditions"),
    ("no-composite-score", "Design.test_factual_diff"),
    ("plan-diff-displays-losses", "Design.test_losses"),
]
ROOT = Path(__file__).resolve().parents[3]


class Design(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.widgets = subprocess.run(
            ["flutter", "test", "--no-pub", "--reporter", "expanded", "--concurrency=1", "test/my_design", "test/actual_event",
             "test/coverage_detail_test.dart"], cwd=ROOT / "apps/mobile", capture_output=True, text=True, timeout=180)

    def check_widget(self, text):
        self.assertEqual(self.widgets.returncode, 0, self.widgets.stdout + self.widgets.stderr)
        self.assertIn(text, self.widgets.stdout)
        self.assertIn("All tests passed!", self.widgets.stdout)

    def test_first_view(self):
        check = subprocess.run(["bash", "tools/gate/s1_mock.sh"], cwd=ROOT, capture_output=True,
                               text=True, timeout=360)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertIn("T-OP-10 PASS environment=test", check.stdout)
        self.check_widget("latest budget input cancels both pending and late responses")

    def test_conditions(self):
        self.check_widget("actual_event mutation hides each decisive condition")
        self.check_widget("decisive-conditions-not-hidden •")

    def test_factual_diff(self):
        self.check_widget("no-composite-score •")

    def test_losses(self):
        self.check_widget("plan-diff-displays-losses •")
