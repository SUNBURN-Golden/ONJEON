"""Check the HTML disclosure baselines and the current change-detection contract."""

import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import html_content_hash as hch  # noqa: E402
import rebaseline_html_samples as migration  # noqa: E402
import source_archive as sa  # noqa: E402
import verify_sources as vs  # noqa: E402

DECISION = Path("docs/decisions/audit7-pipeline-contract-hash-rule.md")
CONTRACT = Path("docs/data/DATA_PIPELINE_CONTRACT.md")
AUDIT = Path("docs/blueprint/audits/2026-11-20_pipeline_contract_hash_rule.md")
VALIDATION = Path("docs/blueprint/validation/README.md")
LISTING = Path("docs/blueprint/validation/source_checks/archive_listing_raw.json")
EVIDENCE = Path("tools/evidence/audit7-pipeline-contract-hash-rule/README.md")
AUDIT9 = Path("tools/evidence/audit9-html-hash-v1-v2-baseline/README.md")
BLUEPRINT = Path("docs/BLUEPRINT.md")
BUNDLE = Path("docs/blueprint/proposals/설계검토_결과")
PENDING = "위임 결정·가역·사용자 확정 아님"

# Byte SHA-256 and v3 content SHA-256 computed from the pinned 2026-10-09 R2 originals.
BASELINES = {
    "klia_pub_cancer_compare": (
        "2d384476ec877db49fa7bb28488777c6040dc43e298f71703ec52f64bc598ff5",
        "4901d642ea2caf9a587bb1cbbdaf2ff0432c92d37334a15aded2b5efe2ac733a",
    ),
    "klia_pub_cancer_criteria": (
        "200da98f6bde03bc5ee5c4f38b0ff192ab4653fb037e26ac47d13593e9798b35",
        "b403228297d794e37ff1e0664b6ec4997897c5f7471e88e5b99ce37765676093",
    ),
    "kb_caregiver_cost_html": (
        "6ade7ccbb07bfa9ae002ec686131167fa308e6a2d0b7730d85b34698b13ed0b2",
        "b7f283445efd006f81769d794d5d755b96e106d3a4c89974e379175380c9180b",
    ),
}


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class HtmlBaselineContract(unittest.TestCase):
    def test_decision_fixes_the_operator_copy_path(self):
        text = read(DECISION)
        for phrase in (PENDING, "지정 실행 환경", "SHA-256", "objects/sha256/<aa>/<bb>/<sha256>",
                       "재수집으로 대체하지 않는다", "DEC-D-04", "후속 작업",
                       "rebaseline_html_samples.py", DECISION.stem):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        for sample_id, (digest, _) in BASELINES.items():
            with self.subTest(sample_id=sample_id):
                self.assertIn(sample_id, text)
                self.assertIn(digest, text)
        self.assertIn(AUDIT.name, text)
        self.assertIn(EVIDENCE.parent.name, text)

    def test_current_baselines_match_the_fixed_archive_keys(self):
        with sa.SAMPLES.open(encoding="utf-8", newline="") as f:
            rows = {r["sample_id"]: r for r in csv.DictReader(f)}
        self.assertEqual({sid for sid, r in rows.items() if r["format"] == "html"}, set(BASELINES))
        listing = json.loads(read(LISTING))["objects"]
        for sample_id, (digest, content_digest) in BASELINES.items():
            with self.subTest(sample_id=sample_id):
                row = rows[sample_id]
                self.assertEqual(row["sha256"], digest)
                self.assertEqual(row["content_hash_rule"], hch.RULE)
                self.assertEqual(row["content_sha256"], content_digest)
                self.assertEqual(listing.get(sa.object_key(digest)), digest)

    def test_blueprint_documents_the_current_rule(self):
        paragraph = next(line for line in read(BLUEPRINT).splitlines()
                         if line.startswith("동적 HTML의 현재 본문 해시 규칙"))
        self.assertIn(f"`{hch.RULE}`", paragraph)
        self.assertIn(DECISION.name, paragraph)

    def test_pipeline_contract_sections_use_the_current_rule(self):
        section3 = read(CONTRACT).split("\n## 3. ", 1)[1].split("\n## 4. ", 1)[0]
        restoration, archive = section3.split("\n### 3.1 ", 1)
        blueprint_section4 = read(BLUEPRINT).split("\n## 4. ", 1)[1].split("\n## 5. ", 1)[0]
        corrections = re.findall(
            r"^\| \[§(3(?:\.1)?)\]\(data/DATA_PIPELINE_CONTRACT\.md#[^\s)]+\)"
            r" \| `(html-visible-text-v\d+)` \| `(html-visible-text-v\d+)` \|$",
            blueprint_section4,
            re.MULTILINE,
        )
        for number, section in (("3", restoration), ("3.1", archive)):
            with self.subTest(section=number):
                rules = re.findall(r"`(html-visible-text-v\d+)`", section)
                self.assertEqual(len(rules), 1)
                # BLUEPRINT §0.1 gives the section-specific correction precedence.
                replacements = [(old, current) for target, old, current in corrections if target == number]
                if replacements or rules != [hch.RULE]:
                    self.assertEqual(replacements, [(rules[0], hch.RULE)])

    def test_schedule_task_and_rendered_spec_use_the_current_rule(self):
        tasks = json.loads(read(BUNDLE / "tasks.json"))["tasks"]
        task = next(task for task in tasks if task["id"] == "T-DT-05")
        self.assertIn(f"변경 감지({hch.RULE} 재사용)", task["name"])
        row = next(line for line in read(BUNDLE / "03_작업명세.md").splitlines()
                   if line.startswith("| T-DT-05 | 일일 스케줄"))
        self.assertEqual(row.split("|")[2].strip(), task["name"])

    def test_rebaseline_evidence_and_detect_state_are_documented(self):
        section = read(VALIDATION).split("### HTML 본문 해시", 1)[1].split("### 검증 이력", 1)[0]
        for phrase in ("R2 원본으로 다시 계산했다", "rebaseline_html_samples.py", DECISION.name,
                       AUDIT9.parent.name, vs.DETECT_STATE_DIR, "last_observation", "samples.csv"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)
        for path in (AUDIT, EVIDENCE):
            with self.subTest(record=path):
                self.assertIn(DECISION.name, read(path))


