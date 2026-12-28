"""Produce an offline crosswalk only. Does not update queues, approvals or collection schedules."""
import json
from pathlib import Path

OWNERS = [(4,), (4,), (5,), (4,), (4,), (5,), (1,), (4,), (1,), (3,), (5,), (5,), (0,), (3, 4, 5)]
TASKS = Path(__file__).resolve().parents[1] / "docs/blueprint/proposals/설계검토_결과/tasks.json"


def project(tasks, signals=None):
    keys = [t["id"] for t in tasks]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate canonical task")
    signals = {} if signals is None else signals
    if not isinstance(signals, dict) or set(signals) - {"O17", "O19"}:
        raise ValueError("unknown decision")
    if any(v != "UNREGISTERED" for v in signals.values()):
        raise ValueError("reconcile decision changes with the supervisor before use")
    rows = {}
    for i, group in enumerate(OWNERS, 1):
        owners = ["T-OP-05" if n == 0 else f"T-DT-{n:02}" for n in group]
        if not set(owners).issubset(keys):
            raise ValueError("missing canonical owner")
        rows[f"CRAWL-{i:02}"] = owners
    return {"coverage": rows, "O19": "UNREGISTERED", "O17": "UNREGISTERED",
            "mode": "offline", "domestic_ip": False, "enqueue": [], "dispatch": False}


if __name__ == "__main__":
    print(json.dumps(project(json.loads(TASKS.read_text(encoding="utf-8"))["tasks"]), sort_keys=True))
