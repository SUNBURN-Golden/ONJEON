"""The required ID needs actual, audited pilot observations."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import verify  # noqa: E402


TEST_IDS = [
    ("review-pilot-measurement-evidence", "Pilot.test_measured_report"),
]


class Pilot(unittest.TestCase):
    def test_measured_report(self):
        try:
            report = verify()
        except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError):
            self.fail("T-OP-03 requires a reviewed D-02 production pilot and matching D-19 measurements")
        self.assertEqual(report["decision"], "D-19")
        self.assertGreater(report["throughput"]["reviews"], 0)
        self.assertEqual(report["reextraction"]["comparisons"], report["throughput"]["reviews"])
