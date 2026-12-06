# Audit 9 결정 · 시나리오 계산 오류의 처리

2026-12-06 가역 결정. 공개 시나리오와 개인 평가의 담보별 계산에 같은 정책을 적용한다.

## 엔진에서 결과를 확정할 수 있는 경우

`all`의 자식에 거짓이 있으면 거짓, `any`의 자식에 참이 있으면 참이다. 모든 자식을 평가해 흡수한 오류도 trace에 남긴다. 확정 자식이 없고 오류가 있으면 식 순서상 첫 오류를 전파한다. `if`는 선택된 가지의 오류를 전파한다. 조건이 미정이면 한 가지만 실패할 때는 모름으로, 두 가지 모두 실패할 때는 첫 오류로 처리한다.

자격이 거짓이면 금액을 평가하지 않는다. 자격 미정에서 금액 계산이 실패하면 `undetermined`와 `conditional_amount.kind=unknown`을 반환하며 자격의 `missing_inputs`를 보존한다. 자격이 참이면 금액이 필요하므로 계산 오류를 전파한다. 이 규칙은 엔진의 두 DSL 버전에 적용한다.

## 필수 계산이 실패한 경우

| 원인 | HTTP | 소비자 응답 |
|---|---|---|
| 요청의 날짜 형식·지원 연도·입력 타입 또는 직접 입력 간 제약 위반 | 400 | `ErrorResponse`의 `error_class=validation`, `code=ONJ-TW-V-013`, `message_key=err.invalid_evaluation_input` |
| 유효한 날짜로 시작한 필수 날짜 계산이 1900~2199년을 벗어남 | 200 | `ScenarioResult.result_code=ONJ-TW-U-011`, `display_status=hold`, `blocked_by=[]`. 엔진이 반환한 지급 판정이 없어 `evaluation`을 생략한다 |
| 유효한 입력에서 필수 금액 계산 오버플로, 규칙이 만든 잘못된 값 또는 엔진 내부 결함 | 500 | `ErrorResponse`의 `error_class=internal`, `code=ONJ-TW-X-012`, `message_key=err.engine_evaluation_failed` |

400·500 응답은 모두 `retryable=false`와 호출자의 요청 `trace_id`를 싣는다. 공개 응답은 `ScenarioResult`를 직접 반환하고 개인 응답은 담보별로 `results[].result`에 싣는다. 오류 코드와 문구 키는 [오류 카탈로그](../../packages/schemas/errors.json)에 등록한다.

빈 배열의 확인 여부는 릴리스에 고정된 규칙이 해당 입력을 `class_money_list`로 선언한 경우에만 해석한다. 날짜 등 스칼라 입력에 요청자가 보낸 `[]`는 타입 오류로 400을 반환한다.

입력 단계가 판정에 쓰는 날짜도 출처에 따라 처리한다. 어댑터는 규칙의 `as_of_fact`, `anchor_fact`, `dates_facts` 선언에서 사실 이름을 가져와 입력 단계에 넘길 날짜를 검사한다. 규칙의 DSL 입력 목록에 없는 날짜도 같은 검사를 받는다. 채택된 요청 날짜가 잘못됐으면 400, 서버 검증값이 그 날짜를 덮어썼고 그 값이 잘못됐으면 500이다. 진단 코드가 없으면 온톨로지 판정은 기준일을 읽기 전에 모름을 반환한다.

### 역순 날짜의 귀속

`days_between`의 시작일이 종료일보다 늦으면 두 피연산자를 본다. 둘 다 직접 입력 또는 리터럴이고 적어도 하나가 요청에서 실제로 채택된 직접 입력이면 400이다. 시작일·종료일이 모두 리터럴이거나 한쪽이라도 규칙에서 계산한 식이면 500이다. 예를 들어 입력이 없는 규칙에서 상수 날짜에 하루를 더한 뒤 원래 날짜까지의 일수를 구하면 규칙 결함이다. 다른 요청 필드의 유무는 이 판단에 영향을 주지 않는다.

엔진은 위 제약을 위반한 직접 입력 이름을 오류에 싣는다. 어댑터는 일반 사실·가정·확인 입력의 우선순위를 적용한 뒤, 서버 검증값·입력 단계 판정·컨텍스트의 계약일로 덮인 필드를 요청 귀속에서 제외한다. 같은 기준을 기념일 구간의 순서, 음수 개수, 비례 계산의 분자·분모 제약에도 적용한다.

## 선택 이유와 재검토 조건

첫 오류에서 중단하면 이미 확정된 면책이나 지급 조건도 자식 순서에 따라 사라진다. 모든 실패를 모름으로 흡수하면 자격이 확정된 건의 금액 오버플로까지 정상적인 판단 보류로 보인다. 결과에 필요한 계산인지 먼저 판단하고, 필수 계산의 실패에만 위 응답 정책을 적용한다. 검수된 약관이 계산 실패에 별도 지급 의미를 부여하면 이 결정을 재검토한다.

## 검증 범위

[어댑터 통합 시험](../../services/scenario-api/tests/scenario.rs)은 릴리스에 고정한 시험 규칙을 두 계산 진입점으로 실행해 HTTP 상태, 직렬화한 본문, 요청별 trace ID를 확인한다. [OpenAPI 시험](../../packages/schemas/codegen/tests/test_openapi.py)은 같은 본문 픽스처를 각 POST의 200·400·500 응답 스키마에 대조한다. 엔진 회귀 시험은 결정적인 논리 자식의 순서, 미정 가지, 자격 미정 시 금액 오류, 역순 날짜의 경로와 직접 입력 이름을 검사한다. HTTP 라우팅과 제품 완료 기준 P08·P14는 별도 범위다.

작업 트리에서 `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api`로 단위 시험 1개와 통합 시험 9개가 통과했다. 두 진입점에서 스칼라에 보낸 빈 배열, 입력 단계 날짜의 형식·타입 오류, 서버 검증 날짜가 요청값을 덮어쓴 경우의 응답 본문을 확인했다. 같은 픽스처를 두 OpenAPI 응답에 대조하는 시험은 `python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_openapi.py -k calculation_http_responses`로 재실행할 수 있다. 작업 공간 회귀 결과와 세 언어 계약 빌드는 [공유 계약 검증 기록](../../packages/schemas/codegen/evidence/EVIDENCE.md)에 있다.
