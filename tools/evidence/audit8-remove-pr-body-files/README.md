# Audit 8 PR 본문 초안 정리

`audit8-remove-pr-body-files` 1차 수정에서 `infra/compose/PR_본문.md`를 제거했다. 통합 담당자가 PR #101 설명에 반영할 수 있도록 원문을 Git에서 제외된 작업 트리의 `target/audit8-pr-descriptions/T-OP-01-PR-101.md`에 보관하고 `HEAD`의 파일과 바이트 단위로 대조했다. Compose의 검증 기록은 [Compose 시험 안내](../../../infra/compose/README.md#시험)에 있다.

가드가 허용 경로 밖으로 판정한 `docs/vm_check/2026-10-16/PR_본문.md`가 `HEAD`와 로컬 `origin/main`의 원본에 바이트 단위로 일치함을 확인했다. `paths_within_scope`에 실제 변경 파일 세 개와 노드의 경로 규칙을 적용하면 통과한다. VM 점검 초안의 경로를 변경 목록에 추가하면 실패한다.

[Compose 정적 시험](../../../infra/compose/tests/test_compose_static.py)은 Compose 초안의 재등장을 검사한다. 비밀값처럼 보이는 문자열 검사에서 파일명에 따른 40자리 SHA 마스킹을 제거했다. 작업 트리 안의 임시 복사본에 원래 Compose 초안을 복원하면 부재 검사가 실패하고 제거하면 통과했다. 합성 40자리 16진수 문자열을 이전 Compose 초안 이름과 일반 Markdown 이름에 각각 넣었을 때 문자열 검사가 두 파일에서 모두 실패했고, 시험용 파일을 제거한 뒤 통과했다.

## 재실행 결과

- `python3 -I -m unittest discover -s infra/compose/tests -v`에서 ShellCheck를 포함한 정적 시험 42개가 통과했다. `bash infra/compose/smoke.sh`에서도 42개가 통과했고, Docker 실기동은 `LIVE: PASSED`, 종료 코드 0을 기록했다.
- `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline`에서 작업 공간 시험과 문서 시험 566개가 통과했고 기존 재생성 시험 1개를 건너뛰었다. 순서 보존 2개, 시나리오 API 4개, 온톨로지 실행기 4개와 Rust 형식·Clippy 검사도 통과했다.
- Rust·TypeScript·Dart 계약 빌드와 호환성 자체 시험이 통과했다. 계약 Python 전체 시험에서 143개가 통과했고, 기본 설정이 건너뛴 다중 클라이언트 시험 2개와 잠금 파일 회귀를 CI 설정으로 다시 실행해 모두 통과했다.
- `tools/tests` Python 시험 1,834개 중 1,828개가 통과했고 기존 선택 시험 6개를 건너뛰었다. `tools/daemon/runner_verify/tests`는 81개가 모두 통과했다.

