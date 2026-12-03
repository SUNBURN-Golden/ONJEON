"""Format checks shared by sample validation and source I/O boundaries."""
import re
from urllib.parse import urlsplit


class SampleCsvHeaderError(ValueError):
    """The samples CSV must identify a single SHA-256 column."""


def check_sample_sha256_header(fieldnames):
    # DictReader keeps only the last value for a repeated field name.
    count = (fieldnames or ()).count("sha256")
    if count == 0:
        raise SampleCsvHeaderError("samples.csv: missing sha256 column")
    if count > 1:
        raise SampleCsvHeaderError("samples.csv: duplicate sha256 column")


def check_sha256(digest):
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise ValueError("sha256 must be 64 lowercase hex characters")


def http_origin(url):
    """Validate a web URL and return its origin with the scheme's default port resolved."""
    if (not isinstance(url, str) or not url or "\\" in url
            or any(ord(c) <= 32 or ord(c) == 127 for c in url)):
        raise ValueError("invalid web source URL")
    p = urlsplit(url)
    if (p.scheme not in ("http", "https") or not p.hostname
            or p.username is not None or p.password is not None):
        raise ValueError("source URL must use HTTP or HTTPS without credentials")
    port = p.port
    if port == 0:
        raise ValueError("invalid port")
    if port is None:
        port = 443 if p.scheme == "https" else 80
    return p.scheme, p.hostname.lower(), port


def https_origin(url):
    """Validate an HTTPS source URL and return its origin."""
    origin = http_origin(url)
    if origin[0] != "https":
        raise ValueError("source URL must use HTTPS")
    return origin
