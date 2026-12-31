"""BLUEPRINT의 DEC 기록 지위와 결정 원장 §3의 상태·조건을 대조한다."""
import json
import re
import unittest
from pathlib import Path

from tools.decision_status import PHASES

ROOT = Path(__file__).resolve().parents[2]
RECORDS = tuple(sorted(p.stem for p in (ROOT / "docs/decisions").glob("DEC-*.md")))

LEDGER = ROOT / "docs/blueprint/DECISIONS.md"
BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
PROPOSAL = BUNDLE.parent / "설계통합안_검토본.md"
NAMESPACE_ANCHOR = "decision-id-namespaces"
PROPOSAL_ANCHOR = "bundle-design-decisions"
MAPPING_START = "<!-- blueprint-decision-id-mapping:start -->"
MAPPING_END = "<!-- blueprint-decision-id-mapping:end -->"
# ASCII boundaries also catch IDs directly followed by Korean particles.
LEGACY_ID = re.compile(r"(?<![A-Za-z0-9_-])D(?:0[1-9]|1[0-9]|20)(?![A-Za-z0-9_])")


class BlueprintDecisionIds(unittest.TestCase):
    def setUp(self):
        self.ledger = LEDGER.read_text(encoding="utf-8")
        self.ids = [f"BP-D-{i:02}" for i in range(1, 25)]

    def test_d04_reconfirmation_does_not_authorize_other_gates(self):
        registry = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
        index = registry["decision_index"]
        current = index["D-04"]
        self.assertEqual(current["status"], "scope_resolved")
        self.assertEqual(current["record_ref"], "docs/decisions/DEC-D-04.md")
        self.assertIn("2026-11-10", (ROOT / current["record_ref"]).read_text(encoding="utf-8"))
        tasks = {t["id"]: t for t in registry["tasks"]}
        for task in ("T-DT-01", "T-OP-02", "T-DT-04", "T-OP-04"):
            with self.subTest(task=task):
                self.assertIn("DEC-D-04", tasks[task]["notes"])
                for phase in PHASES:
                    self.assertNotIn("D-04", tasks[task]["decision_gates"][phase])
        self.assertIn("O19", tasks["T-DT-04"]["decision_gates"]["real_data"])
        self.assertIn("O14", tasks["T-OP-04"]["decision_gates"]["merge"])
        self.assertIn("D-02", tasks["T-OP-02"]["decision_gates"]["merge"])

    def test_all_directions_have_unique_namespaced_ids(self):
        section = self.ledger.split("## 1. ", 1)[1].split("### 1.1 ", 1)[0].split("## 2. ", 1)[0]
        ids = re.findall(r"^\| (BP-D-\d+|D\d+|D-\d+) \|", section, re.M)
        self.assertEqual(ids, self.ids)

    def test_resolved_ids_never_grant_the_same_numbered_release_gate(self):
        from tools.decision_status import resolve_decision_id
        for number in range(1, 21):
            old, gate = f"D{number:02}", f"D-{number:02}"
            label = resolve_decision_id(old)
            self.assertEqual(label, f"BP-D-{number:02}")
            self.assertEqual(resolve_decision_id(label), label)
            self.assertEqual(resolve_decision_id(gate), gate)
            self.assertNotEqual(label, gate)
            self.assertIn(f"| {old} | {label} |", self.ledger)
        for bad in ("D8", "D008", "D 08", "BP-D-8", "D08 ", "D08-D-08"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                resolve_decision_id(bad)

    def test_legacy_mapping_is_complete_one_to_one(self):
        self.assertEqual(self.ledger.count(MAPPING_START), 1)
        self.assertEqual(self.ledger.count(MAPPING_END), 1)
        mapping = self.ledger.split(MAPPING_START)[1].split(MAPPING_END)[0]
        pairs = re.findall(r"^\| (D\d+) \| (BP-D-\d+) \|", mapping, re.M)
        # The historical unprefixed IDs end at D20.
        self.assertEqual(pairs, [(f"D{i:02}", self.ids[i - 1]) for i in range(1, 21)])

    def test_current_document_references_use_only_known_namespaced_ids(self):
        # Historical raw logs/diffs and medical-code JSON fixtures are not prose
        # references. Research docs are outside this node's writable scope; the
        # ledger mapping explicitly resolves their historical notation.
        paths = [ROOT / "README.md", ROOT / "docs/BLUEPRINT.md"]
        for directory in ("docs/blueprint", "docs/decisions", "infra", "tools",
                          "services", "apps", "data", "packages/schemas",
                          "packages/rules-engine", ".github/workflows"):
            paths.extend((ROOT / directory).rglob("*.md"))
        for path in paths:
            text = path.read_text(encoding="utf-8")
            if path == LEDGER:
                text = re.sub(re.escape(MAPPING_START) + r".*?" + re.escape(MAPPING_END),
                              "", text, flags=re.S)
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(LEGACY_ID.findall(text), [])
                refs = set(re.findall(r"(?<![A-Za-z0-9_-])BP-D-\d+(?![A-Za-z0-9_])", text))
                self.assertFalse(refs - set(self.ids), f"unknown ledger references: {refs}")

    def test_reference_guard_catches_korean_particles_and_ranges(self):
        self.assertEqual(LEGACY_ID.findall("D14의 D16~D18 D19로 D20의"),
                         ["D14", "D16", "D18", "D19", "D20"])
        self.assertEqual(LEGACY_ID.findall("BP-D-14의 DEC-D-16 D-18 ADR-0019"), [])

    def test_reported_collisions_keep_their_ledger_meaning(self):
        for number, meaning in ((2, "Rust/Flutter"), (4, "PDF 선택 입력"),
                                (7, "예산·두 안 비교"), (12, "V1 설계 확정"),
                                (16, "Cloudflare R2"), (17, "R2 비용 제한"),
                                (18, "R2 초기 운영")):
            with self.subTest(number=number):
                row = next((line for line in self.ledger.splitlines()
                            if line.startswith(f"| BP-D-{number:02} |")), "")
                self.assertIn(meaning, row)

    def test_namespace_table_covers_each_bundle_id_and_links_its_source(self):
        anchor = f'<a id="{NAMESPACE_ANCHOR}"></a>'
        self.assertEqual(self.ledger.count(anchor), 1)
        table = self.ledger.split(anchor, 1)[1].split("## 2. ", 1)[0]
        rows = re.findall(r"^\| (\d{2}) \| ([^|]+) \| ([^|]+) \|$", table, re.M)
        self.assertEqual([number for number, _, _ in rows], [f"{i:02}" for i in range(2, 19)])

        task_contract = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
        index = task_contract["decision_index"]
        proposal_anchor = f'<a id="{PROPOSAL_ANCHOR}"></a>'
        proposal = PROPOSAL.read_text(encoding="utf-8")
        self.assertEqual(proposal.count(proposal_anchor), 1)
        proposal_section = proposal.split(proposal_anchor, 1)[1].split("## 9. ", 1)[0]
        proposal_ids = set(re.findall(r"^\| (D-\d{2})[ (|]", proposal_section, re.M))
        proposal_only = set()
        meanings = {
            "04": ("PDF 선택 입력", "기존 R2 토큰", "차단 해제", "ADR-0005"),
            "16": ("보관소 제공자", "사용자 이해 시험", "O07", "ADR-0016"),
            "17": ("비용 제한", "외부 AI 전송·보존·삭제", "O08·O09", "ADR-0017"),
            "18": ("초기 운영", "외부 검토 담당 지정", "O10", "ADR-0017"),
        }
        for number, direction, bundle in rows:
            with self.subTest(number=number):
                gate = f"D-{number}"
                self.assertIn(gate, proposal_ids)
                self.assertIn(f"`BP-D-{number}`", direction)
                self.assertNotIn(f"DEC-{gate}", direction)
                self.assertIn(f"`{gate}`", bundle)
                self.assertNotIn(f"BP-D-{number}", bundle)
                if gate in index:
                    target = f"../decisions/DEC-{gate}.md"
                    self.assertIn(f"[DEC-{gate}]({target})", bundle)
                    self.assertEqual((LEDGER.parent / target).resolve(), ROOT / index[gate]["record_ref"])
                else:
                    proposal_only.add(gate)
                    self.assertIn("검토 항목", bundle)
                    self.assertIn(f"](proposals/{PROPOSAL.name}#{PROPOSAL_ANCHOR})", bundle)
                    self.assertFalse((ROOT / f"docs/decisions/DEC-{gate}.md").exists())
                    self.assertFalse(any(gate in gates for task in task_contract["tasks"]
                                         for gates in task["decision_gates"].values()))
                if number in meanings:
                    direction_meaning, gate_meaning, tracking, adr = meanings[number]
                    self.assertIn(direction_meaning, direction)
                    self.assertIn(f"[{adr}](../decisions/{adr}-", direction)
                    self.assertIn(gate_meaning, bundle)
                    self.assertIn(tracking, bundle)
                for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", f"{direction} {bundle}"):
                    self.assertTrue((LEDGER.parent / target).is_file(), target)
        self.assertEqual(proposal_only, {"D-05", "D-11", "D-13"})

    def test_namespace_table_is_usable_from_current_references(self):
        references = {
            ROOT / "docs/BLUEPRINT.md": "blueprint/DECISIONS.md",
            ROOT / "docs/decisions/DEC-D-04.md": "../blueprint/DECISIONS.md",
            BUNDLE / "README.md": "../../DECISIONS.md",
            BUNDLE / "09_제품목적_대응표.md": "../../DECISIONS.md",
            PROPOSAL: "../DECISIONS.md",
        }
        for path, target in references.items():
            with self.subTest(path=path.relative_to(ROOT)):
                document = path.read_text(encoding="utf-8")
                fragment_link = f"]({target}#{NAMESPACE_ANCHOR})"
                self.assertTrue(fragment_link in document, f"missing link {fragment_link}")
                self.assertEqual((path.parent / target).resolve(), LEDGER)

        record = (ROOT / "docs/decisions/DEC-D-04.md").read_text(encoding="utf-8")
        current = record.split("## 현행 결정", 1)[1].split("## 당시 기록 항목", 1)[0]
        for phrase in ("R2 토큰 처리", "R2 제공자·비용·초기 운영", "`BP-D-16`·`BP-D-17`·`BP-D-18`"):
            self.assertTrue(phrase in current, f"missing DEC-D-04 scope phrase: {phrase}")

    def test_twentieth_direction_preserves_limited_contract_adoption(self):
        row = next(line for line in self.ledger.splitlines()
                   if line.startswith("| BP-D-20 |"))
        for phrase in ("09_제품목적_대응표", "tasks.json", "BLUEPRINT 하위에 한정 채택",
                       "common_done_criteria, daemon_rules.json은 이번 정본 채택 대상이 아니다", "purpose-rows-all-closed",
                       "실증 증거 의무 유지", "ADR-0019", "새로운 사용자 직접 결정 아님"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)

    def test_execution_gate_ids_and_record_filenames_are_preserved(self):
        tasks = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
        used = {gate for task in tasks["tasks"]
                for values in task.get("decision_gates", {}).values() for gate in values}
        self.assertFalse(set(self.ids) & used)
        self.assertFalse(set(self.ids) & set(tasks["decision_index"]))
        for number in (2, 4, 7, 12, 16, 17, 18):
            gate = f"D-{number:02}"
            with self.subTest(gate=gate):
                if gate == "D-04":
                    # Owner acceptance resolved this gate; preserve its ID and record.
                    self.assertNotIn(gate, used)
                    self.assertFalse(any(tasks["decision_index"][gate][phase] for phase in PHASES))
                else:
                    self.assertIn(gate, used)
                self.assertIn(gate, tasks["decision_index"])
                record = ROOT / f"docs/decisions/DEC-{gate}.md"
                self.assertTrue(record.is_file())
                self.assertIn(gate, record.read_text(encoding="utf-8"))

    def test_audit7_gate_ids_keep_their_task_assignments(self):
        tasks = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
        expected = {
            "D-16": {"start": {"T-UX-01"}},
            "D-17": {"real_data": {"T-PS-01", "T-PS-02", "T-PS-03"}, "release": {"T-OP-07"}},
            "D-18": {"release": {"T-OP-07"}},
        }
        for gate, assignments in expected.items():
            with self.subTest(gate=gate):
                entry = tasks["decision_index"][gate]
                indexed = {phase: set(entry[phase]) for phase in PHASES if entry[phase]}
                self.assertEqual(indexed, assignments)
                actual = {}
                for task in tasks["tasks"]:
                    for kind, gates in task["decision_gates"].items():
                        if gate in gates:
                            actual.setdefault(kind, set()).add(task["id"])
                self.assertEqual(actual, assignments)


class DecisionRecords(unittest.TestCase):
    def test_audit_authority_note_cites_delegation_without_expanding_it(self):
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        self.assertIn("[DEC-O17](DEC-O17.md)", note)
        source = (ROOT / "docs/decisions/DEC-O17.md").read_text(encoding="utf-8")
        for original, summary in (("cost", "비용"), ("hardware", "하드웨어"),
                                  ("mainnet", "메인넷"), ("secret keys", "비밀 키"),
                                  ("production deployment", "운영 배포"), ("payment", "결제")):
            with self.subTest(exclusion=original):
                self.assertIn(original, source.split("The delegation excludes", 1)[1].split(".", 1)[0])
                self.assertIn(summary, note.split("**Delegation basis:**", 1)[1].split("**Why:**", 1)[0])
        self.assertIn("위임에서 제외", note)
        self.assertIn("ADR → BLUEPRINT §7", note)
        self.assertIn("ADR 작성만으로 승인되지 않는다", note)
        self.assertIn("DEC 존재·색인·자동 루프 완료만으로 게이트를 해제하지 않는다", note)

    def test_audit_authority_note_classifies_pre_delegation_records(self):
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        source_times = {
            "DEC-D-02": "2026-10-14 06:31 KST",
            "DEC-O12": "2026-10-15 07:35 KST",
            "DEC-O04": "2026-10-15 08:06 KST",
            "DEC-D-08": "2026-10-15 08:22 KST",
            "DEC-D-07": "2026-10-15 10:34 KST",
            "DEC-D-16": "2026-10-15 10:34 KST",
        }
        row = next(line for line in note.splitlines()
                   if line.startswith("| 잠정 autoloop 기록(위임 전) |"))
        for record, stamp in source_times.items():
            with self.subTest(record=record):
                source = (ROOT / f"docs/decisions/{record}.md").read_text(encoding="utf-8")
                self.assertIn(stamp, source, "the source record's own timestamp")
                self.assertIn(f"[{record}]({record}.md)", row)
                self.assertIn(stamp, row)
        for phrase in ("위임(2026-10-15 14:44 KST)보다 앞서므로", "소급 승인하지 않는다",
                       "잠정 개발 기준", "게이트 정의·완료 기준·승인 상태를 바꾸지 못한다",
                       '원장·색인의 "위임 결정" 표기는 기존 기록의 표기를 이어받은 것'):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, note)

    def test_audit_authority_note_treats_o04_as_condition_satisfaction(self):
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        section = note.split("**O04:**", 1)[1].split("**Delegation basis:**", 1)[0]
        for phrase in ("게이트 정의 변경이 아니라", "기존 O04 관문의 조건 충족",
                       "I7·I8·K13·묶음 시험", "기록 자체가 관문을 해제하지도 않는다",
                       "recording this lifts the O04 release gate",
                       "괄호 조건", "ADR → §7", "소유자 확정으로 승격하지 않으며"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)
        source = (ROOT / "docs/decisions/DEC-O04.md").read_text(encoding="utf-8")
        # The note reconciles the source's "recording this lifts" sentence with its
        # parenthetical test condition instead of treating the record as self-executing.
        for phrase in ("These rules add no new principle",
                       "I7, I8, K13 and bundle tests pass", "lifts the O04 release gate"):
            with self.subTest(source_phrase=phrase):
                self.assertIn(phrase, source)
        self.assertIn("조건 충족", section)

    def test_audit_authority_note_applies_delegation_only_after_its_recorded_time(self):
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        basis = note.split("**Delegation basis:**", 1)[1].split("**Why:**", 1)[0]
        self.assertIn("2026-10-15 14:44 KST", basis)
        self.assertIn("이전 기록을 소급 승인하지 않는다", basis)
        self.assertIn("Authority classification", note)
        self.assertIn("[DEC-D-04](DEC-D-04.md)(2026-10-13 17:53 KST)", note)
        self.assertIn("[DEC-D-12](DEC-D-12.md)(2026-10-14 07:23 KST)", note)
        earlier_owner = note.split("| 이전 사용자 결정 |", 1)[1].split("|", 1)[0]
        self.assertIn("DEC-D-08", earlier_owner)
        self.assertIn("2026-10-12", earlier_owner)

    def classification_section(self):
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        return note.split("**Authority classification", 1)[1].split("**O04:**", 1)[0]

    def classification_row(self, prefix):
        for line in self.classification_section().splitlines():
            if line.startswith(f"| {prefix}"):
                cells = [cell.strip() for cell in line.strip("|").split("|")]
                return set(re.findall(r"\[(DEC-[^]]+)\]", cells[1]))
        self.fail(f"no classification row starting with {prefix!r}")

    def test_audit_authority_note_classifies_every_dec_record(self):
        # Iterating the directory, rather than a hand-picked subset, means a new
        # DEC-*.md file fails this test until the note classifies it.
        expected = {
            "소유자 직접 결정": {"DEC-D-04", "DEC-D-12"},
            "이전 사용자 결정": {"DEC-BUNDLE-STATUS", "DEC-D-08"},
            "별도 위임 결정(2026-10-13 16:58 KST)": {"DEC-CANON-T-CT-02"},
            "잠정 autoloop 기록(위임 전)": {
                "DEC-D-02", "DEC-O12", "DEC-O04", "DEC-D-08", "DEC-D-07", "DEC-D-16",
            },
            "위임 후 autoloop 기록(2026-10-15 14:44 KST 위임)": {
                "DEC-D-03", "DEC-D-06", "DEC-D-14", "DEC-D-17", "DEC-D-18",
                "DEC-O02", "DEC-O14", "DEC-O17", "DEC-BUNDLE-STATUS",
            },
        }
        expected["Audit 6 관문 복원 기록(2026-11-18)"] = {"DEC-D-09", "DEC-D-10", "DEC-D-15", "DEC-O03"}
        expected["Audit 7 정본 변경(2026-11-19)"] = {"DEC-CANON-AUDIT7-CONTRACT-EFFECT"}
        for prefix, records in expected.items():
            with self.subTest(category=prefix):
                self.assertEqual(records, self.classification_row(prefix))
        classified = set().union(*(self.classification_row(p) for p in expected))
        self.assertEqual(set(RECORDS), classified,
                         "every docs/decisions/DEC-*.md record must be classified")

    def test_audit_authority_note_classifies_every_amendment_timestamp(self):
        # Discovery is driven by the source records' own amendment markers, so a new
        # amendment timestamp cannot silently skip classification.
        discovered = {}
        for record in RECORDS:
            text = (ROOT / f"docs/decisions/{record}.md").read_text(encoding="utf-8")
            dates = set(re.findall(r"amended (\d{4}-\d{2}-\d{2})", text))
            dates |= set(re.findall(r"Addendum \((\d{4}-\d{2}-\d{2})", text))
            dates |= set(re.findall(r"(\d{4}-\d{2}-\d{2})[^\n]*부분 대체", text))
            if dates:
                discovered[record] = dates
        self.assertEqual(discovered, {
            "DEC-D-16": {"2026-10-26"},
            "DEC-O17": {"2026-10-26"},
            "DEC-BUNDLE-STATUS": {"2026-10-29"},
        })
        section = self.classification_section()
        amendments = section.split("**Amendments and addenda:**", 1)[1]
        for record, dates in discovered.items():
            with self.subTest(record=record):
                self.assertIn(f"[{record}]({record}.md)", amendments)
                for date in dates:
                    self.assertIn(date, amendments)
        self.assertIn("2026-10-15 14:44 KST 위임 이후", amendments)
        self.assertIn("ADR-0019", amendments)

    def test_audit_authority_note_scopes_the_earlier_delegation(self):
        # DEC-CANON-T-CT-02 records a separate 2026-10-13 16:58 KST delegation.
        # It must be classified and scoped to T-CT-02, not silently treated as
        # pre-delegation or as a general delegation covering other records.
        section = self.classification_section()
        self.assertIn("[DEC-CANON-T-CT-02](DEC-CANON-T-CT-02.md)", section)
        self.assertIn("2026-10-13 16:58 KST", section)
        self.assertIn("T-CT-02", section)
        self.assertIn("DEC-O17", section)
        source = (ROOT / "docs/decisions/DEC-CANON-T-CT-02.md").read_text(encoding="utf-8")
        self.assertIn("2026-10-13 16:58 KST", source)
        self.assertIn("T-CT-02", source)
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        basis = note.split("**Delegation basis:**", 1)[1].split("**Why:**", 1)[0]
        self.assertIn("2026-10-13 16:58 KST", basis)
        self.assertIn("T-CT-02", basis)

    def test_audit_authority_note_reconciles_o12_and_d08_gate_wording(self):
        note = (ROOT / "docs/decisions/audit4-dec-record-authority.md").read_text(encoding="utf-8")
        section = note.split("**Gate wording (O12·D-08):**", 1)[1]
        section = section.split("**Delegation basis:**", 1)[0]
        for phrase in (
            "Registering DEC-O12 in decisions_recorded lifts the O12 release gate on T-TW-04 and T-TW-05",
            "Registering D-08 lifts only T-KN-14's release gate",
            "S6", "capability-blocked", "등록만으로", "소유자 확정으로 승격되지 않으며",
            "O05", "defaults_enabled=true", "별도 소유자 결정",
            "기록 자체가 관문을 해제한다는 뜻이 아니",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)
        o12 = (ROOT / "docs/decisions/DEC-O12.md").read_text(encoding="utf-8")
        d08 = (ROOT / "docs/decisions/DEC-D-08.md").read_text(encoding="utf-8")
        self.assertIn("lifts the O12 release gate", o12)
        self.assertIn("lifts only T-KN-14's release gate", d08)

    def setUp(self):
        blueprint = (ROOT / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
        self.blueprint = blueprint
        self.hierarchy = blueprint.split("### 0.1 ", 1)[1].split("### 0.2 ", 1)[0]
        self.open_decisions = blueprint.split("## 12. ", 1)[1].split("## 13. ", 1)[0]
        ledger = (ROOT / "docs/blueprint/DECISIONS.md").read_text(encoding="utf-8")
        self.section = ledger.split("## 3. ", 1)[1].split("## 4. ", 1)[0]

    def row(self, record_id):
        rows = [line for line in self.section.splitlines()
                if line.startswith(f"| [{record_id}](")]
        self.assertEqual(len(rows), 1, f"§3 must index {record_id} exactly once")
        return [cell.strip() for cell in rows[0].strip("|").split("|")]

    def test_hierarchy_defines_dec_records_and_preserves_adr_change_path(self):
        self.assertRegex(self.hierarchy, r"ADR.*이 문서를 바꾸는 유일한 경로")
        self.assertIn("DEC-*.md", self.hierarchy)
        self.assertIn("결정 게이트 기록", self.hierarchy)
        self.assertIn("ADR을 대신하지 않는다", self.hierarchy)
        self.assertIn("[결정 원장 §3](blueprint/DECISIONS.md#3-구현-전-미정-사항과-차단-범위)",
                      self.hierarchy)

    def test_each_record_has_a_working_link_and_status_in_section_three(self):
        for record_id in RECORDS:
            with self.subTest(record=record_id):
                cells = self.row(record_id)
                self.assertEqual(len(cells), 6)
                link = re.fullmatch(r"\[([^]]+)\]\(([^)]+)\)", cells[0])
                self.assertIsNotNone(link)
                target = (ROOT / "docs/blueprint" / link.group(2)).resolve()
                self.assertEqual(target, ROOT / f"docs/decisions/{record_id}.md")
                self.assertTrue(target.is_file())
                self.assertTrue(cells[1], "status is required")
                self.assertTrue(cells[2], "decision scope is required")
                self.assertTrue(cells[3], "remaining gate conditions are required")

    def test_hierarchy_and_ledger_explicitly_describe_a_complete_index(self):
        dec_paragraph = next(paragraph for paragraph in self.hierarchy.split("\n\n")
                             if "DEC-*.md" in paragraph)
        self.assertRegex(dec_paragraph, r"§3\.1.*전체 기록.*색인")
        index_intro = self.section.split("### 3.1 ", 1)[1].split("| 기록 (record_ref) |", 1)[0]
        self.assertIn("전체 DEC 기록", index_intro)
        self.assertNotIn("전체 DEC 기록 목록은 아니다", index_intro)
        indexed = re.findall(r"^\| \[(DEC-[^]]+)\]", self.section, re.M)
        self.assertEqual(sorted(indexed), list(RECORDS))
        self.assertIn("docs/decisions/DEC-*.md", index_intro)

    def test_index_registration_does_not_open_operational_gates(self):
        self.assertIn("이 표의 등록은 문서 색인", self.section)
        self.assertIn("`decisions_recorded` 등록", self.section)
        self.assertIn("관문 통과의 증거가 아니다", self.section)

    def test_d02_keeps_delegation_and_access_conditions(self):
        cells = self.row("DEC-D-02")
        self.assertIn("위임 결정", cells[1])
        self.assertIn("사용자 확정 아님", cells[1])
        for phrase in ("접근 확인", "등록", "별도 게이트", "T-OP-03"):
            self.assertIn(phrase, cells[3])

    def o12_summaries(self):
        ledger_row = next(line for line in self.section.splitlines()
                          if line.startswith("| O12 |"))
        blueprint_row = next(line for line in self.open_decisions.splitlines()
                             if line.startswith("| DSL 의미론(O12) |"))
        return ledger_row, blueprint_row, " ".join(self.row("DEC-O12"))

    def test_o12_canonical_summaries_keep_provisional_status_and_link(self):
        for summary in self.o12_summaries():
            with self.subTest(summary=summary):
                for phrase in ("위임 결정", "가역", "사용자 확정 아님", "잠정 개발 기준"):
                    self.assertIn(phrase, summary)
                self.assertRegex(summary, r"\[DEC-O12\]\((?:\.\./)?decisions/DEC-O12\.md\)")
                self.assertNotIn("해당 계산 구현 전", summary)
        status = self.row("DEC-O12")[1]
        self.assertIn("사용자 확정 아님", status)

    def test_o12_release_scope_matches_task_contract(self):
        tasks = json.loads((ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json")
                           .read_text(encoding="utf-8"))
        gates = {(task["id"], stage) for task in tasks["tasks"]
                 for stage, ids in task.get("decision_gates", {}).items() if "O12" in ids}
        self.assertEqual(gates, {("T-TW-04", "release"), ("T-TW-05", "release")})
        for summary in self.o12_summaries():
            with self.subTest(summary=summary):
                for phrase in ("T-TW-04", "T-TW-05", "release", "설계·합성 시험·병합은 허용",
                               "M2 전체 개발을 막지 않음", "`decisions_recorded`", "등록은 별도"):
                    self.assertIn(phrase, summary)

    def test_o12_s6_remains_required_after_gate_registration(self):
        for summary in self.o12_summaries():
            with self.subTest(summary=summary):
                for phrase in ("등록만으로 S6 충족 아님", "연산별", "allow-list", "스키마 거부",
                               "경계·unknown·range 합성 시험", "변이 시험", "실제 표본 1건 이상",
                               "T-KN-08", "바이트 동일 결정성", "trace evidence_ref",
                               "미충족 연산은 병합해도 capability-blocked", "원문 설명만"):
                    self.assertIn(phrase, summary)

    def test_current_status_explicitly_keeps_both_delegated_decisions_provisional(self):
        status = self.blueprint.split("## 11. ", 1)[1].split("## 12. ", 1)[0]
        row = next(line for line in status.splitlines()
                   if line.startswith("| 결정 기록·운영 관문 |"))
        for phrase in ("DEC-D-02", "DEC-O12", "잠정 개발 기준", "사용자 확정 아님",
                       "T-TW-04", "T-TW-05", "release", "S6", "capability-blocked"):
            self.assertIn(phrase, row)

    def test_blueprint_d02_rows_distinguish_decided_setup_from_pending_conditions(self):
        for decision, note, gate in (
            ("AI 제공자 구성(서로 다른 모델 계열 2개 이상)", "ADR-0006 이행 조건",
             "T-OP-03 start·T-KN-06/T-OP-02 real_data·T-OP-02 merge"),
            ("정책 소유자 지정(AI 승인 임계값·사고 시 중단)", "사람의 유일한 역할",
             "O06·D-19 임계값 확정"),
        ):
            with self.subTest(decision=decision):
                rows = [line for line in self.open_decisions.splitlines()
                        if line.startswith(f"| {decision} |")]
                self.assertEqual(len(rows), 1)
                cells = [cell.strip() for cell in rows[0].strip("|").split("|")]
                self.assertEqual(len(cells), 3)
                self.assertEqual(cells[1], gate)
                self.assertIn(note, cells[2])
                self.assertIn("위임 결정 DEC-D-02, 사용자 확정 대기", cells[2])
                self.assertIn("결정됨", cells[2])

    def test_d02_provider_summary_records_composition_and_remaining_access(self):
        row = next(line for line in self.open_decisions.splitlines()
                   if line.startswith("| AI 제공자 구성("))
        for phrase in ("[DEC-D-02](decisions/DEC-D-02.md)", "작성=claude",
                       "승인=비-claude X", "레드팀=별도 비-claude Y",
                       "degraded", "업체·모델 ID는 미고정", "접근 확인",
                       "월 한도", "게이트 등록", "T-KN-06·T-OP-10의 모의 시험·병합",
                       "T-OP-02 병합에는 D-02 등록과 실제 관통 증거 감리"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)

    def test_d02_owner_summary_and_ledger_do_not_call_every_owner_unassigned(self):
        row = next(line for line in self.open_decisions.splitlines()
                   if line.startswith("| 정책 소유자 지정("))
        scope = self.row("DEC-D-02")[2]
        for text in (row, scope):
            for phrase in ("정책 소유자=사용자 본인 1인", "재개는 소유자만",
                           "O06", "D-19", "T-OP-03"):
                with self.subTest(text=text, phrase=phrase):
                    self.assertIn(phrase, text)
        self.assertIn("[DEC-D-02](decisions/DEC-D-02.md)", row)
        self.assertIn("임계값 수치는 미정", row)
        self.assertNotIn("역할의 담당자 이름은 아직 지정되지 않았다", self.section)
        self.assertIn("위임 결정", self.section.split("| ID |", 1)[0])

    def test_o01_is_closed_by_adr0018_without_removing_the_stable_id(self):
        rows = [line for line in self.section.splitlines() if line.startswith("| O01 |")]
        self.assertEqual(1, len(rows))
        for phrase in ("해결", "ADR-0018", "우체국보험 포함", "기관 유형은 구분",
                       "공제 제외", "확보율 분모에서도 제외", "2026-10-10",
                       "목록 작성·분모 검증은 구현 작업"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, rows[0])
        self.assertNotIn("포함 여부", rows[0])
        self.assertNotIn("M3 확장 전", rows[0])

    def test_d12_app_display_is_allowed_but_repo_redistribution_stays_pending(self):
        blueprint_row = next(line for line in self.open_decisions.splitlines()
                             if line.startswith("| 소비자 앱 원문 이미지·발췌 표시(D-12·O16) |"))
        ledger_row = next(line for line in self.section.splitlines() if line.startswith("| O16 |"))
        index = self.row("DEC-D-12")
        for row in (blueprint_row, ledger_row, " ".join(index)):
            for phrase in ("DEC-D-12", "소비자 앱의 원문 이미지·발췌 표시 허용",
                           "외부 검토 없음", "법적 위험은 소유자가 감수",
                           "새 원문 발췌 추가", "승인하지 않음"):
                with self.subTest(row=row, phrase=phrase):
                    self.assertIn(phrase, row)
        self.assertIn("소유자 직접 결정", index[1])
        for phrase in ("2026-10-14 07:23 KST", "기존 발췌·Git 이력 유지",
                       "표시 플래그 적용·게이트 등록은 별도"):
            self.assertIn(phrase, " ".join(index))
        self.assertIn("다음 원문 발췌 추가", blueprint_row)
        self.assertIn("재배포 결정 없이 원본 파일을 공개 저장소에 올리지 않음", ledger_row)

    def test_all_open_items_are_referenced_without_a_stale_upper_bound(self):
        section = self.blueprint.split("## 13. ", 1)[1]
        ids = re.findall(r"^\| (O\d+) \|", self.section, re.M)
        self.assertIn("O18", ids)
        self.assertIn("O19", ids)
        self.assertNotRegex(section, r"O01\s*[~～–-]\s*O\d+")
        self.assertIn("원장 §3의 전체 O 항목", section)
        self.assertIn("해결된 범위와 남은 차단 조건", section)

    def test_d04_records_latest_owner_risk_acceptance(self):
        cells = self.row("DEC-D-04")
        self.assertIn("소유자 직접 위험 수용", cells[1])
        self.assertIn("해결", cells[1])
        self.assertIn("2026-11-10", cells[1])
        self.assertIn("폐기하지 않는다", cells[2])
        self.assertIn("재발급 없이 사용", cells[2])
        for phrase in ("D-04 start·real_data 차단 제거", "ONJEON box secrets env",
                       "값 출력·로그 금지", "BP-D-16~BP-D-18", "O14", "O17", "D-02", "O19", "ADR-0017"):
            self.assertIn(phrase, cells[3])

    def test_canon_record_preserves_conditional_scope_and_merge_gate(self):
        cells = self.row("DEC-CANON-T-CT-02")
        self.assertIn("위임", cells[1])
        self.assertIn("조건부 승인", cells[1])
        for path in ("packages/schemas/vocabulary.json", "docs/blueprint/VOCABULARY.md"):
            self.assertIn(path, cells[2])
        for phrase in ("병합 미승인", "독립 리뷰", "사용자 병합 지시", "canon_change_approval"):
            self.assertIn(phrase, cells[3])

    def test_audit7_contract_effect_has_its_own_scoped_canon_approval(self):
        record = "DEC-CANON-AUDIT7-CONTRACT-EFFECT"
        note = (ROOT / f"docs/decisions/{record}.md").read_text(encoding="utf-8")
        approval = json.loads(note.split("```json\n", 1)[1].split("```", 1)[0])["canon_change_approval"]
        self.assertEqual(approval, {
            "decision_ref": record,
            "scope_paths": ["packages/schemas/vocabulary.json", "docs/blueprint/VOCABULARY.md"],
        })
        rows = re.findall(r"^\| `([a-z_]+)` \| ([^|]+) \|", note, re.M)
        self.assertEqual({axis: re.findall(r"`([^`]+)`", codes) for axis, codes in rows}, {
            "contract_effect": ["none", "void_refund_premium", "terminated_pay_reserve"],
            "contract_effect_kind": ["none", "applies", "undetermined"],
        })


if __name__ == "__main__":
    unittest.main()
