# Audit 9 공개·개인 공유 계약 경계

노드 `audit9-public-private-type-leaks` · 기준 커밋 `a432f9bd` · 실행일 2026-12-05 KST.

| 감사 지적 | 계약과 회귀 증거 |
|---|---|
| 공개 담보 상세의 개인 계약 의존 필드 | `CoverageDetail`의 줄에서 `dependency`를 제거했다. JSON Schema는 해당 키를 거부한다. Rust·TypeScript·Dart 클라이언트는 알 수 없는 필드를 건너뛰므로 다시 내보낸 공개 응답에 의존 정보가 없다. 개인 `ScenarioResult`의 제외 계약은 왕복으로 보존했다. |
| 릴리스 구성원 ID에 개인 영역 접두어 허용 | 구성원 ID 목록 10개가 K8의 `contract:`·`person:`·`upload:`·`del:`·`consent:`·`assume:`를 거부한다. 대소문자가 섞이거나 다른 네임스페이스 안에 나타나도 거부한다. 정상 공개 ID의 왕복을 확인했다. |
| 스냅샷 민감도가 공개·유전 범주를 허용 | 생성된 계약 타입이 `private_policy`와 `private_health`를 받으며 `public_product`와 `genetic_private`를 거부한다. |
| 스냅샷 조건·사용 이력이 임의 JSON을 허용 | 조건은 `kind`와 선택 담보·근거 참조를 갖는다. 사용 기록은 `kind`와 0 이상의 정수 `count`가 필요하고 기준일·기간 산정 기준·근거를 담을 수 있다. 빈 배열과 기존 형태인 `{kind, count}`가 왕복한다. 계산용 이력은 DEC-O12 S2의 검증 조건을 따른다. |
| 공개 가격 관측이 개인 가격 근거를 허용 | 생성된 `PremiumObservation`은 `illustrative`와 `table_derived`를 받으며 `contract_observed`와 `quoted`를 거부한다. 전체 가격 근거 어휘는 개인 계약 등 기존 사용처에서 사용할 수 있다. |

기준 커밋과 변경된 JSON Schema를 Draft 2020-12 검증기로 대조했다. 공개 의존 필드, 중첩된 대문자 개인 구성원 ID, 허용 밖 민감도 두 값, 임의 조건·사용 기록, 개인 가격 근거 두 값의 합성 입력 8개가 기준에서 통과하고 변경 뒤 실패했다. 회귀 시험은 정본 어휘에서 따로 생성된 두 계약 타입과 허용 자료의 왕복도 확인한다. [JSON Schema 시험](../../../packages/schemas/codegen/tests/test_schemas.py) · [Rust 시험](../../../packages/schemas/src/tests.rs) · [TypeScript 시험](../../../packages/schemas/codegen/tests/ts_roundtrip.cjs) · [Dart 시험](../../../packages/schemas/codegen/tests/dart_roundtrip.dart).

호환 검사기의 작업 전후 구조 비교는 공개 필드 삭제와 입력 범위 축소를 호환성이 깨지는 변경으로 보고했다. 이 체크아웃에는 앞선 `contracts-*` 태그가 없어 태그 비교 경로는 합성 태그로 검증했다.

공유 계약의 Rust·TypeScript·Dart 빌드 및 픽스처 검사와 코드 생성 Python 시험 162개가 통과했다. 갱신된 증거에 대해 `cargo test --all --locked --offline`을 다시 실행해 575개가 통과하고 기존 픽스처 재생성 시험 1개가 제외됐다. 도구 Python 시험은 1,908개를 실행해 1,902개가 통과하고 기존 선택 시험 6개를 건너뛰었다. 실행기 Python 시험 84개, 순서 보존 Cargo 시험 2개, 시나리오 API 4개, 온톨로지 실행기 4개, Compose 정적 시험 41개도 통과했다. Docker Compose가 없어 실제 기동 시험은 건너뛰었다. [공유 계약 명령 및 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md).

## 재검토 1차

