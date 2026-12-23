# Audit 9 TypeScript API 응답 역직렬화

Audit 8에서 추가한 공유 계약 `ts` 파서는 문서에서 어휘 값을 검사하고 있었다. OpenAPI 전용 `ts-api` 구조체에는 인터페이스만 있었으므로 `Response.json()`으로 읽은 상품 목록 등의 어휘 값은 검사할 수 없었다. 이번 변경은 OpenAPI 전용 구조체에 `parse<Type>(value: unknown)`를 생성한다. 공개 진입점은 기본 구조체 파서 88개를 제공하고, 예약 구조체 파서 4개는 `skeleton.ts`에서 제공한다. 중첩 공유 계약과 enum 해석은 기존 공유 파서를 호출한다. [Audit 8 공유 계약 검증](2026-11-28_ts_runtime_enum_reject.md) · [OpenAPI 사용 안내](../../../packages/schemas/openapi/README.md)

`ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh`가 생성물 33개와 세 언어 계약·API 빌드를 확인했다. Node에서 공유 계약 26건과 OpenAPI 13건이 모두 통과했다. [실행 로그](../../../packages/schemas/codegen/evidence/build_check.log)

| 회귀 검증 | 관측 결과 |
|---|---|
| 유효한 입력 | 기존 OpenAPI 픽스처 8개를 공개 진입점으로 해석한 결과가 원본 JSON과 일치했다 |
| 미등록 enum | `ListProductsQuery.sale_status`, `ProductListResponse.items[0].sale_status`, `EvaluationResponse.results[0].result.result_state.usage_restriction`에 미등록 값을 넣었을 때 해당 경로를 보고하고 거부했다 |
| 구조체 호환 | 관제 목록의 `release_id: null`을 허용하고 키 생략을 거부했다. 추가 필드를 가진 응답도 읽었다 |
| 진입점 | 모든 기본 연산의 요청·응답·쿼리 구조체에 파서가 있다. 예약 연산의 파서는 별도 진입점에만 있고 잘못된 필드 타입을 거부했다 |

컴파일한 임시 복사본에서 상품 항목의 판매 상태를 어휘 파서 대신 문자열 판독기로 읽게 바꾸자, 미등록 판매 상태를 거부해야 하는 시험이 예외 누락으로 실패했다. [Node 회귀 시험](../../../packages/schemas/codegen/tests/ts_api_roundtrip.cjs)

웹의 HTTP 응답 연결과 사용자 화면은 개발 대기다. 첫 출시의 상품 분모 공개와 실제 상품의 계산·화면 검증은 P01·P08의 완료 증거로 판정한다. [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)
