"""P16, P18 and the live one-tap path use the real Flutter widget binding."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ("decisive-conditions-not-hidden", "Mobile.test_order"),
    ("condition-labels-factual", "Mobile.test_labels"),
    ("screen-evidence-chain", "Mobile.test_trace"),
]


class Mobile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = subprocess.run(["bash", "tools/gate/s1_mock.sh"], cwd=ROOT,
                                  capture_output=True, text=True, timeout=360)
        cls.widget = subprocess.run(["flutter", "test", "--no-pub", "test/coverage_detail_test.dart",
                                     "--reporter", "expanded"], cwd=ROOT / "apps/mobile",
                                    capture_output=True, text=True, timeout=150)

    def verify_widget(self, test):
        self.assertEqual(self.widget.returncode, 0, self.widget.stderr + self.widget.stdout)
        self.assertIn(test + " •", self.widget.stdout)
        self.assertIn("All tests passed!", self.widget.stdout)

    def test_order(self):
        self.verify_widget("decisive-conditions-not-hidden")

    def test_labels(self):
        self.verify_widget("condition-labels-factual")

    def test_trace(self):
        self.verify_widget("screen-evidence-chain")
        self.assertEqual(self.live.returncode, 0, self.live.stderr + self.live.stdout)
        self.assertIn("screen-evidence-chain PASS", self.live.stdout)
        self.assertIn("T-OP-10 PASS environment=test", self.live.stdout)
