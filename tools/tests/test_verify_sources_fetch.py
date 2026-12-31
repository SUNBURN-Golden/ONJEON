"""Bounded source admission and redirect handling before permanent writes.

Only loopback sockets and temporary local archives are used; no insurer or R2 access.
"""
import base64
import csv
import functools
import io
import json
import re
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zlib
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import verify_sources as vs


def _build_valid_pdf(text=b"new disclosure bytes", version=b"1.7", *,
                     catalog_dict=b"<< /Type /Catalog /Pages 2 0 R >>",
                     pages_dict=b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                     page_dict=None, root_key=b"/Root"):
    escaped = text.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    stream = b"BT /F1 12 Tf 72 720 Td (" + escaped + b") Tj ET\n"
    if page_dict is None:
        page_dict = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
        )
    objs = [
        b"1 0 obj\n" + catalog_dict + b"\nendobj\n",
        b"2 0 obj\n" + pages_dict + b"\nendobj\n",
        b"3 0 obj\n" + page_dict + b"\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-" + version + b"\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        b"trailer\n<< /Size " + str(len(objs) + 1).encode() + b" " + root_key + b" 1 0 R >>\n"
        + f"startxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


def _build_valid_pdf15_xref_stream(*, catalog_bytes=b"<< /Type /Catalog /Pages 2 0 R >>",
                                   pages_bytes=b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                                   header_override=None, filter_decl=b"/Filter /FlateDecode",
                                   encode_objstm=None, corrupt_objstm_zlib=False,
                                   truncate_objstm_zlib=0, objstm_type=b"/ObjStm",
                                   xref_type=b"/XRef", include_page_in_objstm=False):
    page_dict = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 6 0 R >> >> /Contents 4 0 R >>"
    )
    if include_page_in_objstm:
        off2 = len(catalog_bytes) + 1
        off3 = off2 + len(pages_bytes) + 1
        header = header_override if header_override is not None else f"1 0 2 {off2} 3 {off3} ".encode()
        raw_objstm = header + catalog_bytes + b"\n" + pages_bytes + b"\n" + page_dict
        n_objs = 3
    else:
        header = header_override if header_override is not None else f"1 0 2 {len(catalog_bytes) + 1} ".encode()
        raw_objstm = header + catalog_bytes + b"\n" + pages_bytes
        n_objs = 2
    objstm_comp = encode_objstm(raw_objstm) if encode_objstm is not None else zlib.compress(raw_objstm)
    if corrupt_objstm_zlib:
        objstm_comp = objstm_comp[:5] + bytes([objstm_comp[5] ^ 0xFF]) + objstm_comp[6:]
    if truncate_objstm_zlib:
        objstm_comp = objstm_comp[:-truncate_objstm_zlib]
    page_stream = b"BT /F1 12 Tf 72 720 Td (pdf15 xref stream) Tj ET\n"
    objs = {}
    if not include_page_in_objstm:
        objs[3] = b"3 0 obj\n" + page_dict + b"\nendobj\n"
    objs[4] = (
        b"4 0 obj\n<< /Length " + str(len(page_stream)).encode() + b" >>\nstream\n"
        + page_stream + b"endstream\nendobj\n"
    )
    flt_part = (b" " + filter_decl) if filter_decl else b""
    objs[5] = (
        b"5 0 obj\n<< /Type " + objstm_type + b" /N " + str(n_objs).encode()
        + b" /First " + str(len(header)).encode() + flt_part
        + b" /Length " + str(len(objstm_comp)).encode()
        + b" >>\nstream\n" + objstm_comp + b"\nendstream\nendobj\n"
    )
    objs[6] = b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    out = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out.extend(objs[num])
    xref_pos = len(out)
    offsets[7] = xref_pos
    row3 = bytes([2, 0, 5, 2]) if include_page_in_objstm else (bytes([1]) + offsets[3].to_bytes(2, "big") + b"\x00")
    rows = [
        bytes([0, 0, 0, 255]),
        bytes([2, 0, 5, 0]),
        bytes([2, 0, 5, 1]),
        row3,
        bytes([1]) + offsets[4].to_bytes(2, "big") + b"\x00",
        bytes([1]) + offsets[5].to_bytes(2, "big") + b"\x00",
        bytes([1]) + offsets[6].to_bytes(2, "big") + b"\x00",
        bytes([1]) + offsets[7].to_bytes(2, "big") + b"\x00",
    ]
    png_rows = bytearray()
    prev = bytes(4)
    for row in rows:
        png_rows.append(2)
        for a, b in zip(row, prev):
            png_rows.append((a - b) & 0xFF)
        prev = row
    xref_comp = zlib.compress(bytes(png_rows))
    out.extend(
        b"7 0 obj\n<< /Type " + xref_type + b" /Size 8 /Root 1 0 R /W [1 2 1] /Filter /FlateDecode "
        + f"/DecodeParms << /Predictor 12 /Columns 4 >> /Length {len(xref_comp)} >>\nstream\n".encode()
        + xref_comp + b"\nendstream\nendobj\n"
        + f"startxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


def _build_valid_incremental_pdf():
    base = _build_valid_pdf(b"incremental v1")
    prev_off = int(re.search(rb"startxref\n(\d+)\n%%EOF", base).group(1))
    out = bytearray(base)
    info_off = len(out)
    out.extend(b"6 0 obj\n<< /Title (Updated) >>\nendobj\n")
    xref2_off = len(out)
    out.extend(
        f"xref\n6 1\n{info_off:010d} 00000 n \n"
        f"trailer\n<< /Size 7 /Root 1 0 R /Info 6 0 R /Prev {prev_off} >>\n"
        f"startxref\n{xref2_off}\n%%EOF\n".encode()
    )
    return bytes(out)


def _build_split_multibyte_geoblock(encoding, window_bytes, meta=False):
    head = f"<meta charset='{encoding}'>" if meta else ""
    prefix = f"<html>{head}<p>해외 IP에서는 접속이 제한됩니다.</p><p>".encode(encoding)
    char = "가".encode(encoding)
    # Place a multibyte character so its first byte lands at index window_bytes - 1.
    pad_len = window_bytes - 1 - len(prefix)
    assert pad_len >= 0
    return prefix + (b"a" * pad_len) + char + b"</p></html>"


PDF = _build_valid_pdf()
PDF_ESCAPED_CATALOG = _build_valid_pdf(
    b"escaped catalog disclosure", catalog_dict=b"<< /Type /Cata#6Cog /Pages 2 0 R >>",
)
PDF15_CORRUPT_CATALOG = _build_valid_pdf15_xref_stream(catalog_bytes=b"corrupt catalog bytes")
PDF15_CORRUPT_ZLIB = _build_valid_pdf15_xref_stream(corrupt_objstm_zlib=True)
HTML = b"<html><title>Disclosure</title><a href='/login'>Login</a><table><tr><td>123</td></tr></table></html>"
XHTML = (
    b'<?xml version="1.0" encoding="utf-8"?>'
    b'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Disclosure</title></head>'
    b'<body><a href="/login">Login</a><table><tr><td>123</td></tr></table></body></html>'
)
WAF = b"<html><title>Access Denied</title><p>Your IP has been blocked</p></html>"
GEO_BLOCK = "<html><title>공지</title><p>해외&nbsp;<b>IP</b>에서의 접속이 제한됩니다.</p></html>".encode("euc-kr")
GEO_BLOCK_PLAIN = "<html><title>안내</title><p>해외 IP에서는 접속이 제한됩니다</p></html>".encode("utf-8")
GEO_BLOCK_BUTTON_HTML = (
    "<html><head><title>안내</title></head>"
    "<body><button>해외 IP에서는 접속이 제한됩니다.</button></body></html>"
).encode("utf-8")
GEO_BLOCK_BUTTON_XHTML = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>안내</title></head>'
    '<body><button>해외 IP에서는 접속이 제한됩니다.</button></body></html>'
).encode("utf-8")
GEO_BLOCK_EUCKR_CUT = _build_split_multibyte_geoblock("euc-kr", vs.HTML_CHECK_BYTES)
XML_ERROR_BODY = b'<body xmlns="urn:example:status"><error>temporarily unavailable</error></body>'
DISCLOSURE_FOOTER_LINK = (
    "<html><head><title>보험료 공시</title></head><body>"
    "<table><tr><th>상품</th><th>월 보험료</th></tr><tr><td>암보험</td><td>33,240원</td></tr></table>"
    "<div class='footer'><a href='/notice/outage'>서비스 중단 안내</a></div>"
    "</body></html>"
).encode("utf-8")
RECORDED_NOTICE = "<html><title>안내</title><p>고객센터에 문의해 주세요.</p></html>".encode()


MAINTENANCE_HTML = (
    "<html><title>Disclosure</title><a href='/login'>Login</a>"
    "<h1>상품 공시</h1>"
    "<p>해외에서 발생한 사고에 대한 보장 범위는 상품별로 제한됩니다.</p>"
    "<p>해외 IP 접속을 제한하지 않습니다.</p>"
    "<p>해외 IP 접속 제한이 없습니다.</p>"
    "<table><tr><td>123</td></tr></table>"
    "<footer><a href='/notices/maintenance'>시스템 점검 안내</a></footer></html>"
).encode()
GEO_BLOCK_CP949 = (
    "<html><meta charset='cp949'><title>접속 안내</title>"
    "<p>해외&nbsp;<b>IP</b> 접속을 제한하고 있습니다.</p></html>"
).encode("cp949")


def _cp949_block_at_boundary(window):
    prefix = GEO_BLOCK_CP949.removesuffix(b"</html>") + b"<p>"
    return prefix.ljust(window - 1) + "힣</p></html>".encode("cp949")


