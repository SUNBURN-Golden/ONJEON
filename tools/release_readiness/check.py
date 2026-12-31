#!/usr/bin/env python3
"""Report release evidence coverage; this scaffold does not authorize release.

Exit 0: all purpose rows, features and invariants covered; 1: incomplete; 2: invalid input.
See README.md beside this script for the task ledger and evidence manifest contracts.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
PURPOSE = BUNDLE / "09_제품목적_대응표.md"
TASKS_STATE = ROOT / "docs/blueprint/progress/tasks_state.json"
INVARIANT_TABLE = ROOT / "docs/blueprint/INVARIANT_TESTS.md"
POST_MERGE = frozenset({"merged", "audit_queued", "done"})
ROW_IDS = {f"P{i:02}" for i in range(1, 21)}
INVARIANT_IDS = {f"I{i}" for i in range(1, 19)}
TASK_ID = re.compile(r"T-[A-Z]{2}-\d{2}")
INVARIANT_TEST = re.compile(rf"`({TASK_ID.pattern})/([a-z][a-z0-9]*(?:-[a-z0-9]+)*)`")
# DEC-D-16's confirmation round is a precondition for the two consumer
# comprehension rows. Recording the thresholds or committing PREREG is not a
# passing study; a row closes only with a validated ux_confirmation record.
UX_ROWS = frozenset({"P18", "P19"})

# 09 §6: ADR-0018 limits the survey population and A7 defers automatic
# proposal comparison. Neither changes these in-scope completion requirements.
REQUIRED_ROW_TESTS = {
    "P01": (
        "history-editions-enumerated",
        "denominator-two-path-survey",
        "denominator-agreement-not-completeness",
        "coverage-denominator-basis-independent",
        "daily-check-achievement-rate",
        "Q10",
    ),
    "P18": (
        "flutter integration_test entry_points",
        "누출 시험: 전환 전 서버 요청 본문에 건강 필드 없음",
        "condition-labels-factual",
        "ux-prereg-frozen",
        "ux-confirmation-round-passed",
        "ux-u7-explanation-vs-source",
    ),
}
REQUIRED_ROW_EVIDENCE = {"P01": "coverage_report", "P18": "screen_capture"}

sys.path.insert(0, str(ROOT / "tools" / "ci"))
import ux_result  # noqa: E402

# Completion evidence is a reviewed record, not merely a nonempty file. Each
# record names the artifact kind, the release it was observed against, the
# preserved raw asset it derives from and the task that produced it.
PINNED_R2_LISTING = ROOT / "docs/blueprint/validation/source_checks/archive_listing_raw.json"
RELEASE_ID = re.compile(r"rel:[0-9]{8}-[0-9]+")
TEST_RELEASE_MARKERS = ("test", "fixture", "synthetic", "golden", "case", "mock")
EVIDENCE_ID = re.compile(r"E-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
SHARED_EVIDENCE_ID = "E-SHARED-"
FEATURE_EVIDENCE_ID = "E-F-"
EVIDENCE_KINDS = frozenset({
    "raw_asset", "disclosure_record", "release_record", "coverage_report",
    "review_audit", "screen_capture", "acceptance_log", "sample_approval",
})
EVIDENCE_RECORD_FIELDS = frozenset({
    "path", "kind", "release_id", "raw_asset_sha256", "producing_task",
    "environment", "origin",
})
RELEASE_ENVIRONMENTS = ("release", "production")
VOCABULARY = ROOT / "packages/schemas/vocabulary.json"


def vocabulary_codes(axis):
    """Read one canonical axis from packages/schemas/vocabulary.json."""
    data = json.loads(VOCABULARY.read_text(encoding="utf-8"))
    for entry in data["axes"]:
        if entry["id"] == axis:
            return tuple(value["code"] for value in entry["values"])
    raise ValueError(f"unknown vocabulary axis: {axis}")


# The home/contract view covers every canonical holdings state, not a fixed four.
POLICY_HOLDINGS_STATES = vocabulary_codes("policy_holdings_status")


def holdings_state_expected(result):
    """Expected per-state API/screen payload for P10, derived from the vocabulary."""
    expected = {"confirmed": {"result_ref": result}, "none_declared": {"basis": "user_declaration"}}
    for state in POLICY_HOLDINGS_STATES:
        expected.setdefault(state, {"holdings_amount": None})
    return expected


# Artifacts named by a reviewed execution trace, per 09's completion column.
ROW_CHECKS = {
    "P04": ("label-kinds-complete", ("disclosure", "d02", "label_dictionary")),
    "P06": ("profile-historical-vs-service",
            ("disclosure", "d02", "service_constraints", "fixture_rejection", "hold_trace")),
    "P07": ("partial-hold-independent-contract-kept",
            ("sample_approval", "confirmed_snapshot", "contract_detail", "partial_hold")),
    "P08": ("integration_test what_if_boundary_days",
            ("disclosure", "d02", "release", "boundary_calculation", "mobile_boundary")),
    "P10": (f"integration_test home_states_{len(POLICY_HOLDINGS_STATES)}",
            ("sample_approval", "confirmed_snapshot", "calculation",
             "holdings_states_api", "holdings_states_screens")),
}
ENROLLMENT_KINDS = ("real_enrollment_pdf", "redacted_enrollment_pdf")
INPUT_KINDS = ("public_disclosure", "released_product_twin", *ENROLLMENT_KINDS)
RUN_BINDING_PREFIX = "ONJEON_ACCEPTANCE "
# T-KN-08's acceptance denominator, also listed in data/label-dictionary/README.md.
LABEL_KINDS = {"보장 대상", "지급 사유", "제외", "면책", "감액", "한도", "갱신", "가입 제약", "담보 간 관계", "특약 종속"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def strings(value):
    return (isinstance(value, list) and bool(value)
            and all(isinstance(s, str) and s.strip() for s in value)
            and len(set(value)) == len(value))


def read_tasks(registry):
    data = read_json(registry)
    require(isinstance(data, dict) and isinstance(data.get("tasks"), list),
            "registry.tasks must be a list")
    tasks = {}
    for task in data["tasks"]:
        require(isinstance(task, dict), "task must be an object")
        tid = task.get("id")
        require(isinstance(tid, str) and TASK_ID.fullmatch(tid) and tid not in tasks,
                f"invalid or duplicate task: {tid}")
        tasks[tid] = task
    require(tasks, "empty task registry")
    return data, tasks


def read_invariants(path, tasks):
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|") or not re.fullmatch(r"I\d+", cells[0]):
            continue
        iid = cells[0]
        require(iid in INVARIANT_IDS and iid not in rows and len(cells) == 2,
                f"unexpected, duplicate or malformed invariant row: {iid}")
        owners = {}
        for entry in cells[1].split(","):
            mapping = INVARIANT_TEST.fullmatch(entry.strip())
            require(mapping, f"{iid}: invalid invariant task/test reference: {entry}")
            owner, name = mapping.groups()
            require(name not in owners and owner in tasks,
                    f"{iid}: unknown owner or duplicate test: {owner}/{name}")
            task = tasks[owner]
            required = task.get("required_test_ids")
            require(strings(required) and name in required,
                    f"{iid}: {owner}/{name} missing from required_test_ids")
            tests = task.get("tests")
            declaration = re.compile(rf"^시험 {re.escape(name)}(?=[:( ])")
            require(strings(tests) and sum(bool(declaration.match(test)) for test in tests) == 1,
                    f"{iid}: {owner}/{name} needs one named test in tests")
            owners[name] = owner
        rows[iid] = {"tasks": sorted(set(owners.values())), "acceptance_tests": list(owners),
                     "test_owners": owners}
    require(set(rows) == INVARIANT_IDS, f"missing invariant rows: {sorted(INVARIANT_IDS - rows.keys())}")
    return rows


def read_contract(registry, purpose):
    data, task_records = read_tasks(registry)
    tasks = task_records.keys()

    rows, columns, evidence_columns = {}, None, None
    declared_evidence = set()
    for line in purpose.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("|"):
            columns = evidence_columns = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "#":
            columns = [i for i, c in enumerate(cells) if c.startswith("구현 작업")]
            evidence_columns = [i for i, c in enumerate(cells) if c.startswith("증거 ID")]
        elif re.fullmatch(r"P\d+", cells[0]):
            pid = cells[0]
            require(pid in ROW_IDS and pid not in rows, f"unexpected/duplicate row: {pid}")
            require(columns and len(columns) == 1 and columns[0] < len(cells),
                    f"{pid}: missing implementation tasks column")
            require(evidence_columns and len(evidence_columns) == 1
                    and evidence_columns[0] < len(cells),
                    f"{pid}: missing evidence ID column")
            refs = [s.strip().strip("`") for s in cells[columns[0]].split(",")]
            require(strings(refs) and set(refs) <= tasks, f"{pid}: invalid/unknown tasks")
            ids = [s.strip().strip("`") for s in cells[evidence_columns[0]].split(",")]
            require(strings(ids) and all(EVIDENCE_ID.fullmatch(i) for i in ids),
                    f"{pid}: invalid evidence IDs")
            require(all(i == f"E-{pid}" or i.startswith(f"E-{pid}-") for i in ids),
                    f"{pid}: evidence IDs must use the row's E-{pid} namespace")
            require(not (set(ids) & declared_evidence), f"{pid}: duplicate evidence ID")
            declared_evidence.update(ids)
            rows[pid] = {"tasks": refs, "row": pid, "evidence_ids": ids}
            if pid in ROW_CHECKS:
                rows[pid]["acceptance_tests"] = [ROW_CHECKS[pid][0]]
            if pid in REQUIRED_ROW_TESTS:
                rows[pid].setdefault("acceptance_tests", []).extend(REQUIRED_ROW_TESTS[pid])
    require(set(rows) == ROW_IDS, f"missing purpose rows: {sorted(ROW_IDS - rows.keys())}")

    features = {}
    require(isinstance(data.get("feature_registry"), list) and data["feature_registry"],
            "feature_registry must be a nonempty list")
    for feature in data["feature_registry"]:
        require(isinstance(feature, dict), "feature must be an object")
        fid = feature.get("id")
        require(isinstance(fid, str) and fid.strip() and fid not in features,
                f"invalid/duplicate feature: {fid}")
        require(strings(feature.get("tasks")) and set(feature["tasks"]) <= tasks,
                f"{fid}: invalid/unknown tasks")
        require(strings(feature.get("acceptance_tests")), f"{fid}: missing acceptance tests")
        require(type(feature.get("excluded")) is bool, f"{fid}: excluded must be boolean")
        features[fid] = feature
    return task_records, rows, features


def read_manifest(directory, tasks, rows, features):
    path = directory / "readiness.json"
    # Missing evidence is incomplete, never an empty passing denominator.
    if not directory.exists():
        return {"rows": {}, "features": {}, "invariants": {}, "evidence_records": {}}
    require(directory.is_dir(), "evidence must be a directory")
    if not path.exists():
        return {"rows": {}, "features": {}, "invariants": {}, "evidence_records": {}}
    data = read_json(path)
    require(isinstance(data, dict), "readiness.json must be an object")
    require(type(data.get("version")) is int and data["version"] == 1,
            "readiness.json version must be 1")
    require({"version", "rows", "features"} <= set(data)
            <= {"version", "task_states", "rows", "features", "invariants", "evidence_records"},
            "readiness.json requires version, rows, features, "
            "with optional invariants, evidence_records and legacy task_states")
    legacy_states = data.pop("task_states", {})
    require(isinstance(legacy_states, dict) and set(legacy_states) <= tasks
            and all(isinstance(state, str) for state in legacy_states.values()),
            "legacy task_states must map registered task IDs to state strings")
    records = data.pop("evidence_records", {})
    require(isinstance(records, dict), "evidence_records must be an object")
    paths = set()
    for eid, record in records.items():
        require(isinstance(eid, str) and EVIDENCE_ID.fullmatch(eid),
                f"invalid evidence record ID: {eid}")
        require(isinstance(record, dict) and set(record) == EVIDENCE_RECORD_FIELDS,
                f"{eid}: expected {', '.join(sorted(EVIDENCE_RECORD_FIELDS))}")
        require(all(nonempty(record[field]) for field in EVIDENCE_RECORD_FIELDS),
                f"{eid}: evidence record fields must be nonempty strings")
        require(record["kind"] in EVIDENCE_KINDS, f"{eid}: unknown evidence kind")
        require(record["producing_task"] in tasks,
                f"{eid}: unknown producing task {record['producing_task']}")
        require(record["path"] not in paths, f"{eid}: duplicate evidence path")
        paths.add(record["path"])
    data["evidence_records"] = records
    data.setdefault("invariants", {})
    for key, known in (("rows", rows), ("features", features), ("invariants", INVARIANT_IDS)):
        require(isinstance(data[key], dict), f"{key} must be an object")
        require(set(data[key]) <= set(known), f"{key}: unknown IDs {sorted(set(data[key]) - set(known))}")
        for item_id, record in data[key].items():
            require(isinstance(record, dict), f"{item_id}: evidence record must be an object")
            fields = {"environment", "evidence", "acceptance_tests", "excluded", "scope_decision"}
            if key == "rows" and item_id in ROW_CHECKS:
                fields.add("origin")
            if key == "rows" and item_id in UX_ROWS:
                fields.add("ux_confirmation")
            require(set(record) <= fields,
                    f"{item_id}: unknown evidence fields")
    return data


def read_task_states(path, tasks):
    data = read_json(path)
    require(isinstance(data, dict) and set(data) == {"version", "tasks"},
            "tasks_state.json requires version and tasks")
    require(type(data["version"]) is int and data["version"] == 1,
            "tasks_state.json version must be 1")
    records = data["tasks"]
    require(isinstance(records, dict), "tasks_state.json tasks must map task IDs to records")
    for tid, record in records.items():
        require(tid in tasks, f"tasks_state.json: unknown task {tid}")
        require(isinstance(record, dict) and set(record) == {"state", "merge_sha", "evidence_path"},
                f"{tid}: expected state, merge_sha and evidence_path")
        for field in ("state", "evidence_path"):
            value = record[field]
            require(value is None or isinstance(value, str) and value.strip(),
                    f"{tid}: {field} must be a nonempty string or null")
        sha = record["merge_sha"]
        require(sha is None or isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) and sha.strip("0"),
                f"{tid}: expected a full merge commit SHA or null")
    return records


def artifact_problem(directory, reference):
    if not isinstance(reference, str) or not reference.strip() or "\x00" in reference:
        return "invalid artifact path"
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts:
        return f"artifact must be relative within evidence directory: {reference}"
    try:
        path = (directory / relative).resolve()
        if not path.is_relative_to(directory.resolve()):
            return f"artifact escapes evidence directory: {reference}"
        if not path.is_file() or not path.read_bytes().strip():
            return f"missing/empty artifact: {reference}"
    except (OSError, RuntimeError):
        return f"unreadable artifact: {reference}"
    return None


def task_state_problem(tid, record, directory):
    state = record.get("state")
    if state not in POST_MERGE:
        return f"{tid}: not post_merge (state={state or 'missing'})"
    if record["merge_sha"] is None:
        return f"{tid}: missing merge SHA"
    if record["evidence_path"] is None:
        return f"{tid}: missing task evidence path"
    problem = artifact_problem(directory, record["evidence_path"])
    if problem:
        return f"{tid}: task evidence {problem}"
    return None


def task_state_problems(items, states, directory):
    linked = {tid for item in items for tid in item["tasks"]}
    return {tid: task_state_problem(tid, states.get(tid, {}), directory) for tid in linked}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def read_pinned_listing(path=None):
    data = read_json(Path(path) if path else PINNED_R2_LISTING)
    require(isinstance(data, dict) and data.get("listing_rule") == "key-sha256-v1"
            and isinstance(data.get("objects"), dict) and data["objects"],
            "pinned R2 listing must be a nonempty key-sha256-v1 object map")
    return data["objects"]


def item_paths(record):
    paths = record.get("evidence")
    paths = list(paths) if isinstance(paths, list) else []
    logs = record.get("acceptance_tests")
    if isinstance(logs, list):
        paths.extend(log["log"] for log in logs
                     if isinstance(log, dict) and isinstance(log.get("log"), str))
    return [path for path in paths if isinstance(path, str)]


def evidence_record_problem(record, linked_tasks, listing):
    environment = record["environment"]
    if environment not in RELEASE_ENVIRONMENTS:
        return f"environment={environment} is not release/production"
    if record["origin"] != "pipeline":
        return f"origin={record['origin']} is not pipeline"
    release_id = record["release_id"]
    if (not RELEASE_ID.fullmatch(release_id)
            or any(marker in release_id.lower() for marker in TEST_RELEASE_MARKERS)):
        return f"release_id={release_id} is test or invalid"
    digest = record["raw_asset_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        return "raw_asset_sha256 must be 64 lowercase hex characters"
    key = f"objects/sha256/{digest[:2]}/{digest[2:4]}/{digest}"
    if listing.get(key) != digest:
        return f"raw asset {digest} is absent from the pinned R2 listing"
    if linked_tasks is not None and record["producing_task"] not in linked_tasks:
        return (f"producing task {record['producing_task']} is not linked to any item "
                "that references this evidence")
    parts = Path(record["path"]).parts
    if parts and TASK_ID.fullmatch(parts[0]) and parts[0] != record["producing_task"]:
        return (f"producing task {record['producing_task']} does not own evidence path "
                f"{record['path']}")
    return None


def evidence_problems(items, records, listing):
    """Validate every referenced record against the tasks that own it."""
    owners = {}
    for item, record in items:
        for path in item_paths(record):
            owners.setdefault(path, set()).update(item["tasks"])
    problems = {}
    for eid, record in records.items():
        problem = evidence_record_problem(record, owners.get(record["path"]), listing)
        if problem:
            problems[eid] = problem
    return problems


def evidence_id_problem(item, record, records_by_path):
    referenced = [records_by_path[path] for path in item_paths(record)
                  if path in records_by_path]
    if item.get("row"):
        row = item["row"]
        declared = item.get("evidence_ids", [])
        for eid in referenced:
            if eid.startswith(SHARED_EVIDENCE_ID):
                continue
            if not any(eid == base or eid.startswith(base + "-") for base in declared):
                return f"{eid}: evidence ID is not declared for {row}"
        for base in declared:
            if not any(eid == base or eid.startswith(base + "-") for eid in referenced):
                return f"{row}: missing evidence record for declared evidence ID {base}"
    elif "id" in item:  # Only feature registry entries use the feature namespace.
        for eid in referenced:
            if not (eid.startswith(FEATURE_EVIDENCE_ID) or eid.startswith(SHARED_EVIDENCE_ID)):
                return f"{eid}: feature evidence ID must start with {FEATURE_EVIDENCE_ID}"
    return None


def service_record(data, name):
    require(isinstance(data, dict), f"expected a JSON object in {name}")
    require(data.get("is_service_evidence", True) is True
            and data.get("profile", "service_conformance") == "service_conformance"
            and ("kind" not in data or data["kind"] in INPUT_KINDS)
            and data.get("origin", "pipeline") == "pipeline"
            and data.get("fixture_only", False) is False,
            f"{name}: historical or non-service evidence cannot close row")
    require(data.get("environment", "release") in ("release", "production"),
            f"{name}: evidence must be production or release")
    require(data.get("publication_state") != "fixture_only",
            f"{name}: fixture_only publication_state cannot close release row")
    return data


def evidence_object(path):
    return service_record(read_json(path), path.name)


def verified_bytes(path, digest, name):
    content = path.read_bytes()
    require(hashlib.sha256(content).hexdigest() == digest, f"{name} hash mismatch")
    return content


def cargo_test_output(log, name):
    """Return the named passing case's captured lines, or None if it did not pass."""
    # Cargo may run several test binaries, including ones with no selected cases.
    suites = re.split(r"^running ([0-9]+) tests?\n", log, flags=re.MULTILINE)
    if log.count("\ntest result: ") != len(suites[1::2]):
        return None
    outcomes = []
    for count, suite in zip(suites[1::2], suites[2::2]):
        output, _, summary = suite.partition("\ntest result: ")
        totals = re.match(r"ok\. ([0-9]+) passed; 0 failed; ([0-9]+) ignored; 0 measured; [0-9]+ filtered out;", summary)
        if not totals:
            return None
        total_passed, total_ignored = map(int, totals.groups())
        results, _, captures = output.partition("\nsuccesses:\n")
        cases = re.findall(r"^test (.+?) \.\.\. (.+)$", results, re.MULTILINE)
        passed = sum(status == "ok" for _, status in cases)
        ignored = sum(status.partition(", ")[0] == "ignored" for _, status in cases)
        # Unrelated tests may interleave their output with libtest's lines.
        if (int(count) != total_passed + total_ignored or len(cases) != passed + ignored
                or passed > total_passed or ignored > total_ignored):
            return None
        outcomes.extend((case, status, captures) for case, status in cases
                        if case.split("::")[-1] in (name, name.replace("-", "_")))
    if len(outcomes) != 1 or outcomes[0][1] != "ok":
        return None
    case, _, captures = outcomes[0]
    # --show-output groups captured lines by the fully qualified case name.
    captures = captures.partition("\nsuccesses:\n")[0]
    blocks = re.split(r"^---- (.+) stdout ----\n", captures, flags=re.MULTILINE)
    matching = [lines for owner, lines in zip(blocks[1::2], blocks[2::2]) if owner == case]
    return matching[0].splitlines() if len(matching) == 1 else []


