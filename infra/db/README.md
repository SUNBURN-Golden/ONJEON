# infra/db — 공개·개인 분리 DB 스키마 (T-CT-05)

두 DB를 따로 둔다(I12, BLUEPRINT §4). 이 디렉터리는 **스키마와 제약**이다. 서비스 코드(적재기·릴리스 빌더·개인 서비스)는 T-KN-04·T-KN-07·T-PS-01 등 후속 과제이며, 여기 있는 제약은 그 서비스가 우회하지 못하는 마지막 방어선이다. 근거 문서는 `docs/blueprint/proposals/설계검토_결과/02_구현계약.md` §1.2~§1.6·§8.2(채택된 정본이 아니라 설계 담당 판단. 채택 전까지 이 스키마도 검토본 구현이다)다.

| 디렉터리 | 대상 DB | 내용 |
|---|---|---|
| `public/` | 공개 영역 DB | 역할(`00_roles.sql`), 15개 테이블(+보조 표 `conflict_member`)·제약·트리거(`01_schema.sql`), 권한(`02_grants.sql`), 릴리스 엔진 빌드 식별자(`03_engine_version.sql`), 파생 가격 계산 기록(`04_premium_derivation.sql`), 금액을 모르는 관측의 NULL 금액·사유(`05_premium_unknown_amount.sql`), 비교 자격의 금액 상태·납입주기·비교 기준(`06_premium_eligibility_state.sql`), 원시 가격 보존·구성·비교 기준(07~09), `apply.sh`, **시험 `test.sh`**, 어휘 대조 `tests/test_vocab_sync.py`, 실행 기록 `evidence/test.log`(임시 PostgreSQL 17)·`evidence/test_compose_pg16.log`(compose의 16.15) |
| `criteria/` | 공개 영역 DB의 `criteria` 스키마 | `criterion`·`criterion_version`·`criterion_source`(`01_criteria.sql`), 권한(`02_grants.sql`). `public/apply.sh`가 함께 적용한다 |
| `personal/` | 개인 영역 DB (다른 서버) | `personal` 스키마 9개 테이블(`01_schema.sql`), 권한(`02_grants.sql`), 계약 구성 금액·`value_state` 계약(`03_components_value_state.sql`), `apply.sh` |

## 적용

```sh
# 관리 역할(슈퍼유저)로, 비밀번호는 PGPASSWORD 환경 변수로 준다. 명령줄·파일에 쓰지 않는다.
bash infra/db/public/apply.sh   postgresql://<admin>@<public-db-host>:<port>/<db>
bash infra/db/personal/apply.sh postgresql://<admin>@<private-db-host>:<port>/<db>
```

마이그레이션은 한 번 적용하는 판이다. `apply.sh`는 전체 파일을 **하나의 트랜잭션**으로 적용한다: 뒤 파일이 실패하면 앞 파일의 역할·스키마·권한도 함께 롤백되어 부분 적용 상태가 남지 않는다. 다시 적용하면 거부된다. 변경은 새 번호의 파일로 낸다. `infra/compose`의 DB 초기화(`zone-init.psql`)는 앱 로그인 역할과 큐만 만들므로 순서는 *compose 기동 → apply.sh*다. 이 순서를 compose 스택(`postgres:16.15-alpine`)의 실제 두 DB(`onjeon_public`, `onjeon_private`)에서 한 번 실행해 확인했다(`public/evidence/test_compose_pg16.log` 뒷부분: 적용 성공, 재적용 거부, 앱 로그인 역할은 그룹 역할 구성원이 아니라서 도메인 표를 읽지 못함). compose는 이 디렉터리를 아직 자동 적용하지 않는다(그 연결은 `infra/compose/**` 소유 과제의 일이다).

