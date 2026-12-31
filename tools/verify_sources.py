#!/usr/bin/env python3
"""Two separate checks of the V1 validation samples (ADR-0015). Never mix their results.

reproduce  보관본 재현 검사 — with the originals preserved at the time:
           byte SHA-256 against samples.csv, every quoted line on its cited page in a fresh
           extraction (HTML: every quoted cell in the visible text), the scanned sample re-OCRed
           with --ocr, and archived extraction outputs regenerated with the same tool version.
           Status codes: vocabulary axis `archive_reproduction`.

detect     현재 출처 변경 감지 — fetch permitted recorded URLs and compare with the last observation:
           reuse --out to carry observations forward while the sample's CSV baseline is current.
           A different document is a new version candidate to archive and review. It never
           replaces the past original and never turns a past reproduction into a failure.
           Archive runs keep baselines per archive target. Reports that keep unarchived changes
           pending can import hash-only baselines exported by a private archive run.
           Status codes: vocabulary axis `source_change`. For HTML the content hash
           (tools/html_content_hash.py, rule html-visible-text-v3) is an auxiliary signal; equal
           content with different bytes is `bytes_changed_content_same`, never byte identity.
           Survey-recorded robots disallows are held without a request, reported as
           `fetch_failed` with detail `robots_disallow`, and keep the run nonzero.

Originals come from the raw archive (tools/source_archive.py layout; file:// or s3://) or from a
cache directory laid out by samples.csv `cache_path`. Downloads are untrusted input: HTTPS-only,
exact hosts in data/registry/source_fetch_hosts.json, same-origin
redirects only, final URL recorded, single RFC 9110 Content-Type validation, PDF/XHTML/HTML
structural format checks (including PDF 1.2+ name escapes and PDF 1.5+ compressed object streams),
and known HTML block-page checks before any write. HTML checks include recorded HTTP 200 notice
hashes, `<title>` and body geographic denial/outage checks (excluding link, navigation, button,
option, and footer chrome only for short notice labels when primary body content is present). Redirect response bodies are closed
unread. Final bodies over MAX_FETCH_BYTES are refused (streaming stops at cap + 1 byte). TLS
verification stays on; only network errors are retried. Each fetch has one wall-clock deadline
across redirects, body reads and retries. Rejections are `fetch_failed`. Reproduction bounds
extractor subprocesses and removes its temporary files.

Usage:
  verify_sources.py reproduce --raw file:///archive/raw [--derived file:///archive/derived] [--ocr] --report r.json
  verify_sources.py reproduce --cache DIR ...
  verify_sources.py detect --out DIR [--raw T] [--archive-new] [--keep-unarchived-changes-pending] --report d.json
"""
import argparse
import base64
import codecs
import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.parsers.expat as expat
import zlib
from contextlib import ExitStack, closing, contextmanager
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import html_content_hash as hch  # noqa: E402
import source_archive as sa  # noqa: E402
import source_metadata as sm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VAL = ROOT / "docs/blueprint/validation"
EXTRACT_OF = {"klia_pub_cancer_criteria": "klia_pub_cancer_compare"}
PAIRED_HTML = {"klia_pub_cancer_compare": "klia_pub_cancer_criteria", "klia_pub_cancer_criteria": "klia_pub_cancer_compare"}
TOOL_VERSION_TIMEOUT_SECONDS = 10
EXTRACT_TIMEOUT_SECONDS = 120
DETECT_STATE_DIR = ".detect-state"
BASELINE_HASH_FIELDS = ("sha256", "content_sha256", "content_hash_rule")


def now(*, timespec="seconds"):
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec=timespec).replace("+00:00", "Z")


def norm(s):
    return re.sub(r"\s+", "", s)


def quotes(md):
    """(page or None, line) for every quoted line, skipping markers and omission lines."""
    out = []
    for block in re.findall(r"```text\n(.*?)```", md, re.S):
        page = None
        for line in block.splitlines():
            m = re.match(r"\s*\[PDF p\.(\d+)\]\s*$", line)
            if m:
                page = int(m.group(1))
            elif line.strip() and line.strip() != "..." and not line.startswith("### "):
                out.append((page, line))
    return out


def cells(line):
    """Cell texts of a serialized HTML table line `th|td[...]:text | ...`."""
    out = []
    line = re.sub(r"^\[caption\]\s*", "", line)  # serializer marker for <caption>, not source text
    for part in line.split(" | "):
        m = re.match(r"\s*(?:th|td)(?:\[[^\]]*\])?:(.*)$", part)
        text = (m.group(1) if m else part).strip()
        if text:
            out.append(text)
    return out


def visible_text(raw):
    text, _ = hch.decode(raw)
    text = re.sub(r"<!--.*?-->|<script\b.*?</script\s*>|<style\b.*?</style\s*>", " ", text, flags=re.S | re.I)
    return norm(html.unescape(re.sub(r"<[^>]+>", " ", text)))


def tool_version(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=TOOL_VERSION_TIMEOUT_SECONDS)
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)", r.stdout + r.stderr)
        return m.group(1) if m else None
    except FileNotFoundError:
        return None


def pdf_page_texts(pdf, page, cache):
    key = (str(pdf), page)
    if key not in cache:
        outs = []
        for args in (["-layout"], []):
            r = subprocess.run(["pdftotext", *args, "-f", str(page), "-l", str(page), str(pdf), "-"],
                               capture_output=True, text=True, timeout=EXTRACT_TIMEOUT_SECONDS)
            outs.append(norm(r.stdout))
        import pdfplumber  # required: some quotes (HWP-converted PDFs) were taken from pdfplumber output
        with pdfplumber.open(pdf) as d:
            outs.append(norm(d.pages[page - 1].extract_text(x_tolerance=1.5, y_tolerance=3) or ""))
        cache[key] = outs
    return cache[key]


def ocr_page(pdf, page):
    with tempfile.TemporaryDirectory(prefix="onjeon-ocr-") as temp:
        workdir = Path(temp)
        stem = workdir / f"p{page}"
        subprocess.run(["pdftoppm", "-r", "300", "-gray", "-f", str(page), "-l", str(page), "-png", str(pdf), str(stem)],
                       check=True, capture_output=True, timeout=EXTRACT_TIMEOUT_SECONDS)
        png = sorted(workdir.glob(f"p{page}*.png"))[0]
        return subprocess.run(["tesseract", str(png), "-", "-l", "kor", "--psm", "3"],
                              capture_output=True, text=True, timeout=EXTRACT_TIMEOUT_SECONDS).stdout


def rows():
    return sa.read_sample_csv(VAL / "samples.csv")


@contextmanager
def materialize(args, sample_rows):
    """Keep local originals available for the duration of reproduction."""
    sample_rows = sa.checked_sample_rows(sample_rows)
    paths = {}
    with ExitStack() as stack:
        if args.raw:
            raw = sa.store_from_args(args.raw, args)
            work = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="onjeon-reproduce-")))
            for r in sample_rows:
                key = sa.object_key(r["sha256"])
                if raw.exists(key):
                    p = work / r["sha256"]
                    p.write_bytes(raw.get(key))
                    paths[r["sample_id"]] = p
        else:
            for r in sample_rows:
                try:
                    p = sa.confined_path(args.cache, r["cache_path"])
                except sa.UnsafeCachePath:
                    continue  # a cache_path outside the cache is treated as absent
                if p.exists():
                    paths[r["sample_id"]] = p
        yield paths


def reproduce_one(r, paths, args, derived):
    sid = r["sample_id"]
    res = {"sample_id": sid, "sha256_recorded": r["sha256"]}
    p = paths.get(sid)
    if p is None:
        res["status"] = "missing"
        return res
    digest = sa.sha256_bytes(p.read_bytes())
    res["sha256_archived_bytes"] = digest
    if digest != r["sha256"]:
        res["status"] = "hash_mismatch"
        return res
    md = (VAL / "extracts" / f"{EXTRACT_OF.get(sid, sid)}.md").read_text(encoding="utf-8")
    missing, checked = [], 0
    if r["format"] == "html":
        text = visible_text(p.read_bytes())
        sib = PAIRED_HTML.get(sid)
        if sib and sib in paths:  # one extract quotes both KLIA pages
            text += visible_text(paths[sib].read_bytes())
            res["note"] = f"cells checked against this page plus {sib}"
        for _, line in quotes(md):
            for c in cells(line):
                checked += 1
                if norm(c) not in text:
                    missing.append(c[:80])
    elif r["format"] == "scanned_pdf":
        if not args.ocr:
            res["status"] = "ocr_not_rerun"
            return res
        pages = {}
        for page, line in quotes(md):
            if page not in pages:
                pages[page] = ocr_page(p, page)
            checked += 1
            if norm(line) not in norm(pages[page]):
                missing.append(f"p{page}: {line.strip()[:80]}")
        res["_ocr_pages"] = pages
    else:
        texts = {}
        for page, line in quotes(md):
            checked += 1
            if page is None or not any(norm(line) in t for t in pdf_page_texts(p, page, texts)):
                missing.append(f"p{page}: {line.strip()[:80]}")
    res.update(quoted_units=checked, not_found=len(missing), examples=missing[:5])
    if derived is None:
        res["derived"] = None
    else:
        ocr_cache = res.pop("_ocr_pages", {}) if args.ocr else None
        res["derived"] = verify_derived(derived, r["sha256"], r.get("derived_manifest_sha256") or None,
                                        sid, Regenerator(p, ocr_cache, args.ocr))
    res.pop("_ocr_pages", None)
    res["status"] = decide(bool(missing), res["derived"])
    return res


DERIVED_OK = "byte_identical"
DERIVED_STATES = {"byte_identical", "differs", "tool_version_differs", "no_regenerator", "not_rerun"}


def decide(quote_missing, derived):
    """Final archive_reproduction status.

    `derived` is the result of verify_derived() (or None when no derived store was given).
    Full reproduction needs: the pinned manifest found and hash-equal to its pin, linked to this
    raw object, every listed output present with the listed hash, no unlisted outputs, and every
    listed output regenerated byte-identically. A broken record (missing file, tampered or
    missing manifest) is derived_record_invalid; a differing regeneration is derived_mismatch;
    anything not comparable or no pinned manifest is derived_unverified. None of these is success."""
    if quote_missing:
        return "quote_mismatch"
    if derived is None:
        return "derived_unverified"
    if derived.get("record_errors"):
        return "derived_record_invalid"
    if derived.get("manifest") is None:
        return "derived_unverified"
    states = [o["state"] for o in derived.get("outputs", [])]
    if any(s == "differs" for s in states):
        return "derived_mismatch"
    if not states or any(s != DERIVED_OK for s in states):
        return "derived_unverified"
    return "reproduced"


class Regenerator:
    """Regenerates archived derived outputs with tools in this repository. Returns bytes, or a
    state string when it cannot (no_regenerator / tool_version_differs / not_rerun)."""

    def __init__(self, pdf, ocr_pages, ocr_enabled):
        self.pdf, self.ocr_pages, self.ocr_enabled = pdf, ocr_pages or {}, ocr_enabled
        self.cache = {}

    def __call__(self, kind, tool, name):
        tool_name, _, version = tool.partition("@")
        if kind == "text" and tool_name in ("poppler-pdftotext-layout", "poppler-pdftotext-reading-order"):
            if version != tool_version(["pdftotext", "-v"]):
                return "tool_version_differs"
            args = ["-layout"] if tool_name.endswith("layout") else []
            if tool_name not in self.cache:
                self.cache[tool_name] = subprocess.run(["pdftotext", *args, str(self.pdf), "-"],
                                                       capture_output=True, timeout=EXTRACT_TIMEOUT_SECONDS).stdout
            return self.cache[tool_name]
        m = re.match(r"ocr__p-(\d+)\.txt$", name)
        if kind == "ocr" and tool_name == "tesseract" and m:
            if not version.startswith(tool_version(["tesseract", "--version"]) or "?"):
                return "tool_version_differs"
            if not self.ocr_enabled:
                return "not_rerun"
            page = int(m.group(1))
            if page not in self.ocr_pages:
                self.ocr_pages[page] = ocr_page(self.pdf, page)
            return self.ocr_pages[page].encode("utf-8")
        return "no_regenerator"


def manifest_key(raw_digest, manifest_sha256):
    return f"derived/{raw_digest}/manifests/{manifest_sha256}.json"


