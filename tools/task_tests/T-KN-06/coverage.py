"""Registered tests fail if the selected native test was skipped or absent."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ('review-disagreement-holds', 'Acceptance.test_review_disagreement_holds'),
    ('review-provider-run-evidence', 'Acceptance.test_review_provider_run_evidence'),
]


class Acceptance(unittest.TestCase):
    def test_review_disagreement_holds(self):
        case = "review_disagreement_holds_and_never_counts_as_an_approval"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-ai-review",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_review_provider_run_evidence(self):
        directory = ROOT / "docs/release-readiness/evidence/T-KN-06"
        self.assertTrue((directory / "audit.json").is_file(), "D-02 real provider review receipt required")
        import sys
        sys.path.insert(0, str(ROOT / "tools/task_tests/T-OP-02"))
        try:
            from live_review import reviewed_manifest, check_access, load, listing, check_audit
            manifest = reviewed_manifest(ROOT, "T-KN-06", directory)
            access = load(directory / "access.json", manifest["access_sha256"])
            models, seen = check_access(ROOT, access)
            review = load(directory / "review.json", manifest["review_sha256"])
            self.assertFalse(check_audit(review, models, manifest["run_id"], listing(ROOT), seen))
            self.assertEqual(review["outcome"], "accepted")
        finally:
            sys.path.pop(0)
