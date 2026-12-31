"""Local service regression plus independent observations on the public candidate."""
import json
from pathlib import Path
import subprocess
import unittest

TEST_IDS = [("rollback-manifest-swap", "Rollback.test_manifest_swap")]
ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "docs/release-readiness/evidence/T-OP-05"


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate evidence field")
    return dict(pairs)


class Rollback(unittest.TestCase):
    def test_manifest_swap(self):
        for name in ("circuit_breaker", "rollback"):
            drill = subprocess.run(["bash", f"tools/drills/{name}.sh"],
                                   cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(drill.returncode, 0, drill.stderr)
            self.assertEqual((EVIDENCE / f"{name}.log").read_bytes(), drill.stdout.encode())
        # The synthetic drill cannot be the only evidence for I16.
        record = EVIDENCE / "public-candidate.json"
        self.assertTrue(record.is_file() and not record.is_symlink(),
                        "missing public release candidate rollback observations")
        doc = json.loads(record.read_bytes(), object_pairs_hook=unique)
        self.assertEqual(doc["environment"], "public-candidate")
        tree = subprocess.check_output(["git", "rev-parse", "HEAD:services/api"], cwd=ROOT, text=True)
        self.assertEqual(doc["api_tree"], tree.strip())
        before, after = doc["before"], doc["after"]
        for row in (before, after):
            self.assertRegex(row["active"], r"^rel:[0-9]{8}-[0-9]+\Z")
            self.assertEqual(row["dangerous_history"], "hold")
            self.assertIn(row["usage_restriction"], {"circuit_breaker", "hold"})
            self.assertIs(row["new_calculation_blocked"], True)
        self.assertNotEqual(before["active"], after["active"])
        self.assertEqual(doc["prior_reader_after_swap"], before["active"])
        self.assertEqual(before["usage_restriction"], after["usage_restriction"])
        self.assertEqual(before["sha256"], after["sha256"])
        self.assertEqual(set(after["sha256"]), {before["active"], after["active"]})
        for files in after["sha256"].values():
            self.assertEqual(set(files), {"manifest", "source", "rule"})
            for digest in files.values():
                self.assertRegex(digest, r"^[0-9a-f]{64}\Z")
        self.assertNotEqual(*(row["manifest"] for row in after["sha256"].values()))
        self.assertEqual(doc["active_after_rejected_tamper"],
                         dict.fromkeys(("manifest", "source", "rule"), before["active"]))
