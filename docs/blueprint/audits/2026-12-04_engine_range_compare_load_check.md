# Audit 4 범위 금액 비교의 로드 단계 거부

대상 노드는 `audit4-engine-range-compare-load-check`다. 미지정 반올림으로 201원의 절반을 구하면 100~101원 범위가 된다. 이 식을 정확한 금액으로 분류하면 100원과의 비교가 로드된 뒤 평가에서 타입 오류가 난다. 기준판은 이미 범위 가능성을 `MoneyRange`로 추적하고, 양쪽 피연산자 중 하나라도 범위 가능 금액이면 비교 연산 6종을 로드에서 거부한다. 이 검사는 `rule-0.1`과 `rule-0.2`에 적용된다. [공통 로더](../../../packages/rules-engine/src/rule.rs) · [Audit 2 수정](2026-10-26_engine_range_compare_static.md) · [Audit 3 재검증](2026-10-28_engine_moneyrange_compare_load_check.md).

`audit_p201_is_rejected_before_input_dependent_failure`에 자격이 참인 `candidate`·`released` 형식의 합성 규칙을 추가했다. 금액 분기의 `eq`가 범위 가능 금액을 받으면 두 DSL 버전의 두 공개 로드 진입점에서 `amount.if.eq`의 `money_range` 오류를 확인한다. 같은 식에 `floor`를 지정하면 201원 입력에서 분기 조건이 참으로 평가되어 지급액 1원이 나온다. 금액 출력만 사용하는 경우에는 200원 입력에서 정확히 100원, 201원 입력에서 100~101원 범위를 확인한다. [회귀 시험](../../../packages/rules-engine/tests/range_comparisons.rs).

## 로컬 검증

| 실행 | 결과 |
|---|---|
| `cargo test -p onjeon-rules-engine --locked --offline --test range_comparisons --test static_types` | 범위 비교 10개·정적 타입 10개 통과 |
| `python3 -I tools/evidence/audit3-engine-moneyrange-compare-load-check/negative_control.py` | 정상 사본은 10개 통과. 범위 추론을 제거한 사본에서는 합성 `candidate` 규칙이 `amount.if.eq`를 포함해 로드됐고, 보강한 시험을 포함해 7개가 실패했다. 정확한 금액의 임계값 비교 시험은 통과했다. [음성 대조 스크립트](../../../tools/evidence/audit3-engine-moneyrange-compare-load-check/negative_control.py) |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | Rust 시험 570개 통과·실패 0개·무시 1개. 내장 Python 시험은 39개와 158개(건너뜀 2개) 실행 성공 |
| 순서 보존 해시·시나리오 API·온톨로지 실행기의 별도 Cargo 시험 | 각각 2개·4개·4개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,906개 실행·건너뜀 6개. 임시 파일 경로가 시험이 간주하는 저장소 내부에 있어 온톨로지 임시 파일 시험 3개가 실패했다. 관련 파일을 작업 트리 내 별도 시험 사본으로 복사하고 사본 밖의 작업 트리 내 임시 경로를 사용해 해당 모듈 6개를 모두 통과했다. |
| `tools/daemon/runner_verify/tests` 및 `infra/compose/tests`의 Python 시험 | 데몬 실행기 검증 84개 통과. Compose 정적 검사 41개 실행·건너뜀 1개 |
| `cargo fmt --all -- --check` 및 `cargo clippy --all-targets --locked --offline -- -D warnings` | 모두 통과 |
| `blueprint_counts.py`, `check_product_purpose.py`, `spec_check.py` | 현황 수치 일치. P01~P20 작업·증거 소유·시험 ID 연결 일치. 기계 검사 47/47·존재 검사 72/72 통과 |

이 기록은 BLUEPRINT I5와 P08·P14의 합성 엔진 회귀 증거다. 범위 비교의 출시 조건은 DEC-O12 S6에 정의되어 있다. P08의 실제 릴리스 상품 계산과 P14의 화면 숫자에서 약관 원문 좌표까지의 추적은 대응표의 완료 증거를 따른다. [DEC-O12](../../decisions/DEC-O12.md) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
