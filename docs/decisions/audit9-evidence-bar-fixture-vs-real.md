# Decision: 09 cites `historical_fixture` results (r26 21/21, flagged `is_service_evidence:false` at `tasks.json

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-01 13:11 KST); reversible.

**Decision:** P06·P07·P08·P10은 모두 open으로 유지한다. P06은 D-02 충족 후 실제 공시 근거에 대한 서로 다른 2개 이상 모델 계열의 ReviewDecision, 서비스의 픽스처 거부, 보류 시 엔진 호출 0회를 입증해야 한다. P07은 D-17 충족 후 사용이 승인된 실제 가입내역 PDF 또는 판·담보·금액을 검증할 수 있는 비식별 사본으로, 사용자 확인값이 스냅샷과 계약 상세 화면까지 일치하고 모호한 매핑은 해당 결론만 보류함을 보여야 한다. P08은 실제 ReviewDecision에 연결된 릴리스 상품 트윈으로 감액·면책 경계일의 계산 결과를 모바일 화면까지 대조한다. P06·P08에는 개인 PDF가 필요 없다. P10은 P07의 승인 표본을 재사용할 수 있으며, 확인된 계약의 계산 결과와 가입내역 네 상태별 API 응답·화면을 대조하고 미제출이 0원·무보험으로 표시되지 않음을 확인한다.

**Why:** 09 §0은 실제 데이터·화면·출시 증거를 요구한다. tasks.json의 historical_fixture에는 is_service_evidence=false가 명시돼 있다. r26과 Q1–Q10은 회귀 증거이며, 합성 PDF 시험은 실제 가입내역의 판·담보·금액을 검증하지 않는다. P04의 label-kinds-complete도 fixture_assumption을 제외하고 라벨 종류별 accepted 주장과 실제 원문 basis·검수 기록을 확인해야 한다. 현재 readiness 검사를 실행한 결과는 종료 코드 1, 20행 open·0행 closed였다. 별도 메모리 시험에서 선행 과제를 충족한 것으로 두고 동일한 픽스처와 로그의 environment만 test에서 release로 바꾸자 대상 네 행이 모두 closed가 됐다. 현 판정기는 증거 출처를 확인하지 않는다.

**Options:** ['행별로 실제 입력과 관찰 결과를 요구하고, 같은 표본·검수 기록은 출처를 추적할 수 있으면 재사용한다. 채택.', 'r26 21/21, Q1–Q10 골든, 합성 PDF E2E 통과로 행을 닫는다. 기각.', '네 행 모두에 개인 PDF와 별도의 신규 ReviewDecision을 일률적으로 요구한다. 기각.']

**Revisit if:** 09와 readiness 판정기에 행별 출처 기준을 반영하고, release 환경에서도 합성 출처·출처 누락·모의 검수로는 행이 닫히지 않는 회귀 시험이 통과하면 자동 판정을 재검토한다. D-02·D-17 조건에 따라 실제 증거가 등록되는 행부터 개별 재판정한다.
