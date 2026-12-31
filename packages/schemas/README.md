# packages/schemas: 계약 패키지 (`onjeon-contracts`)

앱·API·엔진·릴리스 빌더가 주고받는 형태의 단일 출처. 어휘 정본(`vocabulary.json`)의 enum과 JSON Schema 문서를 정의하고, 거기서 Rust·TypeScript·Dart 타입을 생성한다. 과제 T-CT-01(골격), 어휘 1.6.0 반영은 T-CT-02, 1.7.0은 Audit 1의 기존 규칙 DSL 축 등록, 1.8.0은 Audit 2의 명시적 문자열 리터럴 `str` 추가다. 설계 출처는 02_구현계약 §1·§5·§6(검토용 제안, 채택된 정본 아님)과 화면 설계서 §11이고, T-CT-*의 수락 기준은 [ADR-0019](../../docs/decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md)로 한정 채택된 [tasks.json](../../docs/blueprint/proposals/설계검토_결과/tasks.json)의 과제 계약이다. 공유 Rust 계약은 한 응답에서 판정할 수 있는 교차 필드 규칙과 근거 참조 문법을 검사한다. 릴리스 구성원 조회·해시 재계산과 실제 서비스 경계의 적용은 각 기능이 담당한다.

## 구성

[T-CT-10](../../docs/blueprint/proposals/설계검토_결과/tasks.json)의 M1 공유 객체는 RawAsset·SourceObservation·ClauseOccurrence·CodeSet·ParameterTable이다. §5.2 근거 사슬에는 DocumentSegment·TermsEdition·Rule도 쓴다. [합성 검증 기록](../../docs/release-readiness/evidence/T-CT-10/README.md)

- 원본은 전체 SHA-256과 보관 키를 대조한다. 같은 원본을 다시 받아도 출처·시각·해시로 만든 관측 ID를 별도로 보존한다. 변경을 비교했을 때만 관측에 `source_change`를 기록한다.
- 조항 ID는 구획·경로·물리 쪽·추출 판을 사용한다. 인쇄된 제목이 ID 경로와 다르면 제목은 `clause_path`에, ID 경로는 `path_slug`에 둔다. 좌표와 정확 인용은 ID와 별도로 보존한다.
- 코드 집합은 체계·판·코드를 함께 식별한다. 고시와 시행일, 판정 시점, 개정 후 재판정·추가 코드 포함 여부를 분리한다.
- 공시 표의 `id`를 `parameter_from` 관계의 대상으로 쓴다. 각 행은 가입일 또는 갱신일 구간과 경과기간 구간, 정수 값을 가진다. 상한이 열리면 해당 `*_to`는 생략하고 `*_to_inclusive`를 false로 두며 표에 `observed_at`을 남긴다. 표와 코드 집합의 원문 해시는 `raw_asset_id`에 있다.

| 경로 | 내용 |
|---|---|
| `vocabulary.json` | 상태 어휘 정본(1.12.0). 변경은 정본 변경을 승인한 과제(T-CT-02, Audit 1 DSL 축 등록, Audit 2 명시적 문자열 리터럴, Audit 9 가격 파생 방식, Audit 8 계약 스냅샷 민감도 등)만 한다 |
| `json/*.schema.json` | 손으로 쓴 JSON Schema(2020-12 부분집합). `raw_asset`, `source_observation`, `document_segment`, `clause_occurrence`, `code_set`, `parameter_table`, `terms_edition`, `rule`, `common`(ID·근거 참조·금액·결과 상태), `assertion`, `release_manifest`, `evaluation_result`, `scenario_result`, `public_scenario_result`, `public_need_result`, `coverage_detail`, `compare_view`, `plan_view`, `evidence_view`, `need_result`, `premium_observation`, `contract_snapshot`, `error_response`, `discovery_manifest`, `expected_document` |
| `json/vocabulary.schema.json` | **생성물.** 어휘의 모든 축이 `enum`으로 들어 있는 유일한 스키마 |
| `src/generated/` | 생성된 Rust(serde). `src/checks.rs`는 손으로 쓴 교차 필드 검사 |
| `codegen/generated/ts/`, `codegen/generated/dart/` | 생성된 TypeScript·Dart 패키지 |
| `codegen/*.py`, `*.sh` | 생성기, 스키마 lint, 호환 검사, 빌드 확인 |
| `codegen/tests/` | Python 시험, TypeScript·Dart 픽스처 시험, 시험 전용 픽스처(`*.fixture.json`) |
| `evidence_ref.md` | evidence_ref 문법과 §5.2 조인 규칙(정규식은 `json/common.schema.json`) |
| `src/evidence_chain.rs` | 릴리스에 고정된 규칙 파일, 현행 승인, 원본 보관·출처 원장 레코드로 평가 근거를 검증 |

