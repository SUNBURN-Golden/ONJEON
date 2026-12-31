"""Verify the visible conditions and the mutation detector in an actual Flutter test run."""
import json
import os
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [("decisive-conditions-not-hidden", "ActualEvent.test_decisive_conditions")]
CASES = {
    "actual_event decisive conditions precede a gated undetermined result",
    "actual_event mutation hides each decisive condition and fails review",
}


class ActualEvent(unittest.TestCase):
    def test_decisive_conditions(self):
        result = subprocess.run(
            ["flutter", "test", "--no-pub", "--machine", "test/actual_event"],
            cwd=Path(__file__).resolve().parents[3] / "apps/mobile", text=True, capture_output=True,
            env={**os.environ, "FLUTTER_SUPPRESS_ANALYTICS": "true", "DART_SUPPRESS_ANALYTICS": "true"},
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        # Flutter interleaves daemon notifications with test-protocol JSON objects.
        events = []
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if isinstance(event, list):
                self.assertTrue(all("event" in notice for notice in event))
                continue
            events.append(event)
        starts = {event["test"]["id"]: event["test"]["name"]
                  for event in events if event["type"] == "testStart"}
        completed = []
        for event in events:
            if event["type"] != "testDone" or event["hidden"]:
                continue
            self.assertEqual(event["result"], "success", event)
            self.assertFalse(event["skipped"], event)
            completed.append(starts[event["testID"]])
        self.assertCountEqual(completed, CASES)
        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue(events[-1]["success"])
