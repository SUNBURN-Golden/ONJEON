# Audit 9 공개·개인 공유 계약 경계

`audit9-public-private-type-leaks` 후속 통합 기록. 공개·개인 계약 경계를 생성 코드와 합성 사례로 대조한다.

| 감사 지적 | 계약과 회귀 증거 |
|---|---|
| 공개 담보 상세의 의존 정보 | 공개 줄은 보류 상태와 공개 미확인 항목을 담는다. 개인 계약 제외 목록은 인증된 `EvaluationResponse.dependency`에만 있다. 공개 응답 그래프에 개인 계약 타입이 없음을 확인한다. |
| 공개 계산의 의존 정보 | OpenAPI와 Rust·TypeScript·Dart 연산 표는 `PublicScenarioResult`·`PublicNeedResult`를 사용한다. 공개 계산의 근거·입력명·보류 결론·연산 경로·trace에서 개인 네임스페이스를 거부한다. 같은 요청의 명시적 가정은 `request_assumption_key`로 대조한다. |
| 릴리스 구성원 ID에 개인 영역 접두어 허용 | 구성원 ID 목록 10개가 K8의 `contract:`·`person:`·`upload:`·`del:`·`consent:`·`assume:`를 거부한다. 대소문자가 섞이거나 다른 네임스페이스 안에 나타나도 거부한다. 정상 공개 ID의 왕복을 확인했다. |
| 스냅샷 민감도가 공개·유전 범주를 허용 | 생성된 계약 타입이 `private_policy`와 `private_health`를 받으며 `public_product`와 `genetic_private`를 거부한다. |
| 스냅샷 조건·사용 이력이 임의 JSON을 허용 | 조건은 `kind`와 선택 담보·근거 참조를 갖는다. 사용 기록은 `kind`와 0 이상의 정수 `count`가 필요하고 기준일·기간 산정 기준·근거를 담을 수 있다. 빈 배열과 기존 형태인 `{kind, count}`가 왕복한다. 계산용 이력은 DEC-O12 S2의 검증 조건을 따른다. |
| 공개 가격 관측이 개인 가격 근거를 허용 | 생성된 `PremiumObservation`은 `illustrative`와 `table_derived`를 받으며 `contract_observed`와 `quoted`를 거부한다. 전체 가격 근거 어휘는 개인 계약 등 기존 사용처에서 사용할 수 있다. |

[OpenAPI 회귀](../../../packages/schemas/codegen/tests/test_openapi.py) · [Rust 공유 계약](../../../packages/schemas/src/tests.rs) · [시나리오 어댑터](../../../services/scenario-api/tests/scenario.rs) · [공유 계약 실행 기록](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

공유 계약의 합성 검증은 I11·I12와 P20의 부분 증거다. 로그·분석 전송, 저장 권한, 실제 서비스 경계와 복구 절차는 별도 검증한다.
