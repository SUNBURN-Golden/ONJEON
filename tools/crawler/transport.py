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
- a response header section must end with a blank line before any status is returned.
- invalid body framing and a length mismatch fail the stream (BodyFramingError).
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


class _HeaderReader:
    """Keep the last raw line that the stdlib's bounded header parser consumed."""

    def __init__(self, source):
        self.source = source
        self.last_line = b""

    def readline(self, limit: int) -> bytes:
        self.last_line = self.source.readline(limit)
        return self.last_line

    def close(self) -> None:
        self.source.close()


_TOKEN = rb"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
_QUOTED_STRING = rb'"(?:[\t \x21\x23-\x5b\x5d-\x7e\x80-\xff]|\\[\t \x21-\x7e\x80-\xff])*"'
_CHUNK_EXT = (
    rb"(?:[ \t]*;[ \t]*" + _TOKEN
    + rb"(?:[ \t]*=[ \t]*(?:" + _TOKEN + rb"|" + _QUOTED_STRING + rb"))?)*"
)
_CHUNK_SIZE_LINE_RE = re.compile(rb"([0-9A-Fa-f]+)" + _CHUNK_EXT)
_TRAILER_LINE_RE = re.compile(_TOKEN + rb":[\t \x21-\x7e\x80-\xff]*")


class _CompleteHTTPResponse(http.client.HTTPResponse):
    def begin(self) -> None:
        if self.headers is not None:
            return
        source = self.fp
        reader = self.fp = _HeaderReader(source)
        try:
            super().begin()
            if reader.last_line not in (b"\r\n", b"\n"):
                raise http.client.HTTPException("incomplete response headers")
        finally:
            if self.fp is reader:
                self.fp = source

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
            if not line.endswith(b"\r\n") or _TRAILER_LINE_RE.fullmatch(line[:-2]) is None:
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
        if 100 <= resp.status < 200 or resp.status in (204, 304):
            return  # These responses cannot carry a body, regardless of Content-Length.
        content_length = headers.get("content-length")
        transfer_encoding = headers.get("transfer-encoding")
        if transfer_encoding is not None:
            if content_length is not None:
                raise BodyFramingError("both Transfer-Encoding and Content-Length are present")
            if transfer_encoding.lower() != "chunked":
                raise BodyFramingError("unsupported Transfer-Encoding")
        declared = _declared_length(content_length)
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
