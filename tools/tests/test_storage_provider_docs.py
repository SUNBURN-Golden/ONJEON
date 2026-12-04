"""Docs must state the storage provider decided in ADR-0016 (R2), not the superseded S3 one (ADR-0015)."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / "docs/blueprint/validation"
BLUEPRINT = ROOT / "docs/BLUEPRINT.md"

# Phrases that were true before ADR-0016 (2026-10-09) and are false now.
STALE = ("보관소는 S3로 결정", "S3 실제 보존", "S3 버킷 정의(미배포)", "자격 증명이 없어 아직 올리지 못")


def read(path):
    return path.read_text(encoding="utf-8")


class GapReport(unittest.TestCase):
    def setUp(self):
        self.text = read(VALIDATION / "GAP_REPORT.md")

    def test_no_pre_r2_storage_claims(self):
        for phrase in STALE:
            self.assertNotIn(phrase, self.text)

    def test_names_r2_decision(self):
        line = next(l for l in self.text.splitlines() if "원본 보관소" in l)
        self.assertIn("Cloudflare R2", line)
        self.assertIn("ADR-0016", line)

    def test_cited_r2_evidence_exists(self):
        evidence = sorted((VALIDATION / "source_checks").glob("2026-10-09_r2_*.json"))
        self.assertTrue(evidence)
        readme = read(VALIDATION / "README.md")
        for path in evidence:
            self.assertIn(path.name, readme)

    def test_full_reproduction_count_matches_check_record(self):
        # 8 of 14 reproduced, the other 6 unverified: the R2 reproduction record is the source.
        record = read(VALIDATION / "source_checks/2026-10-09_r2_reproduce_ocr.json")
        self.assertRegex(record, r'"reproduced"\s*:\s*8\b')
        self.assertRegex(record, r'"derived_unverified"\s*:\s*6\b')
        line = next(l for l in self.text.splitlines() if "원본 보관소" in l)
        self.assertRegex(line, r"완전 재현은 8건, 6건")


class Blueprint(unittest.TestCase):
    """The V1 gate and implementation inventory must agree with the R2 evidence."""

    def setUp(self):
        self.text = read(BLUEPRINT)
        self.v1 = next(line for line in self.text.splitlines() if line.startswith("| V1 |"))

    def test_no_pre_r2_storage_claims(self):
        found = [p for p in STALE if p in self.text]
        self.assertEqual(found, [])

    def test_current_decisions_name_r2_archive(self):
        section = self.text.split("### 7.2", 1)[1].split("### 7.3", 1)[0]
        row = next(line for line in section.splitlines() if line.startswith("| 원본·파생 보관소 |"))
        for phrase in ("Cloudflare R2", "비공개", "원본·파생 분리", "§12",
                       "[ADR-0016](decisions/ADR-0016-원본-보관소-R2.md)",
                       "[ADR-0017](decisions/ADR-0017-R2-비용-제한.md)"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)
        self.assertNotIn("ADR-0015", row)

    def test_raw_asset_points_to_active_archive_provider(self):
        row = next(line for line in self.text.splitlines() if line.startswith("| RawAsset |"))
        self.assertIn("R2 원본 버킷, 덮어쓰기 없음", row)
        self.assertIn("[ADR-0016](decisions/ADR-0016-원본-보관소-R2.md)", row)
        self.assertNotIn("ADR-0015", row)

    def test_superseded_decisions_record_provider_change_only(self):
        section = self.text.split("### 7.3", 1)[1].split("## 8.", 1)[0]
        row = next(line for line in section.splitlines() if line.startswith("- ADR-0015"))
        for phrase in ("AWS S3", "서울 리전", "S3 고유 설정", "ADR-0016", "Cloudflare R2",
                       "나머지 보존 규칙은 유지"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)

    def test_open_decisions_exclude_resolved_archive_provider(self):
        section = self.text.split("## 12.", 1)[1].split("## 13.", 1)[0]
        self.assertNotIn("| 클라우드·저장소 |", section)
        row = next(line for line in section.splitlines() if line.startswith("| 서비스 실행 클라우드 |"))
        for phrase in ("M3", "Compose", "원본·파생 보관소", "Cloudflare R2", "확정", "ADR-0016"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, row)

    def test_open_decisions_preserve_r2_operational_gates(self):
        section = self.text.split("## 12.", 1)[1].split("## 13.", 1)[0]
        for label, phrases in (
            ("R2 기존 토큰 사용", ("D-04 해결", "재발급 없이", "ONJEON box secrets env",
                               "값 출력·로그 금지", "DEC-2026-11-02-owner-rulings.md")),
            ("대량 자동 수집 관문", ("O17", "원장 체크포인트", "버킷 잠금")),
            ("R2 버킷 잠금", ("O14", "승인 전 적용 금지", "무기한 잠금 금지")),
        ):
            row = next(line for line in section.splitlines() if line.startswith(f"| {label}"))
            for phrase in phrases:
                with self.subTest(label=label, phrase=phrase):
                    self.assertIn(phrase, row)

    def test_v1_names_r2_and_completed_preservation(self):
        self.assertIn("Cloudflare R2", self.v1)
        self.assertIn("ADR-0016", self.v1)
        self.assertIn("R2에 보존하고 다시 받아 전부 바이트 일치", self.v1)

    def test_v1_links_to_adopted_r2_decision(self):
        decision = "decisions/ADR-0016-원본-보관소-R2.md"
        self.assertIn(f"[ADR-0016]({decision})", self.v1)
        self.assertTrue((BLUEPRINT.parent / decision).is_file())

    def test_v1_remaining_conditions_keep_unverified_work(self):
        remaining = self.v1.split("남은 조건:", 1)[1]
        for phrase in ("파생 6건", "재생성 도구", "재현 검증", "다른 계열 AI 검수", "S1·S6"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, remaining)
        for phrase in ("S3", "자격 증명", "실제 보존", "다운로드 대조"):
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, remaining)
        self.assertIn("관문 미통과", self.v1)

    def test_tool_inventory_names_r2_and_records_legacy_aws_retirement(self):
        # §11 now separates service code from collection/validation tools.
        section = self.text.split("## 11.", 1)[1].split("## 12.", 1)[0]
        line = next(line for line in section.splitlines() if line.startswith("| 수집·검증 도구 |"))
        for phrase in ("tools/source_archive.py", "tools/verify_sources.py", "tools/r2_budget.py",
                       "실행별 제한", "infra/r2/", "HTTPS 엔드포인트", "`--job`", "AWS 분기를 제거"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, line)

    def test_v1_counts_match_r2_records_and_gap_report(self):
        checks = VALIDATION / "source_checks"
        gap = next(line for line in read(VALIDATION / "GAP_REPORT.md").splitlines() if "원본 보관소" in line)
        inventory = self.text.split("## 11.", 1)[1].split("## 12.", 1)[0]
        data = next(line for line in inventory.splitlines() if line.startswith("| 데이터 |"))
        milestone = next(line for line in inventory.splitlines() if line.startswith("| 마일스톤 |"))
        for line in (self.v1, data):
            with self.subTest(observation=line[:30]):
                self.assertIn("2026-10-09", line)
                self.assertIn("R2에 보존하고 다시 받아 전부 바이트 일치", line)
        for name, count, label in (("raw", 58, "원본"), ("derived_v2", 61, "파생 v2")):
            with self.subTest(record=name):
                record = json.loads(read(checks / f"2026-10-09_r2_listing_{name}.json"))
                self.assertTrue(record["destination"].startswith("r2:"))
                self.assertEqual(record["summary"], {"byte_identical": count})
                self.assertEqual(len(record["results"]), count)
                self.assertEqual(record["extra_in_destination"], [])
                for result in record["results"]:
                    self.assertEqual(result["status"], "byte_identical")
                    self.assertEqual(result["sha256_source"], result["sha256_downloaded"])
                for line in (self.v1, gap, data):
                    self.assertIn(f"{label} {count}키", line)

        samples = json.loads(read(checks / "2026-10-09_r2_verify_samples.json"))
        self.assertTrue(samples["store"].startswith("r2:"))
        self.assertEqual(samples["summary"], {"byte_identical": 14})
        self.assertEqual(len(samples["results"]), 14)
        for result in samples["results"]:
            self.assertEqual(result["status"], "byte_identical")
            self.assertEqual(result["sha256_recorded"], result["sha256_downloaded"])

        reproduction = json.loads(read(checks / "2026-10-09_r2_reproduce_ocr.json"))
        self.assertTrue(reproduction["source"].startswith("r2:"))
        self.assertEqual(reproduction["summary"], {"reproduced": 8, "derived_unverified": 6})
        results = reproduction["results"]
        self.assertEqual(len(results), 14)
        self.assertEqual(sum(r["status"] == "reproduced" for r in results), 8)
        self.assertEqual(sum(r["status"] == "derived_unverified" for r in results), 6)
        for result in results:
            self.assertEqual(result["sha256_recorded"], result["sha256_archived_bytes"])
            self.assertEqual(result["not_found"], 0)
        self.assertIn("원본 해시·인용 14/14", self.v1)
        for line in (self.v1, milestone):
            self.assertIn("완전 재현 8/14", line)
            self.assertIn("파생 6건", line)
        self.assertIn("나머지 6건은 재생성 도구 없음으로 미검증", self.v1)

    def test_section_11_already_reports_r2(self):
        section = self.text.split("## 11.", 1)[1].split("## 12.", 1)[0]
        lines = [l for l in section.splitlines() if "R2에 보존하고 다시 받아 전부 바이트 일치" in l]
        self.assertTrue(lines)
        self.assertTrue(all("2026-10-09 관측 기록" in line for line in lines))
        # The same line must say it is the R2 round trip, not just contain the byte-match phrase.
        self.assertTrue(all("원본 R2" in l or "R2에 보존" in l for l in lines))


class SupersededAwsArchive(unittest.TestCase):
    def test_adrs_record_the_partial_replacement_in_both_directions(self):
        original = "ADR-0015-원본-보관소-S3.md"
        successor = "ADR-0016-원본-보관소-R2.md"
        s3_status = next(line for line in read(ROOT / "docs/decisions" / original).splitlines()
                         if line.startswith("상태:"))
        r2_status = next(line for line in read(ROOT / "docs/decisions" / successor).splitlines()
                         if line.startswith("상태:"))
        self.assertIn("부분 대체", s3_status)
        self.assertIn(f"[ADR-0016]({successor})", s3_status)
        self.assertIn("나머지 보존 규칙은 유지", s3_status)
        self.assertIn(f"[ADR-0015]({original})", r2_status)
        self.assertIn("제공자와 S3 고유 설정", r2_status)

    def test_legacy_infra_has_a_retirement_notice_and_no_deploy_assets(self):
        legacy = ROOT / "infra/s3"
        self.assertEqual({p.name for p in legacy.iterdir()}, {"README.md"})
        notice = read(legacy / "README.md")
        for phrase in ("폐기", "ADR-0016", "[R2 안내](../r2/README.md)", "`--job`", "`ONJEON_S3_ENDPOINT`"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, notice)
        self.assertNotIn("aws cloudformation deploy", notice)


if __name__ == "__main__":
    unittest.main()