공개 DB에 이미 02까지 적용했다면 관리 역할의 접속 환경 변수(`PGDATABASE` 등)를 설정하고 저장소 루트에서 03~12를 차례로 적용한다. 새 DB에서는 `public/apply.sh`가 12까지 실행한다. 04는 `derivation_kind` 도메인과 `premium_observation`의 파생 계산 열·제약을, 05는 `raw_amount`의 NULL 허용·`unknown_reason` 열·금액↔`value_state` 제약을 추가하며, 이미 적용한 DB에는 다시 적용하지 않는다. 05는 금액을 모르는 상태(`observed`·`derived`가 아님)인 기존 행이 있으면, 이 마이그레이션 안에서만 append_only를 잠시 끄고 그 행의 숫자를 NULL로 바꾸며 이유가 없으면 이전 사유를 남긴다. 행 id는 유지하고, 끝나면 append_only를 다시 켠다.
06은 비교 자격에 `value_state=observed|derived`·`payment_cycle`·`comparison_basis_id`를 요구하도록 `chk_premium_raw_vs_eligible`을 좁힌다.
12는 새 릴리스의 null 구성원과 자기 대체를 거부하며, 본문 판 각 부분의 SHA-256 지문을 확인한다. 기존 불변 행은 변경하지 않는다.

```sh
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/03_engine_version.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/04_premium_derivation.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/05_premium_unknown_amount.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/06_premium_eligibility_state.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/07_premium_raw_conditions.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/08_premium_components.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/09_premium_comparison_basis.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/10_premium_integrity.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/11_serialize_corrections.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/public/12_manifest_and_edition_validation.sql
```

개인 DB에 이미 02까지 적용했다면 03~05를 순서대로 적용한다. 새 DB에서는 `personal/apply.sh`가 05까지 실행한다. 03은 `vocab_value_state` 도메인과 `personal.components_valid`의 금액·`value_state` 계약을 추가하며, 새 계약을 만족하지 못하는 기존 `contract_snapshot` 행이 있으면 그 수를 알리고 거부한다(이 표는 UPDATE할 수 있으므로 행을 고친 뒤 다시 적용한다). 05는 계약 구성·계획·삭제 단계·결론 의존 기록의 필수 JSON 값에 null을 허용하지 않는다. 기존 행도 검사하므로 위반 행을 고친 뒤 적용한다.

```sh
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/personal/03_components_value_state.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/personal/04_person_isolation.sql
psql -X -v ON_ERROR_STOP=1 --single-transaction -f infra/db/personal/05_required_json_properties.sql
```

## 시험

```sh
bash infra/db/public/test.sh    # 임시 DB에서 새 설치, 공개 DB의 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09와 개인 DB의 01 → 03 → 04 → 05 업그레이드, 스키마 제약을 검증한다

# compose 스택(bash infra/compose/up.sh)의 공개 DB에서 돌릴 때. 관리 역할 이름은 .env의 PUBLIC_DB_ADMIN_USER,
# 비밀번호는 .env의 PUBLIC_DB_ADMIN_PASSWORD 값을 PGPASSWORD 환경 변수로만 넘긴다(명령줄·URL·파일에 쓰지 않는다).
PGPASSWORD="<.env의 PUBLIC_DB_ADMIN_PASSWORD>" ONJEON_DB_ADMIN_URL=postgresql://onjeon_pub_admin@127.0.0.1:15432/postgres bash infra/db/public/test.sh
```

시험 파일은 `infra/db/public/test.sh`다. 이 과제의 허용 경로가 `infra/db/public|personal|criteria/**`와 이 README뿐이라 `infra/db/test.sh` 자리에는 둘 수 없다.

