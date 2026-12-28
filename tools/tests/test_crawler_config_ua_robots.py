"""crawler core 1 (config, user agent, robots, transport) plus the static no-circumvention guard.

FakeClock and FakeTransport live in tests. Wire tests connect only to a local server through test doubles.
"""
import ast
import dataclasses
import http.client
import io
import json
import os
import re
import socket
import socketserver
import ssl
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import crawler  # noqa: E402
from crawler import config as c  # noqa: E402
from crawler import robots as r  # noqa: E402
from crawler import transport as t  # noqa: E402
from crawler import useragent as u  # noqa: E402
from crawler.config import CrawlerConfig  # noqa: E402
from crawler.hostlimit import HostRateLimiter  # noqa: E402
from crawler.polite import PoliteFetcher  # noqa: E402
from crawler.transport import (BodyTooLargeError, NetworkDisabledError, Response, Transport,  # noqa: E402
                               TransportError)
from crawler.useragent import UserAgentError  # noqa: E402
from crawler.validate import BodyStreamInfo, validate_document  # noqa: E402


# ---- fake transport / clock ----

class FakeClock:
    def __init__(self, now: float = 1_800_000_000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeTransport(Transport):
    """routes: url -> (status, headers, body bytes) | Exception instance | callable(url) -> either of those.
    An unscripted URL raises AssertionError so a test cannot silently fetch something unexpected."""

    def __init__(self, routes=None):
        self.routes = dict(routes or {})
        self.requests = []  # (url, headers, timeout, max_bytes)

    def request(self, url, headers, timeout, max_bytes):
        self.requests.append((url, dict(headers or {}), timeout, max_bytes))
        if url not in self.routes:
            raise AssertionError(f"unscripted request: {url}")
        route = self.routes[url]
        if callable(route):
            route = route(url)
        if isinstance(route, Exception):
            raise route
        if isinstance(route, Response):
            return route
        status, headers, body = route
        return Response(status, headers, iter([body] if body else []))

    @property
    def urls(self):
        return [r[0] for r in self.requests]


# ---- config ----

class ConfigTest(unittest.TestCase):
    def test_defaults_are_safe(self):
        d = c.CrawlerConfig()
        self.assertIs(d.network_enabled, False)
        self.assertEqual(d.contact, "")
        self.assertEqual((d.per_host_min_interval_s, d.per_host_concurrency, d.max_global_hosts, d.max_attempts),
                         (5, 1, 4, 3))
        self.assertEqual((d.robots_cache_ttl_s, d.spool_cap_bytes, d.object_cap_bytes),
                         (86400, 1_500_000_000, 67108864))
        self.assertGreater(d.daily_request_cap_default, 0)
        self.assertTrue(d.spool_dir and d.state_db)

    def test_empty_file_object_gives_defaults(self):
        self.assertEqual(c.config_from_dict({}), c.CrawlerConfig())

    def test_frozen(self):
        d = c.CrawlerConfig()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            d.network_enabled = True

    def test_unknown_keys_rejected(self):
        with self.assertRaisesRegex(c.ConfigError, "unknown config keys: proxy, user_agent"):
            c.config_from_dict({"proxy": "x", "user_agent": "y"})

    def test_type_and_range_validation(self):
        bad = [
            {"network_enabled": 1}, {"network_enabled": "true"}, {"contact": 5},
            {"per_host_min_interval_s": 0}, {"per_host_min_interval_s": True}, {"per_host_min_interval_s": float("nan")},
            {"per_host_concurrency": 0}, {"per_host_concurrency": 1.5}, {"max_global_hosts": 100},
            {"max_attempts": 0}, {"daily_request_cap_default": -1}, {"robots_cache_ttl_s": 1},
            {"spool_dir": ""}, {"state_db": 3}, {"spool_cap_bytes": 0},
            {"object_cap_bytes": c.HARD_OBJECT_CAP_BYTES + 1},
            {"object_cap_bytes": 2000, "spool_cap_bytes": 1000},
        ]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(c.ConfigError):
                c.config_from_dict(data)

    def test_non_object_rejected(self):
        with self.assertRaises(c.ConfigError):
            c.config_from_dict([])

    def test_load_config_roundtrip_and_errors(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "crawler.json"
            p.write_text(json.dumps({"contact": "ops@example.org", "network_enabled": True, "max_attempts": 2}))
            cfg = c.load_config(p)
            self.assertEqual((cfg.contact, cfg.network_enabled, cfg.max_attempts), ("ops@example.org", True, 2))
            p.write_text('{"max_attempts": 1, "max_attempts": 2}')
            with self.assertRaisesRegex(c.ConfigError, "duplicate"):
                c.load_config(p)
            p.write_text("{not json")
            with self.assertRaises(c.ConfigError):
                c.load_config(p)
            p.write_bytes(b"\xff\xfe")
            with self.assertRaises(c.ConfigError):
                c.load_config(p)
            p.write_bytes(b" " * (c.MAX_CONFIG_FILE_BYTES + 1))
            with self.assertRaisesRegex(c.ConfigError, "too large"):
                c.load_config(p)

    def test_network_flag_has_no_code_path_other_than_the_file(self):
        # only the dataclass field / the JSON key; no env or argument override exists in the module
        src = Path(c.__file__).read_text()
        self.assertNotIn("environ", src)
        self.assertNotIn("getenv", src)


# ---- user agent ----

class UserAgentTest(unittest.TestCase):
    def test_format(self):
        self.assertEqual(u.build_user_agent("ops@example.org"),
                         f"ONJEON-SourceArchiver/{crawler.__version__} (+ops@example.org)")
        self.assertEqual(u.build_user_agent("https://example.org/bot-info", "1.2"),
                         "ONJEON-SourceArchiver/1.2 (+https://example.org/bot-info)")

    def test_from_config(self):
        cfg = CrawlerConfig(contact="ops@example.org")
        self.assertEqual(u.build_user_agent(cfg), u.build_user_agent("ops@example.org"))

    def test_deterministic(self):
        self.assertEqual({u.build_user_agent("ops@example.org") for _ in range(20)}, {u.build_user_agent("ops@example.org")})

    def test_empty_contact_refused(self):
        for contact in ("", "   ", None):
            with self.subTest(contact=contact), self.assertRaises(u.UserAgentError):
                u.build_user_agent(contact)
        with self.assertRaises(u.UserAgentError):
            u.build_user_agent(CrawlerConfig())  # default config has no contact

    def test_browser_like_refused(self):
        for contact in ("Mozilla/5.0 (X11; Linux x86_64)", "Chrome/120.0", "see Safari/605", "firefox@example.org",
                        "https://example.org/AppleWebKit", "MOZILLA/5.0", "opera@example.org"):
            with self.subTest(contact=contact), self.assertRaises(u.UserAgentError):
                u.build_user_agent(contact)

    def test_honest_contacts_with_lookalike_words_accepted(self):
        self.assertIn("operations@example.org", u.build_user_agent("operations@example.org"))
        self.assertIn("knowledge@example.org", u.build_user_agent("knowledge@example.org"))

    def test_unsafe_contact_refused(self):
        for contact in ("not a contact", "ops@example.org)", "a(b)@example.org", "ops@example.org\r\nX-Evil: 1",
                        "plain-text", "ftp://example.org/x", "ops@example.org, other@example.org"):
            with self.subTest(contact=contact), self.assertRaises(u.UserAgentError):
                u.build_user_agent(contact)

    def test_bad_version_refused(self):
        with self.assertRaises(u.UserAgentError):
            u.build_user_agent("ops@example.org", "1 (Mozilla)")

    def test_no_rotation_api(self):
        public = [n for n in dir(u) if not n.startswith("_")]
        for name in public:
            for word in ("rotat", "random", "choice", "pick", "spoof", "fake", "pool", "list"):
                self.assertNotIn(word, name.lower(), name)
        funcs = [n for n in public if callable(getattr(u, n)) and getattr(getattr(u, n), "__module__", "") == u.__name__]
        self.assertEqual(sorted(funcs), ["UserAgentError", "build_user_agent"])


# ---- robots ----

FIX = Path(__file__).resolve().parent / "fixtures" / "crawler"
UA = "ONJEON-SourceArchiver/0.1.0 (+ops@example.org)"
ROBOTS = "https://a.example/robots.txt"


def fixture(name):
    return (FIX / name).read_bytes()


def make(routes, **kw):
    clock = FakeClock()
    t = FakeTransport(routes)
    return r.RobotsCache(t, UA, clock=clock, **kw), t, clock


class RobotsTest(unittest.TestCase):
    def test_fixtures_are_marked_fixture(self):
        for p in FIX.glob("robots_*.txt"):
            self.assertIn("origin=fixture", p.read_text().splitlines()[0], p.name)

    def test_disallow_honoured_for_our_ua_and_allow_override(self):
        c, t, _ = make({ROBOTS: (200, {}, fixture("robots_basic.txt"))})
        self.assertFalse(c.check("https://a.example/admin/x").allowed)
        self.assertEqual(c.check("https://a.example/admin/x").reason, "robots_disallow")
        self.assertTrue(c.check("https://a.example/admin/public/x").allowed)
        self.assertTrue(c.check("https://a.example/private/x").allowed)  # '*' group does not apply: ours matches
        self.assertTrue(c.check("https://a.example/products?id=1").allowed)

    def test_longest_match_wins_regardless_of_order_and_allow_wins_ties(self):
        body = (b"User-agent: *\nAllow: /a\nDisallow: /a/b\nDisallow: /t\nAllow: /t\n"
                b"Disallow: /\nAllow: /pub/\n")
        c, _, _ = make({ROBOTS: (200, {}, body)})
        self.assertTrue(c.check("https://a.example/a").allowed)
        self.assertFalse(c.check("https://a.example/a/b/x").allowed)  # stdlib first-match would allow this
        self.assertTrue(c.check("https://a.example/t").allowed)  # tie => Allow
        self.assertFalse(c.check("https://a.example/other").allowed)
        self.assertTrue(c.check("https://a.example/pub/x").allowed)

    def test_wildcards_and_end_anchor(self):
        body = b"User-agent: *\nDisallow: /*.pdf$\nDisallow: /tmp*/cache\nDisallow: /q?*secret=\n"
        c, _, _ = make({ROBOTS: (200, {}, body)})
        self.assertFalse(c.check("https://a.example/docs/a.pdf").allowed)
        self.assertTrue(c.check("https://a.example/docs/a.pdf?x=1").allowed)  # '$' anchors the end
        self.assertTrue(c.check("https://a.example/docs/a.pdf.html").allowed)
        self.assertFalse(c.check("https://a.example/tmp123/cache/x").allowed)
        self.assertTrue(c.check("https://a.example/tmp123/other").allowed)
        self.assertFalse(c.check("https://a.example/q?a=1&secret=2").allowed)

    def test_matches_helper_edges(self):
        m = r._matches
        self.assertTrue(m("/", "/anything"))
        self.assertTrue(m("/a*", "/a"))
        self.assertTrue(m("*", "/x"))
        self.assertTrue(m("/a$", "/a"))
        self.assertFalse(m("/a$", "/ab"))
        self.assertFalse(m("/a*a$", "/a"))  # prefix and suffix must not overlap
        self.assertTrue(m("/a*a$", "/aa"))
        self.assertFalse(m("/x*y*z", "/x-z-y"))
        self.assertTrue(m("/x*y*z", "/x-y-z"))
        self.assertTrue(m("/" + "*a" * 200, "/" + "a" * 400))  # no catastrophic backtracking
        self.assertFalse(m("/" + "*a" * 200 + "b", "/" + "a" * 400))

    def test_empty_disallow_allows_everything(self):
        c, _, _ = make({ROBOTS: (200, {}, b"User-agent: *\nDisallow:\n")})
        self.assertTrue(c.check("https://a.example/x").allowed)

    def test_star_group_applies_when_no_specific_group(self):
        c, _, _ = make({ROBOTS: (200, {}, fixture("robots_star_only.txt"))})
        self.assertFalse(c.check("https://a.example/secret/a").allowed)
        self.assertTrue(c.check("https://a.example/open").allowed)

    def test_other_bots_rules_do_not_apply(self):
        c, _, _ = make({ROBOTS: (200, {}, fixture("robots_other_bot_only.txt"))})
        self.assertTrue(c.check("https://a.example/anything").allowed)

    def test_disallow_all_for_us(self):
        c, _, _ = make({ROBOTS: (200, {}, fixture("robots_disallow_all_us.txt"))})
        d = c.check("https://a.example/")
        self.assertFalse(d.allowed)
        self.assertFalse(d.deferred)

    def test_empty_robots_allows_all(self):
        c, _, _ = make({ROBOTS: (200, {}, b"")})
        self.assertTrue(c.check("https://a.example/x").allowed)

    def test_crawl_delay_returned_or_none(self):
        c, _, _ = make({ROBOTS: (200, {}, fixture("robots_basic.txt"))})
        self.assertEqual(c.check("https://a.example/x").crawl_delay, 10)  # our group, not '*' (2)
        self.assertEqual(c.crawl_delay("https://a.example/x"), 10)
        c2, _, _ = make({ROBOTS: (200, {}, fixture("robots_star_only.txt"))})
        self.assertIsNone(c2.check("https://a.example/x").crawl_delay)
        c3, _, _ = make({ROBOTS: (200, {}, b"User-agent: *\nCrawl-delay: 7\n")})
        self.assertEqual(c3.check("https://a.example/x").crawl_delay, 7)

    def test_ttl_24h_with_injected_clock(self):
        c, t, clock = make({ROBOTS: (200, {}, fixture("robots_star_only.txt"))})
        c.check("https://a.example/a")
        c.check("https://a.example/b")
        self.assertEqual(len(t.requests), 1)
        clock.advance(86400 - 1)
        c.check("https://a.example/c")
        self.assertEqual(len(t.requests), 1)
        clock.advance(1)
        c.check("https://a.example/d")
        self.assertEqual(len(t.requests), 2)

    def test_ttl_comes_from_config(self):
        cfg = CrawlerConfig(contact="ops@example.org", robots_cache_ttl_s=120)
        t = FakeTransport({ROBOTS: (200, {}, b"")})
        clock = FakeClock()
        c = r.RobotsCache.from_config(t, cfg, clock)
        c.check("https://a.example/a")
        clock.advance(121)
        c.check("https://a.example/a")
        self.assertEqual(len(t.requests), 2)
        self.assertEqual(t.requests[0][1], {"Accept": "text/plain"})  # robots request carries no extra headers

    def test_robots_is_per_origin(self):
        c, t, _ = make({ROBOTS: (200, {}, b""), "https://b.example/robots.txt": (200, {}, b""),
                        "http://a.example/robots.txt": (200, {}, b""), "https://a.example:8443/robots.txt": (200, {}, b"")})
        for u in ("https://a.example/x", "https://b.example/x", "http://a.example/x", "https://a.example:8443/x"):
            self.assertTrue(c.check(u).allowed)
        self.assertEqual(len(t.requests), 4)

    def test_pending_refresh_does_not_block_other_hosts_or_duplicate_same_origin(self):
        reading = threading.Event()
        release = threading.Event()

        def slow_body():
            reading.set()
            if not release.wait(5):
                raise AssertionError("test did not release the robots body")
            yield b"User-agent: *\nDisallow: /private\n"

        other = "https://b.example/robots.txt"
        cache, transport, _ = make({ROBOTS: Response(200, {}, slow_body()), other: (404, {}, b"")})
        with ThreadPoolExecutor(max_workers=3) as pool:
            first = pool.submit(cache.check, "https://a.example/private")
            try:
                self.assertTrue(reading.wait(2))
                same = pool.submit(cache.check, "https://A.example/public")
                unrelated = pool.submit(cache.check, "https://b.example/public")
                self.assertTrue(unrelated.result(timeout=2).allowed)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=2).reason, "robots_disallow")
            self.assertTrue(same.result(timeout=2).allowed)
        self.assertEqual(transport.urls, [ROBOTS, other])

    def test_concurrent_other_origin_of_same_host_waits_for_deferral(self):
        reading = threading.Event()
        checking = threading.Event()
        release = threading.Event()
        second_fetch = threading.Event()

        def slow_failure():
            reading.set()
            if not release.wait(5):
                raise AssertionError("test did not release the robots body")
            raise TransportError("read failed: TimeoutError")

        def second_request(*args):
            second_fetch.set()
            return Response(404, {}, iter(()))

        def check_other_origin():
            checking.set()
            return cache.check("http://a.example:8080/open", request=second_request)

        cache, transport, _ = make({ROBOTS: Response(200, {}, iter(slow_failure, None))})
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(cache.check, "https://a.example/private")
            try:
                self.assertTrue(reading.wait(2))
                same_host = pool.submit(check_other_origin)
                self.assertTrue(checking.wait(2))
                self.assertFalse(second_fetch.wait(0.1))
            finally:
                release.set()
            self.assertEqual(first.result(timeout=2).reason, "robots_unreachable")
            self.assertEqual(same_host.result(timeout=2), first.result())
        self.assertEqual(transport.urls, [ROBOTS])

    def test_5xx_defers_host_for_the_day_and_never_fetches_again(self):
        for status in (500, 503, 599):
            with self.subTest(status=status):
                c, t, clock = make({ROBOTS: (status, {}, b"oops")})
                d = c.check("https://a.example/x")
                self.assertTrue(d.deferred)
                self.assertFalse(d.allowed)
                self.assertEqual(d.reason, "robots_server_error")
                self.assertEqual(d.deferred_until, (int(clock.now // 86400) + 1) * 86400)
                for _ in range(3):
                    self.assertFalse(c.check("https://a.example/other").allowed)
                self.assertEqual(len(t.requests), 1)  # not even robots.txt again; never the host
                clock.now = d.deferred_until  # next UTC day: try again
                t.routes[ROBOTS] = (200, {}, b"")
                self.assertTrue(c.check("https://a.example/x").allowed)
                self.assertEqual(len(t.requests), 2)

    def test_deferral_covers_all_origins_of_the_host(self):
        c, t, _ = make({ROBOTS: (503, {}, b"")})
        c.check("https://a.example/x")
        self.assertTrue(c.check("http://a.example/y").deferred)
        self.assertEqual(len(t.requests), 1)
        self.assertFalse(c.check("https://a.example:8443/y").allowed)

    def test_other_hosts_unaffected_by_deferral(self):
        c, _, _ = make({ROBOTS: (503, {}, b""), "https://b.example/robots.txt": (200, {}, b"")})
        self.assertTrue(c.check("https://a.example/x").deferred)
        self.assertTrue(c.check("https://b.example/x").allowed)

    def test_timeout_and_network_errors_defer(self):
        for exc in (TimeoutError("t"), TransportError("net"), OSError("reset")):
            with self.subTest(exc=type(exc).__name__):
                c, t, _ = make({ROBOTS: exc})
                d = c.check("https://a.example/x")
                self.assertTrue(d.deferred and not d.allowed)
                self.assertEqual(d.reason, "robots_unreachable")
                c.check("https://a.example/y")
                self.assertEqual(len(t.requests), 1)

    def test_error_while_streaming_body_defers(self):
        def boom():
            yield b"User-agent: *\n"
            raise TransportError("read failed")
        c, _, _ = make({ROBOTS: lambda url: Response(200, {}, boom())})
        self.assertTrue(c.check("https://a.example/x").deferred)

    def test_403_and_401_are_blocked_and_deferred_with_reason(self):
        for status in (401, 403):
            with self.subTest(status=status):
                c, t, _ = make({ROBOTS: (status, {}, b"")})
                d = c.check("https://a.example/x")
                self.assertTrue(d.blocked and d.deferred and not d.allowed)
                self.assertEqual(d.reason, "robots_forbidden")
                self.assertFalse(c.check("https://a.example/y").allowed)
                self.assertEqual(len(t.requests), 1)

    def test_404_and_other_4xx_allow_everything(self):
        for status in (404, 410, 400, 428):
            with self.subTest(status=status):
                c, t, clock = make({ROBOTS: (status, {}, b"<html>not found</html>")})
                d = c.check("https://a.example/anything")
                self.assertTrue(d.allowed)
                self.assertFalse(d.deferred or d.blocked)
                self.assertEqual(d.reason, "robots_not_found")
                self.assertIsNone(d.crawl_delay)
                c.check("https://a.example/more")
                self.assertEqual(len(t.requests), 1)  # cached for the TTL too

    def test_429_defers_the_host(self):
        c, t, _ = make({ROBOTS: (429, {}, b"")})
        d = c.check("https://a.example/x")
        self.assertTrue(d.deferred and not d.allowed and not d.blocked)
        self.assertEqual(d.reason, "robots_rate_limited")
        c.check("https://a.example/y")
        self.assertEqual(len(t.requests), 1)

    def test_same_host_redirect_followed_cross_host_refused(self):
        c, t, _ = make({ROBOTS: (301, {"Location": "https://a.example/new-robots.txt"}, b""),
                        "https://a.example/new-robots.txt": (200, {}, fixture("robots_star_only.txt"))})
        self.assertFalse(c.check("https://a.example/secret").allowed)
        self.assertEqual(len(t.requests), 2)
        c2, t2, _ = make({ROBOTS: (302, {"Location": "https://evil.example/robots.txt"}, b"")})
        d = c2.check("https://a.example/x")
        self.assertTrue(d.deferred and not d.allowed)
        self.assertEqual(d.reason, "robots_redirect_refused")
        self.assertEqual(t2.urls, [ROBOTS])  # the other host was never contacted

    def test_redirect_loop_and_missing_location_defer(self):
        c, t, _ = make({ROBOTS: (302, {"Location": ROBOTS}, b"")})
        self.assertTrue(c.check("https://a.example/x").deferred)
        self.assertEqual(len(t.requests), r.MAX_REDIRECTS + 1)
        c2, _, _ = make({ROBOTS: (302, {}, b"")})
        self.assertTrue(c2.check("https://a.example/x").deferred)

    def test_oversize_robots_is_cut_at_last_full_line(self):
        def big(url):
            def it():
                yield b"User-agent: *\nDisallow: /a\nDisallow: /b"  # the last line is incomplete
                raise BodyTooLargeError("cap")
            return Response(200, {}, it())
        c, t, _ = make({ROBOTS: big})
        self.assertFalse(c.check("https://a.example/a").allowed)
        self.assertTrue(c.check("https://a.example/b").allowed)  # incomplete rule dropped, not half-applied
        self.assertEqual(t.requests[0][3], r.ROBOTS_MAX_BYTES)

    def test_oversize_robots_with_nothing_readable_defers_the_host(self):
        # the real transport raises on a declared Content-Length > cap before yielding a single byte
        def refused(url):
            def it():
                raise BodyTooLargeError("declared Content-Length exceeds the cap")
                yield b""
            return Response(200, {}, it())
        c, t, _ = make({ROBOTS: refused})
        d = c.check("https://a.example/private")
        self.assertTrue(d.deferred and not d.allowed)
        self.assertEqual(d.reason, "robots_too_large")
        self.assertFalse(c.check("https://a.example/other").allowed)
        self.assertEqual(len(t.requests), 1)

    def test_oversize_robots_without_any_full_line_defers_the_host(self):
        def big(url):
            def it():
                yield b"User-agent: *"  # no newline before the cap
                raise BodyTooLargeError("cap")
            return Response(200, {}, it())
        c, _, _ = make({ROBOTS: big})
        self.assertEqual(c.check("https://a.example/x").reason, "robots_too_large")

    def test_network_disabled_propagates_and_does_not_defer(self):
        c, _, _ = make({ROBOTS: NetworkDisabledError("off")})
        with self.assertRaises(NetworkDisabledError):
            c.check("https://a.example/x")

    def test_unsupported_urls(self):
        c, t, _ = make({})
        for u in ("ftp://a.example/x", "file:///etc/passwd", "/relative", "https://a.example:99999999/x"):
            with self.subTest(url=u):
                self.assertFalse(c.check(u).allowed)
        self.assertEqual(t.requests, [])

    def test_utf8_bom_and_garbage_bytes_do_not_crash(self):
        c, _, _ = make({ROBOTS: (200, {}, b"\xef\xbb\xbfUser-agent: *\nDisallow: /x\n\xff\xfe\x00junk")})
        self.assertFalse(c.check("https://a.example/x").allowed)

    def test_ipv6_host_robots_url(self):
        c, t, _ = make({"http://[::1]:8080/robots.txt": (404, {}, b"")})
        self.assertTrue(c.check("http://[::1]:8080/x").allowed)
        self.assertEqual(t.urls, ["http://[::1]:8080/robots.txt"])


# ---- transport ----

UA_RE = r"^ONJEON-SourceArchiver/\S+ \(\+ops@example\.org\)$"
SYSTEM_GETADDRINFO = socket.getaddrinfo
GLOBAL_IP = "93.184.216.34"


def cfg(**kw):
    return CrawlerConfig(contact="ops@example.org", **kw)


class FakeHttpResponse:
    def __init__(self, status=200, headers=None, body=b""):
        self.status = status
        self.headers = Message()
        for k, v in (headers or {}).items():
            self.headers[k] = v
        self._buf = io.BytesIO(body)
        self.read_sizes = []
        self.closed = False

    def read(self, n=-1):
        self.read_sizes.append(n)
        return self._buf.read(n)

    def isclosed(self):
        return self.closed

    def close(self):
        self.closed = True


def http_response(message):
    sock = mock.Mock()
    sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\n" + message)
    response = http.client.HTTPResponse(sock)
    response.begin()
    return response


class NoSocketCase(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if k != t.ENV_ALLOW_NETWORK}
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
            env.pop(k, None)
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        for target in ("socket.socket.connect", "socket.create_connection", "socket.getaddrinfo"):
            q = mock.patch(target, side_effect=AssertionError("socket/DNS touched"))
            q.start()
            self.addCleanup(q.stop)


class NetworkEnabledCase(NoSocketCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, {t.ENV_ALLOW_NETWORK: "1"}))


class GateTest(NoSocketCase):
    def refused_before_opener(self, tr, url):
        with mock.patch.object(tr._opener, "open", side_effect=AssertionError("opener used")) as op:
            with self.assertRaises(t.NetworkDisabledError):
                tr.request(url, None, 5, 1000)
            op.assert_not_called()

    def test_refused_by_default_before_any_socket(self):
        tr = t.UrllibTransport(cfg())
        for url in ("https://insurer.invalid/robots.txt", "http://203.0.113.9/x", "http://localhost/x",
                    "http://127.0.0.1.invalid/x", "http://0x7f.1/x",
                    "http://[2001:db8::1]/x"):
            with self.subTest(url=url):
                self.refused_before_opener(tr, url)

    def test_config_flag_alone_is_not_enough(self):
        self.refused_before_opener(t.UrllibTransport(cfg(network_enabled=True)), "https://insurer.invalid/x")

    def test_env_flag_alone_is_not_enough(self):
        with mock.patch.dict(os.environ, {t.ENV_ALLOW_NETWORK: "1"}):
            self.refused_before_opener(t.UrllibTransport(cfg()), "https://insurer.invalid/x")

    def test_env_flag_must_be_exactly_one(self):
        tr = t.UrllibTransport(cfg(network_enabled=True))
        for v in ("0", "true", "yes", "", "1 "):
            with self.subTest(v=v), mock.patch.dict(os.environ, {t.ENV_ALLOW_NETWORK: v}):
                self.refused_before_opener(tr, "https://insurer.invalid/x")

    def test_both_flags_pass_the_gate(self):
        tr = t.UrllibTransport(cfg(network_enabled=True))
        with mock.patch.dict(os.environ, {t.ENV_ALLOW_NETWORK: "1"}):
            tr.check_destination("https://insurer.invalid/x")  # gate only: no request is made
            with mock.patch.object(tr._opener, "open", return_value=FakeHttpResponse(200, {}, b"ok")) as op:
                with tr.request("https://insurer.invalid/x", None, 5, 1000) as r:
                    self.assertEqual(b"".join(r.body_iter), b"ok")
                op.assert_called_once()

    def test_loopback_literals_require_both_flags_before_even_resolving(self):
        for url in ("http://127.0.0.1:8080/x", "http://127.9.9.9/x", "http://[::1]:9/x"):
            for config_enabled, env_enabled in ((False, False), (False, True), (True, False)):
                with self.subTest(url=url, config_enabled=config_enabled, env_enabled=env_enabled):
                    with mock.patch.dict(os.environ, {t.ENV_ALLOW_NETWORK: str(int(env_enabled))}):
                        self.refused_before_opener(t.UrllibTransport(cfg(network_enabled=config_enabled)), url)

    def test_network_flag_cannot_be_set_from_transport_arguments(self):
        import inspect
        self.assertEqual(list(inspect.signature(t.UrllibTransport.__init__).parameters), ["self", "config"])
        self.assertIs(CrawlerConfig().network_enabled, False)

    def test_malformed_urls_refused(self):
        tr = t.UrllibTransport(cfg())
        for url in ("ftp://127.0.0.1/x", "file:///etc/passwd", "/x", "http://", "http://user:pw@127.0.0.1/x",
                    "http://127.0.0.1@insurer.invalid/x",
                    "http://127.0.0.1:99999/x"):
            with self.subTest(url=url), self.assertRaises(t.TransportError):
                tr.check_destination(url)

    def test_constructor_needs_an_honest_contact(self):
        with self.assertRaises(UserAgentError):
            t.UrllibTransport(CrawlerConfig())
        with self.assertRaises(UserAgentError):
            t.UrllibTransport(CrawlerConfig(contact="Mozilla/5.0"))


class OpenerTest(NetworkEnabledCase):
    def test_env_proxies_are_ignored(self):
        proxies = {"HTTP_PROXY": "http://proxy.invalid:3128", "HTTPS_PROXY": "http://proxy.invalid:3128",
                   "http_proxy": "http://proxy.invalid:3128", "https_proxy": "http://proxy.invalid:3128",
                   "ALL_PROXY": "socks5://p.invalid"}
        seen = []

        def fake_do_open(self_, http_class, req, **kw):
            seen.append((req.host, req.selector, req.type))
            return FakeHttpResponse(200, {}, b"ok")

        with mock.patch.dict(os.environ, proxies):
            self.assertEqual(urllib.request.getproxies()["http"], "http://proxy.invalid:3128")  # the env is hostile
            tr = t.UrllibTransport(cfg(network_enabled=True))
            # ProxyHandler({}) defines no *_open methods, so OpenerDirector does not even list it: no proxy
            # handler (and no env lookup) exists in the opener. The explicit call is pinned by StaticTest below.
            self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler) for h in tr._opener.handlers))
            with mock.patch.object(urllib.request.HTTPHandler, "do_open", fake_do_open):
                tr.request("http://insurer.invalid:1/x", None, 5, 10).close()
        self.assertEqual(seen, [("insurer.invalid:1", "/x", "http")])  # went to the target itself, not the proxy

    def test_explicit_empty_proxy_handler_has_no_proxies(self):
        h = urllib.request.ProxyHandler({})
        self.assertEqual(h.proxies, {})
        self.assertEqual([m for m in dir(h) if m.endswith("_open") and m != "proxy_open"], [])

    def test_opener_has_no_redirect_error_or_default_header_handlers(self):
        op = t.UrllibTransport(cfg(network_enabled=True))._opener
        self.assertEqual({type(h) for h in op.handlers}, {t._HTTPHandler, t._HTTPSHandler})
        self.assertFalse(any(isinstance(h, urllib.request.HTTPRedirectHandler) for h in op.handlers))
        self.assertFalse(any(isinstance(h, urllib.request.HTTPErrorProcessor) for h in op.handlers))
        self.assertEqual(op.addheaders, [])  # no Python-urllib default User-agent

    def test_redirect_is_returned_not_followed_and_headers_are_exact(self):
        tr = t.UrllibTransport(cfg(network_enabled=True))
        calls = []

        def fake_do_open(self_, http_class, req, **kw):
            calls.append(req)
            return FakeHttpResponse(302, {"Location": "http://insurer.invalid:2/elsewhere"}, b"moved")

        with mock.patch.object(urllib.request.HTTPHandler, "do_open", fake_do_open):
            with tr.request("http://insurer.invalid:1/start", {"If-None-Match": '"abc"'}, 5, 1000) as r:
                self.assertEqual(r.status, 302)
                self.assertEqual(r.headers["location"], "http://insurer.invalid:2/elsewhere")
        self.assertEqual(len(calls), 1)  # the redirect target was never requested
        sent = {k.lower(): v for k, v in calls[0].header_items()}
        self.assertEqual(set(sent), {"user-agent", "accept", "if-none-match", "host"})
        self.assertRegex(sent["user-agent"], UA_RE)
        self.assertEqual(sent["accept"], "*/*")
        self.assertEqual(calls[0].get_method(), "GET")

    def test_error_statuses_come_back_as_responses(self):
        tr = t.UrllibTransport(cfg(network_enabled=True))
        for status in (403, 404, 503):
            with mock.patch.object(urllib.request.HTTPHandler, "do_open", lambda *a, s=status, **k: FakeHttpResponse(s, {}, b"x")):
                with tr.request("http://insurer.invalid:1/x", None, 5, 10) as r:
                    self.assertEqual(r.status, status)


