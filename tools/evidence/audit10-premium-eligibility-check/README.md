# audit10-premium-eligibility-check evidence

기록일: 2026-12-09. 노드: `audit10-premium-eligibility-check`.

통합 시 두 Cargo 로그의 실행 파일 경로에서 수집기별 절대 경로 접두사만 `<CARGO_TARGET_DIR>`로 치환하고 파일 끝의 빈 줄을 정리했다. 실행 결과와 검사 수는 원래 수집 당시의 값이다.

## 감리 지적과 현재 상태

감리(대상 `main` `6855ad3`)는 `checks.rs:74-92`가 `value_state`·`payment_cycle`·`comparison_basis_id`를
보지 않아 `conflicting` 금액이나 납입주기가 없는 관측이 `comparison_eligible`이 될 수 있다고 지적했다
(I8, `PREMIUM_DATA_CONTRACT.md` §비교·계산 규칙 3).

그 사이 Audit 8의 두 커밋이 같은 검사기에 들어와 지적의 일부를 먼저 닫았다.

- `5876672c6` (`audit8-premium-unknown-as-zero`): `value_state`가 observed/derived가 아니면
  `raw_amount`를 금지하고, 비교 자격에 `!amount_known || raw_amount.is_none()` 위반을 추가했다.
- `2bdc2b9c` (`audit8-premium-subject-and-period`): 비교 자격에 `payment_cycle`과
  `comparison_basis_id`의 존재(공백 아님) 검사를 추가했다.

따라서 현재 트리의 Rust 검사기는 이미 `conflicting`·cycle-less·basis-less 관측을 거부한다. 다만
`value_state` 게이트가 `amount_known`을 통해서만 간접적으로 표현되어 규칙 이름과 시험에 드러나지
않았고, 같은 불변식을 부여하는 **공개 DB 제약**에는 구멍이 남아 있었다.

- **공개 DB `chk_premium_raw_vs_eligible`**은 조건·구성·기준일·accepted만 보았다. DB는 이
  저장소에서 "서비스가 우회하지 못하는 마지막 방어선"이므로, 같은 행이 저장 단계에서 통과했다.

온톨로지 K13(`packages/ontology/src/check.rs`)도 같은 구멍을 갖지만 `packages/ontology/**`는 이
노드의 allowed paths 밖이므로 손대지 않았다. 후속 과제로 남긴다.

## 수정

| 위치 | 변경 |
|---|---|
| `packages/schemas/src/checks.rs` | `comparison_eligible`일 때 `value_state ∈ {observed, derived}`를 명시적으로 요구하고 위반 메시지에 `value_state`를 적는다. 기존 `payment_cycle`·`comparison_basis_id` 존재 검사는 유지하고 메시지에 납입주기·비교 기준을 명시한다 |
| `packages/schemas/src/tests.rs` | `conflicting` 관측, `payment_cycle=None/""/"  "`, `comparison_basis_id=None/""/"\t "`가 자격을 얻지 못함을 시험한다. `comparison_eligible=false`로 내리면 위반이 사라짐도 확인한다 |
| `infra/db/public/06_premium_eligibility_state.sql` | `chk_premium_raw_vs_eligible`을 `value_state ∈ (observed, derived)`·`payment_cycle IS NOT NULL`·`comparison_basis_id IS NOT NULL`까지 좁힌다. 기존 자격 행이 있으면 업그레이드가 이유와 함께 거부한다 |
| `infra/db/public/{apply.sh,test.sh}` | 새 마이그레이션 적용과 02→03→04→05 업그레이드·거부·변이 시험 |
| `packages/schemas/README.md`, `infra/db/README.md`, `docs/BLUEPRINT.md` | 비교 자격의 세 요구와 DB 마이그레이션·시험 수를 실제 동작에 맞춘다 |

## 시험 결과

| 실행 | 결과 | 로그 |
|---|---|---|
| `cargo test -p onjeon-contracts --locked --offline` | 82개 통과·0 실패 (Python 계약 suite 174개 통과 포함) | [contracts-tests.log](contracts-tests.log) |
| `ONJEON_PG_BIN=…/postgresql/17/bin bash infra/db/public/test.sh` | 199개 점검 통과·0 실패(PostgreSQL 17.12 임시 클러스터) | [db-tests.log](db-tests.log) |
| `cargo test --all --locked --offline` | 전체 통과(71개 `test result: ok`) | [workspace-tests.log](workspace-tests.log) |
| `python3 -I tools/blueprint_counts.py`, `tools/decision_status.py`, `tools/vocab_check.py`, `tools/check_tracked_secrets.py` | 모두 종료 0 | (실행 로그는 작업 트리 밖 `/tmp`에 남았고 결과만 이 기록에 적는다) |

`packages/schemas` 트리 SHA-256은
`de168cde79d31633b6c52b561ab48fe1a5ce84d667b2282fd6ac95133e0632be`이며
`packages/schemas/codegen/evidence/EVIDENCE.md`의 값과 일치한다. 시험 로그는 이 변경을 모두 반영한
작업 트리에서 다시 생성했다.

## 동작 증거

- Rust: `premium_comparison_eligibility_needs_a_known_state_a_cycle_and_a_basis`가
  `conflicting`·빈/누락 주기·빈/누락 비교 기준을 각각 거부하고, 자격을 내리면 위반이 사라짐을 고정한다.
- DB: 05 이전 스키마가 cycle 없는 자격 행을 받아들이는 것을 먼저 보이고, 05 적용이 그 행을
  `lack value_state=observed|derived, payment_cycle or comparison_basis_id`로 거부한다. 새 설치에서는
  cycle 없는 자격 행과 basis 없는 자격 행이 `chk_premium_raw_vs_eligible`로 거부되고, 자격이 아닌
  같은 행은 `missing_dimensions`에 차원을 적어 보존된다. 제약을 푼 변이에서는 같은 입력이 통과한다.

## 한계

- 이 변경은 공유 계약과 공개 DB의 비교 자격을 닫는다. 온톨로지 K13의 같은 구멍은 이 노드의
  allowed paths(`packages/schemas/**`, `infra/**` 등) 밖이라 그대로이며, 후속 과제가 필요하다.
- I8의 **뷰모델 합산** 검증(서로 다른 `comparison_basis_id`·버전·묶음을 실제 화면/집계에서
  합산하지 않는지)은 여전히 미완료이며, 이 기록은 그것을 완료로 주장하지 않는다.
- `payment_cycle`은 아직 어휘 축이 아니라 스키마 형식만 제한하는 대기 축이다. 이 변경은 값이
  존재하고 비어 있지 않은지를 요구하며, 월납/연납 같은 닫힌 값 집합을 새로 만들지 않는다.
- DB 시험은 임시 PostgreSQL 17.12 클러스터에서 실행했다. compose의 16.15와 다른 메이저 판은
  이번 변경에서 다시 확인하지 않았다.
