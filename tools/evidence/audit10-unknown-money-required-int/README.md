# audit10-unknown-money-required-int evidence

기록일: 2026-12-09. 노드: `audit10-unknown-money-required-int`.

## 감리 지적

`premium_observation.schema.json`과 `contract_snapshot.schema.json`이 금액(`raw_amount`,
`insured_amount_krw`)을 필수 숫자로 두어, `value_state`가 `not_found`·`unreadable`·
`conflicting`인 관측도 숫자를 넣어야 저장할 수 있었다. I1(미확인은 0원·없음·거짓이 되지
않는다)과 I7(가격은 조건·구성·기준일·근거 없이 저장되지 않는다)에 어긋난다.

감리가 읽은 `main`(`6855ad3`) 이후 Audit 8이 `PremiumObservation.raw_amount`를 선택
필드로 바꿨지만, 명시적 `null`은 여전히 스키마에서 거부됐고 계약 스냅샷 구성
`insured_amount_krw`는 필수 숫자였다. 이 노드는 남은 두 층위를 모두 닫는다.

## 구현

| 위치 | 변경 |
|---|---|
| `packages/schemas/json/premium_observation.schema.json` | `raw_amount`와 `PremiumComponent.insured_amount_krw`를 `["integer","null"]`(최소 0)로. `raw_amount`는 `required`에 없고, 값이 없는 상태는 생략 또는 `null` |
| `packages/schemas/json/contract_snapshot.schema.json` | `SnapshotComponent.insured_amount_krw`를 nullable·선택으로. 구성마다 `value_state`(필수)·`unknown_reason` 추가. `x-onjeon-invariants`에 금액·사유 ↔ `value_state` 규칙 기록 |
| `packages/schemas/src/checks.rs` | `check_contract_snapshot`에 `chk_contract_component_amount_matches_value_state`·`chk_contract_component_unknown_reason_matches_value_state` 추가. `observed`·`derived`는 금액 필수·사유 금지, 그 밖의 상태는 금액 금지·공백 아닌 사유 필수. 기존 `chk_premium_amount_matches_value_state`가 프리미엄 관측을 같은 방식으로 검사 |
| Rust·TypeScript·Dart 생성물 | `bash packages/schemas/codegen/gen.sh`로 재생성(생성물 33개 최신) |
| `infra/db/public/05_premium_unknown_amount.sql` | 01~04를 적용한 DB에 `raw_amount` NULL 허용·`unknown_reason` 열·`chk_premium_amount_matches_value_state`·`chk_premium_unknown_reason_matches_value_state`를 추가한다. 금액을 모르는 상태의 기존 행이 있으면, 이 마이그레이션 안에서만 append_only를 잠시 끄고 그 행의 숫자를 NULL로 바꾸며, 이유가 없으면 이전 사유를 남긴다. 행 id는 유지하고 끝나면 append_only를 다시 켠다. 이미 적용된 `01_schema.sql`은 적용된 판 그대로 둔다(새 번호 마이그레이션, `apply.sh`가 05까지 실행) |
| `infra/db/personal/03_components_value_state.sql` | 01~02를 적용한 DB에 `vocab_value_state` 도메인과 확장한 `personal.components_valid`를 추가한다. `observed`·`derived`는 숫자 가입금액 필수·사유 금지, 그 밖의 상태는 없음/`null`·공백 아닌 사유 필수. JSON null `value_state`는 SQL NULL로 캐스팅되기 전에 명시적으로 거부한다. 새 계약을 만족하지 못하는 기존 `contract_snapshot` 행이 있으면 수를 알리고 거부한다(`apply.sh`가 03까지 실행) |
| `infra/db/public/test.sh` | 공개 DB의 02 → 03 → 04 → 05와 개인 DB의 01 → 03 업그레이드를, 05/03 적용 전 스키마에서 시작하는 시험으로 확인한다. 기존 금액을 모르는 행이 있으면 05가 그 숫자를 NULL로 바꾸고 id를 유지하는지도 본다 |
| `packages/schemas/README.md`, `infra/db/README.md`, `docs/BLUEPRINT.md` | 계약·DB 불변식과 Audit 10 증거 링크 |

