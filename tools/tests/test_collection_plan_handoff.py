"""Regression coverage for the CRAWL handoff to the canonical task and runner plans."""

import fcntl
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from ci import check_bootstrap  # noqa: E402
from daemon.core.gate_evaluator import paths_within_scope  # noqa: E402

TASKS = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
DECISION = ROOT / "docs/decisions/audit9-collection-plan-fork.md"
PROJECT = ROOT / "tools/project_collection_plan.py"
UNFINISHED = ("CRAWL-03-scheduler-queue", "CRAWL-11-runner-memory-bounded",
              "CRAWL-12-systemd-unit-template", "CRAWL-13-runbook", "CRAWL-14-deepseek-flash-extractor")
REQUEUE_TASKS = ("T-DT-03", "T-DT-04", "T-DT-05", "T-OP-05", "T-DT-06", "T-OP-07")
RESUME_TASKS = (*REQUEUE_TASKS, "T-OP-08")
COLLECTION_HANDOFF_TASKS = ("T-DT-01", "T-DT-02", *RESUME_TASKS)
RUNBOOK_DEPS = ["T-WB-02", "T-KN-07", "T-AP-06", "T-OP-03"]
REHEARSAL_DEPS = ["T-OP-05", "T-OP-06", "T-UX-01", "T-WB-01", "T-KN-10", "T-KN-11",
                  "T-OP-04", "T-DT-05"]
S1_DEPS = ["T-MB-02", "T-KN-07", "T-KN-06", "T-OP-10"]
PRE_HANDOFF_RUNBOOK_ALLOWED = ["infra/observability/**", "docs/runbooks/**", "services/api/src/ops/**"]
PRE_HANDOFF_RUNBOOK_TESTS = ["bash tools/drills/circuit_breaker.sh", "bash tools/drills/rollback.sh"]
OLD_ADAPTER_CRITERION = (
    "CRAWL-14 형식 분류: 신규 사이트의 format_label·confidence는 보조 진단이다. adapters 시험은 모의 분류기의 "
    "라벨·신뢰도, 형식 미확인 시 gap, 모델 호출 0건인 정규 열거·변경 감지·스풀·업로드를 확인한다. "
    "분류 결과로 접근 허용·어댑터 선택·확보 판정을 자동 변경하지 않는다."
)


def final_prereqs():
    tasks = {t["id"]: t for t in json.loads(TASKS.read_text())["tasks"]}
    return list(tasks["T-OP-08"]["prereq_tasks"])


def imported_node(task_id):
    spec = {"inputs": [], "outputs": [], "produces": [], "consumes": [], "zone": "existing"}
    return {"id": task_id, "spec": json.dumps(spec), "acceptance": ["supervisor check"],
            "tests": [], "tests_all": [], "allowed_paths": [], "conflict_paths": [],
            "deps": ["existing-prerequisite"], "forbidden_paths": ["existing restriction"]}


def supervisor_plan():
    restoration = {**imported_node("T-DT-03"), "deps": ["T-DT-02", "T-OP-02"]}
    adapter = imported_node("T-DT-04")
    adapter["deps"] = ["DEC-D-04", "T-DT-01", "existing-prerequisite"]
    runner = {**imported_node("T-DT-05"), "deps": ["T-DT-04", "T-KN-07"]}
    runbook = {**imported_node("T-OP-05"), "deps": RUNBOOK_DEPS.copy(),
               "allowed_paths": PRE_HANDOFF_RUNBOOK_ALLOWED.copy(),
               "tests": PRE_HANDOFF_RUNBOOK_TESTS.copy(),
               "tests_all": PRE_HANDOFF_RUNBOOK_TESTS.copy()}
    final_deps = final_prereqs()
    extra_final_nodes = [task_id for task_id in final_deps if task_id != "T-OP-07"]
    return {"nodes": [
        restoration, adapter, runner, runbook,
        {"id": "T-DT-06", "deps": ["T-DT-04", "T-KN-09", "DEC-O02"]},
        {"id": "T-OP-07", "deps": REHEARSAL_DEPS.copy()},
        {"id": "T-OP-08", "title": "Final release audit",
         "deps": [*final_deps, "CRAWL-13-runbook", "later-audit"], "final": True},
        {"id": "CRAWL-02-polite-fetch", "deps": []},
        {"id": UNFINISHED[0], "deps": ["CRAWL-02-polite-fetch"], "spec": "parked scheduler"},
        {"id": UNFINISHED[1], "deps": [UNFINISHED[0]]},
        {"id": UNFINISHED[2], "deps": [UNFINISHED[1]]},
        {"id": UNFINISHED[3], "deps": [UNFINISHED[2]]},
        {"id": "CRAWL-04-adapter-interface", "deps": []},
        {"id": "CRAWL-10-table-extractor-skeleton", "deps": []},
        {"id": UNFINISHED[4], "deps": ["CRAWL-04-adapter-interface", "CRAWL-10-table-extractor-skeleton"],
         "spec": "DeepSeek Flash table extraction and format classification, owner-approved 2026-11-05"},
        {"id": "DEC-D-04", "deps": []},
        {"id": "DEC-O02", "deps": []},
        {"id": "T-DT-01", "deps": ["DEC-D-04", "T-OP-01", "T-CT-04"]},
        {"id": "T-DT-02", "deps": ["T-DT-01"]},
        {"id": "T-OP-02", "deps": S1_DEPS.copy()},
        {"id": "T-OP-10", "deps": ["T-MB-02", "T-KN-07", "T-KN-06"]},
        {"id": "T-KN-07", "deps": ["T-TW-03"]},
        {"id": "T-TW-03", "deps": ["T-KN-04", "T-TW-01", "T-TW-02"]},
        {"id": "T-KN-04", "deps": ["T-CT-05", "T-KN-01", "T-KN-02"]},
        {"id": "T-KN-09", "deps": ["T-KN-04"]},
        {"id": "existing-prerequisite", "deps": []},
        {"id": "later-audit", "deps": []},
        *({"id": task_id, "deps": []} for task_id in (
            "T-WB-02", "T-AP-06", "T-OP-03", "T-MB-02", "T-KN-06", "T-OP-01", "T-CT-04",
            "T-TW-01", "T-TW-02", "T-CT-05", "T-KN-01", "T-KN-02",
            "T-OP-06", "T-UX-01", "T-WB-01", "T-KN-10", "T-KN-11", "T-OP-04",
            *extra_final_nodes)),
    ]}


