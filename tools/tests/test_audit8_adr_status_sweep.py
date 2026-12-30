"""Regression checks for the active architecture decisions and local Compose."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MASTERPLAN = "docs/masterplan/ONJEON_Masterplan_v0.4_제3부_구현계획.md"


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class AdrStatusSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blueprint = read("docs/BLUEPRINT.md")
        cls.method = cls.blueprint.split("### 7.2 방식\n", 1)[1].split("### 7.3 ", 1)[0]

    def test_fixture_first_adoption_is_limited_to_development_and_validation(self):
        name = "ADR-0002-합성-픽스처-우선.md"
        adr = read("docs/decisions/" + name)
        self.assertRegex(adr, r"(?m)^상태: 채택\(BLUEPRINT의 개발·검증 기준\)")
        self.assertIn("[BLUEPRINT §9.2](../BLUEPRINT.md#92-마일스톤)", adr)
        row = next((line for line in self.method.splitlines() if line.startswith("| 개발·검증 자료 |")), "")
        for phrase in ("합성 픽스처", "실제 공시 수집·검수", "§9", f"[ADR-0002](decisions/{name})"):
            self.assertIn(phrase, row)
        self.assertIn("`synthetic_not_a_real_product`", adr)
        self.assertIn("09_제품목적_대응표", adr)

    def test_single_server_engine_is_an_adopted_blueprint_constraint(self):
        name = "ADR-0003-규칙-엔진-단일-구현.md"
        adr = read("docs/decisions/" + name)
        self.assertRegex(adr, r"(?m)^상태: 채택\(BLUEPRINT의 계산 기준\)")
        self.assertIn("[BLUEPRINT §4](../BLUEPRINT.md#4-시스템-계층)", adr)
        self.assertIn("계산은 L6만 한다", self.blueprint)
        self.assertIn(f"| 계산 | 서버의 규칙 엔진 하나 | [ADR-0003](decisions/{name}) |", self.method)
        self.assertIn("규칙 평가는 `packages/rules-engine` 한 곳에서만 구현한다", adr)

    def test_local_storage_documentation_matches_both_compose_services(self):
        compose = read("infra/compose/docker-compose.yml")
        self.assertRegex(compose, r"(?m)^x-seaweedfs: &seaweedfs\n  image: chrislusf/seaweedfs[:@]")
        for zone in ("public", "private"):
            block = re.search(rf"(?ms)^  s3-{zone}:\n(.*?)(?=^ {{0,2}}\S|\Z)", compose)
            self.assertIsNotNone(block, f"missing Compose service s3-{zone}")
            self.assertRegex(block[1], r"(?m)^    <<: \*seaweedfs$")
            self.assertNotRegex(block[1], r"(?m)^    image:")
        adr = read("docs/decisions/ADR-0001-기술-스택.md")
        row = next((line for line in adr.splitlines() if line.startswith("| 로컬 객체 저장소 |")), "")
        for phrase in ("SeaweedFS", "S3 호환", "T-OP-01", "합성 픽스처"):
            self.assertIn(phrase, row)
        self.assertRegex(self.method, r"(?m)^\| 로컬 객체 저장소 \| .*SeaweedFS.*합성 픽스처")
        compose_readme = read("infra/compose/README.md")
        self.assertIn("로컬 S3 호환 객체 저장소는 SeaweedFS", compose_readme)
        self.assertNotIn("문서 갱신이 필요하다", compose_readme)

    def test_masterplan_candidate_is_identified_as_history(self):
        path = MASTERPLAN.removeprefix("docs/") + "#482-후보-스택"
        superseded = self.blueprint.split("### 7.3 ", 1)[1].split("## 8.", 1)[0]
        row = next((line for line in superseded.splitlines() if line.startswith("- [제3부 §48.2")), "")
        for phrase in (path, "MinIO", "후보 기록", "SeaweedFS", "ADR-0001"):
            self.assertIn(phrase, row)
        readme_row = next(line for line in read("README.md").splitlines() if line.startswith(f"| `{MASTERPLAN}`"))
        for phrase in ("MinIO", "후보 이력", "SeaweedFS"):
            self.assertIn(phrase, readme_row)

    def test_archive_decision_ledger_marks_aws_settings_as_superseded(self):
        ledger = read("docs/blueprint/DECISIONS.md")
        historical = next(line for line in ledger.splitlines() if line.startswith("| BP-D-14 |"))
        current = next(line for line in ledger.splitlines() if line.startswith("| BP-D-16 |"))
        for phrase in ("AWS S3", "이력", "BP-D-16", "대체"):
            self.assertIn(phrase, historical)
        for phrase in ("Cloudflare R2", "BP-D-14", "나머지 규칙은 유지", "ADR-0016"):
            self.assertIn(phrase, current)
