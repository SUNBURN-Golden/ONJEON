"""ADR-0018 §4의 범위를 현행 원장과 Audit 1의 당시 교체안에서 각각 검증한다.

현행 원장은 D19를 BP-D-19로 이관했고 결정 상태 열을 추가했다. 패치 유무와
무관하게 O01은 해결 상태여야 한다. 과거 다섯 열 패치는 감사 당시의 원문에
적용해 문맥과 한 행 교체, 열린 질문으로의 회귀 거부를 계속 검사한다.
"""
import functools
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "docs/blueprint/DECISIONS.md"
PATCH = ROOT / "docs/review/2026-10-23_audit1_decisions_o01.patch"
ADR_0018 = ROOT / "docs/decisions/ADR-0018-보험-데이터-지식-기반의-정체성과-범위.md"

# Audit 1 당시 원장 49~55행. 패치 문맥이 변해도 독립적으로 대조한다.
AUDITED_LINES = """
| ID | 질문·산출물 | 책임 역할 | 결정 시점 | 그 전 허용 / 차단 |
|---|---|---|---|---|
| O01 | 공제·우체국보험의 포함 여부(전체 기관·소스 목록 작성 자체는 구현 작업, D11) | 제품 책임자 | M3 확장 전 | 별도 분모로 조사 / 보험사 확보율에 혼합 금지 |
| O02 | 소스별 수집·재사용 조건, 공개 조회 한도 | 데이터 운영 책임 | 어댑터 가동 전 | 조사 허용 / 제한 우회·미확인 대량 조회 금지 |
| O03 | 질병·담보 라벨 사전 v1, 코드 개정판 매핑 | 데이터 정책 책임 | M1 완료 전 | 후보 추출 / 정의 불명확 정규 라벨 승격 금지 |
| O04 | 예산 비교에서 동일 조건 판정·묶음 규칙 | 가격 데이터 책임 | 가격 기능 활성화 전 | 가격 보존 / 근거 없는 합계·절감액 금지 |
""".splitlines()

OPEN_QUESTION = "공제·우체국보험의 포함 여부"
STRUCK_QUESTION = f"~~{OPEN_QUESTION}~~"
POST_INCLUDED = "우체국보험 포함(기관 유형 구분)"
MUTUAL_EXCLUDED = "공제 제외(확보율 분모에서도 제외)"
D11_NOTE = "전체 기관·소스 목록 작성 자체는 구현 작업(D11)"
STALE_TIMING = "M3 확장 전"
STALE_RULE = "별도 분모로 조사"


def read(path):
    return path.read_text(encoding="utf-8")


def cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def only_row(lines, ident):
    rows = [line for line in lines if line.startswith(f"| {ident} |")]
    if len(rows) != 1:
        raise AssertionError(f"원장에 {ident} 행이 정확히 하나 있어야 한다 (지금 {len(rows)}개)")
    return rows[0]


def patch_hunk():
    """패치의 유일한 hunk를 (이전 블록, 이후 블록, 지운 행들, 넣은 행들)로 돌려준다."""
    lines = read(PATCH).splitlines()
    if lines[:2] != ["--- a/docs/blueprint/DECISIONS.md", "+++ b/docs/blueprint/DECISIONS.md"]:
        raise AssertionError("패치는 원장 한 파일만 다뤄야 한다")
    if not lines[2].startswith("@@ ") or any(l.startswith("@@ ") for l in lines[3:]):
        raise AssertionError("패치는 hunk 하나여야 한다")
    body = lines[3:]
    # 빈 문맥 행은 편집기가 뒤 공백을 지우면 " "가 아니라 ""로 남을 수 있다.
    context = [l[1:] if l else "" for l in body if l[:1] == " " or l == ""]
    if not context:
        raise AssertionError("문맥 행이 없다")
    old = [l[1:] if l else "" for l in body if l[:1] in (" ", "-") or l == ""]
    new = [l[1:] if l else "" for l in body if l[:1] in (" ", "+") or l == ""]
    removed = [l[1:] for l in body if l.startswith("-")]
    added = [l[1:] for l in body if l.startswith("+")]
    return old, new, removed, added


