# Audit 8 PR 본문 초안 정리

## 9차 수정 상태 — 차단됨(운영자·감독 프로세스 조치 필요)

노드 `audit8-remove-pr-body-files` · 검토 대상 head `9d047ea13dc1d4b19b1a5edbf1597d0aad06ee26`(CI 실행 `46919391381` · 리뷰어 `st_re_review` `VERDICT: BLOCK`) 위의 9차 작업 트리.

이 노드는 **허용 경로 제한과 GitHub 호출 금지 규칙 때문에 남은 세 차단 지적을 작업 트리 안에서 완결할 수 없다.** 실제 작업 트리에서 Compose 정적 시험은 현재 42건 중 1건 실패하며(`compose-smoke`는 실기동 시험 전에 종료), 분리 복사본의 통과를 현 브랜치의 검증 통과로 주장하지 않는다. 7·8차 수정에서 `STATUS: READY`로 반환했을 때 같은 실패 CI와 `VERDICT: BLOCK` 반복이 이어졌으므로, 9차 응답은 자동 수정 루프를 멈추고 운영자·감독 프로세스의 권한 조치를 요청하기 위해 `STATUS: DECISION_REQUIRED`로 종료한다(보호 경로인 `DECISION_REQUIRED.md`는 생성하지 않는다).

| 검토 항목 | 현재 상태 | 차단 사유 / 근거 |
|---|---|---|
| Compose 초안 및 예외 제거 | **범위 내 완료** | `infra/compose/PR_본문.md`는 `9ae1e6b`에서 삭제됐고, [Compose 정적 시험](../../../infra/compose/tests/test_compose_static.py)의 `PR_본문.md` 40자리 SHA 마스킹 예외도 제거됐다. |
| 차단 1 — VM 초안 삭제 및 두 경로 회귀 | **차단(미완료 · 시험 실패)** | `docs/vm_check/2026-10-16/PR_본문.md`는 이 노드의 허용 경로(`docs/BLUEPRINT.md`, `docs/blueprint/**`, `docs/decisions/**`, `packages/schemas/**`, `packages/rules-engine/**`, `.github/workflows/**`, `tools/**`, `services/**`, `apps/**`, `data/**`, `infra/**`, `README.md`) 밖이므로 삭제할 수 없다(`paths_within_scope` 검사에서도 현재 허용 경로로 `False`, 해당 경로 1건 추가 시 `True`). 두 경로를 검사하는 `RepositoryHygiene.test_pr_body_drafts_are_absent`를 약화하지 않고 유지하므로 현 작업 트리에서 실패한다(CI 실행 `46919391381`의 `rules-engine`·`compose-smoke` 실패 및 실기동 전 종료와 동일). |
| 차단 2 — PR #101·#98 설명 이전 | **차단(미완료)** | PR #101과 PR #98의 GitHub 설명에 여전히 `PR_본문.md` 안내가 남아 있다. 빌더는 Git 커밋·푸시와 GitHub 호출이 금지돼 있어 두 PR 본문을 직접 수정할 수 없다. |
| 차단 3 — PR #716 설명 정정 및 링크 교체 | **차단(미완료)** | 현재 PR #716 설명이 "두 초안 삭제 완료·Compose 정적 시험 42건 통과"라고 잘못 적고 있으며 작업 트리 전용 경로 링크(`/workspace/...`)를 포함하고 있다. 빌더는 PR #716 본문을 직접 수정할 수 없으며 감독 프로세스·운영자가 정정해야 한다. |

