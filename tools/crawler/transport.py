"""Transport layer: the only crawler code that can open a socket.

Transport.request(url, headers, timeout, max_bytes) -> Response(status, headers, body_iter).
UrllibTransport (stdlib) rules:
- any non-loopback host is refused BEFORE a socket is opened unless config.network_enabled is true AND
  the environment has ONJEON_CRAWLER_ALLOW_NETWORK=1. Loopback means a literal 127.0.0.0/8 or ::1
  address (no DNS lookup is ever needed to decide).
- the only headers sent are User-Agent (the configured honest one), Accept, and the conditional headers
  If-None-Match / If-Modified-Since; anything else a caller passes is an error, never silently sent.
- redirects are NOT followed: a 3xx is returned and the caller validates the target (same host).
  Non-2xx statuses are returned as responses, not raised.
- environment proxies are ignored (an explicit empty proxy handler); there is no proxy support.
- the body is streamed in bounded chunks and never exceeds max_bytes (BodyTooLargeError).
- a response header section must have valid RFC 9112 status and header field lines and end with a
  blank line before any status is returned; leading and trailing OWS are trimmed from field values.
- invalid body framing (including Content-Length or Transfer-Encoding on 1xx/204 responses) and
  length mismatches fail the stream (BodyFramingError).
"""
import abc
import email.utils
import http.client
import ipaddress
import math
import os
import re
import urllib.request
from dataclasses import dataclass, field
from datetime import timezone
from typing import Callable, Iterator, Mapping, Optional
from urllib.parse import urlsplit

from .config import CrawlerConfig
from .useragent import build_user_agent

ENV_ALLOW_NETWORK = "ONJEON_CRAWLER_ALLOW_NETWORK"
CHUNK_BYTES = 64 * 1024
ALLOWED_REQUEST_HEADERS = frozenset({"accept", "if-none-match", "if-modified-since"})
DEFAULT_ACCEPT = "*/*"


class TransportError(Exception):
    pass


class NetworkDisabledError(TransportError):
    """A non-loopback request was refused before any socket was opened."""


class RefusedRequestError(TransportError):
    """The request itself is refused before any socket opens (bad URL, credentials, scheme)."""


class BodyTooLargeError(TransportError):
    """The body exceeded max_bytes; no byte beyond the cap was yielded."""


class BodyFramingError(TransportError):
    """The response body has invalid framing or does not match its declared length."""


@dataclass
class Response:
    status: int
    headers: Mapping[str, str]
    body_iter: Iterator[bytes]
    _close: Optional[Callable[[], None]] = field(default=None, repr=False)

    def __post_init__(self):
        self.headers = {str(k).lower(): str(v) for k, v in dict(self.headers).items()}

    def close(self) -> None:
        close, self._close = self._close, None
        if close:
            close()
        closer = getattr(self.body_iter, "close", None)
        if closer:
            closer()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Transport(abc.ABC):
    @abc.abstractmethod
    def request(self, url: str, headers: Optional[Mapping[str, str]], timeout: float, max_bytes: int) -> Response:
        """GET url. Never follows redirects. body_iter yields at most max_bytes in total."""


def retry_after_until(value: Optional[str], now: float) -> Optional[float]:
    """Return the deadline from a Retry-After delay in seconds or HTTP date."""
    if not value:
        return None
    value = value.strip()
    try:
        if value.isascii() and value.isdigit():
            return now + int(value)
        date = email.utils.parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def is_loopback_host(host: Optional[str]) -> bool:
    if not host:
        return False
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _split(url: str):
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise RefusedRequestError("malformed URL") from None
    if parts.scheme not in ("http", "https") or not host:
        raise RefusedRequestError("only absolute http(s) URLs are supported")
    if parts.username is not None or parts.password is not None:
        raise RefusedRequestError("URLs with credentials are refused")
    return parts, host


