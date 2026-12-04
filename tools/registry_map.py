"""Replay V0 links, verify original bytes and derive links from HTML listings."""

import hashlib
import json
import unicodedata
from pathlib import Path

from crawler.adapters._html import MAX_HTML_BYTES, parse_html


SURVEY_DATE = "2026-10-09"
SURVEY = f"survey_{SURVEY_DATE}.csv"
RECOVERED = f"survey_{SURVEY_DATE}_recovered.csv"
ORIGINALS = "originals"

# Fingerprint the source observations and institution links in 7c23ca44, with
# the approved Mitsui Sumitomo and Korea Post ID corrections applied.
HISTORICAL_OBSERVATIONS_SHA256 = "458f2810bcc3c910c942e91b7230261885d308f2938192fa4477821ba61876e2"
HISTORICAL_LINKS_SHA256 = "9ee5e362cb7d90b3e54754ecdf6a5b6446825828638653bb345d2d6e9fff1d58"

# Pin recovered evidence independently of the CSVs so deleting or replacing a
# manifest row together with its body cannot discard a verified observation.
RECOVERED_BASELINE = {
    "dart_corp_form": "b4114bf4588f58639dfe84564a32cd38727db7d24de0153dae4bfa0b0e6c0c05",
    "dart_corp_tree": "33e05ea8a5d3f623599415aff83cd3de27519fe9834f43728e92b34ca289d1df",
    "dart_ind_6511": "7778994613bfde72d7dd17b7b67e6bb0c70d52e0ba2b2377208d2cf2f71b0f78",
    "dart_ind_6512": "a4c9479f8e260637339b6bcdbcdc5757a24402d20d8b0691a8309f5371776304",
    "dart_ind_651_p1": "15032a0c8bfc60c26e64b58796c225c02c074eb1880790ef5b4c513f76dd6c6c",
    "dart_ind_651_p2": "0b42fb046cb1fafdcdbd7547842c0ec29df74bef5e103cbe14cd8e735e1d3dc2",
    "dart_ind_652": "ca9d398608e9b89fcfeb385fb5ca4e626c56a7e74abc07095ebf98f09f2ed438",
    "disclosure_life-chubb": "bf0c5f5106f22041b2120124081572da2aae8ffbe5024228bedb3f9ca9608822",
    "disclosure_nonlife-ace-chubb": "812f382989743a2e5895a5d6aef2bb7052b480134bac95291d1d49c7b19c2d6f",
    "homepage_coop-suhyup": "58056ac248eda87c5461e815c2ca7c973b5419ff8c56d946ae5fb06425c827a1",
    "homepage_life-abl": "72f27abe398c1e6ed634b53113cd3ed446883e82ef50bb9795ec1057b58309f1",
    "homepage_life-chubb": "d596ad42eed3bdc34936609a1868f91138503068f8f317d06b1f4acd5157b234",
    "homepage_life-ibk": "d5edb29715def1e706a0a5d39f8a1a5fedba1eb0f611f35d23e4f9fb3d84e8a2",
    "homepage_life-miraeasset": "ee3ba9411dec7c52dbf516dc58cf5b0bcc3aa6c661a8772cbfc4c037d4c794bf",
    "homepage_life-samsung": "0e07488ef5775ad2aeebc54f3fa07323f3eda9457cfd9b6cfc38f2807569588d",
    "homepage_nonlife-axa": "3c150d8157e24bc1872950e32c13ff99627f74cb6ec2b59651ede4525047beb9",
    "homepage_nonlife-db": "5e5041df5b91d2aee6ba467e90b7886c21976d79bc79ceeceb19093e4c95cf15",
    "homepage_nonlife-hyundai": "b09db1d290f5f6f74472bb37d8482365e7983d4b230b91101c556ce857e5633c",
    "homepage_nonlife-kb": "5e48f75529d57b3fb32d9bad3ac8192af42317f41fb0bfd3b58ee53d8b7e5a49",
    "homepage_nonlife-meritz": "d3868703ce0d1697ff99e5e0752315a4050738f97a3e2b8c76049a984b952dd8",
    "homepage_nonlife-shinhanez": "f1e99e4dd600ce22281a7a98a899c2ee7bc9e069855b32332cfd03050fb3b6ac",
    "homepage_redirect_coop-suhyup": "c9083b0bce4f2ba07c4449a133f46026dc20ed472025c71544c885717a4aa861",
    "homepage_redirect_life-chubb": "f49a3f3eb8602012e6a8b1f169973c5b107c05393581b77ba59c00f6a592bb43",
    "homepage_redirect_nonlife-aig": "89abece525666e7686377a06b9bf5c421d8992d80ccb14d6b60bbbc1ea86ca18",
    "homepage_redirect_nonlife-shinhanez": "a30d954f55c1285b37bc27c20ed8e618dac918f033545633b8a38b00f54ec6f8",
    "klia_home": "dc950b8edf7f24f9a22969ddb951f9e6137b2f52bbe1a8460df9590cb5a31309",
    "klia_member_history": "568e99fdb5e4c8057b0373aec841ac567ceaaeb918451d3d16e3f9b08b06b83b",
    "klia_pub_home": "33d73971f7579d3ef6cf22e9af68c236e5012b5c9b82287930a0044a874d0888",
    "knia_kpub_main": "3f45994708e9fde4eb4c2e7731cafb737c7ef8b6843d7e55a571a25aec1ae8fc",
}

