"""Only in-memory controls. No test record is accepted as deployment evidence."""
from datetime import date, timedelta
from pathlib import Path
import runpy
import unittest

P = runpy.run_path(str(Path(__file__).with_name("preflight.py")))


class Controls(unittest.TestCase):
    def setUp(self):
        self.start = date(2001, 1, 1)
        self.end = self.start + timedelta(days=28)
        self.deploy = {
            "environment": "rehearsal", "commit": "a"*40,
            "web": {"command": "next build", "commit": "a"*40, "sha256": "b"*64, "deployed_sha256": "b"*64},
            "mobile": {"command": "flutter build", "commit": "a"*40, "sha256": "c"*64, "deployed_sha256": "c"*64},
            "rollback": {"candidate": "a"*40, "previous": "d"*40, "restored": "d"*40},
            "first_full_day_kst": self.start.isoformat(),
            "smoke": {"/": 200, "/coverage": 200, "app": "opened"},
            "screens": {"web": {"/": ["ready"], "/coverage": ["ready"]}, "mobile": {"home": sorted(P["SCREENS"])}},
        }
        identity = P["release"](self.deploy)
        self.days = [{"day_kst": (self.start + timedelta(days=i)).isoformat(), "sessions": 1,
                      "critical_errors": 0, "environment": "rehearsal", "release": identity} for i in range(28)]
        self.copy = {"environment": "rehearsal", "release": identity,
                     "distribution": {"web": "공시", "mobile": "공시"},
                     "assembled_response": {"web": "확인", "mobile": "확인"}}
        for key, inventory in self.deploy["screens"].items():
            self.copy[key] = {screen: {state: {"rendered": "공시", "accessibility_name": "확인"}
                                       for state in states} for screen, states in inventory.items()}

    def test_release_identity_smoke_and_rollback(self):
        for field, key, value in (("web", "commit", "e"*40), ("mobile", "command", "flutter test"),
                                  ("mobile", "deployed_sha256", "f"*64), ("smoke", "/coverage", 404),
                                  ("rollback", "restored", "a"*40)):
            with self.subTest(key=key):
                changed = {**self.deploy, field: {**self.deploy[field], key: value}}
                with self.assertRaises(ValueError):
                    P["release"](changed)

    def test_duration_and_zero_critical_errors(self):
        verify = P["daily"]
        verify(self.deploy, self.days, self.end)
        with self.assertRaises(ValueError):
            verify(self.deploy, self.days, self.end - timedelta(days=1))
        with self.assertRaises(ValueError):
            verify(self.deploy, self.days[:-1], self.end)
        for key, value in (("critical_errors", 1), ("critical_errors", False), ("sessions", 0),
                           ("release", {}), ("environment", "fixture"), ("day_kst", self.start.isoformat())):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(self.deploy, [*self.days[:-1], {**self.days[-1], key: value}], self.end)

    def test_missing_and_disallowed_copy(self):
        verify = P["surfaces"]
        verify(self.deploy, self.copy)
        for row, key in ((self.copy["distribution"], "web"), (self.copy["assembled_response"], "mobile"),
                         (self.copy["mobile"]["home"]["loading"], "accessibility_name")):
            previous = row[key]
            row[key] = "전문가\u200b검수"
            with self.assertRaises(ValueError):
                verify(self.deploy, self.copy)
            row[key] = previous
        self.copy["mobile"]["home"].pop("empty")
        with self.assertRaises(ValueError):
            verify(self.deploy, self.copy)

    def test_duplicate_json_keys(self):
        with self.assertRaises(ValueError):
            P["fields"]([("critical_errors", 1), ("critical_errors", 0)])