GEO_BLOCK_SCAN_BOUNDARY = _cp949_block_at_boundary(64 * 1024)
OUTAGE = "<html><title>안내</title><h1>대국민 서비스 일시 중단 안내</h1></html>".encode()


class SourceHostRegistry(unittest.TestCase):

    def test_only_https_on_initial_and_redirect_even_for_registered_hosts(self):
        host = "www.kyobo.com"
        other = "www.example.org"
        src = "https://" + host + "/document"
        with mock.patch.object(vs, "registered_source_hosts", return_value={host, other}), \
                mock.patch.object(vs, "check_recorded_robots_policy") as gate:
            self.assertEqual(vs.source_origin(src), ("https", host, 443))
            with self.assertRaises(vs.FetchRejected):
                vs.source_origin("http://" + host + "/document")
            vs.check_redirect(src, "https://" + host.upper() + ":443/next")
            gate.assert_called_with("https://" + host.upper() + ":443/next")
            for target in ("http://" + host + "/next", "https://" + other + "/next",
                           "https://" + host + ":444/next", "https://" + host + "./next"):
                with self.subTest(target=target), self.assertRaises(vs.FetchRejected):
                    vs.check_redirect(src, target)

    def test_noncanonical_source_authorities_are_rejected(self):
        for invalid_host in ("www.kyobo.com:", "www.kyobo.com.", "www%2ekyobo.com"):
            with self.subTest(invalid_host=invalid_host), self.assertRaises(ValueError):
                vs.sm.https_origin("https://" + invalid_host + "/document")

    def test_registry_is_explicit_and_covers_recorded_sources_and_samples(self):
        hosts = vs.registered_source_hosts()
        self.assertNotIn("example.org", hosts)
        for host in hosts:
            with self.subTest(host=host):
                self.assertEqual(vs.source_origin(f"https://{host}/"), ("https", host, 443))
        for row in vs.rows():
            # Registration does not override the separate robots hold.
            self.assertIn(vs.source_origin(row["url"])[1], hosts)
        registry = vs.ROOT / "data/registry"
        for name, columns in (("sources.csv", ("url",)),
                              ("insurers.csv", ("home_url", "disclosure_url"))):
            with (registry / name).open(encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    for column in columns:
                        if row[column]:
                            self.assertIn(vs.urllib.parse.urlsplit(row[column]).hostname, hosts)

    def test_unregistered_initial_hosts_never_open_or_retry(self):
        for host in ("example.org", "127.0.0.1", "localhost", "169.254.169.254", "[::1]",
                     "sub.www.kyobo.com", "www.kyobo.com.evil.org", "www.kyobo.com.",
                     "www%2ekyobo.com", "www.kyobo.com%00.evil.org"):
            url = f"https://{host}/www.kyobo.com?next=https://www.kyobo.com/"
            with self.subTest(host=host), \
                    mock.patch.object(vs.subprocess, "run", side_effect=AssertionError("worker started")) as run, \
                    mock.patch.object(vs.urllib.request, "build_opener", side_effect=AssertionError("opener built")), \
                    mock.patch.object(vs.time, "sleep") as sleep:
                with self.assertRaisesRegex(vs.FetchRejected, "url_disallowed: host"):
                    vs.fetch(url)
                run.assert_not_called()
                sleep.assert_not_called()

    def test_missing_or_invalid_registry_fails_before_network(self):
        bad = ("not JSON", "null", "[]", "{}", '{"hosts": "www.kyobo.com"}',
               '{"hosts": []}', '{"hosts": [null]}', '{"hosts": [[]]}',
               '{"hosts": ["www.kyobo.com", "www.kyobo.com"]}',
               '{"hosts": ["*.kyobo.com"]}', '{"hosts": ["https://www.kyobo.com"]}',
               '{"hosts": ["www.kyobo.com:443"]}', '{"hosts": ["WWW.KYOBO.COM"]}',
               '{"hosts": ["www.kyobo.com."]}', '{"hosts": ["-bad.com"]}',
               '{"hosts": ["a..com"]}', json.dumps({"hosts": ["a" * 64 + ".com"]}),
               json.dumps({"hosts": ["a." * 127 + "com"]}))
        with tempfile.TemporaryDirectory() as d:
            policy = Path(d) / "hosts.json"
            for contents in (None, *bad):
                with self.subTest(contents=contents), \
                        mock.patch.object(vs, "SOURCE_HOST_REGISTRY", policy), \
                        mock.patch.object(vs.subprocess, "run") as run:
                    if contents is not None:
                        policy.write_text(contents)
                    with self.assertRaisesRegex(vs.FetchRejected, "registry unavailable or invalid"):
                        vs.fetch("https://www.kyobo.com/file")
                    run.assert_not_called()

    def test_adding_a_sample_url_does_not_register_its_host(self):
        with mock.patch.object(vs, "rows", return_value=[{"url": "https://example.org/file"}]):
            with self.assertRaisesRegex(vs.FetchRejected, "url_disallowed: host"):
                vs.source_origin("https://example.org/file")


class Response(io.BytesIO):
    def __init__(self, body, mime="application/pdf", url="https://www.kyobo.com/final", status=200, length=None):
        super().__init__(body)
        self.headers = Message()
        if mime is not None:
            self.headers["Content-Type"] = mime
        if length is not None:
            self.headers["Content-Length"] = str(length)
        self.url, self.status = url, status
        self.read_sizes = []

    def geturl(self):
        return self.url

    def read(self, size=-1):
        self.read_sizes.append(size)
        return super().read(size)


class RedirectPolicy(unittest.TestCase):
    def test_redirect_bodies_are_closed_unread_for_every_code_and_length(self):
        for code in (301, 302, 303, 307, 308):
            for length in (None, "invalid", 1, vs.MAX_FETCH_BYTES + 1):
                with self.subTest(code=code, length=length):
                    req = urllib.request.Request("https://www.kyobo.com/start")
                    req.timeout = 120
                    response = Response(b"untrusted redirect body", length=length)
                    headers = Message()
                    headers["Location"] = "/document"
                    handler = vs.PolicyRedirectHandler()
                    handler.parent = mock.Mock()
                    handler.parent.open.return_value = sentinel = object()
                    result = getattr(handler, f"http_error_{code}")(req, response, code, "redirect", headers)
                    self.assertIs(result, sentinel)
                    self.assertTrue(response.closed)
                    self.assertEqual(response.read_sizes, [])
                    redirected = handler.parent.open.call_args.args[0]
                    self.assertEqual(redirected.full_url, "https://www.kyobo.com/document")
                    self.assertEqual(redirected.redirect_dict, {redirected.full_url: 1})

    def test_redirect_bodies_close_on_rejection_without_opening_target(self):
        for code in (301, 302, 303, 307, 308):
            for target in ("//other.org/document", "http://www.kyobo.com/document", "file:///tmp/document"):
                with self.subTest(code=code, target=target):
                    req = urllib.request.Request("https://www.kyobo.com/start")
                    response = Response(b"untrusted redirect body")
                    headers = Message()
                    headers["Location"] = target
                    handler = vs.PolicyRedirectHandler()
                    handler.parent = mock.Mock()
                    with self.assertRaises((vs.FetchRejected, urllib.error.HTTPError)) as rejected:
                        getattr(handler, f"http_error_{code}")(req, response, code, "redirect", headers)
                    if isinstance(rejected.exception, urllib.error.HTTPError):
                        rejected.exception.close()
                    handler.parent.open.assert_not_called()
                    self.assertTrue(response.closed)
                    self.assertEqual(response.read_sizes, [])

    def test_every_redirect_code_refuses_cross_origin_before_standard_handler(self):
        source = urllib.request.Request("https://www.kyobo.com/source")
        targets = (
            "https://other.org/file", "https://sub.www.kyobo.com/file", "https://www.kyobo.com.evil.org/file",
            "https://www.kbinsure.co.kr/file",  # Registered, but a different origin is still refused.
            "http://www.kyobo.com/file", "https://www.kyobo.com:444/file", "ftp://www.kyobo.com/file",
            "file:///tmp/document", "https://user@www.kyobo.com/file", "https://www.kyobo.com:bad/file",
        )
        for code in (301, 302, 303, 307, 308):
            for target in targets:
                with self.subTest(code=code, target=target), mock.patch.object(
                        urllib.request.HTTPRedirectHandler, "redirect_request") as follow:
                    fp = mock.Mock()
                    with self.assertRaises(vs.FetchRejected):
                        vs.PolicyRedirectHandler().redirect_request(source, fp, code, "redirect", {}, target)
                    follow.assert_not_called()
                    fp.close.assert_called_once()

    def test_same_origin_and_default_port_are_allowed(self):
        for code in (301, 302, 303, 307, 308):
            for target in ("https://www.kyobo.com/new?version=2", "https://WWW.KYOBO.com:443/new"):
                with self.subTest(code=code, target=target):
                    req = urllib.request.Request("https://www.kyobo.com/start")
                    new = vs.PolicyRedirectHandler().redirect_request(req, None, code, "redirect", {}, target)
                    self.assertEqual(new.full_url, target)

    def test_same_origin_redirect_still_requires_registered_host(self):
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code), mock.patch.object(
                    urllib.request.HTTPRedirectHandler, "redirect_request") as follow:
                req = urllib.request.Request("https://example.org/start")
                response = Response(b"untrusted redirect body")
                with self.assertRaisesRegex(vs.FetchRejected, "url_disallowed: host"):
                    vs.PolicyRedirectHandler().redirect_request(
                        req, response, code, "redirect", {}, "https://example.org/document")
                follow.assert_not_called()
                self.assertTrue(response.closed)
                self.assertEqual(response.read_sizes, [])

    def test_non_https_and_credentialed_initial_urls_never_open(self):
        for url in ("http://www.kyobo.com/file", "file:///tmp/document", "ftp://www.kyobo.com/file",
                    "https://user:pass@www.kyobo.com/file", "https:///file", "https://www.kyobo.com:0/file",
                    " https://www.kyobo.com/file", "https://www.kyobo.com/\nfile", "data:text/plain,body"):
            with self.subTest(url=url), \
                    mock.patch.object(vs.subprocess, "run", side_effect=AssertionError("worker started")) as run, \
                    mock.patch.object(vs.urllib.request, "build_opener", side_effect=AssertionError("opener built")):
                with self.assertRaises(vs.FetchRejected):
                    vs.fetch(url)
                run.assert_not_called()

    def test_worker_entry_point_revalidates_source_url(self):
        command = [sys.executable, "-I", str(Path(vs.__file__).resolve()), "--fetch-worker"]
        for url in ("file:///must-not-read", "data:text/plain,body", "https://localhost/"):
            with self.subTest(url=url):
                proc = subprocess.run(command, input=json.dumps([url, 1, 1024, "html"]).encode(),
                                      capture_output=True, check=True, timeout=5)
                metadata = json.loads(proc.stdout)
                self.assertEqual(metadata["error"], "FetchRejected")
                self.assertTrue(metadata["detail"].startswith("url_disallowed:"))


