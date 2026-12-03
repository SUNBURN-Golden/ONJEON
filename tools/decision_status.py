#!/usr/bin/env python3
"""Generate or check the decision index and its Markdown projections."""
import argparse
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = Path("docs")
BUNDLE = DOCS / "blueprint/proposals/설계검토_결과"
LEDGER = DOCS / "blueprint/DECISIONS.md"
DECISIONS = DOCS / "decisions"
INDEX = DECISIONS / "index.json"
REGISTRY = BUNDLE / "tasks.json"
PURPOSE = BUNDLE / "09_제품목적_대응표.md"
GATE_TABLES = (BUNDLE / "README.md", BUNDLE / "03_작업명세.md")
PHASES = ("start", "real_data", "merge", "release")
STATUS_LABELS = {
    "scope_resolved": "기록 범위 해결",
    "provisional_scope_resolved": "기록 범위 해결(잠정 기준)",
    "provisional": "잠정 개발 기준",
    "delegated": "위임 결정",
    "conditional": "조건부 승인",
    "awaiting_audit": "감리 대기·미승인",
    "scope_only": "범위만 기록·내용 미정",
    "partially_superseded": "부분 대체",
    "open": "미정",
}
SOURCE = ("<!-- decision-status-source:start -->", "<!-- decision-status-source:end -->")
GENERATED = ("<!-- decision-status-table:start -->", "<!-- decision-status-table:end -->")
PURPOSE_COLUMN = "결정 상태(작업·범위)"
GATE_ID = r"(?:D-\d{2}|O\d{2})"
RECORDED_SECTION = "## 저장소 게이트 등록"
UNDECIDED = {"open", "awaiting_audit", "scope_only"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def region(text, markers):
    start, end = markers
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
        raise ValueError(f"expected one ordered region for {start}")
    before, rest = text.split(start)
    body, after = rest.split(end)
    return before, body, after


def table_cells(line):
    return [cell.strip() for cell in line.strip("|").split("|")]


def table_row(cells):
    return "| " + " | ".join(cells) + " |"


def ledger_metadata(ledger, record_names):
    _, source, _ = region(ledger, SOURCE)
    index, seen = {}, set()
    rows = [line for line in source.splitlines() if line.startswith("|")]
    for line in rows[2:]:
        label, _, _, _, status, decided_by = table_cells(line)
        status = status.strip("`")
        link = re.fullmatch(r"\[(DEC-[A-Z0-9-]+|O\d{2})\]\(\.\./decisions/(DEC-[A-Z0-9-]+)\.md\)", label)
        if link:
            name, target = link.groups()
            if target not in record_names or (name.startswith("DEC-") and name != target):
                raise ValueError(f"invalid DEC reference: {label}")
            if name.startswith("DEC-"):
                seen.add(name)
            gate = name.removeprefix("DEC-")
        elif re.fullmatch(rf"`{GATE_ID}`", label):
            gate, target = label.strip("`"), None
        else:
            raise ValueError(f"invalid decision entry: {label}")
        if gate in index or status not in STATUS_LABELS or not decided_by:
            raise ValueError(f"duplicate decision or invalid metadata: {gate}")
        if (status == "open") != (target is None):
            raise ValueError(f"{gate}: only open entries lack a DEC record")
        if (status in UNDECIDED) != (decided_by == "—"):
            raise ValueError(f"{gate}: decided_by must reflect the decision status")
        index[gate] = {
            "status": status,
            "decided_by": None if decided_by == "—" else decided_by,
            "record_ref": f"docs/decisions/{target}.md" if target else None,
        }
    if seen != record_names:
        raise ValueError(f"missing DEC rows in ledger: {', '.join(sorted(record_names - seen))}")
    return index


def build_index(metadata, tasks):
    index = {
        gate: {**entry, **{phase: [] for phase in PHASES}}
        for gate, entry in sorted(metadata.items())
    }
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("tasks must be a nonempty array")
    task_ids = set()
    for task in tasks:
        task_id = task["id"]
        if not isinstance(task_id, str) or not task_id or task_id in task_ids:
            raise ValueError(f"invalid or duplicate task ID: {task_id}")
        task_ids.add(task_id)
        gates = task["decision_gates"]
        if not isinstance(gates, dict) or gates.keys() != set(PHASES):
            raise ValueError(f"{task_id}: decision_gates requires {', '.join(PHASES)}")
        for phase in PHASES:
            ids = gates[phase]
            if (not isinstance(ids, list)
                    or not all(isinstance(gate, str) and re.fullmatch(GATE_ID, gate, re.ASCII) for gate in ids)
                    or len(ids) != len(set(ids))):
                raise ValueError(f"{task_id} {phase}: expected unique decision gate IDs")
            for gate in ids:
                if gate not in index:
                    raise ValueError(f"{task_id} {phase}: {gate} is missing from the decision ledger")
                index[gate][phase].append(task_id)
    return index


def recorded_gates(record, gate, entry):
    """Read an explicit registration and check its scope against the task catalog."""
    sections = re.split(r"(?m)^## ", record)
    heading = RECORDED_SECTION.removeprefix("## ") + "\n"
    matches = [section for section in sections[1:] if section.startswith(heading)]
    if not matches:
        return {}
    blocks = re.findall(r"(?ms)^```json\n(.*?)^```[ \t]*$", matches[0])
    if len(matches) != 1 or len(blocks) != 1:
        raise ValueError(f"{gate}: expected one JSON block in {RECORDED_SECTION}")
    recorded = json.loads(blocks[0], object_pairs_hook=unique_object)
    if entry["status"] in UNDECIDED:
        raise ValueError(f"{gate}: cannot register gates with status {entry['status']}")
    if not isinstance(recorded, dict) or not recorded or recorded.keys() - set(PHASES):
        raise ValueError(f"{gate}: expected recorded gates keyed by phase")
    for phase, tasks in recorded.items():
        if (not isinstance(tasks, list) or not tasks or not all(isinstance(task, str) for task in tasks)
                or len(tasks) != len(set(tasks))):
            raise ValueError(f"{gate} {phase}: expected a nonempty array of unique task IDs")
        unassigned = set(tasks) - set(entry[phase])
        if unassigned:
            raise ValueError(f"{gate} {phase}: registered tasks without this gate: {', '.join(sorted(unassigned))}")
    return recorded


def record_link(gate, entry):
    ref = entry["record_ref"]
    return f"[{gate}](../../../{ref.removeprefix('docs/')})" if ref else gate


def render_gate_table(index):
    columns = ["결정·기록", "상태", "결정자", "시작(start)", "실데이터(real_data)",
               "병합(merge)", "출시·서비스 적용(release)"]
    rows = [table_row(columns), table_row(["---"] * len(columns))]
    for gate, entry in index.items():
        rows.append(table_row([
            record_link(gate, entry), STATUS_LABELS[entry["status"]], entry["decided_by"] or "—",
            *[", ".join(
                f"{task} (결정 등록)" if task in entry["recorded"].get(phase, []) else task
                for task in entry[phase]
            ) or "—" for phase in PHASES],
        ]))
    return "\n".join(rows)


def render_purpose(text, index, tasks):
    task_gates = {
        task["id"]: set().union(*(task["decision_gates"][phase] for phase in PHASES))
        for task in tasks
    }
    lines = []
    for line in text.splitlines(keepends=True):
        if line.startswith("| # |") and table_cells(line.rstrip())[-2] != PURPOSE_COLUMN:
            raise ValueError(f"missing purpose column: {PURPOSE_COLUMN}")
        if re.match(r"^\| P\d{2} \|", line):
            cells = line.split("|")
            purpose_id, task_refs = cells[1].strip(), cells[7]
            if len(cells) != 13:
                raise ValueError(f"{purpose_id}: expected 11 purpose columns")
            refs = [ref.strip().strip("`") for ref in task_refs.split(",")]
            if set(refs) - task_gates.keys():
                raise ValueError(f"{purpose_id}: unknown implementation task")
            gates = set().union(*(task_gates[ref] for ref in refs))
            scope_gates = re.findall(rf"(?<!BP-)\b{GATE_ID}\b", cells[-2], re.ASCII)
            gates.update(set(scope_gates) & index.keys())
            entries = [f"{record_link(gate, index[gate])} ‒ {STATUS_LABELS[index[gate]['status']]}"
                       for gate in sorted(gates)]
            cells[-3] = f" {'<br>'.join(entries) or '—'} "
            line = "|".join(cells)
        lines.append(line)
    return "".join(lines)


def projections(root):
    ledger = (root / LEDGER).read_text(encoding="utf-8")
    records = {path.stem: path for path in (root / DECISIONS).glob("DEC-*.md") if path.is_file()}
    registry = json.loads((root / REGISTRY).read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    index = build_index(ledger_metadata(ledger, records.keys()), registry["tasks"])
    registry["decision_index"] = index
    yield REGISTRY, json.dumps(registry, ensure_ascii=False, indent=2) + "\n"
    decisions = {}
    for gate, entry in index.items():
        # A tracking alias can link to the same source without inheriting its registrations.
        source = records.get(f"DEC-{gate}")
        recorded = recorded_gates(source.read_text(encoding="utf-8"), gate, entry) if source else {}
        decisions[gate] = {**entry, "recorded": recorded}
    yield INDEX, json.dumps({"version": 1, "decisions": decisions}, ensure_ascii=False, indent=2) + "\n"
    for path in GATE_TABLES:
        before, _, after = region((root / path).read_text(encoding="utf-8"), GENERATED)
        yield path, f"{before}{GENERATED[0]}\n{render_gate_table(decisions)}\n{GENERATED[1]}{after}"
    yield PURPOSE, render_purpose((root / PURPOSE).read_text(encoding="utf-8"), index, registry["tasks"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate the committed projections")
    args = parser.parse_args()
    try:
        outputs = list(projections(ROOT))
        stale = [(path, content) for path, content in outputs
                 if not (ROOT / path).is_file() or (ROOT / path).read_text(encoding="utf-8") != content]
        for path, content in stale:
            if args.write:
                (ROOT / path).write_text(content, encoding="utf-8")
                print(f"Updated {path}")
            else:
                print(f"Stale decision status: {path}", file=sys.stderr)
        if stale and not args.write:
            print("Run python3 -I tools/decision_status.py --write", file=sys.stderr)
            return 1
        print("Decision index and tables are synchronized")
        return 0
    except (KeyError, OSError, TypeError, ValueError) as exc:
        print(f"Cannot synchronize decision status: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
