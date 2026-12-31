"""Run individual Rust acceptance cases and require a real passing observation."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [
    ("switch-diff-evidence-trace", "Coverage.test_switch_diff_evidence_trace"),
    ("multi-contract-relation-trace", "Coverage.test_multi_contract_relation_trace"),
    ("plan-diff-includes-losses", "Coverage.test_plan_diff_includes_losses"),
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

    def test_switch_diff_evidence_trace(self):
        self.native(["-p", "onjeon-twin-runtime", "--test", "overlays"],
                    "plan_diff_switch_diff_evidence_trace")

    def test_multi_contract_relation_trace(self):
        self.native(["-p", "onjeon-twin-runtime", "--test", "overlays"],
                    "multi_contract_relation_trace")

    def test_plan_diff_includes_losses(self):
        self.native(["-p", "onjeon-twin-runtime", "--test", "overlays"],
                    "plan_diff_includes_losses")
