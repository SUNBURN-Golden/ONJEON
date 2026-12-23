"""audit10-adopt-design-bundle: 02 stays a proposal while code cites it.

ADR-0019 adopts only `09_제품목적_대응표` and `tasks.json` as rank-4 BLUEPRINT
contracts. T-CT-* code and schema docs may cite `02_구현계약` as a design source,
but must not call it canon. These checks fail if the boundary drifts in either
direction: 02 added to §0.1, the proposal header losing its non-canon status, or
`packages/schemas` calling 02 the canon.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLUEPRINT = ROOT / "docs/BLUEPRINT.md"
ADR = ROOT / "docs/decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md"
BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
CONTRACT = BUNDLE / "02_구현계약.md"
SCHEMAS = ROOT / "packages/schemas"

PROPOSAL_NOT_CANON = "채택된 정본이 아니다"
NOT_CANON_SHORT = "채택된 정본 아님"
# The exact wording the finding flagged: evidence_ref.md:3 called 02 the canon.
CANON_CLAIM = re.compile(r"정본은[^\n]*02_구현계약")


def blueprint_hierarchy(text):
    return text.split("### 0.1 ", 1)[1].split("### 0.2 ", 1)[0]


def rank_four_row(text):
    rows = [line for line in blueprint_hierarchy(text).splitlines()
            if line.startswith("| 4 |")]
    if len(rows) != 1:
        raise AssertionError(f"expected one rank-4 row, found {len(rows)}")
    return rows[0]


def limited_adoption_ok(text):
    """§0.1 must list 09/tasks.json under ADR-0019 and must not list 02."""
    hierarchy = blueprint_hierarchy(text)
    row = rank_four_row(text)
    return ("02_구현계약" not in hierarchy
            and all(term in row for term in
                    ("[09_제품목적_대응표]", "[tasks.json]", "ADR-0019")))


def first_lines(path, count=4):
    return "\n".join(path.read_text(encoding="utf-8").splitlines()[:count])


def canon_claim_free(text):
    return CANON_CLAIM.search(text) is None


class BlueprintBoundary(unittest.TestCase):
    def setUp(self):
        self.text = BLUEPRINT.read_text(encoding="utf-8")

    def test_rank_four_adopts_09_and_tasks_json_but_not_02(self):
        row = rank_four_row(self.text)
        for term in ("[09_제품목적_대응표]", "[tasks.json]", "ADR-0019"):
            self.assertIn(term, row)
        self.assertNotIn("02_구현계약", blueprint_hierarchy(self.text))
        self.assertTrue(limited_adoption_ok(self.text))

    def test_guard_rejects_adding_02_to_rank_four(self):
        mutated = self.text.replace("| 4 | 계약 문서 |",
                                    "| 4 | 02_구현계약, 계약 문서 |", 1)
        self.assertNotEqual(self.text, mutated, "rank-4 row changed shape; update the test")
        self.assertFalse(limited_adoption_ok(mutated))

    def test_guard_rejects_removing_an_adopted_contract(self):
        for term in ("[09_제품목적_대응표]", "[tasks.json]", "ADR-0019"):
            with self.subTest(term=term):
                self.assertFalse(limited_adoption_ok(self.text.replace(term, "", 1)))


class ProposalStatus(unittest.TestCase):
    def test_02_header_stays_non_canon(self):
        self.assertIn(PROPOSAL_NOT_CANON, first_lines(CONTRACT))

    def test_09_and_tasks_json_carry_the_limited_adoption(self):
        self.assertIn("ADR-0019", first_lines(BUNDLE / "09_제품목적_대응표.md"))
        tasks = json.loads((BUNDLE / "tasks.json").read_text(encoding="utf-8"))
        self.assertIn("ADR-0019", tasks["_status"])

    def test_adr0019_keeps_referenced_proposals_out_of_canon(self):
        text = ADR.read_text(encoding="utf-8")
        self.assertIn("09·tasks.json에서 이들을 참조하는 것은 정본 승격이 아니다", text)
        self.assertIn("제안 묶음 전체, 01~08", text)
        self.assertIn("D-21", text)


class SchemaDocsProvenance(unittest.TestCase):
    def assert_not_canon(self, text, label):
        self.assertTrue(canon_claim_free(text), f"{label} still calls 02 the canon")

    def test_readme_labels_02_as_design_source_and_names_the_acceptance_authority(self):
        text = (SCHEMAS / "README.md").read_text(encoding="utf-8")
        self.assert_not_canon(text, "README.md")
        line = text.splitlines()[2]
        for phrase in ("설계 출처", "검토용 제안", "채택된 정본 아님", "tasks.json", "ADR-0019"):
            self.assertIn(phrase, line)

    def test_evidence_ref_doc_labels_02_as_a_proposal(self):
        text = (SCHEMAS / "evidence_ref.md").read_text(encoding="utf-8")
        self.assert_not_canon(text, "evidence_ref.md")
        line = text.splitlines()[2]
        for phrase in ("설계 출처", "채택된 정본 아님", "tasks.json", "ADR-0019"):
            self.assertIn(phrase, line)

    def test_schema_definition_description_is_design_provenance(self):
        common = json.loads((SCHEMAS / "json/common.schema.json").read_text(encoding="utf-8"))
        description = common["$defs"]["EvidenceRef"]["description"]
        self.assertIn("설계 출처", description)
        self.assertIn(NOT_CANON_SHORT, description)

    def test_rust_module_header_is_design_provenance(self):
        header = "\n".join(
            (SCHEMAS / "src/evidence_ref.rs").read_text(encoding="utf-8").splitlines()[:8])
        header = " ".join(re.sub(r"//!?", " ", header).split())
        for phrase in ("design source", "not adopted canon", "ADR-0019", "tasks.json"):
            self.assertIn(phrase, header)

    def test_no_package_doc_calls_02_the_canon(self):
        for path in sorted(SCHEMAS.rglob("*.md")):
            with self.subTest(path=path.relative_to(ROOT).as_posix()):
                self.assert_not_canon(path.read_text(encoding="utf-8"),
                                      path.relative_to(ROOT).as_posix())

    def test_canon_claim_guard_catches_the_old_wording(self):
        old = ("정본은 `docs/blueprint/proposals/설계검토_결과/02_구현계약.md` "
               "§6.1(검토용 묶음, 채택 전)이다.")
        self.assertFalse(canon_claim_free(old))
        self.assertTrue(canon_claim_free(
            "설계 출처는 02_구현계약 §6.1(검토용 제안, 채택된 정본 아님)이다."))


if __name__ == "__main__":
    unittest.main()
