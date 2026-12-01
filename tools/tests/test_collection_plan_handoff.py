"""Regression coverage for the CRAWL handoff to the canonical task and runner plans."""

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
TASKS = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
DECISION = ROOT / "docs/decisions/audit9-collection-plan-fork.md"
PROJECT = ROOT / "tools/project_collection_plan.py"
UNFINISHED = ("CRAWL-03-scheduler-queue", "CRAWL-11-runner-memory-bounded",
              "CRAWL-12-systemd-unit-template", "CRAWL-13-runbook")


def imported_node(task_id):
    spec = {"inputs": [], "outputs": [], "produces": [], "consumes": [], "zone": "existing"}
    return {"id": task_id, "spec": json.dumps(spec), "acceptance": ["supervisor check"],
            "tests": [], "tests_all": [], "allowed_paths": [], "conflict_paths": [],
            "deps": ["existing-prerequisite"], "forbidden_paths": ["existing restriction"]}


def supervisor_plan():
    adapter = imported_node("T-DT-04")
    adapter["deps"] = ["DEC-D-04", "T-DT-01", "existing-prerequisite"]
    return {"nodes": [
        imported_node("T-DT-03"), adapter, imported_node("T-DT-05"), imported_node("T-OP-05"),
        {"id": "T-OP-07", "deps": ["T-OP-05", "T-DT-05"]},
        {"id": "T-OP-08", "deps": ["T-OP-07", "CRAWL-13-runbook", "later-audit"], "final": True},
        {"id": "CRAWL-02-polite-fetch", "deps": []},
        {"id": UNFINISHED[0], "deps": ["CRAWL-02-polite-fetch"], "spec": "parked scheduler"},
        {"id": UNFINISHED[1], "deps": [UNFINISHED[0]]},
        {"id": UNFINISHED[2], "deps": [UNFINISHED[1]]},
        {"id": UNFINISHED[3], "deps": [UNFINISHED[2]]},
        {"id": "DEC-D-04", "deps": []},
        {"id": "T-DT-01", "deps": ["DEC-D-04"]},
        {"id": "existing-prerequisite", "deps": []},
        {"id": "later-audit", "deps": []}
    ]}


def run_projection(path, *flags):
    return subprocess.run([sys.executable, "-I", str(PROJECT), *flags, str(path)],
                          capture_output=True, text=True, check=False)


class CollectionPlanHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = {t["id"]: t for t in json.loads(TASKS.read_text())["tasks"]}

    def test_all_thirteen_nodes_have_canonical_owners(self):
        decision = DECISION.read_text()
        mapping = {}
        for row in decision.splitlines():
            if row.startswith("| CRAWL-"):
                _, old, owner, *_ = row.split("|")
                self.assertIn(owner.strip(), self.tasks)
                for task_id in old.strip().split(", "):
                    self.assertNotIn(task_id, mapping)
                    mapping[task_id] = owner.strip()
        owners = ["T-DT-04", "T-DT-04", "T-DT-05", "T-DT-04", "T-DT-04", "T-DT-05",
                  "T-DT-01", "T-DT-04", "T-DT-01", "T-DT-03", "T-DT-05", "T-DT-05", "T-OP-05"]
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
                    expected = {**original_node, "deps": ["T-OP-07", "later-audit"]}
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
            candidate = path / "candidate.json"
            candidate.write_text(result.stdout)
            self.assertEqual(0, run_projection(candidate).returncode)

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
            state = root / "state"
            state.mkdir()
            for task_id in ("T-DT-01", "T-OP-09", "CRAWL-02-polite-fetch"):
                (state / f"{task_id}.json").write_text(json.dumps({"phase": "MERGED"}))
            self.assertIn("DEC-O19", nodes)
            self.assertEqual("NEW", supervisor["sload"]("DEC-O19")["phase"])
            self.assertEqual({"T-DT-01", "T-OP-09"}, set(nodes["T-DT-04"]["deps"]))
            self.assertTrue(supervisor["runnable"]("T-DT-04", nodes["T-DT-04"]))
            for owner in ("T-DT-03", "T-DT-04", "T-DT-05", "T-OP-05"):
                self.assertEqual(self.tasks[owner]["decision_gates"], json.loads(nodes[owner]["spec"])["decision_gates"])

            # Reproduce requeuing the parked scheduler with its prerequisite merged.
            path.write_text(json.dumps(supervisor_plan()))
            for retired in UNFINISHED:
                (state / f"{retired}.json").write_text(json.dumps({"phase": "NEW", "hist": ["requeued"]}))
            self.assertTrue(supervisor["runnable"](UNFINISHED[0], supervisor["nodes"]()[UNFINISHED[0]]))
            before = {p: p.read_bytes() for p in state.iterdir()}
            result = run_projection(path, "--emit")
            self.assertEqual(0, result.returncode, result.stderr)
            path.write_text(result.stdout)
            runnable = {tid for tid, n in supervisor["nodes"]().items() if supervisor["runnable"](tid, n)}
            self.assertTrue(runnable.isdisjoint(UNFINISHED))
            self.assertTrue(supervisor["nodes"]().keys().isdisjoint(UNFINISHED))
            self.assertEqual(before, {p: p.read_bytes() for p in state.iterdir()})

    def test_missing_canonical_dependency_refuses_to_emit(self):
        with TemporaryDirectory() as tmp:
            plan = supervisor_plan()
            plan["nodes"] = [n for n in plan["nodes"] if n["id"] != "T-DT-01"]
            path = Path(tmp) / "program.json"
            path.write_text(json.dumps(plan))
            result = run_projection(path, "--emit")
            self.assertEqual(2, result.returncode)
            self.assertIn("T-DT-04 prerequisite", result.stderr)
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


if __name__ == "__main__":
    unittest.main()
