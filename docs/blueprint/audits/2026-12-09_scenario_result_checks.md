# Audit 10 시나리오 결과 교차 필드 검사

대상 노드는 `audit10-scenario-result-checks`다. 감리 지적은 `check_scenario_result`가
"막혔으면 엔진 결과 없음" 한 방향만 검사한다는 것이었다. 엔진 결과 없이
`explain.amounts`와 `display_status=confirmed`를 실은 결과가 통과했고,
`display_status`와 `payout.kind`, `evaluation.release_id`와 결과의 `release_id`를
연결하는 규칙이 없었다. `release_id`가 fixture 전용이라는 문장은 스키마 설명뿐이었고
`evidence_refs`에는 최소 개수가 없었다.

## 추가한 규칙

| 규칙 | 검사 |
|---|---|
| `explain_requires_evaluation` | `explain`은 엔진 결과에만 붙는다 |
| `explain_amount_has_source` | `explain.amounts`의 각 금액은 `scenario:`·`premium:`·`candidate:`·`clause:` 출처 문법을 따른다 |
| `evaluation_release_matches_result` | `evaluation.release_id`가 있으면 결과가 echo한 `release_id`와 같다 |
| `confirmed_requires_determined_payout` | `display_status=confirmed`는 엔진 결과가 있고 payout이 `undetermined`가 아니며 payable이면 금액이 `unknown`이 아닐 것을 요구한다 |
| `not_applicable_requires_not_payable` | 확인된 미적용(`display_status=not_applicable`)은 엔진 결과가 있고 `payout.kind=not_payable`이다 |
| `evidence_refs_required_for_publishable_rule` | 릴리스에 속한(`release_id`가 있거나 candidate·released인) 엔진 결과는 `evidence_refs`가 한 개 이상이다 |

`evidence_refs`는 무조건 `minItems: 1`로 만들지 않았다. 규칙 로더는 fixture_only
규칙에 빈 근거 목록을 허용하고(`packages/rules-engine/src/rule.rs`), 그 결과는
정당한 엔진 출력이기 때문이다. 대신 릴리스에 속한 결과에만 최소 한 개를 요구하고,
`publication_state`를 생략한 이전 엔진 빌드 결과도 `release_id`가 있으면 검사한다.
`release_id=null`은 `publication_state`가 있는 결과에서만 fixture_only로 강제할 수
있다. 필드를 생략한 이전 응답은 두 값을 대조할 수 없어 스키마 설명에 호환 경로로
명시했다.

`display_status` 검사는 확인 가능한 두 상태만 payout에 묶었다. `input_missing`·
`data_missing`·`under_review`·`hold`는 누락 입력, 원문 미확보, 검수 대기, 사용 제한
같은 다른 축에서 파생되므로 payout만으로 결정하지 않는다. 02 §2.5의 "계산 없음"
hold처럼 엔진 호출 없이도 유효한 결과가 있으므로 `blocked_by`가 비었다는 이유만으로
엔진 결과를 요구하지는 않는다. 엔진 결과 없이 결론(`confirmed`·`not_applicable`)이나
설명(`explain`)을 주장할 때만 거부한다.

## 변경 위치

| 위치 | 변경 |
|---|---|
| `packages/schemas/src/checks.rs` | 위 일곱 규칙과 `check_scenario_display_status` 추가, `check_evaluation_result`의 evidence 검사 |
| `packages/schemas/json/scenario_result.schema.json` | 새 불변식과 `display_status` 설명 |
| `packages/schemas/json/evaluation_result.schema.json` | `release_id`·`evidence_refs` 설명, fixture_only/legacy 근거 규칙, 불변식 |
| `packages/schemas/src/tests.rs` | 시나리오 4개 회귀 시험(차단되지 않은 결과·explain·표시 상태·릴리스 일치·evidence) |
| `packages/schemas/README.md` | 교차 필드 검사와 `publication_state`·evidence 검사 설명 갱신 |
| `packages/schemas/codegen/evidence/` | `refresh_evidence.sh`로 색인과 로그 재생성(트리 sha256 `72a311b1…`) |

## 회귀 검증

- 엔진 결과를 빼고 hold로 표시한 결과는 통과한다(계산 없는 hold). 그 상태에서 explain을
  더하면 `explain_requires_evaluation`을 낸다. 출처가 틀린 explain 금액은
  `explain_amount_has_source`로 거부한다.
- `confirmed`는 정상 payable 결과에서 통과하고, `amount_issues`가 있는 unknown 금액,
  `payout.kind=undetermined`, 엔진 결과 없음에서 각각
  `confirmed_requires_determined_payout`으로 거부한다. `not_applicable`은
  payable에서 거부되고 not_payable에서는 통과한다.
- `evaluation.release_id`가 결과 `release_id`와 다르면 거부하고, 같은 값이면
  `publication_state`가 없는 이전 모양에서도 통과한다.
- fixture_only 결과는 빈 `evidence_refs`로 통과한다. candidate와 릴리스가 있는
  legacy 결과는 빈 목록을 거부하고, 근거를 넣으면 통과한다.
- 기존 시나리오 API 시험은 차단 결과(엔진 호출 0건), hold, input_missing, confirmed
  결과 모두에서 새 검사를 통과한다.

## 실행 결과

| 실행 | 결과 | 로그 |
|---|---|---|
| `cargo test -p onjeon-contracts --locked --offline` | 85개 통과 | [cargo-contracts-tests.log](../../../tools/evidence/audit10-scenario-result-checks/cargo-contracts-tests.log) |
| `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api` | 4개 통과 | [scenario-api-tests.log](../../../tools/evidence/audit10-scenario-result-checks/scenario-api-tests.log) |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests` | 174개 통과(2개 건너뜀) | [schema-codegen-tests.log](../../../tools/evidence/audit10-scenario-result-checks/schema-codegen-tests.log) |
| `bash packages/schemas/codegen/gen.sh --check` | 생성물 33개 최신 | [gen-check.log](../../../tools/evidence/audit10-scenario-result-checks/gen-check.log) |
| `bash packages/schemas/codegen/refresh_evidence.sh` | 공유 계약 증거 재생성·게시, 트리 sha256 `72a311b172c602b73e815ce76418b3f2b2819d093ddb93e2ae7a6bb293bd236c` | [EVIDENCE.md](../../../packages/schemas/codegen/evidence/EVIDENCE.md) |

## 한계

이 검사는 한 응답 안에서 관측 가능한 교차 필드 규칙만 다룬다. DB 제약(T-CT-05),
릴리스 빌더(T-KN-07)와 실제 서비스 경계의 검증을 대체하지 않는다. `publication_state`를
생략한 이전 엔진 빌드 응답은 생성 당시 규칙 로더가 release/fixture 조합을 강제했다는
전제로 호환 경로를 통과시키며, 그 전제를 응답만으로 다시 증명하지는 않는다.
