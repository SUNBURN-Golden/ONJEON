"""Audit 1: the screen appendix uses the vocabulary authority in BLUEPRINT §6."""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CANONICAL_LINK = "[`packages/schemas/vocabulary.json`](../packages/schemas/vocabulary.json)"
APPENDIX_LINK = "design/화면_조작_설계서.md"


class ScreenSpecVocabularyReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        blueprint = (ROOT / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
        cls.vocabulary_section = blueprint.split("\n## 6. 공유 어휘", 1)[1].split("\n## 7. ", 1)[0]

    def test_blueprint_redirects_both_appendix_references_to_canonical_json(self):
        for heading, anchor in (("화면·조작 설계서 §0", "0-문서의-지위"), ("§6 서두", "6-상태-어휘")):
            with self.subTest(section=heading):
                self.assertIn(f"[{heading}]({APPENDIX_LINK}#{anchor})", self.vocabulary_section)
        self.assertIn(f"제3부 §44.3 상태 어휘 참조에는 {CANONICAL_LINK}을 적용한다.", self.vocabulary_section)

    def test_blueprint_identifies_the_markdown_table_as_generated(self):
        self.assertIn(
            "§6.1의 [어휘표](blueprint/VOCABULARY.md)는 같은 정본에서 생성한다.",
            self.vocabulary_section,
        )

    def test_readme_appendix_entry_points_to_the_vocabulary_authority(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        entry = next(line for line in readme.splitlines() if line.startswith(f"| `docs/{APPENDIX_LINK}` |"))
        self.assertIn("상태 어휘는 [BLUEPRINT §6](docs/BLUEPRINT.md#6-공유-어휘-enum-레지스트리)", entry)
