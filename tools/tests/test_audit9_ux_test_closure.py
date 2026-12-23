"""Audit 9: T-UX-01 must not close by recording thresholds without meeting them.

Baseline finding: T-UX-01 required the acceptance numbers to be recorded before
the study, and the PREREG plus 12-or-more fresh-participant confirmation round
from DEC-D-16 sections 2-5 were not carried into the task contract. Merging the
task could therefore close 09 P18/P19 whatever the study results were, and
T-OP-06's "unresolved is recorded as unresolved" pattern treated a note as done.

These tests pin the repaired contract and exercise the result validator with
mutations. They do not run a user study or supply P18/P19 completion evidence.
"""
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))
import check_ux_test_result as U  # noqa: E402
import ux_result  # noqa: E402

BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
TASKS = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
TASK = {task["id"]: task for task in TASKS["tasks"]}
RECORD = ROOT / "docs/decisions/audit9-t-ux-01-closure-without-pass.md"
SPEC = BUNDLE / "03_작업명세.md"


def reading(*names):
    return "\n".join((BUNDLE / name).read_text(encoding="utf-8") for name in names)


class ContractCarriesDecD16(unittest.TestCase):
    def test_t_ux_01_requires_the_confirmation_round_not_just_recorded_numbers(self):
        ux = TASK["T-UX-01"]
        criteria = " ".join(ux["done_criteria"])
        for phrase in ("소유자 확인", "12명 이상", "80%", "90%", "동일 오해 3명 이상",
                       "1회차", "k/n", "확인 회차", "기록만", "닫지 않는다", "PREREG"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, criteria)
        self.assertIn("수락 수치가 시험 전에 고정되어 있다", ux["done_criteria"])
        u7 = next(item for item in ux["done_criteria"] if "U7" in item)
        self.assertIn("확인 회차의 U7 결과가 DEC-D-16 수락 수치로 판정된다", u7)
        self.assertLessEqual(
            {"ux-prereg-frozen", "ux-confirmation-round-passed",
             "ux-u7-explanation-vs-source"},
            set(ux["required_test_ids"]))
        self.assertTrue(any("check_ux_test_result.py --result" in test for test in ux["tests"]))
        self.assertIn("docs/decisions/**", ux["forbidden_paths"])

    def test_t_op_08_gates_p18_p19_on_a_passing_result_record(self):
        judge = TASK["T-OP-08"]
        criteria = " ".join(judge["done_criteria"])
        for phrase in ("P18", "P19", "ux_confirmation", "DEC-D-16", "기록만"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, criteria)
        self.assertTrue(any("ux_confirmation" in test for test in judge["tests"]))

    def test_t_op_06_cannot_use_an_unresolved_note_as_completion(self):
        criteria = " ".join(TASK["T-OP-06"]["done_criteria"])
        self.assertIn("미해결로 기록한", criteria)
        self.assertIn("완료 근거가 아니다", criteria)

    def test_purpose_rows_require_confirmation_results_to_close(self):
        rows = {line.split("|")[1].strip(): line
                for line in reading("09_제품목적_대응표.md").splitlines()
                if line.startswith("| P18 |") or line.startswith("| P19 |")}
        for row, line in rows.items():
            with self.subTest(row=row):
                for phrase in ("확인 회차", "12명 이상", "k/n", "기록만"):
                    self.assertIn(phrase, line)
        self.assertIn("사용자 이해 시험(T-UX-01)", rows["P18"])
        self.assertIn("설명과 원문 대조", rows["P18"])

    def test_contract_checker_and_selftest_pass_on_the_live_contract(self):
        findings = U.check(
            TASKS,
            reading("09_제품목적_대응표.md"),
            (ROOT / "docs/decisions/DEC-D-16.md").read_text(encoding="utf-8"),
            (ROOT / "tools/release_readiness/check.py").read_text(encoding="utf-8"),
        )
        self.assertEqual([], findings)
        self.assertEqual(0, U.selftest())

    def test_decision_record_states_the_repair(self):
        record = RECORD.read_text(encoding="utf-8")
        for phrase in ("확인 회차", "완료가 아니", "ux_confirmation",
                       "P18", "P19", "T-OP-06", "reversible"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, record)


