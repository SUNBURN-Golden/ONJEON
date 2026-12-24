"""설치된 PR 템플릿과 최초 제안 당시의 변경 근거를 독립 검증한다."""
import difflib
import hashlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / ".github/pull_request_template.md"
EVIDENCE = ROOT / "tools/evidence/audit3-pr-template-task-fields"
PROPOSAL = EVIDENCE / "proposed_pull_request_template.md"
PATCH = EVIDENCE / "template.patch"
PURPOSE = "docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md"


class ProposedPrTemplate(unittest.TestCase):
    def setUp(self):
        self.template = PROPOSAL.read_text(encoding="utf-8")

    def baseline(self):
        # 이전 패치는 제안 당시의 템플릿에 대해 검증한다.
        original = self.template[self.template.index("## 목적과 설계 연결"):]
        self.assertEqual(
            hashlib.sha256(original.encode("utf-8")).hexdigest(),
            "3c943f93d930610ddcd40dc4014cfbe0a6aba82c083014f622328abd8f2a3a3a",
        )
        return original

    def test_patch_exactly_describes_proposal_and_preserves_current_template(self):
        current = self.baseline()
        self.assertTrue(self.template.endswith(current))
        expected_patch = "".join(difflib.unified_diff(
            current.splitlines(keepends=True),
            self.template.splitlines(keepends=True),
            fromfile="a/.github/pull_request_template.md",
            tofile="b/.github/pull_request_template.md",
        ))
        self.assertTrue(expected_patch, "proposal must add the missing fields")
        self.assertEqual(expected_patch, PATCH.read_text(encoding="utf-8"))

    def test_patch_applies_cleanly_without_writing_live_template(self):
        before = TEMPLATE.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / TEMPLATE.relative_to(ROOT)
            copy.parent.mkdir(parents=True)
            copy.write_text(self.baseline(), encoding="utf-8")
            result = subprocess.run(
                ["git", "apply", "--check", str(PATCH)], cwd=tmp,
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(before, TEMPLATE.read_bytes())

    def field(self, label):
        # 설명 문장에 이름만 언급하는 것으로는 작성 필드를 대체하지 못한다.
        match = re.search(rf"^- {re.escape(label)}:[ \t]*([^\n]*)$",
                          self.template, re.MULTILINE)
        self.assertIsNotNone(match, f"missing PR field: {label}")
        return match.group(1)

    def test_task_and_author_fields_are_explicit(self):
        self.field("과제 ID (`task_id`)")
        authors = self.field("작성 모델 역할·실행 경로 (`authors`)")
        self.assertIn("모델 식별자 원문", authors)
        self.assertIn("제외", authors)

    def test_product_purpose_row_points_to_completion_criteria(self):
        self.field("제품 목적 P행")
        self.assertIn("P01~P19", self.template)
        self.assertIn(f"]({PURPOSE})", self.template)
        self.assertTrue((ROOT / PURPOSE).is_file())

    def test_target_sha_and_reproducible_test_log_have_separate_fields(self):
        sha = self.field("대상 SHA (`target_sha`)")
        self.assertIn("전체 커밋 SHA", sha)
        self.assertIn("미커밋 변경", sha)
        log = self.field("테스트 로그 (`test_log_ref`)")
        for required in ("명령", "종료 코드", "결과", "경로/링크"):
            with self.subTest(required=required):
                self.assertIn(required, log)

    def test_existing_design_traceability_and_validation_limits_remain(self):
        for label in (
            "정보 비대칭(A), 소비자 질문(Q), 계층(L), 불변식(I), 마일스톤(M)",
            "해결하는 소비자 질문",
            "요구 ID (`docs/blueprint/REQUIREMENTS.md`)",
            "수락 사례와 기대 결과",
            "실제 수행한 검증 및 결과",
            "합성 검증 / 실제 원문 검증 / 사용자 검증 중 해당 범위",
            "미정 또는 지원하지 않는 동작",
        ):
            with self.subTest(field=label):
                self.field(label)
        self.assertIn("CI 성공을 실제 상품 정확도나 출시 승인으로 표현하지 않았다",
                      self.template)


class InstalledPrTemplate(unittest.TestCase):
    def setUp(self):
        self.body = TEMPLATE.read_text(encoding="utf-8")

    def test_live_fields_and_purpose_range(self):
        for label in (
            "과제 ID (`task_id`)", "노드 ID", "제품 목적 P행",
            "작성 모델 역할·실행 경로 (`authors`)", "대상 SHA (`target_sha`)",
            "테스트 로그 (`test_log_ref`)", "요구 ID (`docs/blueprint/REQUIREMENTS.md`)",
            "실제 수행한 검증 및 결과", "미정 또는 지원하지 않는 동작",
        ):
            with self.subTest(label=label):
                self.assertRegex(self.body, rf"(?m)^- {re.escape(label)}:")
        self.assertIn("01~20", self.body)
        self.assertIn(f"]({PURPOSE})", self.body)
        self.assertIn("CI 성공을 실제 상품 정확도나 출시 승인으로 표현하지 않았다", self.body)
        for word in ("모델 식별자 원문", "전체 커밋 SHA", "미커밋 변경", "실행 명령", "종료 코드", "결과", "경로/링크"):
            self.assertIn(word, self.body)

    def check_body(self, body):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "tools/ci/check_pr_body_traceability.py"),
             "--body", body], cwd=ROOT, capture_output=True, text=True, check=False,
        )

    def test_blank_form_does_not_count_as_evidence(self):
        for body in (self.body, re.sub(r"<!--.*?-->", "", self.body, flags=re.S)):
            with self.subTest(rendered=body != self.body):
                result = self.check_body(body)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("PR-TRACE-MISSING", result.stderr + result.stdout)

    def test_explicit_reference_can_be_recognised(self):
        for reference in ("노드 ID: `audit3-pr-template-task-fields`", "P20"):
            with self.subTest(reference=reference):
                result = self.check_body(self.body + "\n" + reference)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
