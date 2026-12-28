# Audit 9 CI 계약·도구 관문

노드 `audit9-ci-contract-and-tool-gates` · 2026-12-08 · 단일 기준 `docs/BLUEPRINT.md` · 작업 기준 `0ef16b28`

## 1. 지적

Audit 9 finding은 당시 기준(`5e06eb5`)에서 다음 네 가지를 요구했다.

1. PR에서 `vocab_check.py --additive-since`를 실행해 기준판 이후 추가된 값의 삭제·개명을 잡는다. 당시 `ci.yml`은 고정 1.9.0 기준판만 대조해 추가 전용이 집행되지 않았다.
2. 생성 계약 빌드를 `ONJ_REQUIRE_TOOLCHAINS=1`로 실행하고 Node와 Dart를 설치한다. 당시 CI에는 `build_check.sh`·`tsc`·`dart` 실행과 태그 호환 검사가 없어 컴파일되지 않는 TS/Dart가 통과할 수 있었다.
3. `infra/compose/tests`를 CI에서 실행한다.
4. `tools/daemon/runner_verify/tests` 전체를 CI에서 실행한다.

작업 기준(`0ef16b28`)에서는 이전 감리(Audit 7~8) 작업이 네 단계를 이미 추가했다. 남은 문제는 **배선의 닫힌 실패**였다. 단계를 지우거나 `if:`·`continue-on-error:`로 약화하면 이를 잡는 검사가 없었고, Node 요구는 `npm install`에 암묵적이었으며, `SKIPPED`로 끝나는 도구 누락이 CI에서 실패한다는 계약은 실행 증거로 고정되지 않았다.

## 2. 변경

| 위치 | 변경 |
|---|---|
| `tools/ci/check_ci_contract.py` (신규) | `ci.yml`·`runner-verify.yml`의 PR 트리거, Compose 시험, PR 기준 `--additive-since`와 `origin/main` 대체, 잘못된 SHA·누락 기준판의 닫힌 실패, `ONJ_REQUIRE_TOOLCHAINS=1`·TypeScript·Dart·Node/Dart 확인·`build_check.sh`, 전체 실행기 시험, 조건부 실행 금지, 검사기 자기 배선을 검사한다. 7개 규칙과 18개 변이 `--selftest`를 가진다. |
| `.github/workflows/ci.yml` | `rules-engine`의 보안 관문 바로 뒤에 `CI contract and tool gates` 단계를 추가해 `--selftest`와 본 검사를 실행한다. 계약 빌드 단계에서 `node --version`과 `dart --version`을 명시적으로 확인한다. |
| `tools/tests/test_audit9_ci_contract_tool_gates.py` (신규) | 어휘 단계의 실제 셸을 임시 Git 저장소에서 실행해 PR 기준판·`origin/main` 대체·잘못된 SHA·누락 기준판을 확인한다. 통제된 PATH에서 `build_check.sh`를 실행해 도구 누락 시 종료 1(`require=1`)·3(`require=0`), 컴파일 실패 TS·분석 실패 Dart가 각각 실패하는지 확인한다. Compose·실행기 시험의 PR 배선과 검사기 자기 배선을 확인한다. |
| `tools/ci/tests/test_ci_checkers.py` | 새 검사기를 `--selftest` 모음과 격리 모드 CLI 종료 코드 시험에 추가한다. |
| `tools/ci/README.md` | 명령, 검사 목록, CI 배선 설명을 추가한다. |
| `README.md`·`docs/BLUEPRINT.md` | 코드 CI가 이 계약 검사를 실행한다는 사실과 검증 기록 링크를 추가한다. |

새 단계는 러너를 추가로 요구하지 않는다. 검사기는 표준 라이브러리만 쓰고, 실행 회귀 시험은 이미 CI에 있는 Python 도구만 쓴다.

## 3. 검사

전체 출력은 [실행 증거](../../../tools/evidence/audit9-ci-contract-and-tool-gates/README.md)에 있다.

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_ci_contract.py --selftest` | 18개 변이 모두 의도한 규칙으로 검출, 정상 1개 통과 |
| `python3 -I tools/ci/check_ci_contract.py` | 종료 0 |
| `ONJ_REQUIRE_TOOLCHAINS=1 ... bash packages/schemas/codegen/build_check.sh` (TypeScript 5.9.3, Dart 3.13.5) | Rust·TypeScript·Dart 계약·API 빌드와 픽스처·거부 시험 통과, `RESULT: all three languages build`, 종료 0. [build-check.log](../../../tools/evidence/audit9-ci-contract-and-tool-gates/build-check.log) |
| `python3 -m unittest tools.tests.test_audit9_ci_contract_tool_gates -v` | 13개 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 26개 통과 |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 41개 실행, 40개 통과, ShellCheck 미설치로 1개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 103개 통과 |
| `ONJEON_ONTOLOGY_RUNNER=<prebuilt runner> python3 -m unittest discover -s tools/tests -v` | 2,000개 실행, 건너뜀 6개, 실패·오류 0. [full-tools-tests.log](../../../tools/evidence/audit9-ci-contract-and-tool-gates/full-tools-tests.log) |
| `git diff --check` | 종료 0(출력 없음) |

## 4. 해석 제한

- 검사기는 워크플로 **배선**만 본다. GitHub Actions에서 워크플로가 실제로 실행됐다거나 이 작업 트리 밖 러너에서 Node·Dart가 같은 버전으로 동작했다는 증거가 아니다. 실제 실행 로그는 GitHub Actions와 T-CT-03·T-OP-09 증거를 따른다.
- `build_check.sh` 회귀 시험은 도구를 가짜로 세운 통제 환경에서 **실패 방향**을 확인한다. 같은 작업 트리에서 CI와 같은 고정 TypeScript 5.9.3·Dart 3.13.5(아카이브 SHA-256 확인)로 실제 빌드를 실행한 결과는 [build-check.log](../../../tools/evidence/audit9-ci-contract-and-tool-gates/build-check.log)에 있다. CI 러너에서 같은 단계가 실행됐다는 증거는 아니다.
- 어휘 단계 시험은 가짜 `vocab_check.py`로 기준판 전달을 확인한다. 실제 `vocab_check.additive_since`의 삭제·개명 거부는 `tools/tests/test_vocab_check.py`가 확인한다.
- 이 노드는 09 P행, T-OP-08 완료 판정, 제품 화면·실데이터·출시 증거를 바꾸지 않는다.

[결정](../../decisions/audit9-ci-contract-and-tool-gates.md) · [실행 증거](../../../tools/evidence/audit9-ci-contract-and-tool-gates/README.md) · [회귀 시험](../../../tools/tests/test_audit9_ci_contract_tool_gates.py)