관련 경로: [두 경로 회귀 시험](../../../infra/compose/tests/test_compose_static.py) · [Compose 시험 안내](../../../infra/compose/README.md#시험) · [PR 본문 추적성 검사](../../ci/check_pr_body_traceability.py) · [코드 CI](../../../.github/workflows/ci.yml).

## 감독 프로세스·운영자 인계 절차

이 절차는 Git 제외 경로(`target/`)나 외부 임시 파일에 의존하지 않으며, 저장소의 불변 Git 객체만으로 어떤 새 체크아웃에서도 그대로 실행할 수 있다. 임시 PR 텍스트를 저장소 안에 다른 파일로 다시 커밋하지 않았다.

1. **PR #716 설명의 오기 문구와 작업 트리 전용 링크를 즉시 정정한다(차단 3).**
   - 현재 브랜치에서는 `infra/compose/PR_본문.md`와 `test_compose_static.py`의 SHA 예외만 제거됐고, `docs/vm_check/2026-10-16/PR_본문.md`는 허용 경로 밖이라 추적 중이며, 그 결과 CI 실행 `46919391381`에서 Compose 정적 시험 42건 중 1건(`RepositoryHygiene.test_pr_body_drafts_are_absent`)이 실패하고 `compose-smoke`가 실기동 시험 전에 종료됨을 사실대로 기재한다.
   - PR #716 설명 안의 작업 트리 전용 경로 링크(`/workspace/...`)를 모두 제거하고 저장소 경로 또는 GitHub blob URL(`infra/compose/tests/test_compose_static.py`, `tools/evidence/audit8-remove-pr-body-files/README.md`)로 교체한다.
   - `pr-traceability` 워크플로가 본문 편집 시 단독 실행되므로 노드 식별자 `audit8-remove-pr-body-files`를 유지한다.
2. **권한 있는 운영자가 VM 초안을 삭제하고 Compose 전체 시험을 실행한다(차단 1).**
   - 브랜치 체크아웃(또는 `docs/vm_check/2026-10-16/PR_본문.md`를 허용 경로에 추가한 후속 실행)에서 아래를 실행한다:
     ```sh
     git rm docs/vm_check/2026-10-16/PR_본문.md
     ```
   - `git ls-files infra/compose/PR_본문.md docs/vm_check/2026-10-16/PR_본문.md` 출력이 비어 있는지 확인한다.
   - `python3 -I -m unittest discover -s infra/compose/tests -v`와 `bash infra/compose/smoke.sh`(ShellCheck 및 Docker 포함)를 실행해 회귀 시험 42건 통과와 `LIVE: PASSED`를 확인한다.
3. **PR #101과 PR #98의 GitHub 설명에 삭제 전 원문을 옮겨 기존 `PR_본문.md` 안내를 대체한다(차단 2).**
   - **PR #101 (`T-OP-01`):** 삭제 직전 원문은 `git show e51d82a32e34c96547ba68de3e8a08672c1a909a:infra/compose/PR_본문.md`(병합 시점 원본은 `631331fde3f77072d7f5a2f1ac5afb1552ef9ac3:infra/compose/PR_본문.md`)에서 추출한다. 유일한 상대 링크(38행 `../../docs/blueprint/audits/2026-11-30_ci_missing_jobs.md`)는 GitHub PR 설명에서 깨지지 않도록 커밋 고정 URL `https://github.com/SUNBURN-Golden/ONJEON/blob/e51d82a32e34c96547ba68de3e8a08672c1a909a/docs/blueprint/audits/2026-11-30_ci_missing_jobs.md`로 바꾼다. 본문이 언급하는 `infra/compose/evidence/` 파일들은 `e51d82a` 및 현 브랜치에 그대로 유지된다.
   - **PR #98 (`T-OP-09`):** 원문은 `git show 8d4c9d3bda3164b62699d0a8e773edaf7bee992c:docs/vm_check/2026-10-16/PR_본문.md`(현 `HEAD`의 파일과 바이트 단위 일치, 상대 마크다운 링크 0건)에서 추출한다. `docs/vm_check/2026-10-16/`의 나머지 9개 검증 산출물(`RESULTS.md`, `exit_code_table.md`, `runner_verify.json`, `runner_verify.log`, `static_checks.log`, `summary.json`, `unittest.log`, `unittest_T-OP-00.log`, `unittest_tools_tests.log`)은 저장소에 유지된다.
   - PR #101 링크 치환본과 PR #98 원문 모두 `tools/ci/check_pr_body_traceability.py`를 종료 코드 0으로 통과함을 로컬에서 확인했다(`T-OP-01`, `T-OP-09`).
4. **통합 완료 후 PR #716 설명 갱신 및 원격 CI 통과 확인:**
   - 2·3단계가 모두 반영된 뒤 최종 head SHA에서 원격 CI(`rules-engine`, `compose-smoke`, `design-specs`, `runner-verify`, `pr-traceability`) 통과를 확인하고 PR #716 설명에 실제 검증 결과와 저장소 기준 링크를 기록한다.

## 9차 실제 작업 트리 검증 결과

아래 결과는 분리 복사본이 아닌 **실제 작업 트리(`9d047ea` 기반, `docs/vm_check/2026-10-16/PR_본문.md`가 남아 있는 상태)**에서 직접 실행한 관측값이다. 이 환경에는 `shellcheck`, `docker`, `tsc`, `dart`가 설치돼 있지 않아 Docker 실기동과 TypeScript·Dart 빌드는 로컬에서 실행하지 못했다.

| 명령 | 실제 작업 트리 관측 결과 |
|---|---|
| `python3 -I -m unittest discover -s infra/compose/tests -v` | **FAIL (종료 코드 1)** — 42건 실행: 40건 통과, 1건 건너뜀(`test_shellcheck`: `shellcheck` 미설치), **1건 실패**(`RepositoryHygiene.test_pr_body_drafts_are_absent`, `draft='docs/vm_check/2026-10-16/PR_본문.md'`). `infra/compose/PR_본문.md` 하위 검사와 SHA 예외 제거 뒤의 `test_no_secret_looking_strings_in_shipped_files`는 통과. |
| `git show e51d82a:infra/compose/PR_본문.md`(원문 및 38행 URL 치환본) · `git show 8d4c9d3:docs/vm_check/2026-10-16/PR_본문.md` 추적성 검사 | **PASS (종료 코드 0)** — 모두 `tools/ci/check_pr_body_traceability.py` 통과. `git diff 8d4c9d3 HEAD -- docs/vm_check/2026-10-16/PR_본문.md`는 차이 없음. |
| `tools.daemon.core.gate_evaluator.paths_within_scope` 범위 검사 | 현재 변경 3개 파일 `True`, `docs/vm_check/2026-10-16/PR_본문.md` 추가 시 `False`, 허용 경로에 해당 파일 1건 명시 추가 시 `True`. |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | **PASS (종료 코드 0)** — 21건 통과. |
| `python3 -m unittest discover -s tools/tests -v` (`ONJEON_ONTOLOGY_RUNNER` 지정, 오프라인) | **PASS (종료 코드 0)** — 1,834건 실행, 1,828건 통과, 기존 선택 시험 6건 건너뜀. |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | **PASS (종료 코드 0)** — 81건 통과. |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests -v` | **PASS (종료 코드 0)** — 145건 실행, 143건 통과, 2건 건너뜀(`tsc`·`dart` 미설치). |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | **PASS (종료 코드 0)** — 작업 공간 단위·통합·문서 시험 568건 통과, 기존 재생성 시험 1건 ignored. |
| 별도 Rust 크레이트 및 형식·린트 (`order-tests` 2건, `scenario-api` 4건, 온톨로지 `runner` 4건, `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings`) | **PASS (종료 코드 0)** — 10건 통과, 형식·Clippy 경고 0건. |
| CI 정적·정합성 검사(`workflow_check`, `check_tracked_secrets`, `registry_check`, `vocab_check`, `validation_check` + `--selftest`, `check_pr_body_traceability --selftest`, `blueprint_counts`, `blueprint_status`, `ontology_check`, `spec_check`, `check_deps`, `check_leak`, `check_skeleton`, `check_product_purpose`, `tools/daemon/dry_run.py --require-all --quiet`) | **PASS (종료 코드 0)** — 전 항목 통과. |

## 범위·결정 기록

- 이 브랜치의 누적 변경은 허용 경로 안의 파일 3개(`infra/compose/PR_본문.md` 삭제, `infra/compose/tests/test_compose_static.py`, `tools/evidence/audit8-remove-pr-body-files/README.md`)뿐이다.
- 보호 경로(`docs/PRINCIPLES.md`, `docs/data/`, `docs/design/CONSUMER_FLOW_SPEC.md`, `DECISION_REQUIRED.md`)와 허용 경로 밖 파일(`docs/vm_check/2026-10-16/PR_본문.md`)은 수정하지 않았다.
- 허용 경로 확장과 GitHub PR 설명 수정은 비가역·비용·법무·비밀·운영 결정이 아니며 `DECISION_REQUIRED.md`는 보호 경로이자 허용 경로 밖이므로 작성하지 않았다. 다만 남은 3개 차단 지적 모두 빌더 권한(허용 경로·GitHub 호출 금지) 밖이라 자동 수정 루프로 해소할 수 없으므로 9차 응답은 `STATUS: DECISION_REQUIRED`로 종료해 운영자·감독 프로세스 개입을 요청한다.
