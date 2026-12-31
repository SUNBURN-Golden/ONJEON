"""Run individual Rust acceptance cases and require a real passing observation."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [
    ("denominator-two-path-survey", "Coverage.test_denominator_two_path_survey"),
    ("denominator-agreement-not-completeness", "Coverage.test_denominator_agreement_not_completeness"),
]


class Coverage(unittest.TestCase):
    def native(self, target, name):
        result = subprocess.run(
            ["cargo", "test", "--locked", *target, name, "--", "--exact", "--format", "pretty", "--color", "never"],
            cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines().count(f"test {name} ... ok"), 1, result.stdout)
        self.assertRegex(result.stdout, r"(?m)^test result: ok\. 1 passed; 0 failed; 0 ignored;")

    def test_denominator_two_path_survey(self):
        self.native(["-p", "onjeon-collect", "--lib"],
                    "discovery::tests::denominator_two_path_survey")

    def test_denominator_agreement_not_completeness(self):
        self.native(["-p", "onjeon-collect", "--lib"],
                    "discovery::tests::denominator_agreement_not_completeness")
