"""T-DT-07 fixture acceptance. All requests use the existing fake transport."""

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_crawler_polite_fetch import FakeClock, FakeSleeper, make_fetcher

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "lifeplanet"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages/schemas/codegen"))

from crawler import lifeplanet_pilot as pilot  # noqa: E402
from crawler.adapters import lifeplanet as adapter  # noqa: E402
from crawler.config import CrawlerConfig  # noqa: E402
from crawler.hostlimit import HostRateLimiter  # noqa: E402
from crawler.transport import ENV_ALLOW_NETWORK, BodyTooLargeError, Response  # noqa: E402
from validate import Validator  # noqa: E402

CURRENT, DISCONTINUED = adapter.LISTINGS.values()
ROBOTS = f"{adapter.ORIGIN}/robots.txt"
HTML_HEADERS = {"Content-Type": "text/html; charset=UTF-8"}
CAPTURES = {"on_sale": FIXTURES / "on-sale.html", "discontinued": FIXTURES / "discontinued.html"}
REPLAY = ["replay", "--on-sale", str(CAPTURES["on_sale"]), "--discontinued", str(CAPTURES["discontinued"])]
VALIDATOR = Validator()


def page(rows):
    payload = json.dumps({"outData": {"prdList": rows}}, ensure_ascii=False)
    return f"<html><script>\nvar result = {payload};\n</script></html>".encode()


def row(code="01001", **fields):
    return {
        "prdCd": code, "prdNm": "시험용 상품", "rrsnPrdCd": "00010", "prdExpGrouNo": 1,
        "saleStYmd": "20200701", "saleEdYmd": "99991231",
        "prdSryPat": "20200701_00010_01.pdf", "prdMdPat": "20200701_00010_02.pdf",
        "insTxtPat": "20200701_00010_03.pdf", **fields,
    }


def mock_fetcher(active, discontinued, *, robots=(200, {}, b"User-agent: *\nAllow: /\n")):
    config = CrawlerConfig(contact="ops@example.org", max_attempts=1, daily_request_cap_default=3)
    return make_fetcher({ROBOTS: robots, CURRENT: active, DISCONTINUED: discontinued}, config=config)


