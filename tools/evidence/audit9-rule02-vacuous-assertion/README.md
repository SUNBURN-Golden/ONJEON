# Audit 9 rule-0.2 미확인 금액 사유 검증

`assert_sound`는 원래 전체 입력 객체의 키를 순회하면서 같은 객체에 그 키가 있는지 확인했다. 이제 입력 하나를 숨긴 뒤 금액이 미확인이면 `missing_inputs`에 숨긴 입력 이름만 있어야 통과한다. [엔진 시험](../../../packages/rules-engine/tests/rule_02.rs).

Audit 7에서 추가한 `amount_issues`가 0 분모를 설명한다. `pro_rata`와 `divide_count`의 경계 시험은 다섯 반올림 방식 모두에서 미확인 금액, 빈 `missing_inputs`, `zero_denominator` 코드와 `amount` 경로를 요구한다. 공개·개인 시나리오 계산 시험은 이 사유를 받은 L8 어댑터가 `hold`와 ‘나눌 기준이 0이라 금액을 계산할 수 없어요’를 반환하고, 누락·null 분모는 `input_missing`으로 표시하는지 확인한다. [Audit 7 결정](../../../docs/decisions/audit7-unknown-without-blockers.md) · [시나리오 시험](../../../services/scenario-api/tests/scenario.rs).

## 변이 검증

| 평가 결과에 적용한 변이 | 시험 | 결과 |
|---|---|---|
| `missing_inputs`를 항상 빈 배열로 반환 | `rule_02_operators_are_sound_under_hidden_inputs` | 기존 단언 통과, 수정한 단언은 `[]`와 `["daily"]`의 불일치로 실패 |
| `amount_issues`를 항상 빈 배열로 반환 | `pro_rata_whole_zero_is_unknown_not_error_not_zero` | `[]`와 `ZeroDenominator` 사유의 불일치로 실패 |
| `amount_issues`를 항상 빈 배열로 반환 | `divide_count_zero_count_is_unknown` | `[]`와 `ZeroDenominator` 사유의 불일치로 실패 |

각 변이에서 `cargo test --locked --offline -p onjeon-rules-engine --test rule_02 <시험명> -- --exact`를 실행했다. 변이 검증 후 평가기 원본을 복구했다.

`zero_and_missing_denominators_have_distinct_api_responses`를 `--nocapture`로 실행한 결과, 두 연산의 응답 모두 `display_status=hold`, `missing_inputs=[]`, `amount_issues=[{"code":"zero_denominator","path":"amount.then"}]`와 위 보류 설명을 반환했다.

## 로컬 시험 결과

Rust 1.98.1에서 `cargo test --all --locked --offline`은 574개 통과, 1개 ignored였다. 별도 Cargo 작업공간의 규칙 해시 시험 2개, 시나리오 어댑터 4개, 온톨로지 실행기 4개도 통과했다. `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings`, `tools/blueprint_counts.py`, 설계 묶음 `spec_check.py`, `git diff --check`를 통과했다.

`python3 -m unittest discover -s tools/tests -v`는 1,909개 중 1,903개 통과, 6개 건너뜀으로 끝났다. `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v`는 84개 모두 통과했다.

이 기록은 P08·P16의 엔진과 시나리오 계산 어댑터를 합성 규칙으로 검증한 결과다. 실제 릴리스 상품의 경계일 계산과 실제 소비자 화면은 09의 완료 조건으로 남아 있다. [09_제품목적_대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md).