- 서버: `ONJEON_DB_ADMIN_URL=postgresql://<슈퍼유저>@host:port/postgres`(예: compose의 공개 DB, 비밀번호는 `PGPASSWORD`)로 기존 서버를 쓰거나, `initdb`·`pg_ctl`·`psql`이 PATH(또는 `ONJEON_PG_BIN`)에 있으면 임시 클러스터를 띄운다. Debian/Ubuntu처럼 `initdb`·`pg_ctl`이 PATH에 없고 `/usr/lib/postgresql/<판>/bin`에만 있으면 그중 가장 높은 판을 스스로 찾아 쓴다(첫 줄 `server:`에 어느 바이너리를 썼는지 적는다). `ONJEON_PG_BIN`을 주면 그것이 우선이고, 거기에 바이너리가 없으면 찾지 않고 실패한다. 둘 다 없으면 **통과가 아니라 실패**(`NOT RUN`)로 끝난다. 기존 서버를 쓸 때도 임시 DB 셋만 만들었다 지우며, 클러스터 전역 역할 네 개(NOLOGIN)가 남는다.
- 거부 시험은 "실패했다"만 보지 않고 제약 이름 등 **이유 문구**를 확인한다. 마지막 변이 시험은 제약 하나를 풀고 같은 입력이 통과함을 보인다(개인 영역 트리거 변이는 `$PRV` 복제본에서 한다).
- 적용 자체도 시험한다: `00_roles.sql`이 속성 다른 같은 이름 역할의 재사용을 거부하는지(클러스터 전역 실제 역할은 건드리지 않고 파일의 역할 이름만 시험용 이름으로 바꿔 검사), `apply.sh`의 뒤 파일이 실패하면 앞 파일의 역할·스키마까지 롤백되는지(부분 적용 없음), 두 DB에서 PUBLIC의 CONNECT·TEMPORARY가 회수되고 역할별 CONNECT가 의도대로인지, 늦은 쓰기 거부가 `profile`·`consent`(INSERT·UPDATE)까지 덮는지 본다.
- `tests/test_vocab_sync.py`: SQL의 `vocab_*` 도메인이 `packages/schemas/vocabulary.json`과 값까지 같은지, `node.kind`가 온톨로지 tbox 클래스의 부분집합인지 대조한다. 어휘가 바뀌면 이 시험이 실패한다(정본은 여기서 고치지 않는다).
- `evidence/test.log`는 환경 변수 없이 `bash infra/db/public/test.sh`만 실행한 기록이다(PostgreSQL 17.12 임시 클러스터, 바이너리는 위 자동 탐색으로 찾았다. [Audit 13 적용 강화](../../tools/evidence/audit13-db-apply-hardening/README.md) 뒤 244/0). `evidence/test_compose_pg16.log`는 `infra/compose` 스택(`postgres:16.15-alpine`, 작업 VM에 임시로 올린 Docker 데몬)의 공개 DB 서버와 개인 DB 서버 각각에서 위 URL 경로로 돌린 기록(둘 다 149/0)이고, 이어서 compose가 만든 실제 두 DB에 `apply.sh`를 적용한 결과와 `down.sh --purge` 뒤 남은 것이 없음을 담았다.

## 역할 (I12)

로그인 없는 그룹 역할 4종. 서비스 계정은 이 역할의 구성원으로 만든다(`GRANT data_writer TO <계정>`). DELETE·TRUNCATE 권한은 누구에게도 없다(삭제는 개인 영역의 `deletion_job` 절차, 공개 영역은 불변).

같은 이름의 역할이 이미 있으면 `00_roles.sql`은 여섯 속성(NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS)을 확인한 뒤에만 재사용한다. 속성이 다르면 역할 이름과 어긋난 속성을 밝히며 실패한다(조용한 재사용 없음).

두 DB 모두 데이터베이스의 CONNECT·TEMPORARY를 PUBLIC에서 회수한다(`02_grants.sql`). 공개 DB는 네 그룹 역할에, 개인 DB는 `personal`에만 CONNECT를 연다: 공개 쓰기 역할은 개인 DB에 접속 자체가 안 된다. TEMPORARY는 어떤 역할에도 주지 않는다(슈퍼유저·DB 소유자는 여전히 임시 표를 만들 수 있다).

| 역할 | 공개 DB | 개인 DB |
|---|---|---|
| `data_writer` | 관측·구획·조항·원시 가격·공백·확보 작업 쓰기, 판단 읽기 | 접근 없음 |
| `knowledge_writer` | 본문 판·계열·노드·코드 체계·검수 결정·주장·가격·충돌·공백·릴리스 쓰기, 릴리스 철회 표시 | 접근 없음 |
| `criteria_writer` | `criteria` 스키마 쓰기 | 접근 없음 |
| `personal` | **공개 지식 읽기 전용**(원본·관측·검수 결정·확보 작업은 못 읽음). 쓰기 전부 거부 | `personal` 스키마 전체(삭제 작업 표는 DELETE 불가) |

## 제약 대응표

