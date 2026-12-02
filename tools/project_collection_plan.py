"""Project the collection plan or requeue its eligible tasks in a stopped supervisor."""

import argparse
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
REHEARSAL_OWNERS = ("T-DT-05", "T-OP-05")
OWNERS = ("T-DT-03", "T-DT-04", *REHEARSAL_OWNERS)
REQUEUE_TASKS = (*OWNERS, "T-DT-06", "T-OP-07")
COLLECTION_TASKS = ("T-DT-01", "T-DT-02", *REQUEUE_TASKS)
RESUME_ROOTS = (*REQUEUE_TASKS, "T-OP-08")
ADAPTER_FORMAT_CRITERION = "CRAWL-14 형식 분류:"
RETIRED_CRAWL = {
    "CRAWL-03-scheduler-queue", "CRAWL-11-runner-memory-bounded",
    "CRAWL-12-systemd-unit-template", "CRAWL-13-runbook", "CRAWL-14-deepseek-flash-extractor",
}
FIX_INSTRUCTION = (
    "Resume the existing branch against the current Audit 9 collection task contract above. "
    "Bring it up to date with main, address the previous review findings, and run the updated task tests."
)


def fresh_program(supervisor_path, contract):
    """Run the installed supervisor's importer on a compatible view of this checkout."""
    spec = importlib.util.spec_from_file_location("onjeonloop", supervisor_path)
    if spec is None or spec.loader is None:
        raise ValueError("expected the path to the installed onjeonloop.py")
    supervisor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(supervisor)

    # The importer iterates every value as a list of task IDs. The catalog also
    # carries decision metadata (including null) alongside the four phase lists.
    index = {gate: {phase: entry[phase] for phase in ("start", "real_data", "merge", "release")}
             for gate, entry in contract["decision_index"].items()}
    with TemporaryDirectory() as directory:
        catalog = Path(directory) / "tasks.json"
        catalog.write_text(json.dumps({**contract, "decision_index": index}), encoding="utf-8")
        supervisor.tasks_file = lambda: (catalog, ROOT)
        nodes = supervisor.import_tasks()
    return {"goal": supervisor.CFG["goal"], "source": str(CONTRACT.relative_to(ROOT)),
            "generated": supervisor.now(), "nodes": nodes}


def require_rehearsal_path(nodes, deps):
    final = nodes["T-OP-08"][deps]
    rehearsal = nodes["T-OP-07"][deps]
    if not isinstance(final, list) or not isinstance(rehearsal, list):
        raise ValueError(f"{deps} must be a list of task IDs")
    if "T-OP-07" not in final or not set(REHEARSAL_OWNERS).issubset(rehearsal):
        raise ValueError(f"{deps} must link T-OP-08 through T-OP-07 to both collection owners")


def include(existing, required):
    if not isinstance(existing, list) or not isinstance(required, list):
        raise ValueError("expected lists in the imported task contract")
    return existing + [item for item in required if item not in existing]


