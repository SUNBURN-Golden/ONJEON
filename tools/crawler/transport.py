"""Transport layer: the only crawler code that can open a socket.

Transport.request(url, headers, timeout, max_bytes) -> Response(status, headers, body_iter).
UrllibTransport (stdlib) rules:
- all requests need config.network_enabled and ONJEON_CRAWLER_ALLOW_NETWORK=1 before DNS or TCP.
  Every resolved address must be global unicast. TCP uses those exact addresses without resolving again.
- the only headers sent are User-Agent (the configured honest one), Accept, and the conditional headers
  If-None-Match / If-Modified-Since; anything else a caller passes is an error, never silently sent.
- redirects are NOT followed: a 3xx is returned and the caller validates the target (same host).
  Non-2xx statuses are returned as responses, not raised.
- environment proxies are ignored (an explicit empty proxy handler); there is no proxy support.
- timeout is one monotonic budget for DNS, connection, and header and body reads.
- system DNS lookups run in bounded daemon threads because the system call cannot be interrupted.
- the body is streamed in bounded chunks and never exceeds max_bytes (BodyTooLargeError).
"""
import abc
import http.client
import io
import ipaddress
import math
import os
import socket
import threading
import time
import urllib.request
from concurrent.futures import Future
from dataclasses import dataclass, field
from functools import partial
from typing import Callable, Iterator, Mapping, Optional
from urllib.parse import urlsplit

from .config import CrawlerConfig
from .useragent import build_user_agent

ENV_ALLOW_NETWORK = "ONJEON_CRAWLER_ALLOW_NETWORK"
CHUNK_BYTES = 64 * 1024
ALLOWED_REQUEST_HEADERS = frozenset({"accept", "if-none-match", "if-modified-since"})
DEFAULT_ACCEPT = "*/*"
# Bound lookups even after their callers time out and release their host reservations.
_DNS_SLOTS = threading.BoundedSemaphore(16)
# IANA's deprecated 6to4 relay block includes the non-global 6a44 relay at 192.88.99.2.
_DEPRECATED_RELAY = ipaddress.IPv4Network("192.88.99.0/24")


class TransportError(Exception):
    pass


class NetworkDisabledError(TransportError):
    """The network gate refused the request before DNS or TCP."""


class RefusedRequestError(TransportError):
    """The request was refused before TCP (invalid URL, credentials, or destination)."""


class BodyTooLargeError(TransportError):
    """The body exceeded max_bytes; no byte beyond the cap was yielded."""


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


def _validate_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise RefusedRequestError("malformed URL") from None
    if parts.scheme not in ("http", "https") or not host:
        raise RefusedRequestError("only absolute http(s) URLs are supported")
    if parts.username is not None or parts.password is not None:
        raise RefusedRequestError("URLs with credentials are refused")


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("request deadline exceeded")
    return remaining


def _resolve(address, deadline):
    slots = _DNS_SLOTS
    result = Future()

    def lookup():
        try:
            _remaining(deadline)
            candidates = socket.getaddrinfo(*address, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        except BaseException as exc:
            result.set_exception(exc)
        else:
            result.set_result(candidates)
        finally:
            slots.release()

    worker = threading.Thread(target=lookup, name="crawler-dns", daemon=True)
    if not slots.acquire(timeout=_remaining(deadline)):
        raise TimeoutError("request deadline exceeded")
    try:
        worker.start()
    except BaseException:
        slots.release()
        raise
    candidates = result.result(timeout=_remaining(deadline))
    _remaining(deadline)
    return candidates


def _is_global_unicast(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.scope_id is not None or ip.is_site_local:
            return False
        ip = ip.ipv4_mapped or ip
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip in _DEPRECATED_RELAY)


class _DeadlineReader(io.RawIOBase):
    """Apply the remaining budget to every receive, even inside a buffered read or readline."""

    def __init__(self, raw, sock, deadline):
        self._raw = raw
        self._sock = sock
        self._deadline = deadline

    def readable(self):
        return True

    def readinto(self, buffer):
        self._sock.settimeout(_remaining(self._deadline))
        return self._raw.readinto(buffer)

    def close(self):
        self._raw.close()
        super().close()


class _DeadlineConnection:
    def __init__(self, *args, deadline, **kwargs):
        super().__init__(*args, **kwargs)
        self._deadline = deadline
        self._create_connection = self._connect_global

    def _connect_global(self, address, _timeout, _source_address):
        candidates = _resolve(address, self._deadline)
        if not candidates or any(
            family not in (socket.AF_INET, socket.AF_INET6) or not _is_global_unicast(endpoint[0])
            for family, _, _, _, endpoint in candidates
        ):
            raise RefusedRequestError("destination did not resolve exclusively to global unicast addresses")

        for family, kind, protocol, _, endpoint in candidates:
            timeout = _remaining(self._deadline)
            sock = None
            try:
                sock = socket.socket(family, kind, protocol)
                sock.settimeout(timeout)
                sock.connect(endpoint)
                sock.settimeout(_remaining(self._deadline))  # limit TLS handshake too
                return sock
            except OSError as exc:
                if sock is not None:
                    sock.close()
                last_error = exc
        raise last_error

    def connect(self):
        super().connect()
        self.sock.settimeout(_remaining(self._deadline))  # budget for sending the request

    def response_class(self, sock, *args, **kwargs):
        response = http.client.HTTPResponse(sock, *args, **kwargs)
        # Keep the socket file's lifetime management and put the deadline under its buffering.
        raw = response.fp.detach()
        response.fp = io.BufferedReader(_DeadlineReader(raw, sock, self._deadline))
        return response


class _HTTPConnection(_DeadlineConnection, http.client.HTTPConnection):
    pass


class _HTTPSConnection(_DeadlineConnection, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(partial(_HTTPConnection, deadline=req.deadline), req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(partial(_HTTPSConnection, deadline=req.deadline), req, context=self._context)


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
        """Validate the URL and network gate. Address validation happens at connect time."""
        _validate_url(url)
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
        req.deadline = deadline = time.monotonic() + timeout
        try:
            resp = self._opener.open(req, timeout=timeout)
            try:
                _remaining(deadline)
            except TimeoutError:
                resp.close()
                raise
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
        return Response(resp.status, hdrs, _stream(resp, hdrs.get("content-length"), max_bytes, deadline), resp.close)


def _declared_length(value: Optional[str]) -> Optional[int]:
    """Parse Content-Length; anything unparsable (non-ASCII digits, absurd length) counts as unknown."""
    if not value:
        return None
    value = value.strip()
    if not (value.isascii() and value.isdigit()):
        return None
    return int(value) if len(value) <= 18 else 1 << 62


def _stream(resp, content_length: Optional[str], max_bytes: int, deadline: float) -> Iterator[bytes]:
    try:
        declared = _declared_length(content_length)
        if declared is not None and declared > max_bytes:
            raise BodyTooLargeError("declared Content-Length exceeds the cap")
        total = 0
        while True:
            try:
                _remaining(deadline)
                chunk = resp.read(min(CHUNK_BYTES, max_bytes - total + 1))
                _remaining(deadline)
            except (OSError, http.client.HTTPException) as e:
                raise TransportError(f"read failed: {type(e).__name__}") from None
            if not chunk:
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
