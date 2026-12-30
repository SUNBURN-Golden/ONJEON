# Audit 4 입장·예약 PUT 응답 유실

`audit4-r2-reserve-412-idempotent` · BLUEPRINT L1/M1 · P02·P03 로컬 비용 통제

S3가 조건부 PUT을 저장하고 응답 전에 연결을 끊으면 botocore의 재시도는 412를
받는다. 작업 시작 시점의 예약·정산 코드는 충돌한 순번에서 저장 바이트를 대조했다. 입장은
이미 기록됐어도 실행을 거부했다. 이제 입장·예약·정산 모두 충돌한 키의 객체를
계량하는 원장 클라이언트로 읽고, 쓰려고 했던 바이트 전체와 일치하면 기록 성공으로
처리한다. 입장 키에는 월·작업·실행 ID가 들어 있다. 입장 확인에 실패하면 예약을
쓰기 전에 중단하고, 실제 예약 순번 경합은 기존 횟수 한도 내에서 다시 평가한다.

루프백 S3 스텁이 PUT을 저장한 직후 HTTP 연결을 닫았다. boto3 1.43.100과 botocore
1.43.114가 보낸 재시도와 412 이후 같은 키로 보낸 GET을 서버 로그에서 확인했다. 입장 응답 유실 뒤에는 마지막
허용 입장이 월 마감·예약·정산까지 진행했고, 예약 응답 유실 뒤에는 최초 순번의 예약
한 건만 남아 정산됐다. 두 경로에서 원장 사용량은 정산 기록의 수치와 일치했다.
실행 ID가 같아도 내용이 다르거나 확인 GET이 403을 받으면 예약 전에 중단하고
잠금을 해제했다. [루프백 회귀 시험](../../../tools/tests/test_r2_budget_settlement.py).

수정 전 재현에서 예약 응답 유실 시험은 통과했고, 입장 시험 세 건은 실패했다. 입장
재시도에서 `admission write failed (Exists)`가 발생했고 확인 GET이 전송되지 않았다.
메모리에서 예약 412 확인을 우회하고 합성 정책의 입장 Class A 한도를 9로 설정하자
같은 실행의 예약이 1·2번 순번에 생겼고, 2번 예약을 정산한 뒤에도 1번 예약 전액이 남았다.

수정 후에는 확인 GET의 요청과 본문 바이트, PUT 재시도가 계량되는지 서버 로그와
정산값을 대조했다. 시험은 합성 원장으로 수행했다. 실제 공시 확보율과 R2 관측 목록
대조의 완료 증거는 제품 목적 대응표를 따른다. [09_제품목적_대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).

| 실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p test_r2_budget_settlement.py -k admission -k committed_reservation -v` | 수정 전 5개 중 실패 2개·오류 1개, 수정 후 5개 통과 |
| `python3 -m unittest discover -s tools/tests -p 'test_r2*.py' -v` | 168개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,902개 통과, 기존 조건부 건너뜀 6개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `cargo test --all --locked --offline` | 568개 통과, 기존 무시 1개 |
| `cargo test --locked --offline`을 규칙 순서 시험·시나리오 API·온톨로지 실행기에 각각 실행 | 2개·4개·4개 통과 |
| 제품 목적 대응표·설계 묶음·BLUEPRINT 등록 수·O13 관문 검사 | 통과 |
