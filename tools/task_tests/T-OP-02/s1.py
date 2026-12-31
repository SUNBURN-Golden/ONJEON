"""Validate the archived public-disclosure chain for S1(b), without network access."""
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_review import (ROOT, archived, check_access, check_audit, count, digest,  # noqa: E402
                         identifier, instant, listing, live, load, reject_non_service, require,
                         reviewed_manifest)
from release_readiness.check import check_run_binding  # noqa: E402

FILES = {"access", "archive", "extraction", "audit", "decision", "rule", "release", "api",
         "screen", "execution", "shadow"}


def location(extraction, sha):
    segment = extraction["segment_id"]
    parts = re.fullmatch(r"seg:([0-9a-f]{12,64}):p([1-9]\d*)-([1-9]\d*):terms:[A-Za-z0-9._-]+", segment)
    page = count(extraction["page"])
    require(parts and sha.startswith(parts[1]) and int(parts[2]) <= page <= int(parts[3]),
            "physical page or source does not match segment")
    require(re.fullmatch(r"[^\s#]+", extraction["path_slug"])
            and re.fullmatch(r"[A-Za-z0-9._-]+@[A-Za-z0-9._-]+", extraction["extraction_edition"])
            and extraction["clause_id"] ==
            f"clause:{segment}/{extraction['path_slug']}#p{page}:{extraction['extraction_edition']}",
            "clause identity does not reproduce from segment, path, page and extractor")
    box = extraction["bbox"]
    require(isinstance(box, list) and len(box) == 4
            and all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in box)
            and box[0] < box[2] and box[1] < box[3], "invalid physical PDF bounding box")


