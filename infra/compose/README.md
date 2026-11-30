# 로컬 Compose (T-OP-01)

개발 PC에서 공개 영역 DB, 개인 영역 DB, S3 호환 객체 저장소를 한 명령으로 띄운다. 근거: 제3부 §48.1 5항(로컬을 Compose로 전부 띄운다), §48.2, §48.4(local = 합성 픽스처), ADR-0001, BLUEPRINT §4(개인 영역은 저장·권한·로그가 분리), I12.

**로컬 개발 전용이다.** Docker 호스트를 신뢰하며 DB와 S3의 호스트 포트는 127.0.0.1에 게시한다. TLS와 백업은 없다. 운영·staging 구성이 아니고 운영 공급자(미정)를 정하지 않는다. 합성 픽스처 외의 자료, 특히 실제 개인 계약·건강·가족력 자료를 넣지 않는다.

## 쓰는 법

```bash
bash infra/compose/up.sh            # 처음 한 번: 자격 증명 생성 + 기동 + 버킷 생성. 몇 번을 다시 실행해도 안전
bash infra/compose/down.sh          # 컨테이너·네트워크 제거, 데이터 볼륨은 남김
bash infra/compose/down.sh --purge  # 볼륨과 생성 파일까지 제거(DB를 처음부터 다시 만들고 싶을 때)
```

필요한 것: Docker Engine(또는 Docker Desktop)과 compose v2 플러그인, bash. `up.sh`는 `.env.example`을 `infra/compose/.env`로 복사하고 비어 있는 비밀값만 `/dev/urandom` 무작위 값으로 채운다. `.env`와 `.generated/`는 Git에 올라가지 않는다(`.gitignore`). 이미 채워진 값은 바꾸지 않는다.

기동 뒤 접속 정보는 `up.sh`가 출력한다. 새로 설치할 때 기본 포트는 공개 DB 15432, 개인 DB 15433, 공개 S3 18333(`S3_API_PORT`), 개인 S3 18334(`S3_PRIVATE_API_PORT`)이며 모두 127.0.0.1에 바인딩한다. 값은 `.env`에서 바꾼다. 비우면 임의 포트다.

공유 저장소에서 갱신하면 `up.sh`가 같은 프로젝트의 이전 `s3` 컨테이너를 제거하고 두 새 볼륨에 빈 버킷을 만든다. 계속 쓸 합성 객체는 갱신 전에 내보내고 해당 영역 버킷에 다시 넣는다. 갱신과 일반 `down.sh`는 이전 `s3-data` 볼륨을 보존한다. `down.sh --purge`는 해당 프로젝트의 이전 볼륨과 그 안의 객체까지 삭제한다.

갱신 시 공개 S3는 기존 `S3_API_PORT`를 유지한다. 기존 `.env`에 `S3_PRIVATE_API_PORT`가 없으면 빈 값으로 추가해 Docker가 사용 가능한 호스트 포트를 배정한다. 호스트 클라이언트는 `up.sh`가 출력한 개인 S3 주소를 쓴다. 고정 포트가 필요하면 `.env`에 사용 가능한 포트를 지정한다. 컨테이너에서는 영역별로 `http://s3-public:8333` 또는 `http://s3-private:8333`을 쓴다.

**비밀번호는 데이터 볼륨을 처음 만들 때 한 번만 반영된다.** `.env`의 DB 비밀번호를 나중에 바꿔도 이미 만들어진 볼륨에는 적용되지 않는다. 바꾸려면 `down.sh --purge` 뒤 다시 `up.sh`를 실행한다. 볼륨을 남긴 채 `.env`만 지우면 접속할 수 없게 된다.

## 구성

| 서비스 | 이미지 | 역할 |
|---|---|---|
| `db-public` | `postgres:16.15-alpine` | **공개 영역**: 공시 코퍼스·릴리스(L0~L7). 개인 자료 금지 |
| `db-private` | `postgres:16.15-alpine` | **개인 영역**: 계약 스냅샷·가정·동의(BLUEPRINT §4, 계약 §5 ContractSnapshot). 서버 로그에 질의문·오류(ERROR)·오류 DETAIL을 남기지 않는다(I11 중 서버 설정 부분) |
| `s3-public`, `s3-private` | `chrislusf/seaweedfs:4.48` | 영역별 독립 서버. 각 서버가 자체 S3·master·volume·filer를 실행한다 |
| `s3-init-public`, `s3-init-private` | `amazon/aws-cli:2.38.1` | 자기 영역의 관리 키로 각각 공개 버킷 둘과 개인 버킷 하나를 생성한다(멱등) |
| `s3-check-public`, `s3-check-private` | 같음 | 자기 영역의 앱 키로 객체와 권한을 검사한다(`--profile check`). 공개 시험에는 `smoke.sh`가 원본 표본 키를 전달한다 |

