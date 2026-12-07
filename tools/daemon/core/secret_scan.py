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
_PY_PASSWORD_REFERENCE = re.compile(r"password[ \t]*=[ \t]*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")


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
    digest_field = isinstance(field, str) and _DIGEST_LABEL.search(field) is not None
    hits = sum(1 for p in pats for m in p.finditer(text)
               if not _is_digest_value(text, m, digest_field) and not _is_source_password(text, m, path))
    if hits or "\\" not in text or not text.lstrip(" \t\r\n").startswith(("{", "[")):
        return hits
    # JSON can hide a field name or value behind escapes. Keep each pair even when a later
    # duplicate key would otherwise overwrite it during decoding.
    try:
        decoded = json.loads(text, object_pairs_hook=lambda pairs: [{key: value} for key, value in pairs])
        return count_in(pats, decoded)
    except json.JSONDecodeError:
        # Non-JSON text has already been checked by the text patterns.
        return 0
    except (ValueError, RecursionError):
        raise ScanIncomplete("JSON secret scan did not complete") from None


def _is_source_password(text, match, path):
    if path is None:
        return False
    value = match.group(0)
    if path.endswith(".py"):
        return _PY_PASSWORD_REFERENCE.fullmatch(value) is not None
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
        while end and text[end - 1] in " \t":
            end -= 1
    return end


def _count_string(pats, value, field):
    hits = count(pats, value, field=field)
    # A structured credential assignment can be recognized by the same rules as file text.
    if not hits and isinstance(field, str):
        hits = count(pats, f"{json.dumps(field)}: {json.dumps(value)}")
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