class LifePlanetPilotTest(unittest.TestCase):
    def assert_valid(self, manifest):
        self.assertEqual(VALIDATOR.validate(manifest, "DiscoveryManifest"), [])

    def test_two_gets_enumerate_958_rows_and_all_expected_documents(self):
        datasets = [page([row(f"{index:07d}", saleEdYmd=end) for index in range(count)])
                    for count, end in [(153, "99991231"), (805, "20251231")]]
        fetcher, transport, _, sleep = mock_fetcher(*[(200, HTML_HEADERS, body) for body in datasets])
        manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
        self.assert_valid(manifest)
        with tempfile.TemporaryDirectory() as tmp:
            persisted = pilot.write_manifest(manifest, Path(tmp))
            self.assertEqual(json.loads(persisted.read_bytes()), manifest)
        self.assertTrue(manifest["complete"])
        self.assertEqual(transport.urls, [ROBOTS, CURRENT, DISCONTINUED])
        self.assertEqual(sleep.sleeps, [5.0, 5.0])
        self.assertEqual([listing["termination"]["row_count"] for listing in manifest["listings"]], [153, 805])
        ids = set()
        for listing, body in zip(manifest["listings"], datasets):
            self.assertEqual(listing["http_status"], 200)
            self.assertEqual(listing["response_sha256"], hashlib.sha256(body).hexdigest())
            self.assertIn("observed_at", listing)
            self.assertEqual(listing["termination"]["page_count"], 1)
            self.assertNotIn("gap", listing)
            for sale in listing["rows"]:
                documents = sale["expected_documents"]
                self.assertEqual([doc["doc_role"] for doc in documents], ["terms", "summary", "business_method"])
                for doc in documents:
                    self.assertEqual(doc["listing_row_id"], sale["listing_row_id"])
                    self.assertEqual(doc["acquisition_status"], "unqueried")
                    self.assertIn("document_request", doc)
                    ids.add(doc["expected_document_id"])
        self.assertEqual(len(ids), 2874)

    def test_keeps_renames_shared_files_duplicate_rows_and_source_dates(self):
        manifest = pilot.replay(CAPTURES)
        self.assert_valid(manifest)
        self.assertTrue(manifest["fixture_only"])
        active, discontinued = manifest["listings"]
        first, second = active["rows"]
        old, = discontinued["rows"]
        self.assertEqual(first["product_code"], old["product_code"])
        self.assertNotEqual(first["product_name"], old["product_name"])
        self.assertEqual(first["product_name"], second["product_name"])
        self.assertNotEqual(first["product_code"], second["product_code"])
        self.assertEqual(first["product_group_code"], "1")
        self.assertIsNone(first["sale_end"])
        self.assertEqual(old["sale_end"], "2025-12-31")
        self.assertNotIn("http_status", active)
        self.assertNotIn("observed_at", active)
        for left, right in zip(first["expected_documents"], second["expected_documents"]):
            self.assertNotEqual(left["expected_document_id"], right["expected_document_id"])
            self.assertEqual(left["document_request"], right["document_request"])
        self.assertEqual(first["expected_documents"][0]["document_request"], {
            "method": "POST", "url": adapter.DOWNLOAD_URL,
            "form": {"fileName": "20260701_0100_03.pdf", "downloadPathType": "0"},
        })
        self.assertEqual(old["expected_documents"][1]["document_request"]["form"], {
            "fileName": "2015083118534620150901_0100_01.pdf", "downloadPathType": "1",
        })
        self.assertEqual(first["expected_documents"][2]["document_request"]["form"]["downloadPathType"], "2")
        source = row()
        same, duplicate, modified = adapter.parse_listing(page([source, source, row("01002")]), "on_sale")
        self.assertEqual(len({r["listing_row_id"] for r in (same, duplicate, modified)}), 3)
        reordered = adapter.parse_listing(page([row("01002"), {**source, "insTxtPat": "20210701_00010_03.pdf"}, source]), "on_sale")
        self.assertEqual([r["listing_row_id"] for r in reordered],
                         [modified["listing_row_id"], same["listing_row_id"], duplicate["listing_row_id"]])
        self.assertNotEqual(same["expected_documents"][0]["document_request"], reordered[1]["expected_documents"][0]["document_request"])

    def test_tracked_example_is_reproducible_and_pilot_uses_registered_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            replayed = pilot.write_manifest(pilot.replay(CAPTURES), Path(tmp))
            self.assertEqual(replayed.read_bytes(), (pilot.OUTPUT / replayed.name).read_bytes())
        tasks_path = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
        registry = {task["id"]: task for task in json.loads(tasks_path.read_text())["tasks"]}
        task = registry["T-DT-04"]
        self.assertIn("T-DT-07", task["prereq_tasks"])
        self.assertIn("data/manifests/**", task["allowed_paths"])
        self.assertIn("path:data/manifests/**", task["produces"])
        self.assertEqual(task["decision_gates"]["real_data"], ["O19"])

    def test_missing_or_unsafe_document_refs_stay_in_denominator(self):
        fixture = row(insTxtPat="../contract.pdf", prdMdPat=None)
        del fixture["prdSryPat"]
        sale, = adapter.parse_listing(page([fixture]), "on_sale")
        self.assertEqual([doc["acquisition_status"] for doc in sale["expected_documents"]], ["failed", "not_found", "not_found"])
        self.assertEqual([doc["gap_reason"] for doc in sale["expected_documents"]],
                         ["invalid_document_reference", "filename_missing", "filename_missing"])
        for doc in sale["expected_documents"]:
            self.assertNotIn("document_request", doc)
            self.assertEqual(VALIDATOR.validate(doc, "ExpectedDocument"), [])
        invalid = {**sale["expected_documents"][0], "acquisition_status": "found"}
        self.assertTrue(VALIDATOR.validate(invalid, "ExpectedDocument"))

    def test_structural_errors_never_count_as_verified_empty_or_partial(self):
        for body in (
            b'<script>var result = {"outData": {}}</script>',
            b'<script>var result = {"outData": {"prdList": null}}</script>',
            b'<script>var result = {"outData": {"prdList": [</script>',
            b'<script>var result = {"outData": {"prdList": []',
            b'<script>var result = {"outData": {"prdList": [], "prdList": []}};</script>',
            b'<script>var result = {"outData": {"prdList": []}} + nextPage;</script>',
            page([]) + page([]),
            page([row(), row(saleStYmd="20210229")]),
            page([row(), {"prdNm": "incomplete"}]),
        ):
            with self.subTest(body=body[:100]):
                fetcher, _, _, _ = mock_fetcher((200, HTML_HEADERS, body), (200, HTML_HEADERS, page([])))
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
                self.assert_valid(manifest)
                self.assertFalse(manifest["complete"])
                bad, good = manifest["listings"]
                self.assertNotIn("termination", bad)
                self.assertEqual(bad["rows"], [])
                self.assertTrue(bad["gap"]["reason"])
                self.assertEqual(good["termination"]["row_count"], 0)

    def test_korean_cp949_and_explicit_empty_are_supported(self):
        body = page([row()]).decode().encode("cp949")
        self.assertEqual(adapter.parse_listing(body, "on_sale")[0]["product_name"], "시험용 상품")
        fetcher, _, _, _ = mock_fetcher((200, HTML_HEADERS, page([])), (200, HTML_HEADERS, page([])))
        manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
        self.assert_valid(manifest)
        self.assertTrue(manifest["complete"])
        self.assertEqual([listing["termination"]["row_count"] for listing in manifest["listings"]], [0, 0])

    def test_robots_login_redirect_and_rate_limit_stop_the_host(self):
        cases = (
            ((200, {}, b"User-agent: *\nDisallow: /disclosure/\n"), None, [ROBOTS]),
            ((503, {}, b""), None, [ROBOTS]),
            ((200, {}, b"User-agent: *\nAllow: /\n"),
             (302, {"location": "https://example.org/"}, b""), [ROBOTS, CURRENT]),
            ((200, {}, b"User-agent: *\nAllow: /\n"), (429, {"retry-after": "20"}, b""), [ROBOTS, CURRENT]),
            ((200, {}, b"User-agent: *\nAllow: /\n"),
             (200, HTML_HEADERS, b'<html><form><input type="password"></form></html>'), [ROBOTS, CURRENT]),
            ((200, {}, b"User-agent: *\nAllow: /\n"),
             (200, HTML_HEADERS, b'<form><input type="password"></form>' + page([])), [ROBOTS, CURRENT]),
        )
        for robots, response, urls in cases:
            with self.subTest(robots=robots, response=response):
                fetcher, transport, _, _ = mock_fetcher(response, None, robots=robots)
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
                self.assert_valid(manifest)
                self.assertEqual(transport.urls, urls)
                self.assertFalse(manifest["complete"])
                first, second = manifest["listings"]
                self.assertEqual(first["gap"]["acquisition_status"], "blocked")
                self.assertEqual(second["gap"]["acquisition_status"], "unqueried")
                self.assertEqual(first["rows"], [])
                self.assertEqual(second["rows"], [])

    def test_truncated_body_preserves_no_false_termination(self):
        def body():
            yield page([row()]).ljust(65536)
            raise BodyTooLargeError("body exceeds cap")
        fetcher, transport, _, _ = mock_fetcher(Response(200, HTML_HEADERS, body()), None)
        manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
        self.assert_valid(manifest)
        self.assertEqual(transport.urls, [ROBOTS, CURRENT])
        self.assertEqual(manifest["listings"][0]["gap"]["reason"], "listing_body_unreadable")
        self.assertFalse(manifest["complete"])

    def test_replay_unavailable_oversize_and_malformed_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            inactive = Path(tmp) / "capture.html"
            captures = dict(CAPTURES, discontinued=inactive)
            manifest = pilot.replay(captures)
            self.assertEqual(manifest["listings"][1]["gap"]["reason"], "capture_unavailable")
            self.assertFalse(manifest["complete"])
            self.assertTrue(manifest["listings"][0]["rows"])
            inactive.write_bytes(b"x" * (pilot.PAGE_LIMIT + 1))
            self.assertEqual(pilot.replay(captures)["listings"][1]["gap"]["reason"], "listing_size_limit")
            inactive.write_bytes(b"<html>listing unavailable</html>")
            self.assertEqual(pilot.replay(captures)["listings"][1]["gap"]["reason"], "listing_assignment_missing")
            inactive.unlink()
            inactive.mkdir()
            self.assertEqual(pilot.replay(captures)["listings"][1]["gap"]["reason"], "capture_unreadable")

    def test_cli_replay_writes_schema_valid_content_addressed_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "data" / "manifests" / adapter.INSURER_ID
            stream = io.StringIO()
            with patch.object(pilot, "ROOT", root), patch.object(pilot, "OUTPUT", output), redirect_stdout(stream):
                self.assertEqual(pilot.main(REPLAY), 0)
                self.assertEqual(pilot.main(REPLAY), 0)
                self.assertEqual(pilot.main(REPLAY[:-1] + [str(output / "missing.html")]), 1)
            self.assertIn("fixture_only=True complete=True rows=3 expected_documents=9 listed_documents=9", stream.getvalue())
            self.assertIn("fixture_only=True complete=False rows=2 expected_documents=6 listed_documents=6", stream.getvalue())
            files = sorted(output.glob("*.json"))
            self.assertEqual(len(files), 2)
            for file in files:
                body = file.read_bytes()
                self.assertEqual(file.stem, hashlib.sha256(body).hexdigest())
                self.assert_valid(json.loads(body))

    def test_concurrent_writes_reuse_file_and_never_overwrite_conflict(self):
        manifest = pilot.replay(CAPTURES)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            with ThreadPoolExecutor(max_workers=4) as executor:
                paths = set(executor.map(lambda _: pilot.write_manifest(manifest, output), range(8)))
            path, = paths
            self.assertEqual(list(output.iterdir()), [path])
            path.write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "conflicts"):
                pilot.write_manifest(manifest, output)
            self.assertEqual(path.read_text(encoding="utf-8"), "changed")
            self.assertEqual(list(output.iterdir()), [path])

    def test_live_cli_requires_o19_and_crawler_opt_in_before_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "crawler.json"
            config.write_text('{"network_enabled": true}', encoding="utf-8")
            live = ["live", "--crawler-config", str(config)]
            with patch.object(pilot, "UrllibTransport") as network, redirect_stderr(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "2"):
                    pilot.main(live)
                with patch.dict(os.environ, {ENV_ALLOW_NETWORK: "0"}):
                    with self.assertRaisesRegex(SystemExit, "2"):
                        pilot.main(live + ["--o19-approved"])
                network.assert_not_called()

    def test_live_cli_writes_observed_manifest_with_crawler_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "data" / "manifests" / adapter.INSURER_ID
            config = root / "crawler.json"
            config.write_text('{"network_enabled": true, "contact": "ops@example.org"}', encoding="utf-8")
            response = (200, HTML_HEADERS, page([row()]))
            _, transport, _, _ = mock_fetcher(response, response)
            clock = FakeClock()
            with (patch.object(pilot, "ROOT", root), patch.object(pilot, "OUTPUT", output),
                  patch.object(pilot, "UrllibTransport", return_value=transport) as network,
                  patch.object(pilot, "HostRateLimiter", side_effect=lambda cfg: HostRateLimiter(
                      cfg, clock=clock, sleep=FakeSleeper(clock))),
                  patch.dict(os.environ, {ENV_ALLOW_NETWORK: "1"}), redirect_stdout(io.StringIO())):
                self.assertEqual(pilot.main(["live", "--crawler-config", str(config), "--o19-approved"]), 0)
            self.assertEqual(transport.urls, [ROBOTS, CURRENT, DISCONTINUED])
            settings = network.call_args.args[0]
            self.assertEqual((settings.max_attempts, settings.daily_request_cap_default), (1, 3))
            manifest_path, = output.glob("*.json")
            manifest = json.loads(manifest_path.read_text())
            self.assert_valid(manifest)
            self.assertFalse(manifest["fixture_only"])


if __name__ == "__main__":
    unittest.main()
