# Audit 9 규칙 엔진 ID 형식과 패키지 버전

두 DSL 판의 두 로더가 디코딩한 `rule_id`·`rule_version`에 `^[A-Za-z0-9._-]+$`, 문자열 `release_id`에 `^rel:[0-9]{8}-[0-9]+$`를 적용한다. 규칙 식별자는 `RuleEvidenceRef`에 넣을 수 있는 토큰이며, 릴리스의 날짜 부분과 순번은 문자열 형식으로 검사한다. [공유 스키마](../../../packages/schemas/json/common.schema.json) · [엔진 로더](../../../packages/rules-engine/src/rule.rs)

두 DSL 판과 세 공개 상태에서 공백·비ASCII 문자·근거 구분자·잘못된 릴리스 접두어와 숫자 그룹을 거부한다. JSON 이스케이프를 해석한 값도 같은 검사를 받는다. 정상 식별자는 지급·부지급·미확정 결과 및 재로딩에서 원본과 일치한다. `fixture_only`의 릴리스 ID는 생략 또는 `null`이어야 하며, 형식이 유효한 문자열도 공개 상태 규칙에 따라 거부한다. 기존 로더로 되돌린 초기 임시 복사본에서는 새 형식 거부 시험 세 개가 실패했다. [식별자 회귀 시험](../../../packages/rules-engine/tests/identity_evidence.rs) · [픽스처 공개 상태 검증](2026-12-06_engine_fixture_publication_state.md)

두 DSL의 직렬화된 계산 결과와 릴리스 매니페스트 픽스처의 `engine_version`은 `0.2.2+snapshot-json-1`이다. 골든 시험은 이 값을 고정하고, 매니페스트의 DSL 판 목록 및 두 계산 결과·두 시나리오 픽스처의 버전 필드를 현재 엔진 출력과 대조한다. [스냅샷 골든](../../../packages/rules-engine/tests/snapshot_hash.rs) · [릴리스 픽스처](../../../packages/schemas/codegen/tests/fixtures/ReleaseManifest.fixture.json)

## Cargo 패키지 버전 확인

수정 라운드 4에서 허용 경로 밖의 루트 `Cargo.lock` 변경을 제거했다. 패키지 매니페스트만 `0.2.0`을 가리킨 상태에서 `cargo metadata --locked --offline --format-version 1`은 루트 잠금 파일의 갱신을 요구하며 종료 코드 101을 반환했다. 매니페스트와 키 순서 시험·시나리오 API·온톨로지 실행기의 잠금 파일을 `0.1.0`으로 맞춘 뒤 같은 명령이 통과했다. [패키지 매니페스트](../../../packages/rules-engine/Cargo.toml)