class ConfirmationResultValidator(unittest.TestCase):
    def setUp(self):
        handle = tempfile.TemporaryDirectory()
        self.addCleanup(handle.cleanup)
        self.root = Path(handle.name)
        (self.root / "PREREG.md").write_text(
            "DEC-D-16 PREREG. 소유자 확인. 80% 90% 12 U7.\n", encoding="utf-8")
        self.data = self.valid()

    def valid(self):
        return {
            "schema": "onjeon.ux-confirmation.v1",
            "prereg": {
                "path": "PREREG.md",
                "sha256": hashlib.sha256((self.root / "PREREG.md").read_bytes()).hexdigest(),
                "owner_confirmed": True,
                "committed_before_first_session": True,
                "frozen_at": "2026-11-30T09:00:00+09:00",
                "thresholds": {"U1": 0.8, "U2": 0.8, "U3": 0.8, "U4": 0.9,
                               "U5": 0.8, "U6": 0.9, "U7": 0.9},
                "confirmation_participants_min": 12,
                "same_misunderstanding_fail_at": 3,
            },
            "round": {
                "kind": "confirmation", "fresh_participants": 12,
                "round_1_included": False, "participants_non_experts": True,
                "virtual_contract_only": True, "personal_data_used": False,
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

    def validate(self, data):
        return ux_result.validate(copy.deepcopy(data), self.root)

    def assert_invalid(self, data, phrase):
        with self.assertRaises(ValueError) as context:
            self.validate(data)
        self.assertIn(phrase, str(context.exception))

    def test_a_passing_confirmation_round_is_accepted(self):
        self.validate(self.data)

    def test_recording_thresholds_without_a_passing_round_is_rejected(self):
        for task in ("U1", "U2", "U3", "U5"):
            with self.subTest(task=task):
                data = copy.deepcopy(self.data)
                data["tasks"][task]["k"] = 9
                self.assert_invalid(data, "below the DEC-D-16 8/10 threshold")
        for task in ("U4", "U6", "U7"):
            with self.subTest(task=task):
                data = copy.deepcopy(self.data)
                data["tasks"][task]["k"] = 10
                self.assert_invalid(data, "below the DEC-D-16 9/10 threshold")

    def test_round_one_discovery_results_cannot_decide(self):
        data = copy.deepcopy(self.data)
        data["round"]["kind"] = "discovery"
        self.assert_invalid(data, "confirmation round, not round 1")
        data = copy.deepcopy(self.data)
        data["round"]["round_1_included"] = True
        self.assert_invalid(data, "fresh participants, not round 1")

    def test_sample_and_participant_limits_are_enforced(self):
        data = copy.deepcopy(self.data)
        data["round"]["fresh_participants"] = 11
        for item in data["tasks"].values():
            item["n"] = 11
        self.assert_invalid(data, "at least 12 fresh participants")
        for field in ("participants_non_experts", "virtual_contract_only"):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data["round"][field] = False
                self.assert_invalid(data, f"round.{field} must be true")
        for field in ("personal_data_used", "health_or_family_data_used"):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data["round"][field] = True
                self.assert_invalid(data, f"round.{field} must be false")

    def test_repeated_misunderstanding_and_threshold_mismatch_fail(self):
        data = copy.deepcopy(self.data)
        data["tasks"]["U7"]["same_misunderstanding_max"] = 3
        self.assert_invalid(data, "repeated the same misunderstanding")
        data = copy.deepcopy(self.data)
        data["prereg"]["thresholds"]["U7"] = 0.8
        self.assert_invalid(data, "thresholds must match DEC-D-16")

    def test_prereg_must_be_frozen_owned_and_hash_matched(self):
        data = copy.deepcopy(self.data)
        data["prereg"]["sha256"] = "0" * 64
        self.assert_invalid(data, "prereg sha256 does not match")
        data = copy.deepcopy(self.data)
        data["prereg"]["owner_confirmed"] = False
        self.assert_invalid(data, "owner's confirmation or override")
        data = copy.deepcopy(self.data)
        data["round"]["started_at"] = "2026-11-29T09:00:00+09:00"
        self.assert_invalid(data, "frozen before the first session")
        data = copy.deepcopy(self.data)
        data["prereg"]["committed_before_first_session"] = False
        self.assert_invalid(data, "committed before the first session")

    def test_u7_explanation_versus_source_and_reporting_are_required(self):
        data = copy.deepcopy(self.data)
        data["tasks"]["U7"]["kind"] = "reach_source"
        self.assert_invalid(data, "explanation-versus-source")
        for field in ("k_of_n", "small_sample_limits_stated"):
            with self.subTest(field=field):
                data = copy.deepcopy(self.data)
                data["reporting"][field] = False
                self.assert_invalid(data, f"reporting.{field} must be true")
        data = copy.deepcopy(self.data)
        data["reporting"]["claims_before_confirmation"] = True
        self.assert_invalid(data, "must not claim understanding")
        data = copy.deepcopy(self.data)
        data["failed_tasks_retested"] = False
        self.assert_invalid(data, "retested with new participants")


if __name__ == "__main__":
    unittest.main()
