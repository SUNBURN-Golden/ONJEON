"""Recompute D-19 observations from an audited pilot. Never contacts providers."""
import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "T-OP-02"))
from live_review import (ROOT, check_access, check_audit, identifier, instant, listing,  # noqa: E402
                         load, require, reviewed_manifest)


def aggregate(root=ROOT):
    directory = root / "docs/measurements/ai-review"
    manifest = reviewed_manifest(root, "T-OP-03", directory)
    access = load(directory / "access.json", manifest["access_sha256"])
    models, responses = check_access(root, access)
    records = load(directory / "reviews.json", manifest["reviews_sha256"])
    require(isinstance(records, list) and records, "review pilot requires measured production records")
    objects = listing(root)
    products, runs = set(), set()
    latency, costs, mismatches, held = [], [], 0, 0
    start, end = instant(manifest["started_at"]), instant(manifest["completed_at"])
    require(instant(access["registered_at"]) <= start < end, "pilot outside approved period")
    duration = (end - start) // timedelta(microseconds=1)
    for audit in records:
        run = identifier(audit["run_id"])
        require(run not in runs and audit["pilot_id"] == manifest["run_id"],
                "duplicate or unrelated pilot run")
        runs.add(run)
        products.add(identifier(audit["product_id"]))
        begin, finish = instant(audit["started_at"]), instant(audit["finished_at"])
        require(start <= begin < finish <= end, "run outside measurement window")
        mismatches += check_audit(audit, models, run, objects, responses)
        held += audit["outcome"] == "hold"
        latency.extend(call["latency_ms"] for call in audit["calls"])
        costs.extend(call["cost_micro_units"] for call in audit["calls"])
    # Keep throughput and mismatch rate as exact numerator/denominator pairs.
    return {
        "decision": "D-19", "pilot_id": manifest["run_id"],
        "reviews_sha256": manifest["reviews_sha256"], "products": len(products),
        "throughput": {"reviews": len(records), "elapsed_us": duration},
        "provider_calls": len(latency), "cost_micro_units": sum(costs),
        "provider_latency_ms": {"total": sum(latency), "min": min(latency), "max": max(latency)},
        "reextraction": {"mismatches": mismatches, "comparisons": len(records)},
        "holds": held,
    }


def verify(root=ROOT):
    expected = aggregate(root)
    report = load(root / "docs/measurements/ai-review/report.json")
    # Typed comparison prevents truth values from standing in for counts.
    require(json.dumps(report, sort_keys=True) == json.dumps(expected, sort_keys=True),
            "D-19 report differs from measured values or includes non-measurement fields")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summarize", action="store_true", help="emit measured values to stdout")
    try:
        if parser.parse_args().summarize:
            print(json.dumps(aggregate(), indent=2, sort_keys=True))
        else:
            verify()
            print("T-OP-03: measured values verified. D-19 thresholds remain with the policy owner.")
    except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError) as error:
        print("T-OP-03 BLOCKED: missing or invalid measured evidence", type(error).__name__, file=sys.stderr)
        sys.exit(1)
