# Audit 9 규칙 엔진 ID 형식과 패키지 버전

두 DSL 판의 두 로더가 디코딩한 `rule_id`·`rule_version`에 `^[A-Za-z0-9._-]+$`, 문자열 `release_id`에 `^rel:[0-9]{8}-[0-9]+$`를 적용한다. 규칙 식별자는 `RuleEvidenceRef`에 넣을 수 있는 토큰이며, 릴리스의 날짜 부분과 순번은 문자열 형식으로 검사한다. [공유 스키마](../../../packages/schemas/json/common.schema.json) · [엔진 로더](../../../packages/rules-engine/src/rule.rs)

두 DSL 판과 세 공개 상태에서 공백·비ASCII 문자·근거 구분자·잘못된 릴리스 접두어와 숫자 그룹을 거부한다. JSON 이스케이프를 해석한 값도 같은 검사를 받는다. 유효한 값은 지급·부지급·미확정 결과 및 재로딩에서 원본과 일치했다. 기존 로더로 되돌린 임시 복사본에서는 새 형식 거부 시험 세 개가 실패했다. [식별자 회귀 시험](../../../packages/rules-engine/tests/identity_evidence.rs)

직렬화된 rule-0.2 계산 결과와 릴리스 매니페스트 픽스처의 `engine_version`은 `0.2.1+snapshot-json-1`이다. 골든 시험은 이 값과 매니페스트의 DSL 판 목록을 함께 대조한다. [스냅샷 골든](../../../packages/rules-engine/tests/snapshot_hash.rs) · [릴리스 픽스처](../../../packages/schemas/codegen/tests/fixtures/ReleaseManifest.fixture.json)

## Cargo 패키지 버전 확인

`0.2.0` 패키지 변경 및 `env!("CARGO_PKG_VERSION")` 골든은 임시 복사본에서 검증했다. 골든은 기존 `0.1.0`에서 실패했다. 매니페스트만 올렸을 때 `cargo metadata --locked --offline --format-version 1`은 루트 잠금 파일 갱신이 필요해 종료 코드 101을 반환했다. 루트·키 순서 시험·시나리오 API·온톨로지 실행기의 잠금 파일에서 `onjeon-rules-engine` 버전을 각각 한 줄씩 올리면 네 작업 공간의 잠금 검사와 식별자·스냅샷 시험 17개가 통과했다.

루트 `Cargo.lock`은 이 작업의 허용 경로 밖이다. 패키지 변경과 패키지 버전 골든의 적용은 해당 파일 변경 승인 대기 중이다.

## 작업 트리 실행 결과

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

`CARGO_TARGET_DIR="$PWD/target/audit9-fix-round1"`에서 `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline --no-fail-fast`를 실행해 Rust 571개가 통과했고 기존 무시 1개가 있었다. 별도로 `cargo test -p onjeon-api-types --lib --locked --offline`에서 보고된 실패 10개를 포함해 17개가 모두 통과했다. 독립 OpenAPI Python 시험 39개와 엔진 식별자·스냅샷 시험 16개도 통과했다. 식별자 시험은 `fixture_only`에도 JSON 이스케이프를 디코딩한 유효한 릴리스 ID가 보존되는지 확인한다.

별도 Cargo 작업 공간의 키 순서·시나리오 API·온톨로지 실행기 시험은 각각 2·4·4개가 통과했다. Python 도구 시험은 1,908개 실행·건너뜀 6개·실패 0개였고 데몬 검증 시험 84개가 통과했다. 포맷·Clippy와 설계도·제품 목적·기관 원장·V1 표본 검사도 통과했다. `0.2.0`을 적용한 임시 복사본에서는 네 잠금 파일을 확인했고 패키지 버전 골든을 포함한 엔진 시험 17개가 통과했다.
