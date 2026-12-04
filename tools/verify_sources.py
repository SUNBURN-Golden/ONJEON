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
redirects only, final URL recorded, MIME/signature and known HTML block-page checks before any
write. Redirect response bodies are closed unread. Final bodies over MAX_FETCH_BYTES are refused
(streaming stops at cap + 1 byte). TLS verification stays on; only network errors are retried.
Each fetch has one wall-clock deadline across redirects, body reads and retries. Rejections are
`fetch_failed`. Reproduction bounds extractor subprocesses and removes its temporary files.

Usage:
  verify_sources.py reproduce --raw file:///archive/raw [--derived file:///archive/derived] [--ocr] --report r.json
  verify_sources.py reproduce --cache DIR ...
  verify_sources.py detect --out DIR [--raw T] [--archive-new] [--keep-unarchived-changes-pending] --report d.json
"""
import argparse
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
from contextlib import ExitStack, closing, contextmanager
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
# Specific denial/challenge phrases, not bare "login" links in ordinary site navigation.
BLOCK_PAGE_MARKERS = (
    "access denied", "request rejected", "verify you are human", "unusual traffic",
    "you have been blocked", "your ip has been blocked", "captcha", "bot detected",
    "automated requests", "the requested url was rejected", "enable javascript and cookies to continue",
    "login required", "please log in", "sign in to continue",
    "로그인이 필요", "접근이 차단", "접근 차단", "비정상적인 접근", "자동화된 접근",
    "서비스 점검", "service unavailable", "internal server error",
)


def check_source_body(body, kind):
    if not body:
        raise FetchRejected("empty_body: source returned no document")
    if kind == "pdf":
        if not body.startswith(b"%PDF-"):
            raise FetchRejected("wrong_signature: expected PDF")
        return
    if not body.lstrip().startswith(b"<"):
        raise FetchRejected("wrong_signature: expected HTML markup")
    text, _ = hch.decode(body[:64 * 1024])
    text = text.lower()
    # Check challenge markup before removing scripts; visible text catches split tags/entities.
    challenge = any(marker in text for marker in (
        "cf-chl-", "/cdn-cgi/challenge-platform/", "g-recaptcha", "hcaptcha", "_incapsula_resource",
    )) or re.search(r"<title\b[^>]*>\s*(?:just a moment[.!…\s]*|attention required!\s*\|\s*cloudflare)\s*</title", text)
    password = re.search(r"<input\b[^>]*\btype\s*=\s*['\"]?password\b", text)
    text = re.sub(r"<!--.*?-->|<script\b.*?</script\s*>|<style\b.*?</style\s*>", " ", text, flags=re.S)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))
    if challenge or password or any(marker in text for marker in BLOCK_PAGE_MARKERS):
        raise FetchRejected("block_page: challenge, login or denial HTML")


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
                    # Do not use get_content_type(): it silently defaults a missing header to HTML.
                    ctype = (r.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                    if ctype not in SOURCE_MIMES[kind]:
                        raise FetchRejected(f"content_type_mismatch: expected {kind}, received {ctype or 'missing'}")
                    body = read_capped(r, max_bytes)
                    check_source_body(body, kind)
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
    s.add_argument("--archive-new", action="store_true")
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
