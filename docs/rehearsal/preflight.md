# 리허설 기록의 오프라인 사전 점검

`bash tools/rehearsal/verify_rehearsal.sh --environment rehearsal --weeks 4`는 다음 세 기록의 일관성을 확인한다. 하나라도 없으면 실패한다. 실제 환경 시작은 DEC-D-03의 후속 결정까지 보류한다.

- `docs/release-readiness/evidence/T-OP-11/deployment.json`에 같은 소스 커밋의 웹과 앱 빌드·배포 해시, 두 공개 경로와 앱 실행 관찰, 이전 판 복구 결과, 운영 시작일과 화면별 상태 목록을 기록한다.
- `docs/release-readiness/evidence/T-OP-07/days.json`은 해당 배포에서 하루 전체를 처음 관측한 한국 날짜부터 연속 28일간의 세션 수와 중요 오류 판정을 담는다.
- `docs/release-readiness/evidence/T-OP-07/surfaces.json`에서 같은 빌드의 화면과 상태별 표시 문구, 접근성 이름, 응답 조립 결과와 배포 문구를 확인한다. 개인정보를 수집하지 않는다.

`python3 -I -m unittest discover -s tools/rehearsal`로 메모리 내 변조 대조군을 실행한다. 실제 배포, 화면 목록의 완전성, 이미지, 문구의 의미와 운영 일지의 진위는 별도 확인 대상이다. 이 검사는 과제 완료나 출시 승인을 기록하지 않는다.