_TOKEN = rb"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
_QUOTED_STRING = rb'"(?:[\t \x21\x23-\x5b\x5d-\x7e\x80-\xff]|\\[\t \x21-\x7e\x80-\xff])*"'
_CHUNK_EXT = (
    rb"(?:[ \t]*;[ \t]*" + _TOKEN
    + rb"(?:[ \t]*=[ \t]*(?:" + _TOKEN + rb"|" + _QUOTED_STRING + rb"))?)*"
)
_CHUNK_SIZE_LINE_RE = re.compile(rb"([0-9A-Fa-f]+)" + _CHUNK_EXT)
_FIELD_LINE_RE = re.compile(_TOKEN + rb":[\t \x21-\x7e\x80-\xff]*")
_STATUS_LINE_RE = re.compile(rb"(HTTP/[0-9]\.[0-9]) ([1-9][0-9]{2})(?: ([\t \x21-\x7e\x80-\xff]*))?")
_MAX_INTERIM_RESPONSES = 16


class _CompleteHTTPResponse(http.client.HTTPResponse):
    def _read_status(self):
        line = self.fp.readline(http.client._MAXLINE + 1)
        if len(line) > http.client._MAXLINE:
            self._close_conn()
            raise http.client.LineTooLong("status line")
        if not line:
            self._close_conn()
            raise http.client.RemoteDisconnected("Remote end closed connection without response")
        if not line.endswith(b"\n"):
            self._close_conn()
            raise http.client.BadStatusLine(line.decode("iso-8859-1"))
        raw = line[:-2] if line.endswith(b"\r\n") else line[:-1]
        match = _STATUS_LINE_RE.fullmatch(raw)
        if match is None:
            self._close_conn()
            raise http.client.BadStatusLine(line.decode("iso-8859-1"))
        version = match.group(1).decode("ascii")
        status = int(match.group(2))
        reason = (match.group(3) or b"").decode("iso-8859-1").strip(" \t")
        return version, status, reason

    def _read_headers_strict(self) -> http.client.HTTPMessage:
        # RFC 9112 §5.1: validate every field-line and trim leading/trailing OWS from values so
        # malformed lines can never hide later headers and legal OWS never breaks framing checks.
        headers = http.client.HTTPMessage()
        for _ in range(http.client._MAXHEADERS + 1):
            line = self.fp.readline(http.client._MAXLINE + 1)
            if len(line) > http.client._MAXLINE:
                self._close_conn()
                raise http.client.LineTooLong("header line")
            if line in (b"\r\n", b"\n"):
                return headers
            if not line.endswith(b"\n"):
                self._close_conn()
                raise http.client.HTTPException("incomplete response headers")
            raw = line[:-2] if line.endswith(b"\r\n") else line[:-1]
            if _FIELD_LINE_RE.fullmatch(raw) is None:
                self._close_conn()
                raise http.client.HTTPException("malformed response header")
            name, value = raw.split(b":", 1)
            headers[name.decode("ascii")] = value.decode("iso-8859-1").strip(" \t")
        self._close_conn()
        raise http.client.HTTPException(f"got more than {http.client._MAXHEADERS} headers")

    def begin(self) -> None:
        if self.headers is not None:
            return

        for _ in range(_MAX_INTERIM_RESPONSES):
            version, status, reason = self._read_status()
            if status != http.client.CONTINUE:
                break
            skipped = self._read_headers_strict()
            if skipped.get("content-length") is not None or skipped.get("transfer-encoding") is not None:
                self._close_conn()
                raise http.client.HTTPException("invalid framing header in 100 Continue response")
        else:
            self._close_conn()
            raise http.client.HTTPException("too many 100 Continue responses")

        self.code = self.status = status
        self.reason = reason
        if version in ("HTTP/1.0", "HTTP/0.9"):
            self.version = 10
        elif version.startswith("HTTP/1."):
            self.version = 11
        else:
            self._close_conn()
            raise http.client.UnknownProtocol(version)

        self.headers = self.msg = self._read_headers_strict()

        te_values = self.headers.get_all("transfer-encoding")
        if te_values and len(te_values) == 1 and te_values[0].lower() == "chunked":
            self.chunked = True
            self.chunk_left = None
        else:
            self.chunked = False

        self.will_close = self._check_close()

        self.length = None
        cl_values = self.headers.get_all("content-length")
        if cl_values and not self.chunked:
            try:
                self.length = _declared_length(", ".join(cl_values))
            except BodyFramingError:
                self.length = None

        if (status == http.client.NO_CONTENT or status == http.client.NOT_MODIFIED or
                100 <= status < 200 or self._method == "HEAD"):
            self.chunked = False
            self.length = 0

        if not self.will_close and not self.chunked and self.length is None:
            self.will_close = True

    def _get_chunk_left(self):
        # http.client discards the two bytes after each data chunk without checking for CRLF.
        chunk_left = self.chunk_left
        if not chunk_left:
            if chunk_left is not None:
                try:
                    crlf = self._safe_read(2)
                except http.client.IncompleteRead:
                    self._close_conn()
                    raise BodyFramingError("incomplete chunk terminator") from None
                if crlf != b"\r\n":
                    self._close_conn()
                    raise BodyFramingError("invalid chunk terminator")
            chunk_left = self._read_next_chunk_size()
            if chunk_left == 0:
                self._read_and_discard_trailer()
                self._close_conn()
                chunk_left = None
            self.chunk_left = chunk_left
        return chunk_left

    def _read_next_chunk_size(self) -> int:
        # RFC 9112 §7.1: chunk-size [ chunk-ext ] CRLF with 1*HEXDIG (reject bare LF, signs, 0x, _).
        line = self.fp.readline(http.client._MAXLINE + 1)
        if len(line) > http.client._MAXLINE:
            self._close_conn()
            raise BodyFramingError("chunk size line too long")
        if not line.endswith(b"\r\n"):
            self._close_conn()
            raise BodyFramingError("invalid chunk size line")
        match = _CHUNK_SIZE_LINE_RE.fullmatch(line[:-2])
        if match is None:
            self._close_conn()
            raise BodyFramingError("invalid chunk size")
        digits = match.group(1).lstrip(b"0") or b"0"
        return int(digits, 16) if len(digits) <= 15 else 1 << 62

    def _read_and_discard_trailer(self) -> None:
        # RFC 9112 §7.1: *( field-line CRLF ) CRLF. http.client tolerates EOF and malformed trailers.
        for _ in range(http.client._MAXHEADERS + 1):
            line = self.fp.readline(http.client._MAXLINE + 1)
            if len(line) > http.client._MAXLINE:
                self._close_conn()
                raise BodyFramingError("chunked trailer line too long")
            if line == b"\r\n":
                return
            if not line.endswith(b"\r\n") or _FIELD_LINE_RE.fullmatch(line[:-2]) is None:
                self._close_conn()
                raise BodyFramingError("invalid chunked trailer section")
        self._close_conn()
        raise BodyFramingError("too many chunked trailer lines")