def occurrences(block, lines):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def contiguous(block, lines):
    return bool(occurrences(block, lines))


def apply_hunk(lines, old, new):
    """이전 블록이 정확히 한 번 나오는 자리에 이후 블록을 넣은 사본을 돌려준다 (git apply와 같은 결과)."""
    hits = occurrences(old, lines)
    if len(hits) != 1:
        raise AssertionError(f"패치의 이전 블록이 원장에 정확히 한 번 있어야 한다 (지금 {len(hits)}번)")
    i = hits[0]
    return lines[:i] + new + lines[i + len(old):]


def section(text, heading, next_heading):
    start = text.index(heading)
    end = text.index(next_heading, start)
    return text[start:end]


def assert_closed(tc, row, where):
    """O13 양식: 취소선 친 질문 → 결정 근거, 확정 범위, D11 구현 작업 구분, 오래된 후속 열 제거."""
    c = cells(row)
    tc.assertEqual(5, len(c), f"{where}: 다섯 열 원장 양식을 지켜야 한다")
    tc.assertTrue(c[1].startswith(STRUCK_QUESTION), f"{where}: 질문에 취소선을 넣고 시작해야 한다 (O13처럼)")
    tc.assertIn("D19", c[1], where)
    tc.assertIn("ADR-0018 §4", c[1], where)
    tc.assertIn(POST_INCLUDED, c[1], where)
    tc.assertIn(MUTUAL_EXCLUDED, c[1], where)
    tc.assertIn(D11_NOTE, c[1], f"{where}: 전체 목록 작성이 구현 작업(D11)이라는 구분은 보존한다")
    tc.assertEqual("제품 책임자", c[2], where)
    tc.assertNotIn(STALE_TIMING, c[3], f"{where}: 범위 결정은 이미 끝났다")
    tc.assertIn("ADR-0018", c[3], f"{where}: 결정 시점은 ADR-0018로 적는다")
    tc.assertNotIn(STALE_RULE, c[4], f"{where}: 공제는 확보율 분모에서 제외됐다")
    tc.assertIn("우체국보험 포함", c[4], where)
    tc.assertIn("공제", c[4], where)
    tc.assertIn("분모 제외", c[4], where)


def assert_current_closed(tc, lines):
    row = only_row(lines, "O01")
    tc.assertEqual(6, len(cells(row)))
    _, decision, owner, timing, rule, status = cells(row)
    tc.assertEqual(
        f"해결: [ADR-0018](../decisions/{ADR_0018.name})·BP-D-19로 "
        "우체국보험 포함(기관 유형은 구분), 공제 제외",
        decision,
    )
    tc.assertEqual("제품 책임자(준태님, 사용자 결정)", owner)
    tc.assertEqual("확정: 2026-10-10", timing)
    tc.assertEqual(
        "공제는 확보율 분모에서도 제외. 포함 범위의 전체 기관·상품·특약 목록 작성·분모 검증은 "
        "구현 작업(BP-D-11·BP-D-19)이며 범위 재결정을 기다리지 않음",
        rule,
    )
    tc.assertEqual("해결(기록 범위)", status)


def without_patch_require_closed(test):
    """패치 파일이 없으면(원장을 닫은 뒤) 패치 기반 시험은 원장 O01 행이 닫혔는지만 본다. skip이 아니다."""
    @functools.wraps(test)
    def wrapper(self):
        if PATCH.exists():
            return test(self)
        assert_current_closed(self, read(LEDGER).splitlines())
    return wrapper


def check_state(tc, lines, old, removed, added, patch_present):
    """원장(또는 그 사본)의 O01 행이 어느 상태인지 판정한다. 'open' 또는 'closed'; 그 밖에는 실패."""
    row = only_row(lines, "O01")
    tc.assertEqual(5, len(cells(row)), "O01 행은 다섯 열이어야 한다")
    if patch_present and row == removed[0]:
        # 미수정: 패치가 아직 그대로 적용돼야 하고, 적용 결과는 닫힌 행이어야 한다.
        tc.assertTrue(contiguous(old, lines), "원장 O01 주변이 바뀌어 패치가 더는 적용되지 않는다. 패치를 갱신하라")
        assert_closed(tc, added[0], "패치의 + 행")
        tc.assertNotIn(STRUCK_QUESTION, row)
        return "open"
    assert_closed(tc, row, "원장 O01 행")
    return "closed"


