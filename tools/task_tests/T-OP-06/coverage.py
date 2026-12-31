"""Verify the measured inspection, preserving every unresolved control."""
import json
from pathlib import Path
import subprocess
import unittest

TEST_IDS = [("security-inspection-evidence", "Security.test_security_inspection")]
ROOT = Path(__file__).resolve().parents[3]


class Security(unittest.TestCase):
    def test_security_inspection(self):
        record = ROOT / "docs/release-readiness/evidence/T-OP-06/inspection.json"
        self.assertTrue(record.is_file())
        report = json.loads(record.read_bytes())
        self.assertEqual(report["scope"], "offline-synthetic")
        self.assertEqual(set(report["unresolved"]), {
            "user_documents", "parser", "release", "app", "ai", "collection", "transport",
            "secrets_management", "dependencies", "build", "access", "backup",
        })
        self.assertTrue(all(report["unresolved"].values()))
        self.assertEqual([len(item["results"]) for item in report["observations"]], [4, 1, 8])
        check = subprocess.run(["python3", "-I", "infra/security/inspection.py", "--verify"],
                               cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertEqual(check.stdout.splitlines(), [
            "PASS offline recovery, parser controls and isolation evidence",
            "OPEN 12 operational checks",
        ])
