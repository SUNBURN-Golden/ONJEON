# Audit 8 결정 — 공개·개인 영역의 SeaweedFS 분리

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-11-29 19:25 KST); reversible.

**Decision:** I12를 유지하고 로컬 Compose의 SeaweedFS를 `s3-public`과 `s3-private`로 분리한다. 각 서비스는 자기 영역 네트워크에만 연결하고, 데이터 볼륨·신원 설정·버킷 초기화 계정을 따로 둔다. 공개 인스턴스는 공시 원본·파생 버킷을, 개인 인스턴스는 계약 버킷을 맡는다.

**Why:** `efc16ff`의 Compose 구성은 두 영역이 SeaweedFS 서버와 `s3-data` 볼륨을 공유했다. 당시 정적 시험은 서버가 두 네트워크에 연결돼야 통과했고, 실기동 시험은 버킷 신원별 접근 제어를 확인했다. 두 영역은 같은 master·volume·filer 포트에도 닿을 수 있었다.

**Options:** 영역별 서버 분리를 채택했다. 게이트웨이만 분리하는 방식은 저장 백엔드를 공유하고, I12에 로컬 예외를 두는 방식은 §9.4의 저장소·계정 분리 검증을 생략하게 되어 기각했다.

**구현** — `s3-public`은 공개 버킷 2개를, `s3-private`은 계약 버킷 1개를 관리한다. 각 서버에는 자체 S3·master·volume·filer, 단일 영역 네트워크, 전용 데이터 볼륨과 신원 파일이 있다. 초기화 클라이언트는 해당 영역의 관리 키만, 시험 클라이언트는 앱 키만 받는다. [Compose 구성](../../infra/compose/docker-compose.yml)

**검증** — 2026-11-29 Docker smoke에서 각 앱 계정으로 세 버킷에 합성 객체를 쓰고 읽어 바이트 일치를 확인했다. 각 영역에서 자기 서버의 8333(S3)·9333(master)·8080(volume)·8888(filer)에는 TCP 연결이 성공했고, 상대 서버의 실제 컨테이너 IP에서는 같은 네 포트가 모두 시간 초과됐다. 이 결과로 Audit 8의 로컬 공유 저장소 지적을 닫는다. filer의 영역 내부 익명 접근은 미검증이며 09의 P20 출시 검증은 별도다. [실행 기록](../../infra/compose/evidence/audit8-s3-zones.log)

격리 경계는 서로 다른 영역 네트워크에 연결된 컨테이너 사이에 있다. Docker 호스트는 신뢰한다. Linux 호스트에서 양쪽 저장소의 컨테이너 IP로 직접 연결했을 때 미게시 master·volume·filer 포트 모두 응답했다. [호스트 접속 검증](../../infra/compose/evidence/audit8-s3-upgrade.log)
