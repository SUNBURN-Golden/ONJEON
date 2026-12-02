"""Project the collection plan or requeue its eligible tasks in a stopped supervisor."""

import argparse
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
REHEARSAL_OWNERS = ("T-DT-05", "T-OP-05")
OWNERS = ("T-DT-03", "T-DT-04", *REHEARSAL_OWNERS)
REQUEUE_TASKS = (*OWNERS, "T-DT-06", "T-OP-07")
COLLECTION_TASKS = ("T-DT-01", "T-DT-02", *REQUEUE_TASKS)
ADAPTER_FORMAT_CRITERION = "CRAWL-14 형식 분류:"
AUDIT_NODE_RE = re.compile(r"^audit\d+-")
FINAL_HOLD_NOTE = "Audit 9 collection handoff hold: waiting for canonical prerequisites"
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


def is_protected_final_dep(task_id, tasks):
    """Canonical tasks, decision gates, and owner directives cannot be retired from T-OP-08."""
    return task_id in tasks or task_id.startswith(("DEC-", "owner-"))


def import_missing_prereqs(program, nodes, tasks, fresh_nodes):
    """Import missing canonical prerequisite nodes (and their missing deps) from fresh_nodes."""
    queue = []
    for owner in (*COLLECTION_TASKS, "T-OP-08"):
        for dep in tasks[owner]["prereq_tasks"]:
            if dep not in nodes and dep not in queue:
                queue.append(dep)
        if owner == "T-OP-08":
            for dep in tasks[owner]["prereq_tasks"]:
                task = tasks.get(dep, {})
                if task.get("canon_change"):
                    gate = f"DEC-CANON-{dep}"
                    if gate not in nodes and gate not in queue:
                        queue.append(gate)
                    for subdep in task.get("prereq_tasks", []):
                        if subdep not in nodes and subdep not in queue:
                            queue.append(subdep)
    needed = set()
    stack = list(queue)
    while stack:
        task_id = stack.pop()
        if task_id in nodes or task_id in needed:
            continue
        if task_id not in fresh_nodes:
            raise ValueError(f"supervisor importer did not produce required prerequisite node: {task_id}")
        needed.add(task_id)
        for dep in fresh_nodes[task_id].get("deps", []):
            if dep not in nodes and dep not in needed:
                stack.append(dep)
    if not needed:
        return []
    imported = [json.loads(json.dumps(fresh_nodes[task_id])) for task_id in fresh_nodes if task_id in needed]
    for node in imported:
        if node["id"] in RETIRED_CRAWL:
            raise ValueError(f"cannot import retired node: {node['id']}")
        if node.get("final"):
            node["final"] = False
    insert_at = next((i for i, n in enumerate(program["nodes"]) if n["id"] == "T-OP-08"),
                     len(program["nodes"]))
    program["nodes"][insert_at:insert_at] = imported
    for node in imported:
        nodes[node["id"]] = node
    return [node["id"] for node in imported]


