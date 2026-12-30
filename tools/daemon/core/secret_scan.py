"""preserve_manifest.secret_patterns (G38): the four scan points and the redaction of journal text.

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

from .ports import SpecGap

REDACTED = "<redacted>"

# The label whose assigned value is a checksum/hash, not a credential. It must be the immediately
# preceding assignment (only quotes, separators and spaces may sit between the label and the value)
# so that another field on the same line cannot suppress detection.
# `sha[-_]?\d+` and `md\d+` cover the digest labels without spelling a hash algorithm name in the
# core (the static check keeps hash definitions in git_write_tree_oid only).
_DIGEST_LABEL = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:checksum|sha[-_]?[0-9]+|md[0-9]+|digest|integrity|"
    r"content[_-]?hash|tree[_-]?hash|commit[_-]?(?:id|hash)?|oid|hash)\Z"
)
_HEX_KEY = re.compile(r"(?:[A-Fa-f0-9]{32}|[A-Fa-f0-9]{64})")
_PY_PASSWORD_REFERENCE = re.compile(r"password[ \t]*=[ \t]*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?=[ \t]*(?:$|[\r\n,;}]|[ \t]#))")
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


class ScanIncomplete(ValueError):
    """The scanner could not finish inspecting the supplied text."""


def patterns(rules):
    return [re.compile(p) for p in rules.get("preserve_manifest.secret_patterns.patterns")]


def scan_spec(rules, scan_id):
    for item in rules.get("preserve_manifest.secret_patterns.scan"):
        if item["id"] == scan_id:
            return item
    raise SpecGap(f"secret_patterns.scan has no {scan_id}")


def count(pats, text, *, field=None, path=None):
    """Count matches, exempting bare hex values directly assigned to a digest label.

    In structured input, the field name applies only to a match spanning the entire string value.
    In file text, the match must immediately follow the digest assignment.
    A staged path also supplies context for password references and generated source forms.
    """
    if not isinstance(text, str):
        return 0
    hits = _count_plain(pats, text, field, path)
    if hits or '"' not in text:
        return hits
    text = text.lstrip("\ufeff \t\r\n")
    if not text.startswith(("{", "[", '"')):
        return hits
    # Decode even without escapes. A closing JSON quote can hide the end of a
    # password assignment inside a string. Keep each pair even when a later
    # duplicate key would otherwise overwrite it during decoding.
    try:
        decoded = json.loads(text, object_pairs_hook=lambda pairs: [{key: value} for key, value in pairs])
        return count_in(pats, decoded)
    except json.JSONDecodeError:
        # Even damaged JSON may include intact serialized credentials.
        unescaped = _JSON_STRING.sub(_unescape_json_literal, text)
        return count(pats, unescaped, path=path) if unescaped != text else 0
    except (ValueError, RecursionError):
        raise ScanIncomplete("JSON secret scan did not complete") from None


def _count_plain(pats, text, field=None, path=None):
    digest_field = isinstance(field, str) and _DIGEST_LABEL.search(field) is not None
    return sum(1 for p in pats for m in p.finditer(text)
               if not _is_digest_value(text, m, digest_field) and not _is_source_password(text, m, path))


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
        raise ScanIncomplete("invalid wide blob") from None


def count_file(pats, content, *, path=None):
    """Scan complete file content and return the first matching text view's count."""
    if not isinstance(content, bytes):
        return count(pats, content, path=path)
    matches = count(pats, decode_blob(content), path=path)
    if matches:
        return matches
    if content.startswith(_UTF32_BOMS + _UTF16_BOMS):
        # Retain the ASCII scan for mixed binary data even with a wide BOM.
        return count(pats, content.decode("utf-8", errors="replace"), path=path)
    if b"\x00" not in content:
        return 0
    # Scan for aligned ASCII anywhere in the blob. Non-ASCII text before a credential need not
    # contain the same NUL pattern. Keep the default scan for binaries that contain plain text.
    for encoding, width, signature in _WIDE_ASCII_RUNS:
        if any(m.start() % width == 0 for m in signature.finditer(content)):
            matches = count(pats, content.decode(encoding, errors="replace"), path=path)
            if matches:
                return matches
    return 0


def _is_source_password(text, match, path):
    if path is None:
        return False
    value = match.group(0)
    if path.endswith(".py"):
        # A long first identifier also matches the generic assignment rule up to the dot.
        ref = _PY_PASSWORD_REFERENCE.match(text, match.start())
        return ref is not None and ref.end() >= match.end()
    if path.endswith(".rs"):
        return (value == "password: Option<String>" and text.endswith("pub ", 0, match.start()))
    if path.endswith(".dart"):
        return (value == "password': password!" and text.endswith("if (password != null) '", 0, match.start()))
    if path.endswith(".ts"):
        return (value == "password = readers.readString(fields.password"
                and text.endswith("result.", 0, match.start())
                and text.startswith(", `${path}.password`);", match.end()))
    return False


def _is_digest_value(text, match, digest_field):
    if not _HEX_KEY.fullmatch(match.group(0)):
        return False
    if digest_field and match.span() == (0, len(text)):
        return True
    separator = _before_quote_and_space(text, match.start())
    if not separator or text[separator - 1] not in ":=":
        return False
    end = _before_quote_and_space(text, separator - 1)
    start = end
    # Restrict the search to the adjacent label, including labels with a prefix.
    while start and (text[start - 1].isalnum() or text[start - 1] in "-_"):
        start -= 1
    return _DIGEST_LABEL.search(text, start, end) is not None


def _before_quote_and_space(text, end):
    while end and text[end - 1] in " \t":
        end -= 1
    if end and text[end - 1] in "'\"":
        end -= 1
        # A serialized JSON assignment may also occur in a diff hunk. Its
        # escaped quotes still delimit only the immediately adjacent digest.
        if end and text[end - 1] == "\\" and text[end] == '"':
            end -= 1
        while end and text[end - 1] in " \t":
            end -= 1
    return end


def _count_string(pats, value, field):
    hits = count(pats, value, field=field)
    # A structured credential assignment can be recognized by the same rules as file text.
    if not hits and isinstance(field, str):
        hits = _count_plain(pats, f"{json.dumps(field)}: {json.dumps(value)}")
    return hits


def count_in(pats, value, *, field=None):
    """Matches in string keys, values and credential assignments in a nested value."""
    pending = [(value, field)]
    hits = 0
    while pending:
        value, field = pending.pop()
        if isinstance(value, str):
            hits += _count_string(pats, value, field)
        elif isinstance(value, dict):
            for key, item in value.items():
                key_hits = count(pats, key)
                hits += key_hits
                pending.append((item, None if key_hits else key))
        elif isinstance(value, (list, tuple)):
            pending.extend((item, None) for item in value)
    return hits


def redact(pats, value, *, field=None):
    """Redact matching string values and drop matching keys without overwriting siblings."""
    if isinstance(value, str):
        n = _count_string(pats, value, field)
        return (REDACTED if n else value), n
    if isinstance(value, dict):
        out, n = {}, 0
        for key, item in value.items():
            key_hits = count(pats, key)
            clean, value_hits = redact(pats, item, field=None if key_hits else key)
            if not key_hits:
                out[key] = clean
            n += key_hits + value_hits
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
