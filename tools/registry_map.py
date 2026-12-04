"""Replay V0 links, verify original bytes and derive links from HTML listings."""

import hashlib
import unicodedata
from pathlib import Path

from crawler.adapters._html import MAX_HTML_BYTES, parse_html


SURVEY_DATE = "2026-10-09"
SURVEY = f"survey_{SURVEY_DATE}.csv"
RECOVERED = f"survey_{SURVEY_DATE}_recovered.csv"
ORIGINALS = "originals"

# DART and FISIS are both published by FSS.
LISTINGS = {
    "klia_member": ("KLIA", {"h5"}),
    "klia_pub_mngtdis": ("KLIA", {"option", "td", "th"}),
    "knia_partner01": ("KNIA", {"strong"}),
    "knia_kpub_regular": ("KNIA", {"option", "th"}),
    "kidi_sitelink": ("KIDI", {"p"}),
    **{key: ("FSS", {"a", "td"}) for key in
       ("dart_ind_6511", "dart_ind_6512", "dart_ind_652", "dart_ind_651_p1", "dart_ind_651_p2")},
}
NON_LISTING_TAGS = frozenset({"header", "nav", "footer", "script", "style", "template"})
PUBLISHER_ALIASES = {
    "KLIA": {"교보라이프플래닛": "life-kyobo-lifeplanet"},
    "KIDI": {"DGB생명": "life-im", "농협생명": "life-nh", "신한라이프": "life-shinhan",
             "에이스손해보험": "nonlife-ace-chubb"},
    "KNIA": {"미쓰이스미토모": "nonlife-mitsuisumitomo-kr", "삼성화재": "nonlife-samsung",
             "서울보증": "guarantee-sgi"},
    "FSS": {"아이엠라이프생명보험": "life-im"},
}


def project(survey, entities, sources, access_log, fail):
    """Project the recorded survey links by institution, validating their provenance."""
    observed = {(row["purpose"], row["url"], row["attempted_at"], row["result"])
                for _, row in access_log}
    expected = {key for key, (_, _, row) in sources.items()
                if row["retrieved_at"].startswith(SURVEY_DATE + "T")}
    seen = set()
    mapped = {key: [] for key in entities}
    for line, row in survey:
        key = row["source_id"]
        if key in seen:
            fail(SURVEY, line, f"duplicate source_id: {key!r}")
            continue
        seen.add(key)
        if key not in expected:
            fail(SURVEY, line, f"unknown {SURVEY_DATE} source_id {key!r}")
            continue
        source = sources[key][2]
        if row["sha256"] != source["sha256"]:
            fail(SURVEY, line, f"SHA-256 disagrees with sources.csv for {key!r}")
        observation = (row["access_purpose"], source["url"], source["retrieved_at"], source["http_status"])
        if observation not in observed:
            fail(SURVEY, line, f"no matching access_log observation for {key!r}")
        ids = row["institution_ids"].split(";") if row["institution_ids"] else []
        if ids and key not in LISTINGS:
            fail(SURVEY, line, f"{key!r} is not an institution list")
        unique = set()
        for ident in ids:
            if ident not in entities:
                fail(SURVEY, line, f"unknown mapped insurer_id {ident!r}")
            elif ident in unique:
                fail(SURVEY, line, f"duplicate mapped insurer_id {ident!r}")
            else:
                unique.add(ident)
                mapped[ident].append(key)
    for key in sorted(expected - seen):
        fail(SURVEY, 1, f"missing survey source {key!r}")
    return mapped


def verify_originals(survey, directory, fail):
    """Verify each recorded body against a local file named by its SHA-256."""
    checked = {}
    for line, row in survey:
        digest = row["sha256"]  # Validated in sources.csv before this function is called.
        if digest not in checked:
            path = Path(directory) / digest
            if path.is_file():
                try:
                    with path.open("rb") as stream:
                        actual = hashlib.file_digest(stream, "sha256").hexdigest()
                    checked[digest] = None if actual == digest else "SHA-256 mismatch"
                except OSError as exc:
                    checked[digest] = f"cannot read original ({exc.strerror})"
            else:
                checked[digest] = "missing original file"
        if checked[digest] is not None:
            fail(SURVEY, line, f"{checked[digest]} for {row['source_id']!r} ({digest})")


def normalize_name(name):
    name = "".join(unicodedata.normalize("NFKC", name).casefold().split())
    name = (name.removeprefix("(주)").removeprefix("주식회사")
            .removesuffix("(주)").removesuffix("주식회사").replace("(지)", "한국지점"))
    if name.endswith("생명보험"):
        return name.removesuffix("보험")
    return name


def visible_listing_text(node, tags, labels):
    if node.tag in NON_LISTING_TAGS or "hidden" in node.attrs:
        return ""
    kidi_row = node.tag == "p" and "p" in tags and "subline" in node.attrs.get("class", "").split()
    parts = []
    for child in node.children:
        # KIDI puts the company name ahead of the homepage link in a paragraph.
        if kidi_row and not isinstance(child, str) and child.tag == "a":
            break
        parts.append(child if isinstance(child, str) else visible_listing_text(child, tags, labels))
    text = " ".join(parts)
    if node.closed and node.tag in tags and (node.tag != "p" or kidi_row):
        labels.add(normalize_name(text.strip().removesuffix("|") if kidi_row else text))
    return text


def derive_from_originals(survey, entities, directory, fail):
    """Return institution-to-listing links using names observed in verified HTML."""
    names = {}
    for key, (_, _, entity) in entities.items():
        for column in ("name_ko", "name_en"):
            label = normalize_name(entity.get(column, ""))
            if label:
                names.setdefault(label, set()).add(key)

    mapped = {key: [] for key in entities}
    for line, row in survey:
        source = row["source_id"]
        if source not in LISTINGS:
            continue
        publisher, tags = LISTINGS[source]
        digest = row["sha256"]
        try:
            with (directory / digest).open("rb") as stream:
                body = stream.read(MAX_HTML_BYTES + 1)
            if len(body) > MAX_HTML_BYTES:
                raise ValueError("listing exceeds HTML size limit")
            # Check the bytes passed to the parser, even after verifying the corpus.
            if hashlib.sha256(body).hexdigest() != digest:
                raise ValueError("SHA-256 mismatch")
            labels = set()
            # Older KNIA markup repeats attributes on some elements.
            page = parse_html(body, allow_duplicate_attributes=True)
            visible_listing_text(page, tags, labels)
        except (OSError, ValueError) as exc:
            fail(SURVEY, line, f"cannot parse original list {source!r}: {exc}")
            continue

        aliases = {normalize_name(alias): key
                   for alias, key in PUBLISHER_ALIASES.get(publisher, {}).items()
                   if key in entities}
        found = set()
        for label in sorted(labels):
            keys = names.get(label, set())
            if label in aliases:
                keys = keys | {aliases[label]}
            if len(keys) > 1:
                fail(SURVEY, line, f"ambiguous institution name {label!r} in {source!r}: {sorted(keys)}")
            else:
                found.update(keys)
        for key in found:
            mapped[key].append(source)
    return mapped
