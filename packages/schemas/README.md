# packages/schemas: 계약 패키지 (`onjeon-contracts`)

앱·API·엔진·릴리스 빌더가 주고받는 형태의 단일 출처. 어휘 정본(`vocabulary.json`)의 enum과 JSON Schema 열두 문서를 정의하고, 거기서 Rust·TypeScript·Dart 타입을 생성한다. 과제 T-CT-01(골격), 어휘 1.6.0 반영은 T-CT-02, 1.7.0은 Audit 1의 기존 규칙 DSL 축 등록, 1.8.0은 Audit 2의 명시적 문자열 리터럴 `str` 추가다. 근거는 02_구현계약 §1·§5·§6(검토용 묶음, 채택 전)과 화면 설계서 §11이다. 공유 Rust 계약은 한 응답에서 판정할 수 있는 교차 필드 규칙과 근거 참조 문법을 검사한다. 릴리스 구성원 조회·해시 재계산과 실제 서비스 경계의 적용은 각 기능이 담당한다.

## 구성

M1의 RawAsset·SourceObservation·ClauseOccurrence·CodeSet·ParameterTable 공유 스키마와 생성 타입은 T-CT-10의 구현 산출물이다. 수집·복원 도구가 내는 기존 레코드와 식별자를 바탕으로 하며, 현재 이 패키지의 공유 스키마에는 5종 모두 구현 대기다. [작업 계약](../../docs/blueprint/proposals/설계검토_결과/tasks.json)

| 경로 | 내용 |
|---|---|
| `vocabulary.json` | 상태 어휘 정본(1.9.0). 변경은 정본 변경을 승인한 과제(T-CT-02, Audit 1 DSL 축 등록, Audit 2 명시적 문자열 리터럴 등)만 한다 |
| `json/*.schema.json` | 손으로 쓴 JSON Schema(2020-12 부분집합). `common`(ID·근거 참조·금액·결과 상태), `assertion`, `release_manifest`, `evaluation_result`, `scenario_result`, `coverage_detail`, `compare_view`, `plan_view`, `evidence_view`, `need_result`, `premium_observation`, `contract_snapshot`, `error_response` |
| `json/vocabulary.schema.json` | **생성물.** 어휘의 모든 축이 `enum`으로 들어 있는 유일한 스키마 |
| `src/generated/` | 생성된 Rust(serde). `src/checks.rs`는 손으로 쓴 교차 필드 검사 |
| `codegen/generated/ts/`, `codegen/generated/dart/` | 생성된 TypeScript·Dart 패키지 |
| `codegen/*.py`, `*.sh` | 생성기, 스키마 lint, 호환 검사, 빌드 확인 |
| `codegen/tests/` | Python 시험, TypeScript·Dart 픽스처 시험, 시험 전용 픽스처(`*.fixture.json`) |
| `evidence_ref.md` | evidence_ref 문법(정규식은 `json/common.schema.json`) |

## 명령

```text
bash packages/schemas/codegen/gen.sh                     # 생성물 재생성
bash packages/schemas/codegen/gen.sh --check             # 생성물이 최신인지(CI)
cargo test -p onjeon-contracts                           # Rust 시험
python3 -I -m unittest discover -s packages/schemas/codegen/tests   # 스키마·호환 검사 시험
bash packages/schemas/codegen/build_check.sh             # 세 언어 생성물 빌드
bash packages/schemas/codegen/check_compat.sh <prev_tag> # 이전 태그와 호환 검사
ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest  # CI와 같은 세 언어 호환 검사
bash packages/schemas/codegen/check_compat.sh --selftest # 필드 삭제를 넣으면 실패하는지 자체 시험
```

`build_check.sh`는 `cargo build --locked`로 Rust 생성물을 빌드한다. 현재 TypeScript 생성물을 `tsc`(`TSC="node /path/tsc.js"`로 지정 가능)로 검사하고, Node에서 공유 계약 파서의 픽스처·거부 시험을 실행한다. Dart 생성물은 `dart analyze`와 픽스처 왕복 실행으로 확인한다. 두 클라이언트 모두 어휘 메타데이터를 정본과 대조한다. 도구가 없으면 `SKIPPED`와 종료 코드 3을 낸다. CI의 `ONJ_REQUIRE_TOOLCHAINS=1`에서는 도구 누락이 실패다. 이전 태그를 기준으로 하는 호환 검사는 아래 '버전과 호환 검사'를 따른다.