class Premise(unittest.TestCase):
    """O01이 묻는 것은 ADR-0018에 기록된 사용자 결정이 이미 답했고, 원장 D19가 그대로 옮겼다."""

    def test_d19_records_the_decided_scope(self):
        lines = read(LEDGER).splitlines()
        self.assertEqual(["D19", "BP-D-19"], cells(only_row(lines, "D19")))
        d19 = only_row(lines, "BP-D-19")
        self.assertIn("우체국보험(기관 유형 구분)", d19)
        self.assertIn("공제(분모에서도 제외)", d19)
        self.assertIn("ADR-0018", d19)

    def test_adr_0018_section_4_decides_both_institution_types(self):
        scope = section(read(ADR_0018), "### 4. 포괄 범위", "### 5. ")
        self.assertRegex(scope, r"(?m)^\| 우체국보험 \| \*\*포함\.\*\* .*기관 유형은 구분")
        self.assertRegex(scope, r"(?m)^\| 공제 \| \*\*제외\.\*\* .*확보율 분모에서도 제외")

    def test_adr_0018_closes_the_open_question(self):
        self.assertIn('열린 결정 "공제·우체국보험 포함 여부"를 닫는다', read(ADR_0018))


class PatchFile(unittest.TestCase):
    """커밋된 패치 자체: 원장 한 파일, hunk 하나, O01 한 행 교체. `-` 행은 감사가 지적한 문구, `+` 행은 닫힌 행."""

    def setUp(self):
        self.old, self.new, self.removed, self.added = patch_hunk() if PATCH.exists() else ([], [], [], [])

    @without_patch_require_closed
    def test_patch_replaces_exactly_the_o01_row(self):
        self.assertEqual(1, len(self.removed), "패치는 행 하나만 지운다")
        self.assertEqual(1, len(self.added), "패치는 행 하나만 넣는다")
        self.assertTrue(self.removed[0].startswith("| O01 |"))
        self.assertTrue(self.added[0].startswith("| O01 |"))
        self.assertEqual(5, len(cells(self.removed[0])))

    @without_patch_require_closed
    def test_patch_removes_the_audited_wording(self):
        stale = cells(self.removed[0])
        self.assertTrue(stale[1].startswith(OPEN_QUESTION), "패치가 지우는 행은 감사가 지적한 열린 질문이어야 한다")
        self.assertEqual(STALE_TIMING, stale[3])
        self.assertIn(STALE_RULE, stale[4])

    @without_patch_require_closed
    def test_patch_row_is_the_decided_scope(self):
        assert_closed(self, self.added[0], "패치의 + 행")

    @without_patch_require_closed
    def test_stale_row_fails_the_closed_checks(self):
        with self.assertRaises(self.failureException):
            assert_closed(self, self.removed[0], "패치의 - 행")


