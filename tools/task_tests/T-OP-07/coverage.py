"""The copy and four-week checks each require actual rehearsal evidence."""
import unittest

from tools.rehearsal import preflight, recorded


TEST_IDS = [
    ("released-surfaces-no-review-claims", "Rehearsal.test_released_surfaces_no_review_claims"),
    ("rehearsal-operation-evidence", "Rehearsal.test_rehearsal_operation_evidence"),
]


class Rehearsal(unittest.TestCase):
    def observed(self, verify):
        try:
            return verify()
        except preflight.Blocked as error:
            self.fail(str(error))
        except (KeyError, TypeError, ValueError, AttributeError, OSError, OverflowError):
            raise AssertionError("invalid rehearsal or review receipt") from None

    def test_released_surfaces_no_review_claims(self):
        observations = self.observed(recorded.rendered)
        self.assertTrue({"/", "/coverage"} <= set(observations["web"]))
        self.assertTrue(observations["mobile"])

    def test_rehearsal_operation_evidence(self):
        rows = self.observed(recorded.operating_days)
        self.assertEqual(len(rows), 28)
        self.assertEqual(sum(row["critical_errors"] for row in rows), 0)
        self.assertTrue(all(row["sessions"] > 0 for row in rows))