| 요구 | 제약 | 위치 |
|---|---|---|
| I7·I8 가격은 조건·구성·기준일·근거·납입주기·비교 기준 없이 비교에 쓰이지 않는다 | `chk_premium_raw_vs_eligible`(조건·구성·기준일·accepted + `value_state=observed\|derived`·`payment_cycle`·`comparison_basis_id`), `premium_basis_guard`, `chk_premium_missing_*`, `chk_premium_amount_matches_value_state`(관측·파생이 아니면 `raw_amount` NULL), `chk_premium_unknown_reason_matches_value_state`, `evidence`·`observed_at` NOT NULL | `premium_observation` |
| I1 가입금액을 읽지 못한 상태를 숫자로 바꾸지 않는다 | `personal.components_valid`(`insured_amount_krw`는 `value_state`가 observed/derived일 때만 숫자, 그 외에는 없거나 null + 공백 아닌 `unknown_reason`) | 개인 `contract_snapshot.components` |
| K8 / I12 공개 스키마에 개인 식별자 금지 | `chk_no_private_ids` 트리거(모든 텍스트 열·jsonb 값과 키·배열), `personal` 역할의 쓰기 권한 없음 | 모든 공개·criteria 테이블 |
| accepted ⇒ ReviewDecision | `chk_accepted_needs_decision`(CHECK + 결정 outcome=accepted 확인), `review_decision`의 `chk_review_families`(계열 2개 이상)·`chk_review_accepted_complete` | `assertion`, `premium_observation` |
| fixture ⇒ not accepted | `chk_fixture_never_accepted` | `assertion`, `premium_observation` |
| K1 C0 근거 | `chk_c0_basis`(약관·특약 약관·별표 구획의 조항 + 그 구획의 accepted `realizes`) | `assertion` 트리거 |
| K14 판 동일성 | `chk_realizes_fingerprint`(지문 있는 확정 구획 + 구획 관측 근거, 원본 해시만으로는 거부) | `assertion` 트리거 |
| 구획·본문 판 FK | `fk_segment_raw`, `fk_clause_segment`, `fk_realizes_segment`, `fk_realizes_edition`, `fk_segment_of_raw`, `fk_in_segment_clause`, `fk_edition_of_lineage` | `document_segment`, `clause`, `assertion`의 생성 열 `ref_*` |
| 정정 사슬 | `chk_assertion_correction`, `chk_supersedes_linear`(지연 제약) | `assertion` |
| K15 릴리스 고정 | `release_manifest_guard`(구성원 존재·정렬·유일, production에 fixture·test 결정 금지(B10), 고정 뒤 철회 표시 외 변경 금지) | `release_manifest` |
| B8 코드 체계 | `chk_code_system_official_source`, `chk_code_system_fixture_name` | `code_system` |
| 판단 기준 판 (§1.5) | 출처 1개 이상(`chk_criterion_version_has_source`, 지연), 정정은 새 판 + `supersedes`(`chk_criterion_supersedes`, 같은 판 이중 대체 불가), 수정·삭제 불가 | `criteria.*` |
| 삭제 중 늦은 쓰기 (§7.2) | `ONJ-PS-S-031` 트리거(INSERT·UPDATE) | 개인 데이터 표 전체: `profile`·`consent`·`upload`·`contract_snapshot`·`user_assumption`·`evaluation`·`conclusion_dependency`·`plan`. `deletion_job`만 제외 — 삭제 절차 자체가 그 표에 쓴다(단계·카운터) |

불변 테이블(`raw_asset`·`observation`·`document_segment`·`clause`·`terms_*`·`node`·`code_system`·`review_decision`·`assertion`·`premium_observation`·`conflict`·`conflict_member`·`gap`, `criteria.*`)은 UPDATE·DELETE·TRUNCATE가 소유자에게도 거부된다(`append_only`). 정정은 새 행이다. `acquisition_task`(운영 상태)는 가변이고 릴리스 밖이다.

## 해석과 한계 (정직한 기록)

- **I7 원시 관측 보존.** [ADR-0024](../../docs/decisions/ADR-0024-원시-가격-보존과-비교-자격.md)에 따라 07은 근거·관측 시각과 함께 조건 공백을 `missing_dimensions`에 기록한다. 금액 미확인 시 사유와 NULL을 요구하고 관측·파생한 0원은 보존한다. 08은 가격 대상·원문 판·적용 기간과 담보별 구성·가입금액을 확인한다. 09는 불변 `premium_comparison_basis`에 등록된 필수 차원과 조건을 확인한다. 과거 릴리스 재현에는 `premium_observation_content`를 쓰고, 현재 비교에는 해당 릴리스 구성원 중 `premium_comparison_candidates`만 쓴다.