## 증거 (`codegen/evidence/`)

TypeScript 런타임 시험과 세 언어 빌드 결과는 [Audit 8 검증 기록](../../docs/blueprint/audits/2026-11-28_ts_runtime_enum_reject.md)에 있다. 이전 세 언어 빌드와 태그 호환 검사 결과는 [Audit 7 기록](../../docs/blueprint/audits/2026-11-18_s0_critical_path_merge.md)에 있다. 아래 로그는 T-CT-01·02 당시 트리의 기록이다. Audit 2 어휘 1.8.0 변경의 결과는 [별도 색인](../../tools/evidence/audit2-engine-string-literals/README.md)에 있다.

각 검증 명령의 실제 출력은 [`codegen/evidence/EVIDENCE.md`](codegen/evidence/EVIDENCE.md)에서 찾을 수 있다. 색인은 명령·종료 코드·도구 버전·로그를 만든 부모 커밋·`packages/schemas` 트리(증거 디렉터리 제외)의 sha256을 기록한다.

- `build_check.log`: `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh`가 `RESULT: all three languages build`로 끝났다.
- `cargo_test.log`: `cargo test -p onjeon-contracts`(파이썬 시험 묶음, `gen.py --check`, `check_compat.sh --selftest` 포함).
- `vocab_check.log`: `python3 tools/vocab_check.py`.
- `check_compat.log`: `check_compat.sh --selftest`와 태그 없는 호출. `contracts-*` 태그가 없어 **실제 이전 태그와의 비교는 일어나지 않았다**(미검증). 자체 시험이 보이는 것은 필드 삭제가 실패한다는 것까지다.
- `rule02.log`: `ONJ_REQUIRE_RULE_02=1 cargo test -p onjeon-contracts`. rule-0.2를 지원하는 `main`의 엔진과 합친 트리에서 돌려 round-trip 시험이 건너뛰지 않는다.

로그는 실행 당시 트리 해시를 보존한다. `bash packages/schemas/codegen/tree_hash.sh`로 현재 해시를 대조할 수 있다. `codegen/tests/test_evidence.py`는 로그의 존재·통과 기록과 절대 경로·비밀값·버전 붙은 식별자의 부재를 검사한다. 로그에 절대 경로·모델 식별자·비밀값을 넣지 않는다(기록 전에 치환하고 grep으로 확인).

## 규칙

