# Decision: `all`/`any` evaluate every child with `?` (`eval.rs:346-358`), so `all([false, <date overflow>])` re

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-06 18:59 KST); reversible.

**Decision:** 결과에 영향을 줄 수 없는 오류만 흡수하고 trace에 남긴다. all은 false가 하나라도 있으면 false, any는 true가 하나라도 있으면 true다. 자식 순서는 무관하며, 결론을 확정할 자식이 없고 오류가 있으면 첫 오류를 반환한다. if 조건이 미정이고 한쪽 가지만 실패하면 결과는 unknown이다. 선택된 가지가 실패하거나 양쪽 모두 실패하면 오류를 반환한다. 자격이 미정일 때 금액 계산이 실패하면 undetermined와 conditional_amount=unknown을 반환하고 자격의 missing_inputs를 보존한다. 자격이 거짓이면 금액 계산을 건너뛰고, 참이면 금액 오류를 전파한다. API에서는 잘못된 요청 입력을 HTTP 400·validation으로, 지원 범위를 벗어난 날짜 계산을 기존 ONJ-TW-U-011의 HTTP 200·판단 불가로 전달한다. 유효한 입력과 지원 규칙에서 발생한 필수 계산의 산술 오버플로·엔진 내부 결함은 HTTP 500 ErrorResponse로 전달한다. 이때 error_class=internal, code=ONJ-TW-X-012(신규), message_key=err.engine_evaluation_failed, retryable=false와 요청의 trace_id를 사용한다.

**Why:** 현재 eval.rs에는 이 평가 정책이 이미 구현돼 있다. 저장소의 Audit 6 회귀 로그와 캐시된 시험 바이너리에서 all_any_errors 11개, unknown_branch_errors 8개, soundness 10개의 통과를 확인했다. 공개·개인 계산 OpenAPI 양쪽의 500 응답이 공통 ErrorResponse를 참조하고, 제안한 오류 본문이 해당 스키마를 통과함도 확인했다. 남은 구현은 errors.json의 신규 코드 등록과 services/scenario-api/src/lib.rs:158에서 반환하는 ScenarioError::Evaluation의 API 매핑 및 계약 시험이다. 09의 P08·P14 완료 판정은 열려 있다.

**Options:** ['첫 오류에서 즉시 중단하면 all([false, 날짜 범위 오류])처럼 이미 확정된 결론도 사라진다.', '모든 오류를 unknown으로 바꾸면 자격이 참인 규칙의 금액 오버플로까지 정상적인 판단 보류로 표시된다.', '결론에 필요한 오류만 전파하면 확정 가능한 결과를 보존하면서 입력 부족과 엔진 결함을 구분할 수 있다. 이 방식을 채택한다.']

**Revisit if:** 검수된 약관이 현재의 계산 실패에 별도 지급 의미를 부여하거나, 공개·개인 API 계약 시험에서 입력 검증 실패·지원 범위 초과·엔진 내부 결함을 구분할 수 없음이 확인될 때 재검토한다.