def verify_derived(derived, raw_digest, pin, sample_id, regen):
    """Check the derived record against the pinned manifest, then regenerate.

    The manifest to verify is fixed by its SHA-256 (samples.csv `derived_manifest_sha256`), never
    discovered by listing the store. Listing is used only to find outputs the manifest does not
    name. Regeneration is compared only after the record itself checks out."""
    result = {"manifest": pin, "record_errors": [], "outputs": []}
    if pin is None:
        return result  # decide(): derived_unverified (nothing pinned to verify against)
    key = manifest_key(raw_digest, pin)
    if not derived.exists(key):
        result["record_errors"].append(f"pinned manifest missing: {key}")
        return result
    body = derived.get(key)
    if sa.sha256_bytes(body) != pin:
        result["record_errors"].append(f"manifest bytes do not hash to the pin: {key}")
        return result
    try:
        manifest = json.loads(body)
    except ValueError:
        result["record_errors"].append("manifest is not valid JSON")
        return result
    if manifest.get("raw_sha256") != raw_digest:
        result["record_errors"].append(f"manifest links raw {manifest.get('raw_sha256')!r}, not {raw_digest}")
    if manifest.get("sample_id") not in (None, sample_id):
        result["record_errors"].append(f"manifest sample_id {manifest.get('sample_id')!r} is not {sample_id}")
    listed = manifest.get("outputs") or []
    if not listed:
        result["record_errors"].append("manifest lists no outputs")
    prefix = f"derived/{raw_digest}/"
    for o in listed:
        k, want = o.get("key", ""), o.get("sha256")
        if not k.startswith(prefix) or len(k.split("/")) != 5:
            result["record_errors"].append(f"listed output outside this raw object: {k}")
        elif not derived.exists(k):
            result["record_errors"].append(f"listed output missing: {k}")
        elif sa.sha256_bytes(derived.get(k)) != want:
            result["record_errors"].append(f"listed output hash differs from manifest: {k}")
    listed_keys = {o.get("key") for o in listed}
    for k in derived.list(prefix):
        parts = k.split("/")
        if len(parts) == 5 and parts[2] != "manifests" and k not in listed_keys:
            result["record_errors"].append(f"output not in the pinned manifest: {k}")
    if result["record_errors"]:
        return result
    for o in sorted(listed, key=lambda x: x["key"]):
        _, _, kind, tool, name = o["key"].split("/")
        got = regen(kind, tool, name)
        if isinstance(got, str):
            state = got
        else:
            state = DERIVED_OK if sa.sha256_bytes(got) == o["sha256"] else "differs"
        assert state in DERIVED_STATES, state
        result["outputs"].append({"key": o["key"], "state": state})
    return result


def cmd_reproduce(args):
    sample_rows = rows()
    results = []
    with materialize(args, sample_rows) as paths:
        derived = sa.store_from_args(args.derived, args) if args.derived else None
        for r in sample_rows:
            try:
                results.append(reproduce_one(r, paths, args, derived))
            except subprocess.TimeoutExpired as e:
                print(f"tool_timeout: {r['sample_id']}: {e.cmd[0]} exceeded {e.timeout:g}s", file=sys.stderr)
                return 1
    unverified = {"ocr_not_rerun", "derived_unverified"} if args.allow_unverified else set()
    return report("reproduce", args, results, ok={"reproduced"} | unverified)


MAX_FETCH_BYTES = 256 * 1024 * 1024  # ~8x the largest recorded sample (32 MB); a bigger body is not a filing PDF/HTML
FETCH_DEADLINE_SECONDS = 120
FETCH_SOCKET_TIMEOUT_SECONDS = 30
SOURCE_HOST_REGISTRY = ROOT / "data/registry/source_fetch_hosts.json"
SOURCE_RESPONSE_REGISTRY = ROOT / "data/registry/sources.csv"
# Conservative hold from the 2026-10-10 survey, not a live robots.txt observation.
# Removing a hold requires reviewing the recorded policy; detect never overrides it.
ROBOTS_DISALLOWED_HOSTS = frozenset({"pub.insure.or.kr"})
ROBOTS_POLICY_SOURCE = "docs/research/2026-10-10_source_survey/A_klia.md#6-접근-제한과-실패"


class RobotsDisallowed(Exception):
    """A source is held by a survey-recorded robots.txt disallow; no request is sent."""


