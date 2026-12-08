#!/usr/bin/env python3
"""Guard 09 purpose-row evidence against the task registry (static checks only).

Audit 9 finding: row evidence and row task lists diverged. P01 cited the Q10
end-to-end evidence without T-TW-01, the task that owns the Q10 input-link
tests; P02 cited tests whose owners were not always in its row; P03 rendered
release/correction history in the mobile detail screen without T-MB-02; P14
cited the S1 (b) real-data gate without T-OP-02; P17 described `unknown` as a
fourth need verdict even though the vocabulary's fourth verdict is `review_add`;
and P10 said "four holdings states" while the vocabulary defines five.

Rules:
  ROW-EVIDENCE-TASK    every T-xx-nn named in a row's evidence cell is in that
                       row's implementation-task cell
  ROW-EVIDENCE-TEST    a cited test ID that is registered in tasks.json is
                       implemented by a task in the row; an annotated
                       ``test``(T-xx-nn) owner must register that ID
  ROW-Q10              P01's Q10 evidence requires T-TW-01, and T-TW-01 must
                       name Q10 in its completion criteria
  ROW-NEED-VERDICT     T-AP-09's need-flow test covers exactly the canonical
                       `need_verdict` codes; `unknown` is a statement_kind,
                       not a verdict
  ROW-HOLDINGS-STATES  counts written as "가입내역 상태 N 가지", `home_states_N`
                       and the readiness P10 test all match the canonical
                       `policy_holdings_status` count, and the P10 evidence
                       names every canonical state

This proves only that the plan links rows to tasks, tests and vocabulary. It
does not execute a test, observe a screen or close any P row.

Usage: python3 -I tools/ci/check_row_task_links.py [--root DIR]
       python3 -I tools/ci/check_row_task_links.py --selftest
Exit: 0 clean, 1 findings, 2 usage or unreadable/invalid input.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_common as C  # noqa: E402

DEFAULT_TASKS = "docs/blueprint/proposals/설계검토_결과/tasks.json"
DEFAULT_PURPOSE = "docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md"
DEFAULT_VOCAB = "packages/schemas/vocabulary.json"
DEFAULT_READINESS = "tools/release_readiness/check.py"
TASK_ID = re.compile(r"T-[A-Z]{2}-\d{2}")
TEST_ID = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)+")
BACKTICK = re.compile(r"`([^`]+)`")
KOREAN_NUMBER = {
    "한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6,
    "일곱": 7, "여덟": 8, "아홉": 9, "열": 10,
}
HOLDINGS_COUNT = re.compile(
    r"가입내역 상태\s*(" + "|".join(KOREAN_NUMBER) + r"|\d+)\s*가지")
HOME_STATES = re.compile(r"home_states_(\d+)")
NEED_FLOW_PREFIX = "need-flow-"


def _task_map(registry):
    tasks = registry.get("tasks")
    if not isinstance(tasks, list):
        raise ValueError("tasks must be a list")
    out = {}
    for task in tasks:
        tid = task.get("id")
        if not isinstance(tid, str) or not TASK_ID.fullmatch(tid) or tid in out:
            raise ValueError(f"invalid or duplicate task ID: {tid!r}")
        out[tid] = task
    return out


def _strings(values):
    return [value if isinstance(value, str) else str(value) for value in values or []]


def _registered_tests(tasks, features):
    """test ID -> task IDs that register it (required IDs, `시험` lines, feature acceptance)."""
    owners = {}

    def add(test_id, owner):
        owners.setdefault(test_id, set()).add(owner)

    for tid, task in tasks.items():
        for test_id in _strings(task.get("required_test_ids")):
            add(test_id, tid)
        for text in _strings(task.get("tests")) + _strings(task.get("done_criteria")):
            match = re.match(r"시험\s+([A-Za-z0-9][A-Za-z0-9_-]*)", text)
            if match:
                add(match.group(1), tid)
    for feature in features:
        acceptance = _strings(feature.get("acceptance_tests"))
        for text in acceptance:
            name = text.strip()
            for prefix in ("flutter integration_test ", "integration_test "):
                if name.startswith(prefix):
                    name = name[len(prefix):]
                    break
            if TEST_ID.fullmatch(name):
                for tid in _strings(feature.get("tasks")):
                    add(name, tid)
    return owners


def _purpose_rows(text):
    """Yield (line_no, row_id, task_ids, evidence_text) for P rows in 09's tables."""
    task_col = evidence_col = None
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.lstrip().startswith("|"):
            task_col = evidence_col = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "#":
            task_columns = [i for i, cell in enumerate(cells) if cell.startswith("구현 작업")]
            evidence_columns = [i for i, cell in enumerate(cells) if cell.startswith("완료 증거")]
            task_col = task_columns[0] if len(task_columns) == 1 else None
            evidence_col = evidence_columns[0] if len(evidence_columns) == 1 else None
            continue
        if not re.fullmatch(r"P\d+", cells[0]):
            continue
        if task_col is None or evidence_col is None:
            raise ValueError(f"{cells[0]}: missing implementation-task or evidence column")
        if task_col >= len(cells) or evidence_col >= len(cells):
            raise ValueError(f"{cells[0]}: short table row")
        refs = [ref.strip().strip("`") for ref in cells[task_col].split(",")]
        yield line_no, cells[0], refs, cells[evidence_col]


