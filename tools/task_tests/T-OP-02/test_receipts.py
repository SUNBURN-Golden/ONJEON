"""Exercise both offline verifiers with isolated, disposable receipt trees only."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "T-OP-03")]
from s1 import check  # noqa: E402
from report import aggregate, verify  # noqa: E402


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def save(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record)
    path.write_text(text, encoding="utf-8")
    return sha(text)


def stamp(second):
    return f"2026-12-01T01:00:{second:02d}Z"


LIVE = dict(environment="production", origin="pipeline", profile="service_conformance")
SOURCE = sha("public-disclosure")
RUN = dict(**LIVE, run_id="r-1", product_id="p-1")
DECISION = "rd:01ARZ3NDEKTSV4RRFFQ69G5FAV"
ASSERTION = "a:01ARZ3NDEKTSV4RRFFQ69G5FAV"
FAMILIES = ["claude", "gpt"]


class OfflineReceipts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.s1 = self.root / "docs/gates/s1/real"
        self.pilot = self.root / "docs/measurements/ai-review"
        key = f"objects/sha256/{SOURCE[:2]}/{SOURCE[2:4]}/{SOURCE}"
        save(self.root / "docs/blueprint/validation/source_checks/archive_listing_raw.json",
             dict(listing_rule="key-sha256-v1", objects={key: SOURCE}))
        self.summary = []
        self.calls = []
        for role, family in zip(("extract", "approve", "red-team"), ("claude", "gpt", "gpt")):
            model = dict(provider_family_label=family, model_ref_hash=sha(role))
            call = dict(status="ok", provider_kind="live", latency_ms=13, cost_micro_units=7)
            self.summary.append(dict(runner="services/ai-gateway", role_name=role,
                                     model_matches_role=True, checked_at=stamp(1), host_hash=sha("server"),
                                     model_evidence=dict(**model, provider_response_sha256=sha("probe"+role)),
                                     min_call=dict(**call, schema_valid=True)))
            self.calls.append(dict(**call, run_id=RUN["run_id"], attempt=0,
                                   model=dict(**model, prompt_version=role),
                                   provider_response_sha256=sha("call"+role)))
        self.access = dict(**LIVE, gate="D-02", fulfilled=True, decisions_recorded=["D-02"],
                           monthly_cap_confirmed=True, retention_confirmed=True,
                           registered_at=stamp(2), access_day="2026-12-01")
        self.audit = dict(**RUN, calls=self.calls, provider_kind="live", degraded=True,
                          provider_family_labels=FAMILIES.copy(), source_sha256=SOURCE,
                          clause_sha256=sha("clause"), assertion_sha256=sha("assertion"),
                          proposal_sha256=sha("proposal"), approval_sha256=sha("proposal"),
                          assertion_id=ASSERTION, review_decision_id=DECISION, outcome="accepted",
                          code_checks_passed=True, counterexamples=0, cross_doc_conflict=False)
        segment = f"seg:{SOURCE[:12]}:p5-7:terms:seg-1"
        self.loc = dict(segment_id=segment, raw_asset_id=f"raw:sha256:{SOURCE}", page=6,
                        path_slug="article-1", extraction_edition="reader@1", bbox=[3, 7, 12, 16],
                        clause_id=f"clause:{segment}/article-1#p6:reader@1")
        self.release = dict(**RUN, release_id="rel:20261201-1", clause_id=self.loc["clause_id"],
                            rule_ref="rule:benefit@1#" + sha("rule")[:12])
        self.files = {
            "access": self.access,
            "archive": dict(**RUN, sha256=SOURCE, object_key=key, r2_readback_sha256=SOURCE, bytes=55),
            "extraction": dict(**RUN, **self.loc, assertion_id=ASSERTION, clause_sha256=sha("clause"),
                               assertion_sha256=sha("assertion")),
            "audit": self.audit,
            "decision": dict(id=DECISION, environment="production", outcome="accepted", decided_at=stamp(6),
                             provider_family_labels=FAMILIES.copy(), families_count=2,
                             code_checks_passed=True, cross_doc_conflict_free=True, redteam_counterexamples=0),
            "rule": dict(**RUN, rule_ref=self.release["rule_ref"], content_sha256=sha("rule"),
                         assertion_id=ASSERTION, assertion_sha256=sha("assertion"), review_decision_id=DECISION),
            "release": dict(**self.release, content_sha256=sha("release"), publication_state="released",
                            review_decision_id=DECISION, assertion_id=ASSERTION,
                            raw_asset_id=self.loc["raw_asset_id"], segment_id=segment),
            "api": dict(**self.release, amount_krw=50000),
            "screen": {**self.release, **copy.deepcopy(self.loc), "amount_krw": 50000, "taps_to_source": 2},
            "shadow": dict(**self.release, matched=True),
            "execution": dict(**self.release, commands=["s1-verification"], status="pass", hold_status="hold",
                              kind="public_disclosure", held_engine_calls=0,
                              service_rejected=True, rejected_environment="test"),
        }
        self.mock = dict(environment="test", status="pass", screen_trace={"taps": 1},
                         provider_families=["a", "b"], held_engine_calls=0, shadow_reports=1,
                         service_rejected=True, release_id="rel:20260101-1", content_sha256=sha("mock"))

    def pin(self, directory, task, **inputs):
        manifest = dict(**RUN, task=task, started_at=stamp(3), completed_at=stamp(10), **inputs)
        digest = save(directory / "manifest.json", manifest)
        save(self.root / "docs/release-readiness/evidence" / task / "audit.json",
             dict(**RUN, task=task, verdict="pass", manifest_sha256=digest, reviewed_at=stamp(11)))

    def emit_s1(self):
        self.access["summary_sha256"] = save(self.root / "docs/vm_check/2026-12-01/summary.json", self.summary)
        mock = save(self.root / "docs/gates/s1/mock/report.json", self.mock)
        hashes = {}
        for name, data in self.files.items():
            if name == "decision":
                data["audit_log_sha256"] = hashes["audit"]
            elif name == "release":
                data["rule_sha256"] = hashes["rule"]
            elif name == "api":
                data["release_sha256"] = hashes["release"]
            elif name == "screen":
                data["api_sha256"] = hashes["api"]
            elif name == "execution":
                data["screen_sha256"] = hashes["screen"]
                binding = dict(**self.release, kind="public_disclosure", disclosure_id=self.loc["raw_asset_id"],
                               assertion_id=ASSERTION, review_decision_id=DECISION, amount_krw=50000,
                               screen_sha256=hashes["screen"], hold_engine_calls=0, fixture_rejected=True,
                               shadow_sha256=hashes["shadow"], provider_kind="live")
                data["output"] = ["ONJEON_ACCEPTANCE " + json.dumps(binding)]
            elif name == "shadow":
                data["primary_sha256"] = data["shadow_sha256"] = hashes["api"]
            hashes[name] = save(self.s1 / f"{name}.json", data)
        self.pin(self.s1, "T-OP-02", artifacts=hashes, mock_sha256=mock)

    def emit_pilot(self, records=None):
        self.access["summary_sha256"] = save(self.root / "docs/vm_check/2026-12-01/summary.json", self.summary)
        if records is None:
            records = [dict(**self.audit, pilot_id=RUN["run_id"], started_at=stamp(4), finished_at=stamp(6))]
        self.pin(self.pilot, "T-OP-03", access_sha256=save(self.pilot / "access.json", self.access),
                 reviews_sha256=save(self.pilot / "reviews.json", records))

    def test_mock_alone_or_missing_review_cannot_pass_s1(self):
        save(self.root / "docs/gates/s1/mock/report.json", self.mock)
        with self.assertRaises(ValueError):
            check(self.root)
        self.emit_s1()
        self.assertEqual(check(self.root), self.release["release_id"])
        (self.s1 / "decision.json").unlink()
        with self.assertRaises(ValueError):
            check(self.root)

    def test_tampered_reports_and_relinked_audit_rejected(self):
        self.emit_s1()
        (self.s1 / "screen.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            check(self.root)
        self.emit_s1()
        target = self.s1 / "audit.json"
        target.rename(self.root / "outside.json")
        target.symlink_to(self.root / "outside.json")
        with self.assertRaisesRegex(ValueError, "linked"):
            check(self.root)

    def test_even_rehashed_inconsistent_runs_fail(self):
        for name, field, value in (
            ("access", "monthly_cap_confirmed", False), ("access", "decisions_recorded", []),
            ("archive", "r2_readback_sha256", sha("other")), ("extraction", "page", 7),
            ("execution", "kind", "real_enrollment_pdf"),
            ("decision", "environment", "test"), ("decision", "families_count", 1),
            ("audit", "provider_kind", "mock"), ("audit", "assertion_sha256", sha("other")),
            ("audit", "degraded", False), ("rule", "assertion_id", "different"),
            ("release", "origin", "fixture"), ("release", "product_id", "p-2"),
            ("api", "release_id", "rel:20261201-2"), ("api", "amount_krw", 1),
            ("screen", "bbox", [3, 7, 13, 16]), ("screen", "taps_to_source", 3),
            ("execution", "held_engine_calls", False), ("execution", "service_rejected", False),
            ("shadow", "matched", False),
        ):
            with self.subTest(name=name, field=field):
                before = self.files[name][field]
                self.files[name][field] = value
                self.emit_s1()
                with self.assertRaises(ValueError):
                    check(self.root)
                self.files[name][field] = before

    def test_reused_probe_and_nested_fixture_marker_rejected(self):
        self.calls[0]["provider_response_sha256"] = sha("probeextract")
        self.emit_s1()
        with self.assertRaises(ValueError):
            check(self.root)
        self.calls[0]["provider_response_sha256"] = sha("callextract")
        self.calls[0]["model"]["environment"] = "test"
        self.emit_pilot()
        with self.assertRaises(ValueError):
            aggregate(self.root)

    def test_live_role_evidence_is_required(self):
        self.summary[1]["runner"] = "dev-cli"
        self.emit_s1()
        with self.assertRaises(ValueError):
            check(self.root)
        self.emit_pilot()
        with self.assertRaises(ValueError):
            aggregate(self.root)

    def test_pilot_recomputes_retry_cost_and_mismatch_without_thresholds(self):
        self.calls.insert(0, dict(self.calls[0], status="schema_invalid", provider_response_sha256=sha("retry")))
        self.calls[1]["attempt"] = 1
        self.audit.update(approval_sha256=sha("different"), outcome="hold")
        self.emit_pilot()
        computed = aggregate(self.root)
        self.assertEqual(computed["cost_micro_units"], 28)
        self.assertEqual(computed["provider_latency_ms"], dict(total=52, min=13, max=13))
        self.assertEqual(computed["throughput"], dict(reviews=1, elapsed_us=7000000))
        self.assertEqual(computed["reextraction"], dict(mismatches=1, comparisons=1))
        self.assertEqual(computed["holds"], 1)
        save(self.pilot / "report.json", computed)
        self.assertEqual(verify(self.root), computed)
        for change in (dict(cost_micro_units=27), dict(holds=True), dict(threshold=1)):
            save(self.pilot / "report.json", {**computed, **change})
            with self.assertRaises(ValueError):
                verify(self.root)

    def test_pilot_absence_empty_records_or_reused_responses_fail(self):
        with self.assertRaises(ValueError):
            verify(self.root)
        self.emit_pilot([])
        with self.assertRaises(ValueError):
            aggregate(self.root)
        self.calls[1]["provider_response_sha256"] = self.calls[0]["provider_response_sha256"]
        self.emit_pilot()
        with self.assertRaises(ValueError):
            aggregate(self.root)
