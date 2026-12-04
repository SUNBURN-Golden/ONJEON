# Audit 4 입력 스냅샷 해시와 문자열 trace

대상 노드는 `audit4-engine-input-hash-canonical`이다. 기준판의 `input_snapshot_hash`는 Audit 2에서 적용한 정규 UTF-8 JSON의 SHA-256이다. 선언된 입력마다 타입을 기록하고, 객체 키를 재귀 정렬하며, 리스트 순서와 Unicode 코드 포인트를 보존한다. `Value::Display`에 남은 Rust `Debug` 문자열은 직렬화된 평가 trace에 포함됐다. [입력 해시 계약](2026-10-26_engine_snapshot_hash_encoding.md) · [평가 구현](../../../packages/rules-engine/src/eval.rs).

문자열 값과 목록 분류명을 compact JSON 문자열로 표현한다. 따옴표, 역슬래시와 U+0000–U+001F는 JSON 규칙으로 이스케이프하고 그 밖의 문자는 UTF-8로 기록한다. 문자열 trace 바이트 변경을 `0.2.1+snapshot-json-1`로 식별한다. `snapshot-json-1`의 기존 SHA-256 고정값과 새 골든을 모두 대조했다. [문자열 인코딩](../../../packages/rules-engine/src/value.rs) · [엔진 빌드 식별자](../../../packages/rules-engine/src/lib.rs).

새 골든은 한글, 따옴표, 역슬래시, ASCII 제어 문자, U+007F·U+0085, 결합 문자, ZWJ, 줄 구분 문자, 이모지를 다룬다. 두 DSL 판에서 문자열 입력과 규칙 리터럴의 trace 및 입력 해시를 대조한다. `rule-0.2`의 해시에는 같은 문자열을 분류명으로 쓰는 목록도 포함된다. 두 SHA-256 고정값은 Python `json`의 키 정렬·compact UTF-8 출력과 `hashlib`로 계산했다. [골든 픽스처](../../../packages/rules-engine/tests/fixtures/snapshot-json-1.strings.golden.json) · [평가 시험](../../../packages/rules-engine/tests/snapshot_hash.rs).

## 로컬 검증

| 실행 | 결과 |
|---|---|
| `cargo test -p onjeon-rules-engine --locked --offline --lib --test snapshot_hash --test golden` | Rust 1.98.1에서 33개 통과. 목록 분류명의 JSON 표시와 기존 합성·실제 조항 골든 포함 |
| 임시 복사본에서 기존 `Value::Display` 복원 | 새 골든의 `rule-0.1` trace 대조가 실패 |
| 임시 복사본에서 문자열 스냅샷 값에 `Debug` 형식을 적용 | 새 골든의 `rule-0.1` SHA-256 대조가 실패 |
| `ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline` | Rust 570개 통과, 기존 무시 1개. 내장 Python 시험 39개와 코드 생성 시험 158개 통과 |
| 순서 보존 워크스페이스·시나리오 API·온톨로지 실행기 Cargo 시험 | 각각 2개·4개·4개 통과 |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | Rust·TypeScript·Dart 계약과 API 빌드 및 픽스처 검사 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 스키마 증거 재생성에서 1,906개 실행, 실패 0개, 기존 건너뜀 6개. 첫 실행에서는 작업 트리 `target/`의 심볼릭 링크와 저장소 밖 임시 경로를 검사하는 시험에서 실패해, 격리된 `/tmp`에서 다시 실행 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings`, `blueprint_counts.py`, `check_product_purpose.py`, `spec_check.py` | 모두 통과 |

변경된 공유 픽스처에 대한 세 언어 빌드와 호환 검사 로그를 재생성했다. [공유 계약 검증 증거](../../../packages/schemas/codegen/evidence/EVIDENCE.md).

이 검증은 I18의 엔진 회귀 증거다. P08의 실제 릴리스 상품 트윈 경계일 계산과 P14의 화면 숫자에서 약관 원문 좌표까지의 추적은 09 대응표의 완료 증거로 확인한다. [I18](../../BLUEPRINT.md#8-설계-불변식) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