- 기준 커밋 `00fd73f1`의 공개 OpenAPI 두 응답을 Draft 2020-12 검증기로 읽었을 때 합성 `contract:` 제외 목록이 통과했다. 변경 후에는 각 200 응답의 참조를 따라가면 해당 입력을 거부하고 정상 응답을 받는다. `PublicScenarioResult`는 개인 의존 정보 없이 평가와 보류를 표현한다. `PublicNeedResult`는 공개 보류 상태와 미확인 근거를 유지하며 개인 사실 의존 기록과 저장된 가정 참조를 제외한다. 개인 결과의 제외 계약은 왕복된다. 시나리오 어댑터의 공개 반환 타입도 갱신했다. 지정 경로 밖의 Rust 연산 표는 기존 응답 계열 이름을 사용하며, 실제 공개 본문 타입은 OpenAPI의 응답 참조에서 확인한다. [OpenAPI 회귀 시험](../../../packages/schemas/codegen/tests/test_openapi.py) · [시나리오 어댑터 시험](../../../services/scenario-api/tests/scenario.rs)
- 같은 기준의 TypeScript 클라이언트에서는 합성 `person:` 기준 릴리스 참조와 파싱 뒤 배열에 넣은 ID가 모두 직렬화됐다. 생성된 클라이언트는 정상·생략 참조를 왕복하고, 형식에 맞지 않는 참조를 거부한다. TypeScript는 검증된 식별자 타입을 사용하며 파싱한 구성원 배열과 객체를 동결한다. 매니페스트에서 구성원 객체를 교체하거나 배열 항목을 쓰려는 시도와 원본 입력 배열을 변경한 뒤의 직렬화 결과를 검사했다. Dart는 수동 생성한 참조도 직렬화할 때 검증한다. [TypeScript 회귀 시험](../../../packages/schemas/codegen/tests/ts_roundtrip.cjs) · [Dart 회귀 시험](../../../packages/schemas/codegen/tests/dart_roundtrip.dart) · [Rust 회귀 시험](../../../packages/schemas/src/tests.rs)

