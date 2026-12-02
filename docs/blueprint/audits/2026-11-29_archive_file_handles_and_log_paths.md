# Audit 8 표본 CSV 파일 수명과 로그 경로

`audit8-unclosed-files-and-log-paths` · 2026-11-29 (8차 병합·검증 갱신: 2026-12-03) · BLUEPRINT §4 L1 · 09 P02·P03

## 8차 수정 상태 — `main` 병합 충돌 해소 완료, 원본 VM 로그 치환은 허용 경로 제약으로 미완료

이 노드는 **허용 경로 제약 때문에 차단 지적 항목인 원본 VM 로그 치환을 작업 트리 안에서 완결할 수 없다.** 원본 `docs/vm_check/2026-10-16/unittest_tools_tests.log`에는 `/workspace/onjeon-run/wt/T-OP-09/` 8곳과 `/tmp/tmp*/` 2곳이 그대로 남아 있으며, 허용 경로 안에서 재사용 가능한 경로 치환·검사 도구와 회귀 시험, 가린 참조 사본 및 감독 프로세스·운영자 인계 절차를 갖췄다.

| 항목 | 현재 상태 | 근거 / 차단 사유 |
|---|---|---|
| 표본 CSV 파일 수명(`archive-samples`, `fetch`, `verify_sources.rows()`) | **범위 내 완료** | 세 진입점 모두 [`source_archive.read_sample_csv()`](../../../tools/source_archive.py)의 `with path.open(encoding="utf-8", newline="")` 안에서 헤더 검사와 행 읽기를 마친다. [보관 명령 회귀](../../../tools/tests/test_source_archive_commands.py)와 [검증기 회귀](../../../tools/tests/test_verify_sources.py)가 정상 반환과 `sha256` 헤더 오류 모두에서 호출 직후(GC 이전) 파일 닫힘을 확인한다. |
| 데몬 M8 절대 경로 거부 보고서 | **범위 내 완료** | [`scenarios_flow.py`](../../../tools/daemon/scenarios_flow.py)의 M8 사례가 합성 경로 `/mock-checkout/tools/mock/basic/ok.py`로 R-01 거부를 유지한다. [모의 보고서](../../../tools/daemon/reports/dry_run.log)와 [단위 시험 로그](../../../tools/daemon/reports/unittest.log)에 호스트 작업 경로가 없다. |
| 로그 경로 치환·검사 도구와 참조 사본 | **범위 내 완료** | [`tools/scrub_log_paths.py`](../../../tools/scrub_log_paths.py)와 [회귀 시험](../../../tools/tests/test_scrub_log_paths.py)을 추가했다. 원본 VM 로그에 도구를 적용한 결과가 [경로를 가린 참조 사본](../../../tools/evidence/audit8-unclosed-files-and-log-paths/unittest_tools_tests.redacted.log)(43행, 시험 305건·건너뛰기 6건 보존)과 바이트 단위로 일치함을 확인했다. |
| 원본 VM 로그 치환(`docs/vm_check/2026-10-16/unittest_tools_tests.log`) | **차단(미완료)** | [`docs/vm_check/2026-10-16/unittest_tools_tests.log`](../../vm_check/2026-10-16/unittest_tools_tests.log)는 이 노드의 허용 경로(`docs/BLUEPRINT.md`, `docs/blueprint/**`, `docs/decisions/**`, `packages/schemas/**`, `packages/rules-engine/**`, `.github/workflows/**`, `tools/**`, `services/**`, `apps/**`, `data/**`, `infra/**`, `README.md`) 밖이므로 수정할 수 없다. 현재 `scrub_log_paths.py --check`는 15·19·27·31·35행의 누출 10건(작업 트리 경로 8건 + 임시 경로 2건)을 보고하고 종료 코드 1을 반환한다. |

## 감독 프로세스·운영자 인계 절차

허용 경로에 `docs/vm_check/2026-10-16/unittest_tools_tests.log`를 추가한 후속 실행 또는 권한 있는 운영자의 체크아웃에서 저장소 내 도구만으로 원본 로그를 치환하고 검증할 수 있다.

1. 원본 VM 로그를 제자리 치환한다:
   ```sh
   python3 -I tools/scrub_log_paths.py --in-place docs/vm_check/2026-10-16/unittest_tools_tests.log
   ```
2. 호스트·임시 경로 잔존 여부와 참조 사본과의 바이트 일치를 확인한다:
   ```sh
   python3 -I tools/scrub_log_paths.py --check \
     docs/vm_check/2026-10-16/unittest_tools_tests.log \
     tools/daemon/reports/dry_run.log \
     tools/daemon/reports/unittest.log
   diff -u docs/vm_check/2026-10-16/unittest_tools_tests.log \
     tools/evidence/audit8-unclosed-files-and-log-paths/unittest_tools_tests.redacted.log
   ```