def make_runbook_worktree(directory):
    """Create a disposable git repo with T-OP-05 drill scripts and runbook test."""
    wt = Path(directory)
    wt.mkdir(parents=True, exist_ok=True)
    git = lambda *args: subprocess.run(["git", "-C", str(wt), *args], check=True, capture_output=True, text=True)
    git("init")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Test")
    (wt / "README.md").write_text("fixture\n", encoding="utf-8")
    git("add", "README.md")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD").stdout.strip()
    files = {
        "tools/drills/circuit_breaker.sh": "#!/usr/bin/env bash\nset -euo pipefail\necho circuit_breaker_ok\n",
        "tools/drills/rollback.sh": "#!/usr/bin/env bash\nset -euo pipefail\necho rollback_ok\n",
        "infra/observability/tests/test_crawler_runbook.py": "print('runbook_ok')\n",
        "docs/runbooks/crawler.md": "# Crawler runbook fixture\n",
    }
    for rel, content in files.items():
        path = wt / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git("add", *files)
    git("commit", "-m", "add T-OP-05 artifacts")
    return wt, base


def run_projection(path, *flags):
    return subprocess.run([sys.executable, "-I", str(PROJECT), *flags, str(path)],
                          capture_output=True, text=True, check=False)


def write_state(directory, task_id, phase, **fields):
    (directory / f"{task_id}.json").write_text(json.dumps({"phase": phase, **fields}))