`checks.rs`의 판정과 DB 제약은 같은 이름과 같은 의미를 쓴다. DB의 `components_valid`는
JSON 계약의 `value_state`를 개인 DB에서도 강제하며, `insured_amount_krw`가 JSON `null`이거나
없는 경우를 같은 미확인 상태로 받는다.

## 업그레이드 경로

DB 변경은 이미 적용된 `01_schema.sql`을 고치지 않고 새 번호의 마이그레이션으로 낸다
(`infra/db/README.md`). 공개 DB는 `05_premium_unknown_amount.sql`, 개인 DB는
`03_components_value_state.sql`이다. 새 설치는 `apply.sh`가 두 파일까지 적용한다.
업그레이드 시험은 05/03이 없는 스키마(공개 04 상태, 개인 02 상태)를 만든 뒤 적용한다.

업그레이드 전에 새 계약을 위반하는 기존 행이 있을 수 있다. 05는 `value_state`가
`observed`·`derived`가 아닌 `premium_observation` 행이 있으면, 이 마이그레이션 안에서만
append_only를 잠시 끄고 그 행의 숫자를 NULL로 바꾼다. 이유가 비어 있으면
`migrated: amount unknown before 05`를 남긴다. 행 id는 유지하고, 끝나면 append_only를
다시 켠다. 개인 DB의 `contract_snapshot`은 UPDATE할 수 있으므로 03이 위반 행 수를
알리고 거부하면 행을 고친 뒤 다시 적용한다.

## 한계

- 계약 패키지 버전(`packages/schemas/Cargo.toml`)은 `0.1.0` 그대로다. 이번 변경(필수↔선택,
  금액 nullable)은 `packages/schemas/README.md`의 정책상 0.x minor 상향 대상이지만,
  버전을 올리면 루트 `Cargo.lock`(허용 경로 밖)을 함께 갱신해야 `cargo test --locked`가
  통과한다. Audit 7·8 증거와 같은 이유로 이 노드에서는 버전을 올리지 않았고, `contracts-*`
  태그가 없어 호환 검사는 자체 시험으로 대체된다(`codegen/evidence/check_compat.log`).

## 시험

| 파일 | 명령 | 결과 |
|---|---|---|
| [contracts-tests.log](contracts-tests.log) | `cargo test -p onjeon-contracts --locked --offline` | 82건 통과, 0 실패. Python 코드 생성 모음 포함 |
| [schema-tests.log](schema-tests.log) | `python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_schemas.py -v` | 37건 통과. nullable·`value_state`·`unknown_reason`·음수/실수 거부 |
| [db-constraint-tests.log](db-constraint-tests.log) | `ONJEON_PG_BIN=/tmp/pg17root/usr/lib/postgresql/17/bin bash infra/db/public/test.sh` | PostgreSQL 17.12 임시 클러스터에서 214건 통과, 0 실패. 새 설치, 공개 02→03→04→05 업그레이드, 개인 01→03 업그레이드, 금액↔`value_state`·사유 거부, JSON null `value_state` 거부와 변이 시험 포함 |
| [vocab-sync.log](vocab-sync.log) | `python3 -I infra/db/public/tests/test_vocab_sync.py` | 21개 도메인 일치, 문제 0 |
| [codegen-check.log](codegen-check.log) | `python3 -I packages/schemas/codegen/gen.py --check` | 생성물 33개 최신 |
| [migration-tests.log](migration-tests.log) | `python3 -m unittest discover -s tools/tests -p test_audit10_unknown_money_required_int.py -v` | 10건 통과. 적용된 `01_schema.sql` 고정, 05/03 마이그레이션 내용, `apply.sh` 배선, 이전 스키마에서 시작하는 업그레이드 시험을 고정 |

Rust 시험에는 `snapshot_component_amount_follows_value_state_and_keeps_unknown_reason`이
`observed`/`derived`의 금액 필수·사유 금지, `not_found`·`unreadable`·`conflicting`·
`not_applicable`·`not_disclosed`의 금액 금지·사유 필수를 확인한다. Python 시험은 같은
경우를 스키마 수준(명시적 `null`, 필드 생략, 잘못된 enum/사유/음수/실수)에서 확인한다.

`packages/schemas/codegen/evidence/`의 스키마 트리 해시와 로그 색인은
`bash packages/schemas/codegen/refresh_evidence.sh`로 다시 생성했다(종료 0).