def flutter_test_output(log, name):
    """Return print messages from the named passing case, or None if it did not pass."""
    try:
        events = [json.loads(line, object_pairs_hook=unique_object) for line in log.splitlines() if line.strip()]
    except ValueError:
        return None
    if not events or not all(isinstance(event, dict) for event in events):
        return None
    if (events[-1].get("type") != "done" or events[-1].get("success") is not True
            or any(event.get("type") == "done" for event in events[:-1])):
        return None
    starts = [(i, event["test"]) for i, event in enumerate(events)
              if event.get("type") == "testStart" and isinstance(event.get("test"), dict)]
    named = [(i, case) for i, case in starts if case.get("name") in (name, name.removeprefix("integration_test "))]
    if len(named) != 1:
        return None
    start, case = named[0]
    case_id = case.get("id")
    suites = [event.get("suite") for event in events[:start] if event.get("type") == "suite"]
    suite = [s for s in suites if isinstance(s, dict) and s.get("id") == case.get("suiteID")]
    if (type(case_id) is not int or sum(t.get("id") == case_id for _, t in starts) != 1
            or type(case.get("suiteID")) is not int or len(suite) != 1
            or not isinstance(suite[0].get("path"), str)
            or "integration_test" not in Path(suite[0]["path"].replace("\\", "/")).parts[:-1]
            or not isinstance(case.get("metadata"), dict) or case["metadata"].get("skip") is not False):
        return None
    finished = [(i, event) for i, event in enumerate(events)
                if event.get("type") in ("testDone", "error") and event.get("testID") == case_id]
    if len(finished) != 1:
        return None
    end, result = finished[0]
    if not (end > start and result["type"] == "testDone" and type(result["testID"]) is int
            and result.get("result") == "success" and result.get("skipped") is False and result.get("hidden") is False):
        return None
    return [event["message"] for event in events[start + 1:end]
            if event.get("type") == "print" and type(event.get("testID")) is int and event["testID"] == case_id
            and isinstance(event.get("message"), str)]