def check(root=ROOT):
    directory = root / "docs/gates/s1/real"
    manifest = reviewed_manifest(root, "T-OP-02", directory)
    mock = load(root / "docs/gates/s1/mock/report.json", manifest["mock_sha256"])
    require(mock["environment"] == "test" and mock["status"] == "pass" and mock["screen_trace"]
            and isinstance(mock["provider_families"], list) and len(set(mock["provider_families"])) >= 2
            and count(mock["held_engine_calls"]) == 0 and count(mock["shadow_reports"]) > 0
            and mock["service_rejected"] is True,
            "missing T-OP-10 code-path report")
    digest(mock["content_sha256"])
    run, product = manifest["run_id"], identifier(manifest["product_id"])
    hashes = manifest["artifacts"]
    require(set(hashes) == FILES, "incomplete S1 artifact inventory")
    files = {name: load(directory / f"{name}.json", value) for name, value in hashes.items()}
    # The wire ReviewDecision is bound to its run by the exact audit log hash.
    for name in FILES - {"access", "decision"}:
        row = live(files[name])
        require(row["run_id"] == run and row["product_id"] == product, "different run or product")
    access, archive, extraction = (files[key] for key in ("access", "archive", "extraction"))
    models, probes = check_access(root, access)
    objects = listing(root)
    sha = digest(archive["sha256"])
    raw = f"raw:sha256:{sha}"
    require(archived(sha, objects) == archive["object_key"]
            and archive["r2_readback_sha256"] == sha and count(archive["bytes"]) > 0
            and extraction["raw_asset_id"] == raw, "archive receipt or raw reference mismatch")
    location(extraction, sha)
    decision, audit = files["decision"], files["audit"]
    reject_non_service(decision)
    check_audit(audit, models, run, objects, probes)
    require(audit["source_sha256"] == sha and audit["clause_sha256"] == extraction["clause_sha256"]
            and audit["assertion_sha256"] == extraction["assertion_sha256"],
            "review target differs from extracted assertion or source")
    rid, aid = decision["id"], extraction["assertion_id"]
    require(re.fullmatch(r"rd:[0-9A-HJKMNP-TV-Z]{26}", rid)
            and re.fullmatch(r"a:[0-9A-HJKMNP-TV-Z]{26}", aid)
            and audit["review_decision_id"] == rid and audit["assertion_id"] == aid
            and decision["environment"] == "production" and decision["outcome"] == audit["outcome"] == "accepted"
            and decision["audit_log_sha256"] == hashes["audit"]
            and isinstance(decision["provider_family_labels"], list)
            and sorted(decision["provider_family_labels"]) == sorted(audit["provider_family_labels"])
            and count(decision["families_count"]) == len(audit["provider_family_labels"])
            and decision["code_checks_passed"] is True and decision["cross_doc_conflict_free"] is True
            and count(decision["redteam_counterexamples"]) == 0
            and instant(access["registered_at"]) <= instant(decision["decided_at"]) <= instant(manifest["completed_at"]),
            "missing accepted production ReviewDecision or inconsistent audit")

    rule, release, api, screen = (files[name] for name in ("rule", "release", "api", "screen"))
    rule_ref = rule["rule_ref"]
    require(re.fullmatch(r"rule:[A-Za-z0-9._-]+@[A-Za-z0-9._-]+#[0-9a-f]{12}", rule_ref)
            and rule_ref.endswith("#" + digest(rule["content_sha256"])[:12])
            and rule["assertion_id"] == aid and rule["assertion_sha256"] == audit["assertion_sha256"]
            and rule["review_decision_id"] == rid, "rule does not bind approved target")
    release_id = release["release_id"]
    require(re.fullmatch(r"rel:[0-9]{8}-[0-9]+", release_id)
            and release_id != mock["release_id"] and digest(release["content_sha256"]) != mock["content_sha256"]
            and release["publication_state"] == "released" and release["rule_sha256"] == hashes["rule"]
            and release["review_decision_id"] == rid and release["raw_asset_id"] == raw
            and release["segment_id"] == extraction["segment_id"] and release["assertion_id"] == aid,
            "release does not include verified members")
    require(api["release_sha256"] == hashes["release"] and screen["api_sha256"] == hashes["api"]
            and count(api["amount_krw"]) == count(screen["amount_krw"])
            and count(screen["taps_to_source"]) <= 2
            and all(record["release_id"] == release_id and record["rule_ref"] == rule_ref
                    and record["clause_id"] == extraction["clause_id"] for record in (release, api, screen)),
            "release, API and displayed amount trace disagree")
    location(screen, sha)
    require(screen["raw_asset_id"] == raw and screen["bbox"] == extraction["bbox"],
            "screen does not lead to the approved source coordinates")

    execution, shadow = files["execution"], files["shadow"]
    require(isinstance(execution["commands"], list) and execution["commands"]
            and all(isinstance(cmd, str) and cmd.strip() for cmd in execution["commands"])
            and execution["status"] == "pass" and execution["release_id"] == release_id
            and execution["screen_sha256"] == hashes["screen"] and execution["hold_status"] == "hold"
            and count(execution["held_engine_calls"]) == 0 and execution["service_rejected"] is True
            and execution["rejected_environment"] == "test", "hold or service rejection evidence missing")
    require(shadow["release_id"] == release_id and shadow["primary_sha256"] == hashes["api"]
            and shadow["matched"] is (digest(shadow["shadow_sha256"]) == hashes["api"]),
            "shadow comparison result mismatch")
    require(execution["kind"] == "public_disclosure" and isinstance(execution["output"], list),
            "missing public disclosure acceptance output")
    binding = check_run_binding(
        execution["output"], execution, product_id=product, disclosure_id=raw,
        review_decision_id=rid, assertion_id=aid, clause_id=extraction["clause_id"],
        release_id=release_id, rule_ref=rule_ref, amount_krw=screen["amount_krw"],
        screen_sha256=hashes["screen"], hold_engine_calls=0, fixture_rejected=True,
        shadow_sha256=hashes["shadow"], provider_kind="live",
    )
    live(binding)
    return release_id


if __name__ == "__main__":
    try:
        check()
    except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError) as error:
        print("T-OP-02 BLOCKED: missing or invalid real S1 evidence", type(error).__name__, file=sys.stderr)
        sys.exit(1)
    print("T-OP-02: S1(b) verified against reviewed receipts. V1 and product release require separate checks.")
