# Decision: one SeaweedFS service sits on both networks with `-ip.bind=0.0.0.0` (`docker-compose.yml:85-100`). M

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-11-29 19:25 KST); reversible.

**Decision:** I12를 유지하고 로컬 Compose의 SeaweedFS를 `s3-public`과 `s3-private`로 분리한다. 각 서비스는 자기 영역 네트워크에만 연결하고, 데이터 볼륨·신원 설정·버킷 초기화 계정을 따로 둔다. 공개 인스턴스는 공시 원본·파생 버킷을, 개인 인스턴스는 계약 버킷을 맡는다.

**Why:** 커밋 efc16ff에서 관련 정적 시험 3개가 통과했지만, 그중 하나는 `s3`가 두 네트워크에 동시에 연결돼야 통과한다(test_compose_static.py:171). Compose YAML에 영역별 단독 연결을 요구하는 검사를 별도로 실행하자 실패했다. 두 영역이 `s3-data:/data` 하나를 공유한다(docker-compose.yml:97–100). 기존 Docker smoke 기록은 S3 버킷의 교차 읽기·쓰기 거부를 확인했다. filer의 익명 접근 여부는 미확인이다. 이 판단은 가역적인 로컬 설계 결정이며, 읽기 전용 작업공간이라 구성 변경은 적용하지 않았다.

**Options:** ['영역별로 독립된 SeaweedFS 인스턴스를 둔다. 채택.', 'S3 게이트웨이만 둘로 나누고 filer·볼륨을 공유한다. 저장 경계가 공유 백엔드에 남아 기각.', '공유 서비스를 유지하고 I12에 로컬 예외를 둔다. §9.4가 요구하는 저장소·실행 계정·권한 분리를 로컬에서 검증할 수 없어 기각.']

**Revisit if:** 감사 지적은 분리 후 Docker smoke에서 각 영역이 자기 버킷의 합성 객체를 쓰고 읽을 수 있고, 상대 영역의 실제 컨테이너 IP에서는 S3·master·volume·filer에 양방향으로 연결할 수 없음을 확인할 때 닫는다. 이 환경에는 Docker가 없어 분리 후 실행 증거는 아직 없다. 이 검증은 09의 P20 출시 경로 검증과 별도로 기록한다.
