# Audit 8 — 코드 CI 실행 범위

노드 `audit8-ci-missing-jobs` · 기준 커밋 `468dea4` · 로컬 실행일 2026-11-30 KST.

기준 커밋에는 Compose 스모크, 기관 원장 검사, 세 언어의 계약 빌드·태그 호환 검사와 Rust 버전 지정이 이미 있었다. rule-0.2 효과 시험의 건너뜀을 CI가 허용했고, 실행기 전체 모음은 지정된 경로가 변경될 때 실행됐다.

- `compose-smoke`는 ShellCheck를 먼저 확인하고 `smoke.sh`의 정적·실기동 단계를 모두 실행한다. 두 건너뜀 설정은 CI에서 0이다.
- `rules-engine`은 기관 원장 정규화 회귀와 읽기 전용 원장 검사, 생성 계약 빌드, 세 언어의 태그 호환을 실행한다. 전체 Cargo 시험에는 `ONJ_REQUIRE_RULE_02=1`을 적용한다.
- Rust를 사용하는 두 작업은 첫 Cargo 명령 전에 `1.98.1`을 설치한다. 작업 공간의 Cargo 빌드·린트·시험과 생성 계약의 기본·skeleton 빌드는 `--locked`를 사용한다.
- 별도 `runner-verify` 작업은 코드 CI와 같은 모든 PR과 `main`·`claude/**` 푸시에서 전체 시험과 정적 검사를 실행한다.

[코드 CI](../../../.github/workflows/ci.yml) · [실행기 CI](../../../.github/workflows/runner-verify.yml) · [코드 CI 회귀](../../../tools/tests/test_ci_workflow.py) · [실행기 CI 회귀](../../../tools/tests/test_runner_verify_workflow.py).

## 로컬 검증

| CI 명령 | 관측 결과 |
|---|---|
| `ONJEON_SMOKE_SKIP_STATIC=0 ONJEON_SMOKE_STATIC_ONLY=0 bash infra/compose/smoke.sh` | ShellCheck 0.10.0 포함 정적 시험 39개 통과. 격리된 Linux Docker 26.1.5 및 Compose 2.26.1에서 기존 공개 포트·볼륨 보존, 공개·개인 DB와 S3 권한 및 양방향 네트워크 격리, 종료 후 시험 자원 제거 확인. `LIVE: PASSED`, 종료 0. |
| `python3 -I tools/registry_check.py` | ID·ADR-0018 범위·어휘·접근 기록·감독당국 대조 통과. 원장 정규화 회귀 26개, 원장 정합성 회귀 27개 통과. |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | Rust 1.98.1, TypeScript 5.9.3, Dart 3.13.5. 생성물 31개 일치, API를 포함한 세 언어의 빌드·타입 검사·픽스처 검증 통과. |
| `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` | 이 체크아웃에서 앞선 `contracts-*` 태그가 없어 필드 삭제 자체 시험을 실행했다. 구조 비교와 Rust 탐침이 삭제를 검출했다. 합성 태그 시험 2개에서 세 언어 호환 경로 및 TypeScript·Dart의 태그 변경 거부를 별도로 확인했다. |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | 효과 왕복 시험을 실행했다. 작업 공간 Rust 시험·문서 시험 566개 통과, 픽스처 재생성 시험 1개 ignored. |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 실제 어댑터 회귀와 `test_all_static_checks_pass` 포함 81개 통과. |
| `python3 -m unittest discover -s tools/tests -v` | 1,834개 실행, 1,828개 통과, 기존 선택 시험 6개 건너뜀. 워크플로 집중 시험 61개와 CI 검사기 시험 21개도 통과. |
| 추가 프로젝트 검사 | 순서 보존 Cargo 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과. Rust 형식·Clippy, 출처 검증 자료와 변이 40개, 온톨로지 검사, 설계 묶음 검사, 데몬 필수 dry run, 워크플로 권한·액션 SHA·추적 파일 검사, BLUEPRINT 수치, 09 작업·시험 ID 대응 통과. |

임시 복사본에서 workflow의 건너뜀 플래그 변경, 원장·태그 검사 누락, rule-0.2 선택화, Rust 버전 고정·잠금 누락, 실행기의 경로 필터·전체 명령 제거 등 11가지 변이를 모두 회귀 시험이 거부했다. 계약 빌드는 잠금 파일을 제거한 복사본에서 Rust 빌드가 실패하고 종료 코드 1을 반환했다. rule-0.2 시험용 규칙의 스키마 버전을 지원되지 않는 값으로 바꾼 복사본에서는 플래그 없이 `VACUOUS`와 종료 0, `ONJ_REQUIRE_RULE_02=1`에서 종료 101을 확인했다.

여기 기록된 실행 결과는 로컬 환경에서 얻었다. 09의 T-OP-08 축 5 개발 도구 검증에 해당하며, 첫 출시 완료는 09의 실제 제품 증거를 따른다. [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).

## 재검토 1차 수정

태그 비교와 첫 릴리스 자체 시험은 탐침 크레이트 이름·버전에 맞는 `Cargo.lock`을 만든다. 작업 공간 잠금 파일의 serde·serde_json 및 전이 의존성 버전·체크섬을 그대로 사용하며 두 경로 모두 `cargo run --quiet --locked`로 실행한다. CI는 세 언어 합성 태그 시험과 함께 두 경로의 잠금 회귀를 실행한다. [탐침 생성기](../../../packages/schemas/codegen/compat.py) · [호환 검사](../../../packages/schemas/codegen/check_compat.sh) · [회귀 시험](../../../packages/schemas/codegen/tests/test_compat.py).

회귀 시험은 작업 공간 잠금 파일의 serde_json 항목에서 itoa 의존성 참조를 제거한다. 수정 전 두 경로는 종료 코드 0을 반환했다. 수정 후 두 경로에서 Cargo가 `--locked`로 탐침 잠금 파일 갱신을 거부하고 호환 검사 스크립트가 준비 오류인 2를 반환했다.

| 로컬 재실행 | 관측 결과 |
|---|---|
| `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` 및 CI의 `test_compat.py` 선택 실행 | 앞선 계약 태그가 없어 필드 삭제 자체 시험을 실행해 통과했다. 세 언어 합성 태그 시험 2개와 잠금 회귀 1개(두 경로)도 통과했다. |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` 및 코드 생성 Python 전체 시험 | Rust 1.98.1, TypeScript 5.9.3, Dart 3.13.5 빌드·픽스처 시험과 Python 시험 145개 통과. |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | rule-0.2 효과 왕복을 실행했다. Rust 시험·문서 시험 566개 통과, 기존 재생성 시험 1개 ignored. |
| Compose, 기관 원장 및 실행기 | Compose 정적 시험 41개와 격리된 Docker 실기동 `LIVE: PASSED`. 원장 정규화 26개와 원장 검사 통과. 실행기 검증 81개 통과. |
| `python3 -m unittest discover -s tools/tests -v` | 1,834개 실행, 1,828개 통과, 기존 선택 시험 6개 건너뜀. 첫 실행에서 작업 트리 안으로 지정했던 `TMPDIR`를 해제해 저장소 밖 임시 파일을 요구하는 온톨로지 시험을 포함해 재실행했다. |
| 추가 CI 검사 | Rust 형식·Clippy, 별도 순서 보존·시나리오 API·온톨로지 실행기 시험, 워크플로 검사, 추적 파일 검사, 어휘·출처 검증·BLUEPRINT 수치, 설계 묶음 검사, 데몬 필수 dry run 통과. |
