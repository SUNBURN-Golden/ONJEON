"""Check the supervisor's collection handoff or print an updated plan to stdout."""

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
REHEARSAL_OWNERS = ("T-DT-05", "T-OP-05")
OWNERS = ("T-DT-04", *REHEARSAL_OWNERS)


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
    for owner in OWNERS:
        node, task = nodes[owner], tasks[owner]
        # program.json serializes the imported task spec as a JSON string.
        spec = json.loads(node["spec"])
        projected = spec.copy()
        for field in ("inputs", "outputs", "produces", "consumes"):
            projected[field] = include(spec[field], task[field])
        # Phase gates travel in the builder's spec. Graph deps would block fixture work as well.
        for field in ("decision_gates", "blocked_by", "notes"):
            projected[field] = task[field]
        updates = {}
        if owner == "T-DT-04":
            if not set(task["prereq_tasks"]).issubset(nodes):
                raise ValueError("missing T-DT-04 prerequisite in the supervisor plan")
            deps = include(node["deps"], task["prereq_tasks"])
            # D-04 is resolved. O19 belongs only to the real_data phase.
            deps = [dep for dep in deps if dep not in ("DEC-D-04", "DEC-O19", "O19")]
            if deps != node["deps"]:
                updates["deps"] = deps
        if projected != spec:
            updates["spec"] = json.dumps(projected, ensure_ascii=False)
        for field, source in (("acceptance", "done_criteria"), ("tests", "tests"),
                              ("tests_all", "tests"), ("allowed_paths", "allowed_paths"),
                              ("conflict_paths", "conflict_paths")):
            values = include(node[field], task[source])
            if values != node[field]:
                updates[field] = values
        if updates:
            node.update(updates)
            changed.append(owner)

    final = nodes["T-OP-08"]
    if "CRAWL-13-runbook" in final["deps"]:
        final["deps"] = [dep for dep in final["deps"] if dep != "CRAWL-13-runbook"]
        changed.append("T-OP-08")
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--emit", action="store_true", help="print the candidate plan as JSON")
    args = parser.parse_args()
    try:
        program = json.loads(args.program.read_text(encoding="utf-8"))
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        changed = project(program, {task["id"]: task for task in contract["tasks"]})
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(2, f"invalid collection plan: {error}\n")
    if args.emit:
        json.dump(program, sys.stdout, indent=1, ensure_ascii=False)
        print()
    elif changed:
        print("Supervisor changes pending: " + ", ".join(changed))
        return 1
    else:
        print("Supervisor collection plan matches the handoff.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