class HeadersAndLimitsTest(NetworkEnabledCase):
    def setUp(self):
        super().setUp()
        self.tr = t.UrllibTransport(cfg(network_enabled=True))

    def test_only_allowed_headers(self):
        h = self.tr.build_headers({"accept": "text/html", "If-Modified-Since": "Wed, 21 Oct 2015 07:28:00 GMT"})
        self.assertEqual(h, {"User-Agent": self.tr.user_agent, "Accept": "text/html",
                             "If-Modified-Since": "Wed, 21 Oct 2015 07:28:00 GMT"})
        self.assertEqual(self.tr.build_headers(None), {"User-Agent": self.tr.user_agent, "Accept": "*/*"})

    def test_caller_cannot_override_user_agent_or_add_browser_headers(self):
        for name in ("User-Agent", "user-agent", "Referer", "Cookie", "Accept-Language", "Sec-Fetch-Mode",
                     "Authorization", "Range", "X-Forwarded-For", "Host"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.tr.build_headers({name: "x"})
        with self.assertRaises(ValueError):
            self.tr.build_headers({"Accept": "a\r\nX: y"})

    def test_argument_validation(self):
        for timeout in (0, -1, float("nan"), True, "5"):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                self.tr.request("http://insurer.invalid:1/x", None, timeout, 10)
        for cap in (0, -5, 1.5, True, CrawlerConfig().object_cap_bytes + 1):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                self.tr.request("http://insurer.invalid:1/x", None, 5, cap)

    def test_body_cap_while_streaming(self):
        resp = FakeHttpResponse(200, {}, b"x" * 1000)
        with mock.patch.object(self.tr._opener, "open", return_value=resp):
            r = self.tr.request("http://insurer.invalid:1/x", None, 5, 300)
            got = bytearray()
            with self.assertRaises(t.BodyTooLargeError):
                for chunk in r.body_iter:
                    got += chunk
        self.assertEqual(len(got), 300)  # exactly the cap, never a byte more
        self.assertTrue(resp.closed)
        self.assertLessEqual(max(resp.read_sizes), 301)
        self.assertLessEqual(resp._buf.tell(), 301)  # did not slurp the rest

    def test_body_exactly_at_cap_is_fine_and_chunks_are_bounded(self):
        size = 3 * t.CHUNK_BYTES + 5
        resp = FakeHttpResponse(200, {}, b"y" * size)
        with mock.patch.object(self.tr._opener, "open", return_value=resp):
            r = self.tr.request("http://insurer.invalid:1/x", None, 5, size)
            chunks = list(r.body_iter)
        self.assertEqual(sum(map(len, chunks)), size)
        self.assertLessEqual(max(map(len, chunks)), t.CHUNK_BYTES)
        self.assertTrue(resp.closed)

    def test_declared_content_length_over_cap_reads_nothing(self):
        resp = FakeHttpResponse(200, {"Content-Length": "5000"}, b"z" * 5000)
        with mock.patch.object(self.tr._opener, "open", return_value=resp):
            r = self.tr.request("http://insurer.invalid:1/x", None, 5, 100)
            self.assertEqual(r.status, 200)
            with self.assertRaises(t.BodyTooLargeError):
                next(r.body_iter)
        self.assertEqual(resp.read_sizes, [])
        self.assertTrue(resp.closed)

    def test_hostile_content_length_never_raises_valueerror(self):
        for value, oversize in (("\u00b2", False), ("9" * 5000, True), ("abc", False), ("-5", False)):
            resp = FakeHttpResponse(200, {"Content-Length": value}, b"ok")
            with mock.patch.object(self.tr._opener, "open", return_value=resp):
                r = self.tr.request("http://insurer.invalid:1/x", None, 5, 100)
                if oversize:
                    with self.assertRaises(t.BodyTooLargeError):
                        next(r.body_iter)
                else:
                    self.assertEqual(b"".join(r.body_iter), b"ok")

    def test_close_without_iterating_closes_the_connection(self):
        resp = FakeHttpResponse(200, {}, b"abc")
        with mock.patch.object(self.tr._opener, "open", return_value=resp):
            self.tr.request("http://insurer.invalid:1/x", None, 5, 100).close()
        self.assertTrue(resp.closed)

    def test_network_errors_become_transport_errors_without_details(self):
        for exc in (urllib.error.URLError("secret-host-detail"), TimeoutError("t"), ConnectionResetError("r")):
            with self.subTest(exc=type(exc).__name__), mock.patch.object(self.tr._opener, "open", side_effect=exc):
                with self.assertRaises(t.TransportError) as cm:
                    self.tr.request("http://insurer.invalid:1/x", None, 5, 100)
                self.assertNotIn("secret-host-detail", str(cm.exception))

    def test_read_error_mid_stream_is_a_transport_error(self):
        resp = FakeHttpResponse(200, {}, b"abc")
        resp.read = mock.Mock(side_effect=ConnectionResetError("boom"))
        with mock.patch.object(self.tr._opener, "open", return_value=resp):
            r = self.tr.request("http://insurer.invalid:1/x", None, 5, 100)
            with self.assertRaises(t.TransportError):
                list(r.body_iter)
        self.assertTrue(resp.closed)

    def test_response_headers_are_lowercased_and_joined(self):
        resp = FakeHttpResponse(200, {"Content-Type": "text/html"}, b"")
        resp.headers["Set-Cookie"] = "a=1"
        resp.headers["Set-Cookie"] = "b=2"
        with mock.patch.object(self.tr._opener, "open", return_value=resp):
            r = self.tr.request("http://insurer.invalid:1/x", None, 5, 100)
        self.assertEqual(r.headers["content-type"], "text/html")
        self.assertEqual(r.headers["set-cookie"], "a=1, b=2")

    def test_time_until_consumption_counts_against_the_same_deadline(self):
        clock = FakeClock()
        resp = FakeHttpResponse(200, {}, b"ok")

        def open_response(*args, **kwargs):
            clock.advance(3)
            return resp

        with mock.patch.object(self.tr._opener, "open", side_effect=open_response), \
                mock.patch.object(t.time, "monotonic", clock):
            with self.tr.request("https://insurer.invalid/x", None, 5, 100) as response:
                clock.advance(2)
                with self.assertRaisesRegex(TransportError, "TimeoutError"):
                    next(response.body_iter)
        self.assertEqual(resp.read_sizes, [])
        self.assertTrue(resp.closed)

    def test_listing_post_shares_one_deadline_with_body_reads(self):
        clock = FakeClock()
        resp = FakeHttpResponse(200, {}, b"ok")
        deadline = clock() + 5

        def open_listing(req, timeout):
            self.assertEqual(req.get_method(), "POST")
            self.assertEqual(req.data, b"{}")
            self.assertEqual(req.get_header("Content-type"), "application/json")
            self.assertEqual(req.deadline, deadline)
            clock.advance(3)
            return resp

        with mock.patch.object(self.tr._opener, "open", side_effect=open_listing), \
                mock.patch.object(t.time, "monotonic", clock):
            with self.tr.request_listing("https://insurer.invalid/x", None, 5, 100,
                                         data=b"{}", content_type="application/json") as response:
                clock.advance(2)
                with self.assertRaisesRegex(TransportError, "TimeoutError"):
                    next(response.body_iter)
        self.assertEqual(resp.read_sizes, [])
        self.assertTrue(resp.closed)

    def test_completed_http_body_validates_even_if_consumer_finishes_after_deadline(self):
        body = b"%PDF-1.7"
        chunked = b"Transfer-Encoding: chunked\r\n\r\n8\r\n" + body + b"\r\n0\r\nX-Trailer: yes\r\n\r\n"
        fixed = b"Content-Length: 8\r\n\r\n" + body

        for message, content_length in ((fixed, len(body)), (chunked, None)):
            with self.subTest(content_length=content_length):
                resp = http_response(message)
                clock = FakeClock()

                def consume(chunks):
                    for chunk in chunks:
                        self.assertTrue(resp.isclosed())
                        clock.advance(6)
                        yield chunk

                with mock.patch.object(self.tr._opener, "open", return_value=resp), \
                        mock.patch.object(t.time, "monotonic", clock), \
                        mock.patch.object(resp, "read", wraps=resp.read) as read:
                    with self.tr.request("http://insurer.invalid/x", None, 5, 100) as response:
                        info = BodyStreamInfo(consume(response.body_iter), content_length=content_length)
                        result = validate_document(info, "pdf")
                    self.assertTrue(result.ok, result.reason)
                    self.assertEqual(result.size_bytes, len(body))
                    read.assert_called_once()

    def test_deadline_applies_while_http_framing_is_incomplete(self):
        for message in (b"Content-Length: 3\r\n\r\nOK!", b"\r\nOK!",
                        b"Transfer-Encoding: chunked\r\n\r\n2\r\nOK\r\n0\r\n\r\n"):
            with self.subTest(message=message):
                resp = http_response(message)
                clock = FakeClock()
                with mock.patch.object(self.tr._opener, "open", return_value=resp), \
                        mock.patch.object(t.time, "monotonic", clock), mock.patch.object(t, "CHUNK_BYTES", 2):
                    with self.tr.request("http://insurer.invalid/x", None, 5, 100) as response:
                        self.assertEqual(next(response.body_iter), b"OK")
                        self.assertFalse(resp.isclosed())
                        clock.advance(6)
                        with self.assertRaisesRegex(TransportError, "TimeoutError"):
                            next(response.body_iter)
                self.assertTrue(resp.isclosed())

    def test_final_read_that_runs_past_deadline_is_rejected(self):
        clock = FakeClock()
        resp = http_response(b"Content-Length: 2\r\n\r\nOK")
        read = resp.read

        def slow_read(size):
            clock.advance(6)
            return read(size)

        with mock.patch.object(self.tr._opener, "open", return_value=resp), \
                mock.patch.object(t.time, "monotonic", clock), mock.patch.object(resp, "read", slow_read):
            with self.tr.request("http://insurer.invalid/x", None, 5, 100) as response:
                with self.assertRaisesRegex(TransportError, "TimeoutError"):
                    next(response.body_iter)
                self.assertTrue(resp.isclosed())


def resolved_addresses(*ips, port=80):
    return [
        (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
         (ip, port, 0, 0) if ":" in ip else (ip, port))
        for ip in ips
    ]


class DestinationTest(NetworkEnabledCase):
    def setUp(self):
        super().setUp()
        self.tr = t.UrllibTransport(cfg(network_enabled=True))

    def test_non_global_literals_are_refused_with_both_flags_enabled(self):
        for host in ("127.0.0.1", "127.1", "2130706433", "[::1]", "[::ffff:127.0.0.1]",
                     "10.0.0.1", "169.254.1.1", "100.64.0.1", "224.0.0.1", "0.0.0.0",
                     "[fc00::1]", "[fe80::1]", "[ff02::1]", "[fec0::1]", "[::]"):
            with self.subTest(host=host), mock.patch("socket.getaddrinfo", wraps=SYSTEM_GETADDRINFO) as dns, \
                    mock.patch("socket.socket", side_effect=AssertionError("socket opened")):
                with self.assertRaises(t.RefusedRequestError):
                    self.tr.request(f"http://{host}/x", None, 1, 100)
                dns.assert_called_once()

    def test_any_non_global_dns_answer_refuses_the_entire_request(self):
        other_host = "http://insurer.invalid/x"
        for ips in ((), ("127.0.0.1",), ("169.254.1.1", GLOBAL_IP), (GLOBAL_IP, "fd00::1"),
                    (GLOBAL_IP, "::ffff:10.0.0.1"), ("192.88.99.2",), (GLOBAL_IP, "192.88.99.1"),
                    (GLOBAL_IP, "::ffff:192.88.99.2")):
            with self.subTest(ips=ips), mock.patch("socket.getaddrinfo", return_value=resolved_addresses(*ips)), \
                    mock.patch("socket.socket", side_effect=AssertionError("socket opened")) as open_socket:
                with self.assertRaises(t.RefusedRequestError):
                    self.tr.request(other_host, None, 1, 100)
                open_socket.assert_not_called()

    def test_listing_post_refuses_mixed_dns_answers_before_socket_creation(self):
        answers = resolved_addresses(GLOBAL_IP, "10.0.0.1", port=443)
        with mock.patch("socket.getaddrinfo", return_value=answers) as dns, \
                mock.patch("socket.socket", side_effect=AssertionError("socket opened")) as open_socket:
            with self.assertRaises(t.RefusedRequestError):
                self.tr.request_listing("https://insurer.invalid/x", None, 5, 100,
                                        data=b"page=1", content_type="application/x-www-form-urlencoded")
            dns.assert_called_once()
            open_socket.assert_not_called()

    def test_non_global_special_purpose_answers_are_refused_before_socket_creation(self):
        for ip in ("192.0.0.8", "192.0.0.11", "192.0.0.255", "::ffff:192.0.0.8",
                   "192.0.2.1", "198.51.100.1", "203.0.113.1", "198.18.0.1", "255.255.255.255",
                   "64:ff9b:1::1", "100:0:0:1::1", "2001:2::1", "2001:db8::1", "2002::1",
                   "3ffe::1", "3fff::1", "5f00::1"):
            with self.subTest(ip=ip), mock.patch("socket.getaddrinfo", return_value=resolved_addresses(GLOBAL_IP, ip)), \
                    mock.patch("socket.socket", side_effect=AssertionError("socket opened")) as open_socket:
                with self.assertRaises(t.RefusedRequestError):
                    self.tr.request("http://insurer.invalid/x", None, 1, 100)
                open_socket.assert_not_called()

    def test_global_protocol_assignments_connect_to_the_resolved_addresses(self):
        for ip in ("192.0.0.9", "192.0.0.10", "::ffff:192.0.0.9", "2001:1::1", "2001:1::2",
                   "2001:1::3", "2001:3::1", "2001:4:112::1", "2001:20::1", "2001:30::1"):
            candidate, = resolved_addresses(ip)
            connected = mock.Mock()
            connected.makefile.return_value = io.BufferedReader(io.BytesIO(
                b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n"))
            with self.subTest(ip=ip), mock.patch("socket.getaddrinfo", return_value=[candidate]), \
                    mock.patch("socket.socket", return_value=connected):
                with self.tr.request("http://insurer.invalid/x", None, 1, 100) as response:
                    self.assertEqual(list(response.body_iter), [])
                connected.connect.assert_called_once_with(candidate[-1])

    def test_resolution_consumes_the_deadline_before_tcp(self):
        clock = FakeClock()

        def resolve(*args, **kwargs):
            clock.advance(2)
            return resolved_addresses(GLOBAL_IP)

        with mock.patch("socket.getaddrinfo", side_effect=resolve), mock.patch.object(t.time, "monotonic", clock), \
                mock.patch("socket.socket", side_effect=AssertionError("socket opened")):
            with self.assertRaisesRegex(TransportError, "TimeoutError"):
                self.tr.request("http://insurer.invalid/x", None, 1, 100)

    def test_timed_out_dns_lookup_occupies_a_worker_slot_until_it_returns(self):
        slots = threading.BoundedSemaphore(1)
        unblock = threading.Event()

        def resolve(*args, **kwargs):
            if not unblock.wait(5):
                raise AssertionError("test failed to unblock the resolver")
            return resolved_addresses(GLOBAL_IP)

        with mock.patch.object(t, "_DNS_SLOTS", slots), \
                mock.patch("socket.getaddrinfo", side_effect=resolve) as dns, \
                mock.patch("socket.socket", side_effect=AssertionError("socket opened")) as tcp:
            try:
                for url in ("http://slow.invalid/x", "http://other.invalid/x"):
                    with self.assertRaisesRegex(TransportError, "TimeoutError"):
                        self.tr.request(url, None, 0.1, 100)
                    dns.assert_called_once_with("slow.invalid", 80, type=socket.SOCK_STREAM,
                                                proto=socket.IPPROTO_TCP)
                tcp.assert_not_called()
            finally:
                unblock.set()
                self.assertTrue(slots.acquire(timeout=1))
                slots.release()

    def test_stalled_robots_dns_releases_the_global_host_reservation(self):
        started = threading.Event()
        unblock = threading.Event()
        finished = threading.Event()
        slow_url = "http://slow.invalid/page"
        other_url = "http://other.invalid/page"

        def resolve(host, port, **kwargs):
            if host == "slow.invalid":
                started.set()
                try:
                    if not unblock.wait(5):
                        raise AssertionError("test failed to unblock the resolver")
                finally:
                    finished.set()
            else:
                self.assertEqual(host, "other.invalid")
            return resolved_addresses(GLOBAL_IP, port=port)

        replies = iter((b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n",
                        b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK"))

        def open_socket(*args):
            conn = mock.Mock()
            conn.makefile.return_value = io.BufferedReader(io.BytesIO(next(replies)))
            return conn

        config = cfg(network_enabled=True, max_global_hosts=1)
        clock = FakeClock()
        transport = t.UrllibTransport(config)
        cache = r.RobotsCache(transport, UA, clock=clock, timeout_s=0.1)
        limiter = HostRateLimiter(config, clock=clock, sleep=clock.advance)
        fetcher = PoliteFetcher(transport, cache, limiter, config, clock=clock, sleep=clock.advance)
        with mock.patch("socket.getaddrinfo", side_effect=resolve) as dns, \
                mock.patch("socket.socket", side_effect=open_socket) as tcp, \
                ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(fetcher.fetch, slow_url, "slow")
            try:
                self.assertTrue(started.wait(1))
                slow = pending.result(timeout=1)
                self.assertFalse(finished.is_set())
                self.assertEqual((slow.kind, slow.reason), ("blocked", "connection_reset"))
                self.assertIsNotNone(slow.blocked_until)
                tcp.assert_not_called()

                other = fetcher.fetch(other_url, "other", timeout=1)
                try:
                    self.assertEqual(other.kind, "success")
                    self.assertEqual(b"".join(other.body_iter), b"OK")
                finally:
                    other.close()
                self.assertEqual(fetcher.fetch(slow_url, "slow").blocked_until, slow.blocked_until)
                self.assertFalse(finished.is_set())
                self.assertEqual([call.args[0] for call in dns.call_args_list],
                                 ["slow.invalid", "other.invalid", "other.invalid"])
                self.assertEqual(tcp.call_count, 2)
            finally:
                unblock.set()
                self.assertTrue(finished.wait(1))

    def test_socket_failure_tries_the_next_validated_address(self):
        candidates = resolved_addresses("2606:4700:4700::1111", GLOBAL_IP)
        connected = mock.Mock()
        conn = t._HTTPConnection("insurer.invalid", deadline=t.time.monotonic() + 1)
        with mock.patch("socket.getaddrinfo", return_value=candidates) as resolver, \
                mock.patch("socket.socket", side_effect=[OSError("IPv6 unavailable"), connected]):
            conn.connect()
        resolver.assert_called_once()
        connected.connect.assert_called_once_with((GLOBAL_IP, 80))
        self.assertIs(conn.sock, connected)
        conn.close()


class WireTransportTest(unittest.TestCase):
    def serve(self, first, *, drip=b""):
        stop = threading.Event()
        started_dripping = threading.Event()
        finished_dripping = threading.Event()
        requests = []

        class Handler(socketserver.StreamRequestHandler):
            timeout = 2

            def handle(self):
                for line in self.rfile:
                    if line == b"\r\n":
                        break
                    requests.append(line)
                try:
                    self.request.sendall(first)
                    for i, byte in enumerate(drip):
                        if stop.wait(0.03):
                            return
                        if i == len(drip) - 1:
                            finished_dripping.set()
                        self.request.sendall(bytes([byte]))
                        if i == 1:
                            started_dripping.set()
                except (BrokenPipeError, ConnectionResetError):
                    pass

        server = self.enterContext(socketserver.TCPServer(("127.0.0.1", 0), Handler))
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        self.addCleanup(stop.set)
        self.enterContext(mock.patch.dict(os.environ, {t.ENV_ALLOW_NETWORK: "1"}))
        return server.server_address, requests, started_dripping, finished_dripping

    def route(self, server_address, port):
        connect = socket.socket.connect
        sockets = []

        def connect_local(sock, endpoint):
            self.assertEqual(endpoint, (GLOBAL_IP, port))
            sockets.append(sock)
            return connect(sock, server_address)

        resolver = self.enterContext(mock.patch("socket.getaddrinfo", return_value=resolved_addresses(GLOBAL_IP, port=port)))
        self.enterContext(mock.patch("socket.socket.connect", connect_local))
        return resolver, sockets

    def test_https_uses_validated_address_and_keeps_host_header_and_sni(self):
        address, requests, _, _ = self.serve(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
        resolver, sockets = self.route(address, 443)
        tr = t.UrllibTransport(cfg(network_enabled=True))
        handler = next(h for h in tr._opener.handlers if isinstance(h, urllib.request.HTTPSHandler))

        def wrap_socket(sock, *, server_hostname):
            self.assertEqual(server_hostname, "insurer.invalid")
            return sock  # record the TLS arguments and use the local server's HTTP stream

        self.assertTrue(handler._context.check_hostname)
        self.assertEqual(handler._context.verify_mode, ssl.CERT_REQUIRED)
        with mock.patch.object(handler._context, "wrap_socket", side_effect=wrap_socket) as tls:
            with tr.request("https://insurer.invalid/x", None, 2, 100) as response:
                self.assertEqual(b"".join(response.body_iter), b"OK")
            tls.assert_called_once()
        resolver.assert_called_once_with("insurer.invalid", 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        self.assertIn(b"Host: insurer.invalid\r\n", requests)
        self.assertEqual([sock.fileno() for sock in sockets], [-1])

    def assert_drip_times_out(self, first, drip, *, headers_received):
        address, _, started, finished = self.serve(first, drip=drip)
        _, sockets = self.route(address, 80)
        tr = t.UrllibTransport(cfg(network_enabled=True))
        if headers_received:
            with tr.request("http://insurer.invalid/x", None, 0.5, 1024) as response:
                self.assertEqual(response.status, 200)
                with self.assertRaisesRegex(TransportError, "TimeoutError"):
                    next(response.body_iter)
        else:
            with self.assertRaisesRegex(TransportError, "TimeoutError"):
                tr.request("http://insurer.invalid/x", None, 0.5, 1024)
        self.assertTrue(started.is_set())
        self.assertFalse(finished.is_set())
        self.assertEqual([sock.fileno() for sock in sockets], [-1])

    def test_slow_drip_inside_a_single_content_length_read(self):
        self.assert_drip_times_out(b"HTTP/1.1 200 OK\r\nContent-Length: 80\r\n\r\nx",
                                   b"x" * 79, headers_received=True)

    def test_slow_drip_inside_a_chunked_metadata_read(self):
        self.assert_drip_times_out(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2;",
                                   b"x" * 80 + b"\r\nOK\r\n0\r\n\r\n", headers_received=True)

    def test_slow_drip_inside_a_header_read(self):
        self.assert_drip_times_out(b"HTTP/1.1 200 OK\r\nX-Test: ",
                                   b"x" * 80 + b"\r\nContent-Length: 0\r\n\r\n", headers_received=False)

    def test_robots_drip_defers_host_and_discards_partial_rules(self):
        prefix = b"User-agent: *\nAllow: /\n"
        rest = b"#" * 78 + b"\n"
        first = f"HTTP/1.1 200 OK\r\nContent-Length: {len(prefix + rest)}\r\n\r\n".encode() + prefix
        address, requests, started, finished = self.serve(first, drip=rest)
        resolver, sockets = self.route(address, 80)
        tr = t.UrllibTransport(cfg(network_enabled=True))
        cache = r.RobotsCache(tr, UA, clock=FakeClock(), timeout_s=0.5)
        decision = cache.check("http://insurer.invalid/page")
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.deferred)
        self.assertEqual(decision.reason, "robots_unreachable")
        self.assertEqual(cache.check("http://insurer.invalid/other"), decision)
        resolver.assert_called_once()
        self.assertEqual(requests[0], b"GET /robots.txt HTTP/1.1\r\n")
        self.assertTrue(started.is_set())
        self.assertFalse(finished.is_set())
        self.assertEqual([sock.fileno() for sock in sockets], [-1])


class FakeTransportTest(unittest.TestCase):
    def test_fake_is_a_transport_and_lives_in_tests_only(self):
        self.assertIsInstance(FakeTransport(), t.Transport)
        self.assertFalse(any("fake" in p.name.lower() for p in (Path(t.__file__).parent).glob("*.py")))
        with self.assertRaises(AssertionError):
            FakeTransport().request("https://x.example/", None, 1, 1)


# ---- static guard ----

CRAWLER = Path(__file__).resolve().parent.parent / "crawler"
FILES = sorted(CRAWLER.glob("*.py"))

FORBIDDEN_NAMES = re.compile(
    r"rotat|spoof|user_?agents?_(list|pool)|ua_(list|pool)|random_?(ua|agent|header)|fake_?(ua|agent)|"
    r"ignore_robots|skip_robots|bypass|circumvent|disable_robots|socks|\btor\b|vpn|set_proxy|proxy_(url|list|pool)|"
    r"captcha|stealth|impersonat", re.IGNORECASE)
BROWSER_HEADERS = {"referer", "cookie", "accept-language", "accept-encoding", "sec-fetch-mode", "sec-fetch-site",
                   "sec-ch-ua", "upgrade-insecure-requests", "x-forwarded-for", "dnt", "origin", "authorization"}
PROXY_ENV = re.compile(r"http_proxy|https_proxy|all_proxy|no_proxy", re.IGNORECASE)


def idents(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id, node
        elif isinstance(node, ast.Attribute):
            yield node.attr, node
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            yield node.name, node
        elif isinstance(node, ast.arg):
            yield node.arg, node
        elif isinstance(node, ast.keyword) and node.arg:
            yield node.arg, node
        elif isinstance(node, ast.alias):
            yield node.name, node


class StaticTest(unittest.TestCase):
    def test_files_found(self):
        self.assertGreaterEqual({p.name for p in FILES}, {"__init__.py", "config.py", "useragent.py", "robots.py", "transport.py"})

    def test_no_circumvention_identifiers(self):
        for p in FILES:
            for name, node in idents(ast.parse(p.read_text(), str(p))):
                self.assertIsNone(FORBIDDEN_NAMES.search(name), f"{p.name}:{node.lineno} {name}")

    def test_no_randomness_in_ua_or_transport(self):
        for fname in ("useragent.py", "transport.py", "robots.py", "config.py"):
            tree = ast.parse((CRAWLER / fname).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertFalse({a.name.split(".")[0] for a in node.names} & {"random", "secrets"}, fname)
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn((node.module or "").split(".")[0], {"random", "secrets"}, fname)

    def test_only_one_proxy_handler_use_and_it_is_empty(self):
        calls = []
        for p in FILES:
            for node in ast.walk(ast.parse(p.read_text())):
                if isinstance(node, ast.Call) and "proxy" in ast.unparse(node.func).lower():
                    calls.append((p.name, ast.unparse(node)))
        self.assertEqual(calls, [("transport.py", "urllib.request.ProxyHandler({})")])

    def test_no_proxy_env_reads_and_no_env_in_robots_or_useragent(self):
        for p in FILES:
            for node in ast.walk(ast.parse(p.read_text())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertIsNone(PROXY_ENV.search(node.value), f"{p.name}:{node.lineno}")
        for fname in ("useragent.py", "robots.py", "config.py"):
            self.assertNotIn("environ", (CRAWLER / fname).read_text(), fname)

    def test_no_browser_like_header_literals_or_user_agent_literals(self):
        for p in FILES:
            for node in ast.walk(ast.parse(p.read_text())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotIn(node.value.strip().lower(), BROWSER_HEADERS, f"{p.name}:{node.lineno}")
                    if p.name != "useragent.py":
                        self.assertNotRegex(node.value, re.compile(r"mozilla|chrome|safari|applewebkit", re.I), p.name)
        # the header whitelist is exactly what the spec allows
        sys.path.insert(0, str(CRAWLER.parent))
        from crawler.transport import ALLOWED_REQUEST_HEADERS
        self.assertEqual(ALLOWED_REQUEST_HEADERS, {"accept", "if-none-match", "if-modified-since"})

    def test_sockets_and_http_clients_only_in_transport(self):
        banned = {"socket", "urllib.request", "http.client", "ssl", "requests", "httpx", "aiohttp", "subprocess",
                  "selenium", "playwright", "boto3", "botocore"}
        for p in FILES:
            if p.name == "transport.py":
                continue
            for node in ast.walk(ast.parse(p.read_text())):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    mods = [(node.module or "")] + [f"{node.module}.{a.name}" for a in node.names]
                for m in mods:
                    self.assertNotIn(m, banned, f"{p.name}: imports {m}")

    def test_no_retry_with_changed_headers(self):
        # robots/transport never loop over header variants: the only loop in robots is the bounded redirect loop
        src = (CRAWLER / "robots.py").read_text()
        self.assertEqual(src.count("(request or self._transport.request)("), 1)
        self.assertEqual(src.count(".request("), 0)
        tsrc = (CRAWLER / "transport.py").read_text()
        self.assertEqual(tsrc.count("self._opener.open("), 1)

    def test_stdlib_only(self):
        std = set(sys.stdlib_module_names)
        for p in FILES:
            for node in ast.walk(ast.parse(p.read_text())):
                if isinstance(node, ast.Import):
                    tops = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    tops = [(node.module or "").split(".")[0]]
                else:
                    continue
                for top in tops:
                    self.assertIn(top, std, f"{p.name}: {top}")


if __name__ == "__main__":
    unittest.main()