재검토의 공유 계약 빌드와 Python 코드 생성 시험 166개가 통과했다. 증거 갱신 뒤 작업 공간 Cargo 시험은 577개 통과, 기존 픽스처 재생성 시험 1개 제외였다. 도구 Python은 1,902개 통과와 기존 선택 시험 6개 제외, 실행기 검증은 84개 통과였다. 시나리오 어댑터 4개, 순서 보존 2개, 온톨로지 실행기 4개, 스켈레톤 기능을 켠 API 계약 17개, Compose 정적 검사 41개와 원장 검사도 통과했다. Docker Compose 실행 환경이 없어 실제 기동은 확인하지 못했다. [공유 계약 명령 및 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

## 재검토 2차

- TypeScript 5.9.3으로 기준 커밋 `b3ab8528`의 타입을 시험했다. 개인 의존성이 있는 줄을 공개 담보 상세에 넣고, 검증된 ID 배열을 `string[]` 별칭으로 바꾼 뒤 매니페스트에 넣는 할당이 모두 통과했다. 변경된 타입은 두 할당을 거부한다. `parseReleaseManifest`로 생성하면 원본 배열에 개인 ID를 넣어도 직렬화 결과에는 검증 시점의 목록만 남는다. [타입 회귀 시험](../../../packages/schemas/codegen/ts_fixtures.py) · [직렬화 시험](../../../packages/schemas/codegen/tests/ts_roundtrip.cjs)
- Draft 2020-12 검증으로 공개 시나리오의 보류 결론·입력명·설명 템플릿·엔진 식별자와 공개 필요성 판단의 판단 입력에 합성 개인 ID를 넣었다. 기준 커밋에서 통과한 입력을 변경된 계약은 거부한다. 개인 시나리오의 기존 결론 식별자는 왕복으로 보존한다. [OpenAPI 검증](../../../packages/schemas/codegen/tests/test_openapi.py) · [Rust 왕복 검증](../../../packages/schemas/src/tests.rs)
- `user_assumption` 이유에 `request_assumption_key`를 요구한다. `check_public_need_result`는 같은 요청의 `explicit_assumptions`에 키가 있는지 확인하고 사실·기준 평가·계산·미확인 이유의 근거도 검사한다. [요청 가정 검사](../../../packages/schemas/src/view_model_tests.rs)
- 두 공개 POST의 Rust 연산 표에 OpenAPI 200 본문의 타입 이름을 생성하는 변경을 검증용 복사본에서 시험했다. 본 작업 트리에서는 허용 경로 밖의 Rust 연산 표가 기존 응답 계열 이름을 사용해 생성물 최신성 검사가 실패했다.

검증용 복사본에서 작업 공간 Cargo 시험 579개가 통과했고 기존 픽스처 재생성 시험 1개를 건너뛰었다. 세 언어 계약 빌드, TypeScript 런타임 시험 35개, Python 코드 생성 시험 167개와 스켈레톤 기능을 켠 API 계약 시험 17개도 통과했다. 본 작업 트리에서는 생성된 Rust 연산 표의 최신성 검사만 실패했다. 시나리오 어댑터 4개, 순서 보존 2개, 온톨로지 실행기 4개, 실행기 검증 84개, Compose 정적 검사 41개와 원장 검사도 통과했다. 도구 Python은 1,902개가 통과하고 기존 선택 시험 6개를 건너뛰었다. Docker Compose가 없어 실제 기동은 검사하지 못했다. [공유 계약 명령 및 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

## 재검토 3차

Rust 연산 표의 두 공개 연산에는 기존 응답 계열 이름인 `ScenarioResult`와 `NeedResult`를 생성한다. OpenAPI 200 본문과 TypeScript·Dart 연산 표는 `PublicScenarioResult`와 `PublicNeedResult`를 사용한다. 회귀 시험은 각 연산의 본문 타입과 세 언어의 응답 이름을 대조한다. `gen.sh --check`는 본 작업 트리에서 생성물 31개를 확인했다. [연산 표 시험](../../../packages/schemas/codegen/tests/test_openapi.py)

본 작업 트리에서 Rust·TypeScript·Dart 계약 빌드와 세 언어를 활성화한 코드 생성 Python 시험 167개가 통과했다. 증거 갱신 후 `cargo test --all --locked --offline`은 579개가 통과하고 픽스처 재생성 시험 1개를 건너뛰었다. 도구 Python은 1,902개가 통과하고 선택 시험 6개를 건너뛰었다. 시나리오 어댑터 4개, 순서 보존 2개, 온톨로지 실행기 4개, 실행기 검증 84개, 스켈레톤 기능을 켠 API 계약 17개와 Compose 정적 검사 41개가 통과했다. Docker Compose 기동 환경이 없어 실제 기동은 확인하지 못했다. [공유 계약 명령 및 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

## 재검토 4차

- TypeScript 5.9.3의 엄격한 검사에서 기준 커밋 `35161d2b`는 `CoverageDetail.layers[].lines`를 `Omit<ViewLine, "dependency">[]` 별칭에 할당하는 코드가 컴파일됐고, 별칭으로 추가한 합성 계약 ID가 JSON에 실렸다. 갱신된 타입은 이 할당을 거부한다. 파서는 층 배열, 줄 배열, 각 층과 줄을 복사하고 동결한다. 런타임 시험은 별칭으로 줄 추가·대입, 의존 필드 추가, 층 교체를 시도한 뒤 직렬화 결과를 대조한다. [TypeScript 타입 시험](../../../packages/schemas/codegen/ts_fixtures.py) · [직렬화 시험](../../../packages/schemas/codegen/tests/ts_roundtrip.cjs)
- 공개 시나리오의 `PublicEvaluationResult`는 근거·누락 입력·수치 계산 경로·trace 위치와 연산 및 결과에서 K8 개인 네임스페이스를 거부한다. trace 결과는 공백과 줄바꿈을 담을 수 있다. Draft 2020-12 검증으로 기준에서 허용되던 합성 입력 6개가 변경 뒤 거부되는 것을 대조했다. Rust 어댑터는 엔진 trace에 개인 ID가 있으면 공개 응답 생성 중 오류를 반환한다. 개인 평가에서는 동일 trace의 왕복을 확인했다. [OpenAPI 시험](../../../packages/schemas/codegen/tests/test_openapi.py) · [시나리오 어댑터 시험](../../../services/scenario-api/tests/scenario.rs)
- 공개 가격 관측의 상품, 비교 기준, 조건 출처에 검증된 공개 식별자를 사용한다. 동일한 Draft 2020-12 검증으로 변경 전 허용된 슬롯 3개를 대조했고 Rust·TypeScript·Dart 왕복 시험에서 개인 접두어 거부 및 정상 공개 가격 관측의 보존을 확인했다. TypeScript 시험은 파싱한 관측과 조건 출처 맵의 별칭으로 참조를 바꾸려 해도 직렬화 결과가 유지되는지 검사한다. [스키마 시험](../../../packages/schemas/codegen/tests/test_schemas.py) · [Rust 시험](../../../packages/schemas/src/tests.rs) · [TypeScript 시험](../../../packages/schemas/codegen/tests/ts_roundtrip.cjs) · [Dart 시험](../../../packages/schemas/codegen/tests/dart_roundtrip.dart)
- Rust 생성기에서 공개 응답 이름을 개인 응답 이름으로 치환하던 코드를 제거했다. 생성한 Rust 연산 표를 컴파일해 공개·개인 연산 네 개의 응답 이름을 확인했다. OpenAPI 회귀 시험에서 두 공개 POST의 메타데이터로 선택한 스키마가 정상 응답을 받고 제외 계약이 담긴 응답을 거부했다. 작업 트리에 포함된 `packages/api-types/src/generated/operations.rs`는 노드의 수정 허용 경로 밖에 있다. 이 파일을 갱신하기 전에는 두 공개 POST의 Rust 메타데이터가 개인 응답 이름을 반환한다. [OpenAPI 시험](../../../packages/schemas/codegen/tests/test_openapi.py) · [Rust 생성물 차이](../../../tools/evidence/audit9-public-private-type-leaks/fix-round4/rust-operation-metadata.patch)

재실행에서 Rust 컴파일, TypeScript 5.9.3 타입 검사와 런타임 시험 38개, Dart 3.13.5 분석·왕복과 시나리오 어댑터 시험 4개가 통과했다. 전체 계약 빌드 명령은 Rust 연산 표의 최신성 검사에서 실패했다. 코드 생성 Python 시험 168개 중 165개가 통과했고, 나머지 세 검사는 Rust 연산 표와 검증 증거의 스키마 해시가 이전 상태여서 실패했다. 작업 공간 Cargo 시험은 577개 통과, 4개 실패, 1개 제외였다. 실패한 네 검사는 같은 연산 표와 증거의 최신성을 검사한다. 도구 Python 시험은 1,902개가 통과했고 기존 선택 시험 6개를 건너뛰었다. 실행기 검증 84개, 순서 보존 2개, 온톨로지 실행기 4개와 Compose 정적 검사 41개도 통과했다. Docker Compose가 없어 실제 기동 시험은 실행하지 않았다.

기준 커밋과의 스키마 구조 비교는 공개 시나리오의 평가 타입과 가격 관측의 세 참조 타입 변경을 호환성이 깨지는 변경으로 보고했다. 이전 계약 릴리스 태그는 이 체크아웃에 없다. [호환 검사 기록](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

## 재검토 5차

`gen.sh --check`의 유일한 불일치는 Rust 연산 표의 두 응답 이름이었다. 이 노드의 허용 경로에서 Rust 생성기의 기존 응답 계열 이름 `ScenarioResult`와 `NeedResult`를 복원했다. OpenAPI의 200 응답 및 TypeScript·Dart 연산 표는 공개 타입 `PublicScenarioResult`와 `PublicNeedResult`를 계속 사용한다. OpenAPI 회귀 시험은 연산별 타입과 응답 이름을 대조하고, 실제 공개 200 스키마에서 `excluded_contracts`가 포함된 응답을 거부하는지 확인한다. `gen.sh --check`는 생성물 31개의 일치를, OpenAPI 시험은 43개의 통과를 확인했다. [OpenAPI 회귀 시험](../../../packages/schemas/codegen/tests/test_openapi.py)

2026-12-06 KST에 Rust·TypeScript·Dart 계약 빌드 및 왕복과 Python 코드 생성 시험 168개가 통과했다. 증거 갱신 뒤 작업 트리의 `target/`에서 `cargo test --all --locked --offline`을 실행해 581개가 통과하고 기존 픽스처 재생성 시험 1개를 건너뛰었다. 도구 Python 시험은 1,908개 중 1,902개가 통과했고 선택 시험 6개를 건너뛰었다. 실행기 검증 84개, 순서 보존 2개, 시나리오 어댑터 5개, 온톨로지 실행기 4개, 스켈레톤 기능을 켠 Rust API 계약 17개, Compose 정적 검사 41개도 통과했다. Docker Compose 기동 환경과 이전 계약 릴리스 태그는 없었다. [공유 계약 명령 및 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

공유 계약의 합성 자료 검증은 I11·I12와 P20에 대한 부분 증거다. 서비스의 공개·개인 경로 연결, 로그·분석·외부 AI 누출 검증과 실제 자료의 동의·삭제 시험은 09 대응표의 출시 증거를 따른다. [BLUEPRINT §8](../../BLUEPRINT.md#8-설계-불변식) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
