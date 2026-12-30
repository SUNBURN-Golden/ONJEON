# Audit 9 CI 계약·도구 관문 검증

노드 `audit9-ci-contract-and-tool-gates` · 2026-12-08 · 작업 기준 `0ef16b28` · 단일 기준 `docs/BLUEPRINT.md`

이 기록은 **CI 배선과 닫힌 실패**를 검증한다. GitHub Actions에서 워크플로가 실제로 실행됐다는 증거, 이 작업 트리 밖 러너의 Node·Dart 버전, 생성 계약·실행기 시험의 통과, 09 P행·T-OP-08 완료 판정을 대신하지 않는다.

## 1. 지적과 현재 상태

| Audit 9 지적(기준 `5e06eb5`) | 작업 기준 `0ef16b28` | 이 노드 |
|---|---|---|
| PR 기준 `vocab_check.py --additive-since`가 없다 | `ci.yml`이 PR base SHA(신규 브랜치는 `origin/main` 공통 조상)로 실행 | 검사기·실제 셸 회귀 시험으로 배선과 실패 방향 고정 |
| `ONJ_REQUIRE_TOOLCHAINS=1` Node·Dart 계약 빌드가 없다 | `ci.yml`이 TypeScript 5.9.3·Dart 3.13.5를 설치하고 `build_check.sh` 실행 | 검사기·`node --version`·`dart --version` 명시, 도구 누락/컴파일 실패 회귀 시험 |
| `infra/compose/tests`가 CI에 없다 | `rules-engine`이 전체 모음을 조건 없이 실행 | 검사기와 배선 시험으로 단계 제거·조건부 실행 거부 |
| `runner_verify` 시험이 CI에 없다 | `runner-verify.yml`이 PR과 `main` 푸시에서 전체 모음 실행 | 검사기와 트리거·조건부 실행 시험 |

## 2. 검사기

[tools/ci/check_ci_contract.py](../../../tools/ci/check_ci_contract.py)는 워크플로 파일만 읽는다. 검사 항목:

| 규칙 | 확인 |
|---|---|
| `CI-TRIGGER-PR` | `ci.yml`·`runner-verify.yml`이 `pull_request`에 트리거 |
| `CI-COMPOSE-TESTS` | `ci.yml`이 `unittest discover -s infra/compose/tests`를 실행 |
| `CI-VOCAB-ADDITIVE` | `vocab_check.py --additive-since`, PR base SHA, `git show` 기준판, SHA 형식 검사, `origin/main` 대체 |
| `CI-TOOLCHAINS` | `ONJ_REQUIRE_TOOLCHAINS=1`, `typescript@`, Dart SDK 다운로드·SHA-256 확인·`unzip`, `node --version`, `dart --version`, `bash packages/schemas/codegen/build_check.sh` 실행 |
| `CI-RUNNER-VERIFY` | `runner-verify.yml`이 `tools/daemon/runner_verify/tests` 전체 실행 |
| `CI-GATE-CONDITIONAL` | 필수 단계·작업에 `if:`, `continue-on-error:`, `needs:` 없음 |
| `CI-CONTRACT-INVOKED` | `ci.yml`이 이 검사기 자체를 실행 |

`--selftest`는 규칙마다 변이 하나를 심고, 정상 워크플로 한 쌍이 아무 발견도 내지 않는지 확인한다.

## 3. 실행 결과

전체 출력은 아래 로그에 있다.