def check_run_binding(output, trace, **inputs):
    markers = [line.removeprefix(RUN_BINDING_PREFIX) for line in output if line.startswith(RUN_BINDING_PREFIX)]
    require(len(markers) == 1, "named acceptance test must emit one run binding")
    binding = service_record(json.loads(markers[0], object_pairs_hook=unique_object), "acceptance run binding")
    for field, expected in dict(inputs, run_id=trace["run_id"], kind=trace["kind"]).items():
        value = binding.get(field)
        if isinstance(expected, set):
            matches = value == [] if not expected else strings(value) and set(value) == expected
        else:
            matches = type(value) is type(expected) and value == expected
        require(matches, f"acceptance run binding does not match observed {field}")
    decision = binding.get("decision")
    require(binding.get("publication_state") != "fixture_only"
            and binding.get("release_kind", "production") == "production"
            and binding.get("provider_kind", "live") == "live"
            and ("decision" not in binding
                 or (isinstance(decision, dict) and decision.get("by") == "review_decision")),
            "acceptance run binding reports non-service evidence")
    return binding


def check_captures(report, keys, artifact):
    captures = report.get("captures")
    require(isinstance(captures, dict) and set(captures) == set(keys), "missing screen captures")
    for key, capture in captures.items():
        require(isinstance(capture, dict), f"invalid {key} capture")
        verified_bytes(artifact(capture.get("path")), capture.get("sha256"), f"{key} capture")


