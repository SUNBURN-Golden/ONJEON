"""Audit 9: ontology labels and BLUEPRINT invariants are distinct namespaces.

The design-bundle verifier (ontology_check.py) renamed its own release checks to
ONTO-I1..ONTO-I7. The canonical crate and its golden fixture still use I1..I7 as
crate-local labels, so docs that cite the crate must not claim the ONTO names.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "docs/blueprint/proposals/설계검토_결과"
DESIGN_RESULTS = ROOT / "docs/blueprint/proposals/온톨로지/검증/결과.txt"
CRATE_GOLDEN = ROOT / "packages/ontology/tests/golden/reference_results.txt"
CRATE_TESTS = ROOT / "packages/ontology/tests/releases.rs"
INVARIANT_TABLE = ROOT / "docs/blueprint/INVARIANT_TESTS.md"


def text(path):
    return path.read_text(encoding="utf-8")


class OntologyIdNamespaces(unittest.TestCase):
    def test_design_verifier_results_use_onto_labels(self):
        content = text(DESIGN_RESULTS)
        for i in range(1, 8):
            self.assertRegex(content, rf"(?m)^- ONTO-I{i} ")
        self.assertNotRegex(content, r"(?m)^- I[1-7] ")

    def test_canonical_crate_keeps_crate_local_labels(self):
        golden = text(CRATE_GOLDEN)
        for i in range(1, 8):
            self.assertRegex(golden, rf"(?m)^- I{i} ")
        self.assertNotIn("ONTO-I", golden)
        source = text(CRATE_TESTS)
        self.assertIn("golden I1~I7", source)
        self.assertNotIn("ONTO-I", source)

    def test_invariant_table_names_both_namespaces(self):
        content = text(INVARIANT_TABLE)
        for term in ("ONTO-I1", "ONTO-I7", "packages/ontology",
                     "크레이트 지역 라벨", "BLUEPRINT §8"):
            self.assertIn(term, content)

    def test_t_kn_01_specs_cite_crate_local_labels_or_test_ids(self):
        tasks = json.loads(text(BUNDLE / "tasks.json"))
        kn = next(t for t in tasks["tasks"] if t["id"] == "T-KN-01")
        joined = "\n".join([*kn["tests"], *kn["done_criteria"]])
        self.assertIn("release-future-supersedes-frozen", joined)
        self.assertNotIn("골든 ONTO-I", joined)
        self.assertNotRegex(joined, r"(?m)^ONTO-I")

        spec = text(BUNDLE / "03_작업명세.md")
        kn_row = next(line for line in spec.splitlines()
                      if line.startswith("| T-KN-01 |") and "crate:onjeon-ontology" in line)
        self.assertIn("packages/ontology", kn_row)
        self.assertIn("크레이트 지역 라벨", kn_row)
        self.assertNotIn("ONTO-I", kn_row)

        release_row = next(line for line in spec.splitlines()
                           if line.startswith("| 과거 릴리스 고정"))
        self.assertNotIn("ONTO-I", release_row)

        code_design = text(BUNDLE / "01_코드설계.md")
        verifier_row = next(line for line in code_design.splitlines()
                            if line.startswith("| `온톨로지/검증/ontology_check.py`"))
        self.assertIn("packages/ontology", verifier_row)
        self.assertNotIn("ONTO-I", verifier_row)

    def test_design_bundle_handoff_doc_uses_onto_labels(self):
        handoff = text(ROOT / "docs/blueprint/proposals/인계_설계책임/README.md")
        row = next(line for line in handoff.splitlines() if "릴리스 고정·문서 모델 시험" in line)
        self.assertIn("ONTO-I1~ONTO-I7", row)
        self.assertNotIn("(I1~I7", row)


if __name__ == "__main__":
    unittest.main()
