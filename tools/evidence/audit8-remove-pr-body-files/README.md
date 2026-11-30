# Audit 8 PR 본문 초안 정리

`infra/compose/PR_본문.md`는 1차 수정에서 제거했다. Compose 정적 시험은 초안의 재등장을 검사하며, 제공 파일의 비밀값 형태 검사에는 파일명에 따른 40자리 SHA 예외가 없다. [Compose 정적 시험](../../../infra/compose/tests/test_compose_static.py) · [Compose 시험 안내](../../../infra/compose/README.md#시험).

`docs/vm_check/2026-10-16/PR_본문.md` 삭제에는 이 노드의 경로 허용 목록에 해당 파일의 정확한 경로를 추가해야 한다. 로컬 경로 검사에서 현재 변경 목록은 통과했고, VM 초안의 경로를 추가하면 거부됐다. 그 한 경로를 허용 목록에 추가했을 때 전체 변경 목록이 통과했다.

## 통합 담당자 인계

- 작업 트리의 Git 제외 경로 `target/audit8-pr-descriptions/publish-PR-101.md`와 `target/audit8-pr-descriptions/publish-PR-98.md`에 각 PR 설명에 넣을 본문을 준비했다. 원문은 로컬 Git 객체와 바이트 단위로 일치하며, 게시용 본문에는 병합 커밋에 고정한 증거 링크를 추가했다. 통합 담당자가 기존 설명의 `PR_본문.md` 안내를 해당 본문으로 교체하고 두 PR에서 게시 결과를 확인해야 한다. 게시 확인은 아직 남아 있다.
- `target/audit8-fix-round2/remove-vm-draft.patch`에는 VM 초안 삭제와 두 경로를 확인하는 Compose 정적 시험이 들어 있다. `git apply --check`를 통과했으며, 경로 승인 후 적용할 수 있다. PR #716의 설명에는 적용 범위와 두 원래 PR의 게시 상태를 확인한 뒤 기록한다.

## 회귀 확인

- 작업 트리와 패치를 적용한 시험용 복사본에서 `bash infra/compose/smoke.sh`를 각각 실행했다. 두 실행 모두 ShellCheck를 포함한 정적 시험 42개가 통과했고 Docker 실기동은 `LIVE: PASSED`를 기록했다. 복사본에서 원래 초안 두 개를 하나씩 복원했을 때 회귀 시험은 각각 해당 경로를 지목해 실패했고, 둘 모두 제거한 상태에서 다시 통과했다.
- 같은 복사본에서 합성 40자리 16진수 문자열을 이전 Compose 초안 이름과 일반 Markdown 이름에 각각 넣으면 비밀값 형태 검사가 두 파일 모두에서 실패했다. 시험용 파일을 제거한 상태에서 다시 통과했다.
- 작업 트리에서 `tools/tests`는 1,834개 중 1,828개 통과 및 6개 건너뜀, 실행기 검증은 81개 통과를 기록했다. Rust 작업 공간과 문서 시험 566개가 통과했고 기존 재생성 시험 1개를 건너뛰었다. 순서 보존·시나리오 API·온톨로지 실행기 시험과 Rust 형식·Clippy 검사도 통과했다.
- Rust·TypeScript·Dart 계약 빌드, 호환성 자체 시험 및 계약 Python 시험 145개가 통과했다. 이 결과는 로컬 재실행에서 얻었다.