def check_review_decisions(trace, reports, artifact, row, valid_evidence, listing):
    disclosure = reports["disclosure"]
    sources = disclosure.get("disclosure_ids")
    require(disclosure.get("kind") == "public_disclosure" and strings(sources)
            and all(re.fullmatch(r"raw:sha256:[0-9a-f]{64}", source) for source in sources),
            "missing preserved public disclosure")
    require(valid_evidence[trace["artifacts"]["disclosure"]] in sources,
            "disclosure does not match its registered raw asset")
    if listing is None:
        listing = read_pinned_listing()
    for source in sources:
        digest = source.removeprefix("raw:sha256:")
        require(listing.get(f"objects/sha256/{digest[:2]}/{digest[2:4]}/{digest}") == digest,
                "disclosure absent from pinned raw objects")
    gate = reports["d02"]
    require(gate.get("gate") == "D-02" and gate.get("fulfilled") is True, "missing D-02 fulfillment")
    decisions = trace.get("review_decisions")
    require(isinstance(decisions, dict) and decisions, "missing ReviewDecision evidence")
    audits = {}
    for decision_id, reference in decisions.items():
        decision = evidence_object(artifact(reference))
        require(re.fullmatch(r"rd:[0-9A-HJKMNP-TV-Z]{26}", decision_id)
                and decision.get("id") == decision_id, "ReviewDecision ID mismatch")
        require(decision.get("environment") == "production", "ReviewDecision must be production")
        allowed = ("accepted", "hold", "rejected") if row == "P06" else ("accepted",)
        require(decision.get("outcome") in allowed, "unusable ReviewDecision outcome")
        audit_bytes = verified_bytes(artifact(decision.get("audit_log")), decision.get("audit_log_sha256"),
                                     "ReviewDecision audit log")
        audit = service_record(json.loads(audit_bytes, object_pairs_hook=unique_object), "review audit")
        require(audit.get("environment", "production") == "production", "ReviewDecision audit must be production")
        require(audit.get("review_decision_id") == decision_id
                and audit.get("decision_id", decision_id) == decision_id
                and decision.get("disclosure_id") in sources
                and valid_evidence[reference] == decision["disclosure_id"]
                and valid_evidence[decision["audit_log"]] == decision["disclosure_id"]
                and audit.get("disclosure_id") == decision["disclosure_id"]
                and audit.get("outcome") == decision["outcome"],
                "audit does not match the ReviewDecision, disclosure and outcome")
        families = decision.get("provider_family_labels")
        require(strings(families) and len({f.strip().casefold() for f in families}) >= 2
                and strings(audit.get("provider_family_labels"))
                and set(families) == set(audit["provider_family_labels"])
                and audit.get("provider_kind") == "live", "missing live multi-family review execution")
        if row == "P04":
            approved = audit.get("approved_assertions")
            ids = decision.get("approved_assertion_ids")
            require(strings(ids) and isinstance(approved, dict) and set(ids) == approved.keys(),
                    "decision and audit disagree on approved assertions")
        audits[decision_id] = audit
    return audits


