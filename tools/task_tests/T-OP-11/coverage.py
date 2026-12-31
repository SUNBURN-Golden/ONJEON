"""Read existing observations only. Never provision or deploy from a test."""
import unittest

from tools.rehearsal import preflight, recorded


TEST_IDS = [
    ("rehearsal-environment-deploy", "Deployment.test_rehearsal_environment_deploy"),
]


class Deployment(unittest.TestCase):
    def test_rehearsal_environment_deploy(self):
        try:
            result = recorded.deployment()
        except preflight.Blocked as error:
            self.fail(str(error))
        except (KeyError, TypeError, ValueError, AttributeError, OSError, OverflowError):
            raise AssertionError("invalid rehearsal deployment or review receipt") from None
        self.assertEqual(result["environment"], "rehearsal")
        self.assertEqual(result["smoke"], {"/": 200, "/coverage": 200, "app": "opened"})
        self.assertNotEqual(result["rollback"]["restored"], result["commit"])