- **K16(판의 근거 묶음 완전성)·K12·B1·B4는 DB가 아니다.** 판 구성 덮음 여부, 코드 우주 비교, R2 관측 목록 대조, 적재기 경로 allowlist는 적재기·릴리스 빌더(T-KN-04·T-KN-07) 몫이다. 이 스키마는 `terms_edition.parts`(역할·지문)와 `realizes` 지문 요건까지만 강제한다. `fk_evidence_clause`는 계약대로 FK가 아니며 `evidence`는 jsonb다.
- `content_sha256` 재계산, `criteria_release`·`criteria_application`(서비스 적용 승인 관문, D-08), `release_notice`, 오류 신고 격리 테이블, `need_result`는 이 과제의 산출물 목록 밖이다.
- K8은 문자열 접두어 검사다: `contract:` 등이 **값의 시작이거나 영문·숫자·밑줄이 아닌 문자 바로 뒤**에 오면 거부한다. 자연어 설명에 우연히 들어간 같은 모양도 거부된다(허용 쪽 오류보다 거부 쪽 오류를 택했다).
- 개인 영역의 `components`·`plan.items` 등 jsonb 안쪽은 어휘 값과 필수 키만 확인한다. 나머지 모양은 `packages/schemas`의 JSON 스키마 검증 몫이다.
- 원문 발췌는 저장하지 않는다(`clause.quote_sha256`만). PDF 비밀번호 열은 없다.
- 이 스키마의 설계 근거 문서가 아직 채택본이 아니므로 이름·열은 채택 과정에서 바뀔 수 있다. 바뀌면 새 번호 마이그레이션이다.
- 05·06을 포함한 새 설치와 02→03→04→05→06 업그레이드는 PostgreSQL 17.12 임시 클러스터에서 199개 점검을 통과했다([Audit 10 증거](../../tools/evidence/audit10-premium-eligibility-check/README.md)). 03을 포함한 이전 점검 기록은 [Audit 7 검증 기록](../../tools/evidence/audit7-engine-version-bump/README.md)이다. compose의 16.15 두 서버에서 기록한 149/0은 03 도입 전 스키마의 결과다. 다른 메이저 판은 확인하지 않았다. 생성 열, 도메인, 지연 제약 트리거, jsonb만 쓴다.
- **가드 함수와 TEMP.** 다른 표를 읽는 가드 함수(`assertion_guard`·`premium_guard`·`release_manifest_guard`)는 `search_path = public, pg_temp`로 고정하고 `02_grants.sql`이 데이터베이스의 TEMPORARY 권한을 PUBLIC에서 회수한다. 슈퍼유저·DB 소유자는 여전히 임시 표를 만들 수 있다. 릴리스의 철회·대체 표시는 한 방향이다(철회 취소·사유 변경·대체 대상 재지정·자기 대체 거부). B5(fixture_only 규칙 거부)는 DB가 아니라 릴리스 빌더 몫이다. `conditions`는 비어 있지 않은 객체이기만 하면 되며 값의 의미는 보지 않는다.
- **가드 함수와 TEMP·CONNECT.** 다른 표를 읽는 가드 함수(`assertion_guard`·`premium_guard`·`release_manifest_guard`)는 `search_path = public, pg_temp`로 고정하고, 두 DB의 `02_grants.sql`이 데이터베이스의 CONNECT·TEMPORARY 권한을 PUBLIC에서 회수한다(CONNECT는 위 역할 절처럼 필요한 역할에만 연다). 슈퍼유저·DB 소유자는 여전히 임시 표를 만들 수 있다. 릴리스의 철회·대체 표시는 한 방향이다(철회 취소·사유 변경·대체 대상 재지정·자기 대체 거부). B5(fixture_only 규칙 거부)는 DB가 아니라 릴리스 빌더 몫이다. `conditions`는 비어 있지 않은 객체이기만 하면 되며 값의 의미는 보지 않는다.
