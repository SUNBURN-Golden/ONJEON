"""Run the five M1 contract checks and require each native result."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [
    ("raw-asset-content-addressed", "M1Contracts.test_raw_asset"),
    ("source-observation-preserves-history", "M1Contracts.test_source_observation"),
    ("clause-occurrence-provenance", "M1Contracts.test_clause_occurrence"),
    ("code-set-edition-as-of", "M1Contracts.test_code_set"),
    ("parameter-table-observed-open-range", "M1Contracts.test_parameter_table"),
]


class M1Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_result = subprocess.run(
            ["cargo", "test", "--locked", "-p", "onjeon-contracts", "--lib", "tests::m1_",
             "--", "--format", "pretty", "--color", "never"],
            cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True,
        )

    def require_pass(self, name):
        result = self.run_result
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertRegex(result.stdout, r"(?m)^test result: ok\. 5 passed; 0 failed; 0 ignored;")
        self.assertEqual(result.stdout.splitlines().count(f"test tests::m1_{name} ... ok"), 1, result.stdout)

    def test_raw_asset(self):
        self.require_pass("raw_asset_content_addressed")

    def test_source_observation(self):
        self.require_pass("source_observation_preserves_history")

    def test_clause_occurrence(self):
        self.require_pass("clause_occurrence_provenance")

    def test_code_set(self):
        self.require_pass("code_set_edition_as_of")

    def test_parameter_table(self):
        self.require_pass("parameter_table_observed_open_range")
