"""Registered tests fail if the selected native test was skipped or absent."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ('coverage-status-counts-acquired-only', 'Acceptance.test_coverage_status_counts_acquired_only'),
    ('coverage-copy-requires-denominator', 'Acceptance.test_coverage_copy_requires_denominator'),
    ('coverage-denominator-basis-independent', 'Acceptance.test_coverage_denominator_basis_independent'),
]


class Acceptance(unittest.TestCase):
    def test_coverage_status_counts_acquired_only(self):
        case = "public::coverage_status::tests::coverage_status_counts_acquired_only"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_coverage_copy_requires_denominator(self):
        case = "public::coverage_status::tests::coverage_copy_requires_denominator"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_coverage_denominator_basis_independent(self):
        case = "public::coverage_status::tests::coverage_denominator_basis_independent"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)
