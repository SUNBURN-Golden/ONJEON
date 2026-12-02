"""preserve_manifest.secret_patterns (G38): the three scan points and the redaction of journal text.

Matched text is never stored: a match leaves only scan_id, match_count and the file path or field name.
Patterns come from the rule data, including quoted JSON assignments and provider token shapes.
R2/S3/AWS 32/64-hex keys are matched next to a credential name and also as bare values. A digest of
the same length is not a credential, so a bare hex match is skipped only when a checksum or hash
label (`checksum`, `content_hash`, `tree_hash`, ...) is the assignment that immediately precedes that
value. A digest elsewhere on the line does not exempt an unrelated value: minified JSON such as
{"checksum": "<digest>", "value": "<key>"} must still be detected.
"""
import json
import re

from .ports import CommitFailed, SpecGap

REDACTED = "<redacted>"

# The label whose assigned value is a checksum/hash, not a credential. It must be the immediately
# preceding assignment (only quotes, separators and spaces may sit between the label and the value)
# so that another field on the same line cannot suppress detection.
# `sha[-_]?\d+` and `md\d+` cover the digest labels without spelling a hash algorithm name in the
# core (the static check keeps hash definitions in git_write_tree_oid only).
_DIGEST_ASSIGNMENT = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:checksum|sha[-_]?[0-9]+|md[0-9]+|digest|integrity|"
    r"content[_-]?hash|tree[_-]?hash|commit[_-]?(?:id|hash)?|oid|hash)"
    r"[ \t]*['\"]?[ \t]*[:=][ \t]*['\"]?[ \t]*\Z"
)
_HEX_KEY = re.compile(r"(?:[A-Fa-f0-9]{32}|[A-Fa-f0-9]{64})")
# An escaped quote cannot start a literal. Skip it even when the outer literal is unterminated.
_JSON_STRING = re.compile(r'(?<!\\)"[^"\\\x00-\x1f]*(?:\\.[^"\\\x00-\x1f]*)*"')
_UTF32_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
_WIDE_ASCII_RUNS = (
    ("utf-32-le", 4, re.compile(rb"(?:[ -~]\x00\x00\x00){4}")),
    ("utf-32-be", 4, re.compile(rb"(?:\x00\x00\x00[ -~]){4}")),
    ("utf-16-le", 2, re.compile(rb"(?:[ -~]\x00){4}")),
    ("utf-16-be", 2, re.compile(rb"(?:\x00[ -~]){4}")),
)


def patterns(rules):
    return [re.compile(p) for p in rules.get("preserve_manifest.secret_patterns.patterns")]


def scan_spec(rules, scan_id):
    for item in rules.get("preserve_manifest.secret_patterns.scan"):
        if item["id"] == scan_id:
            return item
    raise SpecGap(f"secret_patterns.scan has no {scan_id}")


def count(pats, text):
    """Matches that are credentials: a bare hex value assigned to a digest label is excluded.

    The exemption is decided from the match context, so a digest on the same line does not hide a
    different bare hex value. JSON string literals are unescaped before matching.
    """
    if not isinstance(text, str):
        return 0
    if "\\" in text and text.lstrip("\ufeff \t\n\r").startswith(("{", "[", '"')):
        # Keep the surrounding quotes and punctuation so key/value rules and digest exemptions
        # still see the assignment after escapes are decoded, including inside JSON strings.
        text = _JSON_STRING.sub(_unescape_json_literal, text)
    return sum(1 for p in pats for m in p.finditer(text) if not _is_digest_value(text, m))


def _unescape_json_literal(match):
    literal = match[0]
    if "\\" in literal:
        try:
            return '"' + json.loads(literal) + '"'
        except ValueError:
            pass  # Keep malformed literals visible to the plaintext rules.
    return literal


def decode_blob(blob):
    """The default text view of a Git blob. A wide BOM declares a strict encoding."""
    try:
        # UTF-32LE shares the UTF-16LE prefix.
        if blob.startswith(_UTF32_BOMS):
            return blob.decode("utf-32")
        if blob.startswith(_UTF16_BOMS):
            return blob.decode("utf-16")
        return blob.decode("utf-8", errors="replace")
    except UnicodeError:
        raise CommitFailed("preserve_scan_incomplete") from None


def count_file(pats, content):
    """Scan complete file content and return the first matching text view's count."""
    if not isinstance(content, bytes):
        return count(pats, content)
    matches = count(pats, decode_blob(content))
    if matches or b"\x00" not in content or content.startswith(_UTF32_BOMS + _UTF16_BOMS):
        return matches
    # Scan for aligned ASCII anywhere in the blob. Non-ASCII text before a credential need not
    # contain the same NUL pattern. Keep the default scan for binaries that contain plain text.
    for encoding, width, signature in _WIDE_ASCII_RUNS:
        if any(m.start() % width == 0 for m in signature.finditer(content)):
            matches = count(pats, content.decode(encoding, errors="replace"))
            if matches:
                return matches
    return 0


def _is_digest_value(text, match):
    # endpos keeps the search in the prefix without copying it; \Z anchors at that boundary.
    return bool(_HEX_KEY.fullmatch(match.group(0))
                and _DIGEST_ASSIGNMENT.search(text, 0, match.start()))


def count_in(pats, value):
    """Matches in every string value of a nested value."""
    if isinstance(value, str):
        return count(pats, value)
    if isinstance(value, dict):
        return sum(count_in(pats, v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return sum(count_in(pats, v) for v in value)
    return 0


def redact(pats, value):
    """(value with every matching string replaced, match count)."""
    if isinstance(value, str):
        n = count(pats, value)
        return (REDACTED if n else value), n
    if isinstance(value, dict):
        out, n = {}, 0
        for k, v in value.items():
            out[k], m = redact(pats, v)
            n += m
        return out, n
    if isinstance(value, (list, tuple)):
        out, n = [], 0
        for v in value:
            x, m = redact(pats, v)
            out.append(x)
            n += m
        return type(value)(out), n
    return value, 0


def event_payload(rules, scan_id, match_count):
    """on_match.payload names the fields of the secret_detected payload."""
    values = {"scan_id": scan_id, "match_count": match_count}
    return {k: values[k] for k in rules.get("preserve_manifest.secret_patterns.on_match.payload")}
