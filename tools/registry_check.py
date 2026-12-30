#!/usr/bin/env python3
"""Read-only registry, access and supervisory evidence checks (stdlib only).

Usage (repository root): python3 -I tools/registry_check.py
Add --denominator to emit the validated V0 institution IDs, one per line.
Add --access-digests to emit the evidence for reachable HTTP 200 observations.
Use --registry-dir DIR for ID cross-references alone in a standalone CSV export.
Only homepage, homepage_redirect and disclosure purposes identify entities.
The dated supervisory snapshot has its own recorded list artifact names.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry_normalize as rn
import vocab_check as vc

ROOT = Path(__file__).resolve().parents[1]
INSURERS = "insurers.csv"
OTHER_INSTITUTIONS = "cooperatives_and_others.csv"
SCOPE_TABLES = (INSURERS, OTHER_INSTITUTIONS)
ENTITY_TABLES = (*SCOPE_TABLES, rn.HISTORICAL_TABLE)
INSURER_SECTORS = {"life", "non_life", "reinsurance", "guarantee"}
SOURCES = "sources.csv"
ACCESS_LOG = "access_log.csv"
SCOPE_COLUMNS = {"in_denominator", "scope_adr"}
SCOPE_ADR = "ADR-0018"
EPOST = "public-epost"
PREFIXES = ("homepage_redirect", "homepage", "disclosure")
CROSSCHECK_DATE = "2026-11-10"
CROSSCHECK = f"authority_crosscheck_{CROSSCHECK_DATE}.csv"
SUPERVISORY_REQUESTS = "tools/evidence/audit5-registry-readme-sync/requests.tsv"
SHA256 = re.compile(r"[0-9a-f]{64}")
# Listing sources used by the original survey, grouped by publishing institution.
# DART and the matched FISIS list both count toward the same FSS publisher.
LIST_SOURCE_PUBLISHERS = {
    "klia_member": "KLIA",
    "klia_pub_mngtdis": "KLIA",
    "knia_partner01": "KNIA",
    "knia_kpub_regular": "KNIA",
    "kidi_sitelink": "KIDI",
    "dart_ind_6511": "FSS",
    "dart_ind_6512": "FSS",
    "dart_ind_652": "FSS",
    "dart_ind_651_p1": "FSS",
    "dart_ind_651_p2": "FSS",
}
ENTITY_ROW_COUNTS = {INSURERS: 53, OTHER_INSTITUTIONS: 16, "excluded_or_historical.csv": 49}
OBSERVATION_ROW_COUNTS = {
    SOURCES: ("retrieved_at", {"2026-10-09": 66, CROSSCHECK_DATE: 9}),
    ACCESS_LOG: ("attempted_at", {"2026-10-09": 98, CROSSCHECK_DATE: 14}),
}
# Original HTTP 200 source artifacts whose filenames differ from <source_id>.html.
ORIGINAL_SOURCE_ARTIFACTS = {
    "dart_corp_form": "dart_dsae001_b.html",
    "dart_ind_6511": "dart_search_6511_p1.html",
    "dart_ind_6512": "dart_search_6512_p1.html",
    "dart_ind_651_p1": "dart_search_651_p1.html",
    "dart_ind_651_p2": "dart_search_651_p2.html",
    "dart_ind_652": "dart_search_652_p1.html",
    "einsmarket_home": "einsmarket.html",
    "kidi_home": "probe_www.kidi.or.kr.html",
    "kidi_sitelink": "kidi_nd15720.html",
    "klia_member_history": "klia_memberHis.html",
    "klia_pub_mngtdis": "klia_pub_mngtDis.html",
    "knia_home": "probe_www.knia.or.kr.html",
}
# These five original probes have no recorded response body digest. Pin the
# exact access records so missing hashes on other requests fail validation.
LEGACY_ACCESS_RECORD_DIGESTS = {
    "b9a144f0f96a82f6dcf67a89daeeb5051d45fef1d18b1ffeec738873bff036ad",  # DART home
    "e642ab7d7b31b42d4d3d917b03715c34a94c6a03077cfb2ecf22bfd60454f6bd",  # KFPA home
    "143e132e15087f43d51713ff1602177df58953f78c29369978473f75c4a215a8",  # FSC home
    "c3f51a39556d781f65e4b5fd1e19ec4b3e8e23c5b54f872843c5f9a3332095c0",  # Wikipedia home
    "b9b73272501aeeb089821eada07f52d5750d935146677a6f3293355ae530f71a",  # First DART form request
}
ACCESS_DIGEST_COLUMNS = ("line", "attempted_at", "purpose", "url", "final_url",
                         "digest_kind", "sha256", "evidence")
FISIS_BASE_MONTH = "202606"
FISIS_URL = "https://fisis.fss.or.kr/fss/wa/fsv302_getFinanceList.do"
FINE_URL = "https://fine.fss.or.kr/fine/fncco/systemFncCo/list.do"
FINE_CATEGORIES = {
    "life_domestic": ("국내생명보험회사", 2),
    "life_foreign": ("외국생명보험회사", 1),
    "nonlife_domestic": ("국내손해보험회사", 2),
    "nonlife_foreign": ("외국손해보험회사", 2),
}
# Explicit purposes for the five 2026-11-10 supervisory requests that have no
# sources.csv row (mapped by method, url, post_data).
SUPERVISORY_NON_SOURCE_PURPOSES = {
    ("GET", "https://fisis.fss.or.kr/", ""): "probe:fisis_home.html",
    ("GET", "https://fisis.fss.or.kr/page/fsv302.jsp", ""): "discover:fsv302.jsp",
    ("POST", "https://fisis.fss.or.kr/fss/wa/fsv302_getPartDiv.do", ""): "meta:fsv302_getPartDiv.json",
    ("POST", "https://fisis.fss.or.kr/fss/wa/fsv000_selectEndMonth.do", ""): "meta:fsv000_selectEndMonth.json",
    ("GET", "https://fine.fss.or.kr/fine/main/main.do?menuNo=900000", ""): "probe:fine_home.html",
}


def _supervisory_list_spec():
    stamp = CROSSCHECK_DATE.replace("-", "")
    requests = {}
    categories = {}
    for group, part in (("life", "H"), ("nonlife", "I")):
        source_id = f"fisis_{stamp}_{group}_list"
        requests[source_id] = ("POST", FISIS_URL, f"partDiv={part}&baseMonth={FISIS_BASE_MONTH}", "json")
    for category, (name, pages) in FINE_CATEGORIES.items():
        fine_ids = []
        for page in range(1, pages + 1):
            source_id = f"fine_{stamp}_{category}_p{page}"
            query = urlencode(dict(menuNo=900038, pageIndex=page, searchTyin=name))
            requests[source_id] = ("GET", f"{FINE_URL}?{query}", "", "html")
            fine_ids.append(source_id)
        group = category.split("_", 1)[0]
        categories[category] = (f"fisis_{stamp}_{group}_list", ";".join(fine_ids))
    return requests, categories


SUPERVISORY_LIST_REQUESTS, SUPERVISORY_CATEGORIES = _supervisory_list_spec()
SUPERVISORY_REQUEST_SPECS = {
    **{key: (purpose, None) for key, purpose in SUPERVISORY_NON_SOURCE_PURPOSES.items()},
    **{(method, url, post_data): (f"source:{source_id}.{extension}", source_id)
       for source_id, (method, url, post_data, extension) in SUPERVISORY_LIST_REQUESTS.items()},
}
REQUIRED = {
    **{name: {"insurer_id", "name_ko", "sector", "listed_in", "home_access", "disclosure_access"}
       for name in ENTITY_TABLES},
    SOURCES: {"source_id", "url", "retrieved_at", "http_status", "sha256", "notes"},
    ACCESS_LOG: {"purpose", "url", "attempted_at", "result", "host_access", "host",
                 "http_code", "curl_exit", "final_url", "detail"},
    CROSSCHECK: {"category", "fisis_id", "fine_id", "registry_table", "registry_id",
                 "registry_name", "comparison", "fisis_source_id", "fine_source_ids"},
}
for name in SCOPE_TABLES:
    REQUIRED[name].update(SCOPE_COLUMNS)
REQUIRED[rn.HISTORICAL_TABLE].update({
    "in_current_assoc_list", "historical_product_scope", "historical_scope_reason",
    "successor_insurer_id", "successor_evidence_url", "disclosure_gap_reason",
    "product_list_status", "product_list_reason", "product_list_reason_codes",
})


def check(root=ROOT):
    """Return path/physical-line diagnostics; never normalize or write inputs."""
    problems, _, _ = _inspect(root)
    return problems


def read_table(root, path, required, problems, delimiter=","):
    rows = []
    kind = "CSV" if delimiter == "," else "TSV"
    try:
        with (root / path).open(encoding="utf-8", newline="") as f:
            reader = csv.reader(f, delimiter=delimiter, strict=True)
            fields = next(reader, [])
            if not fields:
                problems.append(f"{path}:1: missing or duplicate CSV header (no fields)")
                return rows
            if any(not field.strip() for field in fields):
                problems.append(f"{path}:1: empty CSV column name")
                return rows
            if len(fields) != len(set(fields)):
                problems.append(f"{path}:1: missing or duplicate CSV header (duplicate CSV column)")
                return rows
            missing = required - set(fields)
            if missing:
                problems.append(f"{path}:1: missing required columns: {', '.join(sorted(missing))}")
                return rows
            for cells in reader:
                if len(cells) != len(fields):
                    problems.append(f"{path}:{reader.line_num}: expected {len(fields)} cells, got {len(cells)}")
                    continue
                rows.append((reader.line_num, dict(zip(fields, cells))))
    except (OSError, UnicodeError) as exc:
        problems.append(f"{path}:1: cannot read {kind} ({type(exc).__name__})")
    except csv.Error as exc:
        problems.append(f"{path}:{reader.line_num}: invalid {kind}: {exc}")
    return rows


def index_ids(tables, fail):
    def index(names, field):
        found = {}
        for name in names:
            for line, row in tables[name]:
                key = row[field]
                if not key or key != key.strip():
                    fail(name, line, f"{field} must be non-empty without surrounding whitespace: {key!r}")
                elif key in found:
                    first_name, first_line, _ = found[key]
                    fail(name, line, f"duplicate {field}: {key!r} (first at {first_name}:{first_line})")
                else:
                    found[key] = (name, line, row)
        return found

    return index(ENTITY_TABLES, "insurer_id"), index((SOURCES,), "source_id")


def check_references(registry_dir):
    """Check a standalone five-file export without requiring a repository snapshot."""
    problems = []

    def fail(name, line, message):
        problems.append(f"{name}:{line}: {message}")

    registry_dir = Path(registry_dir)
    required = {name: {"insurer_id", "listed_in"} for name in ENTITY_TABLES}
    required[SOURCES] = {"source_id"}
    required[ACCESS_LOG] = {"purpose"}
    tables = {name: read_table(registry_dir, name, fields, problems)
              for name, fields in required.items()}
    if problems:
        return problems

    entities, sources = index_ids(tables, fail)
    for name in ENTITY_TABLES:
        for line, row in tables[name]:
            if row["listed_in"]:
                for source_id in row["listed_in"].split(";"):
                    if source_id not in sources:
                        fail(name, line, f"listed_in references unknown source_id {source_id!r}")

    for line, row in tables[SOURCES]:
        purpose = entity_source_purpose(row["source_id"])
        if purpose is not None:
            key = purpose.split(":", 1)[1]
            if key not in entities:
                fail(SOURCES, line, f"source_id references unknown insurer_id {key!r}")
    for line, row in tables[ACCESS_LOG]:
        prefix, _, key = row["purpose"].partition(":")
        if prefix in PREFIXES and key not in entities:
            fail(ACCESS_LOG, line, f"purpose references unknown insurer_id {key!r}")
    return problems


def _inspect(root):
    root = Path(root)
    problems = []

    def fail(name, line, message):
        problems.append(f"data/registry/{name}:{line}: {message}")

    tables = {name: read_table(root, f"data/registry/{name}", required, problems)
              for name, required in REQUIRED.items()}
    manifest = read_table(root, SUPERVISORY_REQUESTS,
                          {"started_at", "method", "host", "url", "post_data", "http_code",
                           "curl_exit", "sha256", "final_url"}, problems, delimiter="\t")

    # Stop before foreign-key checks if the input structure is incomplete.
    if problems:
        return problems, [], []
    vocab = json.loads((root / "packages/schemas/vocabulary.json").read_text(encoding="utf-8"))
    problems.extend(vc.lint_registry(vocab, root=root))
    check_snapshot_counts(tables, fail)

    entities, sources = index_ids(tables, fail)
    denominator_ids = check_scope(tables, fail)
    check_historical_scope(tables[rn.HISTORICAL_TABLE], entities, fail)
    matched = check_authority_crosscheck(tables, entities, sources, fail)
    for name in ENTITY_TABLES:
        for line, row in tables[name]:
            entity_id = row["insurer_id"]
            # These CSVs track access evidence. Archival requires a verified archive record.
            if row.get("disclosure_status") == "archived":
                fail(name, line, "disclosure_status='archived' is unsupported in the access registry "
                     f"for {entity_id!r}")
            evidence = row.get("entity_evidence")
            listed_in = row["listed_in"]
            if evidence == "seed":
                if listed_in:
                    fail(name, line, f"listed_in must be empty for seed {entity_id!r}")
            elif not listed_in:
                fail(name, line, f"listed_in is empty for non-seed {entity_id!r}")
            fisis_source = matched.get(entity_id) if name == INSURERS else None
            orgs = set()
            seen_listed = set()
            valid_refs = True
            for source_id in listed_in.split(";") if listed_in else ():
                if source_id not in sources:
                    fail(name, line, f"listed_in references unknown source_id {source_id!r}")
                    valid_refs = False
                    continue
                if source_id in seen_listed:
                    fail(name, line, f"duplicate source_id {source_id!r} in listed_in for {entity_id!r}")
                    valid_refs = False
                    continue
                seen_listed.add(source_id)
                org = list_source_org(sources[source_id][2], fisis_source)
                if org is None:
                    fail(name, line, f"listed_in references non-list source_id {source_id!r} for {entity_id!r}")
                    valid_refs = False
                    continue
                orgs.add(org)
            if valid_refs and listed_in and evidence in ("one_source", "two_or_more_sources"):
                expected_evidence = "one_source" if len(orgs) == 1 else "two_or_more_sources"
                if evidence != expected_evidence:
                    fail(name, line, f"entity_evidence={evidence!r} disagrees with {len(orgs)} distinct "
                         f"source organization(s) in listed_in for {entity_id!r} (expected {expected_evidence!r})")
            for column in ("home_access", "disclosure_access"):
                detail = row.get(f"{column}_detail", "")
                if detail:
                    access_matches(name, line, column, row[column], detail, fail)

    observations = {}
    for line, row in tables[ACCESS_LOG]:
        access_matches(ACCESS_LOG, line, "host_access", row["host_access"], row["result"], fail)
        try:
            url_host = urlsplit(row["url"]).hostname
        except ValueError:
            url_host = None
        if not url_host or row["host"] != url_host:
            fail(ACCESS_LOG, line, f"host={row['host']!r} disagrees with url {row['url']!r}")
        prefix, _, key = row["purpose"].partition(":")
        if prefix in PREFIXES:
            if key not in entities:
                fail(ACCESS_LOG, line, f"purpose references unknown insurer_id {key!r}")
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
        purpose = entity_source_purpose(key)
        if purpose is None:
            continue
        entity_id = purpose.split(":", 1)[1]
        if entity_id not in entities:
            fail(name, line, f"source_id references unknown insurer_id {entity_id!r}")
        expected_final = expected_source_final_url(row)
        if expected_final is None:
            fail(name, line, f"invalid final_url note {row['notes']!r} for source_id {key!r}")
            continue
        if not any(attempt["purpose"] == purpose and attempt["url"] == row["url"]
                   and attempt["final_url"] == expected_final
                   and attempt["attempted_at"] == row["retrieved_at"]
                   and attempt["result"] == row["http_status"]
                   for _, attempt in tables[ACCESS_LOG]):
            fail(name, line, f"no matching access_log observation for {purpose!r}")
    digests = check_access_digests(tables, manifest, fail, problems)
    return problems, denominator_ids, digests


def entity_source_purpose(source_id):
    for prefix in PREFIXES:
        if source_id.startswith(prefix + "_"):
            return f"{prefix}:{source_id[len(prefix) + 1:]}"
    return None


def expected_source_final_url(source):
    notes = source["notes"]
    if entity_source_purpose(source["source_id"]) is not None:
        if not notes:
            return source["url"]
        if notes.startswith("final_url="):
            target = notes[len("final_url="):]
            try:
                parts = urlsplit(target)
            except ValueError:
                return None
            if (target == target.strip() and not any(ch.isspace() for ch in target)
                    and parts.scheme in ("http", "https") and parts.netloc):
                return target
        return None
    if "final_url=" in notes:
        return None
    return ""


def list_source_org(source, fisis_source=None):
    if source["http_status"] != "200":
        return None
    if source["source_id"] == fisis_source:
        return "FSS"
    return LIST_SOURCE_PUBLISHERS.get(source["source_id"])


def check_snapshot_counts(tables, fail):
    for name, expected in ENTITY_ROW_COUNTS.items():
        if len(tables[name]) != expected:
            fail(name, 1, f"expected {expected} data rows, got {len(tables[name])}")
    for name, (column, expected) in OBSERVATION_ROW_COUNTS.items():
        counts = Counter(row[column][:10] for _, row in tables[name])
        for date in sorted(counts.keys() | expected.keys()):
            if counts[date] != expected.get(date, 0):
                fail(name, 1, f"{date!r}: expected {expected.get(date, 0)} data rows, got {counts[date]}")


def check_access_digests(tables, manifest, fail, problems):
    sources_by_request = {}
    for line, row in tables[SOURCES]:
        if not SHA256.fullmatch(row["sha256"]):
            fail(SOURCES, line, f"invalid SHA-256 for source_id {row['source_id']!r}")
        if row["http_status"] == "200":
            key = (row["retrieved_at"], row["url"])
            if key in sources_by_request:
                fail(SOURCES, line, f"duplicate HTTP 200 source observation for {key!r}")
            sources_by_request[key] = line, row

    manifest_by_request = {}
    manifest_by_identity = {}
    for line, row in manifest:
        key = (row["started_at"], row["url"])
        if key in manifest_by_request:
            problems.append(f"{SUPERVISORY_REQUESTS}:{line}: duplicate request for {key!r}")
        manifest_by_request[key] = line, row
        identity = supervisory_request_key(row)
        if identity not in SUPERVISORY_REQUEST_SPECS:
            problems.append(f"{SUPERVISORY_REQUESTS}:{line}: unexpected supervisory request {identity!r}")
        elif identity in manifest_by_identity:
            problems.append(
                f"{SUPERVISORY_REQUESTS}:{line}: duplicate supervisory request {identity!r} "
                f"(already recorded at line {manifest_by_identity[identity]})"
            )
        else:
            manifest_by_identity[identity] = line
    for identity, (purpose, _) in SUPERVISORY_REQUEST_SPECS.items():
        if identity not in manifest_by_identity:
            problems.append(
                f"{SUPERVISORY_REQUESTS}:1: missing expected supervisory request {purpose!r} ({identity!r})"
            )

    seen = set()
    missing_access_records = set(LEGACY_ACCESS_RECORD_DIGESTS)
    digests = []
    for line, row in tables[ACCESS_LOG]:
        key = (row["attempted_at"], row["url"])
        if key in seen:
            fail(ACCESS_LOG, line, f"duplicate access observation for {key!r}")
        seen.add(key)

        source_line, source = sources_by_request.get(key, (None, None))
        manifest_line, request = manifest_by_request.get(key, (None, None))
        if request is not None and not matches_manifest_request(row, request):
            detail = manifest_request_detail(request)
            spec = supervisory_request_spec(request)
            transport_ok = (detail is not None
                            and request["started_at"].startswith(CROSSCHECK_DATE + "T")
                            and request["http_code"] == "200"
                            and request["curl_exit"] == "0"
                            and row["detail"] == detail
                            and all(row[field] == request[field]
                                    for field in ("host", "final_url", "http_code", "curl_exit")))
            if transport_ok and spec is not None and row["purpose"] != spec[0]:
                fail(ACCESS_LOG, line,
                     f"supervisory request {SUPERVISORY_REQUESTS}:{manifest_line} expects purpose "
                     f"{spec[0]!r}, got {row['purpose']!r}")
            else:
                fail(ACCESS_LOG, line, f"no matching supervisory request for {row['purpose']!r} "
                     f"(conflicts with {SUPERVISORY_REQUESTS}:{manifest_line})")
            continue
        recorded_success = source is not None or (
            request is not None and request["http_code"] == "200" and request["curl_exit"] == "0"
        )
        reachable_200 = row["http_code"] == "200" and row["host_access"] == "reachable"
        if not (recorded_success or reachable_200 or row["result"] == "200"):
            continue
        if not reachable_200 or row["result"] != "200" or row["curl_exit"] != "0":
            fail(ACCESS_LOG, line, f"inconsistent reachable HTTP 200 observation for {row['purpose']!r}")
            continue

        digest_kind = "response_body"
        if row["attempted_at"].startswith(CROSSCHECK_DATE + "T"):
            if request is None:
                fail(ACCESS_LOG, line, f"no matching supervisory request for {row['purpose']!r}")
                continue
            _, expected_source_id = supervisory_request_spec(request)
            actual_source_id = source["source_id"] if source is not None else None
            if actual_source_id != expected_source_id:
                fail(ACCESS_LOG, line,
                     f"supervisory request {SUPERVISORY_REQUESTS}:{manifest_line} expects source_id "
                     f"{expected_source_id!r}, got {actual_source_id!r}")
                continue
            digest = request["sha256"]
            evidence = f"{SUPERVISORY_REQUESTS}:{manifest_line}"
            if source is not None and digest != source["sha256"]:
                fail(ACCESS_LOG, line, f"conflicting response SHA-256 in {evidence} and {source['source_id']!r}")
        elif source is not None:
            source_id = source["source_id"]
            artifact = ORIGINAL_SOURCE_ARTIFACTS.get(source_id, f"{source_id}.html")
            entity_purpose = entity_source_purpose(source_id)
            purpose = entity_purpose or f"source:{artifact}"
            if row["purpose"] != purpose:
                fail(ACCESS_LOG, line, f"source_id {source_id!r} expects purpose {purpose!r}, got {row['purpose']!r}")
                continue
            expected_final = expected_source_final_url(source)
            if expected_final is None:
                if entity_purpose is None:
                    fail(SOURCES, source_line, f"invalid final_url note {source['notes']!r} for source_id {source_id!r}")
                continue
            if row["final_url"] != expected_final:
                fail(ACCESS_LOG, line,
                     f"source_id {source_id!r} expects final_url {expected_final!r}, got {row['final_url']!r}")
                continue
            digest = source["sha256"]
            evidence = f"data/registry/{SOURCES}#{source_id}"
        else:
            payload = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            digest = hashlib.sha256(payload).hexdigest()
            if digest not in LEGACY_ACCESS_RECORD_DIGESTS:
                fail(ACCESS_LOG, line, f"no matching response SHA-256 for {row['purpose']!r}")
                continue
            missing_access_records.discard(digest)
            digest_kind = "access_record_only"
            evidence = f"data/registry/{ACCESS_LOG}:{line}"
        if digest_kind == "response_body" and digest in LEGACY_ACCESS_RECORD_DIGESTS:
            fail(ACCESS_LOG, line, f"access record hash cannot serve as response SHA-256 in {evidence}")
            continue
        if not SHA256.fullmatch(digest):
            fail(ACCESS_LOG, line, f"invalid response SHA-256 in {evidence}")
            continue
        digests.append({"line": line, "attempted_at": row["attempted_at"], "purpose": row["purpose"],
                        "url": row["url"], "final_url": row["final_url"], "digest_kind": digest_kind,
                        "sha256": digest, "evidence": evidence})

    for key, (line, source) in sources_by_request.items():
        if key not in seen:
            fail(SOURCES, line, f"no matching access_log observation for HTTP 200 source_id {source['source_id']!r}")
    for key, (line, _) in manifest_by_request.items():
        if key not in seen:
            problems.append(f"{SUPERVISORY_REQUESTS}:{line}: no matching access_log observation for {key!r}")
    if missing_access_records:
        fail(ACCESS_LOG, 1, f"missing {len(missing_access_records)} original reachable HTTP 200 access record(s)")
    body_count = sum(record["digest_kind"] == "response_body" for record in digests)
    if body_count != 63:
        fail(ACCESS_LOG, 1, f"expected 63 response body digests, got {body_count}")
    return digests


def manifest_request_detail(request):
    if request["method"] == "GET" and not request["post_data"]:
        return ""
    if request["method"] == "POST":
        return f"POST {request['post_data']}"
    return None


def supervisory_request_key(request):
    return (request["method"], request["url"], request["post_data"])


def supervisory_request_spec(request):
    return SUPERVISORY_REQUEST_SPECS.get(supervisory_request_key(request))


def matches_manifest_request(row, request):
    detail = manifest_request_detail(request)
    spec = supervisory_request_spec(request)
    return (detail is not None
            and spec is not None
            and request["started_at"].startswith(CROSSCHECK_DATE + "T")
            and request["http_code"] == "200"
            and request["curl_exit"] == "0"
            and row["purpose"] == spec[0]
            and row["detail"] == detail
            and all(row[field] == request[field] for field in ("host", "final_url", "http_code", "curl_exit")))


def check_scope(tables, fail):
    """Validate ADR-0018 and select the institution IDs from both scope inputs."""
    if not any(row["insurer_id"] == EPOST for _, row in tables[OTHER_INSTITUTIONS]):
        fail(OTHER_INSTITUTIONS, 1, f"{SCOPE_ADR} requires {EPOST!r}")

    included = []
    for name in SCOPE_TABLES:
        for line, row in tables[name]:
            key = row["insurer_id"]
            # Track all current insurers. Of the separately listed institutions,
            # ADR-0018 includes EPOST and excludes mutual aid and K-SURE.
            expected = "true" if name == INSURERS or key == EPOST else "false"
            flag = row["in_denominator"]
            if flag != expected:
                fail(name, line, f"in_denominator={flag!r} for {key!r}, expected {expected!r} under {SCOPE_ADR}")
            if row["scope_adr"] != SCOPE_ADR:
                fail(name, line, f"scope_adr={row['scope_adr']!r} for {key!r}, expected {SCOPE_ADR!r}")
            is_seed = row.get("entity_evidence") == "seed"
            if is_seed and (flag == "true" or expected == "true"):
                fail(name, line, f"entity_evidence='seed' cannot be in the denominator for {key!r}")
            if flag == "true" and not is_seed:
                included.append(key)
    return included


def check_historical_scope(rows, entities, fail):
    name = rn.HISTORICAL_TABLE
    successors = {}
    for line, row in rows:
        scope = row["historical_product_scope"]
        if scope not in rn.HISTORICAL_SCOPES:
            fail(name, line, f"invalid historical_product_scope {scope!r}")
        if row["in_current_assoc_list"] != "false":
            fail(name, line, "historical evidence requires in_current_assoc_list=false")
        for field in ("historical_scope_reason", "disclosure_gap_reason", "product_list_reason"):
            if not row[field].strip():
                fail(name, line, f"missing {field}")

        if row["product_list_status"] == "unqueried":
            expected = rn.product_list_codes(row)
            if row["product_list_reason_codes"] != expected:
                fail(name, line, f"product_list_reason_codes must be {expected!r} for {scope!r}")
        elif scope in rn.HISTORICAL_INACTIVE_REASONS:
            fail(name, line, f"{scope!r} requires product_list_status='unqueried'")

        successor = row["successor_insurer_id"]
        evidence = row["successor_evidence_url"]
        if not successor and not evidence:
            continue
        entity = entities.get(successor)
        if (successor == row["insurer_id"] or entity is None or entity[0] == OTHER_INSTITUTIONS
                or entity[2]["sector"] not in INSURER_SECTORS):
            fail(name, line, f"invalid successor_insurer_id {successor!r}")
        elif row["insurer_id"] and row["insurer_id"] not in successors:
            successors[row["insurer_id"]] = (line, successor)
        try:
            url = urlsplit(evidence)
            valid_url = (url.scheme == "https" and url.hostname and url.username is None
                         and not any(ch.isspace() for ch in evidence))
        except ValueError:
            valid_url = False
        if not valid_url:
            fail(name, line, "successor_evidence_url must be a public HTTPS source")

    for start, (line, current) in successors.items():
        path = [start]
        seen = {start}
        while current:
            path.append(current)
            if current in seen:
                fail(name, line, f"circular successor_insurer_id chain: {' -> '.join(path)}")
                break
            seen.add(current)
            nxt = successors.get(current)
            current = nxt[1] if nxt else None


def check_authority_crosscheck(tables, entities, sources, fail):
    """Verify the dated list joins and their provenance using only local evidence."""
    for source_id, (method, url, post_data, extension) in SUPERVISORY_LIST_REQUESTS.items():
        detail = f"POST {post_data}" if method == "POST" else ""
        if source_id not in sources:
            fail("sources.csv", 1, f"missing supervisory list source {source_id!r}")
            continue
        name, line, source = sources[source_id]
        if (source["url"] != url or source["http_status"] != "200"
                or not source["retrieved_at"].startswith(CROSSCHECK_DATE + "T")
                or not SHA256.fullmatch(source["sha256"])):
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
        if category not in SUPERVISORY_CATEGORIES:
            fail(CROSSCHECK, line, f"unknown supervisory category {category!r}")
            continue
        for column, ref, expected in zip(("fisis_id", "fine_id"), ("fisis_source_id", "fine_source_ids"),
                                         SUPERVISORY_CATEGORIES[category]):
            code = row[column]
            if code:
                if not re.fullmatch(r"[0-9]+", code) or code in seen[column]:
                    fail(CROSSCHECK, line, f"invalid or duplicate {column} {code!r}")
                seen[column].add(code)
            if row[ref] != (expected if code else ""):
                fail(CROSSCHECK, line, f"{ref} disagrees with {column} and supervisory category {category!r}")

        table, key, name = (row[column] for column in ("registry_table", "registry_id", "registry_name"))
        comparison = {"insurers.csv": "matched", rn.HISTORICAL_TABLE: "excluded", "": "missing"}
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
            matched[key] = SUPERVISORY_CATEGORIES[category][0]

    for line, row in tables[INSURERS]:
        key = row["insurer_id"]
        fisis_source = matched.get(key)
        if fisis_source is None:
            fail(INSURERS, line, f"no supervisory cross-check for {key!r}")
            continue
        refs = row["listed_in"].split(";") if row["listed_in"] else []
        if fisis_source not in refs:
            fail(INSURERS, line, f"listed_in requires supervisory list {fisis_source!r} for {key!r}")
        publishers = set()
        for ref in refs:
            if ref == fisis_source:
                publishers.add("FSS")
            elif ref in LIST_SOURCE_PUBLISHERS:
                publishers.add(LIST_SOURCE_PUBLISHERS[ref])
            elif ref in sources:
                fail(INSURERS, line, f"listed_in source {ref!r} is not a supported institution list for {key!r}")
        if len(publishers) >= 2:
            expected = "two_or_more_sources"
        elif publishers:
            expected = "one_source"
        else:
            expected = "seed"
        grade = row.get("entity_evidence")  # Vocabulary validation reports a missing column.
        if grade is not None and grade != expected:
            fail(INSURERS, line, f"entity_evidence={grade!r}, expected {expected!r} for {key!r}")
    return matched


def access_matches(name, line, column, code, raw, fail):
    try:
        expected = rn.host_code(raw)
    except SystemExit:
        fail(name, line, f"unmapped raw access evidence {raw!r}")
        return
    if code != expected:
        fail(name, line, f"{column}={code!r} disagrees with raw access evidence {raw!r} ({expected})")


def source_map(root):
    """Join validated evidence to its entity without counting historical rows as live."""
    problems, denominator, _ = _inspect(root)
    if problems:
        raise ValueError("invalid registry: " + problems[0])
    live = set(denominator)
    links = {}
    for table in ENTITY_TABLES:
        with (Path(root) / "data/registry" / table).open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, strict=True):
                key = row["insurer_id"]
                refs = sorted(s for s in row.get("listed_in", "").split(";") if s)
                if key in links or len(set(refs)) != len(refs):
                    raise ValueError("ambiguous registry mapping")
                links[key] = {"table": table, "in_denominator": key in live, "source_ids": refs}
    if not live <= links.keys():
        raise ValueError("missing institution in registry mapping")
    return links


def main():
    parser = argparse.ArgumentParser(description="Validate the institution registry.")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--denominator", action="store_true", help="print the validated V0 institution IDs")
    output.add_argument("--access-digests", action="store_true", help="print the validated access digest CSV")
    output.add_argument("--registry-dir", type=Path, help="check only cross-references in a standalone CSV export")
    output.add_argument("--source-map", action="store_true", help="print validated joins as JSON")
    args = parser.parse_args()
    if args.source_map:
        try:
            print(json.dumps(source_map(ROOT), ensure_ascii=False, sort_keys=True))
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 1
        return 0
    if args.registry_dir is not None:
        problems = check_references(args.registry_dir)
        if problems:
            print("registry cross-reference errors:\n  " + "\n  ".join(problems))
            return 1
        print("registry cross-references ok")
        return 0
    problems, denominator_ids, digests = _inspect(ROOT)
    if problems:
        print("registry check failed:\n  " + "\n  ".join(problems),
              file=sys.stderr if args.denominator or args.access_digests else sys.stdout)
        return 1
    if args.denominator:
        print("\n".join(denominator_ids))
    elif args.access_digests:
        writer = csv.DictWriter(sys.stdout, fieldnames=ACCESS_DIGEST_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(digests)
    else:
        kinds = Counter(row["digest_kind"] for row in digests)
        print(f"registry check passed ({len(digests)} reachable HTTP 200 observations: "
              f"{kinds['response_body']} response body digests, {kinds['access_record_only']} access record digests)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