@unittest.skipUnless(os.environ.get("ONJEON_ARCHIVE_RAW"), "local copy of the three R2 originals required")
class ArchivedHtmlBaselines(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.raw_dir = Path(os.environ["ONJEON_ARCHIVE_RAW"])

    def test_r2_originals_recompute_the_published_baselines(self):
        samples = shutil.copyfile(sa.SAMPLES, self.root / "samples.csv")
        self.assertEqual(migration.rebaseline(samples, self.raw_dir),
                         {sid: content for sid, (_, content) in BASELINES.items()})
        self.assertEqual(samples.read_bytes(), sa.SAMPLES.read_bytes())

    def test_kb_detect_distinguishes_unchanged_volatile_and_visible_content(self):
        row, = [r for r in vs.rows() if r["sample_id"] == "kb_caregiver_cost_html"]
        original = sa.LocalStore(self.raw_dir).get(sa.object_key(row["sha256"]))
        self.assertEqual(sa.sha256_bytes(original), row["sha256"])
        self.assertIn(b"147,000", original)
        cases = (
            (original, "unchanged_bytes"),
            (original + b"<!-- fixture_only session marker A -->", "bytes_changed_content_same"),
            (original + b"<!-- fixture_only session marker B -->", "bytes_changed_content_same"),
            (original.replace(b"147,000", b"149,000", 1), "changed"),
        )
        report = self.root / "report.json"
        args = Namespace(raw=None, out=self.root / "cache", report=report, archive_new=False)
        for body, status in cases:
            with self.subTest(status=status), mock.patch.object(vs, "rows", return_value=[row]), \
                    mock.patch.object(vs, "fetch", return_value=(body, "text/html", row["url"])), \
                    mock.patch.object(vs, "tool_version", return_value=None), redirect_stdout(io.StringIO()):
                self.assertEqual(vs.cmd_detect(args), 0)
                result, = json.loads(report.read_text(encoding="utf-8"))["results"]
                self.assertEqual(result["status"], status)
                self.assertEqual(result["sha256_now"], sa.sha256_bytes(body))
                self.assertEqual((args.out / row["cache_path"]).read_bytes(), body)
                if status != "unchanged_bytes":
                    self.assertEqual(result["content_hash_rule"], hch.RULE)


if __name__ == "__main__":
    unittest.main()