def check_label_kinds(trace, reports, audits, artifact, definitions, output):
    dictionary = reports["label_dictionary"]
    kinds = dictionary.get("label_kinds")
    require(dictionary.get("approved") is True and strings(kinds) and LABEL_KINDS <= set(kinds),
            "missing approved label dictionary")
    claims = trace.get("label_kinds")
    require(isinstance(claims, dict) and set(kinds) == claims.keys(), "missing label kinds")
    counted = set()
    used_decisions = set()
    used_disclosures = set()
    realizes_assertions = set()
    confirmed_editions = set()
    for label, claim in claims.items():
        require(isinstance(claim, dict) and claim.get("origin") == "pipeline"
                and claim.get("review_status") == "accepted"
                and isinstance(claim.get("decision"), dict) and claim["decision"].get("by") == "review_decision"
                and isinstance(claim.get("review_decision_id"), str)
                and claim["review_decision_id"] in audits
                and claim["decision"].get("ref", claim["review_decision_id"]) == claim["review_decision_id"],
                f"{label}: missing accepted reviewed assertion")
        service_record(claim, f"{label} claim")
        for field, schema in (("assertion_id", "AssertionId"), ("clause_ref", "ClauseRef")):
            value = claim.get(field)
            require(isinstance(value, str) and re.fullmatch(definitions[schema]["pattern"], value),
                    f"{label}: missing/invalid {field}")
        assertion_id, clause = claim["assertion_id"], claim["clause_ref"]
        require(assertion_id not in counted, f"{label}: assertion already counted")
        counted.add(assertion_id)
        decision_id = claim["review_decision_id"]
        audit = audits[decision_id]
        approved = audit["approved_assertions"].get(assertion_id)
        require(isinstance(approved, dict) and approved.get("label_kind") == label
                and approved.get("clause_ref") == clause and approved.get("origin") == "pipeline"
                and approved.get("review_status", "accepted") == "accepted"
                and ("decision" not in approved
                     or (isinstance(approved["decision"], dict)
                         and approved["decision"].get("by") == "review_decision"
                         and approved["decision"].get("ref", decision_id) == decision_id))
                and approved.get("criticality") in ("c0", "c1", "c2"),
                f"{label}: review did not approve this assertion, kind and clause")
        service_record(approved, f"{label} approved assertion")
        basis = evidence_object(artifact(claim.get("basis")))
        clauses = basis.get("clauses")
        source = audit["disclosure_id"]
        _, _, source_prefix, _, doc_role, _ = clause.split(":", 5)
        terms_clause = doc_role in ("terms", "rider_terms", "annex")
        require(basis.get("kind") == "public_disclosure" and isinstance(clauses, dict)
                and clauses.get(clause) == source and source.removeprefix("raw:sha256:").startswith(source_prefix)
                and (approved["criticality"] != "c0" or terms_clause)
                and (label != "가입 제약" or terms_clause or doc_role == "business_method"),
                f"{label}: basis is not an original clause in the reviewed disclosure")
        used_decisions.add(decision_id)
        used_disclosures.add(source)
        if approved["criticality"] == "c0":
            segment = clause.removeprefix("clause:").split("/", 1)[0]
            link_decision, link_assertion, edition_id = check_terms_edition(
                basis, segment, source, audits, definitions, label)
            used_decisions.add(link_decision)
            realizes_assertions.add(link_assertion)
            confirmed_editions.add(edition_id)
    require(counted.isdisjoint(realizes_assertions), "realizes assertion cannot be counted as a label kind")
    check_run_binding(output, trace, disclosure_ids=used_disclosures, review_decision_ids=used_decisions,
                      assertion_ids=counted, realizes_assertion_ids=realizes_assertions,
                      terms_edition_ids=confirmed_editions)


