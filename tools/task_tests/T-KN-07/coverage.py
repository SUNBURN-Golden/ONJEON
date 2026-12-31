"""Registered tests fail if the selected native test was skipped or absent."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ('release-frozen-members', 'Acceptance.test_release_frozen_members'),
    ('release-referenced-nodes-frozen', 'Acceptance.test_release_referenced_nodes_frozen'),
    ('release-usage-restriction-separate', 'Acceptance.test_release_usage_restriction_separate'),
    ('release-future-supersedes-frozen', 'Acceptance.test_release_future_supersedes_frozen'),
]


class Acceptance(unittest.TestCase):
    def test_release_frozen_members(self):
        case = "release::tests::release_frozen_members"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-knowledge",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_release_referenced_nodes_frozen(self):
        case = "release::tests::release_referenced_nodes_frozen"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-knowledge",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_release_usage_restriction_separate(self):
        case = "release::tests::release_usage_restriction_separate"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-knowledge",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_release_future_supersedes_frozen(self):
        case = "release::tests::release_future_supersedes_frozen"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-knowledge",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)
