# audit13-db-apply-hardening evidence

기록일: 2026-12-12. 노드: `audit13-db-apply-hardening`. 기준 커밋 `222da8c06b9330f49670b6f0a32fb2f0e961d643`.

## 감리 지적과 수정

### 원래 지적 (Audit 13)

1. 개인 영역 `apply.sh`가 데이터베이스의 CONNECT·TEMPORARY를 PUBLIC에서 회수하지 않았다(공개 영역은 `public/02_grants.sql`의 TEMPORARY 회수만 있었다).
2. `00_roles.sql`이 같은 이름의 기존 역할을 속성 확인 없이 조용히 재사용했다(예: 이미 있는 `personal`이 LOGIN·SUPERUSER여도 그대로 통과).
3. `public/apply.sh`가 파일마다 별도 트랜잭션으로 실행해 `01_schema.sql` 머리의 "단일 트랜잭션" 문장과 어긋났다(뒤 파일이 실패해도 앞 파일의 스키마·권한이 남는 부분 적용).
4. 늦은 쓰기 거부 트리거(`ONJ-PS-S-031`)가 `personal.profile`·`personal.consent`를 빠뜨렸다. 삭제 시작 뒤 동의 부여·철회와 프로필 재생성이 통과했다.

### 수정

| 위치 | 변경 |
|---|---|
| `infra/db/personal/02_grants.sql` | `REVOKE CONNECT, TEMPORARY ON DATABASE … FROM PUBLIC` + `GRANT CONNECT … TO personal`. 공개 쓰기 역할은 개인 DB에 접속 자체가 안 된다 |
| `infra/db/public/02_grants.sql` | 기존 TEMPORARY 회수를 CONNECT·TEMPORARY 회수로 확장 + 네 그룹 역할에 CONNECT 부여. TEMPORARY는 어떤 역할에도 주지 않는다 |
| `infra/db/public/00_roles.sql`, `infra/db/personal/00_roles.sql` | 기존 역할의 여섯 속성(rolcanlogin·rolsuper·rolcreatedb·rolcreaterole·rolreplication·rolbypassrls)을 확인하고, 어긋나면 역할 이름과 속성을 밝히며 `RAISE EXCEPTION`. 일치할 때만 재사용 |
| `infra/db/public/apply.sh`, `infra/db/personal/apply.sh` | 파일별 `run` 호출 대신 **단일 `psql --single-transaction` 호출에 모든 `-f`**를 넘긴다. 뒤 파일 실패 시 역할·스키마·권한 전체 롤백(부분 적용 없음) |
| `infra/db/personal/01_schema.sql` | `reject_late_write` 트리거를 `profile`·`consent`에도 부착(INSERT·UPDATE). `deletion_job`만 제외 — 삭제 절차 자체가 그 표에 쓴다 |
| `infra/db/public/test.sh` | 아래 시험 추가. 변이 시험(`mutate`)에 복제본 지정 인자 추가(개인 영역 변이는 `$PRV` 복제) |
| `infra/db/README.md`, 각 파일 머리말 | 단일 트랜잭션·역할 속성 검사·CONNECT/TEMPORARY 회수·트리거 범위를 문서에 반영 |

## 추가한 시험 (`infra/db/public/test.sh`)

- **역할 속성 가드**: 실제 `00_roles.sql`(공개·개인 둘 다)의 역할 이름만 시험용 이름으로 바꾼 사본으로, 기존 역할에 LOGIN·SUPERUSER·CREATEDB·CREATEROLE·REPLICATION·BYPASSRLS가 각각 있으면 역할 이름+속성 문구로 거부됨을 본다(6×2). 속성이 일치하면 재사용 성공. 클러스터 전역 실제 역할 네 개는 건드리지 않는다(공유 서버 시험에서도 안전).
- **단일 트랜잭션(부분 적용 금지)**: 공개 DB에 04가 만들 도메인(`vocab_derivation_kind`)을 미리 만들어 00~03은 성공하고 04에서 실패하게 한 뒤, 테이블이 하나도 남지 않고 미리 만든 도메인은 그대로이며 **역할도 생성되지 않았음**(00 롤백)을 확인한다. 개인 DB는 `personal` 스키마를 미리 만들어 01이 실패하게 하고 같은 것을 확인한다. 임시 클러스터(역할이 없는 상태)에서는 역할 롤백이 완전히 증명되고, 공유 서버에서는 "새 역할이 생기지 않음"까지 확인한다.
- **데이터베이스 권한**: 두 DB에서 PUBLIC의 CONNECT·TEMPORARY가 회수됐는지(`aclexplode`, grantee 0), 공개 DB는 네 역할에 CONNECT가 있고 TEMPORARY는 없는지, 개인 DB는 `personal`만 CONNECT가 있고 쓰기 역할 3종은 CONNECT가 없는지, `personal`의 `CREATE TEMP TABLE`이 "permission denied to create temporary tables"로 거부되는지 본다.
- **늦은 쓰기 범위**: 트리거가 개인 데이터 표 8개 전체에 있고 `deletion_job`에는 없는지(구조). 삭제 시작 뒤 동의 부여(INSERT)·동의 철회(UPDATE)·프로필 UPDATE·업로드 UPDATE가 `ONJ-PS-S-031`로 거부되는지, 삭제된 사람의 프로필 재생성이 거부되는지, 삭제 절차 자체의 카운터 갱신은 통과하는지, 다른 사람의 프로필·동의는 영향 없는지(행위).
- **변이 시험**: `$PRV` 복제본에서 `reject_late_write`를 `consent`/`profile`에서 각각 풀면 같은 입력이 통과함 — 거부가 그 트리거 때문이었음을 증명.
- **정적 검사**: 두 `apply.sh`가 정확히 하나의 `psql --single-transaction` 호출인지, 모든 마이그레이션 파일을 `-f`로 나열하는지.