def check_terms_edition(basis, segment, source, audits, definitions, label):
    message = f"{label}: C0 basis needs a current accepted realizes link to a confirmed terms edition"
    realizes = basis.get("realizes")
    link = realizes.get(segment) if isinstance(realizes, dict) else None
    require(isinstance(link, dict) and link.get("origin") == "pipeline"
            and link.get("current") is True and link.get("review_status") == "accepted"
            and isinstance(link.get("decision"), dict) and link["decision"].get("by") == "review_decision",
            message)
    service_record(link, f"{label} realizes link")
    decision_id, assertion_id = link.get("review_decision_id"), link.get("assertion_id")
    edition_id = link.get("terms_edition_id")
    require(isinstance(decision_id, str) and decision_id in audits
            and link["decision"].get("ref", decision_id) == decision_id
            and isinstance(assertion_id, str)
            and re.fullmatch(definitions["AssertionId"]["pattern"], assertion_id)
            and isinstance(edition_id, str)
            and re.fullmatch(definitions["TermsEditionId"]["pattern"], edition_id)
            and link.get("object", edition_id) == edition_id
            and link.get("subject", segment) == segment
            and link.get("predicate", "realizes") == "realizes",
            message)
    audit = audits[decision_id]
    approved = audit["approved_assertions"].get(assertion_id)
    require(audit["disclosure_id"] == source and isinstance(approved, dict) and approved.get("origin") == "pipeline"
            and approved.get("review_status", "accepted") == "accepted"
            and ("decision" not in approved
                 or (isinstance(approved["decision"], dict)
                     and approved["decision"].get("by") == "review_decision"
                     and approved["decision"].get("ref", decision_id) == decision_id))
            and approved.get("predicate") == "realizes" and approved.get("subject") == segment
            and approved.get("object") == edition_id
            and approved.get("edition_status") == "confirmed",
            message)
    service_record(approved, f"{label} approved realizes")
    editions = basis.get("terms_editions")
    edition = editions.get(edition_id) if isinstance(editions, dict) else None
    require(isinstance(edition, dict) and edition.get("origin", "pipeline") == "pipeline", message)
    service_record(edition, f"{label} terms edition")
    accepted_realizes = edition.get("accepted_realizes")
    edition_decision = edition.get("decision")
    edition_review_id = edition.get("review_decision_id")
    require(edition.get("id") == edition_id
            and edition.get("edition_status") == "confirmed"
            and edition.get("review_status", "accepted") == "accepted"
            and strings(accepted_realizes) and assertion_id in accepted_realizes
            and all(re.fullmatch(definitions["AssertionId"]["pattern"], aid) for aid in accepted_realizes)
            and ("review_decision_id" not in edition or edition_review_id in audits)
            and ("decision" not in edition
                 or (isinstance(edition_decision, dict)
                     and edition_decision.get("by") == "review_decision"
                     and ("ref" not in edition_decision or edition_decision["ref"] in audits)
                     and ("review_decision_id" not in edition
                          or edition_decision.get("ref", edition_review_id) == edition_review_id)))
            and not edition.get("missing") and not edition.get("missing_parts")
            and not edition.get("unreviewed_mismatch") and not edition.get("unreviewed_mismatches"),
            message)
    return decision_id, assertion_id, edition_id


def check_service_run(trace, reports, audits, output):
    require(trace.get("profile") == "service_conformance" and trace.get("fixture_rejected") is True,
            "missing service fixture rejection")
    require(type(trace.get("hold_engine_calls")) is int and trace["hold_engine_calls"] == 0,
            "hold must record zero engine calls")
    for role in ("service_constraints", "fixture_rejection", "hold_trace"):
        report = reports[role]
        require(report.get("profile") == "service_conformance" and report.get("is_service_evidence") is True
                and report.get("run_id") == trace["run_id"] and report.get("kind") == "public_disclosure",
                f"{role}: missing matching service run")
    constraints = reports["service_constraints"]
    require(strings(constraints.get("review_decision_ids"))
            and set(constraints["review_decision_ids"]) == trace["review_decisions"].keys()
            and strings(constraints.get("disclosure_ids"))
            and set(constraints["disclosure_ids"]) == {audit["disclosure_id"] for audit in audits.values()}
            and type(constraints.get("violations")) is int and constraints["violations"] == 0,
            "service constraints did not pass for the reviewed decisions")
    require(reports["fixture_rejection"].get("fixture_rejected") is True,
            "service loader did not reject fixture")
    hold = reports["hold_trace"]
    decisions = hold.get("review_decision_ids", [hold.get("review_decision_id")])
    sources = hold.get("disclosure_ids", [hold.get("disclosure_id")])
    require(strings(decisions) and set(decisions) <= audits.keys() and strings(sources)
            and set(sources) == {audits[d]["disclosure_id"] for d in decisions},
            "hold trace must identify the reviewed decision and its disclosure")
    if len(decisions) > 1 or "review_decision_id" in hold or "disclosure_id" in hold:
        decision = hold.get("review_decision_id")
        require(decision in decisions and hold.get("disclosure_id") == audits[decision]["disclosure_id"],
                "hold trace decision and disclosure do not match its reviewed inputs")
    else:
        decision = decisions[0]
    require(hold.get("decision_id", decision) == decision, "hold trace has conflicting decision IDs")
    calls = hold.get("hold_engine_calls")
    require(type(calls) is int and calls == 0, "hold trace must record zero engine calls")
    binding = check_run_binding(output, trace, profile=trace["profile"], review_decision_ids=set(audits),
                                disclosure_ids={audit["disclosure_id"] for audit in audits.values()},
                                review_decision_id=decision, disclosure_id=audits[decision]["disclosure_id"])
    require(binding.get("fixture_rejected", True) is True
            and type(binding.get("hold_engine_calls", 0)) is int and binding.get("hold_engine_calls", 0) == 0
            and type(binding.get("violations", 0)) is int and binding.get("violations", 0) == 0,
            "acceptance run binding contradicts observed service run")


def check_boundary_run(trace, reports, artifact, definitions, output):
    release = reports["release"]
    release_id = trace.get("release_id")
    require(isinstance(release_id, str) and re.fullmatch(definitions["ReleaseId"]["pattern"], release_id)
            and release.get("id") == release_id and release.get("release_id", release_id) == release_id
            and release.get("release_kind") == "production"
            and release.get("publication_state") == "released"
            and strings(release.get("review_decision_ids"))
            and set(release["review_decision_ids"]) == trace["review_decisions"].keys(),
            "product release does not trace to the reviewed decisions")
    require(trace.get("publication_state") == "released"
            and trace.get("release_kind", "production") == "production",
            "trace does not record the released publication state")
    for role in ("boundary_calculation", "mobile_boundary"):
        report = reports[role]
        require(report.get("release_id") == release_id and report.get("run_id") == trace["run_id"]
                and report.get("publication_state") == "released"
                and report.get("release_kind", "production") == "production"
                and report.get("kind") == trace["kind"], f"{role.replace('_', ' ')} does not trace to release run")
    results = reports["boundary_calculation"].get("boundary_results")
    mobile = reports["mobile_boundary"]
    require(isinstance(results, dict) and {"reduction", "exemption"} <= results.keys()
            and all(nonempty(value) for value in results.values()) and mobile.get("displayed_results") == results,
            "mobile results do not match the calculated boundary days")
    check_captures(mobile, results, artifact)
    check_run_binding(output, trace, release_id=release_id, publication_state=release["publication_state"])


