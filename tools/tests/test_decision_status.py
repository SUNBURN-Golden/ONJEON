"""Audit 8 regressions for decision records and generated status tables."""
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import decision_status as sync


class DecisionStatusSync(unittest.TestCase):
    def setUp(self):
        self.root = sync.ROOT
        self.registry = json.loads((self.root / sync.REGISTRY).read_text(encoding="utf-8"))
        self.index = self.registry["decision_index"]
        self.ledger = (self.root / sync.LEDGER).read_text(encoding="utf-8")
        self.purpose = (self.root / sync.PURPOSE).read_text(encoding="utf-8")
        self.record_names = {path.stem for path in (self.root / "docs/decisions").glob("DEC-*.md")}
        self.metadata = sync.ledger_metadata(self.ledger, self.record_names)

    def test_generated_outputs_match_committed_tables(self):
        for path, expected in sync.projections(self.root):
            with self.subTest(path=path):
                self.assertEqual((self.root / path).read_text(encoding="utf-8"), expected)

    def test_every_dec_record_and_actual_task_phase_has_an_index_entry(self):
        self.assertEqual(self.record_names, {
            Path(entry["record_ref"]).stem
            for entry in self.index.values() if entry["record_ref"]
        })
        for gate, entry in self.index.items():
            with self.subTest(gate=gate):
                self.assertEqual(set(entry), {"status", "decided_by", "record_ref", *sync.PHASES})
                for phase in sync.PHASES:
                    self.assertEqual(entry[phase], [
                        task["id"] for task in self.registry["tasks"]
                        if gate in task["decision_gates"][phase]
                    ])
        o19 = self.index["O19"]
        self.assertEqual((o19["status"], o19["decided_by"], o19["record_ref"]), ("open", None, None))
        self.assertEqual(o19["real_data"], ["T-DT-04"])

    def test_no_status_promotes_pending_or_provisional_records_to_owner_decisions(self):
        for gate in ("D-09", "D-10", "D-15", "O03"):
            with self.subTest(gate=gate):
                entry = self.index[gate]
                self.assertEqual(entry["status"], "scope_only" if gate == "O03" else "awaiting_audit")
                self.assertIsNone(entry["decided_by"])
                self.assertEqual(entry["record_ref"], f"docs/decisions/DEC-{gate}.md")
        for gate in ("D-02", "D-07", "D-08", "D-16", "O04", "O12"):
            with self.subTest(gate=gate):
                self.assertTrue(self.index[gate]["status"].startswith("provisional"))
                self.assertIn("Fable 5.1", self.index[gate]["decided_by"])

    def test_d12_is_scoped_to_app_and_still_has_its_release_assignments(self):
        for gate in ("D-12", "O16"):
            self.assertEqual(self.index[gate]["status"], "scope_resolved")
            self.assertEqual(self.index[gate]["decided_by"], "준태님(소유자)")
            self.assertEqual(self.index[gate]["record_ref"], "docs/decisions/DEC-D-12.md")
        self.assertEqual(self.index["D-12"]["release"], ["T-AP-02", "T-OP-07"])
        self.assertFalse(any(self.index["O16"][phase] for phase in sync.PHASES))
        summary = next(line for line in self.ledger.splitlines() if line.startswith("| [O16]("))
        self.assertIn("공개 저장소의 새 원문 발췌 추가·그 밖의 재배포 조건은 잔여", summary)

    def test_repo_ledger_records_only_the_existing_d12_app_display_decision(self):
        ledger = json.loads((self.root / sync.INDEX).read_text(encoding="utf-8"))
        self.assertEqual(ledger["version"], 1)
        self.assertEqual(
            {gate: {k: v for k, v in entry.items() if k != "recorded"}
             for gate, entry in ledger["decisions"].items()},
            self.index,
        )
        decisions = ledger["decisions"]
        self.assertEqual(decisions["D-12"]["recorded"], {"release": ["T-AP-02", "T-OP-07"]})
        for gate in ("D-02", "D-09", "D-10", "D-15", "O03", "O16", "O19"):
            with self.subTest(gate=gate):
                self.assertEqual(decisions[gate]["recorded"], {})
        rehearsal = next(task for task in self.registry["tasks"] if task["id"] == "T-OP-07")
        pending = {
            phase: [gate for gate in gates
                    if rehearsal["id"] not in decisions[gate]["recorded"].get(phase, [])]
            for phase, gates in rehearsal["decision_gates"].items()
        }
        self.assertEqual(pending, {"start": ["D-03"], "real_data": [], "merge": [], "release": ["D-17", "D-18"]})
        for path in sync.GATE_TABLES:
            rows = (self.root / path).read_text(encoding="utf-8").splitlines()
            row = next(line for line in rows if line.startswith("| [D-12]("))
            self.assertEqual(sync.table_cells(row)[-4:], [
                "—", "—", "—", "T-AP-02 (결정 등록), T-OP-07 (결정 등록)",
            ])

    def test_purpose_displays_task_gates_and_scope_decisions(self):
        rows = {}
        lines = self.purpose.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("| # |"):
                self.assertEqual(len(sync.table_cells(line)), len(sync.table_cells(lines[i + 1])))
            if re.match(r"^\| P\d{2} \|", line):
                cells = sync.table_cells(line)
                rows[cells[0]] = cells[-2]
        self.assertEqual(set(rows), {f"P{i:02}" for i in range(1, 21)})
        for purpose, phrases in {
            "P01": ("O19 ‒ 미정",),
            "P02": ("DEC-O02.md) ‒ 위임 결정", "DEC-D-18.md) ‒ 위임 결정"),
            "P03": ("DEC-D-14.md) ‒ 위임 결정",),
            "P04": ("DEC-O03.md) ‒ 범위만 기록·내용 미정",),
            "P14": ("[D-12](../../../decisions/DEC-D-12.md) ‒ 기록 범위 해결",
                    "[O16](../../../decisions/DEC-D-12.md) ‒ 기록 범위 해결"),
            "P19": ("DEC-D-15.md) ‒ 감리 대기·미승인", "DEC-D-16.md) ‒ 잠정 개발 기준"),
        }.items():
            for phrase in phrases:
                with self.subTest(purpose=purpose, phrase=phrase):
                    self.assertIn(phrase, rows[purpose])
        self.assertFalse(any("결정 대기" in cell for cell in rows.values()))

    def test_generating_09_replaces_only_the_status_cell(self):
        original = next(line for line in self.purpose.splitlines() if line.startswith("| P14 |"))
        cells = original.split("|")
        cells[-3] = " 결정 대기 "
        edited = self.purpose.replace(original, "|".join(cells))
        self.assertEqual(
            self.purpose, sync.render_purpose(edited, self.index, self.registry["tasks"])
        )

    def test_missing_or_misdirected_source_records_fail_generation(self):
        with self.assertRaisesRegex(ValueError, "missing DEC rows.*DEC-D-99"):
            sync.ledger_metadata(self.ledger, self.record_names | {"DEC-D-99"})
        bad_link = self.ledger.replace("[DEC-D-12](../decisions/DEC-D-12.md)",
                                       "[DEC-D-12](../decisions/DEC-D-04.md)")
        with self.assertRaisesRegex(ValueError, "invalid DEC reference"):
            sync.ledger_metadata(bad_link, self.record_names)

    def test_task_gate_changes_update_only_their_own_phase_and_require_metadata(self):
        tasks = copy.deepcopy(self.registry["tasks"])
        source = next(task for task in tasks if task["id"] == "T-DT-04")
        source["decision_gates"]["real_data"].remove("O19")
        source["decision_gates"]["merge"].append("O19")
        changed = sync.build_index(self.metadata, tasks)
        self.assertEqual(changed["O19"]["real_data"], [])
        self.assertEqual(changed["O19"]["merge"], ["T-DT-04"])
        source["decision_gates"]["release"].append("D-99")
        with self.assertRaisesRegex(ValueError, "T-DT-04 release: D-99"):
            sync.build_index(self.metadata, tasks)

    def test_malformed_task_gates_are_rejected(self):
        valid = {"id": "T-OP-07", "decision_gates": dict.fromkeys(sync.PHASES, [])}
        for gates in (
            None,
            {"release": ["D-12"]},
            {**valid["decision_gates"], "releases": []},
            {**valid["decision_gates"], "release": "D-12"},
            {**valid["decision_gates"], "release": ["D-12", "D-12"]},
            {**valid["decision_gates"], "release": ["BP-D-12"]},
        ):
            with self.subTest(gates=gates), self.assertRaisesRegex(ValueError, "T-OP-07"):
                sync.build_index(self.metadata, [{**valid, "decision_gates": gates}])
        with self.assertRaisesRegex(ValueError, "duplicate task ID: T-OP-07"):
            sync.build_index(self.metadata, [valid, valid])

    def test_unapproved_and_malformed_recorded_scopes_are_rejected(self):
        entry = self.index["D-12"]
        valid = '\n## 저장소 게이트 등록\n\n```json\n{"release": ["T-AP-02"]}\n```\n'
        for status in ("open", "awaiting_audit", "scope_only"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "cannot register"):
                sync.recorded_gates(valid, "D-12", {**entry, "status": status})
        for source in (
            valid + valid,
            valid.replace("release", "releases"),
            valid.replace('["T-AP-02"]', '["T-AP-02", "T-AP-02"]'),
            valid.replace('["T-AP-02"]', '"T-AP-02"'),
            valid.replace('["T-AP-02"]', '[]'),
            valid.replace('"T-AP-02"]', '"T-AP-02"], "release": ["T-OP-07"]'),
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                sync.recorded_gates(source, "D-12", entry)


class DecisionLedgerCI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.script = Path("tools/decision_status.py")
        paths = [self.script, sync.LEDGER, sync.REGISTRY, sync.INDEX, sync.PURPOSE, *sync.GATE_TABLES]
        paths.extend(path.relative_to(sync.ROOT) for path in (sync.ROOT / sync.DECISIONS).glob("DEC-*.md"))
        for path in paths:
            destination = self.root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(sync.ROOT / path, destination)

    def run_check(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-I", str(self.script), *args],
                                cwd=self.root, capture_output=True, text=True, check=False)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def edit_task_gate(self, task_id, phase, gate, *, remove=False):
        path = self.root / sync.REGISTRY
        data = json.loads(path.read_text(encoding="utf-8"))
        task = next(task for task in data["tasks"] if task["id"] == task_id)
        gates = task["decision_gates"][phase]
        if remove:
            gates.remove(gate)
        else:
            gates.append(gate)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def test_read_only_ci_rejects_missing_or_forged_ledger_and_stale_table(self):
        workflow = (sync.ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("run: python3 -I tools/decision_status.py\n", workflow.split("  design-specs:\n")[1])
        self.run_check()
        index = self.root / sync.INDEX
        table = self.root / sync.GATE_TABLES[0]
        original_index = index.read_bytes()
        original_table = table.read_text(encoding="utf-8")
        index.unlink()
        self.assertIn(str(sync.INDEX), self.run_check(expected=1))
        self.assertFalse(index.exists())
        self.run_check("--write")
        self.assertEqual(index.read_bytes(), original_index)
        edited = json.loads(original_index)
        edited["decisions"]["D-09"]["recorded"] = {"merge": ["T-CT-05"]}
        index.write_text(json.dumps(edited), encoding="utf-8")
        stale_table = original_table.replace("T-AP-02 (결정 등록), T-OP-07 (결정 등록)", "T-AP-02, T-OP-07")
        table.write_text(stale_table, encoding="utf-8")
        diagnostic = self.run_check(expected=1)
        self.assertIn(str(sync.INDEX), diagnostic)
        self.assertIn(str(sync.GATE_TABLES[0]), diagnostic)
        self.assertEqual(json.loads(index.read_text(encoding="utf-8")), edited)
        self.assertEqual(table.read_text(encoding="utf-8"), stale_table)
        self.run_check("--write")
        self.run_check()
        self.assertEqual(index.read_bytes(), original_index)
        self.assertEqual(table.read_text(encoding="utf-8"), original_table)

    def test_registration_cannot_follow_a_task_to_another_phase(self):
        self.edit_task_gate("T-AP-02", "release", "D-12", remove=True)
        self.edit_task_gate("T-AP-02", "start", "D-12")
        message = "D-12 release: registered tasks without this gate: T-AP-02"
        self.assertIn(message, self.run_check(expected=1))
        self.assertIn(message, self.run_check("--write", expected=1))

    def test_new_assignment_stays_pending_even_for_a_registered_decision(self):
        self.edit_task_gate("T-AP-01", "release", "D-12")
        self.edit_task_gate("T-AP-02", "release", "O16")
        diagnostic = self.run_check(expected=1)
        self.assertIn(str(sync.INDEX), diagnostic)
        self.assertIn(str(sync.REGISTRY), diagnostic)
        self.run_check("--write")
        self.run_check()
        decisions = json.loads((self.root / sync.INDEX).read_text(encoding="utf-8"))["decisions"]
        self.assertEqual(decisions["D-12"]["release"], ["T-AP-01", "T-AP-02", "T-OP-07"])
        self.assertEqual(decisions["D-12"]["recorded"], {"release": ["T-AP-02", "T-OP-07"]})
        self.assertEqual(decisions["O16"]["release"], ["T-AP-02"])
        self.assertEqual(decisions["O16"]["recorded"], {})


if __name__ == "__main__":
    unittest.main()