def project(program, tasks):
    """Refresh the imported collection contracts and retire superseded dependencies."""
    nodes = {node["id"]: node for node in program["nodes"]}
    if len(nodes) != len(program["nodes"]):
        raise ValueError("duplicate supervisor node ID")
    require_rehearsal_path(nodes, "deps")
    require_rehearsal_path(tasks, "prereq_tasks")
    changed = []
    for owner in COLLECTION_TASKS:
        if owner not in nodes:
            raise ValueError(f"missing canonical task node: {owner}")
        node, task = nodes[owner], tasks[owner]
        required = task["prereq_tasks"]
        if missing := set(required).difference(nodes):
            raise ValueError(f"missing {owner} prerequisite nodes: {', '.join(sorted(missing))}")
        deps = include(node["deps"], required)
        if owner == "T-DT-04":
            # D-04 is resolved. O19 belongs only to the real_data phase.
            deps = [dep for dep in deps if dep not in ("DEC-D-04", "DEC-O19", "O19")]
        updates = {}
        if deps != node["deps"]:
            updates["deps"] = deps
        if node.get("final"):
            updates["final"] = False
        if owner in OWNERS:
            # program.json serializes the imported task spec as a JSON string.
            spec = json.loads(node["spec"])
            projected = spec.copy()
            for field in ("inputs", "outputs", "produces", "consumes"):
                projected[field] = include(spec[field], task[field])
            # Phase gates travel in the builder's spec. Graph deps would block fixture work as well.
            for field in ("decision_gates", "blocked_by", "notes"):
                projected[field] = task[field]
            if projected != spec:
                updates["spec"] = json.dumps(projected, ensure_ascii=False)
            for field, source in (("acceptance", "done_criteria"), ("tests", "tests"),
                                  ("tests_all", "tests"), ("allowed_paths", "allowed_paths"),
                                  ("conflict_paths", "conflict_paths")):
                existing = node[field]
                if owner == "T-DT-04" and field == "acceptance" and isinstance(existing, list):
                    existing = [criterion for criterion in existing
                                if not (isinstance(criterion, str)
                                        and criterion.startswith(ADAPTER_FORMAT_CRITERION)
                                        and criterion not in task[source])]
                values = include(existing, task[source])
                if values != node[field]:
                    updates[field] = values
        if updates:
            node.update(updates)
            changed.append(owner)

    final = nodes["T-OP-08"]
    final_changed = False
    if "CRAWL-13-runbook" in final["deps"]:
        final["deps"] = [dep for dep in final["deps"] if dep != "CRAWL-13-runbook"]
        final_changed = True
    if final.get("final") is not False:
        # onjeonloop.py treats SKIPPED/PARKED/DECISION_REQUIRED deps as sufficient for
        # final=True nodes. Require T-OP-07 (and every T-OP-08 dep) to be MERGED first.
        final["final"] = False
        final_changed = True
    if final_changed:
        changed.append("T-OP-08")

    # run_round() iterates nodes, even when a previously parked state is requeued.
    # Keep complete definitions outside that list. State/merge records live separately.
    for task_id, node in nodes.items():
        if task_id in RETIRED_CRAWL:
            archive = program.setdefault("retired_nodes", {})
            if not isinstance(archive, dict):
                raise ValueError("retired_nodes must be an object keyed by task ID")
            if task_id in archive and archive[task_id] != node:
                raise ValueError(f"conflicting retired record for {task_id}")
            archive[task_id] = node
            changed.append(task_id)
        elif retired_deps := RETIRED_CRAWL.intersection(node.get("deps", [])):
            raise ValueError(f"{task_id} still depends on retired tasks: {sorted(retired_deps)}")
    program["nodes"] = [n for n in program["nodes"] if n["id"] not in RETIRED_CRAWL]
    return changed


def read_state(directory, task_id):
    path = directory / f"{task_id}.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or not isinstance(state.get("phase"), str):
            raise ValueError(f"{path} must contain a supervisor state with a phase")
        return state
    except FileNotFoundError:
        return {"phase": "NEW"}


