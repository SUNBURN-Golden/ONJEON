"""Build per-occurrence manifest evidence from the two LifePlanet listing fixtures.

The product list parser filters products for the registry. Replay needs the raw
row positions, explicit missing references and a verified inline assignment.
"""

import hashlib
import json
import re
from collections import Counter
from datetime import date
from html.parser import HTMLParser

from ..polite import DEFAULT_BLOCK_MARKERS, DEFAULT_GEO_MARKERS
from ..product_lists import PDF_NAME

INSURER_ID = "life-kyobo-lifeplanet"
SOURCE_ID = f"disclosure_{INSURER_ID}"
ADAPTER_VERSION = "1.0.0"
ORIGIN = "https://www.lifeplanet.co.kr"
LISTINGS = {
    "on_sale": f"{ORIGIN}/disclosure/good/HPDA11S0.dev",
    "discontinued": f"{ORIGIN}/disclosure/good/HPDA21S0.dev",
}
DOWNLOAD_URL = f"{ORIGIN}/common/file/FileDownload.dev"
DOCUMENT_FIELDS = {
    "terms": ("insTxtPat", "0"),
    "summary": ("prdSryPat", "1"),
    "business_method": ("prdMdPat", "2"),
}

_JAVASCRIPT_TYPES = {
    "", "module",
    "application/ecmascript", "application/javascript", "application/x-ecmascript",
    "application/x-javascript", "text/ecmascript", "text/javascript",
    "text/javascript1.0", "text/javascript1.1", "text/javascript1.2",
    "text/javascript1.3", "text/javascript1.4", "text/javascript1.5",
    "text/jscript", "text/livescript", "text/x-ecmascript", "text/x-javascript",
}

_SCRIPT_COMMENT = r"""
    /\* .*? (?: \*/ | \Z )
    | (?: // | <!-- | ^[ \t]*--> ) [^\r\n]*
"""
_QUOTED_STRING = r"""
    " (?: \\. | [^"\\\r\n] )* "
    | ' (?: \\. | [^'\\\r\n] )* '
"""
_RESULT_ASSIGNMENT = r"var\s+result\s*=\s*"
# Only skip a preamble that cannot put the assignment inside control flow.
_SCRIPT_PREAMBLE_TOKEN = re.compile(rf"""
    \s+
    | {_SCRIPT_COMMENT}
    | ;
    | (?:(?:var|let|const)\s+(?!result\b)[a-zA-Z_$][a-zA-Z0-9_$]*\s*=\s*)?
      (?: {_QUOTED_STRING} | ` (?: \\. | [^`\\$] | \$(?!\{{) )* ` ) \s* ;
""", re.VERBOSE | re.MULTILINE | re.DOTALL)
_LEADING_ASSIGNMENT = re.compile(_RESULT_ASSIGNMENT)
# Detect competing declarations in the rest of a candidate script.
_SCRIPT_TOKEN = re.compile(rf"""
    {_SCRIPT_COMMENT}
    | {_QUOTED_STRING}
    | ` (?: \\. | [^`\\] )* (?: ` | \Z )
    | (?P<assignment> (?: ^ | (?<=;) ) [^\S\r\n]* {_RESULT_ASSIGNMENT} )
""", re.VERBOSE | re.MULTILINE | re.DOTALL)
_DATE = re.compile(r"[0-9]{8}")


class ListingChanged(ValueError):
    """The response cannot establish the end of the disclosed inventory."""


class ListingBlocked(ValueError):
    """The listing required login or indicated an access block."""


