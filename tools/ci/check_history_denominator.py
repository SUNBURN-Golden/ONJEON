#!/usr/bin/env python3
"""Guard that the task contract covers past editions, the two-path denominator survey,
an independent I17 denominator basis, and the daily-check achievement rate.

Audit 9 finding: no task covered past or discontinued editions (P01, BLUEPRINT §7.1);
the two-agent AI denominator survey required by ADR-0006 §6 was absent, so I17's
"전수" had only a self-referential denominator; and M3's "일일 확인 달성률" appeared
nowhere. This checker reads the task registry and the governing documents only. It
does not run a survey, collect data, or measure anything.

Rules:
  HISTORY-EDITIONS  T-DT-04 requires on-sale and discontinued/revised edition
                    enumeration, a listing's absence is not sale-status evidence,
                    and it registers `history-editions-enumerated`
  AI-DENOM-SURVEY   T-DT-07 requires two different-path investigation agents plus a
                    comparison agent, per-path DiscoveryManifest, and forbids using
                    agreement, zero new findings or a capture estimate as proof of
                    completeness; tests `denominator-two-path-survey` and
                    `denominator-agreement-not-completeness`
  DENOM-BASIS       T-AP-04 requires `denominator_basis` from at least two independent
                    paths, rejects a self-referential denominator, and keeps the I17
                    "전수"/"모든 상품" lint; test `coverage-denominator-basis-independent`
  DAILY-RATE        T-DT-05 measures "일일 확인 달성률" as successful checks / scheduled
                    sources and reports failures/not-attempted separately; test
                    `daily-check-achievement-rate`
  PURPOSE-P01       09 P01 names T-DT-04, T-DT-07 and T-AP-04 and its evidence mentions
                    past editions, the two-path basis and the daily rate

A pass says the plan requires these checks. It is not collection, survey or release
evidence, and it does not close P01 or M3.

Usage:
  python3 -I tools/ci/check_history_denominator.py [--root DIR] [--tasks FILE]
  python3 -I tools/ci/check_history_denominator.py --selftest
Exit: 0 clean, 1 findings, 2 usage or unreadable input.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_common as C  # noqa: E402

DEFAULT_TASKS = "docs/blueprint/proposals/설계검토_결과/tasks.json"
DEFAULT_PURPOSE = "docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md"
DEFAULT_CONTRACT = "docs/blueprint/proposals/설계검토_결과/02_구현계약.md"
DEFAULT_SYSTEM = "docs/blueprint/SYSTEM_CONTRACT.md"

HISTORY_TASK = "T-DT-04"
SURVEY_TASK = "T-DT-07"
COVERAGE_TASK = "T-AP-04"
DAILY_TASK = "T-DT-05"

HISTORY_TEST = "history-editions-enumerated"
SURVEY_TESTS = ("denominator-two-path-survey", "denominator-agreement-not-completeness")
BASIS_TEST = "coverage-denominator-basis-independent"
DAILY_TEST = "daily-check-achievement-rate"


def _contains(values, *needles):
    return any(all(needle in str(value) for needle in needles) for value in values or [])


def _task(tasks, tid):
    return tasks.get(tid)


def _required(task):
    return set(task.get("required_test_ids") or [])


def _feature_tasks(features, fid):
    return set((features.get(fid) or {}).get("tasks") or [])


def check(registry, docs, rel="tasks.json"):
    """Return findings for a registry and governing-document texts.

    docs keys: purpose, contract, system. Missing documents fail closed instead of
    silently skipping their check.
    """
    tasks = {task.get("id"): task for task in registry.get("tasks", [])}
    features = {feature.get("id"): feature for feature in registry.get("feature_registry", [])}
    out = []

    def finding(rule, message):
        out.append(C.Finding(rule, rel, 0, message))

    # --- Past and discontinued editions are task scope, not an implicit crawler detail.
    history = _task(tasks, HISTORY_TASK)
    if not history:
        finding("HISTORY-EDITIONS", f"{HISTORY_TASK} is missing")
    else:
        if not _contains([history.get("name")], "판매 중지") or not _contains(
                [history.get("name"), history.get("done_criteria")], "과거 판본"):
            finding("HISTORY-EDITIONS",
                    f"{HISTORY_TASK} does not name discontinued/past edition enumeration")
        if not _contains(history.get("done_criteria"), "개정 이력"):
            finding("HISTORY-EDITIONS", f"{HISTORY_TASK} has no revision-history completion criterion")
        if not _contains(history.get("done_criteria"), "판매 상태"):
            finding("HISTORY-EDITIONS",
                    f"{HISTORY_TASK} does not state that a listing's presence/absence is not sale-status evidence")
        if HISTORY_TEST not in _required(history):
            finding("HISTORY-EDITIONS", f"{HISTORY_TASK} does not register {HISTORY_TEST!r}")
        if not _contains(history.get("tests"), f"시험 {HISTORY_TEST}"):
            finding("HISTORY-EDITIONS", f"{HISTORY_TASK} has no `시험 {HISTORY_TEST}` description")
        if HISTORY_TASK not in _feature_tasks(features, "denominator"):
            finding("HISTORY-EDITIONS", f"feature denominator does not include {HISTORY_TASK}")

    # --- ADR-0006 §6: two investigation agents on different paths, one comparison agent.
    survey = _task(tasks, SURVEY_TASK)
    if not survey:
        finding("AI-DENOM-SURVEY", f"two-path AI denominator survey task {SURVEY_TASK} is missing")
    else:
        if HISTORY_TASK not in (survey.get("prereq_tasks") or []):
            finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} does not depend on {HISTORY_TASK}")
        if "T-KN-03" not in (survey.get("prereq_tasks") or []):
            finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} does not depend on the AI gateway T-KN-03")
        if not _contains(survey.get("done_criteria"), "조사 에이전트 둘", "서로 다른 경로"):
            finding("AI-DENOM-SURVEY",
                    f"{SURVEY_TASK} does not require two investigation agents on different paths")
        if not _contains(survey.get("done_criteria"), "대조 에이전트"):
            finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} does not require a comparison agent")
        if not _contains(survey.get("done_criteria"), "DiscoveryManifest"):
            finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} does not preserve a per-path DiscoveryManifest")
        if not (_contains(survey.get("done_criteria"), "포획", "완전성")
                and _contains(survey.get("done_criteria"), "전수")
                and _contains(survey.get("done_criteria"), "자기 참조")):
            finding("AI-DENOM-SURVEY",
                    f"{SURVEY_TASK} does not reject completeness/전수 claims from agreement or capture estimates")
        missing_tests = sorted(set(SURVEY_TESTS) - _required(survey))
        if missing_tests:
            finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} does not register {', '.join(missing_tests)}")
        for test_id in SURVEY_TESTS:
            if not _contains(survey.get("tests"), f"시험 {test_id}"):
                finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} has no `시험 {test_id}` description")
        if not _contains(survey.get("inputs"), "ADR-0006"):
            finding("AI-DENOM-SURVEY", f"{SURVEY_TASK} does not cite ADR-0006 §6")
        if SURVEY_TASK not in _feature_tasks(features, "denominator"):
            finding("AI-DENOM-SURVEY", f"feature denominator does not include {SURVEY_TASK}")

    # --- I17 must not accept a denominator built from the crawler's own findings.
    coverage = _task(tasks, COVERAGE_TASK)
    if not coverage:
        finding("DENOM-BASIS", f"{COVERAGE_TASK} is missing")
    else:
        if SURVEY_TASK not in (coverage.get("prereq_tasks") or []):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not depend on the survey {SURVEY_TASK}")
        if not _contains(coverage.get("done_criteria"), "서로 다른 두 조사 경로", "DiscoveryManifest"):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not require independent denominator paths")
        if not _contains(coverage.get("done_criteria"), "자기 참조"):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not reject a self-referential denominator")
        if not _contains(coverage.get("done_criteria"), "전수"):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not keep the I17 '전수' restriction")
        if not _contains(coverage.get("done_criteria"), "모든 상품"):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not keep the I17 '모든 상품' restriction")
        if BASIS_TEST not in _required(coverage):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not register {BASIS_TEST!r}")
        if not _contains(coverage.get("tests"), f"시험 {BASIS_TEST}"):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} has no `시험 {BASIS_TEST}` description")
        if not _contains(coverage.get("tests"), "check_i17"):
            finding("DENOM-BASIS", f"{COVERAGE_TASK} does not run the I17 lint")
        if not _contains((features.get("web-coverage") or {}).get("acceptance_tests"),
                         "coverage-denominator-basis-independent"):
            finding("DENOM-BASIS", "feature web-coverage does not accept the independent-basis test")
    contract = docs.get("contract")
    if not contract:
        finding("DENOM-BASIS", "the coverage-status contract is missing")
    else:
        for phrase in ("denominator_basis", "자기 참조", "전수", "daily_check_rate"):
            if phrase not in contract:
                finding("DENOM-BASIS", f"02 contract coverage-status lacks {phrase!r}")
        if "독립 경로" not in contract:
            finding("DENOM-BASIS", "02 contract coverage-status does not require independent paths")

    # --- M3 daily check achievement rate.
    daily = _task(tasks, DAILY_TASK)
    if not daily:
        finding("DAILY-RATE", f"{DAILY_TASK} is missing")
    else:
        if not _contains([daily.get("name"), daily.get("done_criteria")], "일일 확인 달성률"):
            finding("DAILY-RATE", f"{DAILY_TASK} does not measure 일일 확인 달성률")
        if not _contains(daily.get("done_criteria"), "성공 확인 소스", "확인 대상"):
            finding("DAILY-RATE", f"{DAILY_TASK} does not define the rate numerator and denominator")
        if not _contains(daily.get("done_criteria"), "실패", "미시도"):
            finding("DAILY-RATE", f"{DAILY_TASK} does not keep failure/not-attempted separate")
        if DAILY_TEST not in _required(daily):
            finding("DAILY-RATE", f"{DAILY_TASK} does not register {DAILY_TEST!r}")
        if not _contains(daily.get("tests"), f"시험 {DAILY_TEST}"):
            finding("DAILY-RATE", f"{DAILY_TASK} has no `시험 {DAILY_TEST}` description")
    daily_ops = features.get("daily-ops") or {}
    if "일일 확인 달성률" not in str(daily_ops.get("evidence", "")):
        finding("DAILY-RATE", "feature daily-ops evidence does not mention 일일 확인 달성률")
    if not _contains(daily_ops.get("acceptance_tests"), DAILY_TEST):
        finding("DAILY-RATE", "feature daily-ops acceptance does not run the daily-rate test")
    system = docs.get("system")
    if not system:
        finding("DAILY-RATE", "SYSTEM_CONTRACT §6.2 is missing")
    else:
        for phrase in ("일일 확인 달성률", "성공 확인 소스 수", "실패·미시도·차단"):
            if phrase not in system:
                finding("DAILY-RATE", f"SYSTEM_CONTRACT §6.2 lacks {phrase!r}")

    # --- P01 must connect the tasks and evidence, not only the labels.
    purpose = docs.get("purpose")
    if not purpose:
        finding("PURPOSE-P01", "09 product-purpose table is missing")
    else:
        row = next((line for line in purpose.splitlines() if line.startswith("| P01 |")), "")
        if not row:
            finding("PURPOSE-P01", "09 P01 row is missing")
        else:
            cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
            row_tasks = set(cells[6].split(", ")) if len(cells) > 7 else set()
            for tid in (HISTORY_TASK, SURVEY_TASK, COVERAGE_TASK):
                if tid not in row_tasks:
                    finding("PURPOSE-P01", f"09 P01 does not name {tid}")
            evidence = cells[7] if len(cells) > 7 else ""
            for phrase in ("판매 중지", "과거 판본", "DiscoveryManifest", "일일 확인 달성률"):
                if phrase not in evidence:
                    finding("PURPOSE-P01", f"09 P01 evidence lacks {phrase!r}")

    return out


def baseline():
    """A minimal contract that satisfies every rule; mutations plant one violation."""
    def task(tid, name, prereq, tests, done, required, features, inputs=None):
        return {"id": tid, "name": name, "prereq_tasks": prereq, "tests": tests,
                "done_criteria": done, "required_test_ids": required, "features": features,
                "inputs": inputs or []}

    tasks = [
        task(HISTORY_TASK,
             "분모 열거 어댑터: 판매 중 목록·판매 중지·과거 판본·개정 이력 열거",
             ["T-DT-01"],
             ["cargo test -p onjeon-collect adapters", f"시험 {HISTORY_TEST}"],
             ["판매 중·판매 중지·과거 판본·개정 이력을 각각 열거한다",
              "한 목록에 있다/없다는 판매 상태의 증거가 아니다"],
             [HISTORY_TEST], ["denominator"]),
        task(SURVEY_TASK,
             "AI 분모 조사: 서로 다른 경로의 조사 에이전트 둘·대조 에이전트",
             [HISTORY_TASK, "T-KN-03"],
             ["cargo test -p onjeon-collect discovery",
              f"시험 {SURVEY_TESTS[0]}", f"시험 {SURVEY_TESTS[1]}"],
             ["조사 에이전트 둘이 서로 다른 경로를 사용하고 대조 에이전트가 기록한다",
              "경로마다 DiscoveryManifest를 보존한다",
              "포획 추정으로 누락 없음·완전성·전수를 판정하지 않는다. 자기 참조 분모를 넘기지 않는다"],
             list(SURVEY_TESTS), ["denominator"], ["ADR-0006 §6"]),
        task(COVERAGE_TASK,
             "coverage-status: 분모 근거·층별 확보율·일일 확인 달성률",
             [HISTORY_TASK, SURVEY_TASK, "T-AP-01"],
             ["cargo test -p onjeon-api coverage_status", "python3 -I tools/ci/check_i17.py",
              f"시험 {BASIS_TEST}"],
             ["분모 근거는 서로 다른 두 조사 경로의 DiscoveryManifest를 포함한다. 자기 참조 분모를 인정하지 않는다",
              "독립 경로가 둘 미만이면 '전수'·'모든 상품' 문구가 나가지 않는다"],
             [BASIS_TEST], ["denominator"]),
        task(DAILY_TASK,
             "일일 스케줄과 일일 확인 달성률",
             [HISTORY_TASK],
             ["cargo test -p onjeon-collect schedule", f"시험 {DAILY_TEST}"],
             ["일일 확인 달성률 = 성공 확인 소스 수 / 확인 대상 등록 소스 수. 실패·미시도는 분리한다"],
             [DAILY_TEST], ["daily-ops"]),
    ]
    features = [
        {"id": "denominator", "tasks": [HISTORY_TASK, SURVEY_TASK, COVERAGE_TASK],
         "evidence": "분모 기록", "acceptance_tests": ["cargo test -p onjeon-collect adapters"]},
        {"id": "web-coverage", "tasks": [COVERAGE_TASK],
         "evidence": "coverage", "acceptance_tests": [BASIS_TEST, "python3 -I tools/ci/check_i17.py"]},
        {"id": "daily-ops", "tasks": [DAILY_TASK],
         "evidence": "일일 확인 달성률(성공/대상·실패·미시도 분리)",
         "acceptance_tests": [DAILY_TEST]},
    ]
    docs = {
        "purpose": ("| # | purpose | feature | data | twin | screen | tasks | evidence |\n"
                    "|---|---|---|---|---|---|---|---|\n"
                    f"| P01 | purpose | feature | data | twin | screen | {HISTORY_TASK}, {SURVEY_TASK}, {COVERAGE_TASK} | "
                    "판매 중지·과거 판본 분모, DiscoveryManifest, 일일 확인 달성률 |\n"),
        "contract": ("| GET /v1/coverage-status | denominator_basis(독립 경로) | 자기 참조 분모 금지, 전수 린트, daily_check_rate |"),
        "system": ("분모 근거는 DiscoveryManifest다. 자기 참조 분모를 쓰지 않는다. "
                   "판매 중지·과거 판본을 열거한다. "
                   "**일일 확인 달성률**은 성공 확인 소스 수 / 확인 대상 소스 수다. 실패·미시도·차단은 분리한다."),
    }
    return {"tasks": tasks, "feature_registry": features}, docs


def _files(registry, docs):
    return {
        "tasks.json": json.dumps(registry, ensure_ascii=False),
        "purpose.md": docs["purpose"],
        "contract.md": docs["contract"],
        "system.md": docs["system"],
    }


def selftest():
    base, docs = baseline()
    cases = [("the plan covers history, two paths, basis and daily rate", _files(base, docs), None)]

    def case(name, rule, mutate):
        registry, documents = copy.deepcopy(base), copy.deepcopy(docs)
        mutate(registry, documents)
        cases.append((name, _files(registry, documents), rule))

    def task(reg, tid):
        return next(t for t in reg["tasks"] if t["id"] == tid)

    case("history acceptance removed", "HISTORY-EDITIONS",
         lambda r, d: task(r, HISTORY_TASK)["required_test_ids"].remove(HISTORY_TEST))
    case("past editions not enumerated", "HISTORY-EDITIONS",
         lambda r, d: task(r, HISTORY_TASK).update(name="분모 열거 어댑터"))
    case("survey task removed", "AI-DENOM-SURVEY",
         lambda r, d: r.__setitem__("tasks", [t for t in r["tasks"] if t["id"] != SURVEY_TASK]))
    case("survey has one path", "AI-DENOM-SURVEY",
         lambda r, d: task(r, SURVEY_TASK)["done_criteria"].__setitem__(
             slice(None), ["조사 에이전트 둘과 대조 에이전트", "DiscoveryManifest", "포획·완전성·전수·자기 참조"]))
    case("survey declines the completeness rule", "AI-DENOM-SURVEY",
         lambda r, d: task(r, SURVEY_TASK)["done_criteria"].remove(
             "포획 추정으로 누락 없음·완전성·전수를 판정하지 않는다. 자기 참조 분모를 넘기지 않는다"))
    case("coverage has no independent basis test", "DENOM-BASIS",
         lambda r, d: task(r, COVERAGE_TASK)["required_test_ids"].remove(BASIS_TEST))
    case("coverage accepts self-reference", "DENOM-BASIS",
         lambda r, d: task(r, COVERAGE_TASK)["done_criteria"].__setitem__(
             slice(None), ["분모 근거는 서로 다른 두 조사 경로의 DiscoveryManifest를 포함한다", "전수"]))
    case("contract drops independent paths", "DENOM-BASIS",
         lambda r, d: d.__setitem__("contract", "denominator_basis 자기 참조 전수 daily_check_rate"))
    def drop_daily_rate(reg, _docs):
        daily = task(reg, DAILY_TASK)
        daily["name"] = "일일 스케줄"
        daily["done_criteria"] = ["소스별 실행 기록을 남긴다"]

    case("daily rate is not measured", "DAILY-RATE", drop_daily_rate)
    case("daily failures are hidden", "DAILY-RATE",
         lambda r, d: task(r, DAILY_TASK)["done_criteria"].__setitem__(
             slice(None), ["일일 확인 달성률 = 성공 확인 소스 수 / 확인 대상 등록 소스 수"]))
    case("system contract drops the rate", "DAILY-RATE",
         lambda r, d: d.__setitem__("system", "DiscoveryManifest 자기 참조 분모 판매 중지·과거 판본"))
    case("p01 omits the survey task", "PURPOSE-P01",
         lambda r, d: d.__setitem__("purpose", d["purpose"].replace(f", {SURVEY_TASK}", "")))
    case("p01 evidence omits the daily rate", "PURPOSE-P01",
         lambda r, d: d.__setitem__("purpose", d["purpose"].replace("일일 확인 달성률", "")))

    def runner(root):
        registry = json.loads((root / "tasks.json").read_text(encoding="utf-8"))
        documents = {name: (root / f"{name}.md").read_text(encoding="utf-8")
                     for name in ("purpose", "contract", "system")}
        return check(registry, documents)

    return C.run_selftest("check_history_denominator", cases, runner)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=C.ROOT)
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--purpose", type=Path)
    parser.add_argument("--contract", type=Path)
    parser.add_argument("--system", type=Path)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    root = args.root
    try:
        registry = json.loads((args.tasks or root / DEFAULT_TASKS).read_text(encoding="utf-8"))
        docs = {
            "purpose": (args.purpose or root / DEFAULT_PURPOSE).read_text(encoding="utf-8"),
            "contract": (args.contract or root / DEFAULT_CONTRACT).read_text(encoding="utf-8"),
            "system": (args.system or root / DEFAULT_SYSTEM).read_text(encoding="utf-8"),
        }
    except (OSError, ValueError, KeyError) as exc:
        return C.usage_error(f"cannot read history/denominator inputs: {exc}")
    findings = check(registry, docs)
    return C.report(findings,
                    "past editions, two-path survey, independent denominator basis and daily check rate are required by the plan",
                    "history/denominator plan")


if __name__ == "__main__":
    sys.exit(main())