| 실행 | 결과 | 로그 |
|---|---|---|
| `python3 -I tools/ci/check_ci_contract.py --selftest` | 18개 변이 모두 의도한 규칙으로 검출, 정상 1개 통과, 종료 0 | [ci-contract.log](ci-contract.log) |
| `python3 -I tools/ci/check_ci_contract.py` | 종료 0, 모든 필수 단계 배선·닫힌 실패 확인 | [ci-contract.log](ci-contract.log) |
| `ONJ_REQUIRE_TOOLCHAINS=1 PATH=<TS 5.9.3>:/<Dart 3.13.5>/bin:$PATH bash packages/schemas/codegen/build_check.sh` | Rust·TypeScript·Dart 계약과 API 빌드, TS·Dart 픽스처와 거부 시험 통과, `RESULT: all three languages build`, 종료 0 | [build-check.log](build-check.log) |
| `python3 -m unittest tools.tests.test_audit9_ci_contract_tool_gates -v` | 13개 통과 | [targeted-tests.log](targeted-tests.log) |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 26개 통과 | [ci-tests.log](ci-tests.log) |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 41개 실행, 40개 통과, ShellCheck 미설치로 1개 건너뜀 | [compose-tests.log](compose-tests.log) |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 103개 통과 | [runner-verify-tests.log](runner-verify-tests.log) |
| `python3 tools/workflow_check.py ...` 및 워크플로 회귀 시험 | 권한·checkout 자격 증명·액션 SHA 검사 통과, 워크플로 회귀 통과 | [workflow-tests.log](workflow-tests.log) |
| `python3 tools/vocab_check.py`, `tools/blueprint_counts.py`, `tools/blueprint_status.py` | 모두 종료 0 | [doc-checks.log](doc-checks.log) |
| `ONJEON_ONTOLOGY_RUNNER=<prebuilt runner> python3 -m unittest discover -s tools/tests -v` | 2,000개 실행, 건너뜀 6개, 실패·오류 0 | [full-tools-tests.log](full-tools-tests.log) |
| `git diff --check` | 종료 0(출력 없음) | — |

## 4. 회귀 시험이 실제로 실행하는 것

- **어휘 단계:** `ci.yml`의 `Vocabulary (...)` 단계 `run:` 셸을 임시 Git 저장소에서 실행한다. 기준 커밋의 어휘가 `--additive-since` 인자로 전달되는지, `0…0` SHA에서 `refs/remotes/origin/main` 공통 조상을 쓰는지, 잘못된 SHA와 기준 커밋에 없는 어휘에서 셸이 종료 1로 끝나는지 확인한다. 실제 `vocab_check.additive_since`의 삭제·개명 거부는 [기존 어휘 시험](../../tests/test_vocab_check.py)이 확인한다.
- **도구 관문:** 통제된 PATH에서 `build_check.sh`를 실행한다. `ONJ_REQUIRE_TOOLCHAINS=1`에서 TypeScript·Dart가 없으면 종료 1과 `RESULT: incomplete`, `0`이면 종료 3과 `SKIPPED`를 확인한다. 컴파일하지 않는 `tsc`는 `TypeScript: FAILED`, 분석하지 않는 `dart`는 `Dart: FAILED`로 끝나 `RESULT: all three languages build`에 도달하지 못한다.
- **배선:** Compose 시험과 실행기 시험 단계가 조건 없이 `pull_request` 트리거 워크플로에 있고, 계약 빌드 단계가 `ONJ_REQUIRE_TOOLCHAINS=1`·TypeScript·Dart SDK·`node --version`·`dart --version`을 포함하는지 확인한다.

## 5. 해석 제한

- 검사기는 배선만 본다. GitHub Actions 실행 여부·결과를 대신하지 않는다. 이 작업 트리에서 CI와 같은 고정 버전(TypeScript 5.9.3, Dart 3.13.5, 아카이브 SHA-256 확인)을 내려받아 `build_check.sh`를 실제로 실행한 결과는 [build-check.log](build-check.log)에 있다. 이는 CI 러너에서 같은 단계가 실행됐다는 증거는 아니다.
- 실행 회귀 시험은 가짜 `cargo`/`tsc`/`dart`와 실제 셸을 쓴다. 실제 생성물의 타입 오류·Dart 분석 오류는 CI 계약 빌드가 잡는다.
- 다른 검사를 동시에 돌린 부하 상황에서 `runner_verify`의 R9(heartbeat grace) 시험이 한 번 `FAIL`했다. 실패한 두 시험을 단독으로 재실행하고 전체 103개를 다시 실행했을 때는 모두 통과했다([runner-verify-tests.log](runner-verify-tests.log)). 이 노드는 데몬 코드를 바꾸지 않았다.
- 이 기록은 09 P행, T-OP-08 완료 판정, 실제 공시 데이터·화면·릴리스 완료 증거를 만들지 않는다.

[감리 기록](../../../docs/blueprint/audits/2026-12-08_ci_contract_and_tool_gates.md) · [결정](../../../docs/decisions/audit9-ci-contract-and-tool-gates.md) · [회귀 시험](../../tests/test_audit9_ci_contract_tool_gates.py)