def check_private_sample(trace, reports, artifact, row, output):
    approval = reports["sample_approval"]
    sample = trace.get("sample_id")
    require(nonempty(sample) and approval.get("sample_id") == sample
            and trace.get("kind") in ENROLLMENT_KINDS
            and approval.get("kind") == trace["kind"] and approval.get("gate") == "D-17"
            and approval.get("approved_for_use") is True, "missing D-17 approval for the actual sample")
    snapshot = reports["confirmed_snapshot"]
    require(snapshot.get("sample_id") == sample and snapshot.get("kind") == trace["kind"]
            and snapshot.get("user_confirmed") is True and nonempty(snapshot.get("id"))
            and snapshot.get("snapshot_id", snapshot["id"]) == snapshot["id"],
            "confirmed snapshot does not trace to approved sample")
    roles = ("contract_detail", "partial_hold") if row == "P07" else (
        "calculation", "holdings_states_api", "holdings_states_screens")
    for role in roles:
        report = reports[role]
        require(report.get("sample_id") == sample and report.get("snapshot_id") == snapshot["id"]
                and report.get("kind") == trace["kind"] and report.get("run_id") == trace["run_id"],
                f"{role} does not trace to confirmed snapshot and approved sample run")
    if row == "P07":
        fields = snapshot.get("confirmed_fields")
        detail = reports["contract_detail"]
        require(isinstance(fields, dict) and {"edition", "coverages", "amounts"} <= fields.keys()
                and all(nonempty(value) for value in fields.values()) and detail.get("displayed_fields") == fields,
                "contract detail does not match confirmed edition, coverages and amounts")
        check_captures(detail, ["contract_detail"], artifact)
        hold = reports["partial_hold"]
        require(hold.get("dependent_status") in ("partial", "held") and hold.get("independent_kept") is True,
                "missing observed partial hold with independent result preserved")
    else:
        result = reports["calculation"].get("result_ref")
        require(nonempty(result), "missing confirmed calculation result")
        api = reports["holdings_states_api"].get("states")
        screens = reports["holdings_states_screens"]
        expected = holdings_state_expected(result)
        require(api == expected and screens.get("displayed_states") == api,
                "API and screens must agree on every canonical holdings state "
                "(confirmed, pending_confirmation, none_declared, unknown, skipped)")
        check_captures(screens, expected, artifact)
    check_run_binding(output, trace, sample_id=sample, snapshot_id=snapshot["id"])


def check_row_origin(row, record, directory, valid_logs, valid_evidence, listing):
    # Only open files already checked by the normal manifest path and log checks.
    def artifact(reference):
        require(isinstance(reference, str) and reference in valid_evidence,
                f"missing/unregistered origin artifact: {reference}")
        return directory / reference

    origin = record.get("origin")
    require(isinstance(origin, str) and origin in valid_evidence, "missing/unregistered origin evidence")
    trace = evidence_object(directory / origin)
    require(trace.get("row") == row, "origin trace belongs to a different row")
    test, roles = ROW_CHECKS[row]
    require(test in valid_logs and trace.get("acceptance_log") == valid_logs[test],
            f"origin must reference the passing {test} log")
    log_bytes = verified_bytes(directory / valid_logs[test], trace.get("acceptance_log_sha256"), "acceptance log")
    log = log_bytes.decode("utf-8").replace("\r\n", "\n")
    output = flutter_test_output(log, test) if row in ("P08", "P10") else cargo_test_output(log, test)
    require(output is not None, f"acceptance log does not show a completed pass for {test}")
    files = trace.get("artifacts")
    require(isinstance(files, dict) and set(roles) <= files.keys(), "missing observed artifacts")
    reports = {role: evidence_object(artifact(files[role])) for role in roles}
    require(nonempty(trace.get("run_id")), "missing observation run ID")
    if row in ("P07", "P10"):
        check_private_sample(trace, reports, artifact, row, output)
        return

    kind = "released_product_twin" if row == "P08" else "public_disclosure"
    require(trace.get("kind") == kind, f"origin must be {kind}")
    audits = check_review_decisions(trace, reports, artifact, row, valid_evidence, listing)
    if row == "P06":
        check_service_run(trace, reports, audits, output)
        return
    definitions = read_json(ROOT / "packages/schemas/json/common.schema.json")["$defs"]
    if row == "P04":
        check_label_kinds(trace, reports, audits, artifact, definitions, output)
    else:
        check_boundary_run(trace, reports, artifact, definitions, output)


def invariant_log_problem(directory, owner, name, reference):
    path = (directory / reference).resolve()
    owner_dir = directory.resolve() / owner
    if Path(reference).parts[0] != owner or not path.is_relative_to(owner_dir):
        return f"{owner}/{name}: execution log must be in the owning task's evidence directory"
    prefix = f"ONJEON_INVARIANT {name}"
    try:
        verdicts = [line for line in path.read_text(encoding="utf-8").splitlines()
                    if line == prefix or line.startswith(prefix + " ")]
    except (OSError, UnicodeError):
        return f"{owner}/{name}: unreadable execution log"
    if verdicts != [prefix + " PASS"]:
        return f"{owner}/{name}: expected one passing named verdict in the execution log"
    return None


def ux_confirmation_problem(row, record, directory):
    """Return why the DEC-D-16 confirmation round is not proven, or None."""
    confirmation = record.get("ux_confirmation")
    if (not isinstance(confirmation, dict)
            or set(confirmation) != {"path", "sha256"}):
        return "missing D-16 confirmation-round result record (ux_confirmation)"
    reference, digest = confirmation.get("path"), confirmation.get("sha256")
    if not nonempty(reference) or not isinstance(digest, str):
        return "invalid D-16 confirmation-round result record"
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        return "D-16 confirmation result sha256 must be 64 lowercase hex characters"
    problem = artifact_problem(directory, reference)
    if problem:
        return f"D-16 confirmation result {problem}"
    result_path = directory / reference
    try:
        if hashlib.sha256(result_path.read_bytes()).hexdigest() != digest:
            return f"D-16 confirmation result hash mismatch: {reference}"
        data = ux_result.load(result_path)
        ux_result.validate(data, result_path.parent)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return f"D-16 confirmation result invalid: {exc}"
    return None


