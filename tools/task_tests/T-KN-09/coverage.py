"""Run individual Rust acceptance cases and require a real passing observation."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [
    ("premium-basis-not-mixed", "Coverage.test_premium_basis_not_mixed"),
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

    def test_premium_basis_not_mixed(self):
        self.native(["--manifest-path", "services/knowledge/premium/Cargo.toml", "--test", "premium"],
                    "premium_basis_not_mixed")