def check_recorded_robots_policy(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    if host in ROBOTS_DISALLOWED_HOSTS:
        raise RobotsDisallowed(f"robots_disallow: {host}: User-agent: *; Disallow: /; {ROBOTS_POLICY_SOURCE}")


class FetchRejected(Exception):
    """A response is not an admissible source document. No retry or archive write."""

    final_url = None


def registered_source_hosts():
    """Read the explicit host registry; missing/invalid policy never permits a request."""
    try:
        hosts = json.loads(SOURCE_HOST_REGISTRY.read_text(encoding="utf-8"))["hosts"]
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if (not isinstance(hosts, list) or not hosts
                or any(not isinstance(host, str) or len(host) > 253
                       or re.fullmatch(rf"{label}(?:\.{label})*", host) is None for host in hosts)
                or len(hosts) != len(set(hosts))):
            raise ValueError("invalid hosts")
        return frozenset(hosts)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise FetchRejected("url_disallowed: source host registry unavailable or invalid") from e


def source_origin(url):
    """Only registered HTTPS hosts without credentials; default ports compare equally."""
    try:
        origin = sm.https_origin(url)
    except ValueError as e:
        if str(e) == "ambiguous HTTPS authority":
            raise FetchRejected("url_disallowed: host is ambiguous") from e
        raise FetchRejected("url_disallowed: invalid source URL") from e
    if origin[1] not in registered_source_hosts():
        raise FetchRejected("url_disallowed: host is not in the source host registry")
    return origin


def check_redirect(source, target):
    check_recorded_robots_policy(target)
    origin = source_origin(source)
    try:
        target_origin = source_origin(target)
    except FetchRejected as e:
        raise FetchRejected("redirect_disallowed: invalid HTTPS target") from e
    if origin != target_origin:
        raise FetchRejected("redirect_disallowed: scheme, host or port changed")


class PolicyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def http_error_302(self, req, fp, code, msg, headers):
        # urllib drains each admitted redirect with an unbounded fp.read() before
        # opening the next URL. These bytes are not the source document: close the
        # connection unread and give the standard URL/loop handling an empty body.
        fp.close()
        with io.BytesIO() as empty_body:
            return super().http_error_302(req, empty_body, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            check_redirect(req.full_url, newurl)
        except (FetchRejected, RobotsDisallowed):
            if fp is not None:
                fp.close()
            raise
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class FetchTooLarge(Exception):
    """The response body exceeds the byte cap; it is neither read to the end nor hashed."""


def read_capped(r, max_bytes):
    """Read at most max_bytes from a response; a larger body (declared or streamed) raises FetchTooLarge."""
    lengths = r.headers.get_all("Content-Length", []) if hasattr(r.headers, "get_all") else []
    if len(lengths) > 1 or (lengths and r.headers.get("Transfer-Encoding") is not None):
        raise FetchRejected("length_mismatch: ambiguous HTTP framing")
    declared = r.headers.get("Content-Length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise FetchTooLarge(f"Content-Length {declared} exceeds {max_bytes} bytes")
    chunks, total = [], 0
    while True:
        chunk = r.read(min(1024 * 1024, max_bytes + 1 - total))
        if not chunk:
            if declared and declared.isdigit() and total != int(declared):
                raise FetchRejected("length_mismatch: incomplete response body")
            return b"".join(chunks)
        total += len(chunk)
        if total > max_bytes:
            raise FetchTooLarge(f"body exceeds {max_bytes} bytes")
        chunks.append(chunk)


SOURCE_MIMES = {
    "pdf": {"application/pdf", "application/octet-stream", "binary/octet-stream"},
    "html": {"text/html", "application/xhtml+xml"},
}
HTTP_TOKEN = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
HTTP_QUOTED_STRING = re.compile(r'"(?:[^"\\\x00-\x08\x0a-\x1f\x7f]|\\[\t \x21-\x7e\x80-\U0010ffff])*"')
XHTML_NS = "http://www.w3.org/1999/xhtml"
HTML_CHECK_BYTES = 256 * 1024
HTML_START_TAGS = frozenset({
    "html", "head", "body", "title", "meta", "table", "div", "p", "a", "form",
    "iframe", "script", "link", "style", "section", "article", "main", "header",
    "nav", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "dl", "span", "center",
})
HTML_CHROME_TAGS = frozenset({"a", "button", "option", "nav", "footer"})
HTML_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
HTML_INLINE_TAGS = frozenset({
    "b", "strong", "i", "em", "u", "span", "font", "small", "mark", "sup", "sub",
    "s", "del", "ins", "code", "abbr", "cite", "q", "var", "time", "bdi", "bdo",
})
CATCH_ALL_ENCODINGS = frozenset({"iso8859-1", "cp1252", "ascii"})
RECORDED_NOTICE_STATUSES = {"200_geoblock_notice", "200_service_outage_notice"}
# Specific denial/challenge phrases, not bare "login" links in ordinary site navigation.
BLOCK_PAGE_MARKERS = (
    "access denied", "request rejected", "verify you are human", "unusual traffic",
    "you have been blocked", "your ip has been blocked", "captcha", "bot detected",
    "automated requests", "the requested url was rejected", "enable javascript and cookies to continue",
    "login required", "please log in", "sign in to continue",
    "로그인이 필요", "접근이 차단", "접근 차단", "비정상적인 접근", "자동화된 접근",
    "해외 ip 차단 안내", "해외ip 차단 안내", "서비스 점검", "서비스 중단 안내",
    "service unavailable", "internal server error",
)
_GEO_ADV = r"(?:\s*(?:현재|일시(?:적으로)?|임시(?:로)?|보안상|전면|모두|원천|잠시))?"
_GEO_DENY_ASSERTION = (
    r"\s*(?:(?:차단|제한)\s*(?:됩|되|합|하고|중|했|하였|입)"
    r"|금지\s*(?:됩|되|합|하고)|허용되지\s*않|(?:이용)?(?:하실|할)\s*수\s*없|불가(?:능)?)"
)
_GEO_DENY = (
    r"\s*(?:(?:차단|제한)\s*(?:됩|되|합|하고|중|했|하였|입|안내|(?=$|[.!?:|]))"
    r"|금지\s*(?:됩|되|합|하고)|허용되지\s*않|(?:이용)?(?:하실|할)\s*수\s*없|불가(?:능)?)"
)
_GEO_PARTICLE = (
    r"(?:\s*(?:에서(?:의|는|도|만)?|의|으로(?:의|는|도)?|로(?:의|는|도)?"
    r"|로부터(?:의|는|도)?|(?:을|를)\s*통한|은|는|이|가))?"
)
_GEO_SITE = r"(?:(?:본|당사)\s*)?(?:홈페이지|웹사이트|사이트|서비스)"
_GEO_USAGE = rf"(?:\s*(?:{_GEO_SITE}(?:을|를)?\s*)?이용(?:이|을|은|는)?)?"


def _compile_geo_block_notice(deny_pattern):
    return re.compile(
        r"geo-?blocked"
        r"|(?:해외|국외)(?:\s*\(\s*(?:해외|국외)\s*\))?"
        r"(?:\s*(?:ip(?:\s*(?:주소|대역))?|지역|네트워크|망|환경))?"
        + _GEO_PARTICLE + _GEO_ADV
        + rf"\s*(?:{_GEO_SITE}\s*)?(?:접속|접근)"
        r"(?:\s*(?:이|가|을|를|은|는|도|시|하여|하신\s*경우|할\s*경우))?"
        + _GEO_USAGE + _GEO_ADV + deny_pattern
        + r"|(?:해외|국외)(?:\s*\(\s*(?:해외|국외)\s*\))?\s*ip(?:\s*(?:주소|대역))?"
        r"(?:\s*(?:에서(?:의|는|도|만)?|의|으로(?:의|는|도)?|로(?:의|는|도)?"
        r"|로부터(?:의|는|도)?|(?:을|를)\s*통한|은|는|이|가|을|를))?"
        + _GEO_ADV + _GEO_USAGE + _GEO_ADV + deny_pattern
        + r"|(?:해외|국외)(?:\s*(?:지역|네트워크|망))?\s*(?:에서(?:의|는|도)?|의|로부터(?:의|는)?)"
        + _GEO_ADV
        + r"\s*(?:(?:본|당사)\s*)?(?:홈페이지|웹사이트|사이트|본\s*서비스|당사\s*서비스)(?:을|를)?\s*"
        r"(?:이용(?:이|을|은|는)?)?"
        + _GEO_ADV + deny_pattern
        + rf"|(?:국내|대한민국|한국)\s*(?:ip|내)?(?:에서)?만\s*(?:{_GEO_SITE}\s*)?"
        r"(?:접속|접근)(?:이|을|은|는)?\s*(?:가능|허용|(?:하실|할)\s*수\s*있)"
        r"|(?:not\s+available|unavailable|restricted|blocked|denied)\s+(?:in|from)\s+(?:your|this)\s+(?:country|region|location)"
        r"|access\s+from\s+(?:your\s+(?:country|region|location)|outside\s+(?:south\s+)?korea|overseas|foreign\s+ip(?:\s+address(?:es)?)?)\s+"
        r"(?:is|has\s+been)\s+(?:denied|restricted|blocked|prohibited)"
        r"|(?:overseas|foreign\s+ip)\s+access\s+(?:is|has\s+been)\s+(?:denied|restricted|blocked|prohibited)"
        r"|(?:overseas|foreign)\s+ip(?:\s+address(?:es)?)?\s+(?:is|are|has\s+been|have\s+been)\s+(?:denied|restricted|blocked|prohibited)"
        r"|only\s+(?:available|accessible)\s+(?:in|from)\s+(?:south\s+)?korea"
    )


# Allow intervening wording in access notices without matching restrictions on insurance coverage.
GEO_ACCESS_NOTICE = re.compile(
    r"국내\s*(?:ip)?에서만\s*접속"
    r"|(?:해외\s*(?:ip(?!\s*차단\s*서비스)|접속|접근)|해외에서(?:의|는)?\s*(?:접속|접근))[^.!?]{0,32}?"
    r"(?:(?:차단|제한|불가)(?!\s*(?:[이가은는]?\s*없|하지 않|되지 않))"
    r"|할 수 없|하실 수 없|허용되지 않)"
)
GEO_BLOCK_NOTICE = _compile_geo_block_notice(_GEO_DENY)
GEO_BLOCK_ASSERTION = _compile_geo_block_notice(_GEO_DENY_ASSERTION)

PDF_HEADER = re.compile(rb"%PDF-(?:1\.[0-7]|2\.0)[ \t]*(?:\r\n|\r|\n)")
PDF_EOF = re.compile(rb"(?:^|[\x00\t\n\f\r ])startxref[\x00\t\n\f\r ]+(\d+)[\x00\t\n\f\r ]+%%EOF[\x00\t\n\f\r ]*\Z")
PDF_OBJ_HEADER = re.compile(rb"(\d+)[\x00\t\n\f\r ]+(\d+)[\x00\t\n\f\r ]+obj(?=[\x00\t\n\f\r ()<>[\]{}/%])")
PDF_XREF_SUBSECTION = re.compile(rb"(\d+)[ \t]+(\d+)[ \t]*(?:\r\n|\r|\n)")
PDF_XREF_20_BLOCK = re.compile(rb"(?:\d{10} \d{5} [nf](?: \r| \n|\r\n))+")
PDF_XREF_ENTRY = re.compile(rb"(\d{10}) (\d{5}) ([nf])[ \t]*(?:\r\n|\r|\n)")
PDF_WS = frozenset(b"\x00\t\n\f\r ")
PDF_DELIM = frozenset(b"()<>[]{}/%")
PDF_WS_OR_DELIM = PDF_WS | PDF_DELIM
PDF_HEX_DIGITS = frozenset(b"0123456789abcdefABCDEF")
PDF_MAX_XREF_HOPS = 64
PDF_MAX_PAGE_TREE_HOPS = 64
PDF_MAX_DICT_BYTES = 1024 * 1024
PDF_MAX_STREAM_FILTERS = 8
PDF_MAX_XREF_BYTES = 64 * 1024 * 1024
PDF_MAX_OBJSTM_BYTES = 64 * 1024 * 1024
PDF_KNOWN_STREAM_FILTERS = frozenset({
    b"/FlateDecode", b"/ASCIIHexDecode", b"/ASCII85Decode", b"/LZWDecode", b"/RunLengthDecode",
})


def parse_content_type(header_values):
    """Parse a single RFC 9110 Content-Type header; reject duplicates, syntax errors, and commas."""
    if not header_values:
        raise FetchRejected("content_type_mismatch: missing Content-Type header")
    if len(header_values) > 1:
        raise FetchRejected("content_type_mismatch: duplicate Content-Type headers")
    raw = header_values[0]
    if not isinstance(raw, str) or any(c in raw for c in "\r\n\x00"):
        raise FetchRejected("content_type_mismatch: invalid Content-Type header")
    raw = raw.strip(" \t")
    pos = 0
    t_match = HTTP_TOKEN.match(raw, pos)
    if not t_match or t_match.end() >= len(raw) or raw[t_match.end()] != "/":
        raise FetchRejected("content_type_mismatch: invalid Content-Type header")
    s_match = HTTP_TOKEN.match(raw, t_match.end() + 1)
    if not s_match:
        raise FetchRejected("content_type_mismatch: invalid Content-Type header")
    media_type = f"{t_match.group(0)}/{s_match.group(0)}".lower()
    pos = s_match.end()
    params = {}
    while pos < len(raw):
        while pos < len(raw) and raw[pos] in " \t":
            pos += 1
        if pos >= len(raw):
            break
        if raw[pos] != ";":
            raise FetchRejected("content_type_mismatch: invalid or conflicting Content-Type header")
        pos += 1
        while pos < len(raw) and raw[pos] in " \t":
            pos += 1
        if pos >= len(raw) or raw[pos] == ";":
            continue
        name_m = HTTP_TOKEN.match(raw, pos)
        if not name_m:
            raise FetchRejected("content_type_mismatch: invalid Content-Type parameter")
        pname = name_m.group(0).lower()
        pos = name_m.end()
        while pos < len(raw) and raw[pos] in " \t":
            pos += 1
        if pos >= len(raw) or raw[pos] != "=":
            raise FetchRejected("content_type_mismatch: invalid Content-Type parameter")
        pos += 1
        while pos < len(raw) and raw[pos] in " \t":
            pos += 1
        if pos < len(raw) and raw[pos] == '"':
            val_m = HTTP_QUOTED_STRING.match(raw, pos)
            if not val_m:
                raise FetchRejected("content_type_mismatch: invalid Content-Type parameter")
            pval = re.sub(r"\\(.)", r"\1", val_m.group(0)[1:-1])
            pos = val_m.end()
        else:
            val_m = HTTP_TOKEN.match(raw, pos)
            if not val_m:
                raise FetchRejected("content_type_mismatch: invalid Content-Type parameter")
            pval = val_m.group(0)
            pos = val_m.end()
        if pname in params and params[pname].lower() != pval.lower():
            raise FetchRejected("content_type_mismatch: conflicting Content-Type parameters")
        params[pname] = pval
    return media_type, params.get("charset")


def _lookup_text_encoding(name):
    if not name or not isinstance(name, str):
        return None
    try:
        info = codecs.lookup(name.strip())
    except LookupError:
        return None
    if not getattr(info, "_is_text_encoding", False):
        return None
    return info.name


def decode_html_bytes(raw, declared_charset=None, truncated=False):
    """Decode HTML/XHTML bytes without breaking on a multibyte sequence cut at the window edge."""
    candidates, deferred = [], []
    if raw.startswith(b"\xef\xbb\xbf"):
        candidates.append("utf-8-sig")
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates.append("utf-16")
    declared = []
    if declared_charset:
        declared.append(declared_charset)
    xml_enc = re.search(rb"<\?xml[^>]+encoding\s*=\s*['\"]([A-Za-z0-9_-]+)['\"]", raw[:1024], re.I)
    if xml_enc:
        declared.append(xml_enc.group(1).decode("ascii", "ignore"))
    meta_enc = re.search(rb"<meta[^>]+charset\s*=\s*['\"]?([A-Za-z0-9_-]+)", raw[:4096], re.I)
    if meta_enc:
        declared.append(meta_enc.group(1).decode("ascii", "ignore"))
    preferred_declared = None
    for name in declared:
        enc = _lookup_text_encoding(name)
        if not enc:
            continue
        if enc in CATCH_ALL_ENCODINGS:
            deferred.append(enc)
        else:
            if preferred_declared is None:
                preferred_declared = enc
            candidates.append(enc)
            if enc == "euc_kr":
                candidates.append("cp949")
    candidates.extend(["utf-8", "euc_kr", "cp949"])
    candidates.extend(deferred)
    seen = set()
    for enc in candidates:
        if enc in seen:
            continue
        seen.add(enc)
        try:
            decoder = codecs.getincrementaldecoder(enc)("strict")
            text = decoder.decode(raw, final=not truncated)
            if isinstance(text, str):
                return text, enc
        except (UnicodeDecodeError, LookupError, TypeError, ValueError):
            continue
    if preferred_declared is not None:
        fb = "cp949" if preferred_declared == "euc_kr" else preferred_declared
        text = codecs.getincrementaldecoder(fb)("replace").decode(raw, final=not truncated)
        return text, f"{fb}-replace"
    utf8_text = codecs.getincrementaldecoder("utf-8")("replace").decode(raw, final=not truncated)
    cp949_text = codecs.getincrementaldecoder("cp949")("replace").decode(raw, final=not truncated)
    if cp949_text.count("\ufffd") < utf8_text.count("\ufffd"):
        return cp949_text, "cp949-replace"
    return utf8_text, "utf-8-replace"


def _skip_pdf_ws_comments(data, pos, end=None):
    limit = len(data) if end is None else end
    while pos < limit:
        b = data[pos]
        if b in PDF_WS:
            pos += 1
        elif b == 0x25:  # '%' comment to EOL
            while pos < limit and data[pos] not in (0x0A, 0x0D):
                pos += 1
        else:
            break
    return pos


def _scan_pdf_string(data, pos, limit):
    # Starts at '('
    depth, pos = 1, pos + 1
    while pos < limit and depth > 0:
        b = data[pos]
        if b == 0x5C:  # '\\'
            pos += 2
            continue
        if b == 0x28:  # '('
            depth += 1
        elif b == 0x29:  # ')'
            depth -= 1
        pos += 1
    return pos if depth == 0 else None


def _scan_pdf_dict(data, pos, max_len=PDF_MAX_DICT_BYTES):
    if data[pos:pos + 2] != b"<<":
        return None
    limit = min(len(data), pos + max_len)
    start, depth, i = pos, 1, pos + 2
    while i < limit and depth > 0:
        b = data[i]
        if b == 0x25:  # '%'
            while i < limit and data[i] not in (0x0A, 0x0D):
                i += 1
        elif b == 0x28:  # '('
            i = _scan_pdf_string(data, i, limit)
            if i is None:
                return None
        elif b == 0x3C:  # '<'
            if i + 1 < limit and data[i + 1] == 0x3C:
                depth += 1
                i += 2
            else:
                i += 1
                while i < limit and data[i] != 0x3E:
                    i += 1
                if i >= limit:
                    return None
                i += 1
        elif b == 0x3E and i + 1 < limit and data[i + 1] == 0x3E:
            depth -= 1
            i += 2
        else:
            i += 1
    return (start, i) if depth == 0 else None


def _scan_pdf_array(data, pos, limit):
    # Starts at '['
    depth, i = 1, pos + 1
    while i < limit and depth > 0:
        b = data[i]
        if b == 0x25:
            while i < limit and data[i] not in (0x0A, 0x0D):
                i += 1
        elif b == 0x28:
            i = _scan_pdf_string(data, i, limit)
            if i is None:
                return None
        elif b == 0x3C:
            if i + 1 < limit and data[i + 1] == 0x3C:
                i += 2
            else:
                i += 1
                while i < limit and data[i] != 0x3E:
                    i += 1
                if i >= limit:
                    return None
                i += 1
        elif b == 0x5B:  # '['
            depth += 1
            i += 1
        elif b == 0x5D:  # ']'
            depth -= 1
            i += 1
        else:
            i += 1
    return i if depth == 0 else None


def _read_pdf_token(data, pos, limit):
    start = pos
    while pos < limit and data[pos] not in PDF_WS_OR_DELIM:
        pos += 1
    return data[start:pos], pos


def _decode_pdf_name(raw_tok):
    """Decode PDF 1.2+ #XX hexadecimal escapes in a name token (without leading '/')."""
    if b"#" not in raw_tok:
        return b"/" + raw_tok
    out = bytearray(b"/")
    i = 0
    n = len(raw_tok)
    while i < n:
        b = raw_tok[i]
        if (b == 0x23 and i + 2 < n
                and raw_tok[i + 1] in PDF_HEX_DIGITS
                and raw_tok[i + 2] in PDF_HEX_DIGITS):
            val = int(raw_tok[i + 1:i + 3], 16)
            if val != 0:
                out.append(val)
                i += 3
                continue
        out.append(b)
        i += 1
    return bytes(out)


def _read_pdf_value(data, pos, limit):
    pos = _skip_pdf_ws_comments(data, pos, limit)
    if pos >= limit:
        return None, pos
    b = data[pos]
    if data[pos:pos + 2] == b"<<":
        span = _scan_pdf_dict(data, pos, min(limit - pos, PDF_MAX_DICT_BYTES))
        if span is None:
            return None, pos
        return (b"dict", data[span[0]:span[1]]), span[1]
    if b == 0x5B:  # '['
        end = _scan_pdf_array(data, pos, min(limit, pos + PDF_MAX_DICT_BYTES))
        if end is None:
            return None, pos
        return (b"array", data[pos:end]), end
    if b == 0x28:  # '('
        end = _scan_pdf_string(data, pos, min(limit, pos + PDF_MAX_DICT_BYTES))
        if end is None:
            return None, pos
        return (b"string", data[pos:end]), end
    if b == 0x3C:  # '<' hex string
        end = data.find(b">", pos + 1, min(limit, pos + PDF_MAX_DICT_BYTES))
        if end < 0:
            return None, pos
        return (b"hex", data[pos:end + 1]), end + 1
    if b == 0x2F:  # '/' name (empty '/' is valid in PDF 1.2+)
        tok, end = _read_pdf_token(data, pos + 1, limit)
        return (b"name", _decode_pdf_name(tok)), end
    tok, end = _read_pdf_token(data, pos, limit)
    if not tok:
        return None, pos
    if tok.isdigit():
        p2 = _skip_pdf_ws_comments(data, end, limit)
        tok2, end2 = _read_pdf_token(data, p2, limit)
        if tok2.isdigit():
            p3 = _skip_pdf_ws_comments(data, end2, limit)
            tok3, end3 = _read_pdf_token(data, p3, limit)
            if tok3 == b"R":
                return (b"ref", (int(tok), int(tok2))), end3
        return (b"int", int(tok)), end
    if len(tok) > 1 and tok[0] in (0x2B, 0x2D) and tok[1:].isdigit():
        return (b"int", int(tok)), end
    return (b"token", tok), end


def _parse_pdf_dict(dict_bytes):
    """Parse top-level /Key Value pairs from a << ... >> dictionary."""
    if len(dict_bytes) < 4 or not dict_bytes.startswith(b"<<") or not dict_bytes.endswith(b">>"):
        return None
    inner_end = len(dict_bytes) - 2
    pos = 2
    entries = {}
    while True:
        pos = _skip_pdf_ws_comments(dict_bytes, pos, inner_end)
        if pos >= inner_end:
            return entries
        if dict_bytes[pos] != 0x2F:
            return None
        key_tok, pos = _read_pdf_token(dict_bytes, pos + 1, inner_end)
        val, pos = _read_pdf_value(dict_bytes, pos, inner_end)
        if val is None:
            return None
        entries[_decode_pdf_name(key_tok)] = val


def _parse_pdf_int_array(array_bytes):
    if not array_bytes.startswith(b"[") or not array_bytes.endswith(b"]"):
        return None
    inner_end = len(array_bytes) - 1
    pos = 1
    vals = []
    while True:
        pos = _skip_pdf_ws_comments(array_bytes, pos, inner_end)
        if pos >= inner_end:
            return vals
        tok, pos = _read_pdf_token(array_bytes, pos, inner_end)
        if not tok or not tok.isdigit():
            return None
        vals.append(int(tok))


def _parse_pdf_ref_array(array_bytes):
    if not array_bytes.startswith(b"[") or not array_bytes.endswith(b"]"):
        return None
    inner_end = len(array_bytes) - 1
    pos = 1
    refs = []
    while True:
        pos = _skip_pdf_ws_comments(array_bytes, pos, inner_end)
        if pos >= inner_end:
            return refs
        val, pos = _read_pdf_value(array_bytes, pos, inner_end)
        if val is None or val[0] != b"ref":
            return None
        refs.append(val[1])


def _undo_tiff_predictor2(raw, columns, colors=1):
    row_bytes = columns * colors
    if row_bytes <= 0 or len(raw) % row_bytes != 0:
        return None
    out = bytearray()
    for row_start in range(0, len(raw), row_bytes):
        src = raw[row_start:row_start + row_bytes]
        cur = bytearray(src)
        for i in range(colors, row_bytes):
            cur[i] = (cur[i] + cur[i - colors]) & 0xFF
        out.extend(cur)
    return bytes(out)


def _undo_png_predictor(raw, columns, colors=1, bpc=8):
    bpp = max(1, (colors * bpc + 7) // 8)
    row_bytes = (columns * colors * bpc + 7) // 8
    stride = row_bytes + 1
    if row_bytes <= 0 or len(raw) % stride != 0:
        return None
    if not raw:
        return b""
    out = bytearray()
    prev = bytes(row_bytes)
    for row_start in range(0, len(raw), stride):
        filt = raw[row_start]
        src = raw[row_start + 1:row_start + stride]
        cur = bytearray(row_bytes)
        if filt == 0:
            cur[:] = src
        elif filt == 1:
            for i in range(row_bytes):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + left) & 0xFF
        elif filt == 2:
            for i in range(row_bytes):
                cur[i] = (src[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(row_bytes):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(row_bytes):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[i] = (src[i] + pr) & 0xFF
        else:
            return None
        out.extend(cur)
        prev = bytes(cur)
    return bytes(out)


def _lookup_xref_sections(sections, obj_num):
    for section in sections:
        kind = section[0]
        if kind == "table20":
            _, first, count, start, body = section
            if first <= obj_num < first + count:
                entry = body[start + (obj_num - first) * 20:start + (obj_num - first + 1) * 20]
                if entry[17:18] == b"n":
                    return 1, int(entry[:10]), int(entry[11:16])
                return 0, 0, 0
        elif kind == "table_map":
            _, mapping = section
            if obj_num in mapping:
                return mapping[obj_num]
        elif kind == "stream":
            _, index_pairs, widths, decoded = section
            w1, w2, w3 = widths
            entry_width = w1 + w2 + w3
            cursor = 0
            for first, count in index_pairs:
                if first <= obj_num < first + count:
                    pos = (cursor + (obj_num - first)) * entry_width
                    chunk = decoded[pos:pos + entry_width]
                    etype = int.from_bytes(chunk[:w1], "big") if w1 else 1
                    f2 = int.from_bytes(chunk[w1:w1 + w2], "big") if w2 else 0
                    f3 = int.from_bytes(chunk[w1 + w2:], "big") if w3 else 0
                    return etype, f2, f3
                cursor += count
    return None


def _read_indirect_object(body, offset, expected_num, expected_gen):
    if not (9 <= offset < len(body)):
        return None
    pos = _skip_pdf_ws_comments(body, offset, min(len(body), offset + 32))
    m = PDF_OBJ_HEADER.match(body, pos, min(len(body), pos + 64))
    if not m or int(m.group(1)) != expected_num or int(m.group(2)) != expected_gen:
        return None
    dict_pos = _skip_pdf_ws_comments(body, m.end())
    span = _scan_pdf_dict(body, dict_pos)
    if span is None:
        return None
    parsed = _parse_pdf_dict(body[span[0]:span[1]])
    if parsed is None:
        return None
    after = _skip_pdf_ws_comments(body, span[1])
    return parsed, after


def _has_pdf_keyword(body, pos, kw):
    end = pos + len(kw)
    return body[pos:end] == kw and (end >= len(body) or body[end] in PDF_WS_OR_DELIM)


def _decode_pdf_ascii_hex(data, max_bytes):
    end = data.find(b">")
    if end >= 0:
        data = data[:end]
    cleaned = bytes(b for b in data if b not in PDF_WS)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    if len(cleaned) // 2 > max_bytes:
        return None
    try:
        return bytes.fromhex(cleaned.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return None


def _decode_pdf_ascii85(data, max_bytes):
    end = data.find(b"~>")
    if end >= 0:
        data = data[:end]
    cleaned = bytes(b for b in data if b not in PDF_WS)
    z_count = cleaned.count(0x7A)
    other = len(cleaned) - z_count
    est = z_count * 4 + (other // 5) * 4 + max(0, (other % 5) - 1)
    if est > max_bytes:
        return None
    try:
        out = base64.a85decode(cleaned, adobe=False)
    except ValueError:
        return None
    return out if len(out) <= max_bytes else None


def _decode_pdf_run_length(data, max_bytes):
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        length = data[i]
        i += 1
        if length == 128:
            break
        if length < 128:
            count = length + 1
            if i + count > n or len(out) + count > max_bytes:
                return None
            out.extend(data[i:i + count])
            i += count
        else:
            count = 257 - length
            if i >= n or len(out) + count > max_bytes:
                return None
            out.extend(bytes([data[i]]) * count)
            i += 1
    return bytes(out)


def _decode_pdf_lzw(data, max_bytes, early_change=1):
    if early_change not in (0, 1):
        return None
    bit_buf = 0
    bit_count = 0
    pos = 0
    n = len(data)
    code_size = 9
    table = [bytes([i]) for i in range(256)] + [b"", b""]
    out = bytearray()
    prev = None
    while True:
        while bit_count < code_size:
            if pos >= n:
                return bytes(out)
            bit_buf = (bit_buf << 8) | data[pos]
            bit_count += 8
            pos += 1
        bit_count -= code_size
        code = (bit_buf >> bit_count) & ((1 << code_size) - 1)
        bit_buf &= (1 << bit_count) - 1
        if code == 256:
            del table[258:]  # Keep the fixed literal and control codes.
            code_size = 9
            prev = None
            continue
        if code == 257:
            break
        if code < len(table):
            entry = table[code]
        elif code == len(table) and prev is not None:
            entry = prev + prev[:1]
        else:
            return None
        if len(out) + len(entry) > max_bytes:
            return None
        out.extend(entry)
        if prev is not None:
            if len(table) < 4096:
                table.append(prev + entry[:1])
            next_len = len(table) + early_change
            if next_len == 512 and code_size == 9:
                code_size = 10
            elif next_len == 1024 and code_size == 10:
                code_size = 11
            elif next_len == 2048 and code_size == 11:
                code_size = 12
        prev = entry
    return bytes(out)


def _extract_predictor_parms(parms_dict):
    predictor, columns, colors, bpc, early_change = 1, 1, 1, 8, 1
    if parms_dict:
        for key, target in (
            (b"/Predictor", "predictor"),
            (b"/Columns", "columns"),
            (b"/Colors", "colors"),
            (b"/BitsPerComponent", "bpc"),
            (b"/EarlyChange", "early_change"),
        ):
            val = parms_dict.get(key)
            if val is None:
                continue
            if val[0] != b"int":
                return None
            if target == "predictor":
                predictor = val[1]
            elif target == "columns":
                columns = val[1]
            elif target == "colors":
                colors = val[1]
            elif target == "bpc":
                bpc = val[1]
            else:
                early_change = val[1]
    if columns < 1 or colors < 1 or bpc not in (1, 2, 4, 8, 16) or early_change not in (0, 1):
        return None
    if predictor not in (1, 2, 10, 11, 12, 13, 14, 15):
        return None
    if predictor == 2 and bpc != 8:
        return None
    return predictor, columns, colors, bpc, early_change


def _apply_pdf_predictor(raw, predictor, columns, colors, bpc):
    if predictor == 1:
        return raw
    if predictor == 2:
        return _undo_tiff_predictor2(raw, columns, colors)
    if predictor in range(10, 16):
        return _undo_png_predictor(raw, columns, colors, bpc)
    return None


def _parse_pdf_filters_and_parms(entries, *, body=None, sections=None, objstm_cache=None, resolving=None):
    filt_val = entries.get(b"/Filter")
    if filt_val is None or filt_val == (b"token", b"null"):
        return []
    filters = []
    if filt_val[0] == b"name":
        filters = [filt_val[1]]
    elif filt_val[0] == b"array":
        inner = filt_val[1][1:-1]
        p = 0
        while True:
            p = _skip_pdf_ws_comments(inner, p)
            if p >= len(inner):
                break
            if len(filters) >= PDF_MAX_STREAM_FILTERS:
                return None
            val, p = _read_pdf_value(inner, p, len(inner))
            if val is None or val[0] != b"name":
                return None
            filters.append(val[1])
    else:
        return None
    if any(f not in PDF_KNOWN_STREAM_FILTERS for f in filters):
        return None
    parms_list = [None] * len(filters)
    parms_val = entries.get(b"/DecodeParms")
    if parms_val is not None and parms_val != (b"token", b"null"):
        if parms_val[0] == b"dict":
            if len(filters) != 1:
                return None
            d = _parse_pdf_dict(parms_val[1])
            if d is None:
                return None
            parms_list[0] = d
        elif parms_val[0] == b"ref" and body is not None and sections is not None:
            if len(filters) != 1:
                return None
            d = _resolve_pdf_dict_or_none(body, sections, parms_val[1][0], parms_val[1][1], objstm_cache, resolving)
            if d is None:
                return None
            parms_list[0] = d
        elif parms_val[0] == b"array":
            inner = parms_val[1][1:-1]
            p = 0
            parsed_parms = []
            while True:
                p = _skip_pdf_ws_comments(inner, p)
                if p >= len(inner):
                    break
                if len(parsed_parms) >= len(filters):
                    return None
                val, p = _read_pdf_value(inner, p, len(inner))
                if val is None:
                    return None
                if val == (b"token", b"null"):
                    parsed_parms.append(None)
                elif val[0] == b"dict":
                    d = _parse_pdf_dict(val[1])
                    if d is None:
                        return None
                    parsed_parms.append(d)
                elif val[0] == b"ref" and body is not None and sections is not None:
                    d = _resolve_pdf_dict_or_none(body, sections, val[1][0], val[1][1], objstm_cache, resolving)
                    if d is None:
                        return None
                    parsed_parms.append(d)
                else:
                    return None
            if len(parsed_parms) != len(filters):
                return None
            parms_list = parsed_parms
        else:
            return None
    return list(zip(filters, parms_list))


def _decode_pdf_stream(entries, stream_data, max_bytes, *, body=None, sections=None, objstm_cache=None, resolving=None):
    chain = _parse_pdf_filters_and_parms(
        entries, body=body, sections=sections, objstm_cache=objstm_cache, resolving=resolving,
    )
    if chain is None:
        return None
    if not chain:
        return stream_data if len(stream_data) <= max_bytes else None
    data = stream_data
    last_idx = len(chain) - 1
    for idx, (flt, parms_dict) in enumerate(chain):
        stage_cap = max_bytes if idx == last_idx else max(max_bytes, PDF_MAX_XREF_BYTES)
        if flt in (b"/FlateDecode", b"/LZWDecode"):
            pp = _extract_predictor_parms(parms_dict)
            if pp is None:
                return None
            predictor, columns, colors, bpc, early_change = pp
            if predictor in range(10, 16):
                row_bytes = (columns * colors * bpc + 7) // 8
                if not 0 < row_bytes <= stage_cap:
                    return None
                raw_cap = (stage_cap // row_bytes) * (row_bytes + 1)
            else:
                if predictor == 2 and columns * colors > stage_cap:
                    return None
                raw_cap = stage_cap
            if flt == b"/FlateDecode":
                try:
                    decompressor = zlib.decompressobj()
                    raw = decompressor.decompress(data, raw_cap + 1)
                    if decompressor.unconsumed_tail:
                        return None
                    raw += decompressor.flush()
                    if not decompressor.eof or len(raw) > raw_cap:
                        return None
                except zlib.error:
                    return None
            else:
                raw = _decode_pdf_lzw(data, raw_cap, early_change)
                if raw is None:
                    return None
            data = _apply_pdf_predictor(raw, predictor, columns, colors, bpc)
            if data is None or len(data) > stage_cap:
                return None
        elif flt == b"/ASCIIHexDecode":
            data = _decode_pdf_ascii_hex(data, stage_cap)
            if data is None:
                return None
        elif flt == b"/ASCII85Decode":
            data = _decode_pdf_ascii85(data, stage_cap)
            if data is None:
                return None
        elif flt == b"/RunLengthDecode":
            data = _decode_pdf_run_length(data, stage_cap)
            if data is None:
                return None
        else:
            return None
    return data


def _check_stream_and_endobj(body, dict_entries, after_dict, *, sections=None, objstm_cache=None, resolving=None):
    if not body[after_dict:after_dict + 6] == b"stream":
        return None
    stream_start = after_dict + 6
    if body[stream_start:stream_start + 2] == b"\r\n":
        stream_start += 2
    elif body[stream_start:stream_start + 1] in (b"\n", b"\r"):
        stream_start += 1
    else:
        return None
    length_val = dict_entries.get(b"/Length")
    if length_val is None:
        return None
    length = None
    if length_val[0] == b"int":
        length = length_val[1]
    elif length_val[0] == b"ref" and sections is not None:
        length = _resolve_pdf_int_object(
            body, sections, length_val[1][0], length_val[1][1], objstm_cache, resolving,
        )
        if length is None:
            return None
    if length is not None:
        if length < 0 or stream_start + length > len(body):
            return None
        stream_data = body[stream_start:stream_start + length]
        end_pos = stream_start + length
        while end_pos < len(body) and body[end_pos] in PDF_WS:
            end_pos += 1
        if not _has_pdf_keyword(body, end_pos, b"endstream"):
            return None
        endobj_pos = _skip_pdf_ws_comments(body, end_pos + 9)
        if not _has_pdf_keyword(body, endobj_pos, b"endobj"):
            return None
        return stream_data
    if length_val[0] == b"ref":
        end_pos = body.find(b"endstream", stream_start)
        if end_pos < 0 or not _has_pdf_keyword(body, end_pos, b"endstream"):
            return None
        endobj_pos = _skip_pdf_ws_comments(body, end_pos + 9)
        if not _has_pdf_keyword(body, endobj_pos, b"endobj"):
            return None
        stream_data = body[stream_start:end_pos]
        if stream_data.endswith(b"\r\n"):
            stream_data = stream_data[:-2]
        elif stream_data.endswith((b"\n", b"\r")):
            stream_data = stream_data[:-1]
        return stream_data
    return None


def _parse_xref_stream_section(body, offset):
    pos = _skip_pdf_ws_comments(body, offset, min(len(body), offset + 32))
    m = PDF_OBJ_HEADER.match(body, pos, min(len(body), pos + 64))
    if not m:
        return None
    dict_pos = _skip_pdf_ws_comments(body, m.end())
    span = _scan_pdf_dict(body, dict_pos)
    if span is None:
        return None
    entries = _parse_pdf_dict(body[span[0]:span[1]])
    if not entries or entries.get(b"/Type") != (b"name", b"/XRef"):
        return None
    size_val = entries.get(b"/Size")
    w_val = entries.get(b"/W")
    if not size_val or size_val[0] != b"int" or size_val[1] < 1:
        return None
    if not w_val or w_val[0] != b"array":
        return None
    widths = _parse_pdf_int_array(w_val[1])
    if not widths or len(widths) != 3 or sum(widths) <= 0 or any(w > 8 for w in widths):
        return None
    index_val = entries.get(b"/Index")
    if index_val is None:
        index_nums = [0, size_val[1]]
    elif index_val[0] == b"array":
        index_nums = _parse_pdf_int_array(index_val[1])
        if not index_nums or len(index_nums) % 2 != 0:
            return None
    else:
        return None
    index_pairs = [(index_nums[i], index_nums[i + 1]) for i in range(0, len(index_nums), 2)]
    total_entries = sum(count for _, count in index_pairs)
    entry_width = sum(widths)
    expected_decoded = total_entries * entry_width
    if expected_decoded > PDF_MAX_XREF_BYTES:
        return None
    after = _skip_pdf_ws_comments(body, span[1])
    stream_data = _check_stream_and_endobj(body, entries, after)
    if stream_data is None:
        return None
    decoded = _decode_pdf_stream(entries, stream_data, expected_decoded)
    if decoded is None or len(decoded) != expected_decoded:
        return None
    return entries, ("stream", index_pairs, tuple(widths), decoded)


def _parse_xref_table_section(body, offset):
    pos = _skip_pdf_ws_comments(body, offset, min(len(body), offset + 32))
    if body[pos:pos + 4] != b"xref" or (pos + 4 < len(body) and body[pos + 4] not in PDF_WS):
        return None
    pos = _skip_pdf_ws_comments(body, pos + 4)
    subsections = []
    seen_subsection = False
    while pos < len(body):
        if body[pos:pos + 7] == b"trailer" and (pos + 7 >= len(body) or body[pos + 7] in PDF_WS_OR_DELIM):
            break
        m = PDF_XREF_SUBSECTION.match(body, pos, min(len(body), pos + 64))
        if not m:
            return None
        seen_subsection = True
        first, count = int(m.group(1)), int(m.group(2))
        if count > 10_000_000:
            return None
        pos = m.end()
        if count > 0:
            block_end = pos + 20 * count
            if block_end <= len(body) and PDF_XREF_20_BLOCK.fullmatch(body, pos, block_end):
                subsections.append(("table20", first, count, pos, body))
                pos = block_end
            else:
                mapping = {}
                for i in range(count):
                    em = PDF_XREF_ENTRY.match(body, pos, min(len(body), pos + 32))
                    if not em:
                        return None
                    if em.group(3) == b"n":
                        mapping[first + i] = (1, int(em.group(1)), int(em.group(2)))
                    else:
                        mapping[first + i] = (0, 0, 0)
                    pos = em.end()
                subsections.append(("table_map", mapping))
        pos = _skip_pdf_ws_comments(body, pos)
    if not seen_subsection or body[pos:pos + 7] != b"trailer":
        return None
    dict_pos = _skip_pdf_ws_comments(body, pos + 7)
    span = _scan_pdf_dict(body, dict_pos)
    if span is None:
        return None
    trailer = _parse_pdf_dict(body[span[0]:span[1]])
    if not trailer:
        return None
    size_val = trailer.get(b"/Size")
    if not size_val or size_val[0] != b"int" or size_val[1] < 1:
        return None
    return trailer, subsections


def _decode_pdf_objstm(body, sections, ostm_num, objstm_cache, resolving):
    """Decode and parse a PDF 1.5+ /ObjStm into (decoded_bytes, first_offset, [(obj_num, rel_offset), ...])."""
    if ostm_num in objstm_cache:
        return objstm_cache[ostm_num]
    if ostm_num in resolving:
        return None
    resolving.add(ostm_num)
    try:
        loc = _lookup_xref_sections(sections, ostm_num)
        if not loc or loc[0] != 1 or loc[2] != 0:
            objstm_cache[ostm_num] = None
            return None
        res = _read_indirect_object(body, loc[1], ostm_num, 0)
        if res is None:
            objstm_cache[ostm_num] = None
            return None
        entries, after = res
        if entries.get(b"/Type") != (b"name", b"/ObjStm"):
            objstm_cache[ostm_num] = None
            return None
        n_val = entries.get(b"/N")
        if n_val and n_val[0] == b"int":
            n = n_val[1]
        elif n_val and n_val[0] == b"ref":
            n = _resolve_pdf_int_object(body, sections, n_val[1][0], n_val[1][1], objstm_cache, resolving)
        else:
            n = None
        first_val = entries.get(b"/First")
        if first_val and first_val[0] == b"int":
            first = first_val[1]
        elif first_val and first_val[0] == b"ref":
            first = _resolve_pdf_int_object(body, sections, first_val[1][0], first_val[1][1], objstm_cache, resolving)
        else:
            first = None
        if n is None or n < 1 or first is None or first < 0 or n > first:
            objstm_cache[ostm_num] = None
            return None
        stream_data = _check_stream_and_endobj(
            body, entries, after, sections=sections, objstm_cache=objstm_cache, resolving=resolving,
        )
        if not stream_data:
            objstm_cache[ostm_num] = None
            return None
        decoded = _decode_pdf_stream(
            entries, stream_data, PDF_MAX_OBJSTM_BYTES,
            body=body, sections=sections, objstm_cache=objstm_cache, resolving=resolving,
        )
        if decoded is None or first > len(decoded):
            objstm_cache[ostm_num] = None
            return None
        pos = 0
        pairs = []
        prev_off = -1
        for _ in range(n):
            pos = _skip_pdf_ws_comments(decoded, pos, first)
            tok1, pos = _read_pdf_token(decoded, pos, first)
            if not tok1 or not tok1.isdigit():
                objstm_cache[ostm_num] = None
                return None
            pos = _skip_pdf_ws_comments(decoded, pos, first)
            tok2, pos = _read_pdf_token(decoded, pos, first)
            if not tok2 or not tok2.isdigit():
                objstm_cache[ostm_num] = None
                return None
            obj_num, rel_off = int(tok1), int(tok2)
            if obj_num < 1 or rel_off <= prev_off or first + rel_off >= len(decoded):
                objstm_cache[ostm_num] = None
                return None
            pairs.append((obj_num, rel_off))
            prev_off = rel_off
        if _skip_pdf_ws_comments(decoded, pos, first) != first:
            objstm_cache[ostm_num] = None
            return None
        parsed = (decoded, first, pairs)
        objstm_cache[ostm_num] = parsed
        return parsed
    finally:
        resolving.discard(ostm_num)


def _resolve_pdf_object(body, sections, obj_num, obj_gen, objstm_cache, resolving):
    """Resolve an indirect PDF object (uncompressed type 1 or compressed type 2 in /ObjStm)."""
    loc = _lookup_xref_sections(sections, obj_num)
    if loc is None:
        return None
    if loc[0] == 2:
        if obj_gen != 0:
            return None
        ostm = _decode_pdf_objstm(body, sections, loc[1], objstm_cache, resolving)
        if ostm is None:
            return None
        decoded, first, pairs = ostm
        idx = loc[2]
        if not (0 <= idx < len(pairs)):
            return None
        pair_num, rel_off = pairs[idx]
        if pair_num != obj_num:
            return None
        obj_start = first + rel_off
        obj_limit = first + pairs[idx + 1][1] if idx + 1 < len(pairs) else len(decoded)
        if not (obj_start < obj_limit <= len(decoded)):
            return None
        val, end = _read_pdf_value(decoded, obj_start, obj_limit)
        if val is None or _skip_pdf_ws_comments(decoded, end, obj_limit) != obj_limit:
            return None
        return val
    if loc[0] == 1:
        if loc[2] != obj_gen:
            return None
        offset = loc[1]
        if not (9 <= offset < len(body)):
            return None
        pos = _skip_pdf_ws_comments(body, offset, min(len(body), offset + 32))
        m = PDF_OBJ_HEADER.match(body, pos, min(len(body), pos + 64))
        if not m or int(m.group(1)) != obj_num or int(m.group(2)) != obj_gen:
            return None
        val, end = _read_pdf_value(body, m.end(), len(body))
        if val is None:
            return None
        after = _skip_pdf_ws_comments(body, end)
        if not _has_pdf_keyword(body, after, b"endobj"):
            return None
        return val
    return None


def _resolve_pdf_dict_or_none(body, sections, obj_num, obj_gen, objstm_cache, resolving):
    val = _resolve_pdf_object(body, sections, obj_num, obj_gen, objstm_cache, resolving)
    if val is None or val[0] != b"dict":
        return None
    return _parse_pdf_dict(val[1])


def _resolve_pdf_int_object(body, sections, obj_num, obj_gen, objstm_cache, resolving):
    val = _resolve_pdf_object(body, sections, obj_num, obj_gen, objstm_cache, resolving)
    if val is None or val[0] != b"int":
        return None
    return val[1]


def _resolve_pdf_kids(body, sections, node_dict, objstm_cache, resolving):
    kids_val = node_dict.get(b"/Kids")
    if kids_val is None:
        return None
    if kids_val[0] == b"array":
        kids_bytes = kids_val[1]
    elif kids_val[0] == b"ref":
        resolved = _resolve_pdf_object(body, sections, kids_val[1][0], kids_val[1][1], objstm_cache, resolving)
        if resolved is None or resolved[0] != b"array":
            return None
        kids_bytes = resolved[1]
    else:
        return None
    return _parse_pdf_ref_array(kids_bytes)


def _validate_pdf(body):
    """Verify PDF header, EOF/startxref, cross-reference table or stream, and Catalog/Pages structure."""
    if not PDF_HEADER.match(body, 0, min(len(body), 32)):
        raise FetchRejected("wrong_signature: expected PDF")
    tail_start = max(0, len(body) - 1024)
    eof_m = PDF_EOF.search(body, tail_start)
    if not eof_m:
        raise FetchRejected("wrong_signature: invalid PDF trailer or EOF")
    startxref_pos = eof_m.start()
    offset = int(eof_m.group(1))
    if not (9 <= offset < startxref_pos):
        raise FetchRejected("wrong_signature: invalid PDF startxref offset")
    sections = []
    root_ref = None
    visited = set()
    queue = [offset]
    while queue:
        if len(visited) >= PDF_MAX_XREF_HOPS:
            raise FetchRejected("wrong_signature: PDF cross-reference chain too deep")
        cur = queue.pop(0)
        if cur in visited:
            continue
        if not (9 <= cur < len(body)):
            raise FetchRejected("wrong_signature: invalid PDF cross-reference offset")
        visited.add(cur)
        parsed_table = _parse_xref_table_section(body, cur)
        if parsed_table is not None:
            trailer, sub_sections = parsed_table
            sections.extend(sub_sections)
        else:
            parsed_stream = _parse_xref_stream_section(body, cur)
            if parsed_stream is None:
                raise FetchRejected("wrong_signature: invalid PDF cross-reference section")
            trailer, stream_section = parsed_stream
            sections.append(stream_section)
        if root_ref is None and (rv := trailer.get(b"/Root")) and rv[0] == b"ref":
            root_ref = rv[1]
        if (xstm := trailer.get(b"/XRefStm")) is not None:
            if xstm[0] != b"int":
                raise FetchRejected("wrong_signature: invalid PDF /XRefStm offset")
            queue.append(xstm[1])
        if (prev := trailer.get(b"/Prev")) is not None:
            if prev[0] != b"int":
                raise FetchRejected("wrong_signature: invalid PDF /Prev offset")
            queue.append(prev[1])
    if root_ref is None:
        raise FetchRejected("wrong_signature: PDF trailer missing /Root")
    objstm_cache = {}
    resolving = set()
    root_num, root_gen = root_ref
    root_dict = _resolve_pdf_dict_or_none(body, sections, root_num, root_gen, objstm_cache, resolving)
    if root_dict is None:
        raise FetchRejected("wrong_signature: invalid PDF /Root catalog object")
    if (rtype := root_dict.get(b"/Type")) is not None and rtype != (b"name", b"/Catalog"):
        raise FetchRejected("wrong_signature: PDF /Root is not a Catalog")
    pages_val = root_dict.get(b"/Pages")
    if not pages_val or pages_val[0] != b"ref":
        raise FetchRejected("wrong_signature: PDF Catalog missing /Pages")
    pages_num, pages_gen = pages_val[1]
    pages_dict = _resolve_pdf_dict_or_none(body, sections, pages_num, pages_gen, objstm_cache, resolving)
    if pages_dict is None:
        raise FetchRejected("wrong_signature: invalid PDF /Pages object")
    if (ptype := pages_dict.get(b"/Type")) is not None and ptype != (b"name", b"/Pages"):
        raise FetchRejected("wrong_signature: PDF /Pages object has invalid /Type")
    if b"/Kids" not in pages_dict or b"/Count" not in pages_dict:
        raise FetchRejected("wrong_signature: PDF /Pages missing /Kids or /Count")
    count_val = pages_dict[b"/Count"]
    if count_val[0] == b"int":
        page_count = count_val[1]
    elif count_val[0] == b"ref":
        page_count = _resolve_pdf_int_object(
            body, sections, count_val[1][0], count_val[1][1], objstm_cache, resolving,
        )
        if page_count is None:
            raise FetchRejected("wrong_signature: invalid PDF /Pages /Count")
    else:
        raise FetchRejected("wrong_signature: invalid PDF /Pages /Count")
    if page_count < 1:
        raise FetchRejected("wrong_signature: PDF has no pages")
    root_kids = _resolve_pdf_kids(body, sections, pages_dict, objstm_cache, resolving)
    if not root_kids:
        raise FetchRejected("wrong_signature: PDF /Pages has invalid or empty /Kids")
    seen_nodes = {(pages_num, pages_gen)}
    stack = list(reversed(root_kids))
    found_page = False
    steps = 0
    while stack and steps < PDF_MAX_PAGE_TREE_HOPS:
        kid_ref = stack.pop()
        if kid_ref in seen_nodes:
            raise FetchRejected("wrong_signature: PDF page tree cycle")
        seen_nodes.add(kid_ref)
        steps += 1
        kid_dict = _resolve_pdf_dict_or_none(body, sections, kid_ref[0], kid_ref[1], objstm_cache, resolving)
        if kid_dict is None:
            raise FetchRejected("wrong_signature: invalid PDF page tree node")
        ktype = kid_dict.get(b"/Type")
        if ktype == (b"name", b"/Page"):
            found_page = True
            break
        if ktype == (b"name", b"/Pages") or (ktype is None and b"/Kids" in kid_dict):
            sub_kids = _resolve_pdf_kids(body, sections, kid_dict, objstm_cache, resolving)
            if sub_kids is None:
                raise FetchRejected("wrong_signature: invalid intermediate PDF /Pages node")
            stack.extend(reversed(sub_kids))
        elif ktype is None and (b"/Parent" in kid_dict or b"/MediaBox" in kid_dict):
            found_page = True
            break
        else:
            raise FetchRejected("wrong_signature: invalid PDF page tree node /Type")
    if not found_page:
        raise FetchRejected("wrong_signature: PDF page tree has no reachable /Page")


OUTAGE_MARKERS = (
    "서비스 점검", "시스템 점검", "서비스 중단", "서비스 일시 중단", "서비스가 중단",
    "서비스가 일시 중단", "서비스 장애 안내", "scheduled maintenance", "under maintenance",
    "service outage", "service unavailable", "service is temporarily unavailable", "internal server error",
)


class _OutageHeadings:
    """Collect page headings outside navigation, footer and linked notices."""

    ignored_tags = {"a", "aside", "footer", "nav", "script", "style", "template"}

    def __init__(self):
        self.ignored = []
        self.heading = None
        self.headings = []

    def start(self, tag):
        if tag in self.ignored_tags:
            self.ignored.append(tag)
        elif not self.ignored and tag in {"title", "h1"}:
            self.heading = tag
            self.headings.append([])

    def end(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
        elif tag == self.heading:
            self.heading = None

    def data(self, data):
        if not self.ignored and self.heading is not None:
            self.headings[-1].append(data)

    def reports_outage(self):
        headings = (" ".join(" ".join(parts).lower().split()) for parts in self.headings)
        return any(marker in heading for heading in headings for marker in OUTAGE_MARKERS)


class _InvalidXHTML(Exception):
    pass


def _inspect_xhtml_document(body, encoding, headings):
    """Verify well-formed XHTML rooted at {http://www.w3.org/1999/xhtml}html and extract text."""
    if encoding.endswith("-replace"):
        raise FetchRejected("wrong_signature: invalid XHTML encoding")
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    root = None
    has_password = False
    hidden_depth = 0
    chrome_depth = 0
    in_title = 0
    title_parts, primary_parts, all_parts = [], [], []
    collected_chars = 0
    xhtml_prefix = f"{XHTML_NS} "

    def _local(name):
        return name[len(xhtml_prefix):] if name.startswith(xhtml_prefix) else None

    def _space():
        if collected_chars < HTML_CHECK_BYTES:
            if in_title:
                title_parts.append(" ")
                return
            all_parts.append(" ")
            if not chrome_depth:
                primary_parts.append(" ")

    def reject_entity(*_args):
        raise _InvalidXHTML("entity declarations disallowed")

    def on_start(name, attrs):
        nonlocal root, has_password, hidden_depth, chrome_depth, in_title
        if root is None:
            root = name
            if root != f"{XHTML_NS} html":
                raise _InvalidXHTML(f"unexpected root element {root!r}")
        local = _local(name)
        if collected_chars < HTML_CHECK_BYTES:
            headings.start(local)
        if hidden_depth:
            if local in {"script", "style"}:
                hidden_depth += 1
            return
        if local in {"script", "style"}:
            hidden_depth += 1
            return
        if local == "input" and (attrs.get("type") or "").strip().lower() == "password":
            has_password = True
        if local == "title":
            in_title += 1
            if collected_chars < HTML_CHECK_BYTES:
                title_parts.append(" ")
            return
        if local in HTML_CHROME_TAGS:
            _space()
            chrome_depth += 1
            return
        if local not in HTML_INLINE_TAGS:
            _space()

    def on_end(name):
        nonlocal hidden_depth, chrome_depth, in_title
        local = _local(name)
        if collected_chars < HTML_CHECK_BYTES:
            headings.end(local)
        if hidden_depth:
            if local in {"script", "style"}:
                hidden_depth -= 1
            return
        if local == "title" and in_title:
            in_title -= 1
            if collected_chars < HTML_CHECK_BYTES:
                title_parts.append(" ")
            return
        if local in HTML_CHROME_TAGS and chrome_depth:
            chrome_depth -= 1
            _space()
            return
        if local not in HTML_INLINE_TAGS:
            _space()

    def on_data(data):
        nonlocal collected_chars
        if hidden_depth or collected_chars >= HTML_CHECK_BYTES:
            return
        piece = data[:HTML_CHECK_BYTES - collected_chars]
        collected_chars += len(piece)
        headings.data(piece)
        if in_title:
            title_parts.append(piece)
            return
        all_parts.append(piece)
        if not chrome_depth:
            primary_parts.append(piece)

    def on_skipped_entity(entity_name, _is_parameter_entity):
        if entity_name in {"nbsp", "ensp", "emsp", "thinsp"}:
            _space()

    parser.EntityDeclHandler = reject_entity
    parser.StartElementHandler = on_start
    parser.EndElementHandler = on_end
    parser.CharacterDataHandler = on_data
    parser.SkippedEntityHandler = on_skipped_entity
    decoder = codecs.getincrementaldecoder(encoding)("strict")
    first_chunk = True
    try:
        for i in range(0, len(body), 64 * 1024):
            piece = decoder.decode(body[i:i + 64 * 1024], final=False)
            if first_chunk and piece:
                piece = piece.lstrip("\ufeff")
                first_chunk = False
            if piece:
                parser.Parse(piece, False)
        tail = decoder.decode(b"", final=True)
        if first_chunk and tail:
            tail = tail.lstrip("\ufeff")
        parser.Parse(tail, True)
    except (UnicodeDecodeError, expat.ExpatError, _InvalidXHTML) as e:
        raise FetchRejected("wrong_signature: expected valid XHTML document") from e
    if root != f"{XHTML_NS} html":
        raise FetchRejected("wrong_signature: expected XHTML html root element")
    return has_password, title_parts, primary_parts, all_parts


class _HtmlInspector(HTMLParser):
    """Validate HTML leading markup and separate main content from navigation/link chrome."""

    def __init__(self, headings):
        super().__init__(convert_charrefs=True)
        self.headings = headings
        self.seen_start = False
        self.seen_xml_pi = False
        self.invalid_signature = False
        self.has_password = False
        self.hidden_tag = None
        self.in_title = False
        self.tag_stack = []
        self.chrome_count = 0
        self.title_parts = []
        self.primary_parts = []
        self.all_parts = []

    def _space(self):
        if self.in_title:
            self.title_parts.append(" ")
            return
        self.all_parts.append(" ")
        if not self.chrome_count:
            self.primary_parts.append(" ")

    def _push_tag(self, tag):
        if tag in HTML_VOID_TAGS:
            return
        if tag in {"a", "button", "option"} and tag in self.tag_stack:
            self._pop_tag(tag)
        self.tag_stack.append(tag)
        if tag in HTML_CHROME_TAGS:
            self.chrome_count += 1

    def _pop_tag(self, tag):
        if tag not in self.tag_stack:
            return
        idx = len(self.tag_stack) - 1 - self.tag_stack[::-1].index(tag)
        for popped in self.tag_stack[idx:]:
            if popped in HTML_CHROME_TAGS:
                self.chrome_count -= 1
        del self.tag_stack[idx:]

    def handle_pi(self, data):
        if not self.seen_start and re.match(r"xml(?:\s|$)", data, re.I):
            self.seen_xml_pi = True

    def handle_decl(self, decl):
        if not self.seen_start and not re.match(r"doctype\s+html(?:\s|$)", decl.strip(), re.I):
            self.invalid_signature = True

    def handle_starttag(self, tag, attrs):
        self.headings.start(tag)
        if not self.seen_start:
            self.seen_start = True
            if self.seen_xml_pi:
                if tag != "html":
                    self.invalid_signature = True
            elif tag not in HTML_START_TAGS:
                self.invalid_signature = True
            for k, v in attrs:
                if k == "xmlns" and v and v.strip() != XHTML_NS:
                    self.invalid_signature = True
        elif tag in {"html", "body"}:
            for k, v in attrs:
                if k == "xmlns" and v and v.strip() != XHTML_NS:
                    self.invalid_signature = True
        if self.hidden_tag:
            return
        if tag == "input":
            for k, v in attrs:
                if k == "type" and (v or "").strip().lower() == "password":
                    self.has_password = True
        if tag in {"script", "style"}:
            self.hidden_tag = tag
            return
        if tag in {"body", "html"}:
            self.in_title = False
        if tag == "title":
            self.in_title = True
            self.title_parts.append(" ")
            return
        if tag in HTML_CHROME_TAGS:
            self._space()
            self._push_tag(tag)
            return
        self._push_tag(tag)
        if tag not in HTML_INLINE_TAGS:
            self._space()

    def handle_endtag(self, tag):
        self.headings.end(tag)
        if self.hidden_tag:
            if tag == self.hidden_tag:
                self.hidden_tag = None
            return
        if tag == "title":
            self.in_title = False
            self.title_parts.append(" ")
            return
        if tag in {"head", "body", "html"}:
            self.in_title = False
        if tag in {"body", "html"}:
            self.tag_stack.clear()
            self.chrome_count = 0
        else:
            self._pop_tag(tag)
        if tag not in HTML_INLINE_TAGS:
            self._space()

    def handle_data(self, data):
        self.headings.data(data)
        if not self.seen_start:
            if data.strip():
                self.invalid_signature = True
            return
        if self.hidden_tag:
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        self.all_parts.append(data)
        if not self.chrome_count:
            self.primary_parts.append(data)

    def handle_comment(self, data):
        if self.seen_start and not self.hidden_tag:
            self._space()


def check_recorded_notice(body):
    """Reject an exact copy of a 200 denial or outage body observed in the registry."""
    digest = sa.sha256_bytes(body)
    try:
        with SOURCE_RESPONSE_REGISTRY.open(encoding="utf-8", newline="") as f:
            rows = csv.DictReader(f)
            if not {"http_status", "sha256"}.issubset(rows.fieldnames or ()):
                raise ValueError("missing status or digest column")
            known_notice = any(row["http_status"] in RECORDED_NOTICE_STATUSES and row["sha256"] == digest
                               for row in rows)
    except (OSError, ValueError, csv.Error) as e:
        raise FetchRejected("notice_registry_unavailable: cannot read recorded source responses") from e
    if known_notice:
        raise FetchRejected("block_page: matches a recorded HTTP 200 notice")


def check_source_body(body, kind, *, content_type=None, charset=None):
    if not body:
        raise FetchRejected("empty_body: source returned no document")
    if kind == "pdf":
        _validate_pdf(body)
        return
    headings = _OutageHeadings()
    truncated = len(body) > HTML_CHECK_BYTES
    text, encoding = decode_html_bytes(body[:HTML_CHECK_BYTES], declared_charset=charset, truncated=truncated)
    if content_type == "application/xhtml+xml":
        has_password, title_parts, primary_parts, all_parts = _inspect_xhtml_document(body, encoding, headings)
    else:
        inspector = _HtmlInspector(headings)
        inspector.feed(text.lstrip("\ufeff"))
        inspector.close()
        if inspector.invalid_signature or not inspector.seen_start:
            raise FetchRejected("wrong_signature: expected HTML markup")
        has_password = inspector.has_password
        title_parts = inspector.title_parts
        primary_parts = inspector.primary_parts
        all_parts = inspector.all_parts
    check_recorded_notice(body)
    raw_lower = text.lower()
    title_text = re.sub(r"\s+", " ", "".join(title_parts)).strip().lower()
    # Check challenge markup before stripping scripts; visible text catches split tags/entities.
    challenge = any(marker in raw_lower for marker in (
        "cf-chl-", "/cdn-cgi/challenge-platform/", "g-recaptcha", "hcaptcha", "_incapsula_resource",
    )) or bool(re.fullmatch(r"just a moment[.!…\s]*|attention required!\s*\|\s*cloudflare", title_text))
    primary_text = re.sub(r"\s+", " ", "".join(primary_parts)).strip().lower()
    all_text = re.sub(r"\s+", " ", "".join(all_parts)).strip().lower()
    body_text = primary_text or all_text
    scan_texts = [t for t in (title_text, body_text) if t]
    if (GEO_BLOCK_ASSERTION.search(all_text)
            or any(GEO_BLOCK_NOTICE.search(t) or GEO_ACCESS_NOTICE.search(t) for t in scan_texts)):
        raise FetchRejected("block_page: geographic access restriction HTML")
    if headings.reports_outage():
        raise FetchRejected("block_page: service interruption HTML")
    if challenge or has_password or any(marker in t for t in scan_texts for marker in BLOCK_PAGE_MARKERS):
        raise FetchRejected("block_page: challenge, login, denial or outage HTML")


def _validate_fetch_request(url, attempts, max_bytes, expected_format):
    if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_FETCH_BYTES:
        raise ValueError("max_bytes must be between 1 and MAX_FETCH_BYTES")
    if type(attempts) is not int or attempts < 1:
        raise ValueError("attempts must be positive")
    check_recorded_robots_policy(url)
    source_origin(url)
    kind = "pdf" if expected_format in {"pdf", "text_pdf", "scanned_pdf"} else expected_format
    if kind not in SOURCE_MIMES:
        raise FetchRejected("unsupported_format: expected PDF or HTML")
    return kind


def fetch(url, attempts=3, max_bytes=MAX_FETCH_BYTES, *, expected_format="pdf"):
    """Return (admitted bytes, MIME, final URL) within one deadline per source."""
    kind = _validate_fetch_request(url, attempts, max_bytes, expected_format)
    command = [sys.executable, "-I", str(Path(__file__).resolve()), "--fetch-worker"]
    request = json.dumps([url, attempts, max_bytes, kind]).encode()
    # A socket timeout only caps individual operations. A separate process can be
    # killed and reaped even during DNS resolution or a slowly streamed response.
    # Its temporary output is one JSON line followed by the admitted document bytes.
    with tempfile.TemporaryFile() as output:
        try:
            subprocess.run(command, input=request, stdout=output, check=True, timeout=FETCH_DEADLINE_SECONDS)
        except subprocess.TimeoutExpired as e:
            raise FetchRejected(f"deadline_exceeded: source fetch exceeded {FETCH_DEADLINE_SECONDS:g}s") from e
        output.seek(0)
        result = json.loads(output.readline())
        if "error" not in result:
            return output.read(), result["content_type"], result["final_url"]
    if result["error"] == "HTTPError":
        raise urllib.error.HTTPError(result["final_url"], result["code"], result["detail"], {}, None)
    error_type = {"FetchTooLarge": FetchTooLarge, "RobotsDisallowed": RobotsDisallowed}.get(result["error"], FetchRejected)
    error = error_type(result["detail"])
    if result.get("final_url"):
        error.final_url = result["final_url"]
    raise error


def _fetch_worker(input_stream, output_stream):
    url, attempts, max_bytes, kind = json.load(input_stream)
    body = b""
    try:
        body, ctype, final_url = _fetch_https(url, attempts, max_bytes, expected_format=kind)
        result = {"content_type": ctype, "final_url": final_url}
    except urllib.error.HTTPError as e:
        result = {"error": "HTTPError", "detail": e.reason, "code": e.code, "final_url": e.geturl()}
    except (FetchRejected, FetchTooLarge, RobotsDisallowed) as e:
        result = {"error": type(e).__name__, "detail": str(e), "final_url": getattr(e, "final_url", None)}
    except Exception as e:
        result = {"error": "FetchRejected", "detail": f"{type(e).__name__}: {e}"}
    output_stream.write(json.dumps(result).encode() + b"\n")
    output_stream.write(body)


def _fetch_https(url, attempts=3, max_bytes=MAX_FETCH_BYTES, *, expected_format="pdf"):
    kind = _validate_fetch_request(url, attempts, max_bytes, expected_format)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (onjeon source change detection)"})
    opener = urllib.request.build_opener(PolicyRedirectHandler())
    for i in range(attempts):
        try:
            with opener.open(req, timeout=FETCH_SOCKET_TIMEOUT_SECONDS) as r:
                final_url = r.geturl()
                try:
                    check_redirect(url, final_url)
                    if r.status != 200:
                        raise FetchRejected(f"unexpected_status: {r.status}")
                    # Content-Type is a single RFC 9110 header. get_content_type() defaults missing values to HTML.
                    ctype, charset = parse_content_type(r.headers.get_all("Content-Type", []))
                    if ctype not in SOURCE_MIMES[kind]:
                        raise FetchRejected(f"content_type_mismatch: expected {kind}, received {ctype}")
                    coding = r.headers.get_all("Content-Encoding", [])
                    if coding and [c.strip().lower() for c in coding] != ["identity"]:
                        raise FetchRejected("unsupported content encoding")
                    body = read_capped(r, max_bytes)
                    check_source_body(body, kind, content_type=ctype, charset=charset)
                except (FetchRejected, FetchTooLarge) as e:
                    e.final_url = final_url
                    raise
                return body, ctype, final_url
        except urllib.error.HTTPError as e:
            e.close()
            raise  # an HTTP status is an answer, not a network error
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == attempts - 1:
                raise
            time.sleep(2 * 2**i)


@contextmanager
def detect_baselines(directory):
    path = sa.confined_path(directory, "baselines.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        # Serialize comparisons and writes for this output directory. Commit after the report.
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version < 2:
            # Earlier state cannot identify which archive contains an observation.
            db.execute("DROP TABLE IF EXISTS baselines")
            db.execute("PRAGMA user_version = 2")
        elif version != 2:
            raise sqlite3.DatabaseError(f"unsupported baseline database version {version}")
        db.execute("""CREATE TABLE IF NOT EXISTS baselines (
            sample_id TEXT NOT NULL, scope TEXT NOT NULL, seed TEXT NOT NULL,
            sha256 TEXT NOT NULL, content_sha256 TEXT, content_hash_rule TEXT,
            PRIMARY KEY (sample_id, scope)
        )""")
        yield db


def fingerprint(fields):
    return sa.sha256_bytes(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode())


def archive_scope(raw):
    if isinstance(raw, sa.LocalStore):
        identity = ("file", str(raw.root))
    else:
        endpoint = urllib.parse.urlsplit(raw.s3.meta.endpoint_url)
        port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
        identity = ("s3", endpoint.scheme, endpoint.hostname, port, endpoint.path.rstrip("/"),
                    endpoint.query, raw.bucket, raw.prefix)
    return "archive:" + fingerprint(identity)


class InvalidArchivedBaselines(ValueError):
    pass


def read_archived_baselines(path):
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(entries, dict):
            raise ValueError("expected an object keyed by sample ID")
        for sid, entry in entries.items():
            if (not sa.SAFE_ID.fullmatch(sid) or not isinstance(entry, dict)
                    or set(entry) != {"seed", *BASELINE_HASH_FIELDS}):
                raise ValueError("invalid sample baseline fields")
            sm.check_sha256(entry["seed"])
            sm.check_sha256(entry["sha256"])
            if entry["content_sha256"] is not None or entry["content_hash_rule"] is not None:
                sm.check_sha256(entry["content_sha256"])
                if not re.fullmatch(r"html-visible-text-v[0-9]+", str(entry["content_hash_rule"])):
                    raise ValueError("invalid HTML content hash rule")
        return entries
    except (OSError, ValueError) as e:
        raise InvalidArchivedBaselines(str(e)) from e


def write_archived_baselines(path, entries):
    path = Path(path)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".partial", delete=False) as f:
            temp = Path(f.name)
            json.dump(entries, f, sort_keys=True, indent=2)
            f.write("\n")
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def detect_sources(args, stack):
    sample_rows = rows()
    raw = sa.store_from_args(args.raw, args) if args.raw else None
    archive_new = raw is not None and args.archive_new
    keep_pending = getattr(args, "keep_unarchived_changes_pending", False)
    import_path = getattr(args, "archived_baselines", None)
    export_path = getattr(args, "export_archived_baselines", None)
    published = read_archived_baselines(import_path) if import_path else {}
    scope = "pending" if keep_pending else "detect"
    sample_seeds = {r["sample_id"]: fingerprint((r["url"], r["format"],
                                                 *(r.get(field) or None for field in BASELINE_HASH_FIELDS)))
                    for r in sample_rows}
    out = Path(args.out)
    state_dir = sa.confined_path(out, DETECT_STATE_DIR)
    for name, path in (("report", args.report), ("archived baselines export", export_path)):
        if path:
            resolved = Path(path).resolve()
            if resolved == state_dir or state_dir in resolved.parents:
                raise sa.UnsafeCachePath(f"detect {name} path uses the detector state directory")
    if export_path and args.report and Path(export_path).resolve() == Path(args.report).resolve():
        raise InvalidArchivedBaselines("report and archived baselines export need separate paths")
    baselines = None
    results = []
    for r in sample_rows:
        sid = r["sample_id"]
        res = {"sample_id": sid, "url": r["url"], "requested_url": r["url"],
               "baseline_sha256": r["sha256"], "observed_at": now()}
        try:
            check_recorded_robots_policy(r["url"])
        except RobotsDisallowed as e:
            res.update(status="fetch_failed", detail=str(e))
            results.append(res)
            continue
        try:
            dest = sa.confined_path(out, r["cache_path"])
            if dest == state_dir or state_dir in dest.parents:
                raise sa.UnsafeCachePath(f"cache_path {r['cache_path']!r} uses the detector state directory")
        except sa.UnsafeCachePath as e:
            res.update(status="unsafe_cache_path", detail=str(e)[:200])  # not fetched, not written; exit 1
            results.append(res)
            continue
        try:
            body, ctype, final_url = fetch(r["url"], expected_format=r["format"])
        except RobotsDisallowed as e:
            res.update(status="fetch_failed", detail=str(e))
            results.append(res)
            continue
        except (FetchRejected, FetchTooLarge) as e:
            detail = f"too_large: {e}" if isinstance(e, FetchTooLarge) else str(e)
            res.update(status="fetch_failed", detail=detail[:200])
            if getattr(e, "final_url", None):
                res.update(url=e.final_url, final_url=e.final_url)
            results.append(res)
            continue
        except urllib.error.HTTPError as e:
            res.update(status="fetch_failed", detail=f"HTTPError: {e}"[:200],
                       url=e.geturl(), final_url=e.geturl())
            results.append(res)
            continue
        except Exception as e:
            res.update(status="fetch_failed", detail=f"{type(e).__name__}: {e}"[:200])
            results.append(res)
            continue
        if baselines is None:
            if archive_new:
                scope = archive_scope(raw)
            baselines = stack.enter_context(detect_baselines(state_dir))
        seed = sample_seeds[sid]
        published_entry = published.get(sid)
        if published_entry is not None and published_entry["seed"] == seed:
            # Any change to the published baseline takes precedence over this runner's cache.
            seed = fingerprint(published_entry)
            baseline, baseline_source = published_entry, "archived_baselines"
        else:
            baseline, baseline_source = r, "samples.csv"
        previous = baselines.execute(
            "SELECT sha256, content_sha256, content_hash_rule FROM baselines "
            "WHERE sample_id = ? AND scope = ? AND seed = ?", (sid, scope, seed),
        ).fetchone()
        if previous is not None:
            baseline, baseline_source = dict(previous), "last_observation"
        digest = sa.sha256_bytes(body)
        content_digest = rule = None
        if r["format"] == "html":
            content_digest = hch.content_sha256(body, urllib.parse.urlsplit(final_url).hostname)
            rule = hch.RULE
            res.update(content_sha256_now=content_digest, content_hash_rule=rule)
        res.update(url=final_url, final_url=final_url, content_type=ctype, sha256_now=digest,
                   baseline_sha256=baseline["sha256"], baseline_source=baseline_source)
        if digest == baseline["sha256"]:
            res["status"] = "unchanged_bytes"
        elif rule and baseline.get("content_hash_rule") == rule and content_digest == baseline.get("content_sha256"):
            res["status"] = "bytes_changed_content_same"
        else:
            res["status"] = "changed"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        if archive_new:
            # A repeated byte hash can have a new detect_status within the same second.
            res["observed_at"] = now(timespec="microseconds")
            _, state = sa.put_raw(raw, body, ctype or "application/octet-stream")
            okey, _ = sa.put_observation(raw, sid, final_url, res["observed_at"], digest, len(body), ctype,
                                         {"detect_status": res["status"], "requested_url": r["url"],
                                          "final_url": final_url})
            res.update(archived_object=state, observation=okey)
        results.append(res)
        if keep_pending and not archive_new and res["status"] == "changed":
            res["detail"] = "pending_private_archive"
            continue
        baselines.execute("""INSERT INTO baselines (sample_id, scope, seed, sha256, content_sha256, content_hash_rule)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(sample_id, scope) DO UPDATE SET seed = excluded.seed, sha256 = excluded.sha256,
                content_sha256 = excluded.content_sha256, content_hash_rule = excluded.content_hash_rule""",
            (sid, scope, seed, digest, content_digest, rule))
    exported = None
    if export_path and baselines is not None:
        records = baselines.execute("SELECT sample_id, seed, sha256, content_sha256, content_hash_rule "
                                    "FROM baselines WHERE scope = ?", (scope,))
        exported = {}
        for record in records:
            entry = dict(record)
            sid = entry.pop("sample_id")
            if sample_seeds.get(sid) == entry["seed"]:
                exported[sid] = entry
    return results, exported


def cmd_detect(args):
    try:
        with ExitStack() as stack:
            results, exported = detect_sources(args, stack)
            status = report("detect", args, results, ok={"unchanged_bytes", "bytes_changed_content_same", "changed"})
            if exported is not None:
                write_archived_baselines(args.export_archived_baselines, exported)
            return status
    except InvalidArchivedBaselines as e:
        print(f"archived baselines: {e}", file=sys.stderr)
        return 2
    except sqlite3.Error as e:
        print(f"detect baseline state: {e}", file=sys.stderr)
        return 2


def target_label(target, args):
    """file, or provider:bucket for an S3 API store (never the endpoint, which names the account)."""
    if not target:
        return None
    if target.startswith("s3://"):
        endpoint = getattr(args, "endpoint_url", None) or os.environ.get("ONJEON_S3_ENDPOINT")
        provider = sa.provider_of(endpoint, emulator=getattr(args, "emulator", False))
        return f"{provider}:{target.removeprefix('s3://')}"
    return target.split("://")[0]


def report(kind, args, results, ok):
    counts = {}
    for x in results:
        counts[x["status"]] = counts.get(x["status"], 0) + 1
    env = {}
    for name, flag in (("pdftotext", "-v"), ("tesseract", "--version")):
        try:
            env[name] = tool_version([name, flag])
        except subprocess.TimeoutExpired:
            env[name] = None  # version metadata is optional once the checks have finished
    try:
        import pdfplumber
        env["pdfplumber"] = pdfplumber.__version__
    except Exception:
        env["pdfplumber"] = None
    doc = {"check": kind, "ran_at": now(), "source": target_label(args.raw, args) or ("cache" if getattr(args, "cache", None) else "network"),
           "ocr_rerun": bool(getattr(args, "ocr", False)), "tools": env, "summary": counts, "results": results}
    if getattr(args, "derived", None):
        doc["derived_source"] = target_label(args.derived, args)
    if kind == "detect":
        doc["meaning"] = "change detection only: a changed source is a new version candidate; the recorded originals and past reproductions are untouched"
    if args.report:
        Path(args.report).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for x in results:
        print(f"  {x['status']:<27} {x['sample_id']}" + (f"  {x['quoted_units']} units" if "quoted_units" in x else ""))
    print(f"{kind}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + f" (of {len(results)})")
    return 0 if all(x["status"] in ok for x in results) else 1


def main():
    ap = argparse.ArgumentParser()
    sa.add_endpoint_args(ap)
    ap.add_argument("--job", help="budget job (infra/r2/jobs/*.json); required for R2 targets")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("reproduce")
    src = s.add_mutually_exclusive_group(required=True)
    src.add_argument("--raw")
    src.add_argument("--cache")
    s.add_argument("--derived")
    s.add_argument("--ocr", action="store_true")
    s.add_argument("--allow-unverified", "--allow-ocr-skip", dest="allow_unverified", action="store_true",
                   help="exit 0 on ocr_not_rerun / derived_unverified (never on derived_mismatch)")
    s.add_argument("--report")
    s = sub.add_parser("detect")
    s.add_argument("--out", required=True,
                   help="download directory; reuse it to carry observations forward for the same mode and archive target")
    s.add_argument("--raw")
    s.add_argument("--archive-new", action="store_true", help="archive only admitted documents and their observations")
    s.add_argument("--keep-unarchived-changes-pending", action="store_true",
                   help="report new content as pending until a matching archive baseline is published")
    s.add_argument("--archived-baselines", metavar="JSON",
                   help="use published archive hashes with --keep-unarchived-changes-pending")
    s.add_argument("--export-archived-baselines", metavar="JSON",
                   help="export hashes from this archive target after --raw and --archive-new")
    s.add_argument("--report")
    args = ap.parse_args()
    if args.cmd == "detect":
        if args.archived_baselines and (not args.keep_unarchived_changes_pending or args.archive_new or args.raw):
            ap.error("--archived-baselines requires --keep-unarchived-changes-pending without an archive target")
        if args.export_archived_baselines and not (args.raw and args.archive_new):
            ap.error("--export-archived-baselines requires --raw and --archive-new")
    if not shutil.which("pdftotext"):
        print("pdftotext (poppler-utils) is required")
        return 2
    if args.cmd == "reproduce":
        try:
            import pdfplumber  # noqa: F401
        except ImportError:
            # a missing extractor must stop reproduction, not turn into a false quote_mismatch
            print("pdfplumber is required (pip install pdfplumber==0.11.10)")
            return 2
    return sa.with_budget(args.job, args.endpoint_url,
                          lambda: cmd_reproduce(args) if args.cmd == "reproduce" else cmd_detect(args),
                          emulator=args.emulator)


if __name__ == "__main__":
    if sys.argv[1:] == ["--fetch-worker"]:
        _fetch_worker(sys.stdin.buffer, sys.stdout.buffer)
    else:
        sys.exit(main())