## 실행 결과

시험 머신에 PostgreSQL 서버 바이너리가 없어(client만 설치) `postgresql-17`(17.12)을 설치했다. 시스템 클러스터는 만들지 않았고(`create_main_cluster = false`), 시험은 `test.sh`가 띄우는 소켓 전용 임시 클러스터에서 돌았다.

| 실행 | 결과 | 로그 |
|---|---|---|
| `bash infra/db/public/test.sh` (env 없음, 임시 클러스터 PostgreSQL 17.12) | **244/0** (수정 전 기준선 190/0) | [db-test.log](db-test.log) · [infra/db/public/evidence/test.log](../../../infra/db/public/evidence/test.log) |
| `ONJEON_DB_ADMIN_URL=postgresql://postgres@127.0.0.1:55432/postgres bash infra/db/public/test.sh` (TCP 임시 클러스터, 역할이 이미 있는 상태에서 두 번째 실행) | 244/0 — 공유 서버 경로(기존 역할 재사용·역할 속성 가드·부분 적용 금지) 확인 | [db-test-urlmode.log](db-test-urlmode.log) |
| `python3 -m unittest discover -s tools/tests` | 2050개 통과(6 건너뜀: 로컬 원본 보관소 부재 2·pdftotext 부재 3·botocore가 If-None-Match 지원 1 — 모두 환경 의존성) | [python-tools.log](python-tools.log) |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests` | 103개 통과 | [runner-verify.log](runner-verify.log) |
| `cargo test -p onjeon-criteria --locked` (infra/db를 읽는 유일한 Rust 소비자) | 33개 통과 | [cargo-criteria.log](cargo-criteria.log) |

Rust 전체 워크스페이스 시험은 돌리지 않았다: 이 노드의 변경은 `infra/db/**`와 문서뿐이고, Rust 코드 중 `infra/db`를 읽는 것은 `services/criteria`의 `infra/db/criteria/01_criteria.sql`(변경 없음) 참조뿐이다.

## 한계 (정직한 기록)

- 새 검사는 PostgreSQL 17.12 임시 클러스터에서만 확인했다. compose의 16.15 두 서버에서 기록한 기존 증거(149/0)는 이 변경 전 것이다. 16에서 같은 검사를 다시 돌린 기록은 없다.
- 늦은 쓰기 거부는 §7.2의 문장("삭제 시작 뒤 도착한 쓰기는 거부한다")대로 `profile`·`consent`의 INSERT·UPDATE 모두를 막는다. 동의 철회도 삭제 시작 뒤에는 거부되므로, 서비스는 동의 철회를 삭제 요청보다 먼저 처리해야 한다(DB는 마지막 방어선이지 절차 순서를 정하는 곳이 아니다). `deletion_job`은 삭제 절차가 쓰므로 제외한다.
- TEMPORARY는 어떤 역할에도 주지 않는다. 슈퍼유저·DB 소유자는 여전히 임시 표를 만들 수 있다(기존 한계 그대로).
- 역할 속성 가드는 `pg_roles`의 여섯 속성만 본다. 기존 역할이 다른 특권 역할의 구성원인 경우(간접 승계)는 검사하지 않는다.
- CONNECT 회수 뒤 서비스 계정은 그룹 역할의 구성원이어야 접속할 수 있다(README의 기존 계정 방식). compose의 앱 로그인 역할은 `zone-init.psql`이 이미 명시적 CONNECT를 준다.
- 공유 서버(`ONJEON_DB_ADMIN_URL`) 시험에서 역할 롤백 확인은 "새 역할이 생기지 않음"까지만 증명한다(역할이 이미 있으면 00은 생성을 건너뛴다). 임시 클러스터 경로에서는 생성분 롤백까지 완전히 증명된다.