- **enum은 어휘 정본에서만 온다.** 스키마 파일에는 `enum`·`const`가 없고, 모든 어휘 값은 `vocabulary.schema.json`(생성물)을 `$ref`한다. 어휘와 다르게 손으로 고친 생성물, 스키마 안의 `enum`은 lint 오류다(`codegen/tests/test_schemas.py`).
- **어휘에 아직 없는 축은 `x-onjeon-pending-axis` 문자열이다.** 02_구현계약이 값을 정했지만 어휘(1.6.0)에 축이 없는 것(아래 표)은 닫힌 enum처럼 쓰지 않고 소문자 snake_case 패턴의 문자열로 둔다. 어휘 정본을 이 패키지의 과제가 바꿀 수 없기 때문이다. 어휘에 그 축이 들어오는 순간 lint가 실패해서 `$ref`로 바꾸게 한다. 어휘 1.6.0(T-CT-02)에서 아홉 축·열한 필드가 그렇게 `$ref`로 옮겨갔다(아래 '1.6.0에서 승격된 축').
- 공유 계약은 Rust·Dart 역직렬화와 TypeScript 문서 파서에서 알 수 없는 enum 값을 거부한다. 이 진입점들은 구버전 클라이언트도 새 선택 필드가 추가된 문서를 읽을 수 있도록 알 수 없는 구조체 필드를 무시한다. JSON Schema 문서 검증은 `additionalProperties: false`를 적용한다. 새 enum 값은 §5에서 minor이며 구버전 클라이언트의 어휘 범위를 벗어난다.
- 금액은 정수 원(`Krw`). 부동소수점은 화면 표시 전용 만원 값(`Budget.*_man`, `CurrentPaid.man`, `PriceLine.man`)에만 있고, 예산 판정과 정렬은 원 단위로 한다(화면 설계서 §11). 시험이 부동소수점 필드 목록을 고정한다.
- `ViewLine.refs`는 근거 참조를 한 개 이상 담는다. `CompareCell.refs`는 화면에서 확인된 값·적용 여부·금액을 표시할 때 필요하다. 판단을 유보한 자리표시자는 `refs`를 생략할 수 있다. Rust 호출부는 직렬화 경계에서 [`checks::check_*`](src/checks.rs)를 호출해 교차 필드 규칙을 검사한다. [Audit 8 회귀 증거](../../docs/blueprint/audits/2026-11-25_view_model_checks.md).
- `PremiumObservation`의 `raw_amount`와 `unknown_reason`은 생성 타입에서 선택 필드다. `check_premium_observation`은 `observed`·`derived`에 금액을, 그 밖의 상태에 공백이 아닌 사유를 요구한다. 두 필드는 함께 둘 수 없으며 금액이 없는 관측은 비교 자격을 얻을 수 없다.
- 가격 대상은 `product_ref`, `sales_config_ref`, `components`에 기록한다. 특정 담보 가격은 `coverage_ref`에 해당 담보를 지정하고, 상품·묶음 전체 가격은 구성으로 표현한다. `source_revision`은 원문 바이트의 `raw:sha256` 참조다. 원시 관측의 새 필드는 선택이며, 비교 자격에는 대상·가입금액·원문 판과 `source_as_of`를 포함하는 적용 기간이 필요하다. 적용 기간의 양 끝은 포함하며, 문서가 종료기한 없음을 명시하면 `effective_open_ended=true`를 쓴다.
- 시각 필드는 어휘 정본의 이름만 쓴다: 02가 쓴 `valid_from`·`valid_to`는 폐기 별칭이라 `effective_from`·`effective_to`, 가격 기준일은 `source_as_of`. 모델 식별자 원문은 싣지 않고 `model_ref_hash`만 싣는다.
- 교차 필드 불변식은 `src/checks.rs`에서 검사한다: accepted ⇒ 검수 결정, `origin=fixture` ⇒ accepted 불가, 주장은 `object` 또는 `value` 하나, 가격 비교 자격의 조건(K13), 막힌 시나리오는 엔진 결과 없음, 엔진 결과 모양(`payout`·`contract_effect`가 `eligibility`를 따르고 `kind`마다 그 kind의 필드만 있음), 오류 클래스와 코드의 일치. DB 제약(T-CT-05)과 릴리스 빌더(T-KN-07)의 대체가 아니다.
- 규칙 엔진 직렬화와 `EvaluationResult`가 같은 모양인지는 엔진을 실제로 돌려 확인한다(`rule_engine_output_deserializes_into_evaluation_result`; rule-0.2 규칙의 효과는 `rule_02_contract_effects_round_trip_when_the_engine_supports_them`). 후자는 엔진이 rule-0.2 규칙을 거부하면(이 브랜치가 갈라진 시점의 엔진, PR #105 이전) 거부 이유만 확인하고 `VACUOUS:`를 찍은 채 끝난다. 즉 그 엔진에서는 **아무것도 검증하지 않는다.** `main`(#105 병합 후)의 엔진과 합친 빌드(CI가 시험하는 것)에서만 세 모양(`applies`·`none`·`undetermined`)을 실제로 돌린다. `ONJ_REQUIRE_RULE_02=1 cargo test -p onjeon-contracts`는 그 건너뜀을 실패로 만든다. `contract_effect`(rule-0.2, G23)는 엔진이 rule-0.2를 지원한 뒤(PR #105)로 모든 결과에 실린다. 그 전 엔진 빌드의 결과에는 없으므로 계약에서는 **선택 필드**다. 없음은 '효과 없음'이 아니라 '엔진이 보고하지 않음'이고, 효과 없음은 `kind=none`이다. 필수로 올리는 것은 깨지는 변경(§5)이라 다음 계약 판의 몫이다.

## TypeScript 문서 읽기

생성된 `codegen/generated/ts/index.ts`는 구조체마다 `parse<Type>(value: unknown)`을 제공한다. 저장소 루트에서 JSON을 읽고 `Assertion`으로 파싱하는 예는 다음과 같다.

```ts
import { parseAssertion } from "./packages/schemas/codegen/generated/ts";

const document: unknown = JSON.parse(body);
const assertion = parseAssertion(document);
```

파서는 필수 키, 명시적 `null`의 허용 여부, 필드 타입과 어휘 값을 중첩 객체·배열·맵까지 검사한다. 오류는 필드 경로를 포함한 `TypeError`다. 정규식·최솟값·배열 길이 등 JSON Schema 제약과 교차 필드 불변식에는 각각 스키마 검증과 불변식 검사가 필요하다. `as Assertion` 같은 타입 단언의 효력은 컴파일 시점에 한정된다. OpenAPI 전용 `ts-api` 인터페이스는 정적 타입이며 해당 구조체의 런타임 검증은 호출부가 담당한다.

## 화면 문구와 어휘 메타데이터

| 생성 패키지 | 화면 문구 | 과거 표기 | 수집 상태 매핑 | 차이 그룹 |
|---|---|---|---|---|
| Rust `onjeon_contracts` | `DisplayStatus::Hold.screen_ko()` | `DisplayStatus::Hold.deprecated_aliases()` | `HostAccess::Timeout.maps_to()` | `DiffType::NewWaiting.group()` |
| TypeScript `onjeon-contracts` | `DisplayStatusMetadata[status].screenKo` | `DisplayStatusMetadata[status].deprecatedAliases` | `HostAccessMetadata[access].mapsTo` | `DiffTypeMetadata[diff].group` |
| Dart `onjeon_contracts` | `DisplayStatus.hold.screenKo` | `DisplayStatus.hold.deprecatedAliases` | `HostAccess.timeout.mapsTo` | `DiffType.newWaiting.group` |

화면 문구가 `None` 또는 `null`이면 해당 값을 직접 표시하지 않는다. 과거 표기는 조회용이며 각 언어의 디코더는 정본 코드만 받는다. `DiffType`의 그룹 문구는 Rust와 Dart에서는 해당 `DiffGroup` 값에서, TypeScript에서는 `DiffGroupMetadata`에서 조회한다. 원문을 `archived`로 기록하려면 실제 보관 증거가 필요하다. [Audit 8 검사 증거](../../docs/blueprint/audits/2026-11-28_codegen_vocabulary_metadata.md).

## 버전과 호환 검사 (02 §5)

패키지 버전은 이 디렉터리 `Cargo.toml`의 `version`이고 태그는 `contracts-x.y.z`다. 깨지는 변경 = 필드 삭제·타입 변경·필수 ↔ 선택 변경·필수 필드 추가·enum 값 삭제·타입 삭제(major, `0.x`에서는 minor를 올려야 한다). 선택 필드·타입·enum 값 추가는 버전을 올리면 된다. 스키마가 바뀌었는데 버전이 그대로면 실패한다.

`check_compat.sh <prev_tag>`는 태그의 JSON Schema와 구조를 비교하고, 호환 변경이면 태그에 커밋된 Rust 생성물로 새 스키마에서 만든 최소 문서를 읽는다. `ONJ_COMPAT_ALL_CLIENTS=1`이면 태그에 커밋된 TypeScript 타입으로 같은 문서를 검사하고 Dart 생성물로 역직렬화한다. major 상향으로 선언한 깨지는 변경은 구조 비교에 기록하고 탐침을 건너뛴다. 탐침은 이전·새 어휘에 모두 있는 enum 값 중 새 어휘 순서의 첫 값을 사용한다. 이전 판에 없던 축은 새 어휘의 첫 값을 사용한다.

CI는 태그와 전체 이력을 체크아웃해 `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest`를 실행한다. `--latest`는 HEAD보다 앞선 조상에서 버전이 가장 높은 `contracts-*` 태그를 고른다. 이전 태그가 없는 첫 릴리스 이력에서는 비교 대상 부재를 출력하고 필드 삭제 자체 시험을 실행한다. CI의 합성 태그 시험은 이 경우에도 세 언어의 태그 탐침을 실행한다. `ONJ_REQUIRE_BASELINE=1`로 비교 대상 부재를 오류로 만들 수 있다.

탐침 크레이트는 공유 `CARGO_TARGET_DIR`(기본값 `target/compat-probe`)에서 동시 실행 파일이 충돌하지 않도록 실행마다 다른 이름(`compat_probe_<해시>`)을 사용한다. 태그 검사와 첫 릴리스 자체 시험은 작업 공간의 `Cargo.lock`에서 serde·serde_json과 전이 의존성의 버전·체크섬을 가져와 탐침 전용 잠금 파일을 만들고 `cargo run --locked`로 실행한다. 종료 코드는 0(호환 또는 자체 시험 통과), 1(비호환 또는 자체 시험 실패), 2(사용법·준비 오류)다. 잠금 파일이 없거나 탐침 잠금 파일을 갱신해야 할 때는 2를 반환한다.

## 한계와 열린 항목

- 태그 호환 검사의 범위는 T-CT-01의 JSON Schema와 생성 클라이언트다. 현재 OpenAPI 생성물의 빌드와 픽스처는 `build_check.sh`로 확인한다.
- Audit 7 검증에 사용한 체크아웃에는 `contracts-*` 태그가 없었다. 태그가 필요한 경로는 임시 저장소의 합성 태그로 검증했다.
- 02가 닫지 않은 것: 주장 ID 표기(`a:` 대 `assertion:`, `evidence_ref.md`), `release_hash`와 `content_sha256`의 관계(스키마는 `content_sha256`만), `need_result.id`·`conclusion_id` 형식, `special_conditions`·`usage_counters` 항목 형식(임의 JSON), `judged_by` 등의 값 집합. 임의로 정하지 않고 자리만 두었다(`scope_relation`의 값 집합은 어휘 1.6.0이 온톨로지 설계안 §13에서 가져와 닫았다).
- `PlanView`는 화면 설계서 §11을 따른다. 검증 표본(`docs/blueprint/validation/screen/*.json`)은 `won`·`man_display` 같은 §11에 없는 필드를 쓰는 설계 검증용 사본이라 이 스키마에 맞추지 않았다.
- OpenAPI(T-CT-03), 오류 코드 표·분석 이벤트·도메인 이벤트(T-CT-04)는 이 과제에 없다. `ErrorResponse`는 형태만 정의한다.
- 픽스처는 시험 전용이다. 제품 코드에서 쓰지 않으며, `origin`이 있는 픽스처는 모두 `origin=fixture`이고 어느 것도 accepted가 아니다(예외 없음, `test_fixtures_are_marked_test_only`). 비교 자격(`comparison_eligible=true`)은 accepted를 요구하고 `origin=fixture`는 accepted일 수 없으므로, 그 경우는 파일로 두지 않고 Rust 시험이 `PremiumObservation.full.fixture.json`에서 메모리 안에서만 만든다.

### 어휘 승격 대기 축 (`x-onjeon-pending-axis`)

값의 출처는 02_구현계약(§1.2·§1.4·§1.5·§1.6·§1.7·§2.4·§4.2·§6.1)과 PREMIUM_DATA_CONTRACT·DATA_PIPELINE_CONTRACT다. 값 집합이 02에 없는 축(`judged_by`, `not_comparable_reason`, `line_kind`, `payment_cycle`)은 형식만 제한한다. 담당 과제는 [tasks.json](../../docs/blueprint/proposals/설계검토_결과/tasks.json)의 `vocabulary_axes`가 지정한다. `codegen/tests/test_schemas.py`(`Readme`)가 필드와 담당 과제를 대조한다. 어휘 1.6.0 이후 남은 대기 축은 18개, 필드 21개다.

| 축 | 쓰는 필드 | 담당 과제 |
|---|---|---|
| `applicability` | `Amount.applicability`, `CompareCell.applicability` | T-CT-08 |
| `blocked_reason` | `BlockedBy.reason` | T-CT-09 |
| `chain_level` | `ChainStep.level` | T-CT-09 |
| `contract_effect` | `ContractEffectResult.conditional_effect`, `ContractEffectResult.effect` | T-CT-09 |
| `contract_effect_kind` | `ContractEffectResult.kind` | T-CT-09 |
| `dependency_producer` | `ConclusionDependency.produced_by` | T-CT-09 |
| `dependency_state` | `DependencyInfo.dependency_state` | T-CT-09 |
| `detail_layer` | `DetailLayer.layer` | T-CT-09 |
| `evidence_kind` | `Amount.evidence_kind`, `CompareCell.evidence_kind` | T-CT-08 |
| `judged_by` | `InputJudgement.judged_by` | T-CT-09 |
| `line_kind` | `ViewLine.kind` | T-CT-09 |
| `not_comparable_reason` | `NotComparableReason.reason` | T-CT-09 |
| `overlap_state` | `UnknownOverlap.state` | T-CT-09 |
| `package_binding` | `PremiumObservation.package_binding` | T-CT-09 |
| `payment_cycle` | `PremiumObservation.payment_cycle` | T-CT-09 |
| `plan_tab` | `PlanView.tab` | T-CT-09 |
| `statement_kind` | `NeedReason.statement_kind` | T-CT-09 |
| `value_kind` | `AssertionValue.value_kind` | T-CT-09 |

### 1.6.0에서 승격된 축 (T-CT-02)

어휘 1.6.0이 들어오면서 lint가 요구한 대로 아래 필드는 대기 문자열에서 `vocabulary.schema.json`의 `$ref`(닫힌 enum)로 바뀌었다. 세 언어 생성물에서 그 필드의 타입이 문자열에서 enum으로 바뀌고, 알 수 없는 값은 역직렬화 실패가 된다(1.5.0 때는 패턴만 맞으면 통과했다). `contracts-*` 태그가 아직 없으므로 호환 판 비교 대상은 없다.

| 필드 | 축 | 비고 |
|---|---|---|
| `Assertion.origin`, `PremiumObservation.origin` | `assertion_origin` | `checks.rs`의 `ORIGIN_FIXTURE`가 `AssertionOrigin::Fixture`가 됐다 |
| `SnapshotComponent.confirm_party`, `SnapshotComponent.fact_source` | `confirm_party`, `fact_source` | |
| `ErrorResponse.error_class` | `error_class` | **전송 형태가 바뀌었다.** 1.5.0은 클래스 글자(`V`), 1.6.0은 어휘 낱말(`validation`). `code`의 클래스 글자(`VANSLUXT`)는 그대로이고, 글자와 낱말의 대응은 `checks.rs`의 `error_class_letter`가 고정하며 `check_error_response`가 둘의 일치를 검사한다 |
| `EvidenceLink.role` | `evidence_role` | |
| `ResultState.knowledge_freshness`, `ResultState.usage_restriction` | `knowledge_freshness`, `usage_restriction` | |
| `NeedResult.verdict`, `NeedSummary.verdict` | `need_verdict` | |
| `ScopeRelationEntry.value` | `scope_relation` | 어휘 축의 타입 이름 `ScopeRelation`(enum)과 겹쳐서 객체 정의 `ScopeRelation`을 `ScopeRelationEntry`로 바꿨다. 필드 이름 `scope_relations`와 전송 형태는 그대로다 |
| `Assertion.correction_reason` | `correction_reason` | lint가 요구한 것은 아니다. 1.5.0 때 자유 문자열이었지만 어휘 1.6.0이 이 축의 `applies_to`를 Assertion으로 정했으므로 같은 규칙(enum은 어휘에서만)으로 옮겼다 |

어휘 1.6.0의 나머지 새 축 `fact_kind`·`criterion_source_kind`와 `doc_role`의 새 값은 이 패키지의 스키마에 해당 필드가 없어 바뀐 것이 없다.

- **정규식에 박힌 닫힌 집합.** `ErrorResponse.code`의 구역 2자(`CT|DT|KN|TW|PS|AP|OP`)와 클래스 글자(`VANSLUXT`)는 어휘 축이 아니라 패턴 안의 닫힌 목록이다. 클래스 글자와 `error_class` 낱말의 대응은 위 표대로 `checks.rs`에 있고, 구역 목록과 오류 코드 표는 T-CT-04가 흡수해야 한다.
- **제약은 생성물이 강제하지 않는다.** `pattern`·`minimum`·`minItems`는 시험용 `validate.py`만 검사한다. 세 언어 클라이언트는 음수 `Krw`나 잘못된 ID도 역직렬화한다. 필수이면서 null을 허용하는 키(`release_id` 등)는 Rust(`deserialize_with = "Option::deserialize"`)와 TypeScript(필수 속성)가 키 부재를 거부하고, Dart `fromJson`은 부재와 null을 구분하지 않는다.
