#!/usr/bin/env python3
"""Read-only registry, access and supervisory evidence checks (stdlib only).

Usage (repository root): python3 -I tools/registry_check.py
Add --denominator to emit the validated institution IDs, one per line.
Add --mapping to replay the listed_in links, --verify-originals DIR to check survey bytes,
or --mapping-from-originals DIR to rebuild the links from the original HTML.
Only homepage, homepage_redirect and disclosure purposes identify entities.
The dated supervisory snapshot has its own recorded list artifact names.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry_normalize as rn
import registry_map as rm
import source_metadata as sm
import vocab_check as vc

ROOT = Path(__file__).resolve().parents[1]
INSURERS = "insurers.csv"
OTHER_INSTITUTIONS = "cooperatives_and_others.csv"
SCOPE_TABLES = (INSURERS, OTHER_INSTITUTIONS)
ENTITY_TABLES = (*SCOPE_TABLES, "excluded_or_historical.csv")
SCOPE_COLUMNS = {"in_denominator", "scope_adr"}
SCOPE_ADR = "ADR-0018"
EPOST = "public-epost"
PREFIXES = ("homepage_redirect", "homepage", "disclosure")
CROSSCHECK_DATE = "2026-11-10"
CROSSCHECK = f"authority_crosscheck_{CROSSCHECK_DATE}.csv"
FISIS_BASE_MONTH = "202606"
FISIS_URL = "https://fisis.fss.or.kr/fss/wa/fsv302_getFinanceList.do"
FINE_URL = "https://fine.fss.or.kr/fine/fncco/systemFncCo/list.do"
FINE_CATEGORIES = {
    "life_domestic": ("국내생명보험회사", 2),
    "life_foreign": ("외국생명보험회사", 1),
    "nonlife_domestic": ("국내손해보험회사", 2),
    "nonlife_foreign": ("외국손해보험회사", 2),
}
REQUIRED = {
    **{name: {"insurer_id", "name_ko", "listed_in", "home_access", "disclosure_access"}
       for name in ENTITY_TABLES},
    "sources.csv": {"source_id", "url", "retrieved_at", "http_status", "sha256"},
    "access_log.csv": {"purpose", "url", "attempted_at", "result", "host_access", "host",
                       "http_code", "curl_exit", "final_url", "detail"},
    CROSSCHECK: {"category", "fisis_id", "fine_id", "registry_table", "registry_id",
                 "registry_name", "comparison", "fisis_source_id", "fine_source_ids"},
}
for name in SCOPE_TABLES:
    REQUIRED[name].update(SCOPE_COLUMNS)
for name in ENTITY_TABLES:
    REQUIRED[name].update({"scope", "home_url", "disclosure_url"})
REQUIRED[rm.SURVEY] = {"source_id", "sha256", "access_purpose", "institution_ids"}
REQUIRED[rm.RECOVERED] = {"source_id", "recovery_url"}

# Counts for the checked-in V0 registry and its dated observations.
EXPECTED_ROWS = {
    INSURERS: 53, OTHER_INSTITUTIONS: 16, "excluded_or_historical.csv": 49,
    "sources.csv": 75, "access_log.csv": 112, CROSSCHECK: 57, rm.SURVEY: 66,
}


def check(root=ROOT):
    """Return path/physical-line diagnostics; never normalize or write inputs."""
    problems, _, _ = _inspect(root)
    return problems


def _inspect(root, originals=None, *, derive_mapping=False):
    root = Path(root)
    problems = []
    tables = {}

    def fail(name, line, message):
        problems.append(f"data/registry/{name}:{line}: {message}")

    for name, required in REQUIRED.items():
        path = root / "data/registry" / name
        rows = []
        tables[name] = rows
        try:
            with path.open(encoding="utf-8", newline="") as f:
                reader = csv.reader(f, strict=True)
                fields = next(reader, [])
                if not fields or len(fields) != len(set(fields)):
                    fail(name, 1, "missing or duplicate CSV header")
                    continue
                missing = required - set(fields)
                if missing:
                    fail(name, 1, f"missing required columns: {', '.join(sorted(missing))}")
                    continue
                for cells in reader:
                    if len(cells) != len(fields):
                        fail(name, reader.line_num, f"expected {len(fields)} cells, got {len(cells)}")
                        continue
                    rows.append((reader.line_num, dict(zip(fields, cells))))
        except (OSError, UnicodeError) as exc:
            fail(name, 1, f"cannot read CSV: {exc}")
        except csv.Error as exc:
            fail(name, reader.line_num, f"invalid CSV: {exc}")

    if problems:
        return problems, [], {}
    for name, expected in EXPECTED_ROWS.items():
        actual = len(tables[name])
        if actual != expected:
            fail(name, 1, f"expected {expected} data rows, found {actual}")

    vocab = json.loads((root / "packages/schemas/vocabulary.json").read_text(encoding="utf-8"))
    problems.extend(vc.lint_registry(vocab, root=root))

    def index(names, field):
        found = {}
        for name in names:
            for line, row in tables[name]:
                key = row[field]
                if not key or key != key.strip():
                    fail(name, line, f"empty or untrimmed {field}: {key!r}")
                elif key in found:
                    fail(name, line, f"duplicate {field}: {key!r}")
                else:
                    found[key] = (name, line, row)
        return found

    entities = index(ENTITY_TABLES, "insurer_id")
    sources = index(("sources.csv",), "source_id")
    denominator_ids = check_scope(tables, fail)
    for line, row in tables["sources.csv"]:
        require_https("sources.csv", line, "url", row["url"], fail)
        try:
            sm.check_sha256(row["sha256"])
        except ValueError as exc:
            fail("sources.csv", line, str(exc))

    for name in ENTITY_TABLES:
        for line, row in tables[name]:
            if row["home_url"]:
                # Unqueried homepage links copied for excluded institutions preserve their original scheme.
                home_url = row["home_url"]
                if (row["scope"] == "excluded" and row["home_access"] == "not_checked"
                        and home_url.startswith("http://")):
                    home_url = "https://" + home_url.removeprefix("http://")
                require_https(name, line, "home_url", home_url, fail)
            if row["disclosure_url"]:
                require_https(name, line, "disclosure_url", row["disclosure_url"], fail)
            # These CSVs track access evidence. Archival requires a verified archive record.
            if row.get("disclosure_status") == "archived":
                fail(name, line, "disclosure_status='archived' is unsupported in the access registry "
                     f"for {row['insurer_id']!r}")
            # Empty listed_in is legitimate for an explicitly unverified seed.
            refs = set()
            for source in row["listed_in"].split(";") if row["listed_in"] else ():
                if source in refs:
                    fail(name, line, f"duplicate listed_in token {source!r}")
                refs.add(source)
                if source not in sources:
                    fail(name, line, f"listed_in references unknown source_id {source!r}")
            for column in ("home_access", "disclosure_access"):
                detail = row.get(f"{column}_detail", "")
                if detail:
                    access_matches(name, line, column, row[column], detail, fail)

    observations = {}
    for line, row in tables["access_log.csv"]:
        require_https("access_log.csv", line, "url", row["url"], fail)
        if row["final_url"]:
            require_https("access_log.csv", line, "final_url", row["final_url"], fail)
        access_matches("access_log.csv", line, "host_access", row["host_access"], row["result"], fail)
        prefix, _, key = row["purpose"].partition(":")
        if prefix in PREFIXES:
            if key not in entities:
                fail("access_log.csv", line, f"purpose references unknown insurer_id {key!r}")
                continue
            column = "disclosure_access" if prefix == "disclosure" else "home_access"
            observations.setdefault((key, column), []).append(row)

    # An entity summary represents the final recorded homepage/redirect result.
    # Preserve earlier attempts; a successful initial response cannot hide a
    # later TLS failure (the Hyundai finding).
    for (key, column), attempts in observations.items():
        latest = max(attempts, key=lambda row: row["attempted_at"])
        name, line, entity = entities[key]
        if entity[column] != latest["host_access"]:
            fail(name, line, f"{column}={entity[column]!r} disagrees with latest access_log "
                 f"result {latest['host_access']!r} for {key!r}")

    for key, (name, line, row) in sources.items():
        for prefix in PREFIXES:
            if not key.startswith(prefix + "_"):
                continue
            entity_id = key[len(prefix) + 1:]
            if entity_id not in entities:
                fail(name, line, f"source_id references unknown insurer_id {entity_id!r}")
            # Source IDs and purposes use different separators, but must trace
            # to the same URL, timestamp and original result.
            purpose = f"{prefix}:{entity_id}"
            if not any(attempt["purpose"] == purpose and attempt["url"] == row["url"]
                       and attempt["attempted_at"] == row["retrieved_at"]
                       and attempt["result"] == row["http_status"]
                       for _, attempt in tables["access_log.csv"]):
                fail(name, line, f"no matching access_log observation for {purpose!r}")
            break
    matched = check_authority_crosscheck(tables, entities, sources, fail)
    mapped = rm.project(tables[rm.SURVEY], entities, sources, tables["access_log.csv"], fail)
    for key, (name, line, row) in entities.items():
        fisis_source = matched.get(key)
        if fisis_source:
            mapped[key].append(fisis_source)
        refs = set(filter(None, row["listed_in"].split(";")))
        if set(mapped[key]) != refs:
            fail(name, line, f"listed_in disagrees with the recorded source mapping for {key!r}")
        check_listing_evidence(name, line, row, refs, fisis_source, sources, fail)

    if not problems:
        survey = {row["source_id"]: (line, row) for line, row in tables[rm.SURVEY]}
        manifest = index((rm.RECOVERED,), "source_id")
        for key in sorted(rm.RECOVERED_BASELINE.keys() - manifest.keys()):
            fail(rm.RECOVERED, 1, f"missing required recovered survey source_id {key!r}")
        recovered = []
        for key, (name, line, row) in manifest.items():
            require_https(name, line, "recovery_url", row["recovery_url"], fail)
            if key not in survey:
                fail(name, line, f"unknown recovered survey source_id {key!r}")
                continue
            survey_line, observation = survey[key]
            expected = rm.RECOVERED_BASELINE.get(key)
            if expected is not None and observation["sha256"] != expected:
                fail(rm.SURVEY, survey_line, f"SHA-256 disagrees with recovered baseline for {key!r}")
            recovered.append((survey_line, observation))
        recovered_dir = root / "data/registry" / rm.ORIGINALS
        rm.verify_originals(recovered, recovered_dir, fail)
        if not problems:
            check_original_mapping(recovered, entities, recovered_dir, mapped, fail)
    if not problems:
        rm.verify_history(tables[rm.SURVEY], sources, fail)
    if originals is not None and not problems:
        rm.verify_originals(tables[rm.SURVEY], originals, fail)
        if derive_mapping and not problems:
            derived = check_original_mapping(tables[rm.SURVEY], entities, originals, mapped, fail)
            for key, source in matched.items():
                derived[key].append(source)
            mapped = derived
    return problems, denominator_ids, mapped


def check_original_mapping(survey, entities, directory, mapped, fail):
    """Compare the recorded links for the listing bodies that were verified."""
    listings = rm.LISTINGS.keys() & {row["source_id"] for _, row in survey}
    derived = rm.derive_from_originals(survey, entities, directory, fail)
    for key, (name, line, _) in entities.items():
        expected = set(mapped[key]) & listings
        actual = set(derived[key])
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing or extra:
            fail(name, line, f"original HTML mapping disagrees for {key!r} "
                 f"(missing listings: {missing}, extra listings: {extra})")
    return derived


def require_https(name, line, column, url, fail):
    try:
        sm.https_origin(url)
    except ValueError:
        fail(name, line, f"{column} must be a valid HTTPS URL without credentials")


def check_listing_evidence(name, line, row, refs, fisis_source, sources, fail):
    key = row["insurer_id"]
    if fisis_source and fisis_source not in refs:
        fail(name, line, f"listed_in requires supervisory list {fisis_source!r} for {key!r}")
    publishers = set()
    for ref in sorted(refs):
        if ref == fisis_source:
            publishers.add("FSS")
        elif ref in rm.LISTINGS:
            publisher, _ = rm.LISTINGS[ref]
            publishers.add(publisher)
        elif ref in sources:
            fail(name, line, f"listed_in source {ref!r} is not a supported institution list for {key!r}")

    grade = row.get("entity_evidence")
    if grade is None:
        return  # Vocabulary validation reports missing or deprecated columns.
    if not publishers and (grade != "seed" or row["scope"] == "included"):
        fail(name, line, f"listed_in requires a listing source for {key!r}")
    expected = ("seed", "one_source", "two_or_more_sources")[min(len(publishers), 2)]
    if grade != expected:
        fail(name, line, f"entity_evidence={grade!r}, expected {expected!r} for {key!r}")


def check_scope(tables, fail):
    """Validate ADR-0018 and select the institution IDs from both scope inputs."""
    if not any(row["insurer_id"] == EPOST for _, row in tables[OTHER_INSTITUTIONS]):
        fail(OTHER_INSTITUTIONS, 1, f"{SCOPE_ADR} requires {EPOST!r}")

    included = []
    for name in ENTITY_TABLES:
        for line, row in tables[name]:
            key = row["insurer_id"]
            # Track all current insurers. Of the separately listed institutions,
            # ADR-0018 includes EPOST and excludes mutual aid and K-SURE.
            in_scope = name == INSURERS or (name == OTHER_INSTITUTIONS and key == EPOST)
            scope = "included" if in_scope else "excluded"
            if row["scope"] != scope:
                fail(name, line, f"scope={row['scope']!r} for {key!r}, expected {scope!r} in V0")
            if name not in SCOPE_TABLES:
                continue
            expected = "true" if in_scope else "false"
            flag = row["in_denominator"]
            if flag != expected:
                fail(name, line, f"in_denominator={flag!r} for {key!r}, expected {expected!r} under {SCOPE_ADR}")
            if row["scope_adr"] != SCOPE_ADR:
                fail(name, line, f"scope_adr={row['scope_adr']!r} for {key!r}, expected {SCOPE_ADR!r}")
            if row["scope"] == "included" and flag == "true":
                included.append(key)
    return included


def check_authority_crosscheck(tables, entities, sources, fail):
    """Verify the dated list joins and their provenance using only local evidence."""
    stamp = CROSSCHECK_DATE.replace("-", "")
    requests = {}
    categories = {}
    for group, part in (("life", "H"), ("nonlife", "I")):
        source_id = f"fisis_{stamp}_{group}_list"
        requests[source_id] = (FISIS_URL, "json", f"POST partDiv={part}&baseMonth={FISIS_BASE_MONTH}")
    for category, (name, pages) in FINE_CATEGORIES.items():
        fine_ids = []
        for page in range(1, pages + 1):
            source_id = f"fine_{stamp}_{category}_p{page}"
            query = urlencode(dict(menuNo=900038, pageIndex=page, searchTyin=name))
            requests[source_id] = (f"{FINE_URL}?{query}", "html", "")
            fine_ids.append(source_id)
        group = category.split("_", 1)[0]
        categories[category] = (f"fisis_{stamp}_{group}_list", ";".join(fine_ids))

    for source_id, (url, extension, detail) in requests.items():
        if source_id not in sources:
            fail("sources.csv", 1, f"missing supervisory list source {source_id!r}")
            continue
        name, line, source = sources[source_id]
        if (source["url"] != url or source["http_status"] != "200"
                or not source["retrieved_at"].startswith(CROSSCHECK_DATE + "T")
                or not re.fullmatch(r"[0-9a-f]{64}", source["sha256"])):
            fail(name, line, f"invalid supervisory list source {source_id!r} (URL, status, date or SHA-256)")
        if not any(attempt["purpose"] == f"source:{source_id}.{extension}"
                   and attempt["host"] == urlsplit(url).hostname
                   and attempt["url"] == attempt["final_url"] == url
                   and attempt["attempted_at"] == source["retrieved_at"]
                   and attempt["http_code"] == attempt["result"] == "200"
                   and attempt["curl_exit"] == "0" and attempt["detail"] == detail
                   for _, attempt in tables["access_log.csv"]):
            fail(name, line, f"no matching successful access_log observation for {source_id!r}")

    seen = {column: set() for column in ("fisis_id", "fine_id", "registry_id")}
    matched = {}
    for line, row in tables[CROSSCHECK]:
        category = row["category"]
        if category not in categories:
            fail(CROSSCHECK, line, f"unknown supervisory category {category!r}")
            continue
        for column, ref, expected in zip(("fisis_id", "fine_id"), ("fisis_source_id", "fine_source_ids"),
                                         categories[category]):
            code = row[column]
            if code:
                if not re.fullmatch(r"[0-9]+", code) or code in seen[column]:
                    fail(CROSSCHECK, line, f"invalid or duplicate {column} {code!r}")
                seen[column].add(code)
            if row[ref] != (expected if code else ""):
                fail(CROSSCHECK, line, f"{ref} disagrees with {column} and supervisory category {category!r}")

        table, key, name = (row[column] for column in ("registry_table", "registry_id", "registry_name"))
        comparison = {"insurers.csv": "matched", "excluded_or_historical.csv": "excluded", "": "missing"}
        if table not in comparison or row["comparison"] != comparison[table]:
            fail(CROSSCHECK, line, f"invalid comparison for registry_table {table!r}")
        if not row["fisis_id"] and not row["fine_id"]:
            fail(CROSSCHECK, line, "supervisory row has neither list ID")
        if not table:
            if key or name:
                fail(CROSSCHECK, line, "missing entity must have empty registry references")
            continue
        entity = entities.get(key)
        if entity is None or entity[0] != table or entity[2]["name_ko"] != name:
            fail(CROSSCHECK, line, f"invalid registry reference for {key!r} in {table!r}")
        if key in seen["registry_id"]:
            fail(CROSSCHECK, line, f"duplicate registry_id {key!r}")
        seen["registry_id"].add(key)
        if table == "insurers.csv":
            if not row["fisis_id"] or not row["fine_id"]:
                fail(CROSSCHECK, line, f"insurer {key!r} requires both FISIS and Fine IDs")
            matched[key] = categories[category][0]

    for line, row in tables[INSURERS]:
        key = row["insurer_id"]
        if key not in matched:
            fail(INSURERS, line, f"no supervisory cross-check for {key!r}")
    return matched


def access_matches(name, line, column, code, raw, fail):
    try:
        expected = rn.host_code(raw)
    except SystemExit:
        fail(name, line, f"unmapped raw access evidence {raw!r}")
        return
    if code != expected:
        fail(name, line, f"{column}={code!r} disagrees with raw access evidence {raw!r} ({expected})")


def main():
    parser = argparse.ArgumentParser(description="Validate the institution registry.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--denominator", action="store_true", help="print the validated institution IDs")
    mode.add_argument("--mapping", action="store_true", help="emit the validated institution-to-source CSV")
    mode.add_argument("--verify-originals", type=Path, metavar="DIR",
                      help="verify the 2026-10-09 originals in DIR, with filenames equal to their SHA-256")
    mode.add_argument("--mapping-from-originals", type=Path, metavar="DIR",
                      help="verify the originals and derive the institution-to-source CSV from their HTML")
    args = parser.parse_args()
    originals = args.verify_originals or args.mapping_from_originals
    problems, denominator_ids, mapped = _inspect(
        ROOT, originals, derive_mapping=args.mapping_from_originals is not None)
    if problems:
        print("registry check failed:\n  " + "\n  ".join(problems),
              file=sys.stderr if args.denominator or args.mapping or originals else sys.stdout)
        return 1
    if args.denominator:
        print("\n".join(denominator_ids))
    elif args.mapping or args.mapping_from_originals:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(("insurer_id", "listed_in"))
        writer.writerows((key, ";".join(refs)) for key, refs in mapped.items())
    elif args.verify_originals:
        print(f"registry check passed ({EXPECTED_ROWS[rm.SURVEY]} survey source bodies verified)")
    else:
        print("registry check passed (counts, IDs, ADR-0018 scope, vocabulary, HTTPS, "
              "historical survey baseline, recovered bodies, access and supervisory evidence)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
