#!/usr/bin/env python3
"""Guard that T-UX-01 cannot close on recorded thresholds alone.

Audit 9 finding: T-UX-01 required the acceptance numbers to be recorded before
the study, not met. The PREREG and the 12-or-more fresh-participant confirmation
round from DEC-D-16 were not carried into the task contract, so merging the task
could close 09 P18/P19 whatever the study results were.

This checker enforces:

  UX-TASK-CRITERIA  T-UX-01's completion criteria carry DEC-D-16 sections 2-5:
                    frozen PREREG with owner confirmation, round 1 for discovery
                    only, a separate confirmation round of 12+ fresh non-expert
                    participants on virtual contracts, per-task 80%/90% pass
                    numbers, the three-person repeated-misunderstanding failure,
                    k/n reporting, and "recording the numbers is not completion"
  UX-TASK-TESTS     T-UX-01 registers the PREREG, confirmation-round and U7 test
                    IDs and runs this checker against the result record
  UX-ROW-GATE       T-OP-08's closure criteria and the 09 P18/P19 rows require a
                    passing ux_confirmation result, not just recorded numbers
  UX-CLOSURE        T-OP-06 cannot turn an unresolved note into completion evidence
  UX-CANON          DEC-D-16 still states the thresholds, sample and freeze rules
  UX-JUDGE          the release-readiness judge reads ux_confirmation for P18/P19

  --result PATH     validate one confirmation-round result against DEC-D-16
  --selftest        plant one violation per rule

Static checks prove the contract requires a passing study. They do not run one,
create participants, or supply completion evidence.
Usage:
  python3 -I tools/ci/check_ux_test_result.py [--contract] [--root DIR]
  python3 -I tools/ci/check_ux_test_result.py --result PATH
  python3 -I tools/ci/check_ux_test_result.py --selftest
Exit: 0 clean/pass, 1 findings/failing result, 2 usage or unreadable input.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_common as C  # noqa: E402
import ux_result  # noqa: E402

DEFAULT_TASKS = "docs/blueprint/proposals/설계검토_결과/tasks.json"
DEFAULT_PURPOSE = "docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md"
DEFAULT_DEC = "docs/decisions/DEC-D-16.md"
DEFAULT_JUDGE = "tools/release_readiness/check.py"
TASK = "T-UX-01"
JUDGE = "T-OP-08"
SECURITY = "T-OP-06"
TEST_IDS = ("ux-prereg-frozen", "ux-confirmation-round-passed",
            "ux-u7-explanation-vs-source")
TASK_CRITERIA = (
    "수락 수치가 시험 전에 고정되어 있다",
    "소유자 확인",
    "12명 이상",
    "80%",
    "90%",
    "동일 오해 3명 이상",
    "1회차",
    "k/n",
    "확인 회차",
    "기록만",
    "닫지 않는다",
    "U7",
    "09 P18",
    "고령 참가자",
    "PREREG",
)
TASK_COMMANDS = (
    "tools/ci/check_ux_test_result.py --contract",
    "tools/ci/check_ux_test_result.py --result "
    "docs/release-readiness/evidence/T-UX-01/confirmation-round.json",
)
ROW_PHRASES = ("확인 회차", "12명 이상", "k/n", "기록만")
JUDGE_PHRASES = ("ux_confirmation", "P18", "P19", "DEC-D-16")
DEC_PHRASES = (
    "Round 1 is 8–12 participants and is for finding problems only",
    "confirmation round of 12 or more fresh participants",
    "U1, U2, U3 and U5 need 80% or more (10 of 12)",
    "U4, U6 and U7 need 90% or more (11 of 12)",
    "Any task fails if 3 or more participants repeat the same misunderstanding",
    "Before the first session, commit docs/ux-tests/PREREG.md",
)
CLOSURE_PHRASES = ("미해결로 기록한", "완료 근거가 아니다")


def _finding(rule, path, message):
    return C.Finding(rule, path, 0, message)


def _text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return value.get("text", "")
    return ""


def _row(purpose_text, row_id):
    for line in purpose_text.splitlines():
        if line.startswith(f"| {row_id} |"):
            return line
    return ""


def check(registry, purpose_text, dec_text, judge_text, tasks_rel="tasks.json"):
    tasks = {task["id"]: task for task in registry.get("tasks", [])}
    out = []

    task = tasks.get(TASK)
    if not task:
        out.append(_finding("UX-TASK-CRITERIA", tasks_rel, f"{TASK} is missing"))
    else:
        criteria = " ".join(_text(item) for item in task.get("done_criteria", []))
        for phrase in TASK_CRITERIA:
            if phrase not in criteria:
                out.append(_finding(
                    "UX-TASK-CRITERIA", tasks_rel,
                    f"{TASK} completion criteria do not carry {phrase!r} from DEC-D-16"))
        registered = set(task.get("required_test_ids", []))
        for test_id in TEST_IDS:
            if test_id not in registered:
                out.append(_finding(
                    "UX-TASK-TESTS", tasks_rel,
                    f"{TASK}: required_test_ids is missing {test_id!r}"))
        tests = " ".join(task.get("tests", []))
        for command in TASK_COMMANDS:
            if command not in tests:
                out.append(_finding(
                    "UX-TASK-TESTS", tasks_rel,
                    f"{TASK} does not run {command!r}"))
        for test_id in TEST_IDS:
            if f"시험 {test_id}" not in tests:
                out.append(_finding(
                    "UX-TASK-TESTS", tasks_rel,
                    f"{TASK} has no executable record for {test_id!r}"))

    judge = tasks.get(JUDGE)
    if not judge:
        out.append(_finding("UX-ROW-GATE", tasks_rel, f"{JUDGE} is missing"))
    else:
        criteria = " ".join(_text(item) for item in judge.get("done_criteria", []))
        for phrase in JUDGE_PHRASES:
            if phrase not in criteria:
                out.append(_finding(
                    "UX-ROW-GATE", tasks_rel,
                    f"{JUDGE} completion criteria do not require {phrase!r}"))
        tests = " ".join(judge.get("tests", []))
        if "ux_confirmation" not in tests:
            out.append(_finding(
                "UX-ROW-GATE", tasks_rel,
                f"{JUDGE} has no acceptance test that checks ux_confirmation"))

    for row_id in ("P18", "P19"):
        row = _row(purpose_text, row_id)
        if not row:
            out.append(_finding("UX-ROW-GATE", "09_제품목적_대응표.md",
                                f"{row_id} row is missing"))
            continue
        for phrase in ROW_PHRASES:
            if phrase not in row:
                out.append(_finding(
                    "UX-ROW-GATE", "09_제품목적_대응표.md",
                    f"{row_id} does not carry {phrase!r}; recording numbers alone "
                    "must not close the row"))

    security = tasks.get(SECURITY)
    if not security:
        out.append(_finding("UX-CLOSURE", tasks_rel, f"{SECURITY} is missing"))
    else:
        criteria = " ".join(_text(item) for item in security.get("done_criteria", []))
        for phrase in CLOSURE_PHRASES:
            if phrase not in criteria:
                out.append(_finding(
                    "UX-CLOSURE", tasks_rel,
                    f"{SECURITY} does not bar using an unresolved note as {phrase!r}"))
    for row_id in ("P18", "P19"):
        row = _row(purpose_text, row_id)
        if SECURITY in row:
            out.append(_finding(
                "UX-CLOSURE", tasks_rel,
                f"{SECURITY} is a security check, not a completion owner for {row_id}"))

    for phrase in DEC_PHRASES:
        if phrase not in dec_text:
            out.append(_finding(
                "UX-CANON", "DEC-D-16.md",
                f"DEC-D-16 no longer records {phrase!r}"))

    for marker in ("UX_ROWS", "ux_confirmation"):
        if marker not in judge_text:
            out.append(_finding(
                "UX-JUDGE", "check.py",
                f"release-readiness judge does not use {marker!r} for P18/P19"))
    return out


def baseline():
    criteria = [
        "수락 수치가 시험 전에 고정되어 있다",
        "PREREG에 소유자 확인과 12명 이상 확인 회차, 80%·90%, 동일 오해 3명 이상 기준을 고정한다",
        "1회차는 문제 발견용이고 확인 회차만 판정한다. 결과는 k/n이다",
        "기록만 있고 확인 회차 통과가 없으면 T-UX-01 완료가 아니며 09 P18·P19를 닫지 않는다",
        "U7 설명·원문 대조와 고령 참가자 계획을 확인 회차 결과로 판정한다",
    ]
    registry = {
        "tasks": [
            {"id": TASK, "done_criteria": criteria, "required_test_ids": list(TEST_IDS),
             "tests": [f"시험 {test_id}: ..." for test_id in TEST_IDS]
                      + list(TASK_COMMANDS)},
            {"id": JUDGE,
             "done_criteria": ["P18·P19는 ux_confirmation이 DEC-D-16 수치를 충족할 때만 닫는다"],
             "tests": ["시험 purpose-rows-all-closed: ux_confirmation"]},
            {"id": SECURITY,
             "done_criteria": ["미해결로 기록한 항목은 다른 목적 행의 완료 근거가 아니다"]},
        ]
    }
    purpose = "\n".join([
        "| P18 | user | tasks | 확인 회차, 12명 이상, k/n, 기록만으로는 닫지 않는다 |",
        "| P19 | user | tasks | 확인 회차, 12명 이상, k/n, 기록만으로는 닫지 않는다 |",
    ])
    dec = "\n".join(DEC_PHRASES)
    judge = "UX_ROWS = frozenset({'P18', 'P19'})\nux_confirmation\n"
    return registry, purpose, dec, judge


def selftest():
    base = baseline()
    cases = []

    def mutate(name, rule, change):
        registry, purpose, dec, judge = copy.deepcopy(base)
        registry, purpose, dec, judge = change(registry, purpose, dec, judge)
        cases.append((name, rule, registry, purpose, dec, judge))

    def drop_criteria(registry, purpose, dec, judge):
        registry["tasks"][0]["done_criteria"] = ["수락 수치가 시험 전에 고정되어 있다"]
        return registry, purpose, dec, judge

    def drop_test_id(registry, purpose, dec, judge):
        registry["tasks"][0]["required_test_ids"].remove("ux-confirmation-round-passed")
        return registry, purpose, dec, judge

    def drop_judge_gate(registry, purpose, dec, judge):
        registry["tasks"][1]["done_criteria"] = ["일부 시연을 완성품으로 적지 않는다"]
        return registry, purpose, dec, judge

    def drop_row_phrase(registry, purpose, dec, judge):
        purpose = purpose.replace("k/n", "결과")
        return registry, purpose, dec, judge

    def drop_closure(registry, purpose, dec, judge):
        registry["tasks"][2]["done_criteria"] = ["항목별 결과가 있다"]
        return registry, purpose, dec, judge

    def drop_canon(registry, purpose, dec, judge):
        dec = dec.replace("U4, U6 and U7 need 90% or more (11 of 12)", "")
        return registry, purpose, dec, judge

    def drop_judge_source(registry, purpose, dec, judge):
        judge = "# no gate here\n"
        return registry, purpose, dec, judge

    def bad_closure_owner(registry, purpose, dec, judge):
        purpose = purpose.replace("| P18 | user | tasks |",
                                  "| P18 | user | tasks, T-OP-06 |")
        return registry, purpose, dec, judge

    mutate("missing DEC-D-16 criteria fail", "UX-TASK-CRITERIA", drop_criteria)
    mutate("missing confirmation test ID fails", "UX-TASK-TESTS", drop_test_id)
    mutate("judge without a ux_confirmation gate fails", "UX-ROW-GATE", drop_judge_gate)
    mutate("row without a confirmation-round phrase fails", "UX-ROW-GATE", drop_row_phrase)
    mutate("unresolved note as completion fails", "UX-CLOSURE", drop_closure)
    mutate("security check named as P18 owner fails", "UX-CLOSURE", bad_closure_owner)
    mutate("DEC-D-16 threshold removed fails", "UX-CANON", drop_canon)
    mutate("judge source without the UX gate fails", "UX-JUDGE", drop_judge_source)

    bad = []
    rules = {finding.rule for finding in check(*base)}
    if rules:
        bad.append(f"clean contract: expected no findings, got {sorted(rules)}")
    for name, expected, registry, purpose, dec, judge in cases:
        got = {finding.rule for finding in check(registry, purpose, dec, judge)}
        if expected not in got:
            bad.append(f"{name}: expected {expected}, got {sorted(got) or 'nothing'}")
    if bad:
        print(f"check_ux_test_result selftest failed: {len(bad)} case(s)")
        for item in bad:
            print("  " + item)
        return 1
    print(f"check_ux_test_result selftest ok: {len(cases)} violations caught for "
          "their intended rule, 1 clean case passes")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=C.ROOT)
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--purpose", type=Path)
    parser.add_argument("--dec", type=Path)
    parser.add_argument("--judge", type=Path)
    parser.add_argument("--contract", action="store_true")
    parser.add_argument("--result", type=Path)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.result:
        try:
            data = ux_result.load(args.result)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            return C.usage_error(f"cannot read UX result {args.result}: {exc}")
        try:
            ux_result.validate(data, args.result.parent)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            print(f"ux-confirmation-round: failed: {exc}", file=sys.stderr)
            return 1
        print("ux-confirmation-round: passed DEC-D-16 PREREG, sample and per-task thresholds")
        return 0
    paths = {
        "tasks": args.tasks or args.root / DEFAULT_TASKS,
        "purpose": args.purpose or args.root / DEFAULT_PURPOSE,
        "dec": args.dec or args.root / DEFAULT_DEC,
        "judge": args.judge or args.root / DEFAULT_JUDGE,
    }
    try:
        registry = json.loads(paths["tasks"].read_text(encoding="utf-8"))
        purpose = paths["purpose"].read_text(encoding="utf-8")
        dec = paths["dec"].read_text(encoding="utf-8")
        judge = paths["judge"].read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        return C.usage_error(f"cannot read UX test contract: {exc}")
    findings = check(registry, purpose, dec, judge, str(paths["tasks"]))
    return C.report(findings, "T-UX-01 closes only on a passing DEC-D-16 "
                    "confirmation round", "ux-test-contract")


if __name__ == "__main__":
    sys.exit(main())