def snapshot(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.json")}


class CollectionPlanHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = {t["id"]: t for t in json.loads(TASKS.read_text())["tasks"]}

    def test_all_fourteen_nodes_have_canonical_owners(self):
        decision = DECISION.read_text()
        mapping = {}
        for row in decision.splitlines():
            if row.startswith("| CRAWL-"):
                _, old, owner, *_ = row.split("|")
                self.assertTrue(set(owner.strip().split(", ")) <= self.tasks.keys())
                for task_id in old.strip().split(", "):
                    self.assertNotIn(task_id, mapping)
                    mapping[task_id] = owner.strip()
        owners = ["T-DT-04", "T-DT-04", "T-DT-05", "T-DT-04", "T-DT-04", "T-DT-05",
                  "T-DT-01", "T-DT-04", "T-DT-01", "T-DT-03", "T-DT-05", "T-DT-05", "T-OP-05",
                  "T-DT-03, T-DT-04, T-DT-05"]
        self.assertEqual({f"CRAWL-{i:02}": owner for i, owner in enumerate(owners, 1)}, mapping)
        self.assertNotIn("unstarted", decision.splitlines()[0].lower())

    def test_merged_collect_and_docproc_work_is_traceable_to_the_ledger(self):
        ledger = json.loads((ROOT / "docs/blueprint/progress/tasks_state.json").read_text())["tasks"]
        decision = DECISION.read_text()
        for task_id, directory in (("T-DT-01", "services/collect"), ("T-DT-02", "services/docproc")):
            with self.subTest(task_id=task_id):
                self.assertIn(f"{directory}/**", self.tasks[task_id]["allowed_paths"])
                sha = ledger[task_id]["merge_sha"]
                self.assertRegex(sha, r"^[0-9a-f]{40}$")
                self.assertIn(f"`{directory}`, `{sha[:7]}`", decision)

    def test_docproc_contract_consumes_crawl_10_table_fixture(self):
        task = self.tasks["T-DT-03"]
        fixture = "tools/tests/fixtures/crawler/sample_table.txt"
        self.assertIn("path:" + fixture, task["consumes"])
        self.assertIn("path:tools/crawler/tables/**", task["consumes"])
        handoff, = [item for item in task["inputs"] if "CRAWL-10" in item]
        for term in (fixture, "source_raw_sha256", "source_page", "extractor_version"):
            self.assertIn(term, handoff)
        command = "python3 -I tools/tests/test_crawler_tables.py WriterTest.test_versioned_rows_for_docproc"
        self.assertIn(command, task["tests"])
        subprocess.run(command.split(), cwd=ROOT, check=True)
        self.assertIn("python3 -m pytest -q services/docproc/tests/test_table_restoration.py", task["tests"])
        restoration, = [c for c in task["done_criteria"] if "test_table_restoration.py" in c]
        for term in ("버전 CSV", "셀 좌표", "hold_reason=extraction_uncertain"):
            self.assertIn(term, restoration)

    def test_contract_requires_runner_recovery_and_runbook_acceptance(self):
        def criteria(task_id):
            return "\n".join(self.tasks[task_id]["done_criteria"])

        for term in ("CRAWL-11", "dry-run", "403", "48 MiB", "32 MiB", "300 MB", "1.5 GB",
                     "CRAWL-12", "ONJEON box", "flock", "STOP", "heartbeat", "watchdog"):
            self.assertIn(term, criteria("T-DT-05"))
        self.assertIn("cargo test -p onjeon-collect --test box_runner", self.tasks["T-DT-05"]["tests"])
        self.assertIn("bash services/collect/ops/test_box_launcher.sh", self.tasks["T-DT-05"]["tests"])
        for term in ("CRAWL-13", "O02", "O14", "O17", "O19", "D-04", "예산 80%", "36시간"):
            self.assertIn(term, criteria("T-OP-05"))
        self.assertIn("python3 -I infra/observability/tests/test_crawler_runbook.py",
                      self.tasks["T-OP-05"]["tests"])
        self.assertIn("O17", self.tasks["T-DT-05"]["decision_gates"]["release"])
        self.assertIn("T-DT-05", self.tasks["T-OP-05"]["prereq_tasks"])

    def test_live_deepseek_adapter_is_retired_and_fixture_checks_have_owners(self):
        decision = DECISION.read_text()
        for term in ("2026-11-05", "DeepSeek Flash", "월 상한", "호출별 사용량",
                     "실 DeepSeek Flash 제공자 어댑터는 수집 계획에서 폐기한다"):
            self.assertIn(term, decision)
        self.assertIn("실 DeepSeek Flash 제공자 어댑터는 수집 계획에서 폐기한다",
                      self.tasks["T-DT-03"]["notes"])
        for task_id, command, terms in (
            ("T-DT-03", "python3 -m pytest -q services/docproc/tests/test_table_candidate_extraction.py",
             ("AI 게이트웨이", "공개 보험사 공시", "source_raw_sha256", "source_page", "needs_review",
              "깨진 JSON", "잔액 부족", "큐 보존", "비밀값", "호출별 사용량", "모의 제공자")),
            ("T-DT-04", "cargo test -p onjeon-collect adapters",
             ("format_label", "confidence", "gap", "정규 어댑터 열거", "모델 호출 0건", "확보 판정")),
            ("T-DT-05", "cargo test -p onjeon-collect --test box_runner",
             ("box_runner", "정상 열거", "변경 감지", "스풀", "검증 업로드", "호출 계수기", "모델 호출 0건")),
        ):
            with self.subTest(task_id=task_id):
                task = self.tasks[task_id]
                self.assertIn("CRAWL-14", "\n".join(task["inputs"]))
                self.assertIn(command, task["tests"])
                acceptance = "\n".join(criterion for criterion in task["done_criteria"]
                                       if criterion.startswith("CRAWL-14"))
                for term in terms:
                    self.assertIn(term, acceptance)
                if task_id == "T-DT-04":
                    for term in ("변경 감지", "스풀", "업로드", "box_runner"):
                        self.assertNotIn(term, acceptance)

    def test_scheduler_acceptance_keeps_cadences_caps_and_terms(self):
        task = self.tasks["T-DT-05"]
        self.assertIn("cargo test -p onjeon-collect --test scheduler_queue", task["tests"])
        cases = {
            "CRAWL-03 주기": ("주입한 시계", "A=매일", "B=매주", "C=매월", "D=일회성 백필",
                               "재등록 0건", "last_attempt", "last_success", "JSON"),
            "CRAWL-03 큐": ("plan(now)", "호스트별 가용 시각", "소스별 daily_cap", "추가 배정은 0건",
                            "다른 소스", "다음 날"),
            "CRAWL-03 약관": ("임시 CSV", "원본 바이트", "terms_status=allowed", "unknown",
                              "restricted", "누락", "skipped_terms", "배정과 요청은 각각 0건"),
        }
        for case, expected in cases.items():
            with self.subTest(case=case):
                criterion, = [c for c in task["done_criteria"] if c.startswith(case)]
                for term in expected:
                    self.assertIn(term, criterion)

    def test_scheduled_launcher_stays_dry_run_with_all_local_switches_enabled(self):
        task = self.tasks["T-DT-05"]
        criterion, = [c for c in task["done_criteria"] if c.startswith("CRAWL-12 O17")]
        for term in ("ENABLE_EXECUTE", "network_enabled=true", "ONJEON_CRAWLER_ALLOW_NETWORK=1",
                     "수동 단일 실행", "예약·부팅", "watchdog", "dry-run", "--execute", "각각 0건"):
            self.assertIn(term, criterion)
        command = ["bash", "services/collect/ops/test_scheduled_launcher.sh"]
        self.assertIn(" ".join(command), task["tests"])
        subprocess.run(command, cwd=ROOT, check=True)

    def test_existing_program_can_be_projected_without_changing_history_or_other_dependencies(self):
        plan = supervisor_plan()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.json"
            original = json.dumps(plan)
            path.write_text(original)
            check = run_projection(path)
            self.assertEqual(1, check.returncode, check.stderr)
            self.assertIn("T-DT-03, T-DT-04, T-DT-05, T-OP-05, T-OP-08", check.stdout)
            result = run_projection(path, "--emit")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(original, path.read_text())
            projected = json.loads(result.stdout)
            nodes = {node["id"]: node for node in projected["nodes"]}
            self.assertEqual([n["id"] for n in plan["nodes"] if n["id"] not in UNFINISHED], list(nodes))
            self.assertEqual({n["id"]: n for n in plan["nodes"] if n["id"] in UNFINISHED},
                             projected["retired_nodes"])
            for original_node in plan["nodes"]:
                task_id = original_node["id"]
                if task_id in UNFINISHED:
                    continue
                node = nodes[task_id]
                if task_id == "T-OP-08":
                    expected = {**original_node,
                                "deps": [dep for dep in original_node["deps"] if dep != "CRAWL-13-runbook"],
                                "final": False}
                    self.assertEqual(expected, node)
                elif task_id in ("T-DT-03", "T-DT-04", "T-DT-05", "T-OP-05"):
                    task = self.tasks[task_id]
                    self.assertEqual(["supervisor check", *task["done_criteria"]], node["acceptance"])
                    self.assertEqual(task["tests"], node["tests"])
                    self.assertEqual(task["tests"], node["tests_all"])
                    spec = json.loads(node["spec"])
                    for key in ("inputs", "outputs", "produces", "consumes",
                                "decision_gates", "blocked_by", "notes"):
                        self.assertEqual(task[key], spec[key])
                    self.assertEqual("existing", spec["zone"])
                    for key in ("allowed_paths", "conflict_paths"):
                        self.assertEqual(task[key], node[key])
                    self.assertEqual(original_node["forbidden_paths"], node["forbidden_paths"])
                    if task_id == "T-DT-04":
                        self.assertEqual(["T-DT-01", "existing-prerequisite"], node["deps"])
                        self.assertEqual(["O19"], spec["decision_gates"]["real_data"])
                        self.assertEqual([], spec["decision_gates"]["start"])
                    elif task_id == "T-OP-05":
                        self.assertEqual([*RUNBOOK_DEPS, "T-DT-05"], node["deps"])
                    else:
                        self.assertEqual(original_node["deps"], node["deps"])
                else:
                    self.assertEqual(original_node, node)
            path.write_text(result.stdout)
            self.assertEqual(0, run_projection(path).returncode)
            self.assertEqual(projected, json.loads(run_projection(path, "--emit").stdout))

    def test_recheck_detects_a_stale_adapter_dependency_or_real_data_gate_in_isolation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.json"
            path.write_text(json.dumps(supervisor_plan()))
            candidate = run_projection(path, "--emit")
            self.assertEqual(0, candidate.returncode, candidate.stderr)
            for drift in ("DEC-D-04", "DEC-O19", "O19", "missing prerequisite", "missing O19", "wrong phase"):
                with self.subTest(drift=drift):
                    plan = json.loads(candidate.stdout)
                    node = next(n for n in plan["nodes"] if n["id"] == "T-DT-04")
                    if drift in ("DEC-D-04", "DEC-O19", "O19"):
                        node["deps"].append(drift)
                    elif drift == "missing prerequisite":
                        node["deps"].remove("T-DT-01")
                    else:
                        spec = json.loads(node["spec"])
                        spec["decision_gates"]["real_data"] = []
                        if drift == "wrong phase":
                            spec["decision_gates"]["start"] = ["O19"]
                        node["spec"] = json.dumps(spec, ensure_ascii=False)
                    path.write_text(json.dumps(plan))
                    check = run_projection(path)
                    self.assertEqual(1, check.returncode, check.stderr)
                    self.assertEqual("Supervisor changes pending: T-DT-04", check.stdout.strip())

    def test_recheck_replaces_obsolete_adapter_acceptance_in_an_installed_plan(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.json"
            path.write_text(json.dumps(supervisor_plan()))
            candidate = json.loads(run_projection(path, "--emit").stdout)
            nodes = {node["id"]: node for node in candidate["nodes"]}
            adapter = nodes["T-DT-04"]
            current, = [c for c in adapter["acceptance"] if c.startswith("CRAWL-14")]
            adapter["acceptance"][adapter["acceptance"].index(current)] = OLD_ADAPTER_CRITERION
            path.write_text(json.dumps(candidate))
            check = run_projection(path)
            self.assertEqual(1, check.returncode, check.stderr)
            self.assertEqual("Supervisor changes pending: T-DT-04", check.stdout.strip())
            repaired = run_projection(path, "--emit")
            self.assertEqual(0, repaired.returncode, repaired.stderr)
            nodes = {node["id"]: node for node in json.loads(repaired.stdout)["nodes"]}
            self.assertEqual(set(self.tasks["T-DT-04"]["done_criteria"]) | {"supervisor check"},
                             set(nodes["T-DT-04"]["acceptance"]))
            self.assertIn("모델 호출 0건", "\n".join(nodes["T-DT-05"]["acceptance"]))
            path.write_text(repaired.stdout)
            self.assertEqual(0, run_projection(path).returncode)

    def test_recheck_restores_missing_canonical_collection_edges(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.json"
            path.write_text(json.dumps(supervisor_plan()))
            candidate = run_projection(path, "--emit")
            self.assertEqual(0, candidate.returncode, candidate.stderr)
            for owner in ("T-DT-01", "T-DT-02", *REQUEUE_TASKS):
                deps = self.tasks[owner]["prereq_tasks"]
                if owner == "T-OP-07":
                    deps = [dep for dep in deps if dep not in ("T-DT-05", "T-OP-05")]
                for missing in deps:
                    with self.subTest(owner=owner, missing=missing):
                        program = json.loads(candidate.stdout)
                        node = next(n for n in program["nodes"] if n["id"] == owner)
                        node["deps"].remove(missing)
                        path.write_text(json.dumps(program))
                        check = run_projection(path)
                        self.assertEqual(1, check.returncode, check.stderr)
                        self.assertEqual(f"Supervisor changes pending: {owner}", check.stdout.strip())
                        repaired = run_projection(path, "--emit")
                        self.assertEqual(0, repaired.returncode, repaired.stderr)
                        node["deps"].append(missing)
                        self.assertEqual(program, json.loads(repaired.stdout))
                        path.write_text(repaired.stdout)
                        self.assertEqual(0, run_projection(path).returncode)

    def test_recheck_retires_reintroduced_nodes_and_preserves_the_archive(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.json"
            path.write_text(json.dumps(supervisor_plan()))
            candidate = json.loads(run_projection(path, "--emit").stdout)
            for retired in UNFINISHED:
                with self.subTest(retired=retired):
                    restored = candidate["retired_nodes"][retired]
                    path.write_text(json.dumps({**candidate, "nodes": [*candidate["nodes"], restored]}))
                    check = run_projection(path)
                    self.assertEqual(1, check.returncode, check.stderr)
                    self.assertIn(retired, check.stdout)
                    self.assertEqual(candidate, json.loads(run_projection(path, "--emit").stdout))

            for extra in ({"id": "unmapped-task", "deps": [UNFINISHED[0]]},
                          {"id": UNFINISHED[0], "deps": [], "spec": "different definition"}):
                with self.subTest(extra=extra):
                    path.write_text(json.dumps({**candidate, "nodes": [*candidate["nodes"], extra]}))
                    result = run_projection(path, "--emit")
                    self.assertEqual(2, result.returncode)
                    self.assertIn(UNFINISHED[0], result.stderr)
                    self.assertEqual("", result.stdout)

    def test_fresh_entry_point_filters_only_index_metadata_then_projects_imported_tasks(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            loop = path / "onjeonloop.py"
            loop.write_text("""
import json
from pathlib import Path
CFG = {"goal": "fixture"}
def now(): return "fixture"
def import_tasks():
    path, root = tasks_file()
    catalog = json.loads(path.read_text())
    source = json.loads((root / "docs/blueprint/proposals/설계검토_결과/tasks.json").read_text())
    index = source.pop("decision_index")
    projected_index = catalog.pop("decision_index")
    assert catalog == source
    phases = ("start", "real_data", "merge", "release")
    assert projected_index == {gate: {p: row[p] for p in phases} for gate, row in index.items()}
    return json.loads(Path(__file__).with_name("imported.json").read_text())
""")
            nodes = [n for n in supervisor_plan()["nodes"] if not n["id"].startswith("CRAWL-")]
            adapter = next(n for n in nodes if n["id"] == "T-DT-04")
            adapter["deps"] = ["T-DT-01", "DEC-O19"]
            (path / "imported.json").write_text(json.dumps(nodes))
            result = run_projection(loop, "--fresh")
            self.assertEqual(0, result.returncode, result.stderr)
            program = json.loads(result.stdout)
            self.assertEqual("fixture", program["goal"])
            adapter = next(n for n in program["nodes"] if n["id"] == "T-DT-04")
            self.assertEqual(["T-DT-01"], adapter["deps"])
            self.assertEqual(self.tasks["T-DT-04"]["decision_gates"], json.loads(adapter["spec"])["decision_gates"])
            self.assertFalse(any(n["id"].startswith("CRAWL-") for n in program["nodes"]))
            self.assertIs(False, next(n for n in program["nodes"] if n["id"] == "T-OP-08")["final"])
            for task_id in ("T-DT-03", "T-DT-04"):
                node = next(n for n in program["nodes"] if n["id"] == task_id)
                self.assertIn("CRAWL-14", "\n".join(json.loads(node["spec"])["inputs"]))
                self.assertIn("CRAWL-14", "\n".join(node["acceptance"]))
            candidate = path / "candidate.json"
            candidate.write_text(result.stdout)
            self.assertEqual(0, run_projection(candidate).returncode)

    def test_runbook_drills_are_in_scope_and_executable_for_projected_t_op_05(self):
        strict_findings = check_bootstrap.check(ROOT, TASKS, strict_paths=True)
        handoff_findings = [
            f.render() for f in strict_findings
            if any(f.message.startswith(f"{tid}:") for tid in COLLECTION_HANDOFF_TASKS)
        ]
        self.assertEqual([], handoff_findings)

        task = self.tasks["T-OP-05"]
        self.assertIn("tools/drills/**", task["allowed_paths"])
        self.assertIn("tools/drills/**", task["conflict_paths"])
        self.assertIn("path:tools/drills/**", task["produces"])

        artifacts = [
            "tools/drills/circuit_breaker.sh",
            "tools/drills/rollback.sh",
            "infra/observability/tests/test_crawler_runbook.py",
            "docs/runbooks/crawler.md",
        ]
        self.assertTrue(paths_within_scope(artifacts, task))
        without_drills = {**task, "allowed_paths": [p for p in task["allowed_paths"] if p != "tools/drills/**"]}
        self.assertFalse(paths_within_scope(artifacts[:2], without_drills))

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "program.json"
            path.write_text(json.dumps(supervisor_plan()))
            projected = json.loads(run_projection(path, "--emit").stdout)
            runbook = next(n for n in projected["nodes"] if n["id"] == "T-OP-05")
            self.assertIn("tools/drills/**", runbook["allowed_paths"])
            self.assertIn("tools/drills/**", runbook["conflict_paths"])
            self.assertIn("path:tools/drills/**", json.loads(runbook["spec"])["produces"])
            self.assertTrue(paths_within_scope(artifacts, runbook))

            # Removing the drill grant from a projected plan must fail recheck and be restored by --emit.
            stale = json.loads(json.dumps(projected))
            stale_runbook = next(n for n in stale["nodes"] if n["id"] == "T-OP-05")
            stale_runbook["allowed_paths"].remove("tools/drills/**")
            path.write_text(json.dumps(stale))
            check = run_projection(path)
            self.assertEqual(1, check.returncode, check.stderr)
            self.assertEqual("Supervisor changes pending: T-OP-05", check.stdout.strip())
            repaired = json.loads(run_projection(path, "--emit").stdout)
            self.assertIn("tools/drills/**",
                          next(n for n in repaired["nodes"] if n["id"] == "T-OP-05")["allowed_paths"])

            wt, _ = make_runbook_worktree(root / "wt")
            for command in runbook["tests"]:
                proc = subprocess.run(command, shell=True, cwd=wt, capture_output=True, text=True, check=False)
                self.assertEqual(0, proc.returncode, f"{command}: {proc.stdout}{proc.stderr}")
            (wt / "tools/drills/rollback.sh").unlink()
            missing_drill = subprocess.run("bash tools/drills/rollback.sh", shell=True, cwd=wt,
                                           capture_output=True, text=True, check=False)
            self.assertNotEqual(0, missing_drill.returncode)

    def test_recheck_requires_final_audit_to_wait_for_merged_rehearsal(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "program.json"
            state = root / "state"
            state.mkdir()
            path.write_text(json.dumps(supervisor_plan()))
            projected = json.loads(run_projection(path, "--emit").stdout)
            final = next(n for n in projected["nodes"] if n["id"] == "T-OP-08")
            self.assertIs(False, final["final"])

            for drift in (True, None):
                with self.subTest(final=drift):
                    candidate = json.loads(json.dumps(projected))
                    node = next(n for n in candidate["nodes"] if n["id"] == "T-OP-08")
                    if drift is None:
                        node.pop("final", None)
                    else:
                        node["final"] = drift
                    path.write_text(json.dumps(candidate))
                    check = run_projection(path)
                    self.assertEqual(1, check.returncode, check.stderr)
                    self.assertEqual("Supervisor changes pending: T-OP-08", check.stdout.strip())
                    resumed = run_projection(root, "--resume")
                    self.assertEqual(2, resumed.returncode)
                    self.assertIn("install the projected plan before requeuing: T-OP-08", resumed.stderr)
                    repaired = run_projection(path, "--emit")
                    self.assertEqual(0, repaired.returncode, repaired.stderr)
                    self.assertIs(False, next(n for n in json.loads(repaired.stdout)["nodes"]
                                              if n["id"] == "T-OP-08")["final"])
                    path.write_text(repaired.stdout)
                    self.assertEqual(0, run_projection(path).returncode)

    @unittest.skipUnless(os.environ.get("ONJEON_SUPERVISOR"), "set ONJEON_SUPERVISOR to the installed onjeonloop.py")
    def test_installed_supervisor_import_and_dispatch(self):
        # Only the supervisor source is needed. All programs, configuration and states are local fixtures.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            loop = root / "onjeonloop.py"
            shutil.copyfile(os.environ["ONJEON_SUPERVISOR"], loop)
            (root / "config.json").write_text(json.dumps({"repo": "fixture/local", "mode": "onjeon", "goal": "test"}))
            result = run_projection(loop, "--fresh")
            self.assertEqual(0, result.returncode, result.stderr)
            path = root / "program.json"
            path.write_text(result.stdout)
            self.assertEqual(0, run_projection(path).returncode)
            supervisor = runpy.run_path(str(loop))
            nodes = supervisor["nodes"]()
            self.assertFalse(any(t.startswith("CRAWL-") for t in nodes))
            self.assertTrue(self.tasks.keys() <= nodes.keys())
            self.assertIs(False, nodes["T-OP-08"]["final"])
            state = root / "state"
            state.mkdir()
            for task_id in ("T-DT-01", "T-OP-09", "CRAWL-02-polite-fetch",
                            "CRAWL-04-adapter-interface", "CRAWL-10-table-extractor-skeleton"):
                write_state(state, task_id, "MERGED")
            self.assertIn("DEC-O19", nodes)
            self.assertEqual("NEW", supervisor["sload"]("DEC-O19")["phase"])
            self.assertEqual({"T-DT-01", "T-OP-09"}, set(nodes["T-DT-04"]["deps"]))
            self.assertTrue(supervisor["runnable"]("T-DT-04", nodes["T-DT-04"]))
            for owner in ("T-DT-03", "T-DT-04", "T-DT-05", "T-OP-05"):
                self.assertEqual(self.tasks[owner]["decision_gates"], json.loads(nodes[owner]["spec"])["decision_gates"])
            self.assertIn("T-DT-05", nodes["T-OP-05"]["deps"])
            self.assertIn("tools/drills/**", nodes["T-OP-05"]["allowed_paths"])
            for owner in ("T-DT-03", "T-DT-04"):
                self.assertIn("CRAWL-14", "\n".join(nodes[owner]["acceptance"]))
            before = snapshot(state)
            fresh_resume = run_projection(root, "--resume")
            self.assertEqual(0, fresh_resume.returncode, fresh_resume.stderr)
            self.assertEqual(before, snapshot(state))

            # Both the parked scheduler and the new extractor can dispatch in the old plan.
            old_plan = supervisor_plan()
            unprojected_runbook = next(n for n in old_plan["nodes"] if n["id"] == "T-OP-05")
            path.write_text(json.dumps(old_plan))
            for retired in UNFINISHED:
                write_state(state, retired, "NEW", hist=["requeued"])
            for task_id in (UNFINISHED[0], UNFINISHED[4]):
                self.assertTrue(supervisor["runnable"](task_id, supervisor["nodes"]()[task_id]))
            before = snapshot(state)
            result = run_projection(path, "--emit")
            self.assertEqual(0, result.returncode, result.stderr)
            path.write_text(result.stdout)
            runnable = {tid for tid, n in supervisor["nodes"]().items() if supervisor["runnable"](tid, n)}
            self.assertTrue(runnable.isdisjoint(UNFINISHED))
            self.assertTrue(supervisor["nodes"]().keys().isdisjoint(UNFINISHED))
            self.assertEqual(before, snapshot(state))

            nodes = supervisor["nodes"]()
            skipped = (set(REQUEUE_TASKS) - {"T-DT-04"}) | {
                "T-TW-03", "T-KN-07", "T-KN-09", "T-OP-02", "T-OP-10",
            }
            for task_id in set(nodes) - skipped - {"T-DT-04", "T-KN-04", "T-OP-08"}:
                write_state(state, task_id, "MERGED")
            for task_id in skipped:
                write_state(state, task_id, "SKIPPED", hist=[], fix=0, note="dependency parked/blocked")
            write_state(state, "T-KN-07", "SKIPPED", hist=["previous review"], fix=2,
                        pr=17, head="b" * 40, note="dependency parked/blocked")
            write_state(state, "T-KN-04", "PARKED", hist=["its own failed review"])
            write_state(state, "T-DT-04", "PARKED", hist=[], fix=6, fable_fix=2,
                        pr=144, head="a" * 40, issue=143, retry_after=9999999999)

            # Intercept worktree, build, and fix entry points without remote operations.
            step = supervisor["_node_step0"]
            stubs = step.__globals__
            wt_calls, build_calls, fixes = [], [], []
            stubs["ensure_wt"] = lambda task_id, saved: (wt_calls.append(task_id),
                                                         ("existing-worktree", "existing-branch"))[1]
            stubs["ensure_issue"] = lambda task_id, node, saved: None
            stubs["redo"] = lambda *args: fixes.append(args)
            stubs["chain"] = lambda kinds, prompt, logp, cwd, readonly, exclude=(): (
                build_calls.append(Path(logp).name), (None, "", ""))[1]
            stubs["log"] = lambda msg: None

            # With T-OP-07, T-DT-05, and T-OP-05 SKIPPED, T-OP-08 must NOT reach its build entry.
            self.assertIs(False, nodes["T-OP-08"]["final"])
            self.assertFalse(stubs["deps_ok"](nodes["T-OP-08"]))
            self.assertTrue(stubs["deps_dead"](nodes["T-OP-08"]))
            step("T-OP-08", nodes["T-OP-08"])
            self.assertEqual([], wt_calls)
            self.assertEqual([], build_calls)
            skipped_final = supervisor["sload"]("T-OP-08")
            self.assertEqual(("SKIPPED", "dependency parked/blocked"),
                             (skipped_final["phase"], skipped_final["note"]))
            self.assertFalse(supervisor["runnable"]("T-OP-08", nodes["T-OP-08"]))

            # T-OP-08 must also wait (without dispatching or skipping) while T-OP-07 is in non-dead phases.
            for rehearsal_phase in ("NEW", "REVIEW", "DECISION_REQUIRED"):
                with self.subTest(rehearsal_phase=rehearsal_phase):
                    write_state(state, "T-OP-07", rehearsal_phase, hist=[], fix=0)
                    write_state(state, "T-OP-08", "NEW", hist=[], fix=0)
                    self.assertFalse(supervisor["runnable"]("T-OP-08", nodes["T-OP-08"]))
                    step("T-OP-08", nodes["T-OP-08"])
                    self.assertEqual([], wt_calls)
                    self.assertEqual([], build_calls)
                    self.assertEqual("NEW", supervisor["sload"]("T-OP-08")["phase"])

            # Restore the skipped rehearsal and the skipped final audit produced by the supervisor above.
            write_state(state, "T-OP-07", "SKIPPED", hist=[], fix=0, note="dependency parked/blocked")
            (state / "T-OP-08.json").write_text(json.dumps(skipped_final))

            def assert_wave(*expected):
                resumed = run_projection(root, "--resume")
                self.assertEqual(0, resumed.returncode, resumed.stderr)
                self.assertEqual(set(expected),
                                 {line.split()[0] for line in resumed.stdout.splitlines() if " requeued as " in line},
                                 resumed.stdout)
                for task_id in expected:
                    self.assertTrue(supervisor["runnable"](task_id, nodes[task_id]))
                    self.assertTrue(stubs["deps_ok"](nodes[task_id]))
                    saved = supervisor["sload"](task_id)
                    previous = saved["pre_collection_handoff"]
                    self.assertEqual("PARKED" if task_id == "T-DT-04" else "SKIPPED", previous["phase"])
                return resumed.stdout

            parked = snapshot(state)["T-KN-04.json"]
            self.assertFalse(supervisor["runnable"]("T-DT-04", nodes["T-DT-04"]))
            self.assertIn("T-KN-04 blocked: PARKED", assert_wave("T-DT-04"))
            step("T-DT-04", nodes["T-DT-04"])
            write_state(state, "T-DT-04", "MERGED")
            self.assertIn("T-KN-04 blocked: PARKED", assert_wave())
            self.assertEqual(parked, snapshot(state)["T-KN-04.json"])
            self.assertEqual("SKIPPED", supervisor["sload"]("T-OP-08")["phase"])

            # An independently parked review must be resolved by its own supervisor workflow.
            write_state(state, "T-KN-04", "MERGED")
            for wave in (
                ("T-TW-03", "T-KN-09"),
                ("T-KN-07", "T-DT-06"),
                ("T-OP-10", "T-DT-05"),
                ("T-OP-02", "T-OP-05"),
                ("T-DT-03", "T-OP-07"),
            ):
                with self.subTest(wave=wave):
                    assert_wave(*wave)
                    if "T-KN-07" in wave:
                        resumed = supervisor["sload"]("T-KN-07")
                        self.assertEqual(("REVIEW", 17, 0), (resumed["phase"], resumed["pr"], resumed["fix"]))
                        self.assertIn("against its task contract", resumed["force_fix"])
                    if "T-OP-05" in wave:
                        wt, base = make_runbook_worktree(root / "t_op_05_wt")
                        try:
                            supervisor["TL"].node = unprojected_runbook
                            self.assertIn("outside allowed_paths: tools/drills/",
                                          supervisor["guard"](str(wt), base))
                            supervisor["TL"].node = nodes["T-OP-05"]
                            self.assertEqual("", supervisor["guard"](str(wt), base))
                            ok, out = supervisor["local_tests"](str(wt))
                            self.assertTrue(ok, out)
                            for cmd in nodes["T-OP-05"]["tests"]:
                                self.assertIn(f"$ {cmd} rc=0", out)
                            (wt / "tools/drills/circuit_breaker.sh").unlink()
                            ok_missing, out_missing = supervisor["local_tests"](str(wt))
                            self.assertFalse(ok_missing, out_missing)
                        finally:
                            supervisor["TL"].node = None
                    if "T-OP-07" in wave:
                        # T-OP-08 must stay skipped while T-OP-07 is still NEW (not yet MERGED).
                        self.assertEqual("SKIPPED", supervisor["sload"]("T-OP-08")["phase"])
                        self.assertEqual([], build_calls)
                    for task_id in wave:
                        write_state(state, task_id, "MERGED")

            # Only once T-OP-07 is MERGED can --resume requeue T-OP-08 and dispatch its build.
            assert_wave("T-OP-08")
            self.assertEqual("NEW", supervisor["sload"]("T-OP-08")["phase"])
            step("T-OP-08", nodes["T-OP-08"])
            self.assertEqual(["T-DT-04", "T-OP-08"], wt_calls)
            self.assertEqual(["T-OP-08_build"], build_calls)
            assert_wave()

            self.assertEqual(1, len(fixes))
            task_id, node, saved, worktree, reason = fixes[0]
            self.assertEqual(("T-DT-04", "existing-worktree", 144, 0),
                             (task_id, worktree, saved["pr"], saved["fix"]))
            self.assertIn("current Audit 9 collection task contract", reason)
            self.assertIn("CRAWL-14", "\n".join(node["acceptance"]))

    def test_resume_waits_for_dependencies_and_keeps_previous_states(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "program.json"
            state = root / "state"
            state.mkdir()
            path.write_text(json.dumps(supervisor_plan()))
            for task_id in RESUME_TASKS:
                write_state(state, task_id, "SKIPPED", note="dependency parked/blocked",
                            fix=0, hist=[f"original {task_id}"])
            write_state(state, "T-DT-04", "PARKED", fix=6, fable_fix=2, infra_fail=5, err=3,
                        hist=["previous review", "parked"], lease={"expires": 9999999999},
                        retry_after=9999999999, issue=143, pr=144, head="a" * 40, base="b" * 40,
                        rev_cache={"head": "a" * 40, "v": {"glm": "pass"}}, note="fix rounds exhausted")
            write_state(state, UNFINISHED[4], "NEW", hist=["owner approval"])
            write_state(state, "unrelated", "PARKED", hist=["outside the handoff"])
            original = snapshot(state)
            stale = run_projection(root, "--resume")
            self.assertEqual(2, stale.returncode)
            self.assertIn("install the projected plan", stale.stderr)
            self.assertEqual(original, snapshot(state))

            result = run_projection(path, "--emit")
            self.assertEqual(0, result.returncode, result.stderr)
            path.write_text(result.stdout)
            with (state / "daemon.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                locked = run_projection(root, "--resume")
                self.assertEqual(2, locked.returncode)
                self.assertIn("stop the supervisor", locked.stderr)
                self.assertEqual(original, snapshot(state))

            nodes = {n["id"]: n for n in json.loads(result.stdout)["nodes"]}
            for task_id in RESUME_TASKS:
                with self.subTest(task_id=task_id):
                    for dep in nodes[task_id]["deps"]:
                        write_state(state, dep, "MERGED", hist=[f"merged {dep}"])
                    resumed = run_projection(root, "--resume")
                    self.assertEqual(0, resumed.returncode, resumed.stderr)
                    saved = json.loads((state / f"{task_id}.json").read_text())
                    old = json.loads(original[f"{task_id}.json"])
                    phase = "REVIEW" if task_id == "T-DT-04" else "NEW"
                    self.assertEqual(phase, saved["phase"])
                    self.assertEqual(old, saved["pre_collection_handoff"])
                    self.assertEqual(old["hist"], saved["hist"][:-1])
                    self.assertIn(f"{phase} Audit 9 collection handoff requeued from {old['phase']}",
                                  saved["hist"][-1])
                    self.assertEqual(0, saved["fix"])
                    if phase == "REVIEW":
                        self.assertIn("current Audit 9 collection task contract", saved["force_fix"])
                        for field in ("pr", "issue", "head", "base"):
                            self.assertEqual(old[field], saved[field])
                        for field in ("fable_fix", "infra_fail", "retry_after", "lease", "err", "rev_cache"):
                            self.assertNotIn(field, saved)
                    for later in RESUME_TASKS[RESUME_TASKS.index(task_id) + 1:]:
                        self.assertEqual(original[f"{later}.json"], snapshot(state)[f"{later}.json"])
                    before = snapshot(state)
                    retry = run_projection(root, "--resume")
                    self.assertEqual(0, retry.returncode, retry.stderr)
                    self.assertEqual(before, snapshot(state))
            self.assertEqual(original[f"{UNFINISHED[4]}.json"], snapshot(state)[f"{UNFINISHED[4]}.json"])
            self.assertEqual(original["unrelated.json"], snapshot(state)["unrelated.json"])
            self.assertEqual(result.stdout, path.read_text())

            write_state(state, "T-DT-04", "DECISION_REQUIRED", hist=["operator decision"])
            write_state(state, "T-DT-06", "SKIPPED", hist=["manual skip"], note="operator skip")
            before = snapshot(state)
            retry = run_projection(root, "--resume")
            self.assertEqual(0, retry.returncode, retry.stderr)
            self.assertEqual(before, snapshot(state))

    def test_missing_canonical_dependency_refuses_to_emit(self):
        for missing, message in (
            ("T-DT-01", "missing canonical task node: T-DT-01"),
            ("T-KN-09", "missing T-DT-06 prerequisite nodes: T-KN-09"),
        ):
            with self.subTest(missing=missing), TemporaryDirectory() as tmp:
                plan = supervisor_plan()
                plan["nodes"] = [n for n in plan["nodes"] if n["id"] != missing]
                path = Path(tmp) / "program.json"
                path.write_text(json.dumps(plan))
                result = run_projection(path, "--emit")
                self.assertEqual(2, result.returncode)
                self.assertIn(message, result.stderr)
                self.assertEqual("", result.stdout)

        for task_id, missing in (("T-OP-07", "T-DT-05"), ("T-OP-07", "T-OP-05"),
                                 ("T-OP-08", "T-OP-07")):
            with self.subTest(task_id=task_id, missing=missing), TemporaryDirectory() as tmp:
                plan = supervisor_plan()
                node = next(n for n in plan["nodes"] if n["id"] == task_id)
                node["deps"].remove(missing)
                path = Path(tmp) / "program.json"
                path.write_text(json.dumps(plan))
                result = run_projection(path, "--emit")
                self.assertEqual(2, result.returncode)
                self.assertIn("T-OP-07", result.stderr)
                self.assertEqual("", result.stdout)

    def test_resume_reports_stale_external_gate_without_dispatching_it(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "program.json"
            state = root / "state"
            state.mkdir()
            program = supervisor_plan()
            program["nodes"] = [n for n in program["nodes"] if n["id"] != "T-OP-10"]
            gate = next(n for n in program["nodes"] if n["id"] == "T-OP-02")
            gate["deps"] = ["T-MB-02", "T-KN-07"]
            path.write_text(json.dumps(program))
            candidate = run_projection(path, "--emit")
            self.assertEqual(0, candidate.returncode, candidate.stderr)
            path.write_text(candidate.stdout)
            for task_id in ("T-DT-03", "T-OP-02"):
                write_state(state, task_id, "SKIPPED", note="dependency parked/blocked")
            for task_id in ("T-DT-02", "T-MB-02", "T-KN-07", "T-KN-06"):
                write_state(state, task_id, "MERGED")
            before = snapshot(state)
            resumed = run_projection(root, "--resume")
            self.assertEqual(0, resumed.returncode, resumed.stderr)
            self.assertIn("T-OP-02 blocked: install canonical prerequisites: T-KN-06, T-OP-10", resumed.stdout)
            self.assertIn("T-OP-10 blocked: missing from the installed plan", resumed.stdout)
            self.assertNotIn("requeued as", resumed.stdout)
            self.assertEqual(before, snapshot(state))


if __name__ == "__main__":
    unittest.main()
