# S1(b) 실제 상품 관문

현재 실제 실행·감리 기록이 없어 **미통과**다. `bash tools/gate/s1.sh`는 저장된 기록만 대조한다. 공급자·R2 호출과 배포를 하지 않는다. D-02 등록, 실제 API 접근·비용·보존 조건 확인과 실제 상품 검수는 별도다. 이 검사를 통과해도 V1의 전체 14/14 파생 재현, 화면 S1·S6, P01–P20의 나머지 요건은 따로 대조한다.

## 대조 순서

1. 감리자가 원본 보존과 실제 제공자 실행을 확인한 뒤 `docs/release-readiness/evidence/T-OP-02/audit.json`에 과제 ID(`task`), `run_id`, `reviewed_at`, `verdict`, `manifest_sha256`을 기록한다. 검사기는 이 기록을 신뢰 기준으로 쓴다. 해시만으로 감리자 신원과 실제 호출을 입증할 수 없으므로 감리 기록의 출처를 별도로 확인한다.
2. 이 폴더의 `manifest.json`에는 `task`, `run_id`, `product_id`, `completed_at`과 `mock_sha256`을 둔다. 마지막 값은 S1(a) `../mock/report.json`의 바이트 해시다. `artifacts`는 아래 파일의 확장자를 뺀 이름을 소문자 SHA-256에 연결한다. 실제 감리·실행 기록의 공통 표시는 `environment=production`, `origin=pipeline`, `profile=service_conformance`다.
3. `access.json`의 D-02 등록·한도·보존 조건 및 `summary_sha256`을 `docs/vm_check/<access_day>/summary.json`과 대조한다. 게이트웨이의 작성·승인·레드팀 모델 참조 해시와 역할, 최소 호출 성공·스키마 확인, 응답 증빙 해시, 지연·비용, 확인 시각과 호스트 해시가 필요하다. 개발용 CLI 기록은 대상에서 제외한다. [접근 검증 결정](../../../decisions/audit6-d02-non-claude-reviewer.md)
4. `archive.json`의 보관 키·읽기 검증 해시와 고정된 R2 목록을 대조한다. `extraction.json`의 구획, 쪽, 경로, 추출 판, 좌표에서 조항 ID를 재현한다. `decision.json`은 production ReviewDecision이고 `audit.json`은 그 결정의 해시로 고정한 실제 검수 로그다. 주장·조항·원본 해시와 실제 제공자별 호출을 같은 실행으로 묶는다.
5. `rule.json`, `release.json`, `api.json`, `screen.json`에서 승인 대상과 규칙·릴리스·응답·표시 금액을 대조한다. 두 번 이내 조작으로 도달한 원문의 물리 쪽과 좌표가 일치해야 한다. `shadow.json`은 기본·그림자 응답 해시와 비교 결과를 담는다. `execution.json`에 실행 명령, 보류 시 엔진 호출 0회, test 릴리스 거부 결과, 실행 로그의 `ONJEON_ACCEPTANCE` 행을 남긴다. [검사기](../../../../tools/task_tests/T-OP-02/s1.py)

공개 기록에는 원문·개인정보·프롬프트·제공자 응답·인증값을 넣지 않는다. 검증용 합성 자료는 `python3 -I -m unittest discover -s tools/task_tests/T-OP-02`가 별도 임시 폴더에만 생성한다.
