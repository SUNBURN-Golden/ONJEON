"""Registered tests fail if the selected native test was skipped or absent."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ('source-instructions-are-data', 'Acceptance.test_source_instructions_are_data'),
    ('O03-label-promotion', 'Acceptance.test_o03_label_promotion'),
]


class Acceptance(unittest.TestCase):
    def test_source_instructions_are_data(self):
        result = subprocess.run(["python3", "-I", "services/ai-review/tests/source_instructions.py"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("source-instructions-are-data PASS", result.stdout)

    def test_o03_label_promotion(self):
        case = "extraction_o03_label_promotion_needs_approved_dictionary_and_unambiguous_mapping"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-ai-review",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)