class _HTTPConnection(http.client.HTTPConnection):
    response_class = _CompleteHTTPResponse


class _HTTPSConnection(http.client.HTTPSConnection):
    response_class = _CompleteHTTPResponse


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTPConnection, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPSConnection, req, context=self._context)


def _build_opener() -> urllib.request.OpenerDirector:
    """Minimal opener: no env proxies, no redirect handler, no error processor (3xx/4xx/5xx come back as
    responses), no file/ftp/data handlers, no default User-agent."""
    opener = urllib.request.OpenerDirector()
    opener.add_handler(urllib.request.ProxyHandler({}))
    opener.add_handler(_HTTPHandler())
    opener.add_handler(_HTTPSHandler())
    opener.addheaders = []
    return opener


class UrllibTransport(Transport):
    def __init__(self, config: CrawlerConfig):
        self._config = config
        self.user_agent = build_user_agent(config)  # raises when contact is empty / browser-like
        self._opener = _build_opener()

    def check_destination(self, url: str) -> None:
        """Raise NetworkDisabledError unless the URL may be requested. Opens no socket."""
        _, host = _split(url)
        if is_loopback_host(host):
            return
        if not self._config.network_enabled:
            raise NetworkDisabledError("network access is disabled in the crawler config")
        if os.environ.get(ENV_ALLOW_NETWORK) != "1":
            raise NetworkDisabledError(f"network access needs {ENV_ALLOW_NETWORK}=1 in the environment")

    def build_headers(self, headers: Optional[Mapping[str, str]]) -> dict:
        out = {"User-Agent": self.user_agent, "Accept": DEFAULT_ACCEPT}
        for name, value in (headers or {}).items():
            low = str(name).lower()
            if low not in ALLOWED_REQUEST_HEADERS:
                raise ValueError(f"header not allowed: {name}")
            if not isinstance(value, str) or any(c in value for c in "\r\n\x00"):
                raise ValueError(f"bad header value for {name}")
            out["Accept" if low == "accept" else name] = value
        return out

    def request(self, url: str, headers: Optional[Mapping[str, str]], timeout: float, max_bytes: int) -> Response:
        self.check_destination(url)
        req_headers = self.build_headers(headers)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be a positive number")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 0 < max_bytes <= self._config.object_cap_bytes:
            raise ValueError("max_bytes must be between 1 and config.object_cap_bytes")
        req = urllib.request.Request(url, headers=req_headers, method="GET")
        try:
            resp = self._opener.open(req, timeout=timeout)
        except (OSError, http.client.HTTPException) as e:  # URLError, timeouts, TLS failures
            detail = type(e).__name__
            inner = getattr(e, "reason", None)  # URLError wraps the real OSError
            if isinstance(inner, OSError):
                detail = f"{detail}({type(inner).__name__})"
            raise TransportError(f"request failed: {detail}") from None
        hdrs = {}
        for k, v in resp.headers.items():
            k = k.lower()
            v = v.strip(" \t")
            hdrs[k] = f"{hdrs[k]}, {v}" if k in hdrs else v
        return Response(resp.status, hdrs, _stream(resp, hdrs, max_bytes), resp.close)