`DiscoveryManifest`와 `ExpectedDocument`는 공시 목록 열거 파일럿의 공유 계약이다. 조회 탭별 종료 증거와 공백, 판매본별 기대 문서와 다운로드 참조를 담는다. `schema_version`은 manifest의 형식 판이다. Python 계약 검증기와 Rust의 `checks::check_discovery_manifest`는 교보라이프플래닛 공시실(`source_id=disclosure_life-kyobo-lifeplanet`)의 판매 중·판매 중지 탭이 해당 GET 요청과 함께 각각 한 번씩 기록됐는지 확인한다. 이 출처의 `queried_doc_roles`에는 `terms`, `summary`, `business_method`가 각각 한 번씩 있어야 한다. 탭마다 `termination`과 `gap` 중 하나가 있어야 하며 `complete`는 모든 탭의 종료 근거와 일치해야 한다. 종료 행 수는 저장된 행 수와 일치해야 한다. `queried_doc_roles`에 중복 역할이 없어야 하고, 판매본마다 그 역할별 기대 문서 하나가 있어야 하며, 각 기대 문서는 해당 판매본의 `listing_row_id`를 참조해야 한다. [공시 목록 열거 파일럿](../../data/manifests/README.md)

## 명령

```text
bash packages/schemas/codegen/gen.sh                     # 생성물 재생성
bash packages/schemas/codegen/gen.sh --check             # 생성물이 최신인지(CI)
cargo test -p onjeon-contracts                           # Rust 시험
python3 -I -m unittest discover -s packages/schemas/codegen/tests   # 스키마·호환 검사 시험
bash packages/schemas/codegen/build_check.sh             # 세 언어 생성물 빌드
bash packages/schemas/codegen/check_compat.sh <prev_tag> # 이전 태그와 호환 검사
ONJ_REQUIRE_BASELINE=1 ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest  # CI와 같은 세 언어 호환 검사
bash packages/schemas/codegen/check_compat.sh --selftest # 필드 삭제를 넣으면 실패하는지 자체 시험
```

`build_check.sh`는 `cargo build --locked`로 Rust 생성물을 빌드한다. TypeScript 생성물을 `tsc`(`TSC="node /path/tsc.js"`로 지정 가능)로 검사하고, Node에서 공유 계약과 OpenAPI 파서의 픽스처·거부 시험을 실행한다. Dart 생성물은 `dart analyze`와 픽스처 왕복 실행으로 확인한다. 두 클라이언트 모두 어휘 메타데이터를 정본과 대조한다. 도구가 없으면 `SKIPPED`와 종료 코드 3을 낸다. CI의 `ONJ_REQUIRE_TOOLCHAINS=1`에서는 도구 누락이 실패다. 이전 태그를 기준으로 하는 호환 검사는 아래 '버전과 호환 검사'를 따른다.

## 증거 (`codegen/evidence/`)

[`codegen/evidence/EVIDENCE.md`](codegen/evidence/EVIDENCE.md)에 현재 공유 계약의 검증 명령, 종료 코드, 실행 환경과 `packages/schemas` 트리 SHA-256을 기록한다. 이 디렉터리의 최상위 로그는 명령의 표준 출력과 표준 오류 전체를 담는다. 과거 개별 과제의 기록은 [T-CT-03](codegen/evidence/ct03/EVIDENCE.md), [T-CT-04](codegen/evidence/ct04/EVIDENCE.md), [Audit 2](../../tools/evidence/audit2-engine-string-literals/README.md), [Audit 7](../../docs/blueprint/audits/2026-11-18_s0_critical_path_merge.md)에서 볼 수 있다.

