"""Require the complete private-boundary integration suite to run."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [("private-data-does-not-leak", "PersonalBoundary.test_no_leak")]
CASES = (
    "cross_account_errors_are_indistinguishable_and_uncacheable",
    "logs_expose_status_only",
    "analytics_rejects_sensitive_replies",
    "crash_reports_exclude_body_and_free_text",
    "search_and_public_destinations_reject_policy_data",
    "external_ai_and_third_parties_stay_disabled_even_with_consent",
    "console_has_no_identifiers_or_sensitive_fields",
    "denominator_signal_is_never_queued",
)


class PersonalBoundary(unittest.TestCase):
    def test_no_leak(self):
        result = subprocess.run(
            ["cargo", "test", "--locked", "-p", "onjeon-personal", "--test", "leak",
             "--", "--format", "pretty", "--color", "never"],
            cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        for case in CASES:
            self.assertEqual(result.stdout.splitlines().count(f"test leak_{case} ... ok"), 1, result.stdout)
        self.assertRegex(result.stdout, r"(?m)^test result: ok\. 8 passed; 0 failed; 0 ignored;")
        case = "personal_leak_no_shared_cache_cross_session_or_replay_after_consent_withdrawal"
        api = subprocess.run(
            ["cargo", "test", "--locked", "-p", "onjeon-api", "--test", "leak", case,
             "--", "--exact", "--format", "pretty", "--color", "never"],
            cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True,
        )
        self.assertEqual(api.returncode, 0, api.stderr + api.stdout)
        self.assertEqual(api.stdout.splitlines().count(f"test {case} ... ok"), 1, api.stdout)
        self.assertRegex(api.stdout, r"(?m)^test result: ok\. 1 passed; 0 failed; 0 ignored;")
