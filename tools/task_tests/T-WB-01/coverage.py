"""Re-run the built site under isolated browser zoom and check the Orca record."""
import os
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [("public-web-accessibility", "Browser.test_routes")]
ROOT = Path(__file__).resolve().parents[3]


class Browser(unittest.TestCase):
    def test_routes(self):
        test = subprocess.run(
            ["xvfb-run", "-a", "npm", "test", "--", "public-web-accessibility"],
            env=dict(os.environ, ONJEON_PRIVATE_X11="1", NEXT_TELEMETRY_DISABLED="1"),
            cwd=ROOT / "apps/web", capture_output=True, text=True, timeout=240,
        )
        self.assertEqual(test.returncode, 0, test.stderr + test.stdout)
        self.assertIn("Chrome zoom 200% verified", test.stdout)
        self.assertIn("public-web-accessibility PASS · 9 routes", test.stdout)
        self.assertEqual(test.stdout.count("route PASS "), 9)
        speech = (ROOT / "docs/release-readiness/evidence/T-WB-01/run.log").read_text(encoding="utf-8")
        self.assertIn("Orca speech events", speech)
        self.assertIn("SPEECH OUTPUT: '온전 홈 link.", speech)
        self.assertIn("expanded", speech)
        self.assertIn("radio", speech)
