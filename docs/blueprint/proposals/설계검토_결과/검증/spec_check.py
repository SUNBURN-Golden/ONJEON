#!/usr/bin/env python3
"""설계 검토 묶음의 의미 검사(작업 그래프·데몬 규칙·문서 대조).

작성: 구현자(이 묶음의 작성자인 설계 담당과 분리). 설계 담당은 이 파일을 고치지 않는다.
사용자 검토(ffbcaf6, 2026-10-12)의 지적 중 기계로 판정할 수 있는 것을 검사한다. 지적 표지는 LABELS(원본 번호는 확인된 것만).
판정할 수 없는 것(제품 의미의 적절성)은 '존재 검사'로만 표시하고 통과를 의미 검토로 세지 않는다.

사용: python3 -I spec_check.py [--repo <저장소 루트>] [--json <결과 파일>]
종료 코드: 0 전부 통과, 1 실패 있음.

검사가 기대하는 형식(수정본이 지켜야 할 계약):
  tasks.json
    feature_registry: [{id, name, covers: ["2.x 행 이름", ...], tasks: [과제 ID]}]
    tasks[]: id, prereq_tasks, decision_gates{start:[], merge:[]}, allowed_paths, forbidden_paths,
             produces: ["crate:<이름>" | "path:<glob>" | "<종류>:<이름>"], consumes: [같은 형식],
             tests, features: [feature id], final_gate(정확히 하나 true), required_test_ids: [..]
  daemon_rules.json
    post_merge_states: [...]          # 병합 뒤 상태 전부. 선행 조건 충족은 이 집합으로 판정
    events: [...]                     # 전이를 일으키는 사건 이름
    transitions[]: from, to, event, when, by, cond, guard, side_effects
      전이 검사는 코어가 읽는 cond(술어 {field, op, value})·guard·side_effects만 본다. when 문장은 설명이라 보지 않는다
      (audit2-spec-check-reads-prose-when). 시작·병합 관문, 선행 충족, 문서 PR 완료, 현재 임대 조건, 임대 가드, 인계 뒤 임대는
      아래 cond 술어로 판정한다(COND_* 상수).
    switch_policy.allowed_switch_signals[].detect[]: {source, match, scope}
    concurrency.fencing: {token, checked_at: [...], on_lease_end: [...]}, concurrency.isolation
    safety_verification_status: {장치: specified | dry_run_target | real_executor_required}
    concurrency.lease_issue: {function: issue_lease, atomic_record: [lease_generation, lease_record, outbox], restart_recovery}
    concurrency.envelope_identity: envelope_id | one_per_kind_per_generation
    preserve_manifest: {function, includes/excludes, deleted·untracked·mode·symlink 규칙, compare}; concurrency.quiescence가 같은 function 참조
    handoff_failure_policy: {max_attempts, always_revoke:[..., preserve_credential], ...}
    전이 event: quiescence_failed, index_lock, disk_full, preserve_commit_failed, preserve_push_failed, daemon_restart_during_handoff
    handoff→leased 전이의 cond: handoff_record.preservation_state == remote_pushed (보존 성공. 복구 결정 뒤에도 보존이 성공해야 한다)
    임대 발급 전이(issue_lease 부수 효과·to leased·사건 lease_granted): side_effects에 issue_lease, guard lease_guards 또는 cond lease_guards all_pass
  tasks[].verification_kind: dry_run | real_executor (해당 과제만)
  목록을 훑어 '나쁜 항목이 없음'을 보는 검사(G4c·G7b·G9·G26)는 훑은 항목이 0개면 실패한다(audit2-spec-check-vacuous).
  G12b는 T-OP-00 필수 ID와 두 시나리오 소스의 등록·함수 정의·모의 목록을 대조한다.
  G12는 02 계약과 09 §6의 필수 시험 ID가 어떤 과제에든 등록됐는지 보고, G12c는 09 §6
  원문의 ID 집합이 정적 목록과 같은지 확인한다. G17은 Cargo뿐 아니라 npm·Flutter·Python
  manifest·lockfile을 잠그는지, G20은 증거가 관찰 가능한 산출물을 가리키며 픽스처·미확보
  사유만으로 완료를 주장하지 않는지 검사한다.
  G12d는 과제별 필수 ID와 시험 설명, 실행 명령, 개별 완료 기준과 시험 등록 경로를 대조한다.
  동작 통과는 별도 unittest와 dry_run.py --scenario all --require-all로 검증한다.
  07_수정대응표.md: 지적마다 변경 위치·시험 종류·증명 범위·미검증
"""
import ast
from collections import Counter
import fnmatch
import glob
import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.dirname(HERE)
DAEMON_RECORD_TASKS = {"T-OP-00", "T-OP-09"}  # 09 §5, final audit axis 5


def load(name):
    with open(os.path.join(BUNDLE, name), encoding="utf-8") as f:
        return json.load(f)


def read(name):
    with open(os.path.join(BUNDLE, name), encoding="utf-8") as f:
        return f.read()


RESULTS = []

# 지적 표지. 원본 번호는 사용자 상세 검토서(검증/사용자검토_ffbcaf6/REVIEW.md)의 F01~F12다.
LABELS = {
    "release": ("새 주장이 기존 릴리스에 유입", "F01"), "edition": ("약관 의미상 판과 파일 식별의 혼합", "F02"),
    "partial": ("영향받는 결론만 보류", "F03"), "order": ("먼저 통과해야 할 시험의 구현이 후속 작업에", "F04"),
    "perm": ("허용·금지 경로 충돌과 공용 파일 잠금", "F05"), "final": ("최종 감리가 전체 완성품을 요구하지 않음", "F06"),
    "wait": ("데몬 대기·병합 후 재개 경로", "F07"), "postmerge": ("데몬 대기·병합 후 재개 경로(병합 뒤 상태)", "F07"),
    "latewrite": ("점유 만료·중단 뒤 이전 작성자 차단", "F08"), "switch": ("일반 오류를 모델 사용량 제한으로 오인", "F09"),
    "gates": ("좁게 차단한다는 설명과 기계 규칙", "F10"), "needcrit": ("필요성 판단·판단 기준 관리", "F11"),
    "consistency": ("제약·근거·승격 상태 정의의 정합성", "F12"),
    "ci": ("검증 수준 정정(검토서 본문, 번호 없음)", "본문"), "trace": ("요구사항→계약→작업→시험→출시 증거 대응표(검토서 다음 작업 3)", "본문"),
    "shell": ("시험 명령의 셸 구문 오류", "Audit 5"),
    "link": ("입력 연결: 다른 회사 담보가 판매 구성에 붙음(재검토 R02, 추가 결함)", "R02"),
    "—": ("그래프 기본", "—"),
}

# 09_제품목적_대응표.md §6이 제품 목적 시험으로 지정한 ID. G12는 각 ID가 어떤 과제의
# required_test_ids에 등록됐는지 보고, G12c는 이 정적 목록이 §6 원문과 계속 같은지
# (추가·삭제 어느 쪽도 조용히 지나가지 않는지) 대조한다. G12가 02 계약 쪽 ID만 보던
# 동안 09 §6 ID들이 검사 밖에 있었다(audit9-spec-check-blind-spots).
PURPOSE_TEST_IDS = {
    "purpose-rows-all-closed": "final",
    "acquisition-reason-not-counted": "trace",
    "coverage-status-counts-acquired-only": "trace",
    "label-kinds-complete": "trace",
    "switch-diff-evidence-trace": "trace",
    "multi-contract-relation-trace": "trace",
    "first-view-priority": "trace",
    "decisive-conditions-not-hidden": "trace",
    "no-composite-score": "trace",
    "history-editions-enumerated": "trace",
    "denominator-two-path-survey": "trace",
    "denominator-agreement-not-completeness": "trace",
    "coverage-denominator-basis-independent": "trace",
    "daily-check-achievement-rate": "trace",
    "ux-prereg-frozen": "trace",
    "ux-confirmation-round-passed": "trace",
    "ux-u7-explanation-vs-source": "trace",
    "mobile-screen-accessibility": "trace",
    "public-web-accessibility": "trace",
    "invariant-tests-all-verified": "trace",
}

# G20: 완료 증거 서술은 관찰 가능한 산출물·실행을 가리켜야 하며, 픽스처 통과나
# 미확보 사유 기록만으로는 완료가 아니다(09 §1·§11).
EVIDENCE_ARTIFACT = re.compile(r"실제|공시|원본|릴리스|화면|캡처|로그|기록|보고|검수|실행|시험|E2E")
NON_EVIDENCE_CLAIM = re.compile(
    r"fixture_only|origin=fixture|합성\s*픽스처|시험\s*전용|모의\s*통과|mock\s*통과|증거\s*없음|미확보\s*사유|TBD|TODO|추후|예정")


def check(fid, name, ok, detail, kind="기계"):
    label, orig = LABELS[fid]
    RESULTS.append({"finding": fid, "label": label, "original_id": orig, "check": name, "ok": bool(ok), "kind": kind, "detail": detail})