Compose 설정과 갱신 시험 픽스처에는 버전 태그 뒤에 `@sha256:` 다이제스트를 붙여 가져올 이미지를 고정한다. 이미지 버전을 바꿀 때는 새 태그와 `docker buildx imagetools inspect IMAGE:TAG`의 최상위 `Digest`를 함께 기록한다. 이 값은 멀티플랫폼 인덱스를 가리켜 Docker가 호스트에 맞는 이미지를 선택할 수 있게 한다. [Audit 8 이미지 고정 검증](../../docs/blueprint/audits/2026-11-30_compose_image_digests.md)

### 공개 영역과 개인 영역은 이렇게 갈라진다

| | 공개 영역 | 개인 영역 |
|---|---|---|
| DB 서버 | `db-public` | `db-private` (별도 서버 프로세스·볼륨·네트워크 `private-zone`) |
| DB 관리 역할 | `PUBLIC_DB_ADMIN_USER` | `PRIVATE_DB_ADMIN_USER` |
| DB 앱 역할(큐 읽기·쓰기만, 슈퍼유저·DDL 불가) | `PUBLIC_DB_APP_USER` | `PRIVATE_DB_APP_USER` |
| 비밀번호 | 네 개 모두 서로 다른 무작위 값. 두 DB가 읽는 환경 변수 이름도 겹치지 않는다 | |
| 저장소 네트워크·볼륨 | `public-zone`, `s3-public-data` | `private-zone`, `s3-private-data` |
| 객체 저장소 신원 | `public-zone`: `onjeon-raw-sources` 읽기·목록, `onjeon-derived-sources` 읽기·쓰기·목록 | `private-zone`: `onjeon-private-contracts` 읽기·쓰기·목록 |
| 작업 큐 | `db-public`의 `queue.jobs` | `db-private`의 `queue.jobs` |

각 저장소에는 해당 영역의 앱 신원과 관리 신원만 등록한다. 공개 영역 컨테이너는 개인 저장소의 S3(8333)·master(9333)·volume(8080)·filer(8888)에 직접 연결할 수 없고, 개인 영역 컨테이너에서 공개 저장소로도 마찬가지다. [분리 결정](../../docs/decisions/audit8-s3-single-gateway-zones.md)

