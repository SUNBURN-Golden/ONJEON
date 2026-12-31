"""Executable acceptance for the readiness scaffold; all positive data is synthetic.

These tests verify gate mechanics, never supply product completion evidence.
"""
import copy
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/release_readiness/check.py"
SPEC = importlib.util.spec_from_file_location("release_readiness_check", SCRIPT)
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)

# Independent expectations from 09 P01/P18, §6 and tasks.json entry-points.
RETAINED_TESTS = {
    "P01": ("history-editions-enumerated", "denominator-two-path-survey",
            "denominator-agreement-not-completeness", "coverage-denominator-basis-independent",
            "daily-check-achievement-rate", "Q10"),
    "P18": ("flutter integration_test entry_points", "누출 시험: 전환 전 서버 요청 본문에 건강 필드 없음",
            "condition-labels-factual", "ux-prereg-frozen", "ux-confirmation-round-passed",
            "ux-u7-explanation-vs-source"),
}

ROW_RUNS = {
    "P04": ("label-kinds-complete", ("disclosure", "d02", "label_dictionary")),
    "P06": ("profile-historical-vs-service",
            ("disclosure", "d02", "service_constraints", "fixture_rejection", "hold_trace")),
    "P07": ("partial-hold-independent-contract-kept",
            ("sample_approval", "confirmed_snapshot", "contract_detail", "partial_hold")),
    "P08": ("integration_test what_if_boundary_days",
            ("disclosure", "d02", "release", "boundary_calculation", "mobile_boundary")),
    "P10": ("integration_test home_states_5",
            ("sample_approval", "confirmed_snapshot", "calculation", "holdings_states_api", "holdings_states_screens")),
}
REVIEW = "rd:01ARZ3NDEKTSV4RRFFQ69G5FAV"
RELEASE = "rel:20261201-1"
RAW_ASSET, OTHER_ASSET = [d for k, d in C.read_pinned_listing().items() if k.startswith("objects/sha256/")][:2]
SOURCE = "raw:sha256:" + RAW_ASSET
SEGMENT = f"seg:{RAW_ASSET[:12]}:p1-2:terms:rules"
EDITION = "ted:01ARZ3NDEKTSV4RRFFQ69G5FAV"
REALIZES = "a:01ARZ3NDEKTSV4RRFFQ69G5FAV"
KINDS = "보장 대상/지급 사유/제외/면책/감액/한도/갱신/가입 제약/담보 간 관계/특약 종속".split("/")


def run_marker(binding):
    return "ONJEON_ACCEPTANCE " + json.dumps(binding)


def cargo_log(name, outcome="ok", *, stdout=()):
    case = "acceptance::" + name.replace("-", "_")
    captures = ""
    if stdout:
        captures = (f"successes:\n\n---- {case} stdout ----\n" + "\n".join(stdout)
                    + f"\n\nsuccesses:\n    {case}\n\n")
    return (f"running 1 test\ntest {case} ... {outcome}\n\n{captures}"
            f"test result: ok. {int(outcome == 'ok')} passed; 0 failed; {int(outcome == 'ignored')} ignored; "
            "0 measured; 0 filtered out; finished in 0.01s\n")


def flutter_log(name, *, skipped=False, result="success", done_id=7, success=True, directory="integration_test",
                messages=()):
    events = [
        {"type": "suite", "suite": {"id": 0, "path": f"{directory}/home_test.dart"}},
        {"type": "testStart", "test": {"id": 7, "suiteID": 0, "name": name, "metadata": {"skip": skipped}}},
        *({"type": "print", "testID": case, "messageType": "print", "message": message} for case, message in messages),
        {"type": "testDone", "testID": done_id, "result": result, "skipped": skipped, "hidden": False},
        {"type": "done", "success": success},
    ]
    return "".join(json.dumps(event) + "\n" for event in events)


class ReleaseReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        self.registry = self.root / "tasks.json"
        self.purpose = self.root / "purpose.md"
        self.invariant_table = self.root / "invariants.md"
        self.tasks_state = self.root / "tasks_state.json"
        self.data = {
            "tasks": [{"id": f"T-AA-{i:02}"} for i in range(1, 21)],
            "feature_registry": [{"id": "feature", "tasks": ["T-AA-01"],
                                  "acceptance_tests": ["screen flow", "data trace"],
                                  "excluded": False, "scope_decision": None}],
        }
        self.table = "| # | 구현 작업 | 증거 ID |\n|---|---|---|\n" + "".join(
            f"| P{i:02} | T-AA-{i:02} | E-P{i:02} |\n" for i in range(1, 21))
        self.manifest = {
            "version": 1,
            "rows": {f"P{i:02}": self.record(f"P{i:02}", RETAINED_TESTS.get(f"P{i:02}")) for i in range(1, 21)},
            "features": {"feature": self.record("feature", ["screen flow", "data trace"])},
            "invariants": {},
            "evidence_records": {},
        }
        self.manifest["rows"]["P18"]["evidence"].append("conditions.capture")
        (self.evidence / "conditions.capture").write_text("Synthetic factual labels")
        self.write_example_traces()
        self.add_ux_confirmation()
        self.ledger = {"version": 1, "tasks": {}}
        for task in self.data["tasks"]:
            tid = task["id"]
            reference = f"{tid}/review.md"
            (self.evidence / tid).mkdir()
            (self.evidence / reference).write_text("Synthetic task evidence.\n")
            self.ledger["tasks"][tid] = {"state": "done", "merge_sha": "a" * 40,
                                         "evidence_path": reference}
        self.invariant_rows = ["| 불변식 | 과제/필수 시험 ID |", "| --- | --- |"]
        for number, task in enumerate(self.data["tasks"][:18], 1):
            iid, tid, name = f"I{number}", task["id"], f"invariant-test-{number}"
            task.update(required_test_ids=[name], tests=[f"시험 {name}: case"])
            self.invariant_rows.append(f"| {iid} | `{tid}/{name}` |")
            log = f"{tid}/invariant.log"
            (self.evidence / log).write_text(f"ONJEON_INVARIANT {name} PASS\n")
            self.manifest["invariants"][iid] = {
                "environment": "release", "evidence": [self.ledger["tasks"][tid]["evidence_path"]],
                "acceptance_tests": [{"name": name, "log": log, "exit_code": 0}],
            }
        self.write()

    def record(self, key, names=None):
        (self.evidence / f"{key}.txt").write_text("Synthetic test artifact, not product evidence.\n")
        (self.evidence / f"{key}.log").write_text("Synthetic successful execution.\n")
        return {"environment": "release", "evidence": [f"{key}.txt"],
                "acceptance_tests": [{"name": name, "log": f"{key}.log", "exit_code": 0}
                                     for name in (names or ["purpose acceptance"])]}

    def put(self, name, data):
        (self.evidence / name).write_text(json.dumps(data), encoding="utf-8")

    def get(self, name):
        return json.loads((self.evidence / name).read_text(encoding="utf-8"))

    def digest(self, name):
        return hashlib.sha256((self.evidence / name).read_bytes()).hexdigest()

    def capture(self, name):
        path = f"{name}.capture"
        (self.evidence / path).write_bytes(f"stand-in for reviewed capture of {name}".encode())
        return {"path": path, "sha256": self.digest(path)}

    def ux_result(self):
        return {
            "schema": "onjeon.ux-confirmation.v1",
            "prereg": {
                "path": "PREREG.md",
                "sha256": self.digest("T-UX-01/PREREG.md"),
                "owner_confirmed": True,
                "committed_before_first_session": True,
                "frozen_at": "2026-11-30T09:00:00+09:00",
                "thresholds": {"U1": 0.8, "U2": 0.8, "U3": 0.8, "U4": 0.9,
                               "U5": 0.8, "U6": 0.9, "U7": 0.9},
                "confirmation_participants_min": 12,
                "same_misunderstanding_fail_at": 3,
            },
            "round": {
                "kind": "confirmation",
                "fresh_participants": 12,
                "round_1_included": False,
                "participants_non_experts": True,
                "virtual_contract_only": True,
                "personal_data_used": False,
                "health_or_family_data_used": False,
                "started_at": "2026-12-01T10:00:00+09:00",
            },
            "tasks": {
                "U1": {"k": 10, "n": 12, "same_misunderstanding_max": 0},
                "U2": {"k": 10, "n": 12, "same_misunderstanding_max": 0},
                "U3": {"k": 10, "n": 12, "same_misunderstanding_max": 0},
                "U4": {"k": 11, "n": 12, "same_misunderstanding_max": 0},
                "U5": {"k": 10, "n": 12, "same_misunderstanding_max": 0},
                "U6": {"k": 11, "n": 12, "same_misunderstanding_max": 0},
                "U7": {"k": 11, "n": 12, "same_misunderstanding_max": 0,
                       "kind": "explanation_vs_source"},
            },
            "reporting": {"k_of_n": True, "small_sample_limits_stated": True,
                          "claims_before_confirmation": False},
            "failed_tasks_retested": True,
        }

    def add_ux_confirmation(self):
        directory = self.evidence / "T-UX-01"
        directory.mkdir()
        (directory / "PREREG.md").write_text(
            "DEC-D-16 confirmation PREREG. 소유자 확인. "
            "U1-U7 thresholds 80% and 90%, 12 fresh participants, U7.\n",
            encoding="utf-8")
        path = "T-UX-01/confirmation-round.json"
        self.put(path, self.ux_result())
        entry = {"path": path, "sha256": self.digest(path)}
        for row in ("P18", "P19"):
            self.manifest["rows"][row]["ux_confirmation"] = copy.deepcopy(entry)

    def set_ux_result(self, data):
        path = "T-UX-01/confirmation-round.json"
        self.put(path, data)
        entry = {"path": path, "sha256": self.digest(path)}
        for row in ("P18", "P19"):
            self.manifest["rows"][row]["ux_confirmation"] = copy.deepcopy(entry)

    def producer_for(self, owners):
        group, key = owners[0]
        return f"T-AA-{int(key[1:]):02d}" if group in ("rows", "invariants") else "T-AA-01"

    def evidence_id_for(self, owners, number):
        row_keys = {key for group, key in owners if group == "rows"}
        if len(owners) == 1 and owners[0][0] in ("rows", "invariants"):
            base = f"E-{owners[0][1]}-"
        elif len(owners) == 1 and owners[0][0] == "features":
            base = f"E-F-{owners[0][1]}-"
        elif len(row_keys) == 1 and all(group == "rows" for group, _ in owners):
            base = f"E-{row_keys.pop()}-"
        else:
            base = C.SHARED_EVIDENCE_ID
        return f"{base}{number:02d}"

    def sync_provenance(self):
        """Register a valid record for every referenced path unless a test replaced it."""
        if not isinstance(self.manifest, dict):
            return
        records = self.manifest.setdefault("evidence_records", {})
        if not isinstance(records, dict):
            return
        owners = {}
        for group in ("rows", "features", "invariants"):
            group_records = self.manifest.get(group)
            if not isinstance(group_records, dict):
                continue
            for key, record in group_records.items():
                if not isinstance(record, dict):
                    continue
                for path in C.item_paths(record):
                    owners.setdefault(path, []).append((group, key))
        used = {record.get("path") for record in records.values() if isinstance(record, dict)}
        number = len(records) + 1
        for path, path_owners in sorted(owners.items()):
            if path in used:
                continue
            while True:
                evidence_id = self.evidence_id_for(list(path_owners), number)
                if evidence_id not in records:
                    break
                number += 1
            number += 1
            kind = ("acceptance_log" if path.endswith(".log")
                    else "screen_capture" if path.endswith(".capture")
                    else "coverage_report")
            records[evidence_id] = {
                "path": path, "kind": kind, "release_id": RELEASE,
                "raw_asset_sha256": RAW_ASSET,
                "producing_task": self.producer_for(path_owners),
                "environment": "release", "origin": "pipeline",
            }

    def record_id(self, path):
        matches = [key for key, value in self.manifest["evidence_records"].items()
                   if value["path"] == path]
        self.assertEqual(1, len(matches), matches)
        return matches[0]

    def write_example_traces(self):
        families = ["family-a", "family-b"]
        claims = {}
        approvals = {}
        clauses = {}
        for i, kind in enumerate(KINDS):
            assertion = f"a:{i:026d}"
            clause = f"clause:{SEGMENT}/art{i}#p1:text@1"
            claims[kind] = {"assertion_id": assertion, "origin": "pipeline", "review_status": "accepted",
                            "decision": {"by": "review_decision"}, "review_decision_id": REVIEW,
                            "basis": "disclosure", "clause_ref": clause}
            approvals[assertion] = {"label_kind": kind, "clause_ref": clause, "origin": "pipeline", "criticality": "c0"}
            clauses[clause] = SOURCE
        link = {"assertion_id": REALIZES, "origin": "pipeline", "review_status": "accepted",
                "decision": {"by": "review_decision", "ref": REVIEW}, "review_decision_id": REVIEW,
                "terms_edition_id": EDITION, "current": True}
        approvals[REALIZES] = {"predicate": "realizes", "subject": SEGMENT, "object": EDITION, "origin": "pipeline",
                               "edition_status": "confirmed"}
        editions = {EDITION: {"id": EDITION, "edition_status": "confirmed", "accepted_realizes": [REALIZES]}}
        self.put("disclosure", {"kind": "public_disclosure", "disclosure_ids": [SOURCE], "clauses": clauses,
                                "realizes": {SEGMENT: link}, "terms_editions": editions})
        self.put("d02", {"gate": "D-02", "fulfilled": True})
        self.put("label_dictionary", {"approved": True, "label_kinds": KINDS})
        self.put("review-audit", {"review_decision_id": REVIEW, "disclosure_id": SOURCE, "outcome": "accepted",
                                  "provider_kind": "live", "provider_family_labels": families,
                                  "approved_assertions": approvals})
        self.put("decision", {"id": REVIEW, "environment": "production", "outcome": "accepted",
                              "disclosure_id": SOURCE, "approved_assertion_ids": list(approvals), "provider_family_labels": families,
                              "audit_log": "review-audit", "audit_log_sha256": self.digest("review-audit")})

        service = {"kind": "public_disclosure", "profile": "service_conformance",
                   "is_service_evidence": True, "run_id": "run-P06"}
        self.put("service_constraints", dict(service, review_decision_ids=[REVIEW], disclosure_ids=[SOURCE], violations=0))
        self.put("fixture_rejection", dict(service, fixture_rejected=True))
        self.put("hold_trace", dict(service, review_decision_id=REVIEW, disclosure_id=SOURCE, hold_engine_calls=0))

        sample = {"sample_id": "sample-1", "kind": "redacted_enrollment_pdf"}
        self.put("sample_approval", dict(sample, gate="D-17", approved_for_use=True))
        fields = {"edition": "edition-A", "coverages": "set-B", "amounts": "set-C"}
        self.put("confirmed_snapshot", dict(sample, id="snapshot-1", user_confirmed=True, confirmed_fields=fields))
        contract = dict(sample, snapshot_id="snapshot-1", run_id="run-P07")
        detail_capture = {"contract_detail": self.capture("contract_detail")}
        self.put("contract_detail", dict(contract, displayed_fields=fields, captures=detail_capture))
        self.put("partial_hold", dict(contract, dependent_status="held", independent_kept=True))
        home = dict(contract, run_id="run-P10")
        self.put("calculation", dict(home, result_ref="result-1"))
        states = {"confirmed": {"result_ref": "result-1"}, "none_declared": {"basis": "user_declaration"},
                  "pending_confirmation": {"holdings_amount": None},
                  "unknown": {"holdings_amount": None}, "skipped": {"holdings_amount": None}}
        home_captures = {state: self.capture(state) for state in states}
        self.put("holdings_states_api", dict(home, states=states))
        self.put("holdings_states_screens", dict(home, displayed_states=states, captures=home_captures))

        self.put("release", {"id": RELEASE, "release_kind": "production", "publication_state": "released",
                             "review_decision_ids": [REVIEW]})
        twin = {"kind": "released_product_twin", "run_id": "run-P08", "release_id": RELEASE,
                "publication_state": "released"}
        boundaries = {"reduction": "result-at-reduction-boundary", "exemption": "result-at-exemption-boundary"}
        boundary_captures = {key: self.capture(key) for key in boundaries}
        self.put("boundary_calculation", dict(twin, boundary_results=boundaries))
        self.put("mobile_boundary", dict(twin, displayed_results=boundaries, captures=boundary_captures))

        captures = {"P07": detail_capture, "P08": boundary_captures, "P10": home_captures}
        self.bindings = {
            "P04": {"kind": "public_disclosure", "run_id": "run-P04", "disclosure_ids": [SOURCE],
                    "review_decision_ids": [REVIEW],
                    "assertion_ids": sorted(claim["assertion_id"] for claim in claims.values()),
                    "realizes_assertion_ids": [REALIZES], "terms_edition_ids": [EDITION]},
            "P06": dict(service, review_decision_ids=[REVIEW], disclosure_ids=[SOURCE],
                        review_decision_id=REVIEW, disclosure_id=SOURCE),
            "P07": contract,
            "P08": twin,
            "P10": home,
        }
        for row, (test, roles) in ROW_RUNS.items():
            record = self.manifest["rows"][row]
            record["origin"] = f"{row}.json"
            record["evidence"].extend([record["origin"], *roles])
            record["evidence"].extend(item["path"] for item in captures.get(row, {}).values())
            record["acceptance_tests"][0]["name"] = test
            log = self.bound_log(row, self.bindings.get(row))
            (self.evidence / f"{row}.log").write_text(log, encoding="utf-8")
            trace = {"row": row, "run_id": f"run-{row}", "acceptance_log": f"{row}.log",
                     "acceptance_log_sha256": self.digest(f"{row}.log"),
                     "artifacts": {role: role for role in roles}}
            if row in ("P07", "P10"):
                trace.update(sample)
            else:
                trace.update(kind="public_disclosure", review_decisions={REVIEW: "decision"})
                record["evidence"].extend(["decision", "review-audit"])
            if row == "P04":
                trace["label_kinds"] = claims
            elif row == "P06":
                trace.update(profile="service_conformance", fixture_rejected=True, hold_engine_calls=0)
            elif row == "P08":
                trace.update(kind="released_product_twin", release_id=RELEASE, publication_state="released")
            self.put(record["origin"], trace)

    def bound_log(self, row, binding):
        name = ROW_RUNS[row][0]
        if row in ("P08", "P10"):
            return flutter_log(name.removeprefix("integration_test "), messages=[(7, run_marker(binding))])
        return cargo_log(name, stdout=() if binding is None else [run_marker(binding)])

    def write(self, sync=True):
        if sync:
            self.sync_provenance()
        self.registry.write_text(json.dumps(self.data))
        self.purpose.write_text(self.table)
        self.invariant_table.write_text("\n".join(self.invariant_rows) + "\n")
        self.tasks_state.write_text(json.dumps(self.ledger))
        (self.evidence / "readiness.json").write_text(json.dumps(self.manifest))

    def cli(self, *extra):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--registry", str(self.registry),
                               "--purpose", str(self.purpose), "--tasks-state", str(self.tasks_state),
                               "--invariant-table", str(self.invariant_table),
                               "--evidence", str(self.evidence),
                               "--json", *map(str, extra)], cwd=self.root, capture_output=True, text=True)

    def report(self, code):
        self.write()
        result = self.cli()
        self.assertEqual(code, result.returncode, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def raw_report(self, code):
        self.write(sync=False)
        result = self.cli()
        self.assertEqual(code, result.returncode, result.stdout + result.stderr)
        return result

    def assert_open(self, report, key, reason):
        group = "rows" if key.startswith("P") else "features"
        self.assertEqual("open", report[group][key]["status"])
        self.assertIn(reason, " ".join(report[group][key]["reasons"]))

    def test_unrelated_pinned_asset_cannot_substitute_for_disclosure(self):
        self.sync_provenance()
        for path in ("disclosure", "decision", "review-audit"):
            record = self.manifest["evidence_records"][self.record_id(path)]
            record["raw_asset_sha256"] = OTHER_ASSET
            report = self.report(1)
            for row in ("P04", "P06", "P08"):
                self.assert_open(report, row, "disclosure")
            record["raw_asset_sha256"] = RAW_ASSET

    def test_all_covered_and_all_post_merge_states(self):
        rules = json.loads((C.BUNDLE / "daemon_rules.json").read_text())
        self.assertEqual(set(rules["post_merge_states"]), C.POST_MERGE)
        for state in ("merged", "audit_queued", "done"):
            with self.subTest(state=state):
                self.ledger["tasks"]["T-AA-01"]["state"] = state
                report = self.report(0)
                self.assertEqual({"open": 0, "closed": 20, "excluded": 0}, report["rows_counts"])
                self.assertEqual(1, report["features_counts"]["closed"])
                self.assertEqual(18, report["invariants_counts"]["closed"])

    def test_invariant_table_cannot_omit_duplicate_or_invent_rows(self):
        original = self.invariant_rows[:]
        for mutation, expected in (
            (original[:-1], "missing invariant rows: ['I18']"),
            (original + original[-1:], "duplicate or malformed invariant row: I18"),
            (original[:-1] + [original[-1].replace("I18", "I19")], "malformed invariant row: I19"),
            (original[:-1] + [original[-1].replace("T-AA-18", "T-ZZ-99")], "unknown owner"),
            (original[:-1] + [original[-1].replace("`T-AA-18/invariant-test-18`", "")], "invalid invariant task/test"),
        ):
            with self.subTest(expected=expected):
                self.invariant_rows = mutation
                self.write()
                result = self.cli()
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn(expected, result.stderr)

    def test_invariant_requires_registration_and_test_description_on_its_owner(self):
        owner, unrelated = self.data["tasks"][:2]
        for field in ("required_test_ids", "tests"):
            with self.subTest(field=field):
                value = owner.pop(field)
                unrelated[field].extend(value)
                self.write()
                result = self.cli()
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn(f"I1: T-AA-01/invariant-test-1", result.stderr)
                owner[field] = value

    def test_invariant_log_must_pass_under_its_own_task(self):
        record = self.manifest["invariants"]["I1"]
        log = record["acceptance_tests"][0]
        own_log = self.evidence / log["log"]
        passing = own_log.read_text()
        for contents in ("passing log for anything", passing + passing, passing + passing.replace("PASS", "FAIL")):
            with self.subTest(contents=contents):
                own_log.write_text(contents)
                report = self.report(1)
                self.assertEqual(20, report["rows_counts"]["closed"])
                self.assertEqual(1, report["features_counts"]["closed"])
                self.assertIn("one passing named verdict", " ".join(report["invariants"]["I1"]["reasons"]))
        other = self.evidence / "T-AA-02/borrowed.log"
        other.write_text(passing)
        own_log.unlink()
        own_log.symlink_to(other)
        self.assertIn("owning task", " ".join(self.report(1)["invariants"]["I1"]["reasons"]))
        log["log"] = "T-AA-02/borrowed.log"
        self.assertIn("owning task", " ".join(self.report(1)["invariants"]["I1"]["reasons"]))
        own_log.unlink()
        own_log.write_text(passing)
        log.update(log="T-AA-01/invariant.log", exit_code=1)
        self.assertIn("did not pass", " ".join(self.report(1)["invariants"]["I1"]["reasons"]))

    def test_multi_owner_invariant_rejects_swapped_producing_task(self):
        # I6-style: two owners. The API log stays under its owner directory,
        # but its provenance names the other mapped task.
        self.invariant_rows[2] = self.invariant_rows[2].removesuffix(" |") + ", `T-AA-02/invariant-test-2` |"
        record = self.manifest["invariants"]["I1"]
        record["acceptance_tests"].extend(self.manifest["invariants"]["I2"]["acceptance_tests"])
        self.report(0)
        log_id = self.record_id("T-AA-01/invariant.log")
        self.manifest["evidence_records"][log_id]["producing_task"] = "T-AA-02"
        reasons = " ".join(self.report(1)["invariants"]["I1"]["reasons"])
        self.assertIn("does not own evidence path T-AA-01/invariant.log", reasons)

    def test_invariant_needs_evidence_from_every_mapped_owner(self):
        self.invariant_rows[2] = self.invariant_rows[2].removesuffix(" |") + ", `T-AA-02/invariant-test-2` |"
        record = self.manifest["invariants"]["I1"]
        self.assertIn("missing acceptance test: invariant-test-2",
                      self.report(1)["invariants"]["I1"]["reasons"])
        record["acceptance_tests"].extend(self.manifest["invariants"]["I2"]["acceptance_tests"])
        self.report(0)
        self.ledger["tasks"]["T-AA-02"]["state"] = "building"
        self.assertIn("T-AA-02: not post_merge", " ".join(self.report(1)["invariants"]["I1"]["reasons"]))

    def test_invariant_fixture_or_missing_evidence_keeps_gate_open(self):
        record = self.manifest["invariants"]["I1"]
        record["environment"] = "fixture"
        self.assertIn("missing release evidence environment", " ".join(self.report(1)["invariants"]["I1"]["reasons"]))
        record["environment"] = "release"
        del record["evidence"]
        self.assertIn("missing/invalid evidence references", self.report(1)["invariants"]["I1"]["reasons"])
        del self.manifest["invariants"]
        self.assertEqual(18, self.report(1)["invariants_counts"]["open"])

    def test_passing_invariant_log_still_requires_release_provenance(self):
        records = self.manifest["evidence_records"]
        log_id = self.record_id("T-AA-01/invariant.log")
        records[log_id]["origin"] = "fixture"
        report = self.report(1)
        self.assertIn("origin=fixture", " ".join(report["invariants"]["I1"]["reasons"]))
        self.assertEqual(1, report["invariants_counts"]["open"])
        del records[log_id]
        report = json.loads(self.raw_report(1).stdout)
        self.assertIn("missing provenance record for acceptance log",
                      " ".join(report["invariants"]["I1"]["reasons"]))

    def test_p18_p19_require_a_passing_d16_confirmation_round(self):
        # Both rows stay open when the result is missing, tampered with, or
        # below the DEC-D-16 per-task numbers. Recording PREREG/thresholds alone
        # cannot close them.
        for row in ("P18", "P19"):
            with self.subTest(row=row):
                saved = self.manifest["rows"][row].pop("ux_confirmation")
                self.assert_open(self.report(1), row,
                                 "missing D-16 confirmation-round result record")
                self.manifest["rows"][row]["ux_confirmation"] = saved

        saved = copy.deepcopy(self.manifest["rows"]["P18"]["ux_confirmation"])
        self.manifest["rows"]["P18"]["ux_confirmation"]["sha256"] = "0" * 64
        self.assert_open(self.report(1), "P18", "confirmation result hash mismatch")
        self.manifest["rows"]["P18"]["ux_confirmation"] = saved

        result = self.ux_result()
        result["tasks"]["U7"]["k"] = 10
        self.set_ux_result(result)
        self.assert_open(self.report(1), "P18", "below the DEC-D-16 9/10 threshold")
        self.assert_open(self.report(1), "P19", "below the DEC-D-16 9/10 threshold")

        result = self.ux_result()
        result["tasks"]["U7"]["same_misunderstanding_max"] = 3
        self.set_ux_result(result)
        self.assert_open(self.report(1), "P18", "repeated the same misunderstanding")

        result = self.ux_result()
        result["round"]["fresh_participants"] = 11
        for item in result["tasks"].values():
            item["n"] = 11
            item["k"] = 10
        self.set_ux_result(result)
        self.assert_open(self.report(1), "P18", "at least 12 fresh participants")

        result = self.ux_result()
        result["round"]["round_1_included"] = True
        self.set_ux_result(result)
        self.assert_open(self.report(1), "P19", "fresh participants, not round 1")

        result = self.ux_result()
        result["prereg"]["owner_confirmed"] = False
        self.set_ux_result(result)
        self.assert_open(self.report(1), "P18", "owner's confirmation or override")

        self.set_ux_result(self.ux_result())
        self.assertEqual("closed", self.report(0)["rows"]["P18"]["status"])
        self.assertEqual("closed", self.report(0)["rows"]["P19"]["status"])

    def test_empty_evidence_or_missing_directory_reports_20_open(self):
        empty = self.root / "empty"
        for exists in (False, True):
            if exists:
                empty.mkdir()
            result = self.cli("--evidence", empty)
            self.assertEqual(1, result.returncode, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual({"open": 20, "closed": 0, "excluded": 0}, report["rows_counts"])
            self.assertEqual({f"P{i:02}" for i in range(1, 21)}, set(report["rows"]))
            self.assertEqual(18, report["invariants_counts"]["open"])

    def test_purpose_rows_all_closed_every_row_requires_evidence_and_logs(self):
        for i in range(1, 21):
            key = f"P{i:02}"
            for suffix in ("txt", "log"):
                with self.subTest(row=key, artifact=suffix):
                    path = self.evidence / f"{key}.{suffix}"
                    content = path.read_bytes()
                    path.unlink()
                    report = self.report(1)
                    self.assertEqual(1, report["rows_counts"]["open"])
                    self.assert_open(report, key, "missing/empty artifact")
                    path.write_bytes(content)

    def test_release_readiness_rejects_incomplete_feature(self):
        for field in ("evidence", "acceptance_tests"):
            with self.subTest(field=field):
                saved = self.manifest["features"]["feature"].pop(field)
                self.assert_open(self.report(1), "feature", "missing")
                self.manifest["features"]["feature"][field] = saved
        for suffix in ("txt", "log"):
            path = self.evidence / f"feature.{suffix}"
            content = path.read_bytes()
            path.unlink()
            self.assert_open(self.report(1), "feature", "missing/empty artifact")
            path.write_bytes(content)

    def test_every_linked_task_requires_post_merge(self):
        for i in range(1, 21):
            tid = f"T-AA-{i:02}"
            for state in (None, "building", "merge_wait", "merged_invalid_approval", "cancelled", "unknown"):
                with self.subTest(task=i, state=state):
                    self.ledger["tasks"][tid]["state"] = state
                    report = self.report(1)
                    self.assert_open(report, f"P{i:02}", f"{tid}: not post_merge")
                    if i == 1:
                        self.assert_open(report, "feature", f"{tid}: not post_merge")
            self.ledger["tasks"][tid]["state"] = "done"

    def test_legacy_states_and_contract_prose_cannot_supply_or_override_ledger_state(self):
        self.manifest["task_states"] = {"T-AA-01": "cancelled"}
        self.report(0)
        self.manifest["task_states"]["T-AA-01"] = "done"
        self.data["tasks"][0].update(state="done", merge_sha="a" * 40, evidence_path="P01.txt")
        del self.ledger["tasks"]["T-AA-01"]
        report = self.report(1)
        for key in ("P01", "feature"):
            self.assert_open(report, key, "T-AA-01: not post_merge (state=missing)")

    def test_post_merge_task_requires_both_sha_and_evidence(self):
        record = self.ledger["tasks"]["T-AA-01"]
        for field, reason in (("merge_sha", "missing merge SHA"),
                              ("evidence_path", "missing task evidence path")):
            with self.subTest(field=field):
                saved = record[field]
                record[field] = None
                report = self.report(1)
                for key in ("P01", "feature"):
                    self.assert_open(report, key, f"T-AA-01: {reason}")
                record[field] = saved

    def test_task_evidence_requires_a_nonempty_regular_file_inside_evidence(self):
        (self.evidence / "empty.log").write_text(" \n")
        (self.root / "outside.log").write_text("outside")
        (self.evidence / "escape.log").symlink_to(self.root / "outside.log")
        (self.evidence / "cycle").symlink_to("cycle")
        for reference in ("missing", "empty.log", "../outside.log", str(self.root / "outside.log"),
                          "escape.log", "cycle", "T-AA-01", "illegal\x00path"):
            with self.subTest(reference=reference):
                self.ledger["tasks"]["T-AA-01"]["evidence_path"] = reference
                report = self.report(1)
                for key in ("P01", "feature"):
                    self.assert_open(report, key, "T-AA-01: task evidence")
                self.assertEqual(1, report["rows_counts"]["open"])

    def test_missing_row_record_and_reference_lists(self):
        saved = self.manifest["rows"].pop("P20")
        self.assert_open(self.report(1), "P20", "missing")
        self.manifest["rows"]["P20"] = saved
        for field in ("evidence", "acceptance_tests"):
            saved = self.manifest["rows"]["P20"][field]
            self.manifest["rows"]["P20"][field] = []
            self.assert_open(self.report(1), "P20", "missing")
            self.manifest["rows"]["P20"][field] = saved

    def test_all_tasks_in_a_row_are_required_and_repeated_headers_work(self):
        self.table = self.table.replace("| P01 | T-AA-01 |", "| P01 | `T-AA-01`, `T-AA-02` |")
        self.table = self.table.replace("| P10 |", "\n| # | 구현 작업 | 증거 ID |\n|---|---|---|\n| P10 |")
        self.report(0)
        del self.ledger["tasks"]["T-AA-02"]
        self.assert_open(self.report(1), "P01", "T-AA-02")

    def test_malformed_and_duplicate_execution_records_are_incomplete(self):
        record = self.manifest["rows"]["P01"]
        good = copy.deepcopy(record["acceptance_tests"])
        for logs in ("prose", [None], [{}], [{"name": "test", "log": "P01.log"}],
                     good + good, [{"name": "test", "log": None, "exit_code": 0}]):
            with self.subTest(logs=logs):
                record["acceptance_tests"] = logs
                self.assertEqual("open", self.report(1)["rows"]["P01"]["status"])

    def test_evidence_directory_cannot_be_a_file(self):
        self.assertEqual(2, self.cli("--evidence", self.registry).returncode)

    def test_text_output_reports_all_gate_counts(self):
        result = subprocess.run([sys.executable, "-I", str(SCRIPT), "--registry", str(self.registry),
                                 "--purpose", str(self.purpose), "--tasks-state", str(self.tasks_state),
                                 "--invariant-table", str(self.invariant_table),
                                 "--evidence", str(self.evidence)],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("purpose-rows-all-closed: open=0, closed=20, excluded=0", result.stdout)
        self.assertIn("release-readiness-rejects-incomplete: open=0, closed=1, excluded=0", result.stdout)
        self.assertIn("invariant-tests-all-verified: open=0, closed=18, excluded=0", result.stdout)

    def test_partial_scope_keeps_each_release_requirement(self):
        # Preserve the real scope notes alongside synthetic task references.
        table = C.PURPOSE.read_text(encoding="utf-8").splitlines()
        notes = {}
        for row, marker in (("P01", "공제 제외"), ("P18", "A7")):
            note = next(line for line in table if line.startswith(f"| {row} |")).split("|")[-3]
            self.assertIn(marker, note)
            notes[row] = note.strip()
        self.table = "| # | 구현 작업 | 축소·후속(근거) | 증거 ID |\n|---|---|---|---|\n" + "".join(
            f"| {row} | T-AA-{row[1:]} | {notes.get(row, '—')} | E-{row} |\n"
            for row in self.manifest["rows"])
        self.assertEqual(20, self.report(0)["rows_counts"]["closed"])
        for row, names in RETAINED_TESTS.items():
            logs = self.manifest["rows"][row]["acceptance_tests"]
            for log, name in zip(logs, names, strict=True):
                with self.subTest(row=row, missing=name):
                    log["name"] = "unrelated passing test"
                    report = self.report(1)
                    self.assert_open(report, row, f"missing acceptance test: {name}")
                    self.assertEqual({"open": 1, "closed": 19, "excluded": 0}, report["rows_counts"])
                    log["name"] = name

    def test_partial_scope_still_requires_report_and_capture(self):
        for row, path, kind in (("P01", "P01.txt", "coverage_report"),
                                ("P18", "conditions.capture", "screen_capture")):
            with self.subTest(row=row):
                record = self.manifest["evidence_records"][self.record_id(path)]
                record["kind"] = "release_record"
                self.assert_open(self.report(1), row, f"missing evidence kind: {kind}")
                record["kind"] = kind

    def test_partial_scope_claim_does_not_suppress_outstanding_obligations(self):
        for row, decision in (("P01", "ADR-0018"), ("P18", "BLUEPRINT §1 A7")):
            self.manifest["rows"][row] = {"excluded": True, "scope_decision": decision}
            del self.ledger["tasks"][f"T-AA-{row[1:]}"]
        report = self.report(1)
        self.assertEqual({"open": 2, "closed": 18, "excluded": 0}, report["rows_counts"])
        for row in RETAINED_TESTS:
            for reason in ("unsupported exclusion", "not post_merge", "missing/invalid evidence",
                           "missing acceptance_tests execution logs"):
                self.assert_open(report, row, reason)
        self.assert_open(report, "P18", "missing D-16 confirmation-round result")

    def test_unsupported_exclusions_including_partial_scope_and_pending_gates(self):
        for key in ("P01", "P02", "P18", "P20", "feature"):
            group = "features" if key == "feature" else "rows"
            for decision in (None, "invented", "ADR-0018", "DEC-D-18", "BLUEPRINT §1 A7"):
                with self.subTest(key=key, decision=decision):
                    record = self.manifest[group][key]
                    record.update(excluded=True, scope_decision=decision)
                    self.assert_open(self.report(1), key, "unsupported exclusion")
                    del record["excluded"], record["scope_decision"]
        self.data["feature_registry"][0].update(excluded=True, scope_decision="ADR-0018")
        self.assert_open(self.report(1), "feature", "unsupported exclusion")

    def test_fixture_evidence_failed_and_missing_named_tests(self):
        record = self.manifest["rows"]["P20"]
        record["environment"] = "fixture"
        self.assert_open(self.report(1), "P20", "fixture/test")
        record["environment"] = "release"
        for code in (1, False, "0", None):
            record["acceptance_tests"][0]["exit_code"] = code
            self.assert_open(self.report(1), "P20", "did not pass")
        record["acceptance_tests"][0]["exit_code"] = 0
        self.manifest["features"]["feature"]["acceptance_tests"].pop()
        self.assert_open(self.report(1), "feature", "missing acceptance test: data trace")

    def test_environment_change_alone_cannot_promote_fixture_runs(self):
        for row in ROW_RUNS:
            self.manifest["rows"][row].pop("origin")
        for environment in ("test", "release"):
            for row in ROW_RUNS:
                self.manifest["rows"][row]["environment"] = environment
            report = self.report(1)
            self.assertEqual(len(ROW_RUNS), report["rows_counts"]["open"])
            for row in ROW_RUNS:
                self.assert_open(report, row, "missing/unregistered origin evidence")

    def test_synthetic_or_unknown_input_never_counts_as_row_provenance(self):
        for row, kind in (("P04", "fixture"), ("P06", "historical_fixture"), ("P07", "synthetic_pdf"),
                          ("P08", "golden"), ("P10", "synthetic_pdf")):
            path = self.manifest["rows"][row]["origin"]
            trace = self.get(path)
            for change in ({"kind": kind}, {"kind": None}, {"row": "P01"}, {"artifacts": {}},
                           {"is_service_evidence": False}, {"profile": "historical_fixture"}):
                with self.subTest(row=row, change=change):
                    self.put(path, dict(trace, **change))
                    self.assert_open(self.report(1), row, f"{row} origin")
            self.put(path, trace)

    def test_origin_must_reference_the_required_tests_usable_execution_log(self):
        row = self.manifest["rows"]["P06"]
        row["acceptance_tests"][0]["name"] = "historical results"
        self.assert_open(self.report(1), "P06", "missing acceptance test: profile-historical-vs-service")
        row["acceptance_tests"].append({"name": "profile-historical-vs-service", "log": "P06.txt", "exit_code": 0})
        self.assert_open(self.report(1), "P06", "origin must reference the passing")
        row["origin"] = "P06.txt"  # Nonempty plaintext cannot masquerade as an execution trace.
        self.assert_open(self.report(1), "P06", "P06 origin")

    def test_decisions_require_production_real_providers_and_matching_run_evidence(self):
        decision = self.get("decision")
        audit = self.get("review-audit")
        for changed, audit_change, reason in (
            ({"environment": "test"}, {}, "must be production"),
            ({}, {"provider_kind": "mock"}, "live multi-family"),
            ({"provider_family_labels": ["one", "one"]}, {"provider_family_labels": ["one", "one"]}, "live multi-family"),
            ({}, {"provider_family_labels": ["a", "b"]}, "live multi-family"),
            ({"id": "unrelated"}, {}, "ID mismatch"),
            ({"audit_log_sha256": "0" * 64}, {}, "hash mismatch"),
            ({"audit_log": "../other.log"}, {}, "unregistered"),
        ):
            with self.subTest(change=changed, run=audit_change):
                self.put("review-audit", dict(audit, **audit_change))
                digest = hashlib.sha256((self.evidence / "review-audit").read_bytes()).hexdigest()
                self.put("decision", dict(decision, audit_log_sha256=digest) | changed)
                report = self.report(1)
                for row in ("P04", "P06", "P08"):
                    self.assert_open(report, row, reason)
                for row in ("P07", "P10"):
                    self.assertEqual(report["rows"][row]["status"], "closed")
        self.put("decision", dict(decision, outcome="hold"))
        for row in ("P04", "P08"):
            self.assert_open(self.report(1), row, "unusable ReviewDecision outcome")

    def test_label_kinds_complete_needs_actual_basis_and_review_for_every_kind(self):
        trace = self.get("P04.json")
        claim = trace["label_kinds"]["한도"]
        for change in ({"origin": "fixture"}, {"decision": {"by": "fixture_assumption"}},
                       {"decision": {"by": "review_decision", "ref": "other"}},
                       {"review_status": "hold"}, {"basis": "absent"}, {"clause_ref": "fixture-only"},
                       {"assertion_id": ""}, {"review_decision_id": None}):
            with self.subTest(change=change):
                trace["label_kinds"]["한도"] = dict(claim, **change)
                self.put("P04.json", trace)
                self.assert_open(self.report(1), "P04", "P04 origin")
        del trace["label_kinds"]["한도"]
        self.put("P04.json", trace)
        self.assert_open(self.report(1), "P04", "missing label kinds")

    def test_historical_constraints_and_nonzero_hold_calls_cannot_close_p06(self):
        trace = self.get("P06.json")
        for change in ({"profile": "historical_fixture"}, {"fixture_rejected": False},
                       {"hold_engine_calls": False}, {"hold_engine_calls": 1}, {"review_decisions": {}}):
            with self.subTest(change=change):
                self.put("P06.json", dict(trace, **change))
                self.assert_open(self.report(1), "P06", "P06 origin")

    def test_boundary_run_must_use_the_reviewed_release(self):
        release = self.get("release")
        for change in ({"release_kind": "test"}, {"review_decision_ids": []},
                       {"review_decision_ids": ["another-decision"]}, {"id": "other-release"}, {"release_id": "rel:case-r26"}):
            self.put("release", dict(release, **change))
            self.assert_open(self.report(1), "P08", "does not trace")
        self.put("release", release)
        self.put("boundary_calculation", {"release_id": "other-release"})
        self.assert_open(self.report(1), "P08", "boundary calculation does not trace")

    def test_shared_private_sample_needs_approval_and_confirmed_snapshot(self):
        approval = self.get("sample_approval")
        for change in ({"sample_id": "different"}, {"approved_for_use": False}, {"gate": None},
                       {"kind": "synthetic_pdf"}):
            self.put("sample_approval", dict(approval, **change))
            report = self.report(1)
            reason = "non-service evidence" if "kind" in change else "D-17 approval"
            for row in ("P07", "P10"):
                self.assert_open(report, row, reason)
        for role in ("sample_approval", "confirmed_snapshot", "contract_detail", "partial_hold",
                     "calculation", "holdings_states_api", "holdings_states_screens"):
            self.put(role, dict(self.get(role), kind="real_enrollment_pdf"))
        for row in ("P07", "P10"):
            self.put(f"{row}.json", dict(self.get(f"{row}.json"), kind="real_enrollment_pdf"))
            self.replace_log(row, self.bound_log(row, self.bindings[row] | {"kind": "real_enrollment_pdf"}))
        self.report(0)
        snapshot = self.get("confirmed_snapshot")
        for change in ({"sample_id": "different"}, {"user_confirmed": False}):
            self.put("confirmed_snapshot", dict(snapshot, **change))
            report = self.report(1)
            for row in ("P07", "P10"):
                self.assert_open(report, row, "snapshot does not trace to approved sample")
        self.put("confirmed_snapshot", snapshot)
        self.put("calculation", {"snapshot_id": "unrelated"})
        self.assert_open(self.report(1), "P10", "calculation does not trace")

    def test_swapped_named_log_cannot_be_reused_by_a_valid_trace(self):
        for row in ROW_RUNS:
            (self.evidence / f"{row}.log").write_text("historical fixture 21/21")
        report = self.report(1)
        for row in ROW_RUNS:
            self.assert_open(report, row, "acceptance log hash mismatch")

    def replace_log(self, row, content):
        log = f"{row}.log"
        (self.evidence / log).write_text(content, encoding="utf-8")
        self.put(f"{row}.json", self.get(f"{row}.json") | {"acceptance_log_sha256": self.digest(log)})

    def test_rehashed_skipped_or_unrelated_tests_cannot_close_any_affected_row(self):
        for status in ("ignored", "other pass", "summary only"):
            with self.subTest(status=status):
                for row, (name, _) in ROW_RUNS.items():
                    if row in ("P08", "P10"):
                        case = name.removeprefix("integration_test ")
                        log = flutter_log(case + "_other" if status == "other pass" else case, skipped=status == "ignored")
                    else:
                        log = cargo_log(name, "ignored") if status == "ignored" else cargo_log(name + "-other")
                    self.replace_log(row, log if status != "summary only" else f"{name}\n1 passed\n")
                report = self.report(1)
                self.assertEqual(len(ROW_RUNS), report["rows_counts"]["open"])
                for row, (name, _) in ROW_RUNS.items():
                    self.assert_open(report, row, name)

    def test_rehashed_fixture_passes_cannot_close_rows_from_another_run(self):
        self.report(0)
        for row, binding in self.bindings.items():
            self.replace_log(row, self.bound_log(row, binding | {"run_id": f"fixture-{row}"}))
        report = self.report(1)
        self.assertEqual(report["rows_counts"]["open"], len(self.bindings))
        for row in self.bindings:
            self.assert_open(report, row, "does not match observed run_id")

    def test_acceptance_binding_must_match_each_observed_input(self):
        for row, field, value in (
            ("P04", "disclosure_ids", ["other"]), ("P04", "review_decision_ids", ["other"]),
            ("P04", "assertion_ids", ["a:" + "9" * 26]),
            ("P04", "realizes_assertion_ids", ["a:" + "9" * 26]),
            ("P04", "terms_edition_ids", ["ted:01ARZ3NDEKTSV4RRFFQ69G5FAW"]),
            ("P06", "review_decision_ids", ["other"]), ("P06", "disclosure_ids", ["other"]),
            ("P06", "review_decision_id", "other"), ("P06", "disclosure_id", "other"),
            ("P07", "sample_id", "other"), ("P07", "snapshot_id", "other"),
            ("P08", "release_id", "rel:20261201-2"), ("P08", "publication_state", "candidate"),
            ("P10", "sample_id", "other"), ("P10", "snapshot_id", "other"),
            ("P10", "kind", "real_enrollment_pdf"),
        ):
            with self.subTest(row=row, field=field):
                binding = self.bindings[row]
                self.replace_log(row, self.bound_log(row, binding | {field: value}))
                report = self.report(1)
                self.assert_open(report, row, f"does not match observed {field}")
                self.assertEqual(report["rows_counts"]["open"], 1)
                self.replace_log(row, self.bound_log(row, binding))

    def test_run_binding_must_be_emitted_once_by_the_passing_case(self):
        for row in ("P04", "P06"):
            cargo_name = ROW_RUNS[row][0]
            cargo_marker = run_marker(self.bindings[row])
            cargo_pass = cargo_log(cargo_name)
            case_prefix = "acceptance::" + cargo_name.replace("-", "_")[:7]
            for log in (cargo_pass, cargo_marker + "\n" + cargo_pass,
                        cargo_log("unrelated", stdout=[cargo_marker]) + cargo_pass,
                        cargo_log(cargo_name, stdout=[cargo_marker, cargo_marker]),
                        cargo_log(cargo_name, stdout=[cargo_marker]).replace(case_prefix, "other::" + case_prefix[12:], 1)):
                self.replace_log(row, log)
                self.assert_open(self.report(1), row, "must emit one run binding")
            self.replace_log(row, self.bound_log(row, self.bindings[row]))

        flutter_marker = run_marker(self.bindings["P10"])
        suite, start, message, end, done = self.bound_log("P10", self.bindings["P10"]).splitlines()
        for log in (flutter_log("home_states_5"), flutter_log("home_states_5", messages=[(6, flutter_marker)]),
                    flutter_log("home_states_5", messages=[(7, flutter_marker), (7, flutter_marker)]),
                    "\n".join([suite, message, start, end, done]), "\n".join([suite, start, end, message, done])):
            self.replace_log("P10", log)
            self.assert_open(self.report(1), "P10", "must emit one run binding")
        self.replace_log("P10", self.bound_log("P10", self.bindings["P10"] | {"fixture_only": True}))
        self.assert_open(self.report(1), "P10", "historical or non-service evidence")

    def test_p04_rejects_fixture_label_kinds_complete_log_substitutions(self):
        name = ROW_RUNS["P04"][0]
        binding = self.bindings["P04"]
        # Reviewer probe: same-name passing log marked historical_fixture and is_service_evidence=false.
        plain_fixture = cargo_log(name, stdout=["profile=historical_fixture", "is_service_evidence=false"])
        self.replace_log("P04", plain_fixture)
        report = self.report(1)
        self.assert_open(report, "P04", "must emit one run binding")
        self.assertEqual(report["rows_counts"]["open"], 1)

        for change, reason in (
            ({"profile": "historical_fixture", "is_service_evidence": False}, "historical or non-service evidence"),
            ({"origin": "fixture"}, "historical or non-service evidence"),
            ({"fixture_only": True}, "historical or non-service evidence"),
            ({"environment": "test"}, "production or release"),
            ({"publication_state": "fixture_only"}, "fixture_only publication_state"),
            ({"decision": {"by": "fixture_assumption"}}, "non-service evidence"),
            ({"assertion_ids": binding["assertion_ids"][:-1]}, "does not match observed assertion_ids"),
        ):
            with self.subTest(change=change):
                self.replace_log("P04", self.bound_log("P04", binding | change))
                report = self.report(1)
                self.assert_open(report, "P04", reason)
                self.assertEqual(report["rows_counts"]["open"], 1)
        self.replace_log("P04", self.bound_log("P04", binding))

        # Omitting run_id from P04.json leaves P04 open.
        trace = self.get("P04.json")
        self.put("P04.json", {k: v for k, v in trace.items() if k != "run_id"})
        self.assert_open(self.report(1), "P04", "missing observation run ID")
        self.put("P04.json", trace)

        # Separate production ReviewDecision for realizes must also appear in the test run binding.
        other_decision = "rd:01ARZ3NDEKTSV4RRFFQ69G5FAW"
        audit, decision = self.get("review-audit"), self.get("decision")
        realizes_audit = dict(audit, review_decision_id=other_decision,
                              approved_assertions={REALIZES: audit["approved_assertions"][REALIZES]})
        self.put("review-audit-realizes", realizes_audit)
        self.put("decision-realizes", dict(decision, id=other_decision, approved_assertion_ids=[REALIZES],
                                           audit_log="review-audit-realizes",
                                           audit_log_sha256=self.digest("review-audit-realizes")))
        self.manifest["rows"]["P04"]["evidence"].extend(["decision-realizes", "review-audit-realizes"])
        self.put("P04.json", trace | {"review_decisions": trace["review_decisions"] | {other_decision: "decision-realizes"}})
        basis = self.get("disclosure")
        basis["realizes"][SEGMENT].update(review_decision_id=other_decision,
                                          decision={"by": "review_decision", "ref": other_decision})
        self.put("disclosure", basis)
        self.assert_open(self.report(1), "P04", "does not match observed review_decision_ids")
        self.replace_log("P04", self.bound_log("P04", binding | {"review_decision_ids": [REVIEW, other_decision]}))
        self.report(0)

    def test_cargo_pass_must_belong_to_the_named_cases_completed_suite(self):
        name = ROW_RUNS["P04"][0]
        passed = self.bound_log("P04", self.bindings["P04"])
        skipped = cargo_log(name, "ignored")
        for log in (skipped + cargo_log("another-test"), passed.split("test result:")[0],
                    passed.replace("1 passed; 0 failed; 0 ignored", "0 passed; 0 failed; 1 ignored"),
                    skipped + passed, passed + skipped.split("\n\n")[1]):
            with self.subTest(log=log):
                self.replace_log("P04", log)
                self.assert_open(self.report(1), "P04", name)
        self.replace_log("P04", cargo_log("unrelated", "ignored") + passed)
        self.report(0)
        # A subprocess can write on the same line as an unrelated case result.
        self.replace_log("P04", cargo_log("unrelated").replace("test acceptance::", "...test acceptance::") + passed)
        self.report(0)

    def test_flutter_requires_matching_successful_completion(self):
        for change in ({"done_id": 8}, {"skipped": True}, {"result": "error"}, {"success": False},
                       {"directory": "test"}):
            with self.subTest(change=change):
                self.replace_log("P10", flutter_log("home_states_5", **change))
                self.assert_open(self.report(1), "P10", "integration_test home_states_5")
        suite, start, end, done = flutter_log("home_states_5").splitlines()
        conflicting = start.replace("home_states_5", "other")
        for events in ([suite, end, start, done], [suite, start, conflicting, end, done],
                       [suite, start, done], [suite, start, end], [suite, start, end, done, done],
                       [suite, start, end.replace('"hidden": false', '"hidden": true'), done]):
            with self.subTest(events=events):
                self.replace_log("P10", "\n".join(events))
                self.assert_open(self.report(1), "P10", "integration_test home_states_5")

    def test_p08_requires_released_publication_and_canonical_id_independently(self):
        for release_id, state in (("rel:case-r26", "fixture_only"), ("rel:case-r26", "released"),
                                  (RELEASE, "fixture_only"), (RELEASE, "candidate"), (RELEASE, None)):
            with self.subTest(release_id=release_id, publication_state=state):
                for role in ("P08.json", "boundary_calculation", "mobile_boundary"):
                    self.put(role, self.get(role) | {"release_id": release_id})
                release = self.get("release") | {"id": release_id, "publication_state": state}
                if state is None:
                    del release["publication_state"]
                self.put("release", release)
                self.assert_open(self.report(1), "P08", "release")
        self.put("release", self.get("release") | {"publication_state": "released"})
        for role in ("P08.json", "boundary_calculation", "mobile_boundary"):
            original = self.get(role)
            for state in ("fixture_only", "candidate", None):
                with self.subTest(role=role, publication_state=state):
                    modified = original | {"publication_state": state}
                    if state is None:
                        del modified["publication_state"]
                    self.put(role, modified)
                    self.assert_open(self.report(1), "P08", "release")
            self.put(role, original)
        # Reviewer probe: passing mobile test log reporting fixture_only (or non-released / missing state).
        binding = self.bindings["P08"]
        for state in ("fixture_only", "candidate", None, "omit"):
            with self.subTest(test_output_publication_state=state):
                modified = dict(binding)
                if state == "omit":
                    del modified["publication_state"]
                else:
                    modified["publication_state"] = state
                self.replace_log("P08", self.bound_log("P08", modified))
                report = self.report(1)
                self.assert_open(report, "P08", "publication_state")
                self.assertEqual(report["rows_counts"]["open"], 1)
        self.replace_log("P08", self.bound_log("P08", binding | {"release_kind": "test"}))
        self.assert_open(self.report(1), "P08", "non-service evidence")
        self.replace_log("P08", self.bound_log("P08", binding))
        self.report(0)

    def test_p06_hold_must_identify_the_reviewed_decision_and_its_own_source(self):
        hold = self.get("hold_trace")
        other_decision = "rd:01ARZ3NDEKTSV4RRFFQ69G5FAW"
        other_source = "raw:sha256:" + OTHER_ASSET
        # Both pairs are genuinely present in this run. Crossing them is still incorrect.
        self.put("review-audit-2", self.get("review-audit") | {"review_decision_id": other_decision,
                                                               "disclosure_id": other_source})
        self.put("decision-2", self.get("decision") | {"id": other_decision, "disclosure_id": other_source,
                 "audit_log": "review-audit-2", "audit_log_sha256": self.digest("review-audit-2")})
        self.manifest["rows"]["P06"]["evidence"].extend(["decision-2", "review-audit-2"])
        self.sync_provenance()
        for path in ["decision-2", "review-audit-2"]:
            self.manifest["evidence_records"][self.record_id(path)]["raw_asset_sha256"] = OTHER_ASSET
        trace = self.get("P06.json")
        self.put("P06.json", trace | {"review_decisions": trace["review_decisions"] | {other_decision: "decision-2"}})
        self.put("disclosure", self.get("disclosure") | {"disclosure_ids": [SOURCE, other_source]})
        self.put("service_constraints", self.get("service_constraints") | {
            "review_decision_ids": [REVIEW, other_decision], "disclosure_ids": [SOURCE, other_source]})
        binding = self.bindings["P06"] | {"review_decision_ids": [other_decision, REVIEW],
                                          "disclosure_ids": [other_source, SOURCE]}
        self.replace_log("P06", self.bound_log("P06", binding))
        self.report(0)
        plural = {k: v for k, v in hold.items() if k not in ("review_decision_id", "disclosure_id")}
        self.put("hold_trace", plural | {"review_decision_ids": [other_decision], "disclosure_ids": [other_source]})
        self.assert_open(self.report(1), "P06", "does not match observed review_decision_id")
        self.replace_log("P06", self.bound_log("P06", binding | {"review_decision_id": other_decision,
                                                                  "disclosure_id": other_source}))
        self.report(0)
        self.put("hold_trace", plural | {"review_decision_ids": [REVIEW], "disclosure_ids": [other_source]})
        self.assert_open(self.report(1), "P06", "hold")
        for change in ({"review_decision_id": other_decision}, {"disclosure_id": other_source}, {"decision_id": other_decision},
                       {"review_decision_id": "rd:01ARZ3NDEKTSV4RRFFQ69G5FAX", "disclosure_id": "other"},
                       {"review_decision_ids": [other_decision], "disclosure_ids": [other_source]}):
            with self.subTest(change=change):
                self.put("hold_trace", hold | change)
                self.assert_open(self.report(1), "P06", "hold")
        for field in ("disclosure_id", "review_decision_id"):
            self.put("hold_trace", {k: v for k, v in hold.items() if k != field})
            self.assert_open(self.report(1), "P06", "hold")

    def test_p04_basis_checks_source_hash_c0_and_enrollment_document_roles(self):
        trace, basis = self.get("P04.json"), self.get("disclosure")
        audit = self.get("review-audit")
        for kind, old, new, criticality, expected in (
            ("한도", RAW_ASSET[:12], "bbbbbbbbbbbb", "c0", 1),
            ("한도", ":terms:", ":summary:", "c0", 1),
            ("한도", ":terms:", ":summary:", "c1", 0),
            ("가입 제약", ":terms:", ":summary:", "c1", 1),
            ("가입 제약", ":terms:", ":summary:", "c2", 1),
            ("가입 제약", ":terms:", ":guide_page:", "c2", 1),
            ("가입 제약", ":terms:", ":business_method:", "c1", 0),
            ("가입 제약", ":terms:", ":rider_terms:", "c1", 0),
        ):
            with self.subTest(kind=kind, replacement=new, criticality=criticality):
                claim = trace["label_kinds"][kind]
                approved = audit["approved_assertions"][claim["assertion_id"]]
                original = claim["clause_ref"]
                clause = original.replace(old, new)
                claim["clause_ref"] = approved["clause_ref"] = clause
                approved["criticality"] = criticality
                self.put("P04.json", trace)
                self.put("disclosure", basis | {"clauses": basis["clauses"] | {clause: SOURCE}})
                self.put("review-audit", audit)
                self.put("decision", self.get("decision") | {"audit_log_sha256": self.digest("review-audit")})
                report = self.report(expected)
                if expected:
                    self.assert_open(report, "P04", "basis is not an original clause")
                claim["clause_ref"] = approved["clause_ref"] = original

    def test_observation_substitutions_keep_valid_origin_and_other_rows_closed(self):
        # Replace the referenced file in place. Ledger, manifest, origin and approval stay valid.
        historical = json.loads((C.BUNDLE / "tasks.json").read_text())["test_profiles"]["historical_fixture"]
        for row, roles, contradictions in (
            ("P06", ("service_constraints", "fixture_rejection", "hold_trace"),
             [historical, {"profile": "historical_fixture"}, {"is_service_evidence": False},
              {"kind": "golden"}, {"run_id": "other-service-run"}]),
            ("P07", ("contract_detail", "partial_hold"),
             [{"kind": "synthetic_pdf"}, {"snapshot_id": "other-snapshot"}, {"sample_id": "other-sample"}]),
            ("P08", ("boundary_calculation", "mobile_boundary"),
             [{"kind": "golden"}, {"release_id": "other-release"}, {"run_id": "some-other-boundary-run"}]),
            ("P10", ("calculation", "holdings_states_api", "holdings_states_screens"),
             [{"kind": "synthetic_pdf"}, {"snapshot_id": "other-snapshot"}, {"run_id": "unrelated-run"}]),
        ):
            for role in roles:
                original = self.get(role)
                for change in contradictions + [{"fixture_only": True}, {"environment": "test"}]:
                    with self.subTest(row=row, role=role, change=change):
                        self.put(role, original | change)
                        report = self.report(1)
                        self.assert_open(report, row, f"{row} origin")
                        self.assertEqual(report["rows_counts"]["open"], 1)
                self.put(role, {"example": role})  # Legacy presence-only report.
                self.assert_open(self.report(1), row, f"{row} origin")
                self.put(role, original)

    def test_holdings_states_come_from_the_vocabulary(self):
        vocabulary = json.loads((ROOT / "packages/schemas/vocabulary.json").read_text(encoding="utf-8"))
        axis = next(entry for entry in vocabulary["axes"] if entry["id"] == "policy_holdings_status")
        codes = tuple(value["code"] for value in axis["values"])
        self.assertEqual(codes, C.POLICY_HOLDINGS_STATES)
        self.assertEqual(set(codes), set(C.holdings_state_expected("result-1")))
        self.assertEqual(f"integration_test home_states_{len(codes)}", C.ROW_CHECKS["P10"][0])
        self.assertEqual(5, len(codes))

    def test_observed_results_must_satisfy_each_role(self):
        states = self.get("holdings_states_api")["states"]
        for row, role, change in (
            ("P06", "service_constraints", {"violations": 1}),
            ("P06", "service_constraints", {"review_decision_ids": ["other"]}),
            ("P06", "service_constraints", {"disclosure_ids": ["other"]}),
            ("P06", "fixture_rejection", {"fixture_rejected": False}),
            ("P06", "hold_trace", {"hold_engine_calls": False}),
            ("P06", "hold_trace", {"hold_engine_calls": 1}),
            ("P07", "contract_detail", {"displayed_fields": {"edition": "wrong"}}),
            ("P07", "partial_hold", {"dependent_status": "calculated"}),
            ("P07", "partial_hold", {"independent_kept": False}),
            ("P08", "mobile_boundary", {"displayed_results": {"exemption": "other-result"}}),
            ("P10", "holdings_states_api", {"states": states | {"confirmed": {"result_ref": "other-calculation"}}}),
            ("P10", "holdings_states_screens", {"displayed_states": states | {"skipped": states["none_declared"]}}),
        ):
            with self.subTest(row=row, role=role, change=change):
                original = self.get(role)
                self.put(role, original | change)
                self.assert_open(self.report(1), row, f"{row} origin")
                self.put(role, original)
        # Even matching output must meet the row's acceptance conditions.
        for api in (states | {"skipped": {"holdings_amount": 0}},
                    states | {"pending_confirmation": {"result_ref": "other-calculation"}},
                    {k: v for k, v in states.items() if k != "pending_confirmation"},
                    {k: v for k, v in states.items() if k != "unknown"}):
            self.put("holdings_states_api", self.get("holdings_states_api") | {"states": api})
            self.put("holdings_states_screens", self.get("holdings_states_screens") | {"displayed_states": api})
            self.assert_open(self.report(1), "P10", "API and screens")
        self.put("boundary_calculation", self.get("boundary_calculation") | {"boundary_results": {"exemption": "x"}})
        self.put("mobile_boundary", self.get("mobile_boundary") | {"displayed_results": {"exemption": "x"}})
        self.assert_open(self.report(1), "P08", "boundary days")

    def test_screen_exports_bind_the_registered_captures(self):
        for row, role in (("P07", "contract_detail"), ("P08", "mobile_boundary"), ("P10", "holdings_states_screens")):
            original = self.get(role)
            captures = original["captures"]
            key = next(iter(captures))
            for change in ({}, captures | {key: {"path": "../screen", "sha256": "0" * 64}},
                           captures | {key: captures[key] | {"sha256": "0" * 64}}):
                with self.subTest(row=row, captures=change):
                    self.put(role, original | {"captures": change})
                    self.assert_open(self.report(1), row, f"{row} origin")
            self.put(role, original)

    def test_rehashed_live_audit_must_name_the_decision_and_preserved_source(self):
        decision, audit = self.get("decision"), self.get("review-audit")
        other = "raw:sha256:" + "b" * 64
        for decision_change, audit_change in (
            ({}, {"review_decision_id": "rd:01ARZ3NDEKTSV4RRFFQ69G5FAW"}),
            ({}, {"disclosure_id": other}), ({"disclosure_id": other}, {"disclosure_id": other}),
            ({}, {"outcome": "rejected"}), ({}, {"review_decision_id": None}), ({}, {"disclosure_id": None}),
        ):
            with self.subTest(decision=decision_change, audit=audit_change):
                self.put("review-audit", audit | audit_change)
                self.put("decision", decision | decision_change | {"audit_log_sha256": self.digest("review-audit")})
                report = self.report(1)
                for row in ("P04", "P06", "P08"):
                    self.assert_open(report, row, "audit does not match")
        for outcome in ("hold", "rejected"):
            self.put("review-audit", audit | {"outcome": outcome})
            self.put("decision", decision | {"outcome": outcome, "audit_log_sha256": self.digest("review-audit")})
            self.assertEqual(self.report(1)["rows"]["P06"]["status"], "closed")

    def test_p04_rejects_reused_mislabeled_and_unapproved_assertions(self):
        trace = self.get("P04.json")
        claim = trace["label_kinds"]["한도"]
        first = trace["label_kinds"][KINDS[0]]
        self.put("P04.json", trace | {"label_kinds": dict.fromkeys(KINDS, first)})
        self.assert_open(self.report(1), "P04", "assertion already counted")
        self.put("P04.json", trace)
        decision, audit = self.get("decision"), self.get("review-audit")
        approvals = audit["approved_assertions"]
        key = claim["assertion_id"]
        for change in ({"label_kind": "갱신"}, {"clause_ref": trace["label_kinds"]["갱신"]["clause_ref"]},
                       {"origin": "fixture"}):
            self.put("review-audit", audit | {"approved_assertions": approvals | {key: approvals[key] | change}})
            self.put("decision", decision | {"audit_log_sha256": self.digest("review-audit")})
            self.assert_open(self.report(1), "P04", "review did not approve")
        self.put("review-audit", audit)
        self.put("decision", decision | {"approved_assertion_ids": [key]})
        self.assert_open(self.report(1), "P04", "disagree on approved assertions")
        # Both decision records agree, but neither approved the counted ID.
        remaining = {k: v for k, v in approvals.items() if k != key}
        self.put("review-audit", audit | {"approved_assertions": remaining})
        self.put("decision", decision | {"approved_assertion_ids": list(remaining),
                                         "audit_log_sha256": self.digest("review-audit")})
        self.assert_open(self.report(1), "P04", "review did not approve")

    def test_p04_basis_must_resolve_the_approved_clause_in_the_same_original(self):
        trace = self.get("P04.json")
        claim = trace["label_kinds"]["한도"]
        claim["basis"] = "basis"
        self.put("P04.json", trace)
        self.manifest["rows"]["P04"]["evidence"].append("basis")
        basis = self.get("disclosure")
        self.put("basis", basis)
        self.report(0)
        for change in ({"kind": "historical_fixture"}, {"is_service_evidence": False},
                       {"clauses": {}}, {"clauses": {claim["clause_ref"]: "raw:sha256:" + "b" * 64}}):
            self.put("basis", basis | change)
            self.assert_open(self.report(1), "P04", "P04 origin")

    def test_p04_c0_needs_current_accepted_realizes_for_the_exact_clause_segment(self):
        basis = self.get("disclosure")
        link = basis["realizes"][SEGMENT]
        edition = basis["terms_editions"][EDITION]
        other_edition = "ted:01ARZ3NDEKTSV4RRFFQ69G5FAW"
        self.report(0)

        # Reviewer probe: with audit unchanged, fixture-derived realizes link cannot close P04.
        for realizes in (
            None, {}, {SEGMENT + "-other": link},
            {SEGMENT: link | {"current": False}},
            {SEGMENT: link | {"review_status": "hold"}},
            {SEGMENT: link | {"origin": "fixture"}},
            {SEGMENT: link | {"decision": {"by": "fixture_assumption"}}},
            {SEGMENT: link | {"origin": "fixture", "decision": {"by": "fixture_assumption"}}},
            {SEGMENT: link | {"decision": {"by": "fingerprint_match"}}},
            {SEGMENT: link | {"decision": {"by": "hash_match"}}},
            {SEGMENT: link | {"decision": {"by": "review_decision", "ref": "rd:" + "9" * 26}}},
            {SEGMENT: link | {"decision": {"by": "review_decision", "ref": None}}},
            {SEGMENT: {k: v for k, v in link.items() if k != "origin"}},
            {SEGMENT: {k: v for k, v in link.items() if k != "decision"}},
            {SEGMENT: {k: v for k, v in link.items() if k != "terms_edition_id"}},
            {SEGMENT: link | {"terms_edition_id": other_edition}},
            {SEGMENT: link | {"assertion_id": "a:" + "9" * 26}},
            {SEGMENT: link | {"review_decision_id": "rd:" + "9" * 26}},
        ):
            with self.subTest(realizes=realizes):
                modified = basis | {"realizes": realizes}
                if realizes is None:
                    del modified["realizes"]
                self.put("disclosure", modified)
                report = self.report(1)
                self.assert_open(report, "P04", "C0 basis needs a current accepted realizes link to a confirmed terms edition")
                self.assertEqual(report["rows_counts"]["open"], 1)
        for flag in ({"is_service_evidence": False}, {"fixture_only": True}):
            with self.subTest(link_flag=flag):
                self.put("disclosure", basis | {"realizes": {SEGMENT: link | flag}})
                self.assert_open(self.report(1), "P04", "historical or non-service evidence")
        self.put("disclosure", basis)

        # Target must resolve to a confirmed non-fixture TermsEdition in basis.
        for editions in (
            None, {}, {other_edition: edition | {"id": other_edition}},
            {EDITION: edition | {"id": other_edition}},
            {EDITION: edition | {"edition_status": "identity_unconfirmed"}},
            {EDITION: {k: v for k, v in edition.items() if k != "edition_status"}},
            {EDITION: edition | {"accepted_realizes": []}},
            {EDITION: edition | {"accepted_realizes": ["a:" + "9" * 26]}},
            {EDITION: edition | {"origin": "fixture"}},
            {EDITION: edition | {"missing_parts": ["annex-1"]}},
            {EDITION: edition | {"unreviewed_mismatches": ["fp-diff"]}},
            {EDITION: edition | {"review_decision_id": "rd:" + "9" * 26}},
            {EDITION: edition | {"decision": {"by": "fixture_assumption"}}},
        ):
            with self.subTest(terms_editions=editions):
                modified = basis | {"terms_editions": editions}
                if editions is None:
                    del modified["terms_editions"]
                self.put("disclosure", modified)
                report = self.report(1)
                self.assert_open(report, "P04", "C0 basis needs a current accepted realizes link to a confirmed terms edition")
                self.assertEqual(report["rows_counts"]["open"], 1)
        for flag in ({"is_service_evidence": False}, {"fixture_only": True}):
            with self.subTest(edition_flag=flag):
                self.put("disclosure", basis | {"terms_editions": {EDITION: edition | flag}})
                self.assert_open(self.report(1), "P04", "historical or non-service evidence")
        self.put("disclosure", basis)

        # Any syntactically valid TermsEditionId in audit + link + binding still fails if unconfirmed / absent.
        audit, decision = self.get("review-audit"), self.get("decision")
        approvals = audit["approved_assertions"]
        self.put("disclosure", basis | {"realizes": {SEGMENT: link | {"terms_edition_id": other_edition}}})
        self.put("review-audit", audit | {"approved_assertions": approvals | {REALIZES: approvals[REALIZES] | {"object": other_edition}}})
        self.put("decision", decision | {"audit_log_sha256": self.digest("review-audit")})
        self.replace_log("P04", self.bound_log("P04", self.bindings["P04"] | {"terms_edition_ids": [other_edition]}))
        self.assert_open(self.report(1), "P04", "C0 basis needs a current accepted realizes link to a confirmed terms edition")
        self.put("disclosure", basis)
        self.replace_log("P04", self.bound_log("P04", self.bindings["P04"]))

        # A realizes assertion cannot be overloaded to also count as a label kind.
        trace = self.get("P04.json")
        overloaded = trace["label_kinds"]["한도"] | {"assertion_id": REALIZES}
        self.put("P04.json", trace | {"label_kinds": trace["label_kinds"] | {"한도": overloaded}})
        overloaded_entry = approvals[REALIZES] | {"label_kind": "한도", "clause_ref": overloaded["clause_ref"],
                                                  "criticality": "c0"}
        self.put("review-audit", audit | {"approved_assertions": approvals | {REALIZES: overloaded_entry}})
        self.put("decision", decision | {"audit_log_sha256": self.digest("review-audit")})
        self.assert_open(self.report(1), "P04", "realizes assertion cannot be counted as a label kind")

        self.put("P04.json", trace)
        for change in ({"predicate": "segment_of"}, {"subject": SEGMENT + "-other"}, {"object": SOURCE},
                       {"object": None}, {"origin": "fixture"}, {"edition_status": "identity_unconfirmed"},
                       {"edition_status": None}, {"decision": {"by": "fixture_assumption"}},
                       {"review_status": "hold"}):
            with self.subTest(audit=change):
                modified = approvals | {REALIZES: approvals[REALIZES] | change}
                self.put("review-audit", audit | {"approved_assertions": modified})
                self.put("decision", decision | {"audit_log_sha256": self.digest("review-audit")})
                self.assert_open(self.report(1), "P04", "C0 basis needs a current accepted realizes link to a confirmed terms edition")

    def test_d02_and_approved_dictionary_are_observed(self):
        for role, change, rows in (
            ("decision", {"kind": "historical_fixture"}, ("P04", "P06", "P08")),
            ("release", {"kind": "golden"}, ("P08",)),
            ("d02", {"gate": "D-17"}, ("P04", "P06", "P08")),
            ("d02", {"fulfilled": False}, ("P04", "P06", "P08")),
            ("disclosure", {"kind": "historical_fixture"}, ("P04", "P06", "P08")),
            ("label_dictionary", {"approved": False}, ("P04",)),
            ("label_dictionary", {"label_kinds": KINDS[1:]}, ("P04",)),
        ):
            original = self.get(role)
            self.put(role, original | change)
            report = self.report(1)
            for row in rows:
                self.assert_open(report, row, f"{row} origin")
            self.put(role, original)

    def test_empty_escaping_absolute_and_directory_artifacts(self):
        (self.evidence / "empty.log").write_text(" \n")
        (self.root / "outside.log").write_text("outside")
        (self.evidence / "escape.log").symlink_to(self.root / "outside.log")
        for reference in ("empty.log", "../outside.log", str(self.root / "outside.log"), "escape.log", "."):
            with self.subTest(reference=reference):
                self.manifest["rows"]["P01"]["evidence"] = [reference]
                self.assertEqual("open", self.report(1)["rows"]["P01"]["status"])

    def test_every_referenced_evidence_and_log_requires_a_provenance_record(self):
        self.report(0)
        saved = copy.deepcopy(self.manifest["evidence_records"])
        for path, reason in (("P01.txt", "missing provenance record for evidence: P01.txt"),
                             ("P01.log", "missing provenance record for acceptance log")):
            with self.subTest(path=path):
                self.manifest["evidence_records"].pop(self.record_id(path))
                report = self.raw_report(1)
                self.assert_open(json.loads(report.stdout), "P01", reason)
                self.manifest["evidence_records"] = copy.deepcopy(saved)

    def test_evidence_record_rejects_test_fixture_and_invalid_release(self):
        self.report(0)
        evidence_id = self.record_id("P01.txt")
        record = self.manifest["evidence_records"][evidence_id]
        saved = dict(record)
        for change, reason in (
            ({"environment": "test"}, "environment=test"),
            ({"origin": "fixture"}, "origin=fixture"),
            ({"release_id": "rel:case-r26"}, "release_id=rel:case-r26 is test or invalid"),
            ({"release_id": "rel:not-a-release"}, "is test or invalid"),
        ):
            with self.subTest(change=change):
                record.update(change)
                report = self.report(1)
                self.assert_open(report, "P01", reason)
                self.assertEqual("closed", report["rows"]["P02"]["status"])
                record.clear()
                record.update(saved)
        record["environment"] = "production"
        self.report(0)

    def test_evidence_record_rejects_off_listing_raw_asset_and_unlinked_producer(self):
        self.report(0)
        evidence_id = self.record_id("P01.txt")
        record = self.manifest["evidence_records"][evidence_id]
        saved = dict(record)
        for change, reason in (
            ({"raw_asset_sha256": "0" * 64}, "absent from the pinned R2 listing"),
            ({"raw_asset_sha256": "A" * 64}, "must be 64 lowercase hex"),
            ({"producing_task": "T-AA-02"}, "not linked to any item"),
        ):
            with self.subTest(change=change):
                record.update(change)
                report = self.report(1)
                self.assert_open(report, "P01", reason)
                record.clear()
                record.update(saved)

    def test_evidence_path_under_a_task_directory_must_match_its_producer(self):
        (self.evidence / "T-AA-02/misplaced.txt").write_text("synthetic\n")
        self.manifest["rows"]["P01"]["evidence"].append("T-AA-02/misplaced.txt")
        report = self.report(1)
        self.assert_open(report, "P01", "does not own evidence path T-AA-02/misplaced.txt")

    def test_evidence_record_ids_must_be_declared_by_the_row(self):
        self.report(0)
        evidence_id = self.record_id("P01.txt")
        record = self.manifest["evidence_records"].pop(evidence_id)
        self.manifest["evidence_records"]["E-P02-99"] = record
        report = self.raw_report(1)
        self.assert_open(json.loads(report.stdout), "P01", "E-P02-99: evidence ID is not declared for P01")

        for path in ("P01.txt", "P01.log"):
            self.manifest["evidence_records"].pop(self.record_id(path))
        report = self.raw_report(1)
        self.assert_open(json.loads(report.stdout), "P01",
                         "missing evidence record for declared evidence ID E-P01")

    def test_acceptance_log_record_must_have_the_acceptance_log_kind(self):
        self.report(0)
        record = self.manifest["evidence_records"][self.record_id("P01.log")]
        record["kind"] = "coverage_report"
        self.assert_open(self.report(1), "P01",
                         "acceptance log provenance kind is not acceptance_log")

    def test_malformed_provenance_records_are_input_errors(self):
        self.report(0)
        baseline = copy.deepcopy(self.manifest["evidence_records"])
        evidence_id = self.record_id("P01.txt")
        cases = []
        for change in ({"kind": "invented_kind"}, {"producing_task": "T-AA-99"},
                       {"release_id": 3}, {"path": ""}, {"environment": None}):
            records = copy.deepcopy(baseline)
            records[evidence_id].update(change)
            cases.append(records)
        missing = copy.deepcopy(baseline)
        del missing[evidence_id]["origin"]
        cases.append(missing)
        duplicate = copy.deepcopy(baseline)
        duplicate["E-P01-99"] = dict(duplicate[evidence_id])
        cases.append(duplicate)
        bad_id = copy.deepcopy(baseline)
        bad_id["not-an-id"] = bad_id.pop(evidence_id)
        cases.append(bad_id)
        for records in cases:
            with self.subTest(records=records):
                self.manifest["evidence_records"] = records
                self.raw_report(2)
        self.manifest["evidence_records"] = baseline
        self.manifest["evidence_records"] = []
        self.raw_report(2)

    def test_purpose_table_requires_evidence_ids_in_each_row_namespace(self):
        self.report(0)
        self.table = "| # | 구현 작업 |\n|---|---|\n" + "".join(
            f"| P{i:02} | T-AA-{i:02} |\n" for i in range(1, 21))
        self.raw_report(2)

        self.table = "| # | 구현 작업 | 증거 ID |\n|---|---|---|\n" + "".join(
            f"| P{i:02} | T-AA-{i:02} | {'E-P01' if i == 2 else f'E-P{i:02}'} |\n"
            for i in range(1, 21))
        self.raw_report(2)

        self.table = "| # | 구현 작업 | 증거 ID |\n|---|---|---|\n" + "".join(
            f"| P{i:02} | T-AA-{i:02} | {'NOT-AN-ID' if i == 2 else f'E-P{i:02}'} |\n"
            for i in range(1, 21))
        self.raw_report(2)

        self.table = "| # | 구현 작업 | 증거 ID |\n|---|---|---|\n" + "".join(
            f"| P{i:02} | T-AA-{i:02} | {'E-P03' if i == 2 else f'E-P{i:02}'} |\n"
            for i in range(1, 21))
        self.raw_report(2)

    def test_feature_evidence_uses_its_own_namespace_and_shared_ids_are_allowed(self):
        self.report(0)
        self.assertTrue(any(key.startswith(C.SHARED_EVIDENCE_ID)
                            for key in self.manifest["evidence_records"]))
        for path in ("feature.txt", "feature.log"):
            evidence_id = self.record_id(path)
            record = self.manifest["evidence_records"].pop(evidence_id)
            self.manifest["evidence_records"][f"E-P01-{len(self.manifest['evidence_records']) + 90}"] = record
        report = self.raw_report(1)
        self.assert_open(json.loads(report.stdout), "feature",
                         "feature evidence ID must start with E-F-")

    def test_invalid_inputs_exit_2_without_success_counts(self):
        original = copy.deepcopy(self.manifest)
        variants = [[], {}, dict(original, version=True), dict(original, task_states=[]),
                    dict(original, rows={"P21": {}}), dict(original, features={"unknown": {}}),
                    dict(original, task_states={"T-AA-99": "done"}),
                    dict(original, rows={"P01": None}), dict(original, typo={})]
        for value in variants:
            with self.subTest(value=str(value)[:60]):
                self.manifest = value
                self.write()
                result = self.cli()
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertEqual("", result.stdout)
        for content in ("not JSON", '{"version": 1, "version": 1}'):
            (self.evidence / "readiness.json").write_text(content)
            self.assertEqual(2, self.cli().returncode)

    def test_invalid_denominators_never_pass(self):
        original = self.table
        for table in ("", original.replace("P20", "P19"), original.replace("P20", "P21"),
                      original.replace("T-AA-19", "T-AA-99"), original.replace("구현 작업", "wrong")):
            self.table = table
            self.write()
            self.assertEqual(2, self.cli().returncode)
        self.table = original
        self.data["feature_registry"] = []
        self.write()
        self.assertEqual(2, self.cli().returncode)

    def test_empty_ledger_is_incomplete_and_missing_ledger_is_an_input_error(self):
        self.ledger["tasks"].clear()
        report = self.report(1)
        self.assertEqual(20, report["rows_counts"]["open"])
        self.assertEqual(1, report["features_counts"]["open"])
        self.tasks_state.unlink()
        result = self.cli()
        self.assertEqual(2, result.returncode)
        self.assertIn("tasks_state.json", result.stderr)
        self.assertEqual("", result.stdout)

    def test_invalid_ledger_never_returns_passing_counts(self):
        record = self.ledger["tasks"]["T-AA-01"]
        variants = (
            (["tasks"], "requires version and tasks"),
            (dict(self.ledger, version=True), "version must be 1"),
            (dict(self.ledger, tasks=[]), "must map task IDs"),
            (dict(self.ledger, tasks={"T-AA-99": record}), "unknown task T-AA-99"),
            (dict(self.ledger, tasks={"T-AA-01": {}}), "expected state, merge_sha and evidence_path"),
        )
        cases = [(json.dumps(value), reason) for value, reason in variants]
        for field, value in (("state", True), ("evidence_path", []), ("merge_sha", "abc"),
                             ("merge_sha", "0" * 40), ("merge_sha", 123), ("merge_sha", "Z" * 40)):
            ledger = dict(self.ledger, tasks={"T-AA-01": dict(record, **{field: value})})
            reason = "expected a full merge commit SHA" if field == "merge_sha" else f"{field} must be"
            cases.append((json.dumps(ledger), reason))
        cases += [('not JSON', 'Expecting value'),
                  ('{"version":1,"tasks":{"T-AA-01":{},"T-AA-01":{}}}', 'duplicate JSON key: T-AA-01')]
        for content, reason in cases:
            with self.subTest(reason=reason, content=content[:85]):
                self.tasks_state.write_text(content)
                result = self.cli()
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertEqual("", result.stdout)

    def test_live_contract_empty_evidence_and_default_purpose(self):
        empty = self.root / "empty"
        for explicit in (False, True):
            args = [sys.executable, "-I", str(SCRIPT), "--registry", str(C.BUNDLE / "tasks.json"),
                    "--evidence", str(empty), "--json"]
            if explicit:
                args += ["--purpose", str(C.PURPOSE)]
            result = subprocess.run(args, cwd=self.root, capture_output=True, text=True)
            self.assertEqual(1, result.returncode, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual({"open": 20, "closed": 0, "excluded": 0}, report["rows_counts"])
            for row, owners in {
                "P02": ("T-DT-04", "T-AP-04"),
                "P03": ("T-WB-01",),
                "P08": ("T-MB-04",),
                "P16": ("T-MB-04",),
                "P20": ("T-PS-03", "T-PS-04", "T-OP-05"),
            }.items():
                for owner in owners:
                    with self.subTest(row=row, owner=owner):
                        self.assert_open(report, row, f"{owner}: not post_merge")
            live = json.loads((C.BUNDLE / "tasks.json").read_text())
            self.assertEqual(len(live["feature_registry"]), report["features_counts"]["open"])


class RepositoryScaffoldTests(unittest.TestCase):
    def test_audited_invariants_link_to_their_enforcement_tasks(self):
        _, tasks = C.read_tasks(C.BUNDLE / "tasks.json")
        rows = C.read_invariants(C.INVARIANT_TABLE, tasks)
        blueprint = (ROOT / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
        self.assertCountEqual(rows, re.findall(r"^\| (I\d+) \|", blueprint, re.MULTILINE))
        self.assertEqual({
            "evidence-chain-contract": "T-AP-02", "screen-evidence-chain": "T-MB-02",
        }, rows["I6"]["test_owners"])
        self.assertEqual({"T-CT-06", "T-AP-07", "T-AP-09"}, set(rows["I10"]["tasks"]))
        self.assertEqual({"T-CT-06", "T-OP-07"}, set(rows["I15"]["tasks"]))
        self.assertEqual("T-OP-05", rows["I16"]["test_owners"]["rollback-manifest-swap"])
        rollback = "tools/drills/rollback.sh"
        owner = tasks["T-OP-05"]
        self.assertIn(rollback, owner["allowed_paths"])
        self.assertIn(rollback, owner["conflict_paths"])
        self.assertIn(f"path:{rollback}", owner["produces"])
        self.assertIn(f"bash {rollback}", owner["tests"])
        self.assertIn("invariant-tests-all-verified", tasks["T-OP-08"]["required_test_ids"])

    def test_repository_scaffold_exists_and_starts_incomplete(self):
        evidence = ROOT / "docs/release-readiness/evidence"
        self.assertTrue((evidence / "README.md").is_file())
        self.assertEqual(
            {"version": 1, "task_states": {}, "rows": {}, "features": {}},
            json.loads((evidence / "readiness.json").read_text(encoding="utf-8")),
        )
        # Exercise the real files: missing input also returns open counts, so
        # counts alone cannot catch accidental removal of the scaffold.
        for explicit in (False, True):
            with self.subTest(explicit_purpose=explicit):
                args = [sys.executable, "-I", str(SCRIPT), "--registry",
                        str(C.BUNDLE / "tasks.json"), "--evidence", str(evidence)]
                if explicit:
                    args += ["--purpose", str(C.PURPOSE), "--json"]
                result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                if explicit:
                    report = json.loads(result.stdout)
                    self.assertEqual({"open": 20, "closed": 0, "excluded": 0},
                                     report["rows_counts"])
                    self.assertEqual({"open": 64, "closed": 0, "excluded": 0},
                                     report["features_counts"])
                    self.assertEqual({"open": 18, "closed": 0, "excluded": 0},
                                     report["invariants_counts"])
                    self.assertEqual(C.ROW_IDS, set(report["rows"]))
                else:
                    self.assertIn("purpose-rows-all-closed: open=20, closed=0, excluded=0",
                                  result.stdout)
                    self.assertIn("release-readiness-rejects-incomplete: open=64, closed=0, excluded=0",
                                  result.stdout)


if __name__ == "__main__":
    unittest.main()
