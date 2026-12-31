"""Executable D-08 prerequisites for an offline, typed criteria release."""

from pathlib import Path
import subprocess
import unittest

TEST_IDS = [
    ("need-criteria-service-gate", "ApplicationTests.test_application"),
]

ROOT = Path(__file__).resolve().parents[3]


class ApplicationTests(unittest.TestCase):
    def test_application(self):
        completed = subprocess.run(
            ["cargo", "test", "--locked", "-p", "onjeon-criteria", "--lib", "application::tests::"],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        for case in (
            "application_missing_is_closed_and_no_default_is_exposed",
            "application_refuses_defaults_editorial_or_unverified_members",
            "application_requires_complete_approval_after_freeze",
            "application_correction_needs_a_new_release_reference",
        ):
            self.assertIn(f"test application::tests::{case} ... ok", completed.stdout.splitlines())
        self.assertRegex(completed.stdout, r"test result: ok\. [1-9]\d* passed; 0 failed; 0 ignored;")