# DART and FISIS are both published by FSS.
LISTINGS = {
    "klia_member": ("KLIA", {"h5"}),
    "klia_pub_mngtdis": ("KLIA", {"option", "td", "th"}),
    "knia_partner01": ("KNIA", {"strong"}),
    "knia_kpub_regular": ("KNIA", {"option", "th"}),
    "kidi_sitelink": ("KIDI", {"p"}),
    **{key: ("FSS", {"a"}) for key in
       ("dart_ind_6511", "dart_ind_6512", "dart_ind_652", "dart_ind_651_p1", "dart_ind_651_p2")},
}
NON_LISTING_TAGS = frozenset({"header", "nav", "footer", "script", "style", "template"})
PUBLISHER_ALIASES = {
    "KLIA": {"교보라이프플래닛": "life-kyobo-lifeplanet"},
    "KIDI": {"DGB생명": "life-im", "농협생명": "life-nh", "신한라이프": "life-shinhan",
             "에이스손해보험": "nonlife-ace-chubb"},
    "KNIA": {"미쓰이스미토모": "nonlife-mitsuisumitomo-kr", "삼성화재": "nonlife-samsung",
             "서울보증": "guarantee-sgi"},
    "FSS": {
        "농협생명": "life-nh",
        "비엔피파리바카디프생명보험": "life-bnpcardif",
        "신한이지손해보험": "nonlife-shinhanez",
        "아이비케이연금보험": "life-ibk",
        "아이엠라이프생명보험": "life-im",
        "악사손해보험": "nonlife-axa",
        "에이비엘생명": "life-abl",
        "에이아이지손해보험": "nonlife-aig",
        "에이아이에이생명": "life-aia",
        "엠지손해보험": "hist-nonlife-mg",
        "케이디비생명": "life-kdb",
        "케이비라이프생명": "life-kb",
        "코리안리": "re-koreanre",
        "현대해상": "nonlife-hyundai",
        "흥국화재": "nonlife-heungkuk",
    },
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


def verify_history(survey, sources, fail):
    """Check the joined survey against the first registry, even without its bodies."""
    observations = []
    links = []
    for _, row in survey:
        key = row["source_id"]
        source = sources[key][2]
        observations.append((key, row["sha256"], source["url"], source["retrieved_at"],
                             source["http_status"], row["access_purpose"]))
        ids = row["institution_ids"]
        links.append((key, sorted(ids.split(";")) if ids else []))

    for records, expected, label in (
        (observations, HISTORICAL_OBSERVATIONS_SHA256, "source observations"),
        (links, HISTORICAL_LINKS_SHA256, "institution links"),
    ):
        canonical = json.dumps(sorted(records), ensure_ascii=True, separators=(",", ":"))
        if hashlib.sha256(canonical.encode("ascii")).hexdigest() != expected:
            fail(SURVEY, 1, f"{label} disagree with the historical survey baseline (7c23ca44)")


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
