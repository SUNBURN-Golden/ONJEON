"""Registered tests fail if the selected native test was skipped or absent."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ('decisive-conditions-not-hidden', 'Acceptance.test_decisive_conditions_not_hidden'),
    ('evidence-chain-contract', 'Acceptance.test_evidence_chain_contract'),
]


class Acceptance(unittest.TestCase):
    def test_decisive_conditions_not_hidden(self):
        case = "public::coverages::tests::coverage_decisive_conditions_not_hidden"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_evidence_chain_contract(self):
        case = "tests::coverage_evidence_chain_contract"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)
