"""T-DT-07 fixture acceptance using fake transport or loopback HTTP."""

import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
from crawler.polite import BODY_PREFIX_BYTES, PoliteFetcher  # noqa: E402
from crawler.robots import RobotsCache  # noqa: E402
from crawler.transport import ENV_ALLOW_NETWORK, BodyTooLargeError, Response, UrllibTransport  # noqa: E402
from daemon.core.gate_evaluator import paths_within_scope  # noqa: E402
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
            saved = json.loads(persisted.read_bytes())
            self.assertEqual(saved, manifest)
            self.assertIs(saved["fixture_only"], True)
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
            tracked = (pilot.OUTPUT / replayed.name).read_bytes()
            self.assertEqual(replayed.read_bytes(), tracked)
            self.assert_valid(json.loads(tracked))
        tasks_path = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
        registry = {task["id"]: task for task in json.loads(tasks_path.read_text())["tasks"]}
        task = registry["T-DT-04"]
        self.assertIn("T-DT-07", task["prereq_tasks"])
        self.assertIn("data/manifests/**", task["allowed_paths"])
        self.assertIn("path:data/manifests/**", task["produces"])
        self.assertEqual(task["decision_gates"]["real_data"], ["O19"])
        report = "docs/blueprint/audits/2026-12-05_lifeplanet_enumeration_pilot.md"
        pilot_task = registry["T-DT-07"]
        self.assertTrue(paths_within_scope([report], pilot_task))
        self.assertIn(f"path:{report}", pilot_task["produces"])
        self.assertIn(report, pilot_task["conflict_paths"])
        self.assertTrue((ROOT / report).read_text(encoding="utf-8").strip())

    def test_blank_or_unsafe_document_refs_stay_in_denominator(self):
        fixture = row(insTxtPat="../contract.pdf", prdMdPat=None, prdSryPat="")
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
            page([]).split(b"</script>")[0],
            b'<script>var result = {"outData": {"prdList": [], "prdList": []}};</script>',
            b'<script>var result = {"outData": {"prdList": []}} + nextPage;</script>',
            b'<script>var result = {"outData": {"prdList": []}}; var result = {"outData": {"prdList": []}};</script>',
            b'<script>const result = "unavailable"; var result = {"outData": {"prdList": []}};</script>',
            page([]) + page([]),
            page([row(), row(saleStYmd="20210229")]),
            page([row(), {"prdNm": "incomplete"}]),
        ):
            with self.subTest(body=body[:100]):
                fetcher, _, _, _ = mock_fetcher((200, HTML_HEADERS, body), (200, HTML_HEADERS, page([])))
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
                self.assert_valid(manifest)
                self.assertFalse(manifest["complete"])
                bad, good = manifest["listings"]
                self.assertNotIn("termination", bad)
                self.assertEqual(bad["rows"], [])
                self.assertTrue(bad["gap"]["reason"])
                self.assertEqual(good["termination"]["row_count"], 0)

    def test_comment_and_string_assignments_cannot_establish_empty_listing(self):
        empty_assignment = page([]).split(b"\n")[1]
        for decoy in (
            b"/*\n" + empty_assignment + b"\n*/",
            b"// ;" + empty_assignment,
            b"const example = `\n" + empty_assignment + b"\n`;",
        ):
            with self.subTest(decoy=decoy):
                commented = b"<script>\n" + decoy + b"\n</script>"
                fetcher, _, _, _ = mock_fetcher((200, HTML_HEADERS, commented), (200, HTML_HEADERS, page([])))
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
                self.assert_valid(manifest)
                first, second = manifest["listings"]
                self.assertFalse(manifest["complete"])
                self.assertNotIn("termination", first)
                self.assertEqual(first["gap"], {"acquisition_status": "failed", "reason": "listing_assignment_missing"})
                self.assertEqual(second["termination"]["row_count"], 0)
                body_with_real_rows = page([row()]).replace(b"<script>", b"<script>\n" + decoy)
                self.assertEqual(len(adapter.parse_listing(body_with_real_rows, "on_sale")), 1)

    def test_inert_script_assignments_cannot_establish_empty_listing(self):
        empty_script = page([])[len(b"<html>"):-len(b"</html>")]
        for decoy in (
            empty_script.replace(b"<script>", b'<script type="text/template">'),
            empty_script.replace(b"<script>", b'<script type="application/json">'),
            empty_script.replace(b"<script>", b'<script language="vbscript">'),
            empty_script.replace(b"<script>", b'<script src="/listing.js">'),
            empty_script.replace(b"<script>", b'<script nomodule>'),
            empty_script.replace(b"<script>", b'<script NoModule="false">'),
            b"<template><template>" + empty_script + b"</template></template>",
        ):
            with self.subTest(decoy=decoy):
                fetcher, transport, _, _ = mock_fetcher(
                    (200, HTML_HEADERS, decoy), (200, HTML_HEADERS, page([])),
                )
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
                self.assert_valid(manifest)
                self.assertFalse(manifest["complete"])
                first, second = manifest["listings"]
                self.assertNotIn("termination", first)
                self.assertEqual(first["gap"], {"acquisition_status": "failed", "reason": "listing_assignment_missing"})
                self.assertEqual(second["termination"]["row_count"], 0)
                self.assertEqual(transport.urls, [ROBOTS, CURRENT, DISCONTINUED])

                active_script = page([row()]).replace(b"<script>", b'<script type=" Text/JavaScript ">')
                self.assertEqual(len(adapter.parse_listing(decoy + active_script, "on_sale")), 1)

    def test_conditional_and_deferred_assignments_cannot_establish_empty_listing(self):
        empty_assignment = page([]).split(b"\n")[1]
        for script in (
            b"if (false) {\n" + empty_assignment + b"\n}",
            b"if (false)\n" + empty_assignment,
            b"function loadLater() {\n" + empty_assignment + b"\n}",
            b"throw new Error(); " + empty_assignment,
        ):
            with self.subTest(script=script):
                body = b"<script>\n" + script + b"\n</script>"
                fetcher, _, _, _ = mock_fetcher(
                    (200, HTML_HEADERS, body), (200, HTML_HEADERS, page([row()])),
                )
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
                self.assert_valid(manifest)
                first, second = manifest["listings"]
                self.assertFalse(manifest["complete"])
                self.assertNotIn("termination", first)
                self.assertEqual(first["rows"], [])
                self.assertEqual(first["gap"], {"acquisition_status": "failed", "reason": "listing_assignment_missing"})
                self.assertEqual(second["termination"]["row_count"], 1)
                self.assertEqual(len(adapter.parse_listing(body + page([row()]), "on_sale")), 1)

    def test_script_markup_in_inert_html_cannot_establish_empty_listing(self):
        empty_script = page([])[len(b"<html>"):-len(b"</html>")]
        for tag in (b"textarea", b"title", b"iframe", b"xmp", b"noembed", b"noframes", b"noscript", b"plaintext"):
            with self.subTest(tag=tag):
                end = b"</" + tag + b">"
                decoy = b"<" + tag + b">" + empty_script + end
                fetcher, transport, _, _ = mock_fetcher(
                    (200, HTML_HEADERS, decoy), (200, HTML_HEADERS, page([])),
                )
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
                self.assert_valid(manifest)
                self.assertFalse(manifest["complete"])
                first, second = manifest["listings"]
                self.assertNotIn("termination", first)
                self.assertEqual(first["gap"], {"acquisition_status": "failed", "reason": "listing_assignment_missing"})
                self.assertEqual(second["termination"]["row_count"], 0)
                self.assertEqual(transport.urls, [ROBOTS, CURRENT, DISCONTINUED])
                if tag == b"plaintext":
                    with self.assertRaisesRegex(adapter.ListingChanged, "listing_assignment_missing"):
                        adapter.parse_listing(decoy + page([row()]), "on_sale")
                else:
                    self.assertEqual(len(adapter.parse_listing(decoy + page([row()]), "on_sale")), 1)

        with self.assertRaisesRegex(adapter.ListingChanged, "listing_assignment_missing"):
            adapter.parse_listing(b"<textarea/>" + empty_script, "on_sale")
        with self.assertRaisesRegex(adapter.ListingChanged, "listing_assignment_missing"):
            adapter.parse_listing(b"<template/>" + empty_script, "on_sale")

    def test_missing_document_fields_invalidate_the_listing(self):
        fields = [field for field, _ in adapter.DOCUMENT_FIELDS.values()]
        for missing in (*[(field,) for field in fields], tuple(fields)):
            with self.subTest(missing=missing):
                changed = row()
                for field in missing:
                    changed[f"new_{field}"] = changed.pop(field)
                fetcher, _, _, _ = mock_fetcher((200, HTML_HEADERS, page([row(), changed])), (200, HTML_HEADERS, page([])))
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
                self.assert_valid(manifest)
                self.assertFalse(manifest["complete"])
                first = manifest["listings"][0]
                self.assertNotIn("termination", first)
                self.assertEqual(first["rows"], [])
                self.assertEqual(first["gap"], {"acquisition_status": "failed", "reason": f"row_2: missing_{missing[0]}"})

    def test_korean_cp949_and_explicit_empty_are_supported(self):
        body = page([row()]).decode().encode("cp949")
        self.assertEqual(adapter.parse_listing(body, "on_sale")[0]["product_name"], "시험용 상품")
        fetcher, _, _, _ = mock_fetcher((200, HTML_HEADERS, page([])), (200, HTML_HEADERS, page([])))
        manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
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
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
                self.assert_valid(manifest)
                self.assertEqual(transport.urls, urls)
                self.assertFalse(manifest["complete"])
                first, second = manifest["listings"]
                self.assertEqual(first["gap"]["acquisition_status"], "blocked")
                self.assertEqual(second["gap"]["acquisition_status"], "unqueried")
                self.assertEqual(first["rows"], [])
                self.assertEqual(second["rows"], [])

    def test_block_markers_after_fetcher_prefix_override_a_listing_and_stop_the_host(self):
        for rows, marker, reason in (
            ([], b"Login Required", "origin_denied"),
            ([row()], "해외에서 접속".encode("cp949"), "geo_blocked"),
        ):
            with self.subTest(reason=reason):
                capture = page(rows).decode().encode("cp949")
                body = capture + b" " * BODY_PREFIX_BYTES + b"<p>" + marker + b"</p>"
                fetcher, transport, _, _ = mock_fetcher(
                    (200, HTML_HEADERS, body), (200, HTML_HEADERS, page([])),
                )
                manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT)
                self.assert_valid(manifest)
                self.assertFalse(manifest["complete"])
                self.assertEqual(transport.urls, [ROBOTS, CURRENT])
                first, second = manifest["listings"]
                self.assertNotIn("termination", first)
                self.assertEqual(first["rows"], [])
                self.assertEqual(first["gap"], {"acquisition_status": "blocked", "reason": reason})
                self.assertEqual(second["gap"], {
                    "acquisition_status": "unqueried", "reason": "previous_listing_fetch_stopped",
                })

    def test_body_cap_failure_after_prefix_prevents_termination(self):
        def body():
            yield page([row()]).ljust(65536)
            raise BodyTooLargeError("body exceeds cap")
        fetcher, transport, _, _ = mock_fetcher(Response(200, HTML_HEADERS, body()), None)
        manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
        self.assert_valid(manifest)
        self.assertEqual(transport.urls, [ROBOTS, CURRENT])
        self.assertEqual(manifest["listings"][0]["gap"]["reason"], "listing_body_unreadable")
        self.assertFalse(manifest["complete"])

    def test_parseable_body_with_early_http_eof_prevents_termination(self):
        listing = page([row()])
        responses = {
            "/robots.txt": (b"User-agent: *\nAllow: /\n", None),
            "/short": (listing, 4096),
            "/long": (listing.ljust(65536), 65537),
            "/complete": (listing, len(listing)),
        }
        visited = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                visited.append(self.path)
                body, declared = responses[self.path]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=UTF-8")
                self.send_header("Content-Length", str(len(body) if declared is None else declared))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for route, reason in (("/short", "connection_reset"), ("/long", "listing_body_unreadable"), ("/complete", None)):
                    with self.subTest(route=route):
                        visited.clear()
                        origin = f"http://127.0.0.1:{server.server_port}"
                        routes = {ROBOTS: "/robots.txt", CURRENT: route, DISCONTINUED: "/complete"}
                        config = CrawlerConfig(contact="ops@example.org", max_attempts=1)
                        transport = UrllibTransport(config)
                        request = transport.request

                        def request_on_loopback(url, headers, timeout, max_bytes):
                            return request(origin + routes[url], headers, timeout, max_bytes)

                        clock = FakeClock()
                        limiter = HostRateLimiter(config, clock=clock, sleep=FakeSleeper(clock))
                        fetcher = PoliteFetcher(transport, RobotsCache.from_config(transport, config), limiter, config)
                        with patch.object(transport, "request", side_effect=request_on_loopback):
                            manifest = pilot.enumerate_live(fetcher, pilot.PAGE_LIMIT, fixture_only=True)
                        self.assert_valid(manifest)
                        first, second = manifest["listings"]
                        self.assertEqual(first["http_status"], 200)
                        if reason is None:
                            self.assertEqual(visited, ["/robots.txt", route, "/complete"])
                            self.assertTrue(manifest["complete"])
                            self.assertEqual(first["termination"]["row_count"], 1)
                        else:
                            self.assertEqual(visited, ["/robots.txt", route])
                            self.assertFalse(manifest["complete"])
                            self.assertEqual(first["gap"], {"acquisition_status": "failed", "reason": reason})
                            self.assertEqual(first["rows"], [])
                            self.assertNotIn("termination", first)
                            self.assertEqual(second["gap"]["acquisition_status"], "unqueried")
            finally:
                server.shutdown()
                thread.join()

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

    def test_live_cli_uses_observed_mode_and_crawler_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "data" / "manifests" / adapter.INSURER_ID
            config = root / "crawler.json"
            config.write_text('{"network_enabled": true, "contact": "ops@example.org"}', encoding="utf-8")
            response = (200, HTML_HEADERS, page([row()]))
            _, transport, _, _ = mock_fetcher(response, response)
            clock = FakeClock()
            enumerate_live = pilot.enumerate_live

            def enumerate_fixture(fetcher, page_limit, *, fixture_only):
                self.assertIs(fixture_only, False)
                return enumerate_live(fetcher, page_limit, fixture_only=True)

            with (patch.object(pilot, "ROOT", root), patch.object(pilot, "OUTPUT", output),
                  patch.object(pilot, "UrllibTransport", return_value=transport) as network,
                  patch.object(pilot, "enumerate_live", side_effect=enumerate_fixture),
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
            self.assertTrue(manifest["fixture_only"])


if __name__ == "__main__":
    unittest.main()