def _vocabulary_codes(vocabulary, axis):
    if not isinstance(vocabulary.get("axes"), list):
        raise ValueError("vocabulary.axes must be a list")
    for entry in vocabulary["axes"]:
        if entry.get("id") == axis:
            values = entry.get("values")
            if not isinstance(values, list) or not values:
                raise ValueError(f"vocabulary axis {axis!r} has no values")
            return tuple(value.get("code") for value in values)
    raise ValueError(f"unknown vocabulary axis: {axis}")


def _count_matches(text, source, expected, out, rule="ROW-HOLDINGS-STATES"):
    for match in HOLDINGS_COUNT.finditer(text):
        raw = match.group(1)
        count = KOREAN_NUMBER.get(raw, int(raw) if raw.isdigit() else None)
        if count != expected:
            out.append(C.Finding(rule, source, 0,
                                 f"holdings-state count {raw!r} != canonical {expected}"))
    for match in HOME_STATES.finditer(text):
        if int(match.group(1)) != expected:
            out.append(C.Finding(rule, source, 0,
                                 f"home_states_{match.group(1)} != canonical home_states_{expected}"))


def check(root, tasks_path=None, purpose_path=None, vocab_path=None, readiness_path=None):
    root = Path(root)
    tasks_path = Path(tasks_path) if tasks_path else root / DEFAULT_TASKS
    purpose_path = Path(purpose_path) if purpose_path else root / DEFAULT_PURPOSE
    vocab_path = Path(vocab_path) if vocab_path else root / DEFAULT_VOCAB
    readiness_path = Path(readiness_path) if readiness_path else root / DEFAULT_READINESS

    registry = json.loads(tasks_path.read_text(encoding="utf-8"))
    purpose = purpose_path.read_text(encoding="utf-8")
    vocabulary = json.loads(vocab_path.read_text(encoding="utf-8"))
    readiness = readiness_path.read_text(encoding="utf-8")

    tasks = _task_map(registry)
    features = registry.get("feature_registry") or []
    if not isinstance(features, list):
        raise ValueError("feature_registry must be a list")
    test_owners = _registered_tests(tasks, features)
    verdicts = set(_vocabulary_codes(vocabulary, "need_verdict"))
    holdings = _vocabulary_codes(vocabulary, "policy_holdings_status")

    out = []
    rows = {}
    for line_no, row, refs, evidence in _purpose_rows(purpose):
        rows[row] = (line_no, refs, evidence)
        row_tasks = set(refs)

        # Every task named in the evidence must implement the row's evidence.
        for tid in TASK_ID.findall(evidence):
            if tid not in row_tasks:
                out.append(C.Finding(
                    "ROW-EVIDENCE-TASK", str(purpose_path), line_no,
                    f"{row}: evidence cites {tid}, but it is not in the row's implementation-task list"))

        # Every registered test cited in the evidence must be implemented in the row.
        for match in BACKTICK.finditer(evidence):
            test_id = match.group(1).strip()
            if not TEST_ID.fullmatch(test_id):
                continue
            annotated = re.match(r"\s*\(?\s*(T-[A-Z]{2}-\d{2})",
                                 evidence[match.end():])
            owner = annotated.group(1) if annotated else None
            owners = test_owners.get(test_id)
            if owners is None:
                if owner:
                    out.append(C.Finding(
                        "ROW-EVIDENCE-TEST", str(purpose_path), line_no,
                        f"{row}: cited test {test_id!r} is not registered on any task"))
                continue
            if owner:
                if owner not in row_tasks:
                    out.append(C.Finding(
                        "ROW-EVIDENCE-TASK", str(purpose_path), line_no,
                        f"{row}: evidence assigns {test_id!r} to {owner}, but {owner} is not in the row"))
                elif test_id not in set(_strings(tasks[owner].get("required_test_ids"))):
                    out.append(C.Finding(
                        "ROW-EVIDENCE-TEST", str(purpose_path), line_no,
                        f"{row}: {owner} does not register cited test {test_id!r}"))
            elif not (owners & row_tasks):
                out.append(C.Finding(
                    "ROW-EVIDENCE-TEST", str(purpose_path), line_no,
                    f"{row}: cited test {test_id!r} is implemented by {', '.join(sorted(owners))}, "
                    "none of which is in the row"))

    # P01's Q10 evidence belongs to the input-link task T-TW-01.
    if "P01" in rows:
        line_no, refs, evidence = rows["P01"]
        if "Q10" in evidence:
            if "T-TW-01" not in set(refs):
                out.append(C.Finding(
                    "ROW-Q10", str(purpose_path), line_no,
                    "P01: Q10 evidence is present but T-TW-01 is not in the row"))
            elif "Q10" not in " ".join(_strings(tasks["T-TW-01"].get("done_criteria"))):
                out.append(C.Finding(
                    "ROW-Q10", str(tasks_path), 0,
                    "T-TW-01 does not name Q10 in its completion criteria"))

    # The need-flow test must cover the verdict vocabulary, not the statement_kind `unknown`.
    need_task = tasks.get("T-AP-09")
    if need_task is None:
        out.append(C.Finding("ROW-NEED-VERDICT", str(tasks_path), 0,
                             "T-AP-09 is missing"))
    else:
        need_ids = [test for test in _strings(need_task.get("required_test_ids"))
                    if test.startswith(NEED_FLOW_PREFIX)]
        if len(need_ids) != 1:
            out.append(C.Finding("ROW-NEED-VERDICT", str(tasks_path), 0,
                                 f"T-AP-09 must register exactly one {NEED_FLOW_PREFIX}* test, got {need_ids}"))
        else:
            need_id = need_ids[0]
            description = next(
                (text for text in _strings(need_task.get("tests"))
                 if re.match(rf"시험\s+{re.escape(need_id)}(?:\s|:|$)", text)),
                "")
            if not description:
                out.append(C.Finding("ROW-NEED-VERDICT", str(tasks_path), 0,
                                     f"T-AP-09 has no `시험 {need_id}` description"))
            labels = set(re.findall(r"\(([a-z][a-z0-9_]*)\)", description))
            missing = sorted(verdicts - labels)
            extra = sorted(labels - verdicts)
            if missing or extra:
                out.append(C.Finding(
                    "ROW-NEED-VERDICT", str(tasks_path), 0,
                    f"{need_id}: need_verdict coverage missing={missing} extra={extra}; "
                    f"canonical verdicts are {sorted(verdicts)}"))

    # One canonical holdings-state count, one acceptance-test suffix, all states in P10.
    expected_states = len(holdings)
    _count_matches(purpose, str(purpose_path), expected_states, out)
    _count_matches(tasks_path.read_text(encoding="utf-8"), str(tasks_path), expected_states, out)
    _count_matches(readiness, str(readiness_path), expected_states, out)
    if "POLICY_HOLDINGS_STATES" not in readiness or "policy_holdings_status" not in readiness:
        out.append(C.Finding(
            "ROW-HOLDINGS-STATES", str(readiness_path), 0,
            "readiness judge does not derive P10 states from policy_holdings_status"))
    if "P10" in rows:
        line_no, _, evidence = rows["P10"]
        absent = [code for code in holdings if code not in evidence]
        if absent:
            out.append(C.Finding(
                "ROW-HOLDINGS-STATES", str(purpose_path), line_no,
                f"P10 evidence does not name canonical holdings states: {absent}"))
    return out


