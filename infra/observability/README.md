# 로컬 차단 상태 계측

`Rehearsal::metric`은 OpenTelemetry OTLP JSON 게이지 하나만 생성한다. `onjeon.circuit.open`의 값은 정상 0, 중단 1이다. 시간과 값 외에는 요청에서 어떤 필드도 복사하지 않는다. 리소스, 사용자 속성, 경로, 오류 본문과 문서 원문은 버린다. 시험은 모든 필드와 값을 `open.otlp.json`과 대조한다.

제품 분석에는 `packages/schemas/analytics-events.json`을 적용한다. 이 연습은 기기 분석을 수집하거나 네트워크로 전송하지 않는다. 실제 수집기 기동과 §52.4 전체 운영 지표 검증은 남아 있다.
