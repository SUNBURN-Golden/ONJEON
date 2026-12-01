# Decision: L0–L1 has two plans. T-DT-01..06 is Rust `services/collect` and is unstarted. CRAWL-01..13 is Python

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-01 11:14 KST); reversible.

**Decision:** T-DT-01~06을 수집·복원의 유일한 작업·수락 계획으로 확정한다. CRAWL 독립 계획은 종료하고, 병합된 Python 코드와 시험은 재사용한다. CRAWL-01·02·04·05·08은 T-DT-04의 수집 정책·어댑터·공백 기록에, 03·06은 T-DT-05의 스케줄·변경 감지에, 07·09는 T-DT-01의 원본 보존에 대응시킨다. 10은 T-DT-03의 표 추출 시험 자료로 쓴다. 저장소에서 명세를 확인할 수 없는 11~13은 독립 작업에서 제외한다. T-DT-02의 문서 복원과 T-DT-06의 가격 수집은 각각 기존 수락 기준을 따른다.

**Why:** docs/BLUEPRINT.md §0.1과 ADR-0019가 tasks.json을 작업·수락 계약으로, 09_제품목적_대응표를 제품 완료 증거 기준으로 채택했다. tasks.json에는 T-DT 6개가 등록돼 있다. HEAD 3021a4f의 main 병합 이력을 확인하면 T-DT-01은 c915729, T-DT-02는 b0b6942에서 병합됐다. CRAWL도 01·02·04~10까지 9건이 병합됐고 03은 미병합 브랜치에 있다. tools/crawler/UPLOADER.md는 09를 명시하고 합성 시험의 범위를 기록한다. 이번 검증에서 어댑터 계약·구현 시험 53개와 작업 계약 채택 회귀 시험 6개가 통과했다. 출시 판정기의 P01~P03은 모두 open이다. P02에서 확보로 세려면 원본 보존·구획 추출·판 연결 세 가지의 실제 증거가 필요하다.

**Options:** ['T-DT를 정본으로 유지하고 CRAWL 산출물을 해당 과제에 연결한다 (채택).', 'CRAWL을 정본으로 승격하고 T-DT의 의존 관계와 수락 기준을 이관한다.', 'T-DT만 남기고 병합된 Python 수집 도구와 시험까지 폐기한다.']

**Revisit if:** CRAWL-11~13의 원 명세가 발견되어 기존 과제에 빠진 요구가 확인되면 해당 T-DT 과제에 배정한다. 수집 서비스의 소유권이나 09의 완료 증거 기준 자체를 바꿔야 할 때는 새 ADR로 정본을 재검토한다.
