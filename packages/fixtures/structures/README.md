# T-KN-08 구조별 합성 사례

`candidates.json`에는 실손·간병·수술·입원·사망·운전자·특약 종속·갱신·가격의 합성 입력과 미지원 사유가 있다. [변환기](../../../services/knowledge/src/structures.rs)는 T-KN-05의 사전 후보와 같은 판·종류인지 대조한 뒤 `origin=fixture`인 pending 또는 hold 주장으로 만든다. 이 묶음의 미지원 연산은 `ONJ-TW-U-010`으로 차단한다. 실제 공시 자료를 적재하거나 정규 라벨과 서비스 기능을 활성화하지 않는다.

`cargo test --locked -p onjeon-knowledge structures`는 사례·종류 누락, 중복 ID, 승인 삽입과 원문 없는 외부 표 보류 해제를 검출한다. T-CT-10 코드 집합과 간병 비용 표는 합성 참조 키만 대조한다. 가입 제약에서 요약서는 교차 확인에만 쓴다.

`python3 -I tools/task_test_coverage.py --task T-KN-08`은 별도 P04 실증 자료를 검사한다. 실제 종류별 승인·basis·실행 기록이 없으면 KnowledgeGap을 보고하고 실패한다. 실제 표본 묶음, 승인된 사전과 코드 매핑, D-02 실제 검수, T-OP-02와 O03 정규 라벨 승격은 남아 있다.