def project(program, tasks, *, fresh_nodes=None, retire_final_deps=()):
    """Refresh the imported collection contracts and retire superseded dependencies."""
    nodes = {node["id"]: node for node in program["nodes"]}
    if len(nodes) != len(program["nodes"]):
        raise ValueError("duplicate supervisor node ID")
    require_rehearsal_path(nodes, "deps")
    require_rehearsal_path(tasks, "prereq_tasks")
    changed = []
    if fresh_nodes is not None:
        changed.extend(import_missing_prereqs(program, nodes, tasks, fresh_nodes))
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
    required_final = tasks["T-OP-08"]["prereq_tasks"]
    if missing := set(required_final).difference(nodes):
        raise ValueError(f"missing T-OP-08 prerequisite nodes: {', '.join(sorted(missing))}")
    for dep in required_final:
        dep_task = tasks[dep]
        if dep_task.get("canon_change"):
            dep_node = nodes[dep]
            dep_required = [*dep_task["prereq_tasks"], f"DEC-CANON-{dep}"]
            if missing := set(dep_required).difference(nodes):
                raise ValueError(f"missing {dep} prerequisite nodes: {', '.join(sorted(missing))}")
            dep_deps = include(dep_node["deps"], dep_required)
            dep_updates = {}
            if dep_deps != dep_node["deps"]:
                dep_updates["deps"] = dep_deps
            if dep_node.get("final"):
                dep_updates["final"] = False
            if dep_updates:
                dep_node.update(dep_updates)
                if dep not in changed:
                    changed.append(dep)

    retired_final_raw = program.get("retired_final_deps")
    if retired_final_raw is not None:
        if not isinstance(retired_final_raw, list) or not all(isinstance(item, str) for item in retired_final_raw):
            raise ValueError("retired_final_deps must be a list of task IDs")
        if bad_protected := sorted(item for item in retired_final_raw if is_protected_final_dep(item, tasks)):
            raise ValueError(f"retired_final_deps cannot include protected tasks: {', '.join(bad_protected)}")
        if bad_crawl := sorted(set(retired_final_raw) & RETIRED_CRAWL):
            raise ValueError(f"retired_final_deps cannot include retired CRAWL nodes: {', '.join(bad_crawl)}")
    retired_final = list(dict.fromkeys(retired_final_raw or []))
    retired_final_changed = False
    for dep in retire_final_deps:
        if is_protected_final_dep(dep, tasks):
            raise ValueError(f"cannot retire protected dependency from T-OP-08: {dep}")
        if dep in RETIRED_CRAWL:
            raise ValueError(f"{dep} is already retired by the collection handoff")
        if dep not in final["deps"] and dep not in retired_final:
            raise ValueError(f"unknown T-OP-08 dependency to retire: {dep}")
        if dep not in retired_final:
            retired_final.append(dep)
            retired_final_changed = True
    retired_final.sort()
    if retired_final_raw is not None and retired_final != retired_final_raw:
        retired_final_changed = True

    drop_from_final = {"CRAWL-13-runbook", *retired_final}
    required_audits = [
        node["id"] for node in program["nodes"]
        if AUDIT_NODE_RE.match(node["id"])
        and node["id"] not in retired_final
        and node["id"] not in RETIRED_CRAWL
    ]
    final_deps = [dep for dep in include(final["deps"], [*required_final, *required_audits])
                  if dep not in drop_from_final]
    final_changed = final_deps != final["deps"] or retired_final_changed
    if final_deps != final["deps"]:
        final["deps"] = final_deps
    if retired_final:
        program["retired_final_deps"] = retired_final
    if final.get("final") is not True:
        # onjeonloop.py attaches run_pending_audit() nodes to the unique final=True node
        # and accepts PARKED/DECISION_REQUIRED historical audits there. Keep final=True
        # and enforce canonical prerequisite completion via --resume holding T-OP-08.
        final["final"] = True
        final_changed = True
    if final_changed:
        changed.append("T-OP-08")

    # run_round() iterates nodes, even when a previously parked state is requeued.
    # Keep complete definitions outside that list. State/merge records live separately.
    for task_id, node in nodes.items():
        if task_id != "T-OP-08" and task_id not in RETIRED_CRAWL and node.get("final"):
            raise ValueError(f"only T-OP-08 may carry final=true: {task_id}")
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
        final_deps = set(nodes["T-OP-08"]["deps"])
        pending = {}
        visited = set()

        def report_no_diff(task_id):
            if task_id in visited:
                return
            visited.add(task_id)
            old = read_state(state_dir, task_id)
            note = old.get("note", "supervisor review required")
            if not is_protected_final_dep(task_id, tasks) and task_id in final_deps:
                print(f"{task_id} blocked: NO_DIFF ({note}; resolve and merge, or retire from "
                      f"T-OP-08 with --retire-final-dep {task_id})")
            else:
                print(f"{task_id} blocked: NO_DIFF ({note})")

        def requeue(task_id):
            if task_id in visited:
                return
            visited.add(task_id)
            if task_id not in nodes:
                print(f"{task_id} blocked: missing from the installed plan")
                return
            old = read_state(state_dir, task_id)
            phase = old["phase"]
            if phase == "PARKED" and old.get("agy_requeue"):
                rq = old["agy_requeue"]
                detail = (f"order={rq.get('order', 999)}, to={rq.get('to', 'REVIEW')}"
                          if isinstance(rq, dict) else "pending")
                print(f"{task_id} blocked: PARKED (agy_requeue {detail}; supervisor will promote)")
                return
            parked_adapter = (task_id == "T-DT-04" and phase == "PARKED"
                              and "pre_collection_handoff" not in old
                              and not old.get("agy_used"))
            skipped_dependency = (task_id in tasks and phase == "SKIPPED"
                                  and old.get("note") == "dependency parked/blocked")
            if not (parked_adapter or skipped_dependency):
                if phase == "NO_DIFF" and not is_protected_final_dep(task_id, tasks) and task_id in final_deps:
                    note = old.get("note", "supervisor review required")
                    print(f"{task_id} blocked: NO_DIFF ({note}; resolve and merge, or retire from "
                          f"T-OP-08 with --retire-final-dep {task_id})")
                elif phase in ("PARKED", "SKIPPED", "NO_DIFF", "DECISION_REQUIRED"):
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
            state.update(phase=new_phase, fix=0, note=note, hist=[*hist, entry],
                         pre_collection_handoff=old.get("pre_collection_handoff", old))
            if new_phase == "REVIEW":
                state["force_fix"] = (FIX_INSTRUCTION if task_id in OWNERS else
                                      "Resume the existing branch against its task contract. "
                                      "Address the previous review findings and rerun the task tests.")
            pending[task_id] = state

        def reconcile_final_gate():
            visited.add("T-OP-08")
            old = read_state(state_dir, "T-OP-08")
            phase = old["phase"]
            installed = nodes["T-OP-08"]["deps"]
            required = tasks["T-OP-08"]["prereq_tasks"]
            canonical_deps = [dep for dep in include(installed, required) if dep in tasks]
            unmerged_canonical = [dep for dep in canonical_deps
                                  if dep not in nodes or read_state(state_dir, dep)["phase"] != "MERGED"]
            no_diff_deps = [dep for dep in installed
                            if dep in nodes and read_state(state_dir, dep)["phase"] == "NO_DIFF"]

            for dep in unmerged_canonical:
                requeue(dep)
            if phase != "MERGED":
                for dep in no_diff_deps:
                    report_no_diff(dep)

            if phase == "PARKED" and old.get("agy_requeue"):
                rq = old["agy_requeue"]
                detail = (f"order={rq.get('order', 999)}, to={rq.get('to', 'REVIEW')}"
                          if isinstance(rq, dict) else "pending")
                print(f"T-OP-08 blocked: PARKED (agy_requeue {detail}; supervisor will promote)")
                return

            is_new = phase == "NEW"
            is_managed_skip = (phase == "SKIPPED"
                               and (bool(old.get("collection_handoff_hold"))
                                    or old.get("note") == "dependency parked/blocked"))
            if not (is_new or is_managed_skip):
                if phase in ("PARKED", "SKIPPED", "NO_DIFF", "DECISION_REQUIRED"):
                    print(f"T-OP-08 blocked: {phase} ({old.get('note', 'supervisor review required')})")
                return

            if unmerged_canonical:
                print(f"T-OP-08 waiting for: {', '.join(unmerged_canonical)}")
                if is_new:
                    hist = old.get("hist", [])
                    if not isinstance(hist, list) or (old.get("pr") and not old.get("head")):
                        raise ValueError("T-OP-08 has an invalid history or incomplete PR state")
                    state = old.copy()
                    entry = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} SKIPPED {FINAL_HOLD_NOTE}"
                    state.update(phase="SKIPPED", fix=old.get("fix", 0), note=FINAL_HOLD_NOTE,
                                 hist=[*hist, entry], collection_handoff_hold=True,
                                 pre_collection_handoff=old.get("pre_collection_handoff", old))
                    pending["T-OP-08"] = state
                return

            if no_diff_deps:
                print(f"T-OP-08 waiting for: {', '.join(no_diff_deps)}")
                return

            if is_managed_skip:
                hist = old.get("hist", [])
                if not isinstance(hist, list) or (old.get("pr") and not old.get("head")):
                    raise ValueError("T-OP-08 has an invalid history or incomplete PR state")
                state = old.copy()
                for field in ("retry_after", "lease", "infra_fail", "err", "transient", "force_fix",
                              "fable_fix", "rev_cache", "reviews", "review_models", "review_incomplete",
                              "collection_handoff_hold"):
                    state.pop(field, None)
                new_phase = "REVIEW" if old.get("pr") else "NEW"
                note = f"Audit 9 collection handoff requeued from {phase}"
                entry = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {new_phase} {note}"
                state.update(phase=new_phase, fix=0, note=note, hist=[*hist, entry],
                             pre_collection_handoff=old.get("pre_collection_handoff", old))
                if new_phase == "REVIEW":
                    state["force_fix"] = (
                        "Resume the existing branch against its task contract. "
                        "Address the previous review findings and rerun the task tests."
                    )
                pending["T-OP-08"] = state

        for task_id in REQUEUE_TASKS:
            requeue(task_id)
        reconcile_final_gate()

        for task_id, state in pending.items():
            replace_state(state_dir / f"{task_id}.json", state)
            action = "held as" if state.get("collection_handoff_hold") else "requeued as"
            print(f"{task_id} {action} {state['phase']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("program", type=Path, nargs="?", help="existing supervisor program.json")
    source.add_argument("--fresh", type=Path, metavar="ONJEONLOOP.PY",
                        help="import the checkout with the trusted supervisor and print a fresh plan")
    source.add_argument("--resume", type=Path, metavar="RUN_DIR",
                        help="requeue eligible collection tasks in a stopped supervisor with the projected plan")
    parser.add_argument("--emit", action="store_true", help="print the candidate plan as JSON")
    parser.add_argument("--supervisor", type=Path, metavar="ONJEONLOOP.PY",
                        help="import missing canonical prerequisite nodes from the trusted supervisor into an existing plan")
    parser.add_argument("--retire-final-dep", action="append", default=[], metavar="TASK_ID",
                        help="explicitly retire a non-canonical T-OP-08 dependency (e.g. a resolved NO_DIFF audit)")
    args = parser.parse_args()
    if args.resume and args.emit:
        parser.error("--resume and --emit cannot be combined")
    if args.supervisor and (args.fresh or args.resume):
        parser.error("--supervisor can only be used with an existing program.json")
    if args.retire_final_dep and (args.fresh or args.resume):
        parser.error("--retire-final-dep can only be used with an existing program.json")
    try:
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        tasks = {task["id"]: task for task in contract["tasks"]}
        if args.resume:
            resume(args.resume, tasks)
            return 0
        program = (fresh_program(args.fresh, contract) if args.fresh else
                   json.loads(args.program.read_text(encoding="utf-8")))
        fresh_nodes = None
        if args.supervisor:
            fresh = fresh_program(args.supervisor, contract)
            fresh_nodes = {node["id"]: node for node in fresh["nodes"]}
        changed = project(program, tasks, fresh_nodes=fresh_nodes,
                          retire_final_deps=args.retire_final_dep)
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