# ---------- 공통 도구 ----------
def product_test_contract_problems(tasks):
    """Check obligations only; unimplemented task suites are checked at task completion."""
    problems = []
    products = [t for t in tasks.values() if t["id"] not in DAEMON_RECORD_TASKS]
    if not products:
        return ["no product tasks"]
    test_id = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][a-z0-9]+)+")
    for t in products:
        tid = t["id"]
        command = f"python3 -I tools/task_test_coverage.py --task {tid}"
        scope = f"tools/task_tests/{tid}/**"
        ids, tests = t.get("required_test_ids"), t.get("tests")
        valid_ids = isinstance(ids, list) and all(isinstance(i, str) and test_id.fullmatch(i) for i in ids)
        if not valid_ids or len(ids) != len(set(ids)):
            problems.append(f"{tid}: invalid/duplicate required_test_ids")
            continue
        if not isinstance(tests, list) or not all(isinstance(c, str) for c in tests):
            problems.append(f"{tid}: invalid tests")
            continue
        if tests.count(command) != 1:
            problems.append(f"{tid}: must run exactly once: {command}")
        criteria = t.get("done_criteria")
        if not isinstance(criteria, list) or not all(isinstance(c, str) for c in criteria):
            problems.append(f"{tid}: invalid done_criteria")
            continue
        if criteria.count(command) != 1:
            problems.append(f"{tid}: expected one required-ID completion criterion")
        # Inline references in completion criteria do not replace the single
        # description required in tests. Each must belong to this task.
        for criterion in criteria:
            for ref in re.findall(rf"\b시험\s+({test_id.pattern})(?![A-Za-z0-9_-])", criterion):
                if ref not in ids:
                    problems.append(f"{tid}: unregistered prose test in done_criteria: {ref}")
        if any(not isinstance(t.get(field), list) or scope not in t[field]
               for field in ("allowed_paths", "conflict_paths")):
            problems.append(f"{tid}: coverage suite needs allowed/conflict path {scope}")
        described = []
        for description in tests:
            if not description.lstrip().startswith("시험 "):
                continue
            match = re.match(rf"시험 ({test_id.pattern})(?=[:(\s])", description)
            if not match or match[1] not in ids:
                problems.append(f"{tid}: prose test has no required ID: {description}")
            else:
                described.append(match[1])
        if set(ids) != set(described) or len(described) != len(set(described)):
            problems.append(f"{tid}: required IDs and prose descriptions must match exactly once")
    return problems


def daemon_test_inventory(repo):
    """Read the two literal scenario registries without importing/executing their code.

    This checks registration and local function definitions only. Passing behavior is
    verified by test_daemon_dry_run and the CLI's --require-all, not by this inventory.
    Fail closed if the registry format changes instead of silently scanning zero rows.
    """
    entries, errors = [], []
    for filename, registry in (("scenarios.py", "CORE_SCENARIOS"), ("scenarios_flow.py", "FLOW_SCENARIOS")):
        path = os.path.join(repo, "tools", "daemon", filename)
        try:
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=path)
            functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
            values = [n.value for n in tree.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == registry for t in n.targets)]
            if len(values) != 1 or not isinstance(values[0], ast.List) or not values[0].elts:
                raise ValueError(f"{registry}: expected one nonempty literal list")
            for row in values[0].elts:
                if not isinstance(row, ast.Tuple) or len(row.elts) != 4:
                    raise ValueError(f"{registry}: expected (scenario, test_id, title, function)")
                mid, tid, title = [ast.literal_eval(n) for n in row.elts[:3]]
                fn = row.elts[3]
                if not all(isinstance(s, str) and s for s in (mid, tid, title)):
                    raise ValueError(f"{registry}: scenario, test_id and title must be nonempty strings")
                if not isinstance(fn, ast.Name) or fn.id not in functions:
                    raise ValueError(f"{registry}: {mid}/{tid} has no local scenario function")
                entries.append((mid, tid))
        except (OSError, UnicodeError, SyntaxError, ValueError, TypeError) as exc:
            errors.append(f"{filename}: {exc}")
    return entries, errors


def daemon_test_coverage(repo, required):
    entries, errors = daemon_test_inventory(repo)
    ids = [tid for mid, tid in entries if mid != "STATIC" and tid != "-"]
    try:
        with open(os.path.join(repo, "tools", "daemon", "mock_tasks.json"), encoding="utf-8") as f:
            fixture = json.load(f)["t_op_00_required_test_ids"]
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        fixture = None
        errors.append(f"mock_tasks.json: {exc}")
    return {"required_count": len(required), "registered_count": len(ids),
            "missing": sorted(set(required) - set(ids)), "unlisted": sorted(set(ids) - set(required)),
            "repeated": sorted(t for t, n in Counter(ids).items() if n > 1),
            "repeated_required": sorted(t for t, n in Counter(required).items() if n > 1),
            "repeated_scenarios": sorted(m for m, n in Counter(m for m, _ in entries).items() if n > 1),
            "fixture_matches": fixture == required, "errors": errors}


def sample(pattern):
    return pattern.replace("**", "s/t").replace("*", "x").replace("?", "q")


def overlap(a, b):
    """두 glob이 같은 파일을 가리킬 수 있는가(근사: 서로의 표본이 상대에 맞는가, 또는 접두 포함)."""
    if fnmatch.fnmatch(sample(a), b) or fnmatch.fnmatch(sample(b), a):
        return True
    pa, pb = a.split("*")[0], b.split("*")[0]
    return (a.endswith("**") and pb.startswith(pa)) or (b.endswith("**") and pa.startswith(pb))


def unquoted_view(command):
    """셸 인용부호 밖의 글자만 남긴다. 인용한 '<…>'·괄호는 셸 구문이 아니므로 보지 않는다."""
    out, quote, escaped = [], None, False
    for ch in command:
        if escaped:
            out.append(" ")
            escaped = False
            continue
        if ch == "\\" and quote != "'":
            out.append(" ")
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = None
            out.append(" ")
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(" ")
            continue
        out.append(ch)
    return "".join(out)


ANGLE_PLACEHOLDER = re.compile(r"<[^<>]*>")
COMMAND_NAME = re.compile(r"[A-Za-z0-9_./-]+")
CARGO_TEST_VALUE_FLAGS = {
    "-p", "--package", "--test", "--bench", "--bin", "--example", "--features", "--target",
    "--target-dir", "--profile", "--manifest-path", "--exclude", "--color", "--message-format",
}


def shell_command_problems(command):
    """`tasks[].tests`의 한 줄이 셸에서 실행 가능한 명령인지 본다.

    설명 줄(`시험 …`)은 호출자가 거른다. 여기서는 명령만 받는다. 셸이 리다이렉션으로 읽는
    `<자리표시자>`(예: `<시험용 원격>`, `docs/vm_check/<날짜>/…`, `<prev_tag>`), 인용하지 않은
    괄호(명령 뒤에 붙은 설명), 그리고 명령 이름 자리에 오는 산문을 문제로 낸다.
    실제 입력 리다이렉션(`< path`)은 꺾쇠가 공백으로 분리되어 있어 걸리지 않는다.
    """
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as exc:
        return [f"셸 인용 오류: {exc}"]
    if not tokens:
        return ["빈 명령"]
    bare = unquoted_view(command)
    problems = []
    if ANGLE_PLACEHOLDER.search(bare):
        problems.append("셸이 리다이렉션으로 읽는 자리표시자 <…>")
    if "(" in bare or ")" in bare:
        problems.append("인용하지 않은 괄호(명령 뒤 설명)")
    if not COMMAND_NAME.fullmatch(tokens[0]):
        problems.append(f"명령 이름이 아닌 산문: {tokens[0]}")
    return problems


def cargo_test_filters(command):
    """`cargo test`의 위치 인자(TESTNAME) 목록. cargo test 는 하나만 받는다. 해당 없으면 None."""
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None
    if len(tokens) < 2 or tokens[0] != "cargo" or tokens[1] != "test":
        return None
    filters, i = [], 2
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("--", "&&", ";", "||", "|"):
            break
        if tok in CARGO_TEST_VALUE_FLAGS:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        filters.append(tok)
        i += 1
    return filters


def decision_scope_problems(registry):
    """Audit 6: preserve the declared review/promotion boundaries, including the index.

    A matching index alone is insufficient: deleting a gate from both copies must
    still fail. These are pending gates, not records of approval.
    """
    scopes = {
        "D-09": {("T-CT-05", "merge")},
        "D-10": {("T-CT-05", "merge")},
        "D-15": {("T-CT-03", "merge"), ("T-CT-08", "merge"), ("T-MB-01", "merge")},
        "O03": {("T-KN-05", "release"), ("T-KN-08", "release")},
    }
    problems = []
    for gate, expected in scopes.items():
        actual = {(t["id"], stage) for t in registry.get("tasks", [])
                  for stage, gates in (t.get("decision_gates") or {}).items()
                  if isinstance(gates, list) and gate in gates}
        if actual != expected:
            problems.append(f"{gate}: task scope {sorted(actual)} != {sorted(expected)}")
        index = registry.get("decision_index", {}).get(gate)
        expected_index = {stage: sorted(tid for tid, s in expected if s == stage)
                          for stage in ("start", "real_data", "merge", "release")}
        index_fields = expected_index.keys() | {"status", "decided_by", "record_ref"}
        if (not isinstance(index, dict) or set(index) != index_fields
                or any(not isinstance(index[stage], list)
                       or sorted(index[stage]) != ids for stage, ids in expected_index.items())):
            problems.append(f"{gate}: decision_index does not match required scope")
    return problems


def ancestors(tasks, tid, memo=None):
    memo = {} if memo is None else memo
    if tid in memo:
        return memo[tid]
    memo[tid] = set()
    out = set()
    for p in tasks[tid].get("prereq_tasks", []):
        if p in tasks:
            out |= {p} | ancestors(tasks, p, memo)
    memo[tid] = out
    return out


