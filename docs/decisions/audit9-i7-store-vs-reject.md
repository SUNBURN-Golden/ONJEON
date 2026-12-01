# Decision: BLUEPRINT I7 says a price is "저장되지 않는다" without conditions, composition, date and basis. `02_구현계약.md

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-01 19:24 KST); reversible.

**Decision:** I7을 ‘원문 근거와 관측 시각이 있는 가격 관측은 보존한다. 조건·특약 구성·기준일 중 하나라도 빠지면 missing_dimensions에 기록하고 comparison_eligible=false로 저장한다. 같은 기준에서 조건과 구성을 확인하고 검수를 통과한 가격만 비교·정렬·합산·예산 필터에 쓴다’로 개정한다. 새 ADR과 BLUEPRINT §7·§8에 반영하고, T-CT-05·T-KN-09의 수락 기준과 DB의 chk_premium_conditions_required를 이에 맞춘다.

**Why:** 현재 커밋 f491c2e에서 온톨로지 K13 검사 16/16건을 확인했다. 조건·구성·기준일의 8가지 조합 모두 원시 관측으로 허용됐고, 불완전한 7가지 조합은 비교 자격을 부여하면 모두 거부됐다. 공유 스키마도 원시 픽스처를 허용하고 근거 누락·빈 근거·관측 시각 누락을 거부했다(4/4). 반면 infra/db/public/evidence/test.log 29~39행은 DB가 조건 공백은 거부하고 구성·기준일 공백은 보존함을 보여준다. 이번 결과는 설계 결정이며, DB 수정과 T-KN-09 서비스 검증, 09 P02·P09의 제품 완료 증거는 남아 있다.

**Options:** ['원시 관측 보존·비교 자격 분리 — 채택. 공시에서 무엇이 빠졌는지 추적하고 나중에 근거를 보완할 수 있다.', '불완전한 가격 관측의 삽입을 일괄 거부 — 기각. 02_구현계약.md:72 및 T-KN-04의 price-raw-kept-comparison-gated와 충돌하며, 수집한 가격을 비교에서 제외한 이유도 잃는다.']

**Revisit if:** 실제 공시 적재에서 원문과 누락 차원을 재현할 수 없거나, comparison_eligible=false인 관측이 비교·정렬·합산·예산 필터에 포함되는 사례가 확인되면 저장 제약과 조회 경로를 재검토한다.