class PDFStreamDecoding(unittest.TestCase):
    @staticmethod
    def pack_bits(bits):
        bits += "0" * (-len(bits) % 8)
        return int(bits, 2).to_bytes(len(bits) // 8, "big")

    def pack_codes(self, *codes):
        return self.pack_bits("".join(f"{code:09b}" for code in codes))

    def test_lzw_dictionary_reset_and_output_limit(self):
        data = self.pack_codes(256, 65, 66, 258, 260, 256, 67, 257, 68)
        self.assertEqual(vs._decode_pdf_lzw(data, 8), b"ABABABAC")
        self.assertIsNone(vs._decode_pdf_lzw(data, 7))
        self.assertIsNone(vs._decode_pdf_lzw(self.pack_codes(65, 66, 256, 258), 8))

    def test_lzw_repeated_clear_codes(self):
        # Eight 9-bit codes end on a byte boundary.
        clears = self.pack_codes(*([256] * 8)) * 4096
        self.assertEqual(vs._decode_pdf_lzw(clears + self.pack_codes(257), 0), b"")

    def test_lzw_code_width_change(self):
        for early_change in (0, 1):
            with self.subTest(early_change=early_change):
                count = 255 - early_change
                bits = f"{65:09b}" * count + f"{66:010b}{257:010b}"
                data = self.pack_bits(bits)
                self.assertEqual(vs._decode_pdf_lzw(data, count + 1, early_change),
                                 b"A" * count + b"B")

    def test_empty_predictor_stream_row_limit(self):
        for predictor in (2, 12):
            for flt, empty in ((b"/FlateDecode", zlib.compress(b"")),
                               (b"/LZWDecode", self.pack_codes(257))):
                with self.subTest(predictor=predictor, flt=flt):
                    entries = vs._parse_pdf_dict(
                        b"<< /Filter %s /DecodeParms << /Predictor %d /Columns 3 /Colors 2 >> >>"
                        % (flt, predictor)
                    )
                    self.assertIsNone(vs._decode_pdf_stream(entries, empty, 5))
                    self.assertEqual(vs._decode_pdf_stream(entries, empty, 6), b"")

    def test_empty_png_predictor_skips_row_allocation(self):
        self.assertEqual(vs._undo_png_predictor(b"", sys.maxsize + 1), b"")

    def test_filter_chain_limit(self):
        data = b"x"
        for depth in range(1, 10):
            data = zlib.compress(data)
            if depth >= 8:
                entries = vs._parse_pdf_dict(b"<< /Filter [" + b"/FlateDecode " * depth + b"] >>")
                self.assertEqual(vs._decode_pdf_stream(entries, data, 1),
                                 b"x" if depth == 8 else None)


class ResponseAdmission(unittest.TestCase):
    def fetch_with(self, response, **kwargs):
        opener = mock.Mock()
        opener.open.return_value = response
        with mock.patch.object(vs.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(vs.time, "sleep") as sleep:
            try:
                return vs._fetch_https("https://www.kyobo.com/start", **kwargs)
            finally:
                opener.open.assert_called_once()
                sleep.assert_not_called()
                self.assertTrue(response.closed)

    def test_pdf_aliases_and_generic_download_mimes_require_pdf_signature(self):
        for fmt in ("pdf", "text_pdf", "scanned_pdf"):
            for mime in ("application/pdf", "application/octet-stream", "binary/octet-stream",
                         "Application/PDF; charset=binary"):
                with self.subTest(fmt=fmt, mime=mime):
                    result = self.fetch_with(Response(PDF, mime), expected_format=fmt)
                    self.assertEqual(result, (PDF, mime.split(";")[0].lower(), "https://www.kyobo.com/final"))

    def test_mismatched_or_missing_mime_is_rejected_unread(self):
        for fmt, mime in (("pdf", "text/html"), ("pdf", "text/plain"), ("pdf", None),
                          ("html", "application/pdf"), ("html", "application/json"),
                          ("html", "application/octet-stream"), ("html", None)):
            with self.subTest(fmt=fmt, mime=mime):
                response = Response(WAF, mime)
                with self.assertRaisesRegex(vs.FetchRejected, "content_type_mismatch"):
                    self.fetch_with(response, expected_format=fmt)
                self.assertEqual(response.read_sizes, [])

    def test_conflicting_or_malformed_single_content_type_header_is_rejected_unread(self):
        for fmt, mime in (
            ("html", "text/html; charset=utf-8, application/xml"),
            ("html", 'text/html; charset="utf-8", application/xml'),
            ("html", "text/html; charset=utf-8, text/html"),
            ("html", "text/html, application/xml"),
            ("html", "text/html; charset=utf-8; charset=euc-kr"),
            ("html", "text/html; charset=utf-8; garbage"),
            ("html", 'text/html; charset="unterminated'),
            ("html", "text/html; charset=utf-8\r\nX-Injected: 1"),
            ("pdf", "application/pdf; charset=binary, text/html"),
            ("pdf", "application/pdf, text/html"),
        ):
            with self.subTest(fmt=fmt, mime=mime):
                response = Response(HTML if fmt == "html" else PDF, mime)
                with self.assertRaisesRegex(vs.FetchRejected, "content_type_mismatch"):
                    self.fetch_with(response, expected_format=fmt)
                self.assertEqual(response.read_sizes, [])

    def test_valid_rfc9110_content_type_parameters_are_admitted(self):
        for fmt, body, mime, expected_ctype in (
            ("pdf", PDF, 'application/pdf; name="a, b.pdf"', "application/pdf"),
            ("html", HTML, "text/html; charset=euc-kr;", "text/html"),
            ("html", HTML, 'text/html; charset="utf-8"', "text/html"),
            ("html", XHTML, "application/xhtml+xml; charset=utf-8", "application/xhtml+xml"),
        ):
            with self.subTest(mime=mime):
                got_body, got_ctype, _ = self.fetch_with(Response(body, mime), expected_format=fmt)
                self.assertEqual((got_body, got_ctype), (body, expected_ctype))

    def test_empty_wrong_signature_and_truncated_bodies_are_rejected(self):
        for body, mime, fmt, length, reason in (
            (b"", "application/pdf", "pdf", None, "empty_body"),
            (WAF, "application/pdf", "pdf", None, "wrong_signature"),
            (WAF, "application/octet-stream", "pdf", None, "wrong_signature"),
            (b"%PDF-1.7\n", "application/pdf", "pdf", None, "wrong_signature"),
            (b"%PDF-1.7\nnew disclosure bytes\n%%EOF", "application/pdf", "pdf", None, "wrong_signature"),
            (b"%PDF-12345", "application/pdf", "pdf", None, "wrong_signature"),
            (b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n", "application/pdf", "pdf", None, "wrong_signature"),
            (PDF[:-10], "application/pdf", "pdf", None, "wrong_signature"),
            (PDF.replace(b"/Pages 2 0 R", b"/Other 2 0 R"), "application/pdf", "pdf", None, "wrong_signature"),
            (PDF.replace(b"/Type /Catalog", b"/Type /NotCat "), "application/pdf", "pdf", None, "wrong_signature"),
            (PDF.replace(b"/Count 1", b"/Count 0"), "application/pdf", "pdf", None, "wrong_signature"),
            (PDF.replace(b"startxref\n", b"startxref\n999999\n%"), "application/pdf", "pdf", None, "wrong_signature"),
            (PDF, "text/html", "html", None, "wrong_signature"),
            (PDF, "application/pdf", "pdf", len(PDF) + 1, "length_mismatch"),
        ):
            with self.subTest(reason=reason, mime=mime, body=body[:40]), \
                    self.assertRaisesRegex(vs.FetchRejected, reason):
                self.fetch_with(Response(body, mime, length=length), expected_format=fmt)

    def test_valid_pdf_variants_are_admitted(self):
        fixtures = Path(__file__).resolve().parent / "fixtures/crawler"
        for name, pdf in (
            ("pdf17", PDF),
            ("pdf17_escaped_catalog", PDF_ESCAPED_CATALOG),
            ("pdf17_all_escaped_names", _build_valid_pdf(
                b"all escaped",
                catalog_dict=b"<< /#54ype /Cata#6c#6fg /P#61ges 2 0 R >>",
                pages_dict=b"<< /#54ype /P#61ges /K#69ds [3 0 R] /C#6Funt 1 >>",
                page_dict=(
                    b"<< /#54ype /P#61ge /Parent 2 0 R /MediaBox [0 0 612 792] "
                    b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
                ),
                root_key=b"/#52oot",
            )),
            ("pdf15_xref_stream_objstm", _build_valid_pdf15_xref_stream()),
            ("pdf15_all_pages_in_objstm", _build_valid_pdf15_xref_stream(include_page_in_objstm=True)),
            ("pdf15_uncompressed_objstm", _build_valid_pdf15_xref_stream(
                filter_decl=b"", encode_objstm=lambda b: b,
            )),
            ("pdf15_a85_flate_chain", _build_valid_pdf15_xref_stream(
                filter_decl=b"/Filter [/ASCII85Decode /FlateDecode]",
                encode_objstm=lambda b: base64.a85encode(zlib.compress(b), adobe=False) + b"~>",
            )),
            ("pdf15_ascii_hex_objstm", _build_valid_pdf15_xref_stream(
                filter_decl=b"/Filter /ASCIIHexDecode",
                encode_objstm=lambda b: b.hex().encode() + b">",
            )),
            ("pdf15_escaped_names_in_objstm", _build_valid_pdf15_xref_stream(
                catalog_bytes=b"<< /#54ype /Cata#6Cog /P#61ges 2 0 R >>",
                pages_bytes=b"<< /#54ype /P#61ges /K#69ds [3 0 R] /C#6Funt 1 >>",
                filter_decl=b"/F#69lter /Flate#44ecode",
                objstm_type=b"/Obj#53tm",
                xref_type=b"/X#52ef",
            )),
            ("incremental_update", _build_valid_incremental_pdf()),
            ("minimal_fixture", (fixtures / "minimal.pdf").read_bytes()),
            ("adapter_fixture", (fixtures / "adapter_document.pdf").read_bytes()),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.fetch_with(Response(pdf, "application/pdf"), expected_format="pdf")[0], pdf)
                if vs.shutil.which("pdftotext"):
                    proc = subprocess.run(["pdftotext", "-", "-"], input=pdf, capture_output=True, timeout=10)
                    self.assertEqual(proc.returncode, 0, (name, proc.stderr))

    def test_corrupt_compressed_catalog_and_invalid_pdf_name_escapes_are_rejected(self):
        cases = (
            ("corrupt_objstm_zlib", PDF15_CORRUPT_ZLIB),
            ("truncated_objstm_zlib", _build_valid_pdf15_xref_stream(truncate_objstm_zlib=2)),
            ("unreadable_compressed_catalog", PDF15_CORRUPT_CATALOG),
            ("compressed_catalog_wrong_type", _build_valid_pdf15_xref_stream(
                catalog_bytes=b"<< /Type /NotCat /Pages 2 0 R >>",
            )),
            ("compressed_catalog_missing_pages", _build_valid_pdf15_xref_stream(
                catalog_bytes=b"<< /Type /Catalog >>",
            )),
            ("compressed_catalog_dangling_pages", _build_valid_pdf15_xref_stream(
                catalog_bytes=b"<< /Type /Catalog /Pages 99 0 R >>",
            )),
            ("compressed_pages_zero_count", _build_valid_pdf15_xref_stream(
                pages_bytes=b"<< /Type /Pages /Kids [3 0 R] /Count 0 >>",
            )),
            ("compressed_pages_empty_kids", _build_valid_pdf15_xref_stream(
                pages_bytes=b"<< /Type /Pages /Kids [] /Count 1 >>",
            )),
            ("compressed_pages_non_dict", _build_valid_pdf15_xref_stream(
                pages_bytes=b"not a pages dict",
            )),
            ("objstm_wrong_header_objnum", _build_valid_pdf15_xref_stream(
                header_override=b"99 0 2 34 ",
            )),
            ("objstm_out_of_bounds_offset", _build_valid_pdf15_xref_stream(
                header_override=b"1 9999 2 34 ",
            )),
            ("objstm_unknown_filter", _build_valid_pdf15_xref_stream(
                filter_decl=b"/Filter /BogusDecode",
            )),
            ("uncompressed_empty_kids", _build_valid_pdf(
                pages_dict=b"<< /Type /Pages /Kids [] /Count 1 >>",
            )),
            ("uncompressed_dangling_page", _build_valid_pdf(
                pages_dict=b"<< /Type /Pages /Kids [99 0 R] /Count 1 >>",
            )),
            ("double_escaped_hash_catalog", _build_valid_pdf(
                catalog_dict=b"<< /Type /Cata#236Cog /Pages 2 0 R >>",
            )),
            ("trailing_space_escaped_catalog", _build_valid_pdf(
                catalog_dict=b"<< /Type /Catalog#20 /Pages 2 0 R >>",
            )),
            ("null_escaped_catalog", _build_valid_pdf(
                catalog_dict=b"<< /Type /Cata#00log /Pages 2 0 R >>",
            )),
            ("malformed_hex_escape_catalog", _build_valid_pdf(
                catalog_dict=b"<< /Type /Cata#ZZog /Pages 2 0 R >>",
            )),
        )
        for name, pdf in cases:
            with self.subTest(name=name), self.assertRaisesRegex(vs.FetchRejected, "wrong_signature"):
                self.fetch_with(Response(pdf, "application/pdf"), expected_format="pdf")

    def test_html_and_xhtml_mimes_require_valid_format(self):
        for body, mime in (
            (b"<", "text/html"),
            (b"<html ", "text/html"),
            (b"<!DOCTYPE html>", "text/html"),
            (b"<!DOCTYPE xml><html></html>", "text/html"),
            (b"plain text <html></html>", "text/html"),
            (b"<html-like>text</html-like>", "text/html"),
            (b"<error>Not available</error>", "text/html"),
            (b'<?xml version="1.0"?><error><html></html></error>', "text/html"),
            (b'<?xml version="1.0"?><body xmlns="urn:example:status">err</body>', "text/html"),
            (XML_ERROR_BODY, "text/html"),
            (b"<!-- <html>some text</html> -->", "text/html"),
            (XML_ERROR_BODY, "application/xhtml+xml"),
            (b'<html xmlns="urn:example:status"><p>err</p></html>', "application/xhtml+xml"),
            (b"<html><body><p>missing xhtml namespace</p></body></html>", "application/xhtml+xml"),
            (b'<html xmlns="http://www.w3.org/1999/xhtml"><p>unclosed</html>', "application/xhtml+xml"),
            (b'<!DOCTYPE html [<!ENTITY x "boom">]><html xmlns="http://www.w3.org/1999/xhtml"><p>&x;</p></html>',
             "application/xhtml+xml"),
        ):
            with self.subTest(body=body, mime=mime), self.assertRaisesRegex(vs.FetchRejected, "wrong_signature"):
                self.fetch_with(Response(body, mime), expected_format="html")

    def test_html_signature_accepts_bom_comments_doctype_fragments_and_xhtml(self):
        xhtml_prefixed = (
            b'<?xml version="1.0"?><xh:html xmlns:xh="http://www.w3.org/1999/xhtml">'
            b"<xh:body><xh:p>Disclosure</xh:p></xh:body></xh:html>"
        )
        xhtml10 = (
            b'<?xml version="1.0"?>'
            b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" '
            b'"http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">'
            b'<html xmlns="http://www.w3.org/1999/xhtml"><p>hello&nbsp;disclosure</p></html>'
        )
        xhtml_euckr = (
            '<?xml version="1.0" encoding="euc-kr"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml"><p>공시 내용</p></html>'
        ).encode("euc-kr")
        html_with_svg = b'<html><body><svg xmlns="http://www.w3.org/2000/svg"/><p>Disclosure</p></body></html>'
        for body, mime in ((b"\xef\xbb\xbf \n<!-- note -->\n<!DOCTYPE HTML><html></html>", "text/html"),
                           (b'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"/>',
                            "application/xhtml+xml"),
                           (XHTML, "application/xhtml+xml"),
                           (xhtml_prefixed, "application/xhtml+xml"),
                           (xhtml10, "application/xhtml+xml"),
                           (xhtml_euckr, "application/xhtml+xml; charset=euc-kr"),
                           (html_with_svg, "text/html"),
                           (b"<table><tr><td>Disclosure</td></tr></table>", "text/html")):
            with self.subTest(body=body, mime=mime):
                self.assertEqual(self.fetch_with(Response(body, mime), expected_format="html")[0], body)

    def test_known_200_waf_challenge_and_login_html_are_rejected(self):
        pages = [WAF, b"<html><title>Just a moment...</title></html>",
                 b"<html><title>Attention Required! | Cloudflare</title></html>",
                 b"<html><title>Request Rejected</title><p>Please consult your administrator.</p></html>",
                 b"<html><p>Sorry, you have been blocked</p></html>",
                 b"<html><p>Please complete the CAPTCHA</p></html>",
                 b"<html><script src='/cdn-cgi/challenge-platform/x'></script></html>",
                 b"<html><p>Verify you are human</p></html>",
                 b"<html><p>Access <b>denied</b></p></html>",
                 b"<html><form><input type='password'></form></html>",
                 b"<html><div class='g-recaptcha'></div></html>",
                 "<html><meta charset='euc-kr'><p>접근이 차단되었습니다</p></html>".encode("euc-kr"),
                 "<html><p>로그인이 필요합니다</p></html>".encode()]
        for page in pages:
            with self.subTest(page=page), self.assertRaisesRegex(vs.FetchRejected, "block_page") as raised:
                self.fetch_with(Response(page, "text/html"), expected_format="html")
            self.assertEqual(raised.exception.final_url, "https://www.kyobo.com/final")

    def test_200_geo_block_and_outage_html_are_rejected(self):
        for page, mime, reason in (
            (GEO_BLOCK_CP949, "text/html; charset=cp949", "geographic access restriction"),
            (b"<title>Geo-blocked</title>", "text/html", "geographic access restriction"),
            (b"<p>This site is not available in your region.</p>", "text/html", "geographic access restriction"),
            (b"<p>Access from your location is restricted.</p>", "text/html", "geographic access restriction"),
            ("<p>해외에서의 접속이 불가합니다.</p>".encode(), "text/html", "geographic access restriction"),
            ("<p>해외 IP에서는 접속이 허용되지 않습니다.</p>".encode(), "text/html",
             "geographic access restriction"),
            ("<p>해외 IP 접속은 보안 정책에 따라 제한됩니다.</p>".encode(), "text/html",
             "geographic access restriction"),
            ("<p>국내에서만 접속할 수 있습니다.</p>".encode(), "text/html", "geographic access restriction"),
            ("<p>해외 IP는 보안 정책에 따라 차단됩니다.</p>".encode(), "text/html", "geographic access restriction"),
            (OUTAGE, "text/html", "service interruption"),
            (b'<html xmlns="http://www.w3.org/1999/xhtml"><title>Scheduled Maintenance</title></html>',
             "application/xhtml+xml", "service interruption"),
            ("<h1>시스템 점검 안내</h1>".encode("euc-kr"), "text/html", "service interruption"),
            ("<h1>시스템&nbsp;<b>점검</b> 안내</h1>".encode(), "text/html", "service interruption"),
        ):
            with self.subTest(page=page), self.assertRaisesRegex(vs.FetchRejected, f"block_page: {reason}"):
                self.fetch_with(Response(page, mime), expected_format="html")

    def test_cp949_geo_block_at_scan_boundary(self):
        for window in (64 * 1024, vs.HTML_CHECK_BYTES):
            page = _cp949_block_at_boundary(window)
            with self.subTest(window=window), mock.patch.object(vs, "HTML_CHECK_BYTES", window):
                with self.assertRaisesRegex(vs.FetchRejected, "block_page: geographic access restriction"):
                    self.fetch_with(Response(page, "text/html"), expected_format="html")

    def test_public_html_with_login_and_maintenance_links_and_pdf_with_markers_are_admitted(self):
        xhtml = MAINTENANCE_HTML.replace(b"<html>", b'<html xmlns="http://www.w3.org/1999/xhtml">')
        for mime, body in (("text/html; charset=utf-8", MAINTENANCE_HTML), ("application/xhtml+xml", xhtml)):
            with self.subTest(mime=mime):
                self.assertEqual(self.fetch_with(Response(body, mime), expected_format="html")[0], body)
        pdf = _build_valid_pdf(b"captcha access denied login required scheduled maintenance" + GEO_BLOCK_CP949)
        self.assertEqual(self.fetch_with(Response(pdf))[0], pdf)

    def test_geographic_denial_and_outage_notices_are_rejected(self):
        xhtml_cdata_geo = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml">'
            '<p><![CDATA[해외 IP에서는 접속이 제한됩니다.]]></p></html>'
        ).encode("utf-8")
        xhtml_title_link_geo = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>안내</title></head>'
            '<body><a href="/">해외 IP에서는 접속이 제한됩니다.</a></body></html>'
        ).encode("utf-8")
        xhtml_heading_button_geo = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>안내</title></head>'
            '<body><h1>알림</h1><button>해외 IP에서는 접속이 제한됩니다.</button></body></html>'
        ).encode("utf-8")
        xhtml_title_nbsp_geo = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" '
            '"http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>해외&nbsp;IP 차단 안내</title></head>'
            '<body><p>고객센터</p></body></html>'
        ).encode("utf-8")
        cases = (
            (GEO_BLOCK, "text/html"),
            (GEO_BLOCK_PLAIN, "text/html"),
            (GEO_BLOCK_BUTTON_HTML, "text/html"),
            (GEO_BLOCK_BUTTON_XHTML, "application/xhtml+xml"),
            ("<html><head><title>안내</title></head><body><a href='/'>해외 IP에서는 접속이 제한됩니다.</a></body></html>".encode(),
             "text/html"),
            ("<html><head><title>안내</title></head><body><footer>서비스 중단 안내</footer></body></html>".encode(),
             "text/html"),
            ("<html><head><title>안내</title></head><body><nav>서비스 중단 안내</nav></body></html>".encode(),
             "text/html"),
            ("<html><head><title>안내</title></head><body><select><option>해외 IP에서는 접속이 제한됩니다.</option></select></body></html>".encode(),
             "text/html"),
            ("<html><head><title>안내</title></head><body><h1>알림</h1><button>해외 IP에서는 접속이 제한됩니다.</button></body></html>".encode(),
             "text/html"),
            ("<html><p>해외 IP에서는 접속이 제한됩니다.</p></html>".encode("euc-kr"), "text/html"),
            ("<html><p>해외에서는 접속이 제한됩니다.</p></html>".encode(), "text/html"),
            ("<html><p>해외 IP에서는 이용이 제한됩니다.</p></html>".encode(), "text/html"),
            ("<html><p>해외 IP에서는 본 홈페이지를 이용하실 수 없습니다.</p></html>".encode(), "text/html"),
            ("<html><title>안내</title><div class='header'><a href='/'>홈</div>"
             "<p>해외 IP에서는 접속이 제한됩니다.</p></html>".encode(), "text/html"),
            ("<html><p>해외 IP 대역에서의 접속이 차단되었습니다.</p></html>".encode(), "text/html"),
            ("<html><p>국외에서 접속할 수 없습니다.</p></html>".encode(), "text/html"),
            ("<html><p>국내 IP에서만 접속 가능합니다.</p></html>".encode(), "text/html"),
            ("<title>해외 IP 차단 안내</title>".encode(), "text/html"),
            ("<title>해외 IP 접속 차단</title>".encode(), "text/html"),
            ("<html><p>서비스 중단 안내</p></html>".encode(), "text/html"),
            ("<html><title>서비스 중단 안내</title><p>점검 중입니다.</p></html>".encode(), "text/html"),
            ("<html><header><h1>서비스 중단 안내</h1></header></html>".encode(), "text/html"),
            ("<html><body><a href='/'>서비스 중단 안내</a></body></html>".encode(), "text/html"),
            (b"<html><p>This site is not available in your region.</p></html>", "text/html"),
            (b"<html><p>Access from outside Korea is blocked.</p></html>", "text/html"),
            (xhtml_cdata_geo, "application/xhtml+xml"),
            (xhtml_title_link_geo, "application/xhtml+xml"),
            (xhtml_heading_button_geo, "application/xhtml+xml"),
            (xhtml_title_nbsp_geo, "application/xhtml+xml"),
        )
        for body, mime in cases:
            with self.subTest(body=body, mime=mime), self.assertRaisesRegex(vs.FetchRejected, "block_page"):
                self.fetch_with(Response(body, mime), expected_format="html")

    def test_split_multibyte_character_at_window_edge_does_not_garble_geoblock(self):
        cases = (
            ("euc-kr", 64 * 1024, False, "text/html"),
            ("euc-kr", vs.HTML_CHECK_BYTES, False, "text/html"),
            ("euc-kr", vs.HTML_CHECK_BYTES, True, "text/html"),
            ("euc-kr", vs.HTML_CHECK_BYTES, False, "text/html; charset=euc-kr"),
            ("utf-8", vs.HTML_CHECK_BYTES, False, "text/html; charset=utf-8"),
        )
        for enc, window, meta, mime in cases:
            body = _build_split_multibyte_geoblock(enc, window, meta=meta)
            with self.subTest(enc=enc, window=window, meta=meta, mime=mime), \
                    mock.patch.object(vs, "HTML_CHECK_BYTES", window), \
                    self.assertRaisesRegex(vs.FetchRejected, "block_page"):
                self.fetch_with(Response(body, mime), expected_format="html")

    def test_recorded_notice_registry_is_required_for_html(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sources.csv"
            for content in (None, "unexpected,columns\nfoo,bar\n"):
                with self.subTest(content=content), mock.patch.object(vs, "SOURCE_RESPONSE_REGISTRY", path):
                    if content is not None:
                        path.write_text(content, encoding="utf-8")
                    with self.assertRaisesRegex(vs.FetchRejected, "notice_registry_unavailable") as raised:
                        self.fetch_with(Response(HTML, "text/html"), expected_format="html")
                    self.assertEqual(raised.exception.final_url, "https://www.kyobo.com/final")

    def test_public_html_navigation_and_binary_pdf_words_are_not_block_pages(self):
        self.assertEqual(self.fetch_with(Response(HTML, "text/html; charset=utf-8"), expected_format="html")[0], HTML)
        self.assertEqual(self.fetch_with(Response(XHTML, "application/xhtml+xml"), expected_format="html")[0], XHTML)
        pdf = _build_valid_pdf(b"captcha access denied login required")
        self.assertEqual(self.fetch_with(Response(pdf))[0], pdf)
        disclosures = (
            "<html><p>해외 IP 차단 서비스 가입 안내</p><p>해외 접속 시 유의사항</p></html>".encode(),
            "<html><p>해외 거주자는 가입이 제한됩니다.</p><p>해외 치료비는 보장이 제한됩니다.</p></html>".encode(),
            DISCLOSURE_FOOTER_LINK,
            (
                "<html><head><title>보험료 공시</title></head><body>"
                "<table><tr><th>상품</th><th>보험료</th></tr><tr><td>암보험</td><td>33,240원</td></tr></table>"
                "<footer><a href='/notice/outage'>서비스 중단 안내</a>"
                "<a href='/notice/check'>서비스 점검</a>"
                "<a href='/notice/geo'>해외 IP 차단 안내</a></footer>"
                "</body></html>"
            ).encode("utf-8"),
            (
                "<html><head><title>보험료 공시</title></head><body>"
                "<nav><a href='/outage'><span>서비스 중단 안내</span></a></nav>"
                "<table><tr><td>암보험</td><td>33,240원</td></tr></table>"
                "<button type='button'>해외 IP 차단 안내</button>"
                "<footer>정기 서비스 점검 예정</footer>"
                "</body></html>"
            ).encode("utf-8"),
        )
        for disclosure in disclosures:
            with self.subTest(disclosure=disclosure[:80]):
                self.assertEqual(self.fetch_with(Response(disclosure, "text/html"), expected_format="html")[0], disclosure)
        xhtml_disclosure_button = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>보험료 공시</title></head><body>'
            '<table><tr><td>암보험</td><td>33,240원</td></tr></table>'
            '<button type="button">해외 IP 차단 안내</button>'
            '<footer><a href="/notice/outage">서비스 중단 안내</a></footer>'
            '</body></html>'
        ).encode("utf-8")
        self.assertEqual(
            self.fetch_with(Response(xhtml_disclosure_button, "application/xhtml+xml"), expected_format="html")[0],
            xhtml_disclosure_button,
        )

    def test_maintenance_text_in_body_auxiliary_heading_or_heading_link_is_admitted(self):
        for notice in ("<p>시스템 점검 안내는 별도의 공지를 참고하십시오.</p>",
                       "<footer><h1>시스템 점검 안내</h1></footer>",
                       "<h1><a href='/notices/maintenance'>시스템 점검 안내</a></h1>"):
            with self.subTest(notice=notice):
                page = MAINTENANCE_HTML.replace(b"<footer>", notice.encode() + b"<footer>")
                self.assertEqual(self.fetch_with(Response(page, "text/html"), expected_format="html")[0], page)

    def test_unexpected_success_status_and_final_origin_are_refused_unread(self):
        for status, url, reason in ((204, "https://www.kyobo.com/final", "unexpected_status"),
                                    (206, "https://www.kyobo.com/final", "unexpected_status"),
                                    (200, "https://example.org/final", "redirect_disallowed"),
                                    (200, "https://www.kbinsure.co.kr/final", "redirect_disallowed"),
                                    (200, "http://www.kyobo.com/final", "redirect_disallowed")):
            with self.subTest(status=status, url=url):
                response = Response(PDF, url=url, status=status)
                with self.assertRaisesRegex(vs.FetchRejected, reason):
                    self.fetch_with(response)
                self.assertEqual(response.read_sizes, [])

    def test_size_limit_is_bounded_with_missing_false_or_malformed_length(self):
        for length in (None, 1, "invalid"):
            with self.subTest(length=length):
                response = Response(PDF * 20, length=length)
                with self.assertRaises(vs.FetchTooLarge):
                    self.fetch_with(response, max_bytes=10)
                self.assertEqual(sum(response.read_sizes), 11)

    def test_ambiguous_framing_does_not_start_a_stream(self):
        for key, value in (("Content-Length", "2"), ("Transfer-Encoding", "chunked"),
                           ("Content-Encoding", "gzip")):
            response = Response(PDF, length=len(PDF))
            response.headers[key] = value
            with self.subTest(key=key), self.assertRaises(vs.FetchRejected):
                self.fetch_with(response)
            self.assertEqual(response.read_sizes, [])

    def test_size_limit_cannot_be_disabled_or_raised(self):
        for cap in (0, -1, True, vs.MAX_FETCH_BYTES + 1):
            with self.subTest(cap=cap), mock.patch.object(vs.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    vs.fetch("https://www.kyobo.com/start", max_bytes=cap)
                run.assert_not_called()

    def test_default_cap_rejects_declared_oversize_without_reading(self):
        self.assertEqual(vs.MAX_FETCH_BYTES, 256 * 1024 * 1024)
        response = Response(PDF, length=vs.MAX_FETCH_BYTES + 1)
        with self.assertRaises(vs.FetchTooLarge):
            self.fetch_with(response)
        self.assertEqual(response.read_sizes, [])

    def test_streaming_cap_applies_across_multiple_chunks(self):
        cap = 1024 * 1024 + len(PDF)
        response = Response(PDF + b"x" * (cap + 100))
        with self.assertRaises(vs.FetchTooLarge):
            self.fetch_with(response, max_bytes=cap)
        self.assertEqual(response.read_sizes, [1024 * 1024, len(PDF) + 1])
        self.assertEqual(sum(response.read_sizes), cap + 1)

    def test_unsupported_expectation_never_opens(self):
        with mock.patch.object(vs.subprocess, "run") as run:
            with self.assertRaisesRegex(vs.FetchRejected, "unsupported_format"):
                vs.fetch("https://www.kyobo.com/start", expected_format="unknown")
            run.assert_not_called()

    def test_invalid_attempt_count_never_opens(self):
        for attempts in (0, -1, True):
            with self.subTest(attempts=attempts), mock.patch.object(vs.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    vs.fetch("https://www.kyobo.com/start", attempts=attempts)
                run.assert_not_called()

    def test_network_failures_are_retried_but_http_errors_are_not(self):
        opener = mock.Mock()
        opener.open.side_effect = [urllib.error.URLError("offline"), Response(PDF)]
        with mock.patch.object(vs.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(vs.time, "sleep") as sleep:
            self.assertEqual(vs._fetch_https("https://www.kyobo.com/start")[0], PDF)
        self.assertEqual(opener.open.call_count, 2)
        self.assertTrue(all(c.kwargs["timeout"] == vs.FETCH_SOCKET_TIMEOUT_SECONDS
                            for c in opener.open.call_args_list))
        sleep.assert_called_once_with(2)
        opener.reset_mock()
        opener.open.side_effect = urllib.error.HTTPError("https://www.kyobo.com/start", 403, "denied", {}, None)
        with mock.patch.object(vs.urllib.request, "build_opener", return_value=opener), \
                mock.patch.object(vs.time, "sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                vs._fetch_https("https://www.kyobo.com/start")
        opener.open.assert_called_once()
        sleep.assert_not_called()


class DetectLocalHTTPS(unittest.TestCase):
    # The redirect and final header delays each fit within the deadline. Their sum
    # exceeds it, with room before the second request for startup and both TLS connections.
    REDIRECT_DEADLINE_SECONDS = 5
    REDIRECT_DELAY_SECONDS = 2
    FINAL_HEADERS_DELAY_SECONDS = 4

    def setUp(self):
        # Loopback hosts are admitted only in this isolated test registry.
        policy_dir = tempfile.TemporaryDirectory()
        self.addCleanup(policy_dir.cleanup)
        self.policy = Path(policy_dir.name) / "hosts.json"
        self.policy.write_text(json.dumps({"hosts": ["127.0.0.1", "localhost"]}))
        patch = mock.patch.object(vs, "SOURCE_HOST_REGISTRY", self.policy)
        patch.start()
        self.addCleanup(patch.stop)

    @classmethod
    def setUpClass(cls):
        cls.requests = []
        cls.drip_started = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                cls.requests.append(self.path)
                if self.path == "/disconnect":
                    self.close_connection = True
                    return
                if self.path in ("/slow-redirect", "/slow-redirect-then-pdf"):
                    time.sleep(cls.REDIRECT_DELAY_SECONDS)
                if self.path == "/slow-pdf":
                    time.sleep(cls.FINAL_HEADERS_DELAY_SECONDS)
                targets = {"/start": "/middle", "/middle": "/document?edition=2",
                           "/slow-redirect": "/drip",
                           "/slow-redirect-then-pdf": "/slow-pdf",
                           "/redirect-body": "/document", "/chain-external": "/external",
                           "/relative-external": f"//localhost:{self.server.server_port}/must-not-fetch",
                           "/robots-redirect": "https://pub.insure.or.kr/must-not-fetch",
                           "/denied-start": "/denied",
                           "/downgrade": f"http://127.0.0.1:{self.server.server_port}/must-not-fetch",
                           "/external": f"http://localhost:{self.server.server_port}/must-not-fetch",
                           "/loop": "/loop"}
                if self.path in targets:
                    self.send_response(302)
                    self.send_header("Location", targets[self.path])
                    if self.path == "/redirect-body":
                        # Never send this body: following the redirect must not wait
                        # for or buffer its declared bytes, even at the default cap.
                        self.send_header("Content-Length", str(vs.MAX_FETCH_BYTES + 1))
                    self.end_headers()
                    return
                mime, body = {
                    "/waf": ("text/html", WAF),
                    "/public-maintenance": ("text/html", MAINTENANCE_HTML),
                    "/geo-block-cp949": ("text/html", GEO_BLOCK_CP949),
                    "/geo-block-scan-boundary": ("text/html", GEO_BLOCK_SCAN_BOUNDARY),
                    "/outage": ("text/html", OUTAGE),
                    "/geo-block": ("text/html", GEO_BLOCK),
                    "/geo-block-plain": ("text/html; charset=utf-8", GEO_BLOCK_PLAIN),
                    "/geo-block-button-html": ("text/html; charset=utf-8", GEO_BLOCK_BUTTON_HTML),
                    "/geo-block-button-xhtml": ("application/xhtml+xml; charset=utf-8", GEO_BLOCK_BUTTON_XHTML),
                    "/geo-block-euckr-cut": ("text/html", GEO_BLOCK_EUCKR_CUT),
                    "/notice": ("text/html", RECORDED_NOTICE),
                    "/public": ("text/html", HTML),
                    "/public-xhtml": ("application/xhtml+xml; charset=utf-8", XHTML),
                    "/disclosure-footer-link": ("text/html; charset=utf-8", DISCLOSURE_FOOTER_LINK),
                    "/missing-mime": (None, HTML),
                    "/duplicate-mime": ("text/html", HTML),
                    "/comma-mime": ("text/html; charset=utf-8, application/xml", HTML),
                    "/fake-html": ("text/html", b"<error>Temporary response</error>"),
                    "/xml-error-xhtml": ("application/xhtml+xml", XML_ERROR_BODY),
                    "/fake-pdf": ("application/pdf", WAF),
                    "/header-only-pdf": ("application/pdf", b"%PDF-1.7\n"),
                    "/fake-eof-pdf": ("application/pdf", b"%PDF-1.7\nnew disclosure bytes\n%%EOF"),
                    "/pdf15-corrupt-catalog": ("application/pdf", PDF15_CORRUPT_CATALOG),
                    "/pdf15-corrupt-zlib": ("application/pdf", PDF15_CORRUPT_ZLIB),
                    "/pdf-escaped-catalog": ("application/pdf", PDF_ESCAPED_CATALOG),
                }.get(self.path, ("application/pdf", PDF))
                if self.path == "/drip":
                    # Four seconds of body data fits by itself, but follows a two-second redirect.
                    body = PDF.ljust(100)
                self.send_response(403 if self.path == "/denied" else 200)
                if mime is not None:
                    self.send_header("Content-Type", mime)
                if self.path == "/duplicate-mime":
                    self.send_header("Content-Type", "application/xml")
                if self.path == "/declared-large":
                    self.send_header("Content-Length", "100000")
                elif self.path != "/streamed-large":
                    self.send_header("Content-Length", str(len(body)))
                try:
                    self.end_headers()
                    if self.path == "/drip":
                        for value in body:
                            self.wfile.write(bytes([value]))
                            cls.drip_started.set()
                            time.sleep(0.04)
                    else:
                        self.wfile.write(body)
                except (ConnectionError, ssl.SSLError):
                    if self.path not in ("/drip", "/slow-pdf"):
                        raise

        # Ephemeral test certificate, trusted only by this test's HTTPS client.
        # Production fetch keeps urllib's normal certificate verification enabled.
        cert_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cert_dir.cleanup)
        cert = cls.cert = Path(cert_dir.name) / "cert.pem"
        key = Path(cert_dir.name) / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", str(key), "-out", str(cert), "-days", "1",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost"],
                       check=True, capture_output=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.socket = context.wrap_socket(cls.server.socket, server_side=True)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()
        cls.origin = f"https://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def run_detect(self, root, path, fmt="text_pdf", cap=vs.MAX_FETCH_BYTES, baseline="0" * 64):
        report = root / "report.json"
        argv = ["verify_sources.py", "detect", "--raw", (root / "archive").as_uri(),
                "--out", str(root / "downloads"), "--archive-new", "--report", str(report)]
        row = {"sample_id": "source", "url": self.origin + path, "format": fmt,
               "cache_path": "source/document", "sha256": baseline}
        bounded_fetch = functools.partial(vs.fetch, max_bytes=cap)
        run = subprocess.run
        self.worker_timeouts = []

        def run_worker(command, **kwargs):
            self.assertEqual(command, [sys.executable, "-I", str(Path(vs.__file__).resolve()), "--fetch-worker"])
            # Start the real worker code with a test-only registry and TLS trust root.
            script = ("import sys; from pathlib import Path; "
                      "sys.path.insert(0, sys.argv[1]); import verify_sources as vs; "
                      "vs.SOURCE_HOST_REGISTRY = Path(sys.argv[2]); "
                      "vs.SOURCE_RESPONSE_REGISTRY = Path(sys.argv[3]); "
                      "vs._fetch_worker(sys.stdin.buffer, sys.stdout.buffer)")
            try:
                return run([sys.executable, "-I", "-c", script, str(vs.ROOT / "tools"), str(self.policy),
                            str(vs.SOURCE_RESPONSE_REGISTRY)], **kwargs)
            except subprocess.TimeoutExpired:
                self.worker_timeouts.append(kwargs["timeout"])
                raise

        with mock.patch.object(vs, "rows", return_value=[row]), \
                mock.patch.object(vs, "fetch", bounded_fetch), \
                mock.patch.object(vs.subprocess, "run", side_effect=run_worker), \
                mock.patch.object(vs, "tool_version", return_value=None), \
                mock.patch.object(vs.shutil, "which", return_value="pdftotext"), \
                mock.patch.dict("os.environ", {"SSL_CERT_FILE": str(self.cert), "no_proxy": "127.0.0.1,localhost"}), \
                mock.patch.object(sys, "argv", argv), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            code = vs.main()
        return code, json.loads(report.read_text())["results"][0]

    def test_deadline_covers_redirect_then_continuously_streamed_body(self):
        deadline = self.REDIRECT_DEADLINE_SECONDS
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "FETCH_DEADLINE_SECONDS", deadline):
            root = Path(d)
            self.drip_started.clear()
            start = time.monotonic()
            before = len(self.requests)
            code, result = self.run_detect(root, "/slow-redirect")
            self.assertLess(time.monotonic() - start, deadline + 2)
            self.assertEqual(self.requests[before:], ["/slow-redirect", "/drip"])
            self.assertTrue(self.drip_started.is_set())
            # Observe expiration at the fetch boundary. Report generation has its own tool calls.
            self.assertEqual(self.worker_timeouts, [deadline])
            self.assertEqual((code, result["status"]), (1, "fetch_failed"))
            self.assertTrue(result["detail"].startswith("deadline_exceeded:"), result)
            self.assertFalse((root / "downloads").exists())
            self.assertFalse((root / "archive").exists())

    def test_deadline_includes_retry_backoff(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "FETCH_DEADLINE_SECONDS", 1.5):
            before = len(self.requests)
            code, result = self.run_detect(Path(d), "/disconnect")
            self.assertEqual((code, result["status"]), (1, "fetch_failed"))
            self.assertTrue(result["detail"].startswith("deadline_exceeded:"), result)
            self.assertEqual(self.requests[before:], ["/disconnect"])

    def test_redirect_does_not_reset_deadline_for_final_response_headers(self):
        deadline = self.REDIRECT_DEADLINE_SECONDS
        with tempfile.TemporaryDirectory() as d, mock.patch.object(vs, "FETCH_DEADLINE_SECONDS", deadline):
            root = Path(d)
            before = len(self.requests)
            code, result = self.run_detect(root, "/slow-redirect-then-pdf")
            self.assertEqual((code, result["status"]), (1, "fetch_failed"))
            self.assertTrue(result["detail"].startswith("deadline_exceeded:"), result)
            self.assertEqual(self.requests[before:], ["/slow-redirect-then-pdf", "/slow-pdf"])
            self.assertFalse((root / "downloads").exists())
            self.assertFalse((root / "archive").exists())

    def test_redirect_chain_records_final_url_in_report_and_actual_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            code, result = self.run_detect(root, "/start")
            self.assertEqual((code, result["status"]), (0, "changed"))
            self.assertEqual(result["requested_url"], self.origin + "/start")
            self.assertEqual(result["url"], self.origin + "/document?edition=2")
            self.assertEqual(result["final_url"], result["url"])
            self.assertEqual((root / "downloads/source/document").read_bytes(), PDF)
            observation = json.loads((root / "archive" / result["observation"]).read_text())
            self.assertEqual(observation["url"], result["final_url"])
            self.assertEqual(observation["final_url"], result["final_url"])
            self.assertEqual(observation["requested_url"], result["requested_url"])
            self.assertEqual((root / "archive" / observation["object_key"]).read_bytes(), PDF)

    def test_initial_http_url_fails_without_request_cache_or_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            before = list(self.requests)
            with mock.patch.object(self, "origin", self.origin.replace("https:", "http:")):
                code, result = self.run_detect(root, "/document")
            self.assertEqual((code, result["status"]), (1, "fetch_failed"))
            self.assertTrue(result["detail"].startswith("url_disallowed"), result)
            self.assertEqual(self.requests, before)
            self.assertFalse((root / "downloads").exists())
            self.assertFalse((root / "archive").exists())

    def test_unregistered_initial_url_and_file_fail_without_request_or_writes(self):
        for origin in (self.origin, "file:///must-not-read", "ftp://127.0.0.1"):
            with self.subTest(origin=origin), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                before = list(self.requests)
                with mock.patch.object(self, "origin", origin), mock.patch.object(
                        vs, "SOURCE_HOST_REGISTRY", vs.ROOT / "data/registry/source_fetch_hosts.json"):
                    code, result = self.run_detect(root, "/document")
                self.assertEqual((code, result["status"]), (1, "fetch_failed"))
                self.assertTrue(result["detail"].startswith("url_disallowed"), result)
                self.assertEqual(self.requests, before)
                self.assertFalse((root / "downloads").exists())
                self.assertFalse((root / "archive").exists())
                self.assertNotIn("sha256_now", result)

    def test_redirected_http_error_records_final_url_without_archiving(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            code, result = self.run_detect(root, "/denied-start")
            self.assertEqual((code, result["status"]), (1, "fetch_failed"))
            self.assertEqual(result["requested_url"], self.origin + "/denied-start")
            self.assertEqual(result["url"], self.origin + "/denied")
            self.assertEqual(result["final_url"], result["url"])
            self.assertFalse((root / "downloads").exists())
            self.assertEqual(list((root / "archive").rglob("*")), [])

    def test_redirect_body_is_ignored_and_only_final_document_is_archived(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            code, result = self.run_detect(root, "/redirect-body", cap=len(PDF))
            self.assertEqual((code, result["status"]), (0, "changed"))
            self.assertEqual(result["final_url"], self.origin + "/document")
            self.assertEqual((root / "downloads/source/document").read_bytes(), PDF)
            observation = json.loads((root / "archive" / result["observation"]).read_text())
            self.assertEqual(observation["bytes"], len(PDF))
            self.assertEqual((root / "archive" / observation["object_key"]).read_bytes(), PDF)

    def test_rejected_fetch_never_changes_cache_or_permanent_archive(self):
        for path, fmt, cap, reason in (
            ("/external", "text_pdf", vs.MAX_FETCH_BYTES, "redirect_disallowed"),
            ("/chain-external", "text_pdf", vs.MAX_FETCH_BYTES, "redirect_disallowed"),
            ("/relative-external", "text_pdf", vs.MAX_FETCH_BYTES, "redirect_disallowed"),
            ("/robots-redirect", "text_pdf", vs.MAX_FETCH_BYTES, "robots_disallow"),
            ("/downgrade", "text_pdf", vs.MAX_FETCH_BYTES, "redirect_disallowed"),
            ("/loop", "text_pdf", vs.MAX_FETCH_BYTES, "HTTPError"),
            ("/waf", "text_pdf", vs.MAX_FETCH_BYTES, "content_type_mismatch"),
            ("/waf", "html", vs.MAX_FETCH_BYTES, "block_page"),
            ("/geo-block-cp949", "html", vs.MAX_FETCH_BYTES, "block_page: geographic access restriction"),
            ("/geo-block-scan-boundary", "html", vs.MAX_FETCH_BYTES, "block_page: geographic access restriction"),
            ("/outage", "html", vs.MAX_FETCH_BYTES, "block_page: service interruption"),
            ("/geo-block", "html", vs.MAX_FETCH_BYTES, "block_page"),
            ("/geo-block-plain", "html", vs.MAX_FETCH_BYTES, "block_page"),
            ("/geo-block-button-html", "html", vs.MAX_FETCH_BYTES, "block_page"),
            ("/geo-block-button-xhtml", "html", vs.MAX_FETCH_BYTES, "block_page"),
            ("/geo-block-euckr-cut", "html", vs.MAX_FETCH_BYTES, "block_page"),
            ("/missing-mime", "html", vs.MAX_FETCH_BYTES, "content_type_mismatch"),
            ("/duplicate-mime", "html", vs.MAX_FETCH_BYTES, "content_type_mismatch"),
            ("/comma-mime", "html", vs.MAX_FETCH_BYTES, "content_type_mismatch"),
            ("/fake-html", "html", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/xml-error-xhtml", "html", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/fake-pdf", "scanned_pdf", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/header-only-pdf", "text_pdf", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/fake-eof-pdf", "text_pdf", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/pdf15-corrupt-catalog", "text_pdf", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/pdf15-corrupt-zlib", "text_pdf", vs.MAX_FETCH_BYTES, "wrong_signature"),
            ("/declared-large", "text_pdf", 10, "too_large"),
            ("/streamed-large", "text_pdf", 10, "too_large"),
        ):
            with self.subTest(path=path, fmt=fmt), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                dest = root / "downloads/source/document"
                dest.parent.mkdir(parents=True)
                dest.write_bytes(b"prior cached document")
                marker = root / "archive/untouched"
                marker.parent.mkdir()
                marker.write_bytes(b"prior archive")
                before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
                request_start = len(self.requests)
                code, result = self.run_detect(root, path, fmt, cap)
                self.assertEqual((code, result["status"]), (1, "fetch_failed"))
                self.assertTrue(result["detail"].startswith(reason), result)
                self.assertEqual(result["baseline_sha256"], "0" * 64)
                if reason.partition(":")[0] in ("content_type_mismatch", "block_page", "wrong_signature", "too_large"):
                    self.assertEqual(result["final_url"], self.origin + path)
                if reason.startswith("block_page:"):
                    self.assertEqual(self.requests[request_start:], [path])
                if path in ("/geo-block", "/geo-block-plain", "/geo-block-button-html",
                            "/geo-block-button-xhtml", "/geo-block-euckr-cut",
                            "/missing-mime", "/duplicate-mime", "/comma-mime",
                            "/fake-html", "/xml-error-xhtml", "/header-only-pdf",
                            "/fake-eof-pdf", "/pdf15-corrupt-catalog", "/pdf15-corrupt-zlib"):
                    self.assertEqual(self.requests.count(path), 1)
                for key in ("sha256_now", "archived_object", "observation"):
                    self.assertNotIn(key, result)
                after = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
                         if p.is_file() and p.name != "report.json"}
                self.assertEqual(before, after)
        self.assertNotIn("/must-not-fetch", self.requests)

    def test_block_pages_are_rejected_even_if_the_baseline_matches(self):
        for path, body in (("/geo-block-cp949", GEO_BLOCK_CP949), ("/outage", OUTAGE)):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                baseline = vs.sa.sha256_bytes(body)
                code, result = self.run_detect(root, path, "html", baseline=baseline)
                self.assertEqual((code, result["status"]), (1, "fetch_failed"))
                self.assertEqual(result["baseline_sha256"], baseline)
                self.assertTrue(result["detail"].startswith("block_page:"), result)
                self.assertNotIn("sha256_now", result)
                self.assertFalse((root / "downloads").exists())
                self.assertEqual(list((root / "archive").rglob("*")), [])

    def test_recorded_200_notices_are_rejected_even_when_baseline_matches(self):
        good_digest, notice_digest = map(vs.sa.sha256_bytes, (HTML, RECORDED_NOTICE))
        for status in ("200_geoblock_notice", "200_service_outage_notice"):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                registry = root / "sources.csv"
                with registry.open("w", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(["http_status", "sha256"])
                    writer.writerow([status, notice_digest])
                    writer.writerow(["200", good_digest])
                with mock.patch.object(vs, "SOURCE_RESPONSE_REGISTRY", registry):
                    code, good = self.run_detect(root, "/public", "html")
                    self.assertEqual((code, good["status"]), (0, "changed"))
                    observation = json.loads((root / "archive" / good["observation"]).read_text())
                    self.assertEqual(observation["sha256"], good_digest)
                    self.assertEqual((root / "archive" / observation["object_key"]).read_bytes(), HTML)
                    before = {p: p.read_bytes() for p in (root / "archive").rglob("*") if p.is_file()}

                    code, rejected = self.run_detect(root, "/notice", "html", baseline=notice_digest)
                    self.assertEqual((code, rejected["status"]), (1, "fetch_failed"))
                    self.assertEqual(rejected["detail"], "block_page: matches a recorded HTTP 200 notice")
                    self.assertEqual(rejected["baseline_sha256"], notice_digest)
                    self.assertEqual(rejected["final_url"], self.origin + "/notice")
                    self.assertNotIn("sha256_now", rejected)
                    self.assertNotIn("observation", rejected)
                    self.assertEqual((root / "downloads/source/document").read_bytes(), HTML)
                    after = {p: p.read_bytes() for p in (root / "archive").rglob("*") if p.is_file()}
                    self.assertEqual(after, before)

    def test_admitted_pdf_unchanged_and_public_html_still_archive(self):
        for path, fmt, body in (("/document", "text_pdf", PDF),
                                ("/pdf-escaped-catalog", "text_pdf", PDF_ESCAPED_CATALOG),
                                ("/public", "html", HTML),
                                ("/public-maintenance", "html", MAINTENANCE_HTML),
                                ("/public-xhtml", "html", XHTML),
                                ("/disclosure-footer-link", "html", DISCLOSURE_FOOTER_LINK)):
            with self.subTest(path=path, fmt=fmt), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                code, result = self.run_detect(root, path, fmt, baseline=vs.sa.sha256_bytes(body))
                self.assertEqual((code, result["status"]), (0, "unchanged_bytes"))
                self.assertEqual((root / "downloads/source/document").read_bytes(), body)
                self.assertIn("observation", result)
                observation = json.loads((root / "archive" / result["observation"]).read_text())
                self.assertEqual((root / "archive" / observation["object_key"]).read_bytes(), body)

    def test_changed_public_html_with_maintenance_link_is_archived_as_new_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            baseline = vs.sa.sha256_bytes(MAINTENANCE_HTML.replace(b"123", b"122"))
            code, result = self.run_detect(root, "/public-maintenance", "html", baseline=baseline)
            self.assertEqual((code, result["status"]), (0, "changed"))
            self.assertEqual(result["sha256_now"], vs.sa.sha256_bytes(MAINTENANCE_HTML))
            self.assertEqual((root / "downloads/source/document").read_bytes(), MAINTENANCE_HTML)
            observation = json.loads((root / "archive" / result["observation"]).read_text())
            self.assertEqual(observation["detect_status"], "changed")
            self.assertEqual((root / "archive" / observation["object_key"]).read_bytes(), MAINTENANCE_HTML)


if __name__ == "__main__":
    unittest.main()