def repo_crates(repo):
    out = {}
    for cargo in glob.glob(os.path.join(repo, "**", "Cargo.toml"), recursive=True):
        if "/target/" in cargo:
            continue
        m = re.search(r'^\s*name\s*=\s*"([^"]+)"', open(cargo, encoding="utf-8").read(), re.M)
        if m:
            out[m.group(1)] = os.path.relpath(os.path.dirname(cargo), repo)
    return out


def produced_by(tasks, ref):
    """ref(crate:x / path:p)를 만드는 과제들."""
    kind, _, val = ref.partition(":")
    hits = set()
    for tid, t in tasks.items():
        for p in t.get("produces", []):
            pk, _, pv = p.partition(":")
            if pk != kind:
                continue
            if kind == "path" and (overlap(pv, val)):
                hits.add(tid)
            elif pv == val:
                hits.add(tid)
    return hits


def guess_crate_owner(tasks, crate):
    """구 형식(produces 없음)용 근사: onjeon-<x> 크레이트는 services/<x> 또는 packages/<x>를 허용 경로 루트로 가진 과제가 만든다."""
    short = crate.replace("onjeon-", "")
    roots = {f"services/{short}/**", f"packages/{short}/**", f"services/{short.replace('-', '_')}/**", f"packages/{short.replace('-', '_')}/**"}
    return {tid for tid, t in tasks.items() if roots & set(t.get("allowed_paths", []))}


def noop_events_of(D):
    return [e if isinstance(e, str) else e.get("event", "") for e in D.get("noop_events", [])]


# 공용 manifest·lockfile 이름. G17은 Cargo만 보던 것을 npm·Flutter·Python까지 넓힌다
# (audit9-spec-check-blind-spots). 저장소에 이미 있는 파일과, 아직 만들어지지 않았지만
# 과제가 allowed_paths에 명시한 파일을 함께 본다.
SHARED_MANIFEST_NAMES = frozenset({
    "Cargo.toml", "Cargo.lock", "package.json", "package-lock.json", "pnpm-lock.yaml",
    "yarn.lock", "pubspec.yaml", "pubspec.lock", "pyproject.toml", "poetry.lock",
    "go.mod", "go.sum",
})
# 로컬 빌드 산출물과 설치된 의존성의 manifest는 저장소 공용 파일이 아니다.
MANIFEST_SKIP_DIRS = frozenset({
    ".dart_tool", ".git", ".next", ".venv", "build", "dist", "node_modules", "target",
})


def shared_manifest_paths(repo, tasks):
    """저장소의 공용 manifest·lockfile 경로(상대·슬래시)와 과제가 명시한 미생성 경로."""
    out = set()
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in MANIFEST_SKIP_DIRS]
        for name in files:
            if name in SHARED_MANIFEST_NAMES:
                out.add(os.path.relpath(os.path.join(root, name), repo).replace(os.sep, "/"))
    for t in tasks.values():
        for a in t.get("allowed_paths", []):
            if os.path.basename(a) in SHARED_MANIFEST_NAMES and not any(c in a for c in "*?["):
                out.add(a)
    return sorted(out)


def path_locked(path, patterns):
    """path가 conflict_paths 항목 중 하나와 같거나 그 glob에 맞는가."""
    return any(path == p or fnmatch.fnmatch(path, p) for p in patterns)


# ---------- 전이 행의 구조화 조건(코어가 읽는 것만) ----------
COND_START = {"field": "task.decision_gates.start", "op": "subset_of", "value": "task_state.decisions_recorded"}
COND_PREREQ = {"field": "prereq_tasks_in(post_merge_states)", "op": "==", "value": True}
MERGE_FIELD, MERGE_VALUE = "task.decision_gates.merge", "task_state.decisions_recorded"
GUARD_COND = {"field": "lease_guards", "op": "all_pass", "value": True}


def preds(row):
    """행의 cond 술어(any/all 묶음은 펼친다). when은 보지 않는다."""
    out, stack = [], list(row.get("cond") or [])
    while stack:
        p = stack.pop(0)
        if not isinstance(p, dict):
            continue
        if p.get("field") in ("any", "all") and isinstance(p.get("value"), list):
            stack.extend(p["value"])
        else:
            out.append(p)
    return out


def top_preds(row):
    """모두 참이어야 하는 술어(any 안의 것은 빠진다)."""
    return [p for p in row.get("cond") or [] if isinstance(p, dict) and p.get("field") not in ("any", "all")]


def has_pred(row, field, op, value, top=True):
    return any(p.get("field") == field and p.get("op") == op and p.get("value") == value for p in (top_preds(row) if top else preds(row)))


def effect_ids(row):
    return [e.get("id") if isinstance(e, dict) else e for e in row.get("side_effects") or []]


def issue_reason(row):
    for e in row.get("side_effects") or []:
        if isinstance(e, dict) and e.get("id") == "issue_lease":
            return (e.get("args") or {}).get("reason")
    return None


def lease_issuing_rows(tr):
    """임대를 발급하는 전이 전부: issue_lease 부수 효과가 있거나, leased로 가거나, 사건이 lease_granted인 행
    (building→building 재시도·ci_failed/changes_requested→building 재임대 포함)."""
    return [x for x in tr if "issue_lease" in effect_ids(x) or x.get("to") == "leased" or x.get("event") == "lease_granted"]


def row_name(x):
    return f"{x.get('from')}→{x.get('to')} ({x.get('event')})"


def integration_rows(repo):
    """설계통합안 §2.1~§2.9 표의 기능 행 이름."""
    with open(os.path.join(repo, "docs/blueprint/proposals/설계통합안_검토본.md"), encoding="utf-8") as f:
        text = f.read()
    rows, sec, header_next = [], None, False
    for line in text.splitlines():
        m = re.match(r"^### (2\.\d+)\b", line)
        if m:
            sec = m.group(1) if m.group(1) != "2.10" else None
            header_next = True
            continue
        if line.startswith("## ") and not line.startswith("## 2."):
            sec = None
        if not sec or not line.startswith("|"):
            if not line.startswith("|"):
                header_next = True
            continue
        if re.match(r"^\|\s*-{3}", line):
            continue
        if header_next:
            header_next = False
            continue
        rows.append(f"{sec} {line.split('|')[1].strip()}")
    return rows


