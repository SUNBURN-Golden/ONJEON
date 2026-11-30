# Audit 8 PR 본문 초안 정리

## 3차 재검토 상태

| 검토 항목 | 확인 결과 |
|---|---|
| Compose 초안 | `infra/compose/PR_본문.md`가 작업 트리와 Git 인덱스에서 제거됐다. Compose 정적 시험은 해당 경로를 검사하며 비밀값 형태 검사에는 파일명별 SHA 예외가 없다. |
| VM 초안 | `docs/vm_check/2026-10-16/PR_본문.md`가 Git 인덱스에 남아 있다. 이 경로의 삭제와 두 경로를 검사하는 회귀 시험은 로컬 검증용 패치에 들어 있다. 현재 노드의 허용 목록에는 해당 VM 파일이 없다. |
| 원래 PR 설명 | 리뷰에서 PR #101과 #98의 설명에 초안 파일 안내가 남아 있음을 확인했다. 두 교체 본문을 로컬에서 검증했다. GitHub 게시와 게시 후 확인은 통합 담당자의 작업이다. |

[Compose 정적 시험](../../../infra/compose/tests/test_compose_static.py) · [Compose 시험 안내](../../../infra/compose/README.md#시험).

## 통합 담당자 인계

1. `target/audit8-pr-descriptions/publish-PR-101.md`와 `target/audit8-pr-descriptions/publish-PR-98.md`를 각각 PR #101과 #98의 설명에 넣고 기존 초안 파일 안내를 제거한다. 두 본문은 마지막으로 추적된 초안의 내용을 담고 있으며 로컬 Git 객체에서 각각 7개와 9개의 증거 링크 대상을 확인했다. 원본은 Compose 삭제 직전 커밋(`e51d82a`)과 PR #98 병합 커밋(`8d4c9d3`)의 해당 파일에서 복구할 수 있다.
2. VM 초안 경로 하나의 삭제가 승인되면 `target/audit8-fix-round2/remove-vm-draft.patch`를 `git apply --index`로 적용한다. `git apply --check --index`가 통과했다. 적용 후 두 초안 경로가 Git 인덱스에서 제거됐는지와 Compose 회귀 시험이 두 경로를 검사하는지 확인한다.
3. PR #716 설명에는 실제 변경이 반영되고 두 원래 PR의 설명이 교체된 것을 확인한 뒤 결과를 기록한다.

게시용 본문, 패치, 시험 로그는 작업 트리의 Git 제외 경로인 `target/` 아래에 있다. 3차 재검증 로그는 `target/audit8-fix-round3/logs/`에 있다.

## 3차 회귀 확인

- 작업 트리와 VM 초안 삭제를 반영한 시험용 복사본에서 각각 `bash infra/compose/smoke.sh`를 실행했다. 두 실행 모두 ShellCheck를 포함한 정적 시험 42개가 통과했고 격리된 Docker 환경에서 `LIVE: PASSED`를 기록했다.
- 복사본에서 두 원본 초안을 각 경로에 하나씩 복원하거나 해당 경로에 깨진 심볼릭 링크를 두면 회귀 시험이 경로를 명시하며 실패했다. 두 경로가 비어 있는 상태에서 다시 통과했다.
- 복사본의 이전 Compose 초안 이름과 일반 Markdown 파일명에 각각 합성 40자리 16진수 문자열을 넣으면 비밀값 형태 검사가 두 파일 모두에서 실패했다. 시험 파일을 제거한 상태에서 다시 통과했다.
- `tools/tests`는 1,834개 중 1,828개가 통과하고 기존 선택 시험 6개를 건너뛰었다. 실행기 검증은 81개가 통과했다. Rust 작업 공간 시험과 문서 시험은 566개가 통과하고 기존 재생성 시험 1개를 건너뛰었다. 순서 보존·시나리오 API·온톨로지 실행기 시험과 Rust 형식·Clippy 검사도 통과했다.
- Rust·TypeScript·Dart 계약 빌드와 계약 Python 시험 145개가 통과했다. 앞선 계약 태그가 없는 체크아웃에서 호환성 자체 시험이 필드 삭제를 검출했다.