class LedgerCopyAfterPatch(unittest.TestCase):
    """패치를 원장 사본에 적용한 결과를 매 실행마다 검사한다 (닫힌 상태의 CI 검증)."""

    def setUp(self):
        self.lines = AUDITED_LINES
        if not PATCH.exists():
            return
        self.old, self.new, self.removed, self.added = patch_hunk()
        self.applied = apply_hunk(self.lines, self.old, self.new)

    @without_patch_require_closed
    def test_applied_copy_is_closed(self):
        for patch_present in (True, False):
            with self.subTest(patch_present=patch_present):
                self.assertEqual("closed", check_state(
                    self, self.applied, self.old, self.removed, self.added, patch_present
                ))
        self.assertNotIn(self.removed[0], self.applied)

    @without_patch_require_closed
    def test_applied_copy_changes_only_the_o01_row(self):
        self.assertEqual(len(self.lines), len(self.applied), "패치는 행 수를 바꾸지 않는다")
        diffs = [i for i, (a, b) in enumerate(zip(self.lines, self.applied)) if a != b]
        self.assertEqual(1, len(diffs), "패치는 원장에서 정확히 한 행만 바꾼다")
        self.assertEqual(self.removed[0], self.lines[diffs[0]])
        self.assertEqual(self.added[0], self.applied[diffs[0]])

    @without_patch_require_closed
    def test_stale_row_is_rejected_once_the_patch_is_gone(self):
        """닫는 라운드가 패치를 지운 뒤에는 원래 열린 질문으로 되돌리는 회귀가 실패한다."""
        self.assertTrue(self.added[0] in self.applied, "패치 적용 사본에 닫힌 O01 행이 있어야 한다")
        reopened = [self.removed[0] if line == self.added[0] else line for line in self.applied]
        with self.assertRaises(self.failureException):
            check_state(self, reopened, self.old, self.removed, self.added, patch_present=False)

    @without_patch_require_closed
    def test_reworded_row_is_rejected_in_both_states(self):
        """질문만 바꿔 쓴 제3의 문구는 패치 유무와 무관하게 실패한다."""
        reworded = self.removed[0].replace(OPEN_QUESTION, "공제·우체국보험 포함 여부 재검토", 1)
        self.assertNotEqual(reworded, self.removed[0])
        self.assertTrue(self.added[0] in self.applied, "패치 적용 사본에 닫힌 O01 행이 있어야 한다")
        tampered = [reworded if line == self.added[0] else line for line in self.applied]
        for patch_present in (True, False):
            with self.assertRaises(self.failureException):
                check_state(self, tampered, self.old, self.removed, self.added, patch_present)

    @without_patch_require_closed
    def test_duplicate_o01_row_is_rejected(self):
        self.assertTrue(self.added[0] in self.applied, "패치 적용 사본에 닫힌 O01 행이 있어야 한다")
        duplicated = list(self.applied)
        duplicated.insert(duplicated.index(self.added[0]) + 1, self.added[0])
        with self.assertRaises(self.failureException):
            check_state(self, duplicated, self.old, self.removed, self.added, patch_present=True)


class O01Row(unittest.TestCase):
    """감사 당시 다섯 열 원장과 패치의 호환성을 검사한다."""

    def setUp(self):
        self.lines = AUDITED_LINES
        self.row = only_row(self.lines, "O01")
        self.old, self.new, self.removed, self.added = patch_hunk() if PATCH.exists() else ([], [], [""], [""])

    @without_patch_require_closed
    def test_ledger_row_is_stale_or_closed(self):
        state = check_state(self, self.lines, self.old, self.removed, self.added, PATCH.exists())
        self.assertEqual("open", state)

    def test_ledger_keeps_five_columns(self):
        self.assertEqual(5, len(cells(self.row)))

    @without_patch_require_closed
    def test_closed_ledger_does_not_keep_the_stale_wording(self):
        target = self.added[0]
        self.assertNotIn(STALE_TIMING, target)
        self.assertNotIn(STALE_RULE, target)


class CurrentO01Row(unittest.TestCase):
    def setUp(self):
        self.lines = read(LEDGER).splitlines()
        self.row = only_row(self.lines, "O01")

    def test_current_ledger_is_closed(self):
        assert_current_closed(self, self.lines)
        self.assertNotIn(STALE_TIMING, self.row)
        self.assertNotIn(STALE_RULE, self.row)
        self.assertNotIn("포함 여부", self.row)

    def test_current_ledger_keeps_six_columns(self):
        header = only_row(self.lines, "ID | 질문·산출물")
        self.assertEqual(
            ["ID", "질문·산출물", "책임 역할", "결정 시점", "그 전 허용 / 차단", "결정 상태"],
            cells(header),
        )
        self.assertEqual(6, len(cells(self.row)))

    def test_current_ledger_rejects_reopened_reworded_or_duplicate_rows(self):
        for replacement in (
            [only_row(AUDITED_LINES, "O01")],
            [self.row.replace("해결(기록 범위)", "미정")],
            [self.row.replace("우체국보험 포함", "우체국보험 포함 여부 재검토")],
            [self.row, self.row],
        ):
            with self.subTest(replacement=replacement), self.assertRaises(self.failureException):
                assert_current_closed(self, [line for line in self.lines if line != self.row] + replacement)


if __name__ == "__main__":
    unittest.main()
