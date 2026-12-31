"""Run individual Rust acceptance cases and require a real passing observation."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [
    ("uncertainty-partial-hold", "Coverage.test_uncertainty_partial_hold"),
    ("partial-hold-independent-contract-kept", "Coverage.test_partial_hold_independent_contract_kept"),
    ("no-completeness-from-equal-candidates", "Coverage.test_no_completeness_from_equal_candidates"),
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

    def test_uncertainty_partial_hold(self):
        self.native(["-p", "onjeon-twin-runtime", "--test", "dependency"],
                    "dependency_uncertainty_partial_hold")

    def test_partial_hold_independent_contract_kept(self):
        self.native(["-p", "onjeon-twin-runtime", "--test", "dependency"],
                    "dependency_partial_hold_independent_contract_kept")

    def test_no_completeness_from_equal_candidates(self):
        self.native(["-p", "onjeon-twin-runtime", "--test", "dependency"],
                    "dependency_no_completeness_from_equal_candidates")