def inspect_item(item, record, task_problems, directory, evidence_records=None,
                 evidence_problem_map=None, listing=None):
    reasons = []
    evidence_records = evidence_records or {}
    evidence_problem_map = evidence_problem_map or {}
    records_by_path = {value["path"]: key for key, value in evidence_records.items()}
    # No current P row or feature has approved whole-item exclusion. In
    # particular, ADR-0018's narrower denominator does not exclude P01.
    if (record.get("excluded", False) is not False or record.get("scope_decision")
            or item.get("excluded", False) or item.get("scope_decision")):
        reasons.append("unsupported exclusion: no approved whole-item scope decision")
    reasons.extend(task_problems[tid] for tid in item["tasks"] if task_problems[tid])
    if record.get("environment") != "release":
        reasons.append("missing release evidence environment (fixture/test evidence cannot close item)")
    evidence = record.get("evidence")
    valid_evidence = {}
    if not strings(evidence):
        reasons.append("missing/invalid evidence references")
    else:
        for reference in evidence:
            problem = artifact_problem(directory, reference)
            if problem:
                reasons.append(problem)
                continue
            evidence_id = records_by_path.get(reference)
            if evidence_id is None:
                reasons.append(f"missing provenance record for evidence: {reference}")
            elif evidence_id in evidence_problem_map:
                reasons.append(f"{evidence_id}: {evidence_problem_map[evidence_id]}")
            else:
                valid_evidence[reference] = "raw:sha256:" + evidence_records[evidence_id]["raw_asset_sha256"]
    logs = record.get("acceptance_tests")
    names = set()
    valid_logs = {}
    if not isinstance(logs, list) or not logs:
        reasons.append("missing acceptance_tests execution logs")
    else:
        for log in logs:
            if (not isinstance(log, dict) or set(log) != {"name", "log", "exit_code"}
                    or not isinstance(log["name"], str) or not log["name"].strip()):
                reasons.append("invalid acceptance_tests execution record")
                continue
            name = log["name"]
            if name in names:
                reasons.append(f"duplicate acceptance test: {name}")
            names.add(name)
            if type(log["exit_code"]) is not int or log["exit_code"] != 0:
                reasons.append(f"acceptance test did not pass: {name}")
            problem = artifact_problem(directory, log["log"])
            if problem:
                reasons.append(f"{name}: {problem}")
                continue
            owner = item.get("test_owners", {}).get(name)
            if owner:
                problem = invariant_log_problem(directory, owner, name, log["log"])
                if problem:
                    reasons.append(problem)
            evidence_id = records_by_path.get(log["log"])
            if evidence_id is None:
                reasons.append(f"{name}: missing provenance record for acceptance log")
            elif evidence_id in evidence_problem_map:
                reasons.append(f"{name}: {evidence_id}: {evidence_problem_map[evidence_id]}")
            elif evidence_records[evidence_id]["kind"] != "acceptance_log":
                reasons.append(f"{name}: acceptance log provenance kind is not acceptance_log")
            elif type(log["exit_code"]) is int and log["exit_code"] == 0:
                valid_logs[name] = log["log"]
    for name in item.get("acceptance_tests", []):
        if name not in names:
            reasons.append(f"missing acceptance test: {name}")
    id_problem = evidence_id_problem(item, record, records_by_path)
    if id_problem:
        reasons.append(id_problem)
    row = item.get("row")
    required_kind = REQUIRED_ROW_EVIDENCE.get(row)
    if required_kind and not any(evidence_records[records_by_path[path]]["kind"] == required_kind
                                 for path in valid_evidence):
        reasons.append(f"missing evidence kind: {required_kind}")
    if row in UX_ROWS:
        problem = ux_confirmation_problem(row, record, directory)
        if problem:
            reasons.append(problem)
    if row in ROW_CHECKS:
        try:
            check_row_origin(row, record, directory, valid_logs, valid_evidence, listing)
        except (ValueError, OSError) as exc:
            reasons.append(f"{row} origin: {exc}")
    return {"status": "open" if reasons else "closed", "reasons": reasons}


def check(registry, purpose, directory, tasks_state=TASKS_STATE, invariant_table=INVARIANT_TABLE):
    task_records, rows, features = read_contract(registry, purpose)
    tasks = task_records.keys()
    invariants = read_invariants(invariant_table, task_records)
    states = read_task_states(tasks_state, tasks)
    manifest = read_manifest(directory, tasks, rows, features)
    groups = (("rows", rows), ("features", features), ("invariants", invariants))
    items = [(item, manifest[group].get(key, {}))
             for group, known in groups for key, item in known.items()]
    problems = task_state_problems((item for item, _ in items), states, directory)
    listing = read_pinned_listing()
    evidence_problem_map = evidence_problems(items, manifest["evidence_records"], listing)
    report = {"scope": "evidence coverage only; not T-OP-08 completion or release approval"}
    for group, known in groups:
        report[group] = {
            key: inspect_item(item, manifest[group].get(key, {}), problems, directory,
                              manifest["evidence_records"], evidence_problem_map, listing)
            for key, item in sorted(known.items())
        }
        report[group + "_counts"] = {
            status: sum(item["status"] == status for item in report[group].values())
            for status in ("open", "closed", "excluded")
        }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=BUNDLE / "tasks.json")
    parser.add_argument("--purpose", type=Path, default=PURPOSE)
    parser.add_argument("--invariant-table", type=Path, default=INVARIANT_TABLE)
    parser.add_argument("--tasks-state", type=Path, default=TASKS_STATE)
    parser.add_argument("--evidence", type=Path, default=ROOT / "docs/release-readiness/evidence")
    parser.add_argument("--json", action="store_true", help="emit structured diagnostics")
    args = parser.parse_args(argv)
    try:
        report = check(args.registry, args.purpose, args.evidence, args.tasks_state, args.invariant_table)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"cannot read release-readiness inputs: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for group, test_id in (("rows", "purpose-rows-all-closed"),
                               ("features", "release-readiness-rejects-incomplete"),
                               ("invariants", "invariant-tests-all-verified")):
            for key, item in report[group].items():
                print(f"{key}: {item['status']}" + (": " + "; ".join(item["reasons"]) if item["reasons"] else ""))
            print(f"{test_id}: " + ", ".join(f"{k}={v}" for k, v in report[group + "_counts"].items()))
        print(report["scope"])
    return int(any(report[group + "_counts"]["open"] for group in ("rows", "features", "invariants")))


if __name__ == "__main__":
    sys.exit(main())
