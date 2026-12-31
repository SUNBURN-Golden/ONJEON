"""Require the real P04 trace. Structural fixtures never enter the numerator."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from release_readiness import check as readiness  # noqa: E402


TEST_IDS = [
    ("label-kinds-complete", "LabelEvidence.test_label_kinds_complete"),
]


def inspect_labels(directory):
    tasks, rows, features = readiness.read_contract(readiness.BUNDLE / "tasks.json", readiness.PURPOSE)
    manifest = readiness.read_manifest(directory, tasks.keys(), rows, features)
    item, record = rows["P04"], manifest["rows"].get("P04", {})
    evidence = manifest["evidence_records"]
    problems = readiness.evidence_problems([(item, record)], evidence, readiness.read_pinned_listing())
    # Validate the observed run, independent of the post-merge task ledger.
    # T-OP-08 additionally checks that ledger before the purpose can close.
    result = readiness.inspect_item(item, record, dict.fromkeys(item["tasks"]), directory,
                                    evidence, problems)
    if result["status"] == "closed":
        return []
    missing = set(readiness.LABEL_KINDS)
    origin = record.get("origin")
    if origin and isinstance(origin, str) and not readiness.artifact_problem(directory, origin):
        trace = readiness.evidence_object(directory / origin)
        labels = trace.get("label_kinds", {})
        if isinstance(labels, dict):
            missing.difference_update(labels)
    return [{"kind": "KnowledgeGap", "label_kind": label,
             "reason": "missing" if label in missing else "unverified",
             "source": "E-P04"} for label in sorted(readiness.LABEL_KINDS)]


class LabelEvidence(unittest.TestCase):
    def test_label_kinds_complete(self):
        gaps = inspect_labels(ROOT / "docs/release-readiness/evidence")
        self.assertEqual(len(gaps), 0, json.dumps(gaps, ensure_ascii=False))
