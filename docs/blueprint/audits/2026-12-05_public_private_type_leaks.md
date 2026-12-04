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

공유 계약의 합성 자료 검증은 I11·I12와 P20에 대한 부분 증거다. 서비스의 공개·개인 경로 연결, 로그·분석·외부 AI 누출 검증과 실제 자료의 동의·삭제 시험은 09 대응표의 출시 증거를 따른다. [BLUEPRINT §8](../../BLUEPRINT.md#8-설계-불변식) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