def _declared_length(value: Optional[str]) -> Optional[int]:
    """RFC 9112 allows repeated Content-Length values only when all are valid and equal."""
    if value is None:
        return None
    values = [part.strip(" \t") for part in value.split(",")]
    if any(not (part.isascii() and part.isdigit()) for part in values):
        raise BodyFramingError("invalid Content-Length")
    lengths = {part.lstrip("0") or "0" for part in values}
    if len(lengths) != 1:
        raise BodyFramingError("conflicting Content-Length values")
    value, = lengths
    # Any larger value is already over every supported cap. Avoid unbounded int conversion.
    return int(value) if len(value) <= 18 else 1 << 62


def _stream(resp, headers: Mapping[str, str], max_bytes: int) -> Iterator[bytes]:
    try:
        content_length = headers.get("content-length")
        transfer_encoding = headers.get("transfer-encoding")
        if 100 <= resp.status < 200 or resp.status == 204:
            if content_length is not None:
                raise BodyFramingError("Content-Length is not allowed on 1xx or 204 responses")
            if transfer_encoding is not None:
                raise BodyFramingError("Transfer-Encoding is not allowed on 1xx or 204 responses")
            return
        if transfer_encoding is not None:
            if content_length is not None:
                raise BodyFramingError("both Transfer-Encoding and Content-Length are present")
            if transfer_encoding.strip(" \t").lower() != "chunked":
                raise BodyFramingError("unsupported Transfer-Encoding")
        declared = _declared_length(content_length)
        if resp.status == 304:
            return  # 304 carries no body, though a valid Content-Length may describe the representation.
        if declared is not None and declared > max_bytes:
            raise BodyTooLargeError("declared Content-Length exceeds the cap")
        total = 0
        while True:
            try:
                chunk = resp.read(min(CHUNK_BYTES, max_bytes - total + 1))
            except http.client.IncompleteRead:
                raise BodyFramingError("incomplete response body") from None
            except (OSError, http.client.HTTPException) as e:
                raise TransportError(f"read failed: {type(e).__name__}") from None
            if not chunk:
                if declared is not None and total != declared:
                    raise BodyFramingError("response body does not match Content-Length")
                return
            total += len(chunk)
            if total > max_bytes:
                keep = len(chunk) - (total - max_bytes)
                if keep > 0:
                    yield chunk[:keep]
                raise BodyTooLargeError("body exceeds the cap")
            yield chunk
    finally:
        resp.close()