Cargo 패키지 버전 `0.2.0`은 미적용 상태다. 적용하려면 패키지 매니페스트와 루트·키 순서 시험·시나리오 API·온톨로지 실행기의 잠금 파일에서 `onjeon-rules-engine` 항목을 함께 갱신하고 `env!("CARGO_PKG_VERSION")`이 `0.2.0`인지를 확인하는 골든을 추가해야 한다. 같은 루트 잠금 제약은 Audit 7에서도 확인했다. [Audit 7 잠금 파일 검증](../../../tools/evidence/audit7-engine-version-bump/README.md#수정-라운드-4-빌드-식별과-잠금-파일-경로-제약)

## 초기 작업 트리 실행 결과

| 시험 | 결과 |
|---|---|
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline --no-fail-fast` | 571개 통과, 기존 무시 1개 |
| 키 순서·시나리오 API·온톨로지 실행기 별도 `cargo test --locked --offline` | 각각 2·4·4개 통과 |
| `python3 -m unittest discover -s tools/tests` | 1,908개 실행, 실패 0개, 건너뜀 6개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests` | 84개 통과 |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests` | 158개 실행, 실패 0개, 건너뜀 2개 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 통과 |
| 설계도 수치·제품 목적 추적·설계 묶음·기관 원장·V1 표본 검사 | 통과 |
| 온톨로지 검증 실행 | 제약 15/15, 릴리스·문서 모델 25/25, 금액 표시·비교 10/10 통과 |
| Compose 스모크·클라이언트 빌드 | Compose 정적 시험과 생성 Rust 클라이언트 빌드 통과. Docker Compose·TypeScript 컴파일러·Dart SDK 부재로 실기동 및 해당 클라이언트 빌드 미실행 |

검증 범위는 P08·P14의 로컬 엔진과 릴리스 픽스처다. 각 행의 실제 출시 완료 증거는 [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md#3-디지털-트윈-상품-구성과-실제-개인-계약의-차이-계산과-근거-추적)를 따른다.

## 수정 라운드 1 공유 빌드 캐시 재검증

보고된 `onjeon-api-types` 바이너리는 공유 Cargo 빌드 디렉터리에서 실행됐고, 컴파일 시점의 `CARGO_MANIFEST_DIR`로 다른 작업 트리 `audit9-engine-fixture-only-not-surfaced`를 가리켰다. OpenAPI 픽스처와 `gen.py`는 현재 작업 트리에 있다. 루트 시험 안내에 작업 트리별 `CARGO_TARGET_DIR` 설정을 추가했다. [로컬 시험 안내](../../../README.md#로컬-시험)

`CARGO_TARGET_DIR="$PWD/target/audit9-fix-round1"`에서 `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline --no-fail-fast`를 실행해 Rust 571개가 통과했고 기존 무시 1개가 있었다. 별도로 `cargo test -p onjeon-api-types --lib --locked --offline`에서 보고된 실패 10개를 포함해 17개가 모두 통과했다. 독립 OpenAPI Python 시험 39개와 엔진 식별자·스냅샷 시험 16개도 통과했다.

별도 Cargo 작업 공간의 키 순서·시나리오 API·온톨로지 실행기 시험은 각각 2·4·4개가 통과했다. Python 도구 시험은 1,908개 실행·건너뜀 6개·실패 0개였고 데몬 검증 시험 84개가 통과했다. 포맷·Clippy와 설계도·제품 목적·기관 원장·V1 표본 검사도 통과했다. `0.2.0`을 적용한 임시 복사본에서는 네 잠금 파일을 확인했고 패키지 버전 골든을 포함한 엔진 시험 17개가 통과했다.

## 수정 라운드 2 병합 검증

`main`의 픽스처 공개 상태와 이 노드의 식별자 검사를 함께 검증했다. 형식이 잘못된 릴리스 ID는 형식 오류를, 유효한 릴리스 ID를 지정한 `fixture_only`는 공개 상태 오류를 반환한다. JSON 이스케이프로 구분자를 표현한 경우도 검사했다. `candidate`·`released`의 유효한 ID와 세 상태의 `publication_state`는 직렬화된 평가 결과에 보존된다. 설계도 §11의 엔진 시험 등록 수는 병합 트리에서 다시 생성했다.

병합 트리의 임시 복사본에서 `env!("CARGO_PKG_VERSION")` 골든이 `0.1.0`을 거부하는지 다시 확인했다. 매니페스트와 잠금 파일 네 개를 `0.2.0`으로 맞추니 네 작업 공간의 `cargo metadata --locked --offline`과 식별자·로더·스냅샷 시험 41개가 통과했다.

| 시험 | 결과 |
|---|---|
| `ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline --no-fail-fast` | Rust 574개 통과, 기존 무시 1개. 공유 스키마 Python 시험 158개 통과 |
| 키 순서·시나리오 API·온톨로지 실행기 별도 `cargo test --locked --offline` | 각각 2·4·4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,908개 실행, 6개 건너뜀, 실패 0개. `TMPDIR`에는 작업 트리 `target` 심볼릭 링크를 해석한 절대 경로를 사용했다 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests` | 84개 통과 |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | Rust·TypeScript·Dart 빌드와 픽스처 검사 통과 |
| `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` | 이전 릴리스 태그가 없어 필드 삭제 자체 시험 실행 및 통과 |
| Rust 포맷·Clippy, 설계도·제품 목적·설계 묶음·기관 원장·V1 표본 검사 | 통과 |
| 온톨로지 검증 | 질문 11/11, 제약 15/15, 릴리스·문서 모델 25/25, 금액 표시·비교 10/10 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40개 통과, ShellCheck 시험 1개 건너뜀. Docker Compose 부재로 기동 시험 생략 |

## 수정 라운드 3 패키지 버전 검증

라운드 3에서 `cargo_package_version_golden`이 `0.1.0`에서 실패함을 확인했다. `0.2.0` 매니페스트와 `0.2.0` 잠금 파일을 갖춘 임시 복사본에서 아래 루트 Cargo 명령을 실행했다.

| 시험 | 결과 |
|---|---|
| 네 작업 공간의 `cargo metadata --locked --offline --format-version 1` | 루트는 임시 복사본, 나머지 세 곳은 작업 트리에서 통과 |
| `ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline --no-fail-fast` | 임시 복사본에서 Rust 575개 통과, 기존 무시 1개. 식별자·스냅샷 시험 17개와 공유 스키마 Python 시험 158개 통과 |
| 키 순서·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 작업 트리에서 각각 2·4·4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 작업 트리에서 1,908개 실행, 6개 건너뜀, 실패 0개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests` | 작업 트리에서 84개 통과 |
| `cargo fmt --all -- --check`, 루트 Clippy, 설계도 수치 검사 | 통과. 설계도 Rust 단위·통합 시험 등록 수 283개 |
| 계약 빌드·호환성 | Rust·TypeScript·Dart 빌드와 픽스처 검사 통과. 태그가 없어 호환성 검사에서는 필드 삭제 자체 시험 통과 |
| 설계도 상태·제품 목적·설계 묶음·기관 원장·어휘·V1 표본·온톨로지 검사 | 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40개 통과. ShellCheck와 Docker Compose 부재로 해당 시험 생략 |

## 수정 라운드 4 잠금 파일 복원 후 재검증

저장소 기준판과 대조해 루트 `Cargo.lock` 변경이 없으며 모든 변경 경로가 허용 범위에 있음을 확인했다. 작업 트리 내 임시 워크스페이스에서 엔진 패키지를 `0.2.0`으로 올리고 그 복사본의 잠금 파일을 생성하니 패키지 골든을 포함한 스냅샷 시험 10개가 통과했다. 복사본에서 패키지 판을 `0.1.0`으로 낮추자 패키지 골든이 실패했고, 시나리오 픽스처의 `engine_version`만 `0.1.0`으로 낮추자 직렬화 버전 대조 시험이 실패했다. 이전 로더로 바꾸면 식별자 형식 회귀 시험 3개가 실패했다.

| 시험 | 작업 트리 결과 |
|---|---|
| `ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline --no-fail-fast` | Rust 575개 통과, 기존 무시 1개. 식별자·스냅샷 집중 시험 17개 통과 |
| 키 순서·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 각각 2·4·4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,908개 실행, 6개 건너뜀, 실패 0개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| 공유 스키마 Python 시험과 계약 빌드 | Python 158개 통과. Rust·TypeScript·Dart 빌드와 픽스처 검사 통과. 이전 릴리스 태그가 없어 호환성 검사에서는 필드 삭제 자체 시험 통과 |
| `cargo fmt --all -- --check`, 루트 Clippy, 설계도 수치 검사 | 통과. 설계도 Rust 단위·통합 시험 등록 수 283개 |
| 설계 묶음·기관 원장·어휘·V1 표본 검사와 데몬 모의 전이 | 통과 |
| 온톨로지 검증 | 질문 11/11, 제약 15/15, 릴리스·문서 모델 25/25, 금액 표시·비교 10/10 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 정적 시험 40개 통과, ShellCheck 시험 1개 건너뜀. Docker Compose 부재로 기동 시험 생략 |

## 수정 라운드 5 병합 검증

루트와 엔진 README에 작업 트리별 Cargo 빌드 경로와 디렉터리별 Rust `1.98.1` 고정을 함께 기록했다. 식별자·직렬화 버전 회귀 시험과 `main`의 날짜·문자열·목록 스냅샷 골든을 함께 실행했다. `tools/blueprint_counts.py --write`로 §11을 갱신하고 읽기 전용 검사에서 단위·통합 시험 284개와 doctest 3개를 확인했다. [로컬 시험 안내](../../../README.md#로컬-시험) · [엔진 시험 안내](../../../packages/rules-engine/README.md#테스트) · [BLUEPRINT §11](../../BLUEPRINT.md#11-현재-위치)

`cargo metadata --locked --offline --format-version 1`은 엔진 Cargo 패키지 버전 `0.1.0`을 반환했다. 패키지 버전 상향은 허용 경로 밖의 루트 `Cargo.lock` 갱신이 필요하다. 계산 결과와 픽스처의 `ENGINE_VERSION` 골든은 `0.2.2+snapshot-json-1`이다.

| 시험 | 병합 트리 결과 |
|---|---|
| `ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline --no-fail-fast` | Rust 576개 통과, 기존 무시 1개. 내장 OpenAPI Python 시험 39개와 스키마 Python 시험 158개 통과 |
| 엔진 `identity_evidence`·`snapshot_hash` 집중 실행 | 18개 통과. Python으로 독립 계산한 날짜·문자열·목록의 SHA-256도 골든과 일치 |
| 키 순서·시나리오 API·온톨로지 실행기 `cargo test --locked --offline` | 각각 2·4·4개 통과. 온톨로지 질문·제약·릴리스 및 문서 모델·금액 표시 및 비교 검증 통과 |
| Python `tools/tests`, `tools/daemon/runner_verify/tests` | 도구 시험 1,909개 실행, 기존 건너뜀 6개, 실패 0개. 데몬 실행기 검증 시험 84개 통과 |
| 공유 계약 빌드 및 호환성 검사 | Rust·TypeScript·Dart 빌드와 픽스처 통과. 이전 릴리스 태그가 없어 필드 삭제 자체 시험을 실행했고, 합성 태그 호환 시험 3개도 통과 |
| `cargo fmt --all -- --check`, 루트 Clippy, 설계도 수치·상태, 제품 목적·설계 묶음·기관 원장·어휘·V1 표본, 데몬 모의 전이 | 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | ShellCheck를 포함한 정적 시험 41개 통과. Docker Compose 부재로 기동 시험 생략 |