# ---------- 검사 ----------
def run(repo, T=None, D=None):
    T = load("tasks.json") if T is None else T
    D = load("daemon_rules.json") if D is None else D
    tasks = {t["id"]: t for t in T["tasks"]}
    new_schema = all("produces" in t for t in tasks.values())

    # G1 그래프
    missing = [(tid, p) for tid, t in tasks.items() for p in t.get("prereq_tasks", []) if p not in tasks]
    cyc = [tid for tid in tasks if tid in ancestors(tasks, tid, {})]
    check("—", "G1 선행 과제 존재·순환 없음", not missing and not cyc, f"없는 선행 {missing[:5]} · 순환 {cyc[:5]}")

    # G2 시험·입력이 아직 만들어지지 않은 산출물에 의존하지 않는다(F03)
    crates = repo_crates(repo)
    bad = []
    for tid, t in tasks.items():
        anc = ancestors(tasks, tid, {})
        refs = set(t.get("consumes", []))
        for cmd in t.get("tests", []):
            for c in re.findall(r"cargo test[^&;|]*?-p\s+([A-Za-z0-9_-]+)", cmd):
                refs.add("crate:" + c)
        for ref in refs:
            kind, _, val = ref.partition(":")
            if kind == "crate" and val in crates:
                continue  # 이미 저장소에 있음
            if kind == "path" and glob.glob(os.path.join(repo, val), recursive=True):
                continue
            owners = produced_by(tasks, ref) if new_schema else (guess_crate_owner(tasks, val) if kind == "crate" else set())
            if not owners:
                bad.append(f"{tid}: {ref} 를 만드는 과제가 없음")
            elif tid not in owners and not (owners & anc):
                bad.append(f"{tid}: {ref} 는 {sorted(owners)} 가 만드는데 선행이 아님")
    check("order", "G2 시험이 선행 과제의 산출물만 쓴다", not bad, bad[:10])

    # G3 허용·금지 경로 충돌(F04). 넓은 허용 안의 좁은 금지(예: infra/** 중 infra/r2/jobs/**)는 예외 지정이라 충돌이 아니다.
    #    허용 경로 전체가 금지 경로 안에 들어가면(허용이 무의미) 충돌이다.
    bad = []
    for tid, t in tasks.items():
        for a in t.get("allowed_paths", []):
            for f in t.get("forbidden_paths", []):
                if a == f or fnmatch.fnmatch(sample(a), f):
                    bad.append(f"{tid}: 허용 {a} ↔ 금지 {f}")
    check("perm", "G3 같은 과제의 허용·금지 경로가 겹치지 않음", not bad, bad[:10])

    # G4 최종 관문이 모든 제품 과제와 모든 기능 행을 덮는다(F06)
    finals = [tid for tid, t in tasks.items() if t.get("final_gate")]
    if not finals:
        sinks = [tid for tid in tasks if not any(tid in t.get("prereq_tasks", []) for t in tasks.values())]
        check("final", "G4a 최종 관문 과제가 하나로 지정됨(final_gate)", False, f"final_gate 없음. 아무도 의존하지 않는 과제 {len(sinks)}개: {sinks[:12]}")
        final = "T-OP-08" if "T-OP-08" in tasks else (sinks[0] if sinks else None)
    else:
        check("final", "G4a 최종 관문 과제가 하나로 지정됨(final_gate)", len(finals) == 1, finals)
        final = finals[0]
    final_ancestors = ancestors(tasks, final, {}) if final else set()
    if final:
        outside = set(tasks) - final_ancestors - {final}
        # T-DT-08 produces fixture evidence only. It must stay disconnected
        # from product work and from the two daemon tasks used for axis 5.
        pilot = tasks.get("T-DT-08", {})
        isolated = (pilot.get("prereq_tasks") == [] and pilot.get("features") == []
                    and all("T-DT-08" not in t.get("prereq_tasks", []) for t in tasks.values()))
        expected = DAEMON_RECORD_TASKS | {"T-DT-08"}
        check("final", "G4b 최종 관문 선행 밖에는 축 5의 두 데몬 과제와 독립 오프라인 파일럿만 있음",
              outside == expected and isolated,
              {"선행에서 빠진 제품 과제": sorted(outside - expected), "실제 선행 밖": sorted(outside),
               "T-DT-08 독립": isolated})
    rows = integration_rows(repo)
    reg = T.get("feature_registry", [])
    covered = {r for f in reg for r in f.get("covers", [])}
    miss = [r for r in rows if r not in covered]
    # 행을 하나도 못 읽으면(제목·표 형식이 바뀌어 정규식이 안 맞으면) 미매핑 0개로 통과하지 않는다(audit2-spec-check-vacuous)
    check("final", "G4c 통합안 §2 기능 행이 전부 feature_registry에 매핑됨(읽은 행·기능 1개 이상)", bool(rows) and bool(reg) and not miss,
          f"행 {len(rows)}개·기능 {len(reg)}개 중 미매핑 {len(miss)}: {miss[:12]}")
    if reg and final:
        anc = final_ancestors | {final}
        bad = [f["id"] for f in reg if not f.get("tasks") or not set(f["tasks"]) <= anc or not set(f["tasks"]) <= set(tasks)]
        check("final", "G4d 각 기능의 과제가 최종 관문의 선행에 있음", not bad, bad[:12])

    # G5 결정 차단: 문서(병합만)와 JSON의 일치(F10)
    tr = D.get("transitions", [])
    start_tr = [x for x in tr if x.get("from") == "blocked" and x.get("to") == "queued"]
    # 판정은 cond 술어로만 한다. when 문장은 코어가 읽지 않는다(audit2-spec-check-reads-prose-when).
    uses_all = [row_name(x) for x in start_tr if any("prereq_decisions" in json.dumps(p, ensure_ascii=False) or p.get("field") == MERGE_FIELD for p in preds(x))]
    has_gates = all("decision_gates" in t for t in tasks.values())
    check("gates", "G5a 과제가 시작 차단과 병합 차단을 따로 적음(decision_gates)", has_gates, "decision_gates 없는 과제 " + str([tid for tid, t in tasks.items() if "decision_gates" not in t][:8]))
    no_start = [row_name(x) for x in start_tr if not has_pred(x, **COND_START)]
    check("gates", "G5b 시작 전이(blocked→queued)의 cond가 decision_gates.start만 본다(task.decision_gates.start subset_of task_state.decisions_recorded, 병합 관문·prereq_decisions 없음)",
          bool(start_tr) and not uses_all and not no_start, {"시작 관문 cond 없는 전이": no_start, "다른 관문을 보는 전이": uses_all, "전이 수": len(start_tr)})
    # 병합 관문: 승인·감리를 마치고 merge_wait로 들어가는 행과 merge_wait 사유 갱신 행. 감리·리뷰어 부재로 기다리는 행(사유가 관문이 아님)은 뺀다.
    merge_tr = [x for x in tr if x.get("to") == "merge_wait" and (x.get("from") in ("review_approved", "audit_pending") or x.get("from") == "merge_wait")
                and x.get("event") not in ("auditor_unavailable", "reviewer_unavailable")]
    merge_ops = {row_name(x): sorted({p["op"] for p in top_preds(x) if p.get("field") == MERGE_FIELD and p.get("value") == MERGE_VALUE}) for x in merge_tr}
    no_merge = [n for n, ops in merge_ops.items() if len(ops) != 1 or ops[0] not in ("subset_of", "not_subset_of")]
    sides = {ops[0] for ops in merge_ops.values() if len(ops) == 1}
    check("gates", "G5c 병합 대기 전이(review_approved·audit_pending→merge_wait, 사유 갱신)의 cond가 decision_gates.merge를 본다(기록됨 subset_of·미기록 not_subset_of 둘 다)",
          bool(merge_tr) and not no_merge and {"subset_of", "not_subset_of"} <= sides, {"병합 관문 cond 없는 전이": no_merge, "전이별 op": merge_ops})

    scope_problems = decision_scope_problems(T)
    check("gates", "G5d D-09·D-10·D-15·O03의 과제 범위와 decision_index 일치",
          not scope_problems, scope_problems)

    # G6 병합 뒤 상태(F12)
    post = set(D.get("post_merge_states", []))
    reach, frontier = {"merged"}, ["merged"]
    while frontier:
        s = frontier.pop()
        for x in tr:
            if x.get("from") == s and x.get("to") not in reach and x.get("to") not in ("returned", "cancelled"):
                reach.add(x["to"]); frontier.append(x["to"])
    eq_merged = [row_name(x) for x in start_tr if any(p.get("value") == "merged" or p.get("value") == ["merged"] for p in preds(x))]
    no_post = [row_name(x) for x in start_tr if not has_pred(x, **COND_PREREQ)]
    check("postmerge", "G6a post_merge_states가 merged에서 닿는 상태를 전부 포함", post and reach <= post, f"닿는 상태 {sorted(reach)} · 선언 {sorted(post)}")
    check("postmerge", "G6b 선행 충족을 '==merged'가 아니라 post_merge_states로 판정(cond prereq_tasks_in(post_merge_states) == true)", bool(start_tr) and not eq_merged and not no_post,
          {"merged와 같음을 보는 전이": eq_merged, "post_merge_states cond 없는 전이": no_post})

    # G7 대기·복구 경로(F06)
    def has(frm, event=None, to=None):
        for x in tr:
            if x.get("from") not in (frm, "*"):
                continue
            if event and x.get("event") != event:
                continue
            if to and x.get("to") not in to:
                continue
            return True
        return False
    need = [
        ("merge_wait", "reviewer_available", {"review_pending", "review_in_progress"}, "리뷰어 복귀 → 리뷰 재개"),
        ("merge_wait", "auditor_available", {"audit_pending"}, "감리 담당 복귀 → 감리 재개"),
        ("merge_wait", "decision_recorded", None, "결정 기록 → 병합 대기 사유 갱신"),
        ("merge_wait", "head_sha_changed", {"pr_open", "review_pending"}, "병합 대기 중 코드 변경 → 승인 무효·재리뷰"),
        ("audit_pending", "head_sha_changed", {"pr_open", "review_pending"}, "감리 대기 중 코드 변경 → 재리뷰"),
        ("review_in_progress", "head_sha_changed", {"pr_open", "review_pending"}, "리뷰 중 코드 변경 → 재리뷰"),
        ("review_approved", "head_sha_changed", {"pr_open", "review_pending"}, "승인 뒤 코드 변경 → 재리뷰"),
        ("blocked", "prereqs_satisfied", {"queued"}, "선행 충족(이미 완료된 선행 포함) → 시작 가능"),
    ]
    miss = [label for frm, ev, to, label in need if not has(frm, ev, to)]
    check("wait", "G7a 대기·복구 전이(event 필드 기준)", not miss, miss)
    live = [s for s in D.get("states", {}) if s not in ("done", "cancelled")]
    dead = sorted({s for s in live if not any(x.get("from") in (s, "*") and x.get("to") != "returned" for x in tr if x.get("from") != "*")})
    # 상태나 전이가 비면 막힌 상태 0개로 통과하지 않는다(audit2-spec-check-vacuous)
    check("wait", "G7b 종료가 아닌 상태마다 반송 외의 나가는 전이가 있음(종료 아닌 상태·전이 1개 이상)", bool(live) and bool(tr) and not dead,
          {"나가는 전이 없는 상태": dead, "종료 아닌 상태 수": len(live), "전이 수": len(tr)})

    # G8 늦은 쓰기 차단(F07)
    conc = D.get("concurrency", {})
    fen = conc.get("fencing") or {}
    need_at = {"push", "pr_update", "result_accept"}
    need_end = {"terminate_process", "revoke_write_credential"}
    ok = bool(fen.get("token")) and need_at <= set(fen.get("checked_at", [])) and need_end <= set(fen.get("on_lease_end", [])) and bool(conc.get("isolation"))
    check("latewrite", "G8 임대 펜싱 토큰·격리·만료 시 프로세스 종료와 쓰기 권한 회수", ok, {"fencing": fen or "없음", "isolation": conc.get("isolation", "없음")})

    # G9 전환 신호는 모델 제공자 출처만(F11)
    bad = []
    allowed_src = {"provider_http_response", "runner_exit_code", "runner_auth_probe", "runner_version_probe"}
    sigs = D.get("switch_policy", {}).get("allowed_switch_signals", [])
    n_det = 0
    for sig in sigs:
        if not sig.get("detect"):
            bad.append(f"{sig.get('id')}: 판정 규칙(detect) 없음")  # 규칙이 없으면 출처를 볼 것도 없어 통과하던 경우
        for det in sig.get("detect", []):
            n_det += 1
            if not isinstance(det, dict):
                bad.append(f"{sig['id']}: 구조 없는 문자열 규칙 '{det}'")
                continue
            if det.get("source") not in allowed_src:
                bad.append(f"{sig['id']}: 출처 {det.get('source')}")
            if det.get("source") == "provider_http_response" and det.get("scope") != "model_provider":
                bad.append(f"{sig['id']}: HTTP 규칙의 범위가 모델 제공자로 한정되지 않음")
    check("switch", "G9 전환 신호가 모델 제공자 응답·실행기 종료 코드로만 판정(신호·판정 규칙 1개 이상)", bool(sigs) and n_det > 0 and not bad,
          {"문제": bad[:10], "신호 수": len(sigs), "판정 규칙 수": n_det})

    # G10 CI가 이 검사와 온톨로지 검사를 실행(보고 정확성)
    wf = "".join(open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(repo, ".github/workflows/*.yml")))
    check("ci", "G10 CI가 spec_check.py와 ontology_check.py를 실행", "spec_check.py" in wf and "ontology_check.py" in wf, "워크플로에서 찾음" if "spec_check.py" in wf else "워크플로에 없음")

    # G11 문서 대조(텍스트 존재 검사: 의미 검토가 아님)
    c02 = read("02_구현계약.md")
    regress = re.search(r"원본 해시\s*\+\s*문서 역할", c02)
    check("edition", "G11a 02가 약관 판을 '원본 해시 + 문서 역할'로 정의하지 않음", not regress, regress.group(0) if regress else "없음", kind="존재 검사")
    check("edition", "G11b 02가 원본·구획·본문 판·계열을 나눔", all(w in c02 for w in ("DocumentSegment", "TermsEdition", "TermsLineage")), "", kind="존재 검사")
    check("release", "G11c 02가 릴리스를 구성원 목록+내용 해시로 고정", "구성원 목록" in c02 and "내용 해시" in c02, "", kind="존재 검사")
    req = {"need-criteria-versioned": "needcrit", "need-result-reasons": "needcrit", "uncertainty-partial-hold": "partial",
           "release-frozen-members": "release", "decision-gate-merge-only": "gates", "stale-approval-invalidated": "wait",
           "late-write-fenced": "latewrite", "provider-scoped-switch": "switch", "post-merge-prereq": "postmerge",
           "release-referenced-nodes-frozen": "release", "release-usage-restriction-separate": "release",
           "edition-not-auto-by-fingerprint": "edition", "edition-composition-annex": "edition",
           "need-criteria-service-gate": "needcrit",
           "release-future-supersedes-frozen": "release", "edition-integrated-vs-separate-file": "edition",
           "edition-repack-same": "edition", "edition-one-rider-revised-in-integrated": "edition",
           "partial-hold-independent-contract-kept": "partial", "no-completeness-from-equal-candidates": "partial",
           "bootstrap-clean-main": "order", "release-readiness-rejects-incomplete": "final",
           "event-duplicate-noop": "wait", "event-out-of-order": "wait", "docs-pr-complete": "wait",
           "eleventh-pr-audit": "wait", "mis-merge-not-done": "wait",
           "usage-recorded-not-capped": "latewrite", "hard-stop-heartbeating-job": "latewrite",
           "switch-negative-test-output": "switch", "switch-negative-third-party-http": "switch",
           "d02-mock-start-allowed": "gates", "r2-local-work-allowed": "gates",
           "need-flow-keep-addnone-hold-reviewadd": "needcrit",
           "profile-historical-vs-service": "consistency",
           "edition-bundle-split-files": "edition", "edition-annex-missing-unconfirmed": "edition",
           "edition-ocr-normalization": "edition", "edition-annex-content-changed": "edition",
           "input-link-other-company": "link", "input-link-other-edition": "link",
           "input-link-multiple-candidates": "link", "input-link-order-independent": "link",
           "late-result-no-state-change": "latewrite", "lease-guards-all-paths": "latewrite",
           "envelope-permission-rejects-missing": "gates", "price-raw-kept-comparison-gated": "consistency",
           "reason-evidence-by-kind": "consistency",
           "handoff-quiescent-before-preserve": "latewrite", "retry-new-idempotency-key": "latewrite",
           "duplicate-delivery-noop": "latewrite", "input-link-multi-edition-config": "link",
           "input-link-unknown-scope-hold": "link", "input-link-unrelated-rider-allowed": "link", "input-link-competing-editions-hold": "link",
           "preserve-manifest-same-function": "latewrite", "preserve-failure-recoverable-stop": "latewrite",
           "daemon-restart-during-handoff": "latewrite", "envelope-id-distinct-events": "latewrite", "lease-issue-atomic-single-owner": "latewrite"}
    have = {x for t in tasks.values() for x in t.get("required_test_ids", [])}
    # 09 §6 제품 목적 시험 ID도 같은 G12 등록 검사를 받는다(이전에는 02 계약 쪽 ID만 봤다).
    req.update(PURPOSE_TEST_IDS)
    for rid, fid in req.items():
        check(fid, f"G12 필수 시험 ID '{rid}'를 가진 과제가 있음", rid in have, "", kind="존재 검사")
    # G12c: 정적 목록과 09 §6 원문이 어긋나거나 §6 ID가 등록되지 않으면 실패한다.
    try:
        t09six = read("09_제품목적_대응표.md").split("## 6.", 1)[1].split("## 7.", 1)[0]
    except (OSError, UnicodeError, IndexError):
        t09six = ""
    ids09six = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`", t09six))
    unregistered09 = sorted(ids09six - have)
    drift09 = sorted(set(PURPOSE_TEST_IDS) ^ ids09six)
    check("trace", "G12c 09 §6 시험 ID가 G12 목록과 같고 모두 과제 필수 목록에 등록됨(§6 ID 1개 이상)",
          bool(ids09six) and not drift09 and not unregistered09,
          {"09 §6 ID 수": len(ids09six), "목록 차이": drift09, "미등록": unregistered09})
    # G12b: T-OP-00 IDs must name actual registered scenario functions, not just task fields.
    cov = daemon_test_coverage(repo, tasks.get("T-OP-00", {}).get("required_test_ids", []))
    ok = cov["required_count"] > 0 and cov["fixture_matches"] and not any(
        cov[k] for k in ("missing", "unlisted", "repeated", "repeated_required", "repeated_scenarios", "errors"))
    check("latewrite", "G12b T-OP-00 필수 시험 ID마다 등록된 시나리오 함수가 있고 모의 목록과 일치", ok, cov)
    # G12d checks the contract. Suites run separately at task completion.
    product_problems = product_test_contract_problems(tasks)
    check("ci", "G12d 과제별 필수 시험 ID와 설명·실행 명령·완료 기준·등록 경로 일치",
          not product_problems, product_problems)
    # G14 실제 실행기 검증 과제가 모의 검증(dry-run)과 분리되어 있다(추가 기준 5)
    real = [t for t in tasks.values() if t.get("verification_kind") == "real_executor"]
    mock = [t for t in tasks.values() if t.get("verification_kind") == "dry_run"]
    need_real = {"late-write-fenced", "late-result-rejected", "resume-after-interrupt", "duplicate-run-prevented"}
    ok = bool(real) and bool(mock) and not ({t["id"] for t in real} & {t["id"] for t in mock}) and need_real <= {x for t in real for x in t.get("required_test_ids", [])}
    check("latewrite", "G14 실제 실행기 검증 과제(verification_kind=real_executor)가 dry-run 과제와 분리되고 중단·재개·늦은 결과·중복 실행 시험을 가짐", ok,
          f"real {[t['id'] for t in real]} · dry_run {[t['id'] for t in mock]} · 빠진 시험 {sorted(need_real - {x for t in real for x in t.get('required_test_ids', [])})}", kind="존재 검사")
    # G15 안전장치의 검증 상태를 '검증됨'으로 주장하지 않는다(실제 실행기 검증 전)
    claims = [k for k, v in (D.get("safety_verification_status") or {}).items() if v not in ("specified", "dry_run_target", "real_executor_required")]
    check("latewrite", "G15 daemon_rules.safety_verification_status가 있고 어느 장치도 '검증됨'이 아님", bool(D.get("safety_verification_status")) and not claims, claims or "상태 표 없음" if not D.get("safety_verification_status") else claims)
    # G16 대응표: 지적마다 변경 위치·시험 종류·증명 범위·미검증
    try:
        t07 = read("07_수정대응표.md")
    except FileNotFoundError:
        t07 = ""
    heads = ("변경 위치", "시험 종류", "증명 범위", "미검증")
    missing_labels = [lab for key, (lab, _) in LABELS.items() if key != "—" and lab not in t07]
    check("ci", "G16 07_수정대응표.md가 지적마다 변경 위치·시험 종류·증명 범위·미검증 칸을 가짐", t07 and all(h in t07 for h in heads) and not missing_labels,
          f"없는 칸 {[h for h in heads if h not in t07]} · 없는 지적 {missing_labels}", kind="존재 검사")
    # ---- 상세 검토서 대조로 추가한 검사(2026-10-12) ----
    # F05 공용 manifest·lockfile 잠금, 산출물 경로가 허용 경로 안
    shared = shared_manifest_paths(repo, tasks)
    bad = []
    for tid, t in tasks.items():
        allowed, conflicts = t.get("allowed_paths", []), t.get("conflict_paths", [])
        for f in shared:
            if any(f == a or fnmatch.fnmatch(f, a) for a in allowed) and not path_locked(f, conflicts):
                bad.append(f"{tid}: {f} 수정 권한이 있는데 conflict_paths에 없음")
    check("perm", f"G17 공용 manifest·lockfile(Cargo·npm·Flutter·Python 등)을 고치는 과제가 그 파일을 잠근다(검사한 파일 {len(shared)}개)",
          bool(shared) and not bad, {"문제": bad[:10], "검사한 파일 수": len(shared)})
    bad = []
    for tid, t in tasks.items():
        for ref in t.get("produces", []):
            k, _, v = ref.partition(":")
            if k == "path" and not any(overlap(v, a) and (fnmatch.fnmatch(sample(v), a) or v == a) for a in t.get("allowed_paths", [])):
                bad.append(f"{tid}: 산출물 {v} 가 허용 경로 밖")
    check("perm", "G18 각 과제의 산출물 경로가 그 과제의 허용 경로 안", not bad, bad[:10])
    # F04 공통 완료 기준 중 다른 과제가 만드는 도구에 기대는 것은 적용 시점(applies_after)을 가진다
    staged_words = ("누출", "비노출", "스켈레톤")
    bad = [c for c in T.get("common_done_criteria", []) if isinstance(c, str) and any(w in c for w in staged_words)]
    bad += [c.get("text") for c in T.get("common_done_criteria", []) if isinstance(c, dict) and c.get("applies_after") not in tasks]
    check("order", "G19 도구에 기대는 공통 완료 기준이 그 도구를 만드는 과제 이후에만 적용됨(applies_after)", not bad, bad[:5])
    # F06 출시 요구마다 필수 과제·실제 데이터 증거·수락 시험, 제외는 승인된 범위 결정으로만.
    # 예전에는 필드가 truthy한지만 봤다. 이제 증거가 관찰 가능한 산출물·실행을 가리키는지,
    # 픽스처·시험 전용·미확보 사유만으로 완료를 주장하지 않는지, 과제·수락 시험의 형식이
    # 맞는지 확인한다(audit9-spec-check-blind-spots).
    bad = []
    for f in reg:
        fid = f.get("id")
        if f.get("excluded"):
            scope = f.get("scope_decision")
            if not isinstance(scope, str) or not scope.strip() or NON_EVIDENCE_CLAIM.search(scope):
                bad.append(f"{fid}: 제외인데 승인된 범위 결정 근거가 없거나 형식이 아님")
            continue
        problems = []
        feature_tasks = f.get("tasks")
        if not isinstance(feature_tasks, list) or not feature_tasks or any(
                not isinstance(tid, str) or tid not in tasks for tid in feature_tasks):
            problems.append("tasks(실재 과제 목록)")
        evidence = f.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            problems.append("evidence(비어 있지 않은 문자열)")
        elif not EVIDENCE_ARTIFACT.search(evidence):
            problems.append("evidence(관찰 가능한 산출물·실행)")
        elif NON_EVIDENCE_CLAIM.search(evidence):
            problems.append("evidence(픽스처·미확보 사유만으로는 불가)")
        tests = f.get("acceptance_tests")
        if not isinstance(tests, list) or not tests or any(not isinstance(x, str) or not x.strip() for x in tests):
            problems.append("acceptance_tests(비어 있지 않은 문자열 목록)")
        if problems:
            bad.append(f"{fid}: " + " · ".join(problems))
    check("final", "G20 feature_registry 항목마다 필수 과제·관찰 가능한 실제 증거·수락 시험(제외는 승인된 범위 결정 근거)",
          reg and not bad, {"문제": bad[:10], "기능 수": len(reg)}, kind="존재 검사")
    # F07 명시적 no-op, 문서 PR 완료, 잘못된 병합은 완료가 아님
    noop = D.get("noop_events", [])
    check("wait", "G21 명시적 no-op 사건 목록(중복·대기 알림)", bool(noop), noop or "없음")
    # 문서 PR 완료: merged→done 행이 cond event.docs_only == true를 갖고, 같은 (from, event)의 다른 행은 모두 그 반대(!= true)여야
    # 코어가 그 행을 고를 수 있다(앞의 cond 없는 행이 언제나 먼저 이긴다). 사건 페이로드도 docs_only를 실어야 한다.
    payloads = ((D.get("core_contract") or {}).get("events_in") or {}).get("payloads") or {}
    docs_done, docs_bad = [], []
    for x in tr:
        if x.get("from") != "merged" or x.get("to") != "done" or not has_pred(x, "event.docs_only", "==", True):
            continue
        rivals = [y for y in tr if y is not x and y.get("event") == x.get("event") and y.get("from") in ("merged", "*")]
        bad = [row_name(y) for y in rivals if not has_pred(y, "event.docs_only", "!=", True)]
        if "docs_only" not in (payloads.get(x.get("event")) or []):
            bad.append(f"events_in.payloads.{x.get('event')}에 docs_only 없음")
        (docs_bad if bad else docs_done).append(x.get("event"))
        docs_bad.extend(bad)
    check("wait", "G22 문서 PR의 병합 뒤 완료 전이(cond event.docs_only == true, 같은 사건의 다른 행은 != true, 페이로드에 docs_only)", bool(docs_done) and not docs_bad,
          {"완료 전이 사건": docs_done or "없음", "코어가 고를 수 없는 이유": docs_bad})
    bad_merge = [x for x in tr if x.get("event") == "merged_without_valid_approval"]
    check("wait", "G23 유효한 승인 없이 병합된 사실은 기록하되 done으로 가지 않음", bad_merge and all(x.get("to") != "done" for x in bad_merge), [(x.get("from"), x.get("to")) for x in bad_merge] or "없음")
    # F09 전환 신호의 출처·attempt·호출 ID 검증
    val = set(D.get("switch_policy", {}).get("signal_validation", []))
    check("switch", "G24 전환 신호가 source·attempt·call_id를 검증", {"source", "attempt", "call_id"} <= val, sorted(val) or "없음")
    # F10 착수·실데이터 접근·병합·출시 조건을 따로
    keys = {"start", "real_data", "merge", "release"}
    bad = [tid for tid, t in tasks.items() if not keys <= set((t.get("decision_gates") or {}).keys())]
    check("gates", "G25 decision_gates가 start·real_data·merge·release를 따로 가짐", not bad, bad[:8])
    # F12 제약 목록 단일화, 시험 프로필 분리
    with open(os.path.join(repo, "docs/blueprint/proposals/온톨로지/tbox.json"), encoding="utf-8") as f:
        tb = json.load(f)
    kmax = max((int(k["id"][1:]) for k in tb.get("constraints", [])), default=0)
    texts = {n: read(n) for n in ("01_코드설계.md", "02_구현계약.md", "03_작업명세.md", "06_검토사항_점검.md")}
    texts["tasks.json"] = json.dumps(T, ensure_ascii=False)
    # 물결표 밖의 구분자(–·-·～ 등)로 쓴 범위도 센다. 표기를 하나도 못 찾거나 T-box 제약이 없으면 통과하지 않는다(audit2-spec-check-vacuous)
    found = [(n, int(m)) for n, tx in texts.items() for m in re.findall(r"K1\s*[~～〜\-–—]\s*K(\d+)", tx)]
    stale = sorted({f"{n}: K1~K{m}" for n, m in found if m != kmax})
    check("consistency", f"G26 제약 범위 표기가 T-box(K1~K{kmax})와 같음(T-box 제약·범위 표기 1개 이상)", kmax > 0 and bool(found) and not stale,
          {"다른 표기": stale[:8], "찾은 표기 수": len(found), "T-box 제약 수": len(tb.get("constraints", []))})
    prof = T.get("test_profiles", {})
    check("consistency", "G27 시험 프로필이 역사적 사례(historical_fixture)와 서비스 적합성(service_conformance)으로 나뉨", {"historical_fixture", "service_conformance"} <= set(prof), sorted(prof) or "없음")
    c02 = read("02_구현계약.md")
    check("consistency", "G28 02가 주장 종류별 근거 정책과 가격 관측의 보존·비교 자격 분리를 둠", "근거 정책" in c02 and "비교 자격" in c02, "", kind="존재 검사")
    # U-05(2026-10-13) 비용 정책: 비용 상한 없음, 사용량 기록은 유지, 비용 누적으로 멈추지 않음
    blob_d = json.dumps({k: v for k, v in D.items() if not k.startswith("_")}, ensure_ascii=False)
    be = D.get("budget_enforcement") or D.get("usage_recording") or {}
    cap_words = re.findall(r"max_cost_units|월 총비용 상한|월 총 비용 상한|예산 소진|budget_exhausted|cost_cap", blob_d)
    ok = not cap_words and bool(D.get("usage_recording")) and not any("예산" in (r.get("when") or "") or "비용" in (r.get("when") or "") for r in D.get("return_codes", []))
    check("latewrite", "G46 [U-05] 비용 상한·예산 소진 정지가 규칙에 없고 사용량 기록(usage_recording)은 있음", ok, {"남은 비용 상한 표현": sorted(set(cap_words)), "usage_recording": bool(D.get("usage_recording"))})
    # 진행 지시(2026-10-13) 제품 목적 대응표: 목적 → 소비자 기능 → 데이터·레이블 → 트윈 → 화면 → 작업 → 완료 증거
    try:
        t09 = read("09_제품목적_대응표.md")
    except FileNotFoundError:
        t09 = ""
    cols = ("제품 목적", "소비자 기능", "데이터", "트윈", "화면", "구현 작업", "완료 증거")
    ids09 = set(re.findall(r"T-[A-Z]{2}-\d{2}", t09))
    unknown = sorted(i for i in ids09 if i not in tasks)
    # Daemon IDs may occur in reporting notes. Every task cited in a product row must still be upstream.
    purpose_rows = re.findall(r"^\s*\|\s*P\d+\s*\|[^\n]*", t09, re.M)
    row_tasks = set(re.findall(r"T-[A-Z]{2}-\d{2}", "\n".join(purpose_rows)))
    product_refs = ((ids09 - DAEMON_RECORD_TASKS) | row_tasks) - {final}
    outside = sorted(product_refs - final_ancestors)
    musts = ("미확보 사유", "종합점수", "결과를 바꾸는 조건")
    ok = t09 and all(c in t09 for c in cols) and row_tasks and not unknown and not outside and all(m in t09 for m in musts)
    check("trace", "G47 09_제품목적_대응표: 칸 7개, 과제 ID가 실재하고 제품 과제는 최종 관문 선행 안, 원칙(미확보 사유≠확보, 종합점수 없음, 결과를 바꾸는 조건 공개)", ok,
          {"없는 칸": [c for c in cols if c not in t09], "과제 ID 수": len(ids09), "없는 과제": unknown, "최종 관문 밖": outside, "없는 원칙 문구": [m for m in musts if m not in t09]}, kind="존재 검사")
    # 다음 작업 2: 모의 검증과 실제 데몬이 같은 전이·검증 코어를 쓴다
    core = D.get("execution_core", {})
    check("wait", "G30 dry-run과 실제 실행기가 같은 전이·검증 코어를 쓴다(execution_core.shared_by)", {"dry_run", "real_executor"} <= set(core.get("shared_by", [])), core or "없음")
    # ---- 재검토(9554c96) R01~R06 충돌 검사 ----
    # R03(F04) done_criteria·tests가 언급하는 과제 ID·크레이트는 자신 또는 선행이 만든 것이어야 한다
    bad = []
    for tid, t in tasks.items():
        anc = ancestors(tasks, tid, {}) | {tid}
        text = " ".join(t.get("tests", []) + [c if isinstance(c, str) else c.get("text", "") for c in t.get("done_criteria", [])])
        for ref in sorted(set(re.findall(r"T-[A-Z]{2}-\d{2}", text))):
            if ref in tasks and ref not in anc:
                bad.append(f"{tid}: 완료 기준·시험이 선행이 아닌 {ref}를 언급")
        for c in sorted(set(re.findall(r"onjeon-[a-z0-9-]+", text))):
            if c in crates:
                continue
            owners = produced_by(tasks, "crate:" + c)
            if owners and not (owners & anc):
                bad.append(f"{tid}: 완료 기준·시험이 {c}(만드는 과제 {sorted(owners)})에 기대는데 선행이 아님")
    check("order", "G31 [R03] done_criteria·tests가 자신과 선행 과제의 산출물만 요구", not bad, bad[:10])
    # R04① head 변경 뒤 상태가 하나이고, 그 상태를 시험 문구도 쓴다
    targets = {x.get("to") for x in tr if x.get("event") == "head_sha_changed"}
    stale_txt = " ".join(" ".join(t.get("tests", []) + [c if isinstance(c, str) else c.get("text", "") for c in t.get("done_criteria", [])])
                         for t in tasks.values() if "stale-approval-invalidated" in t.get("required_test_ids", []))
    ok = len(targets) == 1 and stale_txt and next(iter(targets)) in stale_txt and not ({"pr_open", "review_pending"} - targets) & set(re.findall(r"pr_open|review_pending", stale_txt))
    check("wait", "G32 [R04①] head_sha_changed의 목적지가 하나이고 stale-approval 시험의 기대 상태와 같음", ok, {"전이 목적지": sorted(t for t in targets if t), "시험 문구의 상태": sorted(set(re.findall(r"pr_open|review_pending", stale_txt)))})
    # R04② 늦은 결과·펜스 위반은 현재 임대에만 상태 전이를 일으킨다
    def current_lease(x):
        """cond가 사건 쪽 lease_id·lease_generation을 현재 임대(lease_record)와 == 로 비교한다."""
        ps = top_preds(x)
        return all(any(p.get("op") == "==" and p.get("value") == f"lease_record.{k}" and str(p.get("field", "")).endswith("." + k)
                       and str(p.get("field", "")).split(".")[0] in ("report", "envelope", "event", "request", "signal") for p in ps)
                   for k in ("lease_id", "lease_generation"))
    bad = [row_name(x) for x in tr if re.search(r"fence|late|stale_lease", x.get("event") or "") and x.get("from") != x.get("to") and not current_lease(x)]
    stale_noop = [e for e in noop_events_of(D) if re.search(r"late|stale", e)]
    check("latewrite", "G33 [R04②] 이전 임대의 늦은 결과는 상태를 바꾸지 않음(전이는 현재 임대 조건, 이전 임대 사건은 no-op)", not bad and bool(stale_noop), {"현재 임대 조건 없는 전이": bad, "늦은 결과 no-op": stale_noop})
    # R04③ 인계 순서: 보존 → 중단 → 토큰 폐기 → 다음 임대 발급
    seq = [st if isinstance(st, str) else st.get("id") for st in D.get("handoff_sequence", [])]
    # 재검토 e02755a S02로 순서 변경: 쓰기를 멈추고(필요하면 강제 격리) 정지를 확인한 뒤 보존한다
    want = ["stop", "isolate", "confirm_quiescent", "preserve", "revoke_token", "issue_next_lease"]
    pos = [seq.index(w) if w in seq else -1 for w in want]
    check("latewrite", "G34 [R04③·S02] handoff_sequence가 stop → isolate → confirm_quiescent → preserve → revoke_token → issue_next_lease 순서", -1 not in pos and pos == sorted(pos), seq or "없음")
    # R04④ 임대를 발급하는 모든 전이에 공통 가드
    guards = D.get("lease_guards", [])
    issuing = lease_issuing_rows(tr)
    bad = [row_name(x) for x in issuing if x.get("guard") != "lease_guards" and not has_pred(x, **GUARD_COND)]
    check("latewrite", "G35 [R04④] 임대 발급 전이 전부(issue_lease·to leased·lease_granted)가 lease_guards(충돌 검사·잠금·예산 예약)를 거침(guard 또는 cond all_pass)",
          bool(guards) and bool(issuing) and not bad, {"lease_guards": [g.get("id") if isinstance(g, dict) else g for g in guards], "임대 발급 전이": len(issuing), "가드 없는 전이": bad})
    # R04⑤ 승인 head와 병합 커밋을 구분
    blob = json.dumps(D, ensure_ascii=False) + read("04_자동개발명세.md")
    need = ("approved_head_sha", "base_sha", "merge_commit_sha", "integration_check")
    ok = not re.search(r"merged_sha\s*==\s*approved_sha", blob) and all(k in blob for k in need)
    check("wait", "G36 [R04⑤] merged_sha == approved_sha 비교 없음, 승인 head·base·병합 커밋·통합 검증 구분", ok, [k for k in need if k not in blob] or "비교식 남음" if not ok else "")
    # S03·T04 중복 전달과 재시도 구분, 봉투 식별, 임대 발급의 단일 책임
    conc = D.get("concurrency", {})
    key = json.dumps(conc.get("idempotency_key", ""), ensure_ascii=False)
    issue = conc.get("lease_issue") or {}
    # 임대 발급 전이 전부(G35와 같은 집합)가 side_effects의 issue_lease로 발급하고, 사유가 lease_issue.reasons와 일대일이며
    # (코어는 (from, reason)으로 행을 찾는다), issue_lease 밖의 부수 효과가 lease_generation을 바꾸지 않는다.
    issuing = lease_issuing_rows(tr)
    reasons = [issue_reason(x) for x in issuing]
    no_issue = [row_name(x) for x in issuing if "issue_lease" not in effect_ids(x)]
    no_issue += [f"{row_name(x)}: 사유 {issue_reason(x)}가 lease_issue.reasons 밖" for x in issuing if issue_reason(x) is not None and issue_reason(x) not in (issue.get("reasons") or [])]
    no_issue += [f"사유 {r} 중복" for r in sorted({r for r in reasons if r is not None and reasons.count(r) > 1})]
    no_issue += [f"발급 전이 없는 사유 {r}" for r in issue.get("reasons") or [] if r not in reasons]
    inc_pat = re.compile(r"lease_generation\s*(\+=|\+\s*1|를?\s*(올|증가))")
    dup_inc = [f"{row_name(x)}: {e.get('id')}" for x in tr for e in x.get("side_effects") or []
               if isinstance(e, dict) and e.get("id") != "issue_lease" and ("lease_generation" in json.dumps(e.get("args") or {}, ensure_ascii=False) or inc_pat.search(json.dumps(e, ensure_ascii=False)))]
    dup_inc += [f"handoff_steps: {st if isinstance(st, str) else st.get('id')}" for st in D.get("switch_policy", {}).get("handoff_steps", []) + D.get("handoff_steps", [])
                if inc_pat.search(json.dumps(st, ensure_ascii=False))]
    ok = ("lease_generation" in key and bool(conc.get("duplicate_delivery")) and bool(conc.get("retry")) and not no_issue and not dup_inc
          and "lease_generation" in json.dumps(issue, ensure_ascii=False))
    check("latewrite", "G42 [S03·T04] 키에 lease_generation, 중복 전달·재시도 분리, 임대 발급은 issue_lease 한 곳(전이·인계 단계에서 따로 증가 안 함)", ok,
          {"키": key[:80], "lease_issue": bool(issue), "issue_lease 참조 없는 전이": no_issue, "따로 증가": dup_inc})
    ident = conc.get("envelope_identity")
    atomic = set((issue.get("atomic_record") or []))
    ok = ident in ("envelope_id", "one_per_kind_per_generation") and (ident != "envelope_id" or "envelope_id" in key) and {"lease_generation", "lease_record", "outbox"} <= atomic and bool(issue.get("restart_recovery"))
    check("latewrite", "G45 [T04] 봉투 식별 방식(envelope_id 또는 세대당 종류별 하나), 세대·임대 기록·outbox 원자 저장, 재시작 복구 규칙", ok,
          {"envelope_identity": ident, "atomic_record": sorted(atomic), "restart_recovery": bool(issue.get("restart_recovery"))})
    # T02 보존 해시: 정지 확인과 보존 확인이 같은 함수
    pm = D.get("preserve_manifest") or {}
    q_ref = json.dumps(conc.get("quiescence", {}), ensure_ascii=False)
    need = ("deleted", "untracked", "mode", "symlink", "excludes")
    blobpm = json.dumps(pm, ensure_ascii=False)
    ok = bool(pm.get("function")) and pm.get("function") in q_ref and pm.get("function") in json.dumps(pm.get("compare", ""), ensure_ascii=False) + json.dumps(D.get("handoff_failure_policy", {}), ensure_ascii=False) + blobpm and all(k in blobpm for k in need)
    check("latewrite", "G43 [T02] preserve_manifest(function·삭제·미추적·권한·심볼릭 링크·제외 경로)를 정지 확인과 보존 확인이 같이 씀", ok,
          {"function": pm.get("function"), "정지 확인이 참조": pm.get("function") in q_ref if pm.get("function") else False, "빠진 정의": [k for k in need if k not in blobpm]})
    # T03 인계 실패 경로
    fails = ("quiescence_failed", "index_lock", "disk_full", "preserve_commit_failed", "preserve_push_failed", "daemon_restart_during_handoff")
    miss = [e for e in fails if not any(x.get("event") == e for x in tr)]
    bad_to = [f"{x.get('event')}→leased" for x in tr if x.get("event") in fails and x.get("to") == "leased"]
    gate = [x for x in tr if x.get("to") == "leased" and x.get("from") == "handoff"]
    gate_ok = bool(gate) and all(has_pred(x, "handoff_record.preservation_state", "==", "remote_pushed") for x in gate)
    pol = D.get("handoff_failure_policy") or {}
    ok = not miss and not bad_to and gate_ok and bool(pol.get("max_attempts")) and "preserve_credential" in json.dumps(pol.get("always_revoke", ""), ensure_ascii=False)
    check("latewrite", "G44 [T03] 인계 실패 사건마다 전이(임대 발급 아님), 다음 임대는 보존 성공 또는 복구 결정 뒤, 재시도 한도, 보존 자격 항상 회수", ok,
          {"전이 없는 실패 사건": miss, "임대로 가는 실패": bad_to, "handoff→leased 조건(cond)": [[p.get("field") for p in top_preds(x)] for x in gate], "max_attempts": pol.get("max_attempts"), "always_revoke": pol.get("always_revoke")})
    # R05 봉투에 권한 필드, 일반 금지와 정본 변경 예외의 일치
    req_fields = set(D.get("envelopes", {}).get("instruction", {}).get("required", []))
    check("gates", "G37 [R05] 지시 봉투 필수 필드에 real_data_allowed·canon_change_approval", {"real_data_allowed", "canon_change_approval"} <= req_fields, sorted({"real_data_allowed", "canon_change_approval"} - req_fields))
    rules = D.get("envelopes", {}).get("instruction", {}).get("rules_for_builder", [])
    bad = [r for r in rules if "정본" in r and "canon_change_approval" not in r]
    check("gates", "G38 [R05] 정본 변경 금지 문구가 승인 예외(canon_change_approval)와 일치", not bad, bad)
    # R06 같은 계약 안의 모순
    c02 = read("02_구현계약.md")
    bad = [ln.strip()[:80] for ln in c02.splitlines() if "PremiumObservation" in ln and "저장 거부" in ln]
    check("consistency", "G39 [R06①] 02가 PremiumObservation을 조건 부족으로 저장 거부하지 않음(원시 보존·비교 자격 분리)", not bad, bad)
    forms = sorted(set(re.findall(r"`clause:[^`]+`", c02)))
    check("consistency", "G40 [R06②] 02의 ClauseOccurrence ID 형식이 하나이고 추출 판을 포함", len(forms) == 1 and re.search(r"extract|추출", forms[0] if forms else ""), forms or "형식 없음")
    t09 = " ".join(" ".join(t.get("tests", []) + [c if isinstance(c, str) else c.get("text", "") for c in t.get("done_criteria", [])]) for tid, t in tasks.items() if tid == "T-AP-09")
    check("consistency", "G41 [R06③] T-AP-09가 이유 종류별 근거(사실→주장, 가정→사용자 가정, 기준 평가→기준 판)를 검사", all(w in t09 for w in ("사실 이유", "가정 이유", "기준 평가 이유")), "", kind="존재 검사")
    # Audit 5: tasks.json 의 시험 명령이 셸에서 실행 가능해야 하고, cargo test 는 필터를 하나만 받는다.
    # '시험 …' 으로 시작하는 줄은 명령이 아니라 설명(T-OP-00 필수 시험 ID 등)이므로 건너뛴다.
    shell_bad, cargo_bad = [], []
    examined = skipped = registry_cargo = 0
    for tid, t in tasks.items():
        for cmd in t.get("tests", []):
            if not isinstance(cmd, str) or not cmd.strip():
                shell_bad.append(f"{tid}: 빈 시험 항목")
                continue
            if cmd.startswith("시험 "):
                skipped += 1
                continue
            examined += 1
            for problem in shell_command_problems(cmd):
                shell_bad.append(f"{tid}: {problem}: {cmd}")
            filters = cargo_test_filters(cmd)
            if filters is not None and len(filters) > 1:
                cargo_bad.append(f"{tid}: cargo test 필터 {len(filters)}개 {filters}: {cmd}")
    for feature in reg:
        # G20이 형식 오류를 보고하므로 G48은 None/비목록을 건너뛰고 죽지 않는다.
        acceptance = feature.get("acceptance_tests")
        for cmd in acceptance if isinstance(acceptance, list) else []:
            if not isinstance(cmd, str):
                continue
            filters = cargo_test_filters(cmd)
            if filters is None:
                continue
            registry_cargo += 1
            if len(filters) > 1:
                cargo_bad.append(f"feature {feature.get('id')}: cargo test 필터 {len(filters)}개 {filters}: {cmd}")
    check("shell", "G48 시험 명령이 셸 구문으로 유효하고 cargo test 필터가 하나 이하(설명 '시험 …'은 제외)",
          examined > 0 and registry_cargo > 0 and not shell_bad and not cargo_bad,
          {"셸 구문 문제": shell_bad[:10], "cargo test 필터 2개 이상": cargo_bad[:10],
           "검사한 과제 시험 명령": examined, "건너뛴 '시험 …' 설명": skipped,
           "검사한 기능 수락 시험의 cargo test": registry_cargo})
    # 다음 작업 3: 요구사항 추적표
    try:
        t08 = read("08_요구추적표.md")
    except FileNotFoundError:
        t08 = ""
    cols = ("요구", "계약", "작업", "시험", "출시 증거")
    check("trace", "G29 08_요구추적표.md(요구→계약→작업→실제 데이터/화면 시험→출시 증거)", t08 and all(c in t08 for c in cols), [c for c in cols if c not in t08], kind="존재 검사")
    need_feats = {"need-criteria": "판단 기준 관리(기준·기준의 판·출처)", "need-result-reasons": "유지·추가 없음·보류 결과와 이유"}
    ids = {f["id"] for f in reg}
    for fid, label in need_feats.items():
        check("needcrit", f"G13 기능 '{label}'이 feature_registry에 있음", fid in ids, "", kind="존재 검사")


def main():
    args = sys.argv[1:]
    repo = os.path.abspath(os.path.join(BUNDLE, "../../../.."))
    out_json = None
    if "--repo" in args:
        repo = os.path.abspath(args[args.index("--repo") + 1])
    if "--json" in args:
        out_json = args[args.index("--json") + 1]
    run(repo)
    fails = [r for r in RESULTS if not r["ok"]]
    for r in RESULTS:
        print(f"{'PASS' if r['ok'] else 'FAIL'} [{r['original_id']} {r['label']}] ({r['kind']}) {r['check']}" + ("" if r["ok"] else f"\n      {r['detail']}"))
    mech = [r for r in RESULTS if r["kind"] == "기계"]
    print(f"\n요약: 기계 검사 {sum(r['ok'] for r in mech)}/{len(mech)} · 존재 검사 {sum(r['ok'] for r in RESULTS if r['kind'] != '기계')}/{len(RESULTS) - len(mech)} · {'전체 통과' if not fails else '실패 ' + str(len(fails))}")
    print("주의: '기계' 검사는 JSON 구조·그래프를 계산해서 판정하지만, 명세의 정합성만 본다. 실제 데몬·서비스의 동작 검증이 아니다.")
    print("      '존재 검사'는 필드·문구가 있는지만 본다. 판단 기준 관리·부분 보류 등 제품 의미의 적절성은 사람 검토 대상이다.")
    if out_json:
        json.dump(RESULTS, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
