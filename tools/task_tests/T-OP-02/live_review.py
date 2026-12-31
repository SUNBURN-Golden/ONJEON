"""Offline validation of redacted, independently reviewed production receipts.

All file names are fixed or date-only. No model names, prompts, responses,
credentials, or public-disclosure bytes are needed by these checks.
"""
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from release_readiness.check import read_pinned_listing, require, unique_object  # noqa: E402


def digest(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)
            and value != hashlib.sha256(b"").hexdigest(), "invalid or empty SHA-256 digest")
    return value


def count(value):
    require(type(value) is int and value >= 0, "expected a nonnegative integer measurement")
    return value


def instant(value):
    require(isinstance(value, str) and re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value),
        "expected a timestamp with time zone")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9:./_-]+", value)
            and not re.search(r"(?i)(?:^|[.:/_-])(fixture|mock|synthetic|golden|test)(?:$|[.:/_-])", value),
            "missing or non-production identifier")
    return value


def load(path, expected=None):
    require(path.resolve() == path and path.is_file(), f"missing or linked {path.name}")
    data = path.read_bytes()
    if expected is not None:
        require(hashlib.sha256(data).hexdigest() == digest(expected), f"{path.name} digest mismatch")
    return json.loads(data, object_pairs_hook=unique_object, parse_constant=invalid_number)


def invalid_number(_):
    raise ValueError("non-finite JSON number")


def reject_non_service(record):
    if isinstance(record, list):
        for item in record:
            reject_non_service(item)
    elif isinstance(record, dict):
        for key, expected in (("environment", "production"), ("origin", "pipeline"),
                              ("provider_kind", "live"), ("profile", "service_conformance"),
                              ("fixture_only", False), ("is_service_evidence", True)):
            if key in record:
                require(type(record[key]) is type(expected) and record[key] == expected,
                        "non-service metadata in real evidence")
        require(record.get("publication_state") != "fixture_only", "fixture-only record")
        for value in record.values():
            reject_non_service(value)


def live(record):
    reject_non_service(record)
    require(isinstance(record, dict) and record.get("environment") == "production"
            and record.get("origin") == "pipeline"
            and record.get("profile") == "service_conformance",
            "production service record required")
    return record


def reviewed_manifest(root, task, directory):
    """The merge reviewer pins the exact manifest bytes outside the run directory."""
    receipt = live(load(root / "docs/release-readiness/evidence" / task / "audit.json"))
    require(receipt["task"] == task and receipt["verdict"] == "pass", "missing independent review")
    manifest = live(load(directory / "manifest.json", receipt["manifest_sha256"]))
    require(manifest["task"] == task and manifest["run_id"] == identifier(receipt["run_id"])
            and instant(manifest["completed_at"]) <= instant(receipt["reviewed_at"]),
            "review receipt does not match completed run")
    return manifest


def listing(root):
    return read_pinned_listing(root / "docs/blueprint/validation/source_checks/archive_listing_raw.json")


def archived(sha, objects):
    digest(sha)
    key = f"objects/sha256/{sha[:2]}/{sha[2:4]}/{sha}"
    require(objects.get(key) == sha, "missing matching pinned R2 object")
    return key


ROLES = ("extract", "approve", "red-team")


def check_access(root, access):
    live(access)
    require(access["gate"] == "D-02" and access["fulfilled"] is True
            and isinstance(access["decisions_recorded"], list) and "D-02" in access["decisions_recorded"]
            and access["monthly_cap_confirmed"] is True and access["retention_confirmed"] is True,
            "D-02 registration, owner cap or retention confirmation missing")
    registered = instant(access["registered_at"])
    day = access["access_day"]
    require(isinstance(day, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", day), "invalid access day")
    summary = load(root / "docs/vm_check" / day / "summary.json", access["summary_sha256"])
    require(isinstance(summary, list), "missing access summary")
    models = {}
    probes = set()
    for entry in summary:
        if entry.get("runner") != "services/ai-gateway":
            continue
        reject_non_service(entry)
        role = entry["role_name"]
        require(role in ROLES and role not in models and entry["model_matches_role"] is True
                and instant(entry["checked_at"]) <= registered,
                "API role, model identity or registration time mismatch")
        digest(entry["host_hash"])
        proof, call = entry["model_evidence"], entry["min_call"]
        require(call["status"] == "ok" and call["schema_valid"] is True
                and call["provider_kind"] == "live", "missing live schema-valid API probe")
        count(call["latency_ms"])
        count(call["cost_micro_units"])
        probes.add(digest(proof["provider_response_sha256"]))
        models[role] = (identifier(proof["provider_family_label"]), digest(proof["model_ref_hash"]))
    require(len(probes) == len(ROLES) and set(models) == set(ROLES) and models["extract"][0] == "claude"
            and models["approve"][0] == "gpt" and models["red-team"][0] in {"gpt", "grok"}
            and len({model_hash for _, model_hash in models.values()}) == 3,
            "independent D-02 API role evidence required")
    return models, probes


def check_audit(audit, models, run_id, objects, seen_responses):
    """Validate the C-19 log with provider response digests from the live runner."""
    live(audit)
    require(audit["run_id"] == identifier(run_id) and audit["provider_kind"] == "live",
            "missing live provider audit for this run")
    archived(audit["source_sha256"], objects)
    digest(audit["assertion_sha256"])
    digest(audit["clause_sha256"])
    families = {family for family, _ in models.values()}
    require(isinstance(audit["provider_family_labels"], list) and sorted(families) == sorted(audit["provider_family_labels"])
            and audit["degraded"] is (len(families) < 3),
            "provider families or degraded flag disagree with model evidence")
    calls = audit["calls"]
    require(isinstance(calls, list) and calls, "missing review calls")
    # Gateway attempt counters start at zero for each role. Keep all retries
    # in the measured cost and latency denominators.
    completed, attempt = 0, 0
    for call in calls:
        require(completed < len(ROLES) and count(call["attempt"]) == attempt,
                "missing or duplicate gateway attempt")
        role = ROLES[completed]
        model = call["model"]
        response = digest(call["provider_response_sha256"])
        require(response not in seen_responses and call["run_id"] == run_id
                and call["status"] in ("ok", "schema_invalid", "provider_error") and call["provider_kind"] == "live"
                and model["prompt_version"] == role
                and (model["provider_family_label"], model["model_ref_hash"]) == models[role],
                "missing, reused or mismatched API invocation")
        seen_responses.add(response)
        count(call["cost_micro_units"])
        count(call["latency_ms"])
        if call["status"] == "ok":
            completed += 1
            attempt = 0
        else:
            attempt += 1
    require(completed == len(ROLES), "unfinished review")
    disputed = digest(audit["proposal_sha256"]) != digest(audit["approval_sha256"])
    require(type(audit["code_checks_passed"]) is bool and type(audit["cross_doc_conflict"]) is bool,
            "invalid review checks")
    held = (count(audit["counterexamples"]) > 0 or audit["cross_doc_conflict"]
            or not audit["code_checks_passed"] or disputed)
    require(audit["outcome"] == ("hold" if held else "accepted"), "review outcome contradicts audit")
    return disputed
