"""Negative controls for the rehearsal adapters. No real evidence writes or Git commands."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.rehearsal import preflight, recorded  # noqa: E402


class RecordedChecks(unittest.TestCase):
    def test_missing_receipts_and_records_block(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(preflight, "EVIDENCE", Path(tmp).resolve()):
            for verify, task, name in [
                (recorded.deployment, "T-OP-11", "deployment.json"),
                (recorded.operating_days, "T-OP-07", "days.json"),
                (recorded.rendered, "T-OP-07", "surfaces.json"),
            ]:
                with self.subTest(name=name):
                    with self.assertRaisesRegex(preflight.Blocked, name):
                        verify()
                    directory = preflight.EVIDENCE / task
                    directory.mkdir(exist_ok=True)
                    (directory / name).write_text("{}")
                    with self.assertRaisesRegex(preflight.Blocked, "audit.json"):
                        verify()

    def test_receipt_requires_reviewed_bytes_and_direct_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "sample.json"
            valid = b'{"sessions":1}'
            path.write_bytes(valid)
            digest = recorded.sha256(valid)
            self.assertEqual(recorded.pinned(path, digest), {"sessions": 1})
            alias = path.with_name("alias.json")
            alias.symlink_to(path)
            with self.assertRaises(preflight.Blocked):
                recorded.pinned(alias, digest)
            path.write_bytes(b'{"sessions":2}')
            with self.assertRaises(preflight.Blocked):
                recorded.pinned(path, digest)
            for malformed in [b'{"sessions":1,"sessions":2}', b'{"count":NaN}']:
                path.write_bytes(malformed)
                with self.assertRaises(preflight.Blocked):
                    recorded.pinned(path, recorded.sha256(malformed))

    def test_local_or_mixed_metadata_rejected(self):
        for value in [{"environment": "test"}, {"origin": "fixture"}, {"mock": True},
                      {"dry_run": True}, {"local": True}, {"fixture_only": 0},
                      {"publication_state": "fixture_only"}, {"profile": "mock"}]:
            with self.subTest(value=value), self.assertRaises(preflight.Blocked):
                recorded.check_metadata({"web": [{"nested": value}]})
        for name in ("local", "stage-mock-3", "fixture:app", "localhost:8000"):
            with self.subTest(name=name), self.assertRaises(preflight.Blocked):
                recorded.deployment_id(name)

    def test_deferred_or_unrelated_decision_cannot_authorize_rehearsal(self):
        with patch.object(recorded, "git", return_value=b"unrelated") as query:
            for ref in ("DEC-D-03", "../unsafe", "DEC-D-03/../../other"):
                with self.subTest(ref=ref), self.assertRaises(preflight.Blocked):
                    recorded.check_decision({"decision_ref": ref}, "a" * 40)
            query.assert_not_called()
            with self.assertRaises(preflight.Blocked):
                recorded.check_decision({"decision_ref": "DEC-D-04",
                                         "decision_sha256": recorded.sha256(b"unrelated")}, "a" * 40)

    def test_rehearsal_requires_affirmative_scoped_owner_decision(self):
        approval = (b"| decision_id | DEC-D-99 |\n| scope | DEC-D-03 rehearsal |\n"
                    b"| decision | approved |\n| decided_by | owner |\n")
        for doc in [b"D-03 rehearsal remains blocked", b"D-03 rehearsal remains blocked\n" + approval, approval.replace(b"approved", b"deferred"),
                    approval.replace(b"owner", b"author"), approval.replace(b"D-03", b"D-04"),
                    approval + b"| decision | blocked |\n"]:
            with patch.object(recorded, "git", return_value=doc), self.assertRaises(preflight.Blocked):
                recorded.check_decision({"decision_ref": "DEC-D-99", "decision_sha256": recorded.sha256(doc)}, "a"*40)
        with patch.object(recorded, "git", return_value=approval):
            recorded.check_decision({"decision_ref": "DEC-D-99", "decision_sha256": recorded.sha256(approval)}, "a"*40)

    def test_release_inventory_must_cover_candidate_routes_and_states(self):
        files = b"apps/web/app/(public)/page.tsx\0apps/web/app/(public)/coverage/page.tsx\0"
        files += b"apps/web/app/(public)/support/page.tsx\0"
        app = b"static const home = '/home'; static const entry = '/entry';"
        with patch.object(recorded, "git", side_effect=[files, app]):
            routes = recorded.inventory("a" * 40)
        self.assertEqual(routes["web"], {"/", "/coverage", "/support"})
        self.assertEqual(routes["mobile"], {"/entry", "/home"})
        doc = {"web": {"/": {}, "/coverage": {}}, "mobile": {"/entry": {}, "/home": {"ready": {}}}}
        with self.assertRaisesRegex(preflight.Blocked, "route"):
            recorded.check_routes(doc, routes)
        doc["web"]["/support"] = {}
        with self.assertRaisesRegex(preflight.Blocked, "states"):
            recorded.check_routes(doc, routes)

    def test_blank_rendered_observations_do_not_count(self):
        self.assertTrue(recorded.visible("원문 보기"))
        for text in ["", " ", "\u200b", r"\u200b", "&nbsp;", r"\n\t", "&#x200b;"]:
            with self.subTest(text=text):
                self.assertFalse(recorded.visible(text))

    def test_bad_timestamps_and_retroactive_operation_days(self):
        for value in ["2000-01-01", "2000-01-01T00:00:00", "9999-01-01T00:00:00Z"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                recorded.instant(value)
        deploy = {"first_full_day_kst": "2000-01-01", "deployed_at": "2000-01-01T02:00:00+09:00"}
        reviewed = datetime(2000, 2, 1, tzinfo=timezone.utc)
        with patch.object(recorded, "observed_run", return_value=(deploy, [], reviewed)):
            with self.assertRaisesRegex(preflight.Blocked, "predates deployment"):
                recorded.operating_days()


if __name__ == "__main__":
    unittest.main()
