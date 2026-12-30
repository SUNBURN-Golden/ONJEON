# Audit 13 DB 적용 강화 (역할·권한·단일 트랜잭션·늦은 쓰기)

대상 노드는 `audit13-db-apply-hardening`이다. 감리 지적은 네 가지였다.
(1) 개인 영역 `apply.sh`가 데이터베이스의 CONNECT·TEMPORARY를 PUBLIC에서
회수하지 않았다(공개 영역은 TEMPORARY 회수만 있었다). (2) `00_roles.sql`이
같은 이름의 기존 역할을 속성 확인 없이 조용히 재사용했다. (3) `public/apply.sh`가
파일마다 별도 트랜잭션으로 실행해 `01_schema.sql` 머리의 "단일 트랜잭션" 문장과
어긋났고, 뒤 파일이 실패해도 앞 파일의 스키마·권한이 남았다. (4) 늦은 쓰기 거부
트리거(`ONJ-PS-S-031`)가 `personal.profile`·`personal.consent`를 빠뜨려, 삭제
시작 뒤 동의 부여·철회와 프로필 재생성이 통과했다.

## 수정

| 위치 | 변경 |
|---|---|
| `infra/db/personal/02_grants.sql` | CONNECT·TEMPORARY를 PUBLIC에서 회수, CONNECT는 `personal`에만 부여. 공개 쓰기 역할은 개인 DB에 접속 자체가 안 된다 |
| `infra/db/public/02_grants.sql` | TEMPORARY 회수를 CONNECT·TEMPORARY 회수로 확장, 네 그룹 역할에 CONNECT 부여. TEMPORARY는 어떤 역할에도 주지 않는다 |
| `infra/db/{public,personal}/00_roles.sql` | 기존 역할의 여섯 속성(NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS)을 확인하고 어긋나면 역할 이름+속성을 밝히며 실패. 일치할 때만 재사용 |
| `infra/db/{public,personal}/apply.sh` | 단일 `psql --single-transaction` 호출에 모든 `-f` 파일을 넘긴다. 뒤 파일 실패 시 역할·스키마·권한 전체 롤백(부분 적용 없음) |
| `infra/db/personal/01_schema.sql` | `reject_late_write`를 `profile`·`consent`에도 부착(INSERT·UPDATE). `deletion_job`만 제외 — 삭제 절차 자체가 그 표에 쓴다 |
| `infra/db/public/test.sh` | 역할 속성 가드(6속성×2파일), 부분 적용 금지(뒤 파일 실패→앞 파일 롤백), PUBLIC CONNECT·TEMPORARY 회수와 역할별 CONNECT, 늦은 쓰기 범위(구조+행위), 개인 영역 변이 시험 2개, `apply.sh` 정적 검사 추가 |
| `infra/db/README.md` | 단일 트랜잭션·역할 속성 검사·데이터베이스 권한·트리거 범위 반영 |

늦은 쓰기 거부는 §7.2 문장대로 `profile`·`consent`의 INSERT·UPDATE 모두를
막는다. 동의 철회도 삭제 시작 뒤에는 거부되므로 서비스는 동의 철회를 삭제
요청보다 먼저 처리해야 한다(DB는 마지막 방어선이다). `deletion_job`은 삭제
절차가 단계·카운터를 쓰므로 제외한다.

## 시험

- 역할 속성 가드는 실제 파일의 역할 이름만 시험용 이름으로 바꾼 사본으로 검사한다
  (클러스터 전역 실제 역할은 건드리지 않는다). 기존 역할에 LOGIN·SUPERUSER·
  CREATEDB·CREATEROLE·REPLICATION·BYPASSRLS가 각각 있으면 역할 이름과 속성
  문구로 거부되고, 속성이 일치하면 재사용된다.
- 부분 적용 금지: 공개 DB에 04가 만들 도메인을 미리 만들어 00~03 성공 후
  04에서 실패하게 하면 테이블·역할이 하나도 남지 않는다(임시 클러스터에서
  역할 생성분 롤백까지 증명). 개인 DB는 스키마를 미리 만들어 같은 것을 확인한다.
- 늦은 쓰기: 트리거가 개인 데이터 표 8개 전체에 있고 `deletion_job`에는 없다.
  삭제 시작 뒤 동의 부여·철회, 프로필 갱신·재생성, 업로드 UPDATE가
  `ONJ-PS-S-031`로 거부되고, 삭제 절차의 카운터 갱신과 다른 사람의 쓰기는
  통과한다. 변이 시험이 트리거를 풀면 같은 입력이 통과함을 보인다.

## 실행 결과

| 실행 | 결과 | 로그 |
|---|---|---|
| `bash infra/db/public/test.sh` (임시 클러스터 PostgreSQL 17.12) | 244/0 (수정 전 기준선 190/0) | [db-test.log](../../../tools/evidence/audit13-db-apply-hardening/db-test.log) |
| 같은 시험을 `ONJEON_DB_ADMIN_URL` 경로로 두 번(역할이 이미 있는 상태 포함) | 244/0 | [db-test-urlmode.log](../../../tools/evidence/audit13-db-apply-hardening/db-test-urlmode.log) |
| `python3 -m unittest discover -s tools/tests` | 2050개 통과(6 건너뜀) | [python-tools.log](../../../tools/evidence/audit13-db-apply-hardening/python-tools.log) |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests` | 103개 통과 | [runner-verify.log](../../../tools/evidence/audit13-db-apply-hardening/runner-verify.log) |
| `cargo test -p onjeon-criteria --locked` | 33개 통과 | [cargo-criteria.log](../../../tools/evidence/audit13-db-apply-hardening/cargo-criteria.log) |

## 한계

새 검사는 PostgreSQL 17.12 임시 클러스터에서만 확인했다(compose 16.15의 기존
149/0 기록은 이 변경 전 것이다). 역할 속성 가드는 `pg_roles`의 여섯 속성만
보며, 다른 특권 역할의 구성원인 간접 승계는 검사하지 않는다. TEMPORARY는
어떤 역할에도 주지 않지만 슈퍼유저·DB 소유자는 여전히 임시 표를 만들 수 있다.
자세한 내용은 [증거 README](../../../tools/evidence/audit13-db-apply-hardening/README.md) 참조.