def selftest():
    vocab = json.dumps({"axes": [
        {"id": "policy_holdings_status", "values": [
            {"code": code} for code in
            ("confirmed", "pending_confirmation", "none_declared", "unknown", "skipped")]},
        {"id": "need_verdict", "values": [
            {"code": code} for code in ("keep", "no_add", "hold", "review_add")]},
    ]}, ensure_ascii=False)
    tasks = json.dumps({"tasks": [
        {"id": "T-AA-01", "required_test_ids": [], "tests": [], "done_criteria": []},
        {"id": "T-DT-04", "required_test_ids": ["acquisition-reason-not-counted"],
         "tests": ["시험 acquisition-reason-not-counted: reason-only rows do not count as acquired"],
         "done_criteria": []},
        {"id": "T-AP-04", "required_test_ids": ["coverage-status-counts-acquired-only"],
         "tests": [], "done_criteria": []},
        {"id": "T-TW-01", "required_test_ids": [],
         "tests": ["시험 input-link-order-independent: Q1~Q10"],
         "done_criteria": ["Q9·Q10에서 엔진이 호출되지 않는다"]},
        {"id": "T-OP-02", "required_test_ids": [], "tests": [], "done_criteria": []},
        {"id": "T-AP-09", "required_test_ids": ["need-flow-keep-addnone-hold-reviewadd"],
         "tests": ["시험 need-flow-keep-addnone-hold-reviewadd: "
                   "(keep) kept, (no_add) not needed, (hold) missing input, "
                   "(review_add) needs review"],
         "done_criteria": []},
    ], "feature_registry": []}, ensure_ascii=False)
    purpose = (
        "| # | 구현 작업 | 완료 증거 |\n|---|---|---|\n"
        "| P01 | T-AA-01, T-TW-01 | 과거 판매본이 가입일로 선택되는 E2E(Q10) |\n"
        "| P02 | T-AA-01, T-DT-04, T-AP-04 | 시험 `acquisition-reason-not-counted`(T-DT-04), "
        "`coverage-status-counts-acquired-only`(T-AP-04) |\n"
        "| P10 | T-AA-01 | 가입내역 상태 다섯 가지: confirmed, pending_confirmation, "
        "none_declared, unknown, skipped |\n"
        "| P14 | T-AA-01, T-OP-02 | 화면 숫자 → 원문 좌표(S1 (b) 실제 데이터 관문, T-OP-02) |\n"
    )
    readiness = (
        'POLICY_HOLDINGS_STATES = vocabulary_codes("policy_holdings_status")\n'
        'ROW_CHECKS = {"P10": ("integration_test home_states_5", ())}\n'
    )
    base = {
        "vocab.json": vocab,
        "tasks.json": tasks,
        "purpose.md": purpose,
        "readiness.py": readiness,
    }

    def variant(**changes):
        files = dict(base)
        files.update(changes)
        return files

    cases = [
        ("linked", base, None),
        ("evidence task outside row",
         variant(**{"purpose.md": purpose.replace("T-AA-01, T-OP-02", "T-AA-01")}),
         "ROW-EVIDENCE-TASK"),
        ("uncited test owner outside row",
         variant(**{"tasks.json": tasks.replace(
             '"id": "T-DT-04", "required_test_ids": ["acquisition-reason-not-counted"]',
             '"id": "T-DT-04", "required_test_ids": []')}),
         "ROW-EVIDENCE-TEST"),
        ("annotated owner does not register test",
         variant(**{"purpose.md": purpose.replace(
             "`acquisition-reason-not-counted`(T-DT-04)",
             "`acquisition-reason-not-counted`(T-AP-04)")}),
         "ROW-EVIDENCE-TEST"),
        ("Q10 without T-TW-01",
         variant(**{"purpose.md": purpose.replace("T-AA-01, T-TW-01", "T-AA-01")}),
         "ROW-Q10"),
        ("unknown treated as a verdict",
         variant(**{"tasks.json": tasks.replace(
             "(review_add) needs review", "(unknown) needs review")}),
         "ROW-NEED-VERDICT"),
        ("four holdings states",
         variant(**{"purpose.md": purpose.replace(
             "가입내역 상태 다섯 가지", "가입내역 상태 네 가지")}),
         "ROW-HOLDINGS-STATES"),
        ("home_states_4",
         variant(**{"readiness.py": readiness.replace("home_states_5", "home_states_4")}),
         "ROW-HOLDINGS-STATES"),
        ("P10 evidence omits pending_confirmation",
         variant(**{"purpose.md": purpose.replace(", pending_confirmation", "")}),
         "ROW-HOLDINGS-STATES"),
    ]

    def runner(root):
        return check(root, root / "tasks.json", root / "purpose.md",
                     root / "vocab.json", root / "readiness.py")

    return C.run_selftest("check_row_task_links", cases, runner)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=C.ROOT)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        findings = check(args.root)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return C.usage_error(f"cannot read row/task inputs: {exc}")
    return C.report(
        findings,
        "09 row evidence cites only row tasks and row-registered tests; Q10, need verdicts and holdings states match the canonical vocabulary (static only)",
        "row-task-links")


if __name__ == "__main__":
    sys.exit(main())
