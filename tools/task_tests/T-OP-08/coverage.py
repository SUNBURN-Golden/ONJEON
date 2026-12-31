"""Test gate behavior with mutations, then judge the current repository separately."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


TEST_IDS = [
    ("release-readiness-rejects-incomplete", "Readiness.test_reject_incomplete"),
    ("purpose-rows-all-closed", "Readiness.test_purpose_rows"),
    ("invariant-tests-all-verified", "Readiness.test_invariants"),
    ("evidence-provenance-recorded", "Readiness.test_provenance"),
    ("ux-confirmation-round-passed", "Readiness.test_confirmation"),
]
ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
EVIDENCE = ROOT / "docs/release-readiness/evidence"
REGRESSIONS = runpy.run_path(str(ROOT / "tools/tests/test_release_readiness.py"))["ReleaseReadinessTests"]


class Readiness(unittest.TestCase):
    def mutations(self, *names):
        # The existing harness uses temporary manifests and exercises the real CLI.
        self.assertTrue(names)
        self.assertEqual(len(names), len(set(names)))
        suite = unittest.TestSuite(REGRESSIONS("test_" + name) for name in names)
        output = io.StringIO()
        result = unittest.TextTestRunner(stream=output).run(suite)
        self.assertEqual(result.testsRun, len(names), output.getvalue())
        self.assertFalse(result.skipped or result.expectedFailures, output.getvalue())
        self.assertTrue(result.wasSuccessful(), output.getvalue())

    def current(self):
        # No synthetic registry, task states, evidence directory or invariant table.
        check = subprocess.run(
            [sys.executable, "-I", "-B", "tools/release_readiness/check.py", "--json"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertIn(check.returncode, (0, 1), check.stderr)
        report = json.loads(check.stdout)
        registry = json.loads(REGISTRY.read_bytes())
        expected = {
            "rows": {f"P{i:02}" for i in range(1, 21)},
            "invariants": {f"I{i}" for i in range(1, 19)},
            "features": {feature["id"] for feature in registry["feature_registry"]},
        }
        pending = {}
        for group, ids in expected.items():
            self.assertTrue(ids)
            self.assertEqual(set(report[group]), ids)
            pending[group] = set()
            for key, item in report[group].items():
                if item["status"] == "open":
                    self.assertTrue(item["reasons"], key)
                    pending[group].add(key)
                else:
                    self.assertEqual(item, {"status": "closed", "reasons": []}, key)
            count = len(pending[group])
            self.assertEqual(report[group + "_counts"],
                             {"open": count, "closed": len(ids) - count, "excluded": 0})
        self.assertEqual(check.returncode, int(any(pending.values())))
        return pending

    def test_reject_incomplete(self):
        self.mutations(
            "all_covered_and_all_post_merge_states",
            "release_readiness_rejects_incomplete_feature",
            "every_linked_task_requires_post_merge",
            "legacy_states_and_contract_prose_cannot_supply_or_override_ledger_state",
            "post_merge_task_requires_both_sha_and_evidence",
            "unsupported_exclusions_including_partial_scope_and_pending_gates",
            "fixture_evidence_failed_and_missing_named_tests",
        )
        # This ID concerns correct rejection. The four checks below require real evidence.
        self.current()

    def test_purpose_rows(self):
        self.mutations(
            "purpose_rows_all_closed_every_row_requires_evidence_and_logs",
            "all_tasks_in_a_row_are_required_and_repeated_headers_work",
            "p04_c0_needs_current_accepted_realizes_for_the_exact_clause_segment",
            "p06_hold_must_identify_the_reviewed_decision_and_its_own_source",
            "p08_requires_released_publication_and_canonical_id_independently",
            "shared_private_sample_needs_approval_and_confirmed_snapshot",
            "rehashed_skipped_or_unrelated_tests_cannot_close_any_affected_row",
        )
        self.assertFalse(sorted(self.current()["rows"]), "purpose rows remain open")

    def test_invariants(self):
        self.mutations(
            "invariant_table_cannot_omit_duplicate_or_invent_rows",
            "invariant_requires_registration_and_test_description_on_its_owner",
            "invariant_log_must_pass_under_its_own_task",
            "multi_owner_invariant_rejects_swapped_producing_task",
            "invariant_needs_evidence_from_every_mapped_owner",
            "invariant_fixture_or_missing_evidence_keeps_gate_open",
            "passing_invariant_log_still_requires_release_provenance",
        )
        self.assertFalse(sorted(self.current()["invariants"]), "invariants remain open")

    def test_provenance(self):
        self.mutations(
            "every_referenced_evidence_and_log_requires_a_provenance_record",
            "evidence_record_rejects_test_fixture_and_invalid_release",
            "evidence_record_rejects_off_listing_raw_asset_and_unlinked_producer",
            "evidence_path_under_a_task_directory_must_match_its_producer",
            "evidence_record_ids_must_be_declared_by_the_row",
            "acceptance_log_record_must_have_the_acceptance_log_kind",
            "feature_evidence_uses_its_own_namespace_and_shared_ids_are_allowed",
            "malformed_provenance_records_are_input_errors",
        )
        # Empty registration must never pass by having no invalid references.
        pending = self.current()
        manifest = json.loads((EVIDENCE / "readiness.json").read_bytes())
        self.assertTrue(manifest.get("evidence_records"), "no release provenance records registered")
        self.assertFalse(sorted(pending["rows"] | pending["features"]),
                         "row or feature evidence did not pass the release checker")

    def test_confirmation(self):
        self.mutations("p18_p19_require_a_passing_d16_confirmation_round")
        self.assertFalse(sorted(self.current()["rows"] & {"P18", "P19"}), "P18 or P19 remains open")
        # The row records must refer to the actual study checked by T-UX-01.
        study = subprocess.run(
            [sys.executable, "-I", "-B", "tools/task_test_coverage.py", "--task", "T-UX-01"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(study.returncode, 0, study.stdout + study.stderr)
        self.assertIn("T-UX-01: required=4, ran=4, skipped=0, expected_failures=0, coverage=PASS",
                      study.stdout.splitlines())
        result = EVIDENCE / "T-UX-01/confirmation-round.json"
        digest = hashlib.sha256(result.read_bytes()).hexdigest()
        rows = json.loads((EVIDENCE / "readiness.json").read_bytes())["rows"]
        for row in ("P18", "P19"):
            self.assertEqual(rows[row]["ux_confirmation"]["sha256"], digest, row)