저장소 포트 중 S3만 호스트의 루프백에 게시한다. Linux Docker Engine에서 신뢰된 호스트는 브리지를 통해 양쪽 컨테이너 IP의 미게시 master·volume·filer 포트에도 직접 연결할 수 있다. [Docker 포트 게시 문서](https://docs.docker.com/engine/network/port-publishing/#publishing-ports)

### 로컬 원본 버킷

버킷 초기화는 버킷 생성만 맡는다. `s3-public`이 기동할 때 읽는 신원 파일이 공개 앱의 원본 권한을 읽기·목록으로 제한한다. `smoke.sh`는 공개 초기화 클라이언트에서 관리 신원으로 고유 임시 키에 합성 표본을 `If-None-Match: *` 조건부 PUT으로 만든다. 다른 바이트로 같은 키에 조건부 PUT을 보내 `412 Precondition Failed`를 확인한다. 공개 앱 클라이언트에는 표본 키를 전달하고, 무조건 덮어쓰기·새 키에 조건부 생성·삭제에 각각 `403`을 요구한다. 공개 앱으로 원본 목록을 조회하고 다시 읽은 바이트의 SHA-256을 최초 표본과 대조한다. 공개 관리 신원이 시험 객체를 정리한다.

이미 분리된 환경에서 `up.sh`를 실행하면 서비스 라벨 변경으로 `s3-public`이 한 번 교체되어 새 신원 파일을 읽는다. 기존 공개 객체는 `s3-public-data`에 보존한다. 분리 전 공유 볼륨의 보존과 새 버킷의 초기화는 위 갱신 안내를 따른다. 로컬 원본 합성 픽스처는 공개 관리 신원으로 조건부 PUT을 사용해 적재한다.

### DB 초기화(`initdb/`)

이미지가 **빈 데이터 디렉터리의 첫 기동에서 한 번** 실행한다. 영역별로 같은 스크립트가 `ONJEON_ZONE`만 달리 받는다.

- 앱 역할 생성(`NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`), 접속 권한을 PUBLIC에서 회수해 앱 역할에만 부여(관리용 DB `postgres`·`template1` 포함), `public` 스키마 권한 회수.
- 영역 표지: `SELECT current_setting('onjeon.zone')`이 `public` 또는 `private`을 돌려준다. 서비스가 엉뚱한 영역에 붙었는지 시작할 때 확인하는 데 쓴다.
- 작업 큐 `queue.jobs`: PostgreSQL 기반 큐(ADR-0001, §48.2 1순위). 꺼내기는 `FOR UPDATE SKIP LOCKED`. 상태는 `ready/running/done/failed`, 본문 `payload`는 8KiB 제한이다. **본문에는 식별자·참조만 넣고 원문·금액·건강정보를 넣지 않는다.** 개인 영역 작업은 개인 영역 큐로만 보낸다. 공개 영역 재조사 큐로 보내는 것은 개인정보를 제거한 공개 상품 식별 후보뿐이다(계약 §11).
- 이 파일은 **도메인 스키마를 만들지 않는다.** 공개/개인 분리 스키마와 I7·I12의 제약은 M1 범위다. 큐 상태값은 인프라 작업 상태이며 `vocabulary.json`의 도메인 상태 축과 무관하다.

## 시험

저장소 루트에서 정적 시험에 쓸 Python 환경을 준비하고 스모크 시험을 실행한다.

```bash
python3 -m venv target/compose-test-venv
target/compose-test-venv/bin/python -m pip install -r infra/compose/tests/requirements.txt
PATH="$PWD/target/compose-test-venv/bin:$PATH" bash infra/compose/smoke.sh
```

1. **정적 시험**(Docker 불필요, `tests/`). 비밀값 비노출, 포트·이미지 고정, 공개·개인 구성 분리, `.env` 생성과 재실행, 신원 파일의 정확한 버킷별 권한과 파일 모드, 셸 문법을 검사한다. 가짜 명령으로 연결 실패나 엉뚱한 오류가 403·412 검사를 통과시키지 않는지, 원본 정리가 합성 표본 키에만 실행되는지도 확인한다.
2. **실제 기동 시험**(docker compose 필요). 격리된 임시 프로젝트에 이전 `s3` 컨테이너·포트·볼륨을 만든 뒤 `up.sh`를 두 번 실행한다. 공개 S3 포트 유지, 영역 표지, 큐 넣기·꺼내기, 앱 역할 권한, 공개↔개인 자격 거부(DB 4방향), 네트워크 분리(대조 포함), 신원 파일을 비root 컨테이너 사용자(uid 65534)로 읽기, 개인 DB 서버 로그(대조 포함)를 확인한다. S3 검사는 원본 버킷의 조건부 PUT·권한·바이트 일치, 파생·개인 버킷의 쓰기·읽기 바이트 일치, 영역별 버킷 목록과 버킷 생성 거부를 확인한다. 일반 종료 뒤에는 이전 볼륨이 남고, `down.sh --purge` 뒤에는 시험 프로젝트의 컨테이너·볼륨·네트워크가 모두 사라지며 다른 프로젝트의 대조용 `s3-data`는 남아야 한다.

자격 거부는 인증 실패·권한 거부 사유를, DB 간 도달 불가는 `pg_isready`의 "응답 없음"(종료 코드 2)을, 객체 권한은 접근 거부 응답(403)을, 조건부 재쓰기는 전제조건 실패(412)를 요구한다.

객체 저장소는 Docker에서 얻은 양쪽 컨테이너 IP에 직접 TCP 연결을 시도한다. 각 포트에서 같은 영역 연결이 성공해야 하며, 상대 영역 연결은 시간 초과 또는 네트워크·호스트 도달 불가로 끝나야 한다. 두 검사 컨테이너에서 방향을 바꾸어 실행한다.

실기동 시험은 기본적으로 이전 공개 S3 포트도 임의로 배정받는다. 포트 18334가 비어 있는 호스트에서는 위에서 준비한 Python 환경을 사용해 해당 포트를 쓰던 설치의 갱신을 재현할 수 있다.

```bash
ONJEON_SMOKE_LEGACY_PORT=18334 PATH="$PWD/target/compose-test-venv/bin:$PATH" bash infra/compose/smoke.sh
```

docker가 없으면 2단계를 못 돌린 것이므로 `LIVE: FAILED`와 종료 코드 1이다. 정적 시험만 돌리려면 `ONJEON_SMOKE_STATIC_ONLY=1`(이때는 `LIVE: SKIPPED`, 종료 코드 0이며 완료의 근거가 아니다). 완료의 근거는 `LIVE: PASSED`뿐이다.

### Audit 8 분리 검증

2026-11-29 Linux에서 공개·개인 버킷 3개의 읽기·쓰기와 S3·master·volume·filer 4개 포트의 양방향 격리를 확인했다. CI의 `compose-smoke` 작업은 ShellCheck를 확인하고 같은 명령으로 정적·실기동 시험을 모두 실행한다. [Docker 실행 기록](evidence/audit8-s3-zones.log) · [Audit 8 CI 검증](../../docs/blueprint/audits/2026-11-30_ci_missing_jobs.md).

2026-11-30(KST) 실기동 갱신 시험에서 공개 S3는 기존 18334를 유지했고 개인 S3는 32774를 배정받았다. 일반 종료는 이전 볼륨을 보존했고, 명시적 purge는 시험 프로젝트의 볼륨을 모두 삭제했다. 다른 프로젝트의 대조 볼륨은 남았다. 같은 실행에서 Linux 호스트는 양쪽 저장소의 미게시 포트 세 개에 각각 연결할 수 있었다. [갱신·삭제·호스트 접속 시험 기록](evidence/audit8-s3-upgrade.log)

2026-11-30(KST) 병합 구성의 Docker 시험에서 조건부 재쓰기 412, 공개 앱의 덮어쓰기·생성·삭제 403, 원본 SHA-256 일치와 네 저장소 포트의 양방향 격리를 확인했다. [병합 검증 기록](../../tools/evidence/audit8-raw-bucket-immutability-probe/compose-merge.log)

### 분리 전 공유 저장소 실행 기록

2026-11-29 Audit 8에서 공유 저장소의 원본 쓰기 권한을 제거했을 때 412와 403을 확인했고, 이전 쓰기 권한을 다시 부여하면 검사가 실패했다. [원본 버킷 검증 기록](../../tools/evidence/audit8-raw-bucket-immutability-probe/README.md)

2026-11-18 Audit 7에서 `bash infra/compose/smoke.sh`를 다시 실행했다. ShellCheck를 포함한 정적 시험 33개가 통과했고 Docker 실기동은 `LIVE: PASSED`로 끝났다. [재검증 기록](../../docs/blueprint/audits/2026-11-18_s0_critical_path_merge.md)

`evidence/smoke.log`는 원래 T-OP-01 병합본(`631331f`)의 실제 Docker 실행 기록이다(Docker 29.9.1 + Compose v5.6.0, 작업 VM에 임시로 올림). 빈 data-root에서 시작해 이미지 세 개(`postgres:16.15-alpine`, `chrislusf/seaweedfs:4.48`, `amazon/aws-cli:2.38.1`)를 그 실행에서 레지스트리에서 당겼다(로그의 `Image ... Pulled` 줄, 다이제스트는 `evidence/images.log`). 확인한 것: `up.sh` 두 번(멱등), healthcheck가 초기화 완료 뒤에야 정상, 마운트한 `10-zone.sh` 실행, aws-cli v2로 버킷 생성·영역별 허용/거부 16항목, 공개↔개인 자격 거부 4방향(거부 사유까지 확인), 두 영역 컨테이너 사이 도달 불가("응답 없음"만 인정, 대조 포함), 신원 파일을 uid 65534로 읽기, 개인 DB 서버 로그 시험(대조 포함), `down.sh --purge` 뒤 컨테이너·볼륨·네트워크 0. 기본 경로(`up.sh`→`down.sh`→`down.sh --purge`, 고정 포트 15432·15433·18333)도 따로 한 번 실행했다.

변이 확인(`evidence/mutations.log`): 개인 DB에서 `log_min_messages=log`를 빼면 로그 시험 두 항목이 FAIL이고 `LIVE: FAILED`(종료 코드 1)다. 신원 파일을 600으로 바꾸면 uid 65534 컨테이너 사용자는 `Permission denied`로 읽지 못한다(644면 읽는다). `check-objects.sh`를 죽은 endpoint에 돌리면 16항목 전부 FAIL이고 "거부"로 통과하는 항목이 없다(`evidence/component_object_store.log`).

이 실행의 한계(숨기지 않는다):
- 작업 VM에는 Docker가 없어 정적 바이너리(Docker 29.9.1)와 Compose 플러그인을 `/tmp`에 받아 루트 데몬으로 임시 기동했다. 이 VM에는 iptables가 없어 Debian 패키지의 iptables-legacy를 `/tmp`에 풀어 데몬의 `PATH`에 두었다. 일반 Docker Desktop·Engine과 다른 점이 있을 수 있다.
- 저장소를 새로 클론한 것이 아니라 이 작업 트리(깨끗한 체크아웃)에서 실행했다. `.env`와 `.generated/`는 실행이 만들었고(gitignore) 시험 뒤 지웠다.
- 한 번의 실행이다(Linux x86_64 한 대). macOS·Windows의 Docker Desktop은 확인하지 않았다.
- 이 VM의 상위 DNS는 모르는 이름에도 응답했다. 그래서 영역 분리는 이름 해석이 아니라 상대 영역 컨테이너의 실제 IP에 닿는지로 확인한다(smoke.sh 주석 참고).

이전 실제 기동 실행이 잡은 문제 두 가지는 고쳤다: smoke.sh 자신의 `grep | wc` 파이프가 `pipefail`로 죽던 것, 그리고 `log_error_verbosity=terse`만으로는 오류 본문이 인용하는 값(`invalid input syntax for type integer: "..."`)이 개인 DB 로그에 남던 것(→ `log_min_messages=log` 추가).

구성요소를 따로 실행한 기록(`evidence/component_*.log`, `evidence/harness/`)은 Docker 없는 환경에서 쓰던 대체 검증이며 위 실제 기동 시험을 대신하지 않는다. 개인 DB 로그 설정의 효과는 실제 PostgreSQL 16 서버에서도 확인했다.

## 알려진 한계와 선택

- **객체 저장소가 MinIO가 아니다.** ADR-0001·§48.2는 "S3 호환(로컬 MinIO)"을 제안(미확정)으로 적었다. 이 작업을 한 2026-10-16에 `minio/minio`·`minio/mc` 이미지는 Docker Hub에서 조회되지 않았고 MinIO 저장소는 보관(archived) 상태였다(GitHub API `archived: true`, 마지막 푸시 2026-04-24). 고정할 수 있는 이미지가 없어 같은 요건(S3 호환, 신원별 버킷 권한, 로컬 실행)을 충족하고 태그를 확인한 SeaweedFS를 썼다. 객체 저장소는 S3 API로만 쓰므로 바꿔도 코드가 영향받지 않는다. 문서(§48.2, ADR-0001)의 MinIO 표기는 이 과제의 허용 경로 밖이라 고치지 않았다. **문서 갱신이 필요하다.**
- 로컬 S3 API에서 공개 관리 신원은 원본의 무조건 쓰기와 삭제 권한을 가진다. 로컬 보존 잠금·버전 관리는 설정하지 않는다. R2 보관 도구는 모든 PUT에 `If-None-Match: *`를 보내며, R2 쓰기 토큰의 덮어쓰기·삭제를 저장소에서 차단하려면 O14 버킷 잠금 승인이 필요하다. [ADR-0016](../../docs/decisions/ADR-0016-원본-보관소-R2.md) · [R2 버킷 잠금 범위](../r2/README.md#4-버킷-잠금-정책-초안-o14-승인-전-적용하지-않음)
- 각 영역 안에서 자체 filer 등 보조 포트에 연결할 수 있다. S3 신원 권한은 S3 API에 적용된다. 같은 영역의 직접 filer 접근에는 이 권한이 적용되지 않으며, 익명 쓰기 차단 여부는 이번 시험 범위 밖이다. [분리 결정](../../docs/decisions/audit8-s3-single-gateway-zones.md)
- pgvector는 넣지 않았다(검색은 계산 권위 데이터가 아니고 이 과제 범위 밖). 필요해지면 공개 영역 이미지만 바꾼다.
- 신원 파일 `.generated/s3-public.json`·`.generated/s3-private.json`(비밀키 포함)은 **644**이고 디렉터리 `.generated/`는 **700**이다. 컨테이너에 바인드 마운트되는 것은 파일이라, 컨테이너 사용자가 root도 호스트 사용자도 아닐 때(비root 이미지, rootless Docker) 600이면 읽지 못한다(변이로 확인). 다른 호스트 사용자는 디렉터리에서 막힌다. 비밀값 보호를 디렉터리 권한에 맡기므로 `ONJEON_COMPOSE_STATE_DIR`를 다른 곳으로 둘 때도 `render_s3_config`가 디렉터리를 700으로 만든다. 현재 이미지는 root로 돈다(uid 0 확인).
- 이미지 태그는 고정했고(세 태그 모두 실제로 당겨 기동했다) 다이제스트로 고정하지는 않았다.
- 개인 DB는 ERROR·WARNING을 서버 로그에서 뺀다(`log_min_messages=log`). 개발 중 개인 DB의 SQL 오류는 클라이언트 출력으로만 보인다. 서버 로그 설정은 I11의 일부일 뿐이고 앱 로그·분석 쪽 누출 시험은 후속 과제다.
