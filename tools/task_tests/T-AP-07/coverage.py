"""Registered tests fail if the selected native test was skipped or absent."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ('first-view-priority', 'Acceptance.test_first_view_priority'),
    ('decisive-conditions-not-hidden', 'Acceptance.test_decisive_conditions_not_hidden'),
    ('no-composite-score', 'Acceptance.test_no_composite_score'),
    ('comparison-independent-of-paid-fields', 'Acceptance.test_comparison_independent_of_paid_fields'),
]


class Acceptance(unittest.TestCase):
    def test_first_view_priority(self):
        widget = subprocess.run(["flutter", "test", "--no-pub", "compare", "--reporter", "expanded"],
                                cwd=ROOT / "apps/mobile", capture_output=True, text=True)
        self.assertEqual(widget.returncode, 0, widget.stderr + widget.stdout)
        self.assertIn("first-view-priority •", widget.stdout)
        self.assertIn("All tests passed!", widget.stdout)

    def test_decisive_conditions_not_hidden(self):
        case = "public::comparisons::tests::comparison_exclusion_changes_result"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_no_composite_score(self):
        case = "public::comparisons::tests::comparison_no_composite_score"
        result = subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "onjeon-api",
                                 case, "--", "--exact", "--format", "pretty", "--color", "never"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.splitlines().count(f"test {case} ... ok"), 1, result.stdout)

    def test_comparison_independent_of_paid_fields(self):
        import json
        import urllib.request
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        subprocess.run(["cargo", "build", "--locked", "--offline", "-p", "onjeon-api"],
                       check=True, cwd=ROOT, capture_output=True)
        with subprocess.Popen([ROOT / "target/debug/onjeon-api", ROOT / "docs/gates/s1/mock/release.json"],
                              stdout=subprocess.PIPE, text=True) as api:
            try:
                base = api.stdout.readline().strip()
                self.assertRegex(base, r"^http://127[.]0[.]0[.]1:[0-9]+$")
                original = {"concept_id": "fixed-accident", "scenario": {"facts": {"accident": True, "excluded": False}}}
                def send(payload):
                    with client.open(base + "/v1/comparisons", json.dumps(payload).encode(), timeout=5) as response:
                        return json.load(response)
                view = send(original)
                self.assertEqual(len(view["columns"]), 2)
                self.assertEqual(send(dict(original, advertising_fee=1000, commission=-1)), view)
                with client.open(base + "/health", timeout=5) as response:
                    self.assertEqual(json.load(response)["engine_calls"], 1)
            finally:
                api.terminate()