`codegen/tests/test_evidence.py`는 로그 형식·결과와 경로·비밀값 누출 여부를 검사하고, 색인의 스키마·로그 해시를 파일에서 다시 계산한다. 기본 코드 생성 시험은 공통 검사 아홉 개를 다시 실행해 게시된 `generic_checks.log`와 전체 출력을 대조한다. [로컬 시험 안내](../../README.md#로컬-시험)의 Cargo 의존성과 `target/test-venv`가 필요하다. 스키마 트리가 바뀌면 [증거 색인의 재생성 절차](codegen/evidence/EVIDENCE.md#refresh)를 실행한다.

## 규칙

- **enum은 어휘 정본에서만 온다.** 스키마 파일에는 `enum`·`const`가 없고, 모든 어휘 값은 `vocabulary.schema.json`(생성물)을 `$ref`한다. 어휘 축의 `subsets`는 해당 축에서 재사용할 값만 지정한다. `ContractSnapshotSensitivity`는 민감도 축의 `private_policy`와 `private_health`를 쓴다. 어휘와 다르게 손으로 고친 생성물, 스키마 안의 `enum`은 lint 오류다(`codegen/tests/test_schemas.py`).
- **어휘에 아직 없는 축은 `x-onjeon-pending-axis` 문자열이다.** 02_구현계약이 값을 정했지만 어휘(1.6.0)에 축이 없는 것(아래 표)은 닫힌 enum처럼 쓰지 않고 소문자 snake_case 패턴의 문자열로 둔다. 어휘 정본을 이 패키지의 과제가 바꿀 수 없기 때문이다. 어휘에 그 축이 들어오는 순간 lint가 실패해서 `$ref`로 바꾸게 한다. 어휘 1.6.0(T-CT-02)에서 아홉 축·열한 필드가 그렇게 `$ref`로 옮겨갔다(아래 '1.6.0에서 승격된 축').
- 공유 계약과 OpenAPI 구조체는 Rust·Dart 역직렬화와 TypeScript 문서 파서에서 알 수 없는 enum 값을 거부한다. 이 진입점들은 구버전 클라이언트도 새 선택 필드가 추가된 문서를 읽을 수 있도록 알 수 없는 구조체 필드를 무시한다. JSON Schema 문서 검증은 `additionalProperties: false`를 적용한다. 그래서 **구버전 필드가 이미 읽는 축에 새 값이 추가되면 이전 클라이언트가 그 값을 거부하므로 응답 계약이 깨진다**(§5: major, `0.x`에서는 minor 상향). 이전 판에 없던 축·필드에만 쓰이는 값은 구버전이 그 필드를 무시하므로 minor다. 조용히 옛 값으로 대체하지 않는다. [TypeScript API 사용 안내](openapi/README.md)
- `Amount`는 `display_status=confirmed`일 때 정수 `krw`와 `source`를 함께 요구한다. 다른 상태에는 두 필드를 생략한다. `data_missing`인 줄·비교 셀·시나리오 설명에는 확정 금액을 둘 수 없다.
- 공유 `Krw`는 0원부터 9,007,199,254,740,991원까지 허용한다. JSON Schema와 TypeScript·Dart 디코더가 이 범위를 검사한다. Rust의 `checks::check_*`는 스키마에서 생성한 `MAX_KRW`를 사용한다.
- 예산 판정과 정렬은 `Budget.*_krw`, `CurrentPaid.krw`, `PriceLine.krw`의 정수 원을 쓴다. 화면은 원 값을 10,000으로 나눠 만원 표시를 계산한다. JSON Schema와 TypeScript·Dart 디코더는 예산, 현재 납입액과 가격 줄에서 별도 만원 필드를 거부한다. 가격 줄의 `confirmed`는 원 단위 후보 가격 한 개 또는 두 개, 가격 기준(`basis`), 기준일과 `candidates`를 요구한다. 가격 줄의 `krw`와 `premium_observation_ids`는 같은 배열 위치에서 대응한다. 양쪽 길이는 같고 ID는 서로 달라야 하며 후보 수는 끝점 수 이상이어야 한다. 생성자는 각 관측을 조회해 해당 후보와 금액을 대조한다. 소비자는 가격 후보의 최솟값과 최댓값에 같은 단위 변환과 반올림을 적용한다. 그 밖의 가격 상태는 미확인 사유를 요구하며 가격 값과 끝점 관측 ID를 생략한다.
- `ViewLine.refs`는 근거 참조를 한 개 이상 담는다. `CompareCell.refs`는 화면에서 확인된 값·적용 여부·금액을 표시할 때 필요하다. 판단을 유보한 자리표시자는 `refs`를 생략할 수 있다. Rust의 `Amount`, `ViewLine`, `PriceLine`은 Serde 입출력에서 공유 검사를 실행한다. 다른 뷰모델의 추가 교차 필드 제약은 호출부가 [`checks::check_*`](src/checks.rs)로 검사한다. [Audit 8 회귀 증거](../../docs/blueprint/audits/2026-11-25_view_model_checks.md).
- 두 안 비교의 `DiffItem`은 영향받는 담보 판을 `coverage_refs`, 근거 사슬의 진입점을 `refs`에 각각 하나 이상 둔다. 면책·제외처럼 금액이 없는 차이에도 적용한다. JSON Schema와 생성 디코더는 참조 형식과 어휘 정본의 차이 유형별 묶음을 검사한다. `unknown`과 `price_basis_diff`는 확인된 금액 없이 전송하고 미확인 상태를 나타내는 자리표시자를 담을 수 있다. Rust `PlanDiff`는 `PlanView`와 독립 `PlanDiffResponse` 양쪽에서 직렬화·역직렬화 시 공유 차이 검사를 적용한다. [Audit 9 회귀 증거](../../docs/blueprint/audits/2026-12-05_viewmodel_contract_gaps.md).
- 공유 TypeScript·Dart 디코더는 상태별 필드 제약과 배열 길이도 검사한다. Rust는 상태에 따라 생략하는 금액 필드의 명시적 `null`을 역직렬화에서 거부하고, `checks::check_*`에서 상태 제약과 참조 문법을 검사한다.
- 담보 상세·개인 시나리오·필요성 판단의 `dependency`는 보류 상태와 미확인 항목을 담는다. 제외된 계약 ID 목록은 인증된 `EvaluationResponse.dependency`의 합산 결론에 둔다. 공개 응답의 참조 그래프를 I12 시험에서 검사한다. [Audit 8 증거](../../docs/blueprint/audits/2026-11-25_snapshot_sensitivity_enum.md).
- PDF 좌표는 부동소수점으로 표현한다.
- `PremiumObservation`의 `raw_amount`와 `unknown_reason`은 생성 타입에서 선택 필드이고 `raw_amount`는 명시적 null도 받는다. `check_premium_observation`은 `observed`·`derived`에 금액을, 그 밖의 상태에 공백이 아닌 사유를 요구한다. 두 필드는 함께 둘 수 없으며 금액이 없는 관측은 비교 자격을 얻을 수 없다.
- `ContractSnapshot`의 담보 구성도 `insured_amount_krw`를 생략하거나 null로 둘 수 있고, 구성마다 `value_state`·`unknown_reason`을 기록한다. `check_contract_snapshot`은 `value_state`가 `observed`·`derived`이면 금액을 요구하고 사유를 금지하며, 그 밖의 상태에서는 금액을 금지하고 공백이 아닌 사유를 요구한다(`chk_contract_component_amount_matches_value_state`·`chk_contract_component_unknown_reason_matches_value_state`).
- 원시 조건은 문자열 값으로 보존한다. `not_disclosed` 등 미확인 값이 있으면 `missing_dimensions`에 `conditions` 또는 해당 조건 이름을 기록하고 비교에서 제외한다. 명시된 `not_applicable`은 확인된 해당 없음이다. 비교 호출은 관측과 독립적으로 등록된 기준의 필수 차원 목록을 `check_premium_observation_for_basis`에 전달한다.
- 공개 필요성 판단은 보류 상태와 공개 미확인 근거를 담는다. `user_assumption` 이유는 동일 요청의 `explicit_assumptions`에 있는 키를 `request_assumption_key`에 기록한다. 응답을 만들 때 `check_public_need_result`에 결과와 요청의 가정 맵을 넘겨 키의 존재와 이유별 근거를 검사한다.
- 스냅샷의 `special_conditions` 항목은 조건 코드 `kind`와 선택 담보·근거 참조를 담는다. `usage_counters` 항목은 `kind`와 0 이상의 정수 `count`를 담으며 이전 횟수 기록에 기준일·기간 기준·근거가 빠질 수 있다. 계산에는 세 항목이 모두 확인된 이력만 쓴다. [DEC-O12 S2](../../docs/decisions/DEC-O12.md).
- 가격 대상은 `product_ref`, `sales_config_ref`, `components`에 기록한다. 특정 담보 가격은 `coverage_ref`에 해당 담보를 지정하고, 상품·묶음 전체 가격은 구성으로 표현한다. `source_revision`은 원문 바이트의 `raw:sha256` 참조다. 원시 관측의 새 필드는 선택이며, 비교 자격에는 대상·가입금액·원문 판과 `source_as_of`를 포함하는 적용 기간이 필요하다. 적용 기간의 양 끝은 포함하며, 문서가 종료기한 없음을 명시하면 `effective_open_ended=true`를 쓴다.
- 묶음 유형(`package_binding`)이 정해졌지만 구성 또는 가입금액이 불완전하면 비교 자격과 무관하게 `missing_dimensions`에 `components`를 넣는다. `source_bundle`에 담보가 하나만 확인된 경우도 해당한다. 조건 열을 가리키는 `conditions.components`와 구분한다. 원문 관측액은 그대로 보존한다.
- 시각 필드는 어휘 정본의 이름만 쓴다: 02가 쓴 `valid_from`·`valid_to`는 폐기 별칭이라 `effective_from`·`effective_to`, 가격 기준일은 `source_as_of`. 모델 식별자 원문은 싣지 않고 `model_ref_hash`만 싣는다.
- 교차 필드 불변식은 `src/checks.rs`에서 검사한다: accepted ⇒ 검수 결정, `origin=fixture` ⇒ accepted 불가, 주장은 `object` 또는 `value` 하나, 가격 비교 자격의 조건(K13), 막힌 시나리오는 엔진 결과 없음, `explain`과 `display_status=confirmed`는 엔진 결과를 요구하고 explain 금액마다 출처가 있음, `display_status=confirmed`는 결정된 payout(undetermined 아님, payable이면 unknown 금액 아님)을, `not_applicable`은 not_payable payout을 요구함, `evaluation.release_id`는 결과가 echo한 `release_id`와 같음, 엔진 결과 모양(`payout`·`contract_effect`가 `eligibility`를 따르고 `kind`마다 그 kind의 필드만 있음), 릴리스에 속한 규칙의 `evidence_refs` 한 개 이상, 오류 클래스와 코드의 일치. DB 제약(T-CT-05)과 릴리스 빌더(T-KN-07)의 대체가 아니다.
- `cargo test -p onjeon-contracts`는 현재 엔진으로 규칙을 평가하고 `EvaluationResult`를 왕복 검증한다. rule-0.1 픽스처는 모든 결과에 `contract_effect.kind=none`을 반환한다. `rule_02_contract_effects_round_trip`은 rule-0.2 규칙을 로드하여 자격이 참·거짓·모름일 때 각각 `applies`·`none`·`undetermined`와 효과 필드를 검사한다. 규칙을 로드하거나 평가하지 못하면 시험이 실패한다. 공유 계약의 `contract_effect`는 이전 응답을 읽기 위한 선택 필드다. 생략은 엔진이 효과를 보고하지 않았음을 뜻하고, `kind=none`은 엔진이 효과 없음을 보고했음을 뜻한다. `legacy_evaluation_result_without_contract_effect_round_trips`가 생략된 응답의 왕복을 확인한다.

- 엔진 `0.2.2+snapshot-json-1`부터 `EvaluationResult`에 평가한 규칙의 `publication_state`를 기록한다. 공유 계약은 이전 응답을 위해 이 필드의 생략을 허용한다. 값이 있으면 `check_evaluation_result`는 `fixture_only`의 `release_id=null`과 `candidate`·`released`의 릴리스 ID를 검사하고, 릴리스에 속한(`release_id`가 있거나 candidate·released인) 규칙의 `evidence_refs`가 비어 있지 않은지 검사한다. 엔진 로더가 fixture_only에 빈 근거 목록을 허용하므로 스키마의 무조건 `minItems` 대신 이 조건을 검사한다. `publication_state`를 생략한 이전 엔진 빌드 결과는 두 조합을 검사할 수 없어 호환 경로로 통과시킨다(스키마 설명에 명시).

## TypeScript 문서 읽기

생성된 `codegen/generated/ts/index.ts`는 구조체마다 `parse<Type>(value: unknown)`을 제공한다. 저장소 루트에서 JSON을 읽고 `Assertion`으로 파싱하는 예는 다음과 같다.

```ts
import { parseAssertion } from "./packages/schemas/codegen/generated/ts";

const document: unknown = JSON.parse(body);
const assertion = parseAssertion(document);
```

JSON을 읽거나 새 릴리스 매니페스트를 만들 때 `parseReleaseManifest`를 호출한다. 파서는 구성원 ID와 선택 기준 릴리스 참조를 검증하고 매니페스트·구성원 객체·ID 배열을 복사해 동결한다. `ReleaseManifest`와 `ReleaseMembers`는 이 검증을 거친 값만 받는다. 공개 가격 관측도 `parsePremiumObservation`으로 만들며, 관측 객체와 조건 출처 맵은 파싱한 뒤 동결된다.

파서는 필수 키, 명시적 `null`의 허용 여부, 필드 타입과 어휘 값을 중첩 객체·배열·맵까지 검사한다. 배열 길이, 공유 `Krw` 범위와 상태별 필드 제약도 적용한다. 오류는 필드 경로를 포함한 `TypeError`다. 두 안 비교 참조와 가격 관측 참조의 정규식도 검사한다. 전체 필드 제약은 JSON Schema 문서 검증에서 적용한다. Rust의 `checks::check_*`는 교차 필드 불변식과 근거 참조를 검사한다. `as Assertion` 같은 타입 단언의 효력은 컴파일 시점에 한정된다. OpenAPI 전용 `ts-api` 인터페이스는 정적 타입이며 해당 구조체의 런타임 검증은 호출부가 담당한다.

## 화면 문구와 어휘 메타데이터

| 생성 패키지 | 화면 문구 | 과거 표기 | 수집 상태 매핑 | 차이 그룹 |
|---|---|---|---|---|
| Rust `onjeon_contracts` | `DisplayStatus::Hold.screen_ko()` | `DisplayStatus::Hold.deprecated_aliases()` | `HostAccess::Timeout.maps_to()` | `DiffType::NewWaiting.group()` |
| TypeScript `onjeon-contracts` | `DisplayStatusMetadata[status].screenKo` | `DisplayStatusMetadata[status].deprecatedAliases` | `HostAccessMetadata[access].mapsTo` | `DiffTypeMetadata[diff].group` |
| Dart `onjeon_contracts` | `DisplayStatus.hold.screenKo` | `DisplayStatus.hold.deprecatedAliases` | `HostAccess.timeout.mapsTo` | `DiffType.newWaiting.group` |

화면 문구가 `None` 또는 `null`이면 해당 값을 직접 표시하지 않는다. 과거 표기는 조회용이며 각 언어의 디코더는 정본 코드만 받는다. `DiffType`의 그룹 문구는 Rust와 Dart에서는 해당 `DiffGroup` 값에서, TypeScript에서는 `DiffGroupMetadata`에서 조회한다. 원문을 `archived`로 기록하려면 실제 보관 증거가 필요하다. [Audit 8 검사 증거](../../docs/blueprint/audits/2026-11-28_codegen_vocabulary_metadata.md).

## 버전과 호환 검사 (02 §5)

`python3 tools/vocab_check.py`는 Git 이력에 고정한 어휘 1.9.0 기준판과 대조한다. 기존 축·값의 삭제·개명·정의 변경을 거부하고 추가 변경에는 버전 상향을 요구한다. `--write`도 대조를 통과한 뒤 생성 문서를 쓴다. 기준 커밋이 없는 얕은 체크아웃에서는 전체 이력이 필요하다. CI는 PR 대상 커밋 또는 푸시 직전 커밋의 어휘를 `--additive-since`로 추가 대조한다. 새 브랜치의 첫 푸시는 `origin/main`과의 공통 조상을 대조한다.

어휘 1.9.1에서 공시 URL 접근을 원문 확보로 잘못 집계하던 `host_access.reachable.maps_to`를 `unqueried`로 정정했다. 이전 기준판과 대조할 때도 이 필드에만 정정을 적용한다. [Audit 9 결정](../../docs/decisions/audit9-acquisition-status-fetched-not-archived.md)

어휘 1.10.0은 `price_basis`와 별개인 `derivation_kind` 축(`none`, `rate_table_reproduction`, `period_total_over_count`, `annual_over_12`)을 추가한다. `PremiumObservation`의 `derivation` 구조와 함께 `result_krw`·입력 금액·횟수·반올림을 재현한다. `price_basis` 값은 늘리지 않았고 연납÷12는 `annual_over_12`로만 표시한다. [Audit 9 결정](../../docs/decisions/audit9-premium-derived-prices.md)

패키지 버전은 이 디렉터리 `Cargo.toml`의 `version`이고 태그는 `contracts-x.y.z`다. 깨지는 변경 = 필드 삭제·타입 변경·필수 ↔ 선택 변경·필수 필드 추가·enum 값 삭제·타입 삭제·**구버전 필드가 이미 읽는 축의 enum 값 추가**(major, `0.x`에서는 minor를 올려야 한다). 새 축·새 타입·선택 필드 추가와, 구버전 필드가 읽지 않는 축의 enum 값 추가는 patch 이상 버전을 올리면 된다(검사는 0.1.1 같은 patch 상향도 통과시키고, minor는 당연히 통과한다). 스키마가 바뀌었는데 버전이 그대로면 실패한다.

`check_compat.sh <prev_tag>`는 태그의 JSON Schema와 OpenAPI 타입(태그에 `openapi/`가 있을 때)을 새 스키마와 비교하고, 호환 변경이면 태그에 커밋된 Rust 생성물로 새 스키마에서 만든 최소 문서를 읽는다. 비교 모델은 계약 구조체와 API 컴포넌트·쿼리 구조체를 함께 담으므로, `json/` 스키마에는 없고 v1 응답 필드만 읽는 축(예: `SourceSummary.host_access`)도 "구버전 필드가 읽는 축"에 포함된다. `ONJ_COMPAT_ALL_CLIENTS=1`이면 태그에 커밋된 TypeScript 타입으로 같은 문서를 검사하고 Dart 생성물로 역직렬화한다. major 상향으로 선언한 깨지는 변경은 구조 비교에 기록하고 탐침을 건너뛴다. 구버전 필드가 읽는 축에 값이 추가되면 구조 비교가 `BREAKING enum value added to a referenced axis`로 보고하므로, 버전을 올리지 않으면 탐침 전에 실패하고 올리면 탐침을 건너뛴다. 탐침을 실행하는 호환 변경에서는 이전·새 어휘에 모두 있는 enum 값 중 새 어휘 순서의 첫 값을 쓰고, 이전 판에 없던 축은 새 어휘의 첫 값을 쓴다. 이 선택은 구버전 클라이언트가 무시하는 필드에 새 값을 넣지 않기 위한 것이지 새 값의 호환성 증거가 아니다. 생성 클라이언트는 알 수 없는 값을 거부한다.

CI는 전체 이력과 태그를 받아 `ONJ_REQUIRE_BASELINE=1 ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest`를 실행한다. `--latest`는 HEAD를 제외한 조상 중 버전이 가장 높은 `contracts-*` 태그를 고른다. 대상이 없으면 CI는 종료 코드 2로 실패한다. 태그 없는 로컬 이력에서는 `--selftest`로 필드 삭제 검출을 시험할 수 있다. 첫 기준판은 main 커밋 `0d45a936b10b914f5f661078c54cb666ea0f2b9d`의 `contracts-0.1.0`으로 정했다. 게시 절차와 검증 상태는 [Audit 9 결정](../../docs/decisions/audit9-contracts-baseline-version.md)에 기록한다.

탐침 크레이트는 공유 `CARGO_TARGET_DIR`(기본값 `target/compat-probe`)에서 동시 실행 파일이 충돌하지 않도록 실행마다 다른 이름(`compat_probe_<해시>`)을 사용한다. 태그 검사와 첫 릴리스 자체 시험은 작업 공간의 `Cargo.lock`에서 serde·serde_json과 전이 의존성의 버전·체크섬을 가져와 탐침 전용 잠금 파일을 만들고 `cargo run --locked`로 실행한다. 종료 코드는 0(호환 또는 자체 시험 통과), 1(비호환 또는 자체 시험 실패), 2(사용법·준비 오류)다. 잠금 파일이 없거나 탐침 잠금 파일을 갱신해야 할 때는 2를 반환한다.

어휘 1.12.0(T-CT-08)에서 `Amount`와 `CompareCell`에 `evidence_kind`·`applicability`를 필수화했다. 금액을 알 수 없을 때도 두 축을 보낸다. 이전 계약 0.1.0에서 누락을 허용한 필드가 필수가 되므로 호환되지 않는다. 이 변경은 차기 계약 0.2.0에 포함한다.

[DEC-D-15](../../docs/decisions/DEC-D-15.md)의 감리 대기 선택안을 로컬에서 검증한다. 약관·요약서·공시·사용자 입력은 금액의 출처 식별자와 구분한다. 요약서 근거는 `summary`와 `unverified`로 근거 영역에만 둔다. 큰 금액은 `checks::headline_amount_krw`가 출처가 `scenario:`이고 근거가 `terms`인 확인된 금액만 반환한다. 독립 설계 감리와 정본 변경 승인 여부는 이 시험과 별도다.

## 한계와 열린 항목

- 태그 호환 검사의 구조 비교·참조 축 판정은 T-CT-01의 JSON Schema와 OpenAPI 초안(`openapi/`, 태그에 있을 때)의 타입, 그리고 생성 클라이언트를 포함한다. 탐침 문서는 여전히 `json/` 루트에서만 만들므로 API 응답 봉투(예: `ProductListItem`)를 실제로 역직렬화하지는 않는다. 현재 OpenAPI 생성물의 빌드와 픽스처는 `build_check.sh`로 확인한다.
- Audit 7 검증에 사용한 체크아웃에는 `contracts-*` 태그가 없었다. 태그가 필요한 경로는 임시 저장소의 합성 태그로 검증했다.
- 02가 닫지 않은 것: `release_hash`와 `content_sha256`의 관계(스키마는 `content_sha256`만), `need_result.id`·`conclusion_id` 형식, `judged_by` 등의 값 집합. 임의로 정하지 않고 자리만 두었다(`scope_relation`의 값 집합은 어휘 1.6.0이 온톨로지 설계안 §13에서 가져와 닫았다).
- `PlanView`의 실행 계약은 BLUEPRINT §5.1과 이 패키지의 스키마를 따른다. 화면 설계서 §11의 예제와 `docs/blueprint/validation/screen/*.json`은 설계 검증용 사본이다.
- OpenAPI(T-CT-03), 오류 코드 표·분석 이벤트·도메인 이벤트(T-CT-04)는 이 과제에 없다. `ErrorResponse`는 형태만 정의한다.
- 픽스처는 시험 전용이다. 제품 코드에서 쓰지 않으며, `origin`이 있는 픽스처는 모두 `origin=fixture`이고 어느 것도 accepted가 아니다(예외 없음, `test_fixtures_are_marked_test_only`). 비교 자격(`comparison_eligible=true`)은 accepted를 요구하고 `origin=fixture`는 accepted일 수 없으므로, 그 경우는 파일로 두지 않고 Rust 시험이 `PremiumObservation.full.fixture.json`에서 메모리 안에서만 만든다. 비교 자격은 또한 `value_state=observed|derived`와 비어 있지 않은 `payment_cycle`·`comparison_basis_id`를 요구한다. 모순된 금액이나 납입주기·비교 기준이 없는 관측은 원시 관측으로 보존하되 비교에는 쓰지 않는다([Audit 10 증거](../../tools/evidence/audit10-premium-eligibility-check/README.md)).

### 어휘 승격 대기 축 (`x-onjeon-pending-axis`)

값의 출처는 02_구현계약(§1.2·§1.4·§1.5·§1.6·§1.7·§2.4·§4.2·§6.1)과 PREMIUM_DATA_CONTRACT·DATA_PIPELINE_CONTRACT다. 값 집합이 02에 없는 축(`judged_by`, `not_comparable_reason`, `line_kind`, `payment_cycle`)은 형식만 제한한다. 담당 과제는 [tasks.json](../../docs/blueprint/proposals/설계검토_결과/tasks.json)의 `vocabulary_axes`가 지정한다. `codegen/tests/test_schemas.py`(`Readme`)가 필드와 담당 과제를 대조한다. 대기 축은 14개, 필드 20개다.

| 축 | 쓰는 필드 | 담당 과제 |
|---|---|---|
| `blocked_reason` | `BlockedBy.reason`, `PublicBlockedBy.reason` | T-CT-09 |
| `chain_level` | `ChainStep.level` | T-CT-09 |
| `dependency_producer` | `ConclusionDependency.produced_by` | T-CT-09 |
| `dependency_state` | `DependencyInfo.dependency_state`, `DependencyStatus.dependency_state`, `PublicNeedDependency.dependency_state` | T-CT-09 |
| `detail_layer` | `DetailLayer.layer` | T-CT-09 |
| `judged_by` | `InputJudgement.judged_by`, `PublicInputJudgement.judged_by` | T-CT-09 |
| `line_kind` | `ViewLine.kind` | T-CT-09 |
| `not_comparable_reason` | `NotComparableReason.reason` | T-CT-09 |
| `overlap_state` | `PublicUnknownOverlap.state`, `UnknownOverlap.state` | T-CT-09 |
| `package_binding` | `PremiumObservation.package_binding` | T-CT-09 |
| `payment_cycle` | `PremiumObservation.payment_cycle` | T-CT-09 |
| `plan_tab` | `PlanView.tab` | T-CT-09 |
| `statement_kind` | `NeedReason.statement_kind`, `PublicNeedReason.statement_kind` | T-CT-09 |
| `value_kind` | `AssertionValue.value_kind` | T-CT-09 |

### 1.11.0에서 승격된 축 (Audit 7·8)

`ContractEffectResult.kind`는 `contract_effect_kind`, `effect`와 `conditional_effect`는 `contract_effect`를 참조한다. 계약 0.2.0의 세 필드는 생성 enum이며 엔진이 전송하는 기존 코드와 일치한다. 미등록 코드는 거부한다. [변경 범위](../../docs/decisions/DEC-CANON-AUDIT7-CONTRACT-EFFECT.md).

### 1.6.0에서 승격된 축 (T-CT-02)

어휘 1.6.0이 들어오면서 lint가 요구한 대로 아래 필드는 대기 문자열에서 `vocabulary.schema.json`의 `$ref`(닫힌 enum)로 바뀌었다. 세 언어 생성물에서 그 필드의 타입이 문자열에서 enum으로 바뀌고, 알 수 없는 값은 역직렬화 실패가 된다(1.5.0 때는 패턴만 맞으면 통과했다). 첫 기준판 `contracts-0.1.0`에는 이 변경이 포함된다. 1.6.0 전후의 비호환 변경은 [별도 구조 비교](../../tools/evidence/audit9-contracts-baseline-version/wire-diff.log)에 기록했다.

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

어휘 1.6.0의 나머지 새 축 `fact_kind`·`criterion_source_kind`는 이 패키지의 스키마에 해당 필드가 없다. T-DT-08에서 `DiscoveryManifest`와 `ExpectedDocument`가 기존 `doc_role` 축을 참조한다.

- **정규식에 박힌 닫힌 집합.** `ErrorResponse.code`의 구역 2자(`CT|DT|KN|TW|PS|AP|OP`)와 클래스 글자(`VANSLUXT`)는 어휘 축이 아니라 패턴 안의 닫힌 목록이다. 클래스 글자와 `error_class` 낱말의 대응은 위 표대로 `checks.rs`에 있고, 구역 목록과 오류 코드 표는 T-CT-04가 흡수해야 한다.
- `PublicIdentifier`·`PublicText`·`CriteriaReleaseId`의 제약은 생성 타입과 파서에서 검사한다. **생성 타입은 필드 구조를 검사한다.** 스키마 시험용 `validate.py`는 `pattern`·`minimum`·`maximum`·`minItems`와 조건 제약을 검사한다. 필수이면서 null을 허용하는 키(`release_id` 등)는 Rust(`deserialize_with = "Option::deserialize"`)와 TypeScript(필수 속성)가 키 부재를 거부하고, Dart `fromJson`은 부재와 null을 구분하지 않는다.
