"""Format checks shared by sample validation and source I/O boundaries."""
import re
from urllib.parse import urlsplit

_INVALID_PERCENT_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII | re.IGNORECASE)
_IPV6_AUTHORITY = re.compile(r"\[[0-9a-fA-F:.]+\](?::[0-9]+)?")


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


def https_origin(url):
    """Validate an HTTPS source URL; return its origin with the default port resolved."""
    if (not isinstance(url, str) or not url or "\\" in url
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)
            or _INVALID_PERCENT_ESCAPE.search(url)):
        raise ValueError("invalid HTTPS source URL")
    p = urlsplit(url)
    host = p.hostname
    if (p.scheme != "https" or not host
            or p.username is not None or p.password is not None):
        raise ValueError("source URL must use HTTPS without credentials")

    if p.netloc.startswith("["):
        # urlsplit validates the IPv6 literal but may ignore text after the bracket.
        if not _IPV6_AUTHORITY.fullmatch(p.netloc):
            raise ValueError("invalid IPv6 authority")
    else:
        domain = host.encode("idna").decode("ascii").removesuffix(".")
        if (p.netloc.endswith(":") or len(domain) > 253
                or any(not _DNS_LABEL.fullmatch(label) for label in domain.split("."))):
            raise ValueError("invalid hostname or port")

    port = p.port
    if port == 0:
        raise ValueError("invalid port")
    return p.scheme, host.lower(), 443 if port is None else port