class _ListingScripts(HTMLParser):
    # HTMLParser otherwise treats markup inside these text elements as real tags.
    CDATA_CONTENT_ELEMENTS = (
        *HTMLParser.CDATA_CONTENT_ELEMENTS,
        "textarea", "title", "iframe", "xmp", "noembed", "noframes", "noscript",
    )

    def __init__(self):
        super().__init__()
        self.results = []
        self.script_parts = None
        self.template_depth = 0
        self.in_plaintext = False
        self.login_form = False

    def handle_starttag(self, tag, attrs):
        if self.in_plaintext:
            return
        if tag == "plaintext":
            self.in_plaintext = True
        elif tag == "template":
            self.template_depth += 1
        elif tag == "script" and self.template_depth == 0:
            attrs = dict(attrs)
            script_type = attrs.get("type") or ""
            if "type" not in attrs and attrs.get("language"):
                script_type = f"text/{attrs['language']}"
            if ("src" not in attrs and "nomodule" not in attrs
                    and script_type.strip().lower() in _JAVASCRIPT_TYPES):
                self.script_parts = []
        elif tag == "input" and (dict(attrs).get("type") or "").lower() == "password":
            self.login_form = True

    def handle_endtag(self, tag):
        if tag == "script" and self.script_parts is not None:
            script = "".join(self.script_parts)
            self.script_parts = None
            if len(self.results) >= 2:
                return
            start = 0
            while preamble := _SCRIPT_PREAMBLE_TOKEN.match(script, start):
                start = preamble.end()
            assignment = _LEADING_ASSIGNMENT.match(script, start)
            if assignment is None:
                return
            self.results.append((script, assignment.end()))
            if len(self.results) == 1:
                for match in _SCRIPT_TOKEN.finditer(script, assignment.end()):
                    if match.lastgroup == "assignment":
                        self.results.append((script, match.end()))
                        break
        elif tag == "template" and self.template_depth:
            self.template_depth -= 1

    def handle_startendtag(self, tag, attrs):
        # In HTML a slash does not close a non-void element.
        if tag in self.CDATA_CONTENT_ELEMENTS:
            self.set_cdata_mode(tag)
        elif tag in {"plaintext", "template"}:
            self.handle_starttag(tag, attrs)
        else:
            super().handle_startendtag(tag, attrs)

    def handle_data(self, data):
        # Count a script only when its closing tag has been seen.
        if self.script_parts is not None:
            self.script_parts.append(data)


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ListingChanged("duplicate_json_key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ListingChanged("invalid_listing_json")


def _listing_rows(body):
    try:
        html = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            html = body.decode("cp949")
        except UnicodeDecodeError:
            raise ListingChanged("invalid_listing_encoding") from None

    # The fetcher inspects a bounded prefix. Denial anywhere in the full listing takes precedence.
    text = html.lower()
    if any(marker in text for marker in DEFAULT_GEO_MARKERS):
        raise ListingBlocked("geo_blocked")
    if any(marker in text for marker in DEFAULT_BLOCK_MARKERS):
        raise ListingBlocked("origin_denied")

    scripts = _ListingScripts()
    scripts.feed(html)
    scripts.close()
    if scripts.login_form:
        raise ListingBlocked("origin_denied")
    if not scripts.results:
        raise ListingChanged("listing_assignment_missing")
    if len(scripts.results) != 1:
        raise ListingChanged("listing_assignment_ambiguous")

    script, start = scripts.results[0]
    decoder = json.JSONDecoder(object_pairs_hook=_unique_keys, parse_constant=_invalid_constant)
    try:
        payload, end = decoder.raw_decode(script, start)
        tail = script[end:].lstrip()
        if tail and not tail.startswith(";"):
            raise ListingChanged("invalid_listing_assignment")
        rows = payload["outData"]["prdList"]
    except (KeyError, TypeError, json.JSONDecodeError, RecursionError):
        raise ListingChanged("invalid_listing_json") from None
    if not isinstance(rows, list):
        raise ListingChanged("invalid_listing_array")
    return rows


def _text(row, field, *, optional=False):
    value = row.get(field)
    if optional and value in (None, ""):
        return None
    if (not isinstance(value, str) or not value.strip()
            or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise ListingChanged(f"invalid_{field}")
    return value


def _code(row, field, *, optional=False):
    value = row.get(field)
    if type(value) is int and value >= 0:
        return str(value)
    return _text(row, field, optional=optional)


def _sale_date(row, field):
    raw = _text(row, field)
    if not _DATE.fullmatch(raw):
        raise ListingChanged(f"invalid_{field}")
    try:
        return date(int(raw[:4]), int(raw[4:6]), int(raw[6:])).isoformat()
    except ValueError:
        raise ListingChanged(f"invalid_{field}") from None


def _expected_documents(row, row_id):
    documents = []
    for role, (field, path_type) in DOCUMENT_FIELDS.items():
        document = {
            "expected_document_id": f"{row_id}:{role}",
            "listing_row_id": row_id,
            "doc_role": role,
            "source_field": field,
        }
        raw = row[field]
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            document.update(acquisition_status="not_found", gap_reason="filename_missing")
        elif isinstance(raw, str) and PDF_NAME.fullmatch(raw):
            document.update(acquisition_status="unqueried", document_request={
                "method": "POST",
                "url": DOWNLOAD_URL,
                "form": {"fileName": raw, "downloadPathType": path_type},
            })
        else:
            document.update(acquisition_status="failed", gap_reason="invalid_document_reference")
        documents.append(document)
    return documents


def parse_listing(body, sale_status):
    """Return all row occurrences only after validating the full embedded array."""
    if sale_status not in LISTINGS:
        raise ValueError("unknown LifePlanet sale status")
    rows = []
    occurrences = Counter()
    for number, raw in enumerate(_listing_rows(body), 1):
        if not isinstance(raw, dict):
            raise ListingChanged(f"row_{number}: invalid_row")
        try:
            code = _code(raw, "prdCd")
            reference_code = _code(raw, "rrsnPrdCd", optional=True)
            group = _code(raw, "prdExpGrouNo", optional=True)
            name = _text(raw, "prdNm")
            start = _sale_date(raw, "saleStYmd")
            end = _sale_date(raw, "saleEdYmd")
            for field, _ in DOCUMENT_FIELDS.values():
                if field not in raw:
                    raise ListingChanged(f"missing_{field}")
        except ListingChanged as error:
            raise ListingChanged(f"row_{number}: {error}") from None

        identity = (SOURCE_ID, sale_status, code, reference_code, group, name, start, end)
        occurrences[identity] += 1
        key = json.dumps((*identity, occurrences[identity]), ensure_ascii=True)
        row_id = hashlib.sha256(key.encode("ascii")).hexdigest()
        row = {
            "listing_row_id": row_id,
            "source_row_number": number,
            "product_code": code,
            "product_name": name,
            "sale_start": start,
            "sale_end": None if end == "9999-12-31" else end,
            "expected_documents": _expected_documents(raw, row_id),
        }
        if reference_code is not None:
            row["reference_product_code"] = reference_code
        if group is not None:
            row["product_group_code"] = group
        rows.append(row)
    return rows