3. 원본 치환이 반영되면 `test_scrub_log_paths.py`의 멱등 검사는 그대로 통과한다. 원하면 중복 참조 사본(`tools/evidence/audit8-unclosed-files-and-log-paths/unittest_tools_tests.redacted.log`)을 제거하고 `test_scrub_log_paths.py`가 `docs/vm_check/2026-10-16/unittest_tools_tests.log`에 `--check`를 직접 단언하도록 전환한 뒤 이 문서의 차단 상태를 해소로 갱신한다.

## 범위·결정 기록

- 보호 경로(`docs/PRINCIPLES.md`, `docs/data/`, `docs/design/CONSUMER_FLOW_SPEC.md`, `DECISION_REQUIRED.md`)와 허용 경로 밖 파일(`docs/vm_check/2026-10-16/unittest_tools_tests.log`)은 수정하지 않았다.
- 노드 허용 경로에 과거 VM 로그 경로를 추가하거나 운영자가 치환을 적용하는 일은 되돌릴 수 있는 저장소·운영 절차이며 비가역·비용·법무·비밀·운영 결정이 아니므로 `DECISION_REQUIRED.md`는 작성하지 않았다.

## 검증 (8차 `main` 병합 작업 트리)

`origin/main`(`2786776a020930b28851b841f773357760fac0ce`)과의 병합 충돌이 발생한 `tools/daemon/reports/dry_run.log`와 `tools/daemon/reports/unittest.log`를 병합된 데몬 소스(M8 합성 경로 `/mock-checkout/` + `main`의 `fenced_write` 바인딩 변경 보존, 소스 해시 `sha256:e8fdb437e816278d4cd726b2c6b6e5b8dc02d09e9040f993f6ab8a5dcea22412`)로 재생성하고, 두 부모 커밋 머리말(`parent commit` + `merge input main commit`)을 기록했다.

```sh
python3 -W error::ResourceWarning -m unittest \
  tools.tests.test_scrub_log_paths \
  tools.tests.test_verify_sources \
  tools.tests.test_source_archive_commands \
  tools.tests.test_source_archive.ConfinedPath \
  tools.tests.test_daemon_dry_run.Cli.test_absolute_path_rejection_uses_a_synthetic_path_in_reports \
  tools.tests.test_daemon_dry_run.Cli.test_evidence_logs_name_the_parent_commit_and_source_hash -v
```

- 집중 회귀 82건 중 79건 통과, 로컬 보관본과 `pdftotext`가 필요한 기존 3건 건너뜀(`-W error::ResourceWarning` 기준 경고·오류 0건).
- 데몬 모의 보고서(`dry_run.log`: 검사 695건·실패 0건·필수 시험 ID 33/33)와 단위 시험 로그(`unittest.log`: 321건 통과, `-W error::ResourceWarning`)를 재생성했다.
- `python3 -I -W error::ResourceWarning tools/scrub_log_paths.py --check tools/daemon/reports/dry_run.log tools/daemon/reports/unittest.log tools/evidence/audit8-unclosed-files-and-log-paths/unittest_tools_tests.redacted.log`는 종료 코드 0(`ok 3 file(s) clean`)을 반환했다.
- `python3 -I -W error::ResourceWarning tools/scrub_log_paths.py --check docs/vm_check/2026-10-16/unittest_tools_tests.log`는 종료 코드 1과 누출 10건(작업 트리 경로 8건, 임시 경로 2건)을 보고했다.
- 전체 `tools/tests`는 `PYTHONWARNINGS=always::ResourceWarning`과 사전 빌드한 온톨로지 실행기(`ONJEON_ONTOLOGY_RUNNER`)로 1,902건 중 1,896건 통과, 기존 선택 시험 6건 건너뜀, 출력 내 `ResourceWarning` 0건이었다.
- `tools/daemon/runner_verify/tests` 84건, `tools/ci/tests` 21건, `infra/compose/tests` 41건(선택 1건 건너뜀), `packages/schemas/codegen/tests` 158건(선택 2건 건너뜀)이 통과했다.
- Rust 작업 공간 568건(재생성 시험 1건 ignored), `order-tests` 2건, `scenario-api` 4건, 온톨로지 실행기 4건, `cargo fmt --all -- --check`, `cargo clippy --locked --all-targets -- -D warnings`가 모두 통과했다.
- `blueprint_counts.py`, `check_tracked_secrets.py`, `workflow_check.py`, `registry_check.py`, `vocab_check.py`, `validation_check.py`(+ `--selftest`), `ontology_check.py`, `spec_check.py`, `tools/release_readiness/progress.py`, 데몬 `static_checks.py` 및 `dry_run.py --scenario all --require-all --quiet`가 모두 통과했다.

실제 공시 문서 확보율과 R2 관측 목록 대조는 09의 P02·P03 완료 증거를 따른다. [09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)