def replace_state(path, state):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        staged = Path(file.name)
        try:
            json.dump(state, file, indent=1, ensure_ascii=False)
            file.write("\n")
            file.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def resume(run_dir, tasks):
    """Under the daemon lock, recover eligible skips along the handoff's dependency paths."""
    state_dir = run_dir / "state"
    with (state_dir / "daemon.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("stop the supervisor before requeuing collection tasks") from error
        program = json.loads((run_dir / "program.json").read_text(encoding="utf-8"))
        if changed := project(program, tasks):
            raise ValueError("install the projected plan before requeuing: " + ", ".join(changed))
        nodes = {node["id"]: node for node in program["nodes"]}
        pending = {}
        visited = set()

        def requeue(task_id):
            if task_id in visited:
                return
            visited.add(task_id)
            if task_id not in nodes:
                print(f"{task_id} blocked: missing from the installed plan")
                return
            old = read_state(state_dir, task_id)
            phase = old["phase"]
            parked_adapter = task_id == "T-DT-04" and phase == "PARKED"
            skipped_dependency = (task_id in tasks and phase == "SKIPPED"
                                  and old.get("note") == "dependency parked/blocked")
            if "pre_collection_handoff" in old or not (parked_adapter or skipped_dependency):
                if phase in ("PARKED", "SKIPPED", "NO_DIFF", "DECISION_REQUIRED"):
                    print(f"{task_id} blocked: {phase} ({old.get('note', 'supervisor review required')})")
                return

            installed = nodes[task_id]["deps"]
            required = tasks.get(task_id, {}).get("prereq_tasks", [])
            # Upstream owners may have a newer task contract than the installed plan.
            # Require their edges before reviving a state on the older definition.
            missing = [dep for dep in required if dep not in installed or dep not in nodes]
            waiting = [dep for dep in include(installed, required)
                       if dep not in nodes or read_state(state_dir, dep)["phase"] != "MERGED"]
            if missing:
                print(f"{task_id} blocked: install canonical prerequisites: {', '.join(missing)}")
            if waiting:
                print(f"{task_id} waiting for: {', '.join(waiting)}")
                for dep in waiting:
                    requeue(dep)
            if missing or waiting:
                return

            hist = old.get("hist", [])
            if not isinstance(hist, list) or (old.get("pr") and not old.get("head")):
                raise ValueError(f"{task_id} has an invalid history or incomplete PR state")
            state = old.copy()
            for field in ("retry_after", "lease", "infra_fail", "err", "transient", "force_fix",
                          "fable_fix", "rev_cache", "reviews", "review_models", "review_incomplete"):
                state.pop(field, None)
            new_phase = "REVIEW" if old.get("pr") else "NEW"
            note = f"Audit 9 collection handoff requeued from {phase}"
            entry = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {new_phase} {note}"
            state.update(phase=new_phase, fix=0, note=note, hist=[*hist, entry], pre_collection_handoff=old)
            if new_phase == "REVIEW":
                state["force_fix"] = (FIX_INSTRUCTION if task_id in OWNERS else
                                      "Resume the existing branch against its task contract. "
                                      "Address the previous review findings and rerun the task tests.")
            pending[task_id] = state

        for task_id in RESUME_ROOTS:
            requeue(task_id)

        for task_id, state in pending.items():
            replace_state(state_dir / f"{task_id}.json", state)
            print(f"{task_id} requeued as {state['phase']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("program", type=Path, nargs="?", help="existing supervisor program.json")
    source.add_argument("--fresh", type=Path, metavar="ONJEONLOOP.PY",
                        help="import the checkout with the trusted supervisor and print a fresh plan")
    source.add_argument("--resume", type=Path, metavar="RUN_DIR",
                        help="requeue eligible collection tasks in a stopped supervisor with the projected plan")
    parser.add_argument("--emit", action="store_true", help="print the candidate plan as JSON")
    args = parser.parse_args()
    if args.resume and args.emit:
        parser.error("--resume and --emit cannot be combined")
    try:
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in contract["tasks"]}
        if args.resume:
            resume(args.resume, tasks)
            return 0
        program = (fresh_program(args.fresh, contract) if args.fresh else
                   json.loads(args.program.read_text(encoding="utf-8")))
        changed = project(program, tasks)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(2, f"invalid collection plan: {error}\n")
    if args.emit or args.fresh:
        json.dump(program, sys.stdout, indent=1, ensure_ascii=False)
        print()
    elif changed:
        print("Supervisor changes pending: " + ", ".join(changed))
        return 1
    else:
        print("Supervisor collection plan matches the handoff.")
    return 0


if __name__ == "__main__":
    # Loading a supervisor for a candidate must not write into its installation.
    sys.dont_write_bytecode = True
    sys.exit(main())
