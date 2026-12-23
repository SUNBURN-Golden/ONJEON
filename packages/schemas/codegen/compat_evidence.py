"""Summarize the compatibility result recorded by refresh_evidence.sh."""
import re
import sys
from pathlib import Path


SUMMARY_PREFIX = "| 이전 계약 릴리스 호환 검사 | "
NO_BASELINE = "no previous contracts-* tag in HEAD history"
TAGGED_DIFF = re.compile(r"== structural diff against (contracts-\S+) \((?:[0-9a-f]{40}|[0-9a-f]{64})\)")


def baseline_summary_row(log):
    """Render the index row when both captures agree on the baseline and verdict."""
    sections = re.split(r"(?m)^\$ ", log)
    if len(sections) == 5:
        latest, required = (section.splitlines()[1:] for section in sections[-2:])
        if (latest[:1] == [f"BASELINE: {NO_BASELINE}; nothing to compare with."]
                and latest[-2:] == ["self-test ok", "exit code: 0"]
                and required == [f"error: {NO_BASELINE}; ONJ_REQUIRE_BASELINE=1 requires a previous release",
                                 "exit code: 2"]):
            return (f"{SUMMARY_PREFIX}HEAD 이력에 이전 `contracts-*` 태그가 없어 필드 삭제 자체 시험을 실행했다. "
                    "이전 릴리스를 요구한 호출은 종료 코드 2를 반환했다. 이전 릴리스와의 호환성은 미검증이다. |")

        baseline = TAGGED_DIFF.fullmatch(latest[0]) if latest else None
        if baseline and latest[:1] == required[:1] and latest[-2:] == required[-2:]:
            result = f"compatible with {baseline[1]}"
            if latest[-2:] == [result, "exit code: 0"]:
                return (f"{SUMMARY_PREFIX}이전 `contracts-*` 태그와의 구조 비교 및 "
                        "Rust·TypeScript·Dart 클라이언트 탐침을 통과했다. 비교한 태그와 커밋은 호환 검사 로그에 있다. |")
            if latest[-2:] == [f"{result} (breaking, major bumped)", "exit code: 0"]:
                return (f"{SUMMARY_PREFIX}이전 `contracts-*` 태그와의 구조 비교에서 호환성을 깨는 변경을 확인했다. "
                        "계약 버전 증가가 이 변경을 허용해 검사는 종료 코드 0을 반환했고 이전 클라이언트 탐침은 건너뛰었다. |")

    raise ValueError("check_compat.log does not contain matching --latest and required-baseline results")


if __name__ == "__main__":
    try:
        print(baseline_summary_row(Path(sys.argv[1]).read_text(encoding="utf-8")))
    except ValueError as error:
        raise SystemExit(str(error)) from None
