"""Regression coverage for the CRAWL handoff to the canonical task and runner plans."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
DECISION = ROOT / "docs/decisions/audit9-collection-plan-fork.md"
PROJECT = ROOT / "tools/project_collection_plan.py"


def imported_node(task_id):
    spec = {"inputs": [], "outputs": [], "produces": [], "consumes": [], "zone": "existing"}
    return {"id": task_id, "spec": json.dumps(spec), "acceptance": ["supervisor check"],
            "tests": [], "tests_all": [], "allowed_paths": [], "conflict_paths": [],
            "deps": ["existing-prerequisite"], "forbidden_paths": ["existing restriction"]}


def supervisor_plan():
    return {"nodes": [
        imported_node("T-DT-05"), imported_node("T-OP-05"),
        {"id": "T-OP-07", "deps": ["T-OP-05", "T-DT-05"]},
        {"id": "T-OP-08", "deps": ["T-OP-07", "CRAWL-13-runbook", "later-audit"], "final": True},
        {"id": "CRAWL-13-runbook", "deps": ["CRAWL-12-systemd-unit-template"]},
        {"id": "CRAWL-12-systemd-unit-template", "deps": []},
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

    def test_existing_program_can_be_projected_without_changing_history_or_other_dependencies(self):
        plan = supervisor_plan()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "program.json"
            original = json.dumps(plan)
            path.write_text(original)
            check = run_projection(path)
            self.assertEqual(1, check.returncode, check.stderr)
            self.assertIn("T-DT-05, T-OP-05, T-OP-08", check.stdout)
            result = run_projection(path, "--emit")
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(original, path.read_text())
            projected = json.loads(result.stdout)
            nodes = {node["id"]: node for node in projected["nodes"]}
            self.assertEqual([n["id"] for n in plan["nodes"]], list(nodes))
            for original_node in plan["nodes"]:
                task_id = original_node["id"]
                node = nodes[task_id]
                if task_id == "T-OP-08":
                    expected = {**original_node, "deps": ["T-OP-07", "later-audit"]}
                    self.assertEqual(expected, node)
                elif task_id in ("T-DT-05", "T-OP-05"):
                    task = self.tasks[task_id]
                    self.assertEqual(["supervisor check", *task["done_criteria"]], node["acceptance"])
                    self.assertEqual(task["tests"], node["tests"])
                    self.assertEqual(task["tests"], node["tests_all"])
                    spec = json.loads(node["spec"])
                    for key in ("inputs", "outputs", "produces", "consumes"):
                        self.assertEqual(task[key], spec[key])
                    self.assertEqual("existing", spec["zone"])
                    for key in ("allowed_paths", "conflict_paths"):
                        self.assertEqual(task[key], node[key])
                    for key in ("deps", "forbidden_paths"):
                        self.assertEqual(original_node[key], node[key])
                else:
                    self.assertEqual(original_node, node)
            path.write_text(result.stdout)
            self.assertEqual(0, run_projection(path).returncode)
            self.assertEqual(projected, json.loads(run_projection(path, "--emit").stdout))

    def test_missing_canonical_dependency_refuses_to_emit(self):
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
