import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_collection_plan as plan


class Handoff(unittest.TestCase):
    def setUp(self):
        self.tasks = json.loads(plan.TASKS.read_text(encoding="utf-8"))["tasks"]

    def test_single_plan_no_network_authority(self):
        p = plan.project(self.tasks)
        self.assertEqual(set(p["coverage"]), {f"CRAWL-{i:02}" for i in range(1, 15)})
        self.assertEqual(p["coverage"]["CRAWL-03"], ["T-DT-05"])
        self.assertEqual(p["coverage"]["CRAWL-13"], ["T-OP-05"])
        self.assertEqual(p["coverage"]["CRAWL-14"], ["T-DT-03", "T-DT-04", "T-DT-05"])
        self.assertFalse(p["domestic_ip"] or p["dispatch"] or p["enqueue"])
        self.assertEqual((p["O17"], p["O19"]), ("UNREGISTERED", "UNREGISTERED"))

    def test_changed_states_and_incomplete_registry(self):
        for signals in ({"O19": "NEW"}, {"O19": True}, {"O17": "APPROVED"}, {"D": "UNREGISTERED"}):
            with self.assertRaises(ValueError):
                plan.project(self.tasks, signals)
        with self.assertRaises(ValueError):
            plan.project(self.tasks + self.tasks)
        with self.assertRaises(ValueError):
            plan.project([t for t in self.tasks if t["id"] != "T-OP-05"])
