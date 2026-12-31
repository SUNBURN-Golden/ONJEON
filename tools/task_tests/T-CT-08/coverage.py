"""Check both JSON Schema and serde rejection at the shared amount boundary."""
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ("amount-evidence-axes-required", "AmountEvidence.test_required_axes"),
]


class AmountEvidence(unittest.TestCase):
    def test_required_axes(self):
        schema = subprocess.run(
            [sys.executable, "-I", "-m", "unittest", "discover", "-v",
             "-s", "packages/schemas/codegen/tests", "-p", "test_schemas.py",
             "-k", "Fixtures.test_amount_evidence_axes_required"],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(schema.returncode, 0, schema.stderr + schema.stdout)
        self.assertIn("test_amount_evidence_axes_required", schema.stderr)
        self.assertRegex(schema.stderr, r"(?m)^Ran 1 test in .*\n\nOK\s*\Z")
        for case in ("amount_evidence_axes_required", "headline_amount_requires_valid_confirmed_scenario_and_terms"):
            name = f"tests::view_model_tests::{case}"
            result = subprocess.run(
                ["cargo", "test", "--locked", "-p", "onjeon-contracts", "--lib", name,
                 "--", "--exact", "--format", "pretty", "--color", "never"],
                cwd=ROOT, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(result.stdout.splitlines().count(f"test {name} ... ok"), 1, result.stdout)
            self.assertRegex(result.stdout, r"(?m)^test result: ok\. 1 passed; 0 failed; 0 ignored;")
