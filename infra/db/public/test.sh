#!/usr/bin/env bash
# 공개·개인·기준 스키마의 제약 시험 (T-CT-05). 실제 PostgreSQL에서 마이그레이션을 적용하고 제약이 거부해야 할 것을 거부하는지 본다.
#
# 서버 선택(순서대로):
#   1) ONJEON_DB_ADMIN_URL=postgresql://<관리 역할>@host:port/postgres — 이미 떠 있는 서버(예: infra/compose의 공개 영역 DB). 관리 역할은 슈퍼유저여야 한다
#      (SET ROLE로 네 역할을 흉내 내고 임시 DB를 만든다). 비밀번호는 PGPASSWORD로 준다. 임시 DB 셋을 만들었다 지운다.
#   2) PATH 또는 ONJEON_PG_BIN에 initdb·pg_ctl·psql이 있으면 임시 클러스터를 띄운다(소켓 전용, 시험 뒤 삭제).
#      PATH에 없으면 Debian/Ubuntu 배치(/usr/lib/postgresql/<판>/bin, 가장 높은 판)를 찾아 쓴다. 어느 바이너리를 썼는지 첫 줄에 적는다.
#   3) 둘 다 없으면 실패한다(건너뛰지 않는다: 시험하지 않은 것은 통과가 아니다).
#
# 각 거부 시험은 "실패했다"만 보지 않고 제약 이름 등 이유 문구가 맞는지도 본다. 마지막의 변이 시험은 제약을 일부러 풀면 같은 입력이 통과함을 보여 시험이 실제로 그 제약을 보고 있음을 증명한다.
set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
db_dir="$(cd "$here/.." && pwd)"
repo_root="$(cd "$db_dir/../.." && pwd)"

pass=0; fail=0
tmp_cluster=""
suffix="$$"
PUB="onjeon_dbtest_pub_$suffix"; PRV="onjeon_dbtest_prv_$suffix"; MUT="onjeon_dbtest_mut_$suffix"; GUARD="onjeon_dbtest_guard_$suffix"; ATOM="onjeon_dbtest_atom_$suffix"
EGUARD="onjeon_dbtest_eguard_$suffix"
AGUARD="onjeon_dbtest_aguard_$suffix"; PUP="onjeon_dbtest_pup_$suffix"
# 역할 속성 시험용 이름(클러스터 전역 실제 역할 네 개는 건드리지 않는다).
R1="onjeon_dbtest_dw_$suffix"; R2="onjeon_dbtest_kw_$suffix"; R3="onjeon_dbtest_cw_$suffix"; R4="onjeon_dbtest_p_$suffix"
admin_base=""

say() { printf '%s\n' "$*"; }
ok() { pass=$((pass + 1)); say "PASS  $1"; }
bad() { fail=$((fail + 1)); say "FAIL  $1"; [ $# -ge 2 ] && printf '%s\n' "$2" | sed 's/^/        /' | head -12; }

cleanup() {
  if [ -n "${admin_base:-}" ] || [ -n "${tmp_cluster:-}" ]; then
    for d in "$PUB" "$PRV" "$MUT" "$GUARD" "$EGUARD" "$AGUARD" "$PUP" "$ATOM"; do psql_admin postgres -c "DROP DATABASE IF EXISTS \"$d\"" >/dev/null 2>&1; done
    for r in "$R1" "$R2" "$R3" "$R4"; do psql_admin postgres -c "DROP ROLE IF EXISTS \"$r\"" >/dev/null 2>&1; done
  fi
  rm -f "/tmp/onjeon-dbtest-roles.$$" "/tmp/onjeon-dbtest-rg.$$" "/tmp/onjeon-dbtest-atom.$$"
  if [ -n "$tmp_cluster" ]; then
    "$PG_CTL" -D "$tmp_cluster/data" -m immediate stop >/dev/null 2>&1
    rm -rf "$tmp_cluster"
  fi
}
trap cleanup EXIT

# --- 서버 준비 ------------------------------------------------------------------------------------
pgbin="${ONJEON_PG_BIN:-}"
if [ -z "$pgbin" ] && [ -z "${ONJEON_DB_ADMIN_URL:-}" ] && ! command -v initdb >/dev/null 2>&1; then
  # Debian/Ubuntu는 initdb·pg_ctl을 PATH에 두지 않는다(psql 래퍼만). 설치된 판 중 가장 높은 것을 쓴다.
  for d in $(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -t/ -k5,5n -r); do
    [ -x "$d/initdb" ] && [ -x "$d/pg_ctl" ] && [ -x "$d/psql" ] && { pgbin="$d"; break; }
  done
fi
[ -n "$pgbin" ] && PATH="$pgbin:$PATH"
if [ -n "${ONJEON_DB_ADMIN_URL:-}" ]; then
  admin_base="${ONJEON_DB_ADMIN_URL%/*}"
  command -v psql >/dev/null 2>&1 || { say "psql not found"; exit 1; }
  psql_admin() { local d="$1"; shift; psql -X -q -v ON_ERROR_STOP=1 --dbname "$admin_base/$d" "$@"; }
elif command -v initdb >/dev/null 2>&1 && command -v pg_ctl >/dev/null 2>&1 && command -v psql >/dev/null 2>&1; then
  PG_CTL="$(command -v pg_ctl)"
  tmp_cluster="$(mktemp -d "${TMPDIR:-/tmp}/onjeon-dbtest.XXXXXX")"
  initdb -D "$tmp_cluster/data" -A trust -U postgres >/dev/null 2>&1 || { say "initdb failed"; exit 1; }
  "$PG_CTL" -D "$tmp_cluster/data" -o "-c listen_addresses='' -k $tmp_cluster -c fsync=off" -l "$tmp_cluster/log" -w start >/dev/null 2>&1 || { say "pg_ctl start failed"; exit 1; }
  export PGHOST="$tmp_cluster" PGUSER=postgres
  psql_admin() { local d="$1"; shift; psql -X -q -v ON_ERROR_STOP=1 --dbname "$d" "$@"; }
else
  say "no PostgreSQL available: set ONJEON_DB_ADMIN_URL (compose DB) or put initdb/pg_ctl/psql on PATH (ONJEON_PG_BIN)."
  say "RESULT: NOT RUN (this is not a pass)"
  exit 1
fi

# --- 도우미 --------------------------------------------------------------------------------------
# run_sql DB ROLE SQL  → 출력은 $out, 종료 코드는 $rc
run_sql() {
  local db="$1" role="$2" sql="$3" pre=""
  [ "$role" != "admin" ] && pre="SET ROLE $role;"
  out="$(printf '%s\n%s\n' "$pre" "$sql" | psql_admin "$db" -t -A -f - 2>&1)"; rc=$?
}
must_ok() { # NAME DB ROLE SQL
  run_sql "$2" "$3" "$4"
  if [ $rc -eq 0 ]; then ok "$1"; else bad "$1 (expected success)" "$out"; fi
}
must_fail() { # NAME DB ROLE EXPECT SQL  — EXPECT는 오류 출력에 들어 있어야 하는 문구(제약 이름 등)
  run_sql "$2" "$3" "$5"
  if [ $rc -eq 0 ]; then bad "$1 (expected rejection, but it succeeded)"
  elif [[ "$out" == *"$4"* ]]; then ok "$1"
  else bad "$1 (rejected for the wrong reason; wanted '$4')" "$out"; fi
}
q() { psql_admin "$1" -At -c "$2" 2>&1; }

rep() { printf "$1%.0s" $(seq 1 "$2"); }
uid() { printf '%026d' "$1"; }
SHA_A="$(rep a 64)"; SHA_B="$(rep b 64)"; SHA_C="$(rep c 64)"
RAW="raw:sha256:$SHA_A"
SEG="seg:aaaaaaaaaaaa:p1-3:terms:segrule-1"
SEG_NOFP="seg:aaaaaaaaaaaa:p4-6:terms:segrule-1"
SEG_SUM="seg:aaaaaaaaaaaa:p7-8:summary:segrule-1"
CL="clause:$SEG/art1#p1:docproc-text@1.0"
CL_SUM="clause:$SEG_SUM/s1#p7:docproc-text@1.0"
TED="ted:$(uid 1)"; LIN="tl:$(uid 1)"
RD_OK="rd:$(uid 1)"; RD_TEST="rd:$(uid 2)"; RD_HOLD="rd:$(uid 3)"
# upgrade용 임시 DB(MUT·EGUARD)에는 PUB의 준비 데이터가 없으므로 accepted decision을 따로 넣는다.
rd_accepted_sql="INSERT INTO review_decision (id,environment,outcome,provider_family_labels,families_count,code_checks_passed,redteam_counterexamples,cross_doc_conflict_free,prompt_version,audit_log_sha256,decided_at) VALUES ('$RD_OK','production','accepted','{family_a,family_b}',2,true,0,true,'p1','$SHA_A',now());"
EV_OBS_SEG="[{\"ref\":\"$SEG\",\"role\":\"observation\"}]"
EV_OBS_RAW="[{\"ref\":\"$RAW\",\"role\":\"observation\"}]"
EV_BASIS="[{\"ref\":\"$CL\",\"role\":\"basis\"}]"
EV_BASIS_SUM="[{\"ref\":\"$CL_SUM\",\"role\":\"basis\"}]"
# derived_sql ID PAY_CYCLE_SQL KIND DERIVATION_SQL — 완결된(조건·특약·기준일) 파생 가격 행.
# 파생 행도 I7의 필수 차원을 채워야 하므로 P와 같은 방식으로 조건·특약 구성·기준일을 넣는다.
derived_sql="INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,payment_cycle,conditions,package_binding,missing_dimensions,comparison_eligible,value_state,review_status,origin,derivation_kind,derivation) VALUES ('premium:%s','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'2026-01-01',%s,'{\"age\":\"40\"}'::jsonb,'none','{components,comparison_basis_id}',false,'derived','pending','pipeline','%s',%s);"
# D ID PAY_CYCLE_SQL KIND DERIVATION_JSON_SQL
D() { printf "$derived_sql" "$(uid "$1")" "$2" "$3" "$4"; }
# DT ID PRICE_BASIS_SQL PAY_CYCLE_SQL KIND DERIVATION_JSON_SQL — a derived row with a chosen evidence type.
table_derived_sql="INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,payment_cycle,conditions,package_binding,missing_dimensions,comparison_eligible,value_state,review_status,origin,derivation_kind,derivation) VALUES ('premium:%s','$EV_OBS_RAW'::jsonb,12000,%s,now(),'2026-01-01',%s,'{\"age\":\"40\"}'::jsonb,'none','{components,comparison_basis_id}',false,'derived','pending','pipeline','%s',%s);"
DT() { printf "$table_derived_sql" "$(uid "$1")" "$2" "$3" "$4" "$5"; }

# A ID SUBJECT PREDICATE OBJECT_SQL STATUS CRIT ORIGIN DECISION_SQL EVIDENCE_JSON [SUPERSEDES_SQL CORRECTION_SQL HOLD_SQL]
A() {
  local id="a:$(uid "$1")" sup="${10:-NULL}" cr="${11:-NULL}" hold="${12:-NULL}"
  printf "INSERT INTO assertion (id,subject,predicate,object,scope,recorded_at,observed_at,evidence,criticality,value_state,review_status,hold_reason,review_decision_id,supersedes,correction_reason,extractor_tool,extractor_version,origin,onto_version,created_by_run) VALUES ('%s','%s','%s',%s,'{}',now(),now(),'%s'::jsonb,'%s','observed','%s',%s,%s,%s,%s,'tool','1','%s','onto-0.2','run-1');\n" \
    "$id" "$2" "$3" "$4" "$9" "$6" "$5" "$hold" "$8" "$sup" "$cr" "$7"
}
MAIN_COMPONENT="{\"cov_ref\":\"cov:$TED/main\",\"insured_amount_krw\":50000000}"
RIDER_COMPONENT="{\"cov_ref\":\"cov:$TED/rider\",\"insured_amount_krw\":10000000}"
SINGLE="'[$MAIN_COMPONENT]'::jsonb"
BUNDLE="'[$MAIN_COMPONENT,$RIDER_COMPONENT]'::jsonb"

# P ID ELIGIBLE STATUS ORIGIN DECISION_SQL CONDITIONS_SQL BINDING_SQL ASOF_SQL MISSING_SQL [COMPONENTS_SQL for an 08 subject]
P() {
  local column="" value=""
  if [ "$#" -eq 10 ]; then
    column=",components,product_ref,sales_config_ref,source_revision,effective_from,effective_to"
    value=",${10},'product:fixture/plan','sc:$(uid 1)','$RAW','2026-01-01','2026-12-31'"
  fi
  printf "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,conditions,package_binding,missing_dimensions,comparison_eligible,value_state,review_status,review_decision_id,origin,comparison_basis_id,payment_cycle%s) VALUES ('premium:%s','%s'::jsonb,12000,'illustrative',now(),%s,%s,%s,%s,%s,'observed','%s',%s,'%s','cb-test','monthly'%s);\n" \
    "$column" "$(uid "$1")" "$EV_OBS_RAW" "$8" "$6" "$7" "$9" "$2" "$3" "$5" "$4" "$value"
}
members() { printf '{"raw_assets":[],"segments":[],"terms_editions":[],"terms_lineages":[],"clauses":[],"nodes":[],"assertions":%s,"conflicts":[],"gaps":[],"premium_observations":%s}' "$1" "${2:-[]}"; }
# R RELEASE_NUM KIND MEMBERS_JSON [ENGINE_VERSION [CONTENT_SHA256 [SUPERSEDED_BY_SQL]]]
R() {
  printf "INSERT INTO release_manifest (release_id,release_kind,created_at,frozen_at,members,rule_files,input_stage_edition,content_sha256,onto_version,vocabulary_version,label_dictionary_version,schema_version,extractor_versions,model_versions,engine_version,rule_schema_versions,capability_table_hash,explain_template_hash,shadow_compare_report_id,constraint_report_id,superseded_by) VALUES ('rel:20260101-%s','%s',now(),now(),'%s'::jsonb,'{}','case-0.2','%s','onto-0.2','1.6.0','dict-1','0.1.0','[]','[]','%s','[]','%s','%s','shadow-1','constraints-1',%s);\n" \
    "$1" "$2" "$3" "${5:-$SHA_A}" "${4:-engine-1}" "$SHA_B" "$SHA_C" "${6:-NULL}"
}

say "server: $(psql_admin postgres -At -c 'SHOW server_version')${tmp_cluster:+ (temporary cluster, binaries: $(dirname "$PG_CTL"))}"

# apply.sh는 psql 환경 변수/URL로 접속한다. 같은 접속 설정으로 임시 DB에 적용한다.
apply() { # DB SCRIPT
  if [ -n "${ONJEON_DB_ADMIN_URL:-}" ]; then bash "$2" "$admin_base/$1"; else bash "$2" "$1"; fi
}

say "== 00_roles: 속성이 다른 같은 이름 역할은 재사용 거부 =="
# 역할은 클러스터 전역이다: 실제 네 역할 이름은 건드리지 않고, 실제 파일의 역할 이름만 시험용 이름으로 바꿔 검사한다.
roles_tmp="/tmp/onjeon-dbtest-roles.$$"
drop_scratch_roles() { for r in "$R1" "$R2" "$R3" "$R4"; do psql_admin postgres -c "DROP ROLE IF EXISTS \"$r\"" >/dev/null 2>&1; done; }
for src in "$here/00_roles.sql" "$db_dir/personal/00_roles.sql"; do
  tag="$(basename "$(dirname "$src")")"
  sed "s/'data_writer'/'$R1'/g; s/'knowledge_writer'/'$R2'/g; s/'criteria_writer'/'$R3'/g; s/'personal'/'$R4'/g" "$src" > "$roles_tmp"
  for attr in LOGIN SUPERUSER CREATEDB CREATEROLE REPLICATION BYPASSRLS; do
    drop_scratch_roles
    psql_admin postgres -c "CREATE ROLE \"$R1\" $attr" >/dev/null 2>&1 || { bad "role guard ($tag): cannot create scratch role with $attr"; continue; }
    if psql_admin postgres -f "$roles_tmp" >/tmp/onjeon-dbtest-rg.$$ 2>&1; then
      bad "role guard ($tag): existing role with $attr was silently reused"
    elif grep -qF -- "$R1" /tmp/onjeon-dbtest-rg.$$ && grep -qF -- "$attr" /tmp/onjeon-dbtest-rg.$$; then
      ok "role guard ($tag): existing role with $attr is refused by name"
    else
      bad "role guard ($tag): refused for the wrong reason (wanted role name + $attr)" "$(cat /tmp/onjeon-dbtest-rg.$$)"
    fi
  done
  drop_scratch_roles
  psql_admin postgres -c "CREATE ROLE \"$R1\" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS" >/dev/null 2>&1
  if psql_admin postgres -f "$roles_tmp" >/tmp/onjeon-dbtest-rg.$$ 2>&1; then
    ok "role guard ($tag): same-named role with the expected attributes is reused"
  else
    bad "role guard ($tag): safe reuse failed" "$(cat /tmp/onjeon-dbtest-rg.$$)"
  fi
  drop_scratch_roles
done
rm -f "$roles_tmp" /tmp/onjeon-dbtest-rg.$$

say "== 단일 트랜잭션: 뒤 파일이 실패하면 앞 파일도 롤백된다 =="
roles_before="$(q postgres "SELECT count(*) FROM pg_roles WHERE rolname IN ('data_writer','knowledge_writer','criteria_writer','personal')")"
# 공개: 04가 만드는 도메인을 미리 만들어 00~03은 성공하고 04에서 실패하게 한다.
psql_admin postgres -c "CREATE DATABASE \"$ATOM\"" || exit 1
psql_admin "$ATOM" -c "CREATE DOMAIN vocab_derivation_kind AS text" || exit 1
if apply "$ATOM" "$db_dir/public/apply.sh" >/tmp/onjeon-dbtest-atom.$$ 2>&1; then
  bad "public apply must fail when a late file (04) fails"
else
  ok "public apply fails when 04 cannot run"
fi
[ "$(q "$ATOM" "SELECT count(*) FROM pg_tables WHERE schemaname IN ('public','criteria')")" = "0" ] \
  && ok "failed public apply left no tables: 00~03 rolled back with 04" \
  || bad "partial application: tables remain after a failed public apply"
[ "$(q "$ATOM" "SELECT count(*) FROM pg_type WHERE typname='vocab_derivation_kind'")" = "1" ] \
  && ok "rollback kept the pre-existing domain" || bad "rollback touched the pre-existing domain"
[ "$(q postgres "SELECT count(*) FROM pg_roles WHERE rolname IN ('data_writer','knowledge_writer','criteria_writer','personal')")" = "$roles_before" ] \
  && ok "failed public apply created no roles (00 rolled back)" || bad "failed public apply left roles behind"
psql_admin postgres -c "DROP DATABASE \"$ATOM\"" || exit 1
# 개인: personal 스키마를 미리 만들어 01이 첫 문장에서 실패하게 한다. 00의 역할도 롤백되어야 한다.
psql_admin postgres -c "CREATE DATABASE \"$ATOM\"" || exit 1
psql_admin "$ATOM" -c "CREATE SCHEMA personal" || exit 1
if apply "$ATOM" "$db_dir/personal/apply.sh" >/tmp/onjeon-dbtest-atom.$$ 2>&1; then
  bad "personal apply must fail when 01 fails"
else
  ok "personal apply fails when the schema already exists"
fi
[ "$(q "$ATOM" "SELECT count(*) FROM pg_tables WHERE schemaname='personal'")" = "0" ] \
  && ok "failed personal apply left no tables" || bad "partial application: tables remain after a failed personal apply"
[ "$(q postgres "SELECT count(*) FROM pg_roles WHERE rolname IN ('data_writer','knowledge_writer','criteria_writer','personal')")" = "$roles_before" ] \
  && ok "failed personal apply created no roles (00 rolled back)" || bad "failed personal apply left roles behind"
psql_admin postgres -c "DROP DATABASE \"$ATOM\"" || exit 1
rm -f /tmp/onjeon-dbtest-atom.$$

say "== 마이그레이션 적용 =="
psql_admin postgres -c "CREATE DATABASE \"$PUB\"" && psql_admin postgres -c "CREATE DATABASE \"$PRV\"" || { say "cannot create test databases"; exit 1; }
if apply "$PUB" "$db_dir/public/apply.sh" >/tmp/onjeon-dbtest-pub.$$ 2>&1; then ok "public + criteria migrations apply"; else bad "public migrations apply" "$(cat /tmp/onjeon-dbtest-pub.$$)"; exit 1; fi
if apply "$PRV" "$db_dir/personal/apply.sh" >/tmp/onjeon-dbtest-prv.$$ 2>&1; then ok "personal migrations apply"; else bad "personal migrations apply" "$(cat /tmp/onjeon-dbtest-prv.$$)"; exit 1; fi
rm -f /tmp/onjeon-dbtest-pub.$$ /tmp/onjeon-dbtest-prv.$$
if apply "$PUB" "$db_dir/public/apply.sh" >/dev/null 2>&1; then bad "re-applying must fail loudly (migrations are not idempotent)"; else ok "re-applying the schema is refused (no silent drift)"; fi

say "== 데이터베이스 권한: PUBLIC의 CONNECT·TEMPORARY 회수 =="
public_has() { # DB PRIV — PUBLIC(grantee 0)이 그 데이터베이스 권한을 가졌는가. datacl이 NULL이면 기본 권한으로 센다.
  q "$1" "SELECT count(*) FROM pg_database d, LATERAL aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a WHERE d.datname = current_database() AND a.grantee = 0 AND a.privilege_type = '$2'"
}
for db in "$PUB" "$PRV"; do
  [ "$(public_has "$db" CONNECT)" = "0" ] && ok "PUBLIC has no CONNECT on $db" || bad "PUBLIC still has CONNECT on $db"
  [ "$(public_has "$db" TEMPORARY)" = "0" ] && ok "PUBLIC has no TEMPORARY on $db" || bad "PUBLIC still has TEMPORARY on $db"
done
for r in data_writer knowledge_writer criteria_writer personal; do
  [ "$(q "$PUB" "SELECT has_database_privilege('$r', current_database(), 'CONNECT')")" = "t" ] && ok "$r may CONNECT to the public DB" || bad "$r cannot CONNECT to the public DB"
  [ "$(q "$PUB" "SELECT has_database_privilege('$r', current_database(), 'TEMPORARY')")" = "f" ] && ok "$r has no TEMPORARY on the public DB" || bad "$r has TEMPORARY on the public DB"
done
[ "$(q "$PRV" "SELECT has_database_privilege('personal', current_database(), 'CONNECT')")" = "t" ] && ok "personal may CONNECT to the personal DB" || bad "personal cannot CONNECT to the personal DB"
[ "$(q "$PRV" "SELECT has_database_privilege('personal', current_database(), 'TEMPORARY')")" = "f" ] && ok "personal has no TEMPORARY on the personal DB" || bad "personal has TEMPORARY on the personal DB"
for r in data_writer knowledge_writer criteria_writer; do
  [ "$(q "$PRV" "SELECT has_database_privilege('$r', current_database(), 'CONNECT')")" = "f" ] && ok "$r cannot CONNECT to the personal DB" || bad "$r can CONNECT to the personal DB"
done
must_fail "personal cannot create TEMP tables in the personal DB" "$PRV" personal "permission denied to create temporary tables" "CREATE TEMP TABLE sneaky_tmp (x int);"

say "== 공개 DB 02 → 03 → 04 → 05 업그레이드 =="
# 뒤의 변이 시험이 재사용할 임시 DB에 기존 마이그레이션을 02까지 적용한다.
psql_admin postgres -c "CREATE DATABASE \"$MUT\"" || exit 1
psql_admin "$MUT" --single-transaction -f "$here/00_roles.sql" -f "$here/01_schema.sql" \
  -f "$db_dir/criteria/01_criteria.sql" -f "$here/02_grants.sql" -f "$db_dir/criteria/02_grants.sql" || exit 1
must_ok "previous schema stores a frozen 0.1.0 manifest" "$MUT" knowledge_writer \
  "$(R 1 test "$(members '[]')" '0.1.0')"
new_manifest="$(R 2 test "$(members '[]')" '0.2.0+snapshot-json-1')"
must_fail "previous schema rejects the snapshot-qualified version" "$MUT" knowledge_writer \
  "release_manifest_engine_version_check" "$new_manifest"
psql_admin "$MUT" --single-transaction -f "$here/03_engine_version.sql" || exit 1
must_ok "upgraded schema stores the same snapshot-qualified manifest" "$MUT" knowledge_writer "$new_manifest"
[ "$(q "$MUT" "SELECT engine_version FROM release_manifest WHERE release_id='rel:20260101-1'")" = '0.1.0' ] \
  && ok "upgrade preserves the frozen manifest's engine version" || bad "historical engine version changed during upgrade"
must_fail "upgraded schema rejects an empty build suffix" "$MUT" knowledge_writer \
  "chk_release_engine_version" "$(R 3 test "$(members '[]')" '0.2.0+')"
# 기존 스키마가 만든 구조 없는 파생 행은 업그레이드를 조용히 깨뜨리지 않고 명확한 이유로 거부해야 한다.
# premium_observation은 append_only라 시험 행을 지울 수 없으므로 이 시험은 별도 DB에서 한다.
psql_admin postgres -c "CREATE DATABASE \"$GUARD\"" || exit 1
psql_admin "$GUARD" --single-transaction -f "$here/00_roles.sql" -f "$here/01_schema.sql" \
  -f "$db_dir/criteria/01_criteria.sql" -f "$here/02_grants.sql" -f "$db_dir/criteria/02_grants.sql" \
  -f "$here/03_engine_version.sql" || exit 1
must_ok "previous schema stores a derived row without a structured derivation" "$GUARD" data_writer \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 30)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of}',false,'derived','pending','pipeline');"
if psql_admin "$GUARD" --single-transaction -f "$here/04_premium_derivation.sql" >/tmp/onjeon-dbtest-04.$$ 2>&1; then
  bad "04 upgrade refuses unstructured derived rows (expected rejection, but it succeeded)"
elif grep -qF "have no structured derivation_kind/derivation" /tmp/onjeon-dbtest-04.$$; then
  ok "04 upgrade refuses unstructured derived rows with a clear message"
else
  bad "04 upgrade refuses unstructured derived rows (wrong reason)" "$(cat /tmp/onjeon-dbtest-04.$$)"
fi
rm -f /tmp/onjeon-dbtest-04.$$
psql_admin postgres -c "DROP DATABASE \"$GUARD\"" || exit 1
psql_admin "$MUT" --single-transaction -f "$here/04_premium_derivation.sql" || exit 1
must_ok "upgraded schema stores a derived price with structured derivation" "$MUT" data_writer \
  "$(D 31 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":36000,\"evidence_ref\":\"$CL\"}],\"count\":3}'::jsonb")"
# 05는 01_schema.sql을 고치지 않는 새 마이그레이션이다. 04 상태의 기존 DB에는 금액을 모르는 관측도
# 숫자로 저장돼 있을 수 있으므로, 조용히 깨지지 않고 무엇을 고쳐야 하는지 알린 뒤 거부해야 한다.
psql_admin postgres -c "CREATE DATABASE \"$AGUARD\"" || exit 1
psql_admin "$AGUARD" --single-transaction -f "$here/00_roles.sql" -f "$here/01_schema.sql" \
  -f "$db_dir/criteria/01_criteria.sql" -f "$here/02_grants.sql" -f "$db_dir/criteria/02_grants.sql" \
  -f "$here/03_engine_version.sql" -f "$here/04_premium_derivation.sql" || exit 1
must_ok "schema before 05 stores an unreadable price by inventing a number" "$AGUARD" data_writer \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 32)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of}',false,'unreadable','pending','pipeline');"
if psql_admin "$AGUARD" --single-transaction -f "$here/05_premium_unknown_amount.sql" >/tmp/onjeon-dbtest-05.$$ 2>&1; then
  [ "$(q "$AGUARD" "SELECT raw_amount IS NULL AND unknown_reason = 'migrated: amount unknown before 05' FROM premium_observation WHERE id='premium:$(uid 32)'")" = "t" ]     && ok "05 upgrade clears invented amounts on existing unknown rows and keeps their ids"     || bad "05 upgrade did not clear the invented amount on an existing unknown row"
  [ "$(q "$AGUARD" "SELECT count(*) FROM pg_trigger WHERE tgname='append_only' AND tgrelid='public.premium_observation'::regclass AND tgenabled='O'")" = "1" ]     && ok "05 upgrade restores append_only on premium_observation"     || bad "05 upgrade left append_only disabled"
else
  bad "05 upgrade migrates existing unknown rows instead of refusing them" "$(cat /tmp/onjeon-dbtest-05.$$)"
fi
rm -f /tmp/onjeon-dbtest-05.$$
psql_admin postgres -c "DROP DATABASE \"$AGUARD\"" || exit 1
psql_admin "$MUT" --single-transaction -f "$here/05_premium_unknown_amount.sql" || exit 1
[ "$(q "$MUT" "SELECT raw_amount FROM premium_observation WHERE id='premium:$(uid 31)'")" = '12000' ] \
  && ok "05 upgrade preserves an existing observed/derived amount" || bad "05 upgrade changed a known amount"
must_ok "upgraded schema stores an unreadable price with NULL amount and reason" "$MUT" data_writer \
  "INSERT INTO premium_observation (id,evidence,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 51)','$EV_OBS_RAW'::jsonb,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of}',false,'unreadable','가격표 스캔 판독 불가','pending','pipeline');"
must_fail "upgraded schema rejects an unreadable price with a numeric amount" "$MUT" data_writer "chk_premium_amount_matches_value_state" \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 52)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of}',false,'unreadable','가격표 스캔 판독 불가','pending','pipeline');"
must_fail "upgraded schema rejects an observed price without an amount" "$MUT" data_writer "chk_premium_amount_matches_value_state" \
  "INSERT INTO premium_observation (id,evidence,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 53)','$EV_OBS_RAW'::jsonb,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of}',false,'observed','pending','pipeline');"
# 06은 01_schema.sql을 고치지 않는 새 마이그레이션이다. 04 상태의 기존 DB에는 비교 상태·납입주기·
# 비교 기준을 보지 않던 자격 행이 있을 수 있으므로, 조용히 깨지지 않고 고칠 조건을 알린 뒤 거부한다.
psql_admin postgres -c "CREATE DATABASE \"$EGUARD\"" || exit 1
psql_admin "$EGUARD" --single-transaction -f "$here/00_roles.sql" -f "$here/01_schema.sql" \
  -f "$db_dir/criteria/01_criteria.sql" -f "$here/02_grants.sql" -f "$db_dir/criteria/02_grants.sql" \
  -f "$here/03_engine_version.sql" -f "$here/04_premium_derivation.sql" || exit 1
psql_admin "$EGUARD" -c "$rd_accepted_sql" || exit 1
must_ok "schema before 06 accepts an eligible row without a payment cycle" "$EGUARD" knowledge_writer \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,conditions,package_binding,missing_dimensions,comparison_basis_id,comparison_eligible,value_state,review_status,review_decision_id,origin) VALUES ('premium:$(uid 60)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'2026-01-01','{\"age\":\"40\"}'::jsonb,'none','{}','cb:test',true,'observed','accepted','$RD_OK','pipeline');"
if psql_admin "$EGUARD" --single-transaction -f "$here/06_premium_eligibility_state.sql" >/tmp/onjeon-dbtest-05elig.$$ 2>&1; then
  bad "06 upgrade refuses eligible rows without a cycle/basis (expected rejection, but it succeeded)"
elif grep -qF "lack value_state=observed|derived, payment_cycle or comparison_basis_id" /tmp/onjeon-dbtest-05elig.$$; then
  ok "06 upgrade refuses eligible rows without a cycle/basis with a clear message"
else
  bad "06 upgrade refuses eligible rows without a cycle/basis (wrong reason)" "$(cat /tmp/onjeon-dbtest-05elig.$$)"
fi
rm -f /tmp/onjeon-dbtest-05elig.$$
psql_admin postgres -c "DROP DATABASE \"$EGUARD\"" || exit 1
psql_admin "$MUT" --single-transaction -f "$here/06_premium_eligibility_state.sql" || exit 1
psql_admin "$MUT" -c "$rd_accepted_sql" || exit 1
must_ok "upgraded schema stores a complete eligible row" "$MUT" knowledge_writer \
  "$(P 61 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\"}'::jsonb" "'none'" "'2026-01-01'" "'{}'")"
must_fail "upgraded schema rejects an eligible row without a payment cycle" "$MUT" knowledge_writer "chk_premium_raw_vs_eligible" \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,conditions,package_binding,missing_dimensions,comparison_basis_id,comparison_eligible,value_state,review_status,review_decision_id,origin) VALUES ('premium:$(uid 62)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'2026-01-01','{\"age\":\"40\"}'::jsonb,'none','{}','cb:test',true,'observed','accepted','$RD_OK','pipeline');"
must_fail "upgraded schema rejects an eligible row without a comparison basis" "$MUT" knowledge_writer "chk_premium_raw_vs_eligible" \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,conditions,package_binding,missing_dimensions,payment_cycle,comparison_eligible,value_state,review_status,review_decision_id,origin) VALUES ('premium:$(uid 63)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'2026-01-01','{\"age\":\"40\"}'::jsonb,'none','{}','monthly',true,'observed','accepted','$RD_OK','pipeline');"

say "== 공개 DB 06 → 07 업그레이드 =="
legacy_price="premium:$(uid 300)"
must_ok "06 stores a partial observation with open condition dimensions" "$MUT" data_writer \
  "$(P 300 false pending pipeline NULL "'{\"age\":\"40\"}'" NULL NULL "'{conditions,package_binding,as_of}'")"
legacy_before="$(q "$MUT" "SELECT to_jsonb(p) FROM premium_observation p WHERE id='$legacy_price'")"
raw_with_gaps="$(P 301 false pending pipeline NULL NULL NULL NULL "'{conditions,package_binding,as_of}'")"
must_fail "06 rejects the all-gap raw observation" "$MUT" data_writer "chk_premium_conditions_required" "$raw_with_gaps"
psql_admin "$MUT" --single-transaction -f "$here/07_premium_raw_conditions.sql" || exit 1
[ -n "$legacy_before" ] && [ "$legacy_before" = "$(q "$MUT" "SELECT to_jsonb(p) FROM premium_observation p WHERE id='$legacy_price'")" ] \
  && ok "07 preserves the entire historical observation" || bad "historical observation changed"
must_ok "07 stores the same all-gap raw observation" "$MUT" data_writer "$raw_with_gaps"

say "== 공개 DB 07 → 08 업그레이드 =="
must_ok "07 stores a reviewed bundle with unknown riders" "$MUT" admin "
$(P 307 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\"}'" "'source_bundle'" "'2026-01-01'" "'{}'")"
old_bundle="premium:$(uid 307)"
frozen_members="$(members '[]' "[\"$legacy_price\",\"$old_bundle\"]")"
# Use the ordinary member-content view when freezing the fixture and replaying it.
premium_release_content_sql() {
  printf "SELECT jsonb_build_object('premium_observations', jsonb_agg(p.content ORDER BY p.id),
     'rule_files', m.rule_files, 'input_stage_edition', m.input_stage_edition) FROM %s, LATERAL
     jsonb_array_elements_text(m.members -> 'premium_observations') AS member(id)
     JOIN premium_observation_content p ON p.id = member.id %s GROUP BY m.rule_files, m.input_stage_edition" "$1" "$2"
}
premium_release_hash() {
  python3 -I -c 'import hashlib, json, sys
content = json.dumps(json.load(sys.stdin), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
print(hashlib.sha256(content.encode("utf-8")).hexdigest())'
}
freeze_sql="$(premium_release_content_sql \
    "(VALUES ('{}'::jsonb, 'case-0.2', '$frozen_members'::jsonb)) AS m(rule_files, input_stage_edition, members)" '')"
frozen_hash="$(q "$MUT" "$freeze_sql" | premium_release_hash)" || exit 1
must_ok "07 freezes a release over the historical premium observations and their content hash" "$MUT" knowledge_writer \
  "$(R 4 production "$frozen_members" engine-1 "$frozen_hash")"
replay_sql="$(premium_release_content_sql 'release_manifest m' "WHERE m.release_id='rel:20260101-4'")"
release_before="$(q "$MUT" "$replay_sql")"
manifest_before="$(q "$MUT" "SELECT to_jsonb(m) FROM release_manifest m WHERE release_id='rel:20260101-4'")"
psql_admin "$MUT" --single-transaction -f "$here/08_premium_components.sql" || exit 1
run_sql "$MUT" knowledge_writer "SET TIME ZONE 'America/Los_Angeles'; $replay_sql;"
if [ "$rc" -eq 0 ] && [ -n "$release_before" ] && [ "$release_before" = "$out" ]; then
  ok "08 replays the exact 07 premium member content through the same view"
else
  bad "frozen premium content changed" "$out"
fi
replayed_hash="$(printf '%s\n' "$out" | premium_release_hash)"
stored_hash="$(q "$MUT" "SELECT content_sha256 FROM release_manifest WHERE release_id='rel:20260101-4'")"
if [ "$stored_hash" = "$frozen_hash" ] && [ "$replayed_hash" = "$frozen_hash" ] && [ -n "$manifest_before" ] \
  && [ "$manifest_before" = "$(q "$MUT" "SELECT to_jsonb(m) FROM release_manifest m WHERE release_id='rel:20260101-4'")" ]; then
  ok "08 preserves the frozen manifest and its replayed content hash"
else
  bad "frozen premium hash changed" "$replayed_hash"
fi
run_sql "$MUT" knowledge_writer "SELECT comparison_eligible AND missing_dimensions = '{}' AND
    NOT EXISTS (SELECT 1 FROM premium_comparison_candidates WHERE id='$old_bundle')
    FROM premium_observation WHERE id='$old_bundle';"
if [ "$rc" -eq 0 ] && [ "$out" = t ]; then
  ok "08 keeps the historical qualification and excludes the observation from current comparison"
else
  bad "legacy eligibility" "$out"
fi
must_fail "08 rejects a new eligible row sent by the 07 bundle writer" "$MUT" knowledge_writer "chk_premium_missing_components" \
  "$(P 308 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\"}'" "'source_bundle'" "'2026-01-01'" "'{}'")"
must_fail "08 keeps upgraded prices immutable" "$MUT" admin "append_only" \
  "UPDATE premium_observation SET comparison_eligible=false WHERE id='$old_bundle';"

say "== 공개 DB 08 → 09 업그레이드 =="
condition_set='{"age":"40","sex":"male"}'
must_ok "08 accepts complete, unknown and omitted conditions under the same basis ID" "$MUT" knowledge_writer \
  "$(P 320 true accepted pipeline "'$RD_OK'" "'$condition_set'" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")
   $(P 321 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\",\"sex\":\"not_disclosed\"}'" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")
   $(P 322 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\"}'" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"
upgrade_content_sql="SELECT jsonb_agg(content ORDER BY id) FROM premium_observation_content"
before_basis_upgrade="$(q "$MUT" "$upgrade_content_sql")"
psql_admin "$MUT" --single-transaction -f "$here/09_premium_comparison_basis.sql" || exit 1
run_sql "$MUT" knowledge_writer "SELECT count(*) FROM premium_comparison_candidates;"
if [ "$rc" -eq 0 ] && [ "$out" = 0 ]; then
  ok "09 holds prior prices until their basis is registered"
else
  bad "09 unregistered basis readback" "$out"
fi
must_ok "09 registers the historical basis with the known required dimensions" "$MUT" knowledge_writer \
  "INSERT INTO premium_comparison_basis VALUES ('cb-test', ARRAY['age','sex']);"
run_sql "$MUT" knowledge_writer "SELECT id FROM premium_comparison_candidates ORDER BY id;"
if [ "$rc" -eq 0 ] && [ "$out" = "premium:$(uid 320)" ]; then
  ok "09 rechecks historical rows and only exposes the complete one"
else
  bad "09 historical basis readback" "$out"
fi
if [ -n "$before_basis_upgrade" ] && [ "$before_basis_upgrade" = "$(q "$MUT" "$upgrade_content_sql")" ] \
  && [ "$release_before" = "$(q "$MUT" "$replay_sql")" ]; then
  ok "09 preserves historical observation contents and frozen release replay"
else
  bad "09 changed historical content"
fi

say "== 구조: 모든 공개 테이블에 K8 트리거, 정본 대조 =="
n_tables="$(q "$PUB" "SELECT count(*) FROM pg_tables WHERE schemaname IN ('public','criteria')")"
n_k8="$(q "$PUB" "SELECT count(DISTINCT tgrelid) FROM pg_trigger WHERE tgname='chk_no_private_ids'")"
[ "$n_tables" = "$n_k8" ] && [ "$n_tables" -ge 19 ] && ok "chk_no_private_ids on every public/criteria table ($n_tables)" || bad "K8 trigger missing on some table" "tables=$n_tables k8=$n_k8"
for t in premium_comparison_basis raw_asset observation document_segment terms_edition terms_lineage clause node assertion premium_observation release_manifest review_decision conflict gap acquisition_task code_system; do
  [ "$(q "$PUB" "SELECT to_regclass('public.$t') IS NOT NULL")" = "t" ] && : || bad "missing public table $t"
done
for t in criterion criterion_version criterion_source; do
  [ "$(q "$PUB" "SELECT to_regclass('criteria.$t') IS NOT NULL")" = "t" ] && : || bad "missing criteria table $t"
done
for t in profile consent upload contract_snapshot user_assumption evaluation conclusion_dependency plan deletion_job; do
  [ "$(q "$PRV" "SELECT to_regclass('personal.$t') IS NOT NULL")" = "t" ] && : || bad "missing personal table $t"
done
ok "all 16 public + 3 criteria + 9 personal tables exist"
for c in fk_assertion_review_decision fk_segment_raw fk_clause_segment fk_realizes_segment fk_realizes_edition fk_segment_of_raw fk_in_segment_clause fk_edition_of_lineage; do
  [ "$(q "$PUB" "SELECT count(*) FROM pg_constraint WHERE conname='$c' AND contype='f'")" = "1" ] && ok "FK $c exists" || bad "FK $c missing"
done
if python3 -I "$here/tests/test_vocab_sync.py" "$repo_root"; then ok "vocabulary domains match packages/schemas/vocabulary.json (and node kinds ⊆ tbox classes)"; else bad "vocabulary sync"; fi

say "== 준비 데이터 (관리 역할) =="
must_ok "seed: raw, segments, clause, edition, lineage, decisions" "$PUB" admin "
INSERT INTO raw_asset (id,sha256,byte_length,media_type,storage_key) VALUES ('$RAW','$SHA_A',1000,'application/pdf','archive/a');
INSERT INTO document_segment (id,raw_asset_id,page_from,page_to,doc_role,seg_rule_ver,fingerprint_rule,fingerprint_sha256) VALUES
  ('$SEG','$RAW',1,3,'terms','segrule-1','fp-0.1','$SHA_B'),
  ('$SEG_NOFP','$RAW',4,6,'terms','segrule-1',NULL,NULL),
  ('$SEG_SUM','$RAW',7,8,'summary','segrule-1','fp-0.1','$SHA_C');
INSERT INTO clause (id,segment_id,page,quote_sha256) VALUES ('$CL','$SEG',1,'$SHA_C'),('$CL_SUM','$SEG_SUM',7,'$SHA_C');
INSERT INTO terms_edition (id,label,parts) VALUES ('$TED','edition-1','[{\"role\":\"body\",\"fingerprint\":{\"rule\":\"fp-0.1\",\"sha256\":\"$SHA_B\"}}]');
INSERT INTO terms_lineage (id,org_id,label) VALUES ('$LIN','org:test-insurer','lineage-1');
INSERT INTO review_decision (id,environment,outcome,provider_family_labels,families_count,code_checks_passed,redteam_counterexamples,cross_doc_conflict_free,prompt_version,audit_log_sha256,decided_at) VALUES
  ('$RD_OK','production','accepted','{family_a,family_b}',2,true,0,true,'p1','$SHA_A',now()),
  ('$RD_TEST','test','accepted','{mock_a,mock_b}',2,true,0,true,'p1','$SHA_A',now()),
  ('$RD_HOLD','production','hold','{family_a,family_b}',2,true,1,false,'p1','$SHA_A',now());"
for fingerprint in '{"rule":"fp-0.1"}' '{"rule":"fp-0.1","sha256":null}' '{"rule":"fp-0.1","sha256":"abc"}'; do
  must_fail "edition fingerprint requires a SHA-256 digest ($fingerprint)" "$PUB" knowledge_writer "terms_edition_parts_check" \
    "INSERT INTO terms_edition (id,label,parts) VALUES ('ted:$(uid 2)','edition-2','[{\"role\":\"body\",\"fingerprint\":$fingerprint}]');"
done
must_fail "review_decision with one model family is refused" "$PUB" admin "chk_review_families" "
INSERT INTO review_decision (id,environment,outcome,provider_family_labels,families_count,code_checks_passed,redteam_counterexamples,cross_doc_conflict_free,prompt_version,audit_log_sha256,decided_at) VALUES
  ('rd:$(uid 9)','production','accepted','{family_a}',1,true,0,true,'p1','$SHA_A',now());"
must_fail "review_decision accepted with a red-team counterexample is refused" "$PUB" admin "chk_review_accepted_complete" "
INSERT INTO review_decision (id,environment,outcome,provider_family_labels,families_count,code_checks_passed,redteam_counterexamples,cross_doc_conflict_free,prompt_version,audit_log_sha256,decided_at) VALUES
  ('rd:$(uid 9)','production','accepted','{family_a,family_b}',2,true,1,true,'p1','$SHA_A',now());"
must_fail "segment id that lies about its page range is refused" "$PUB" admin "chk_segment_id_fields" "
INSERT INTO document_segment (id,raw_asset_id,page_from,page_to,doc_role,seg_rule_ver) VALUES ('seg:aaaaaaaaaaaa:p9-9:terms:segrule-1','$RAW',1,2,'terms','segrule-1');"

say "== 구조 주장의 대상 (FK 우회 방지) =="
must_fail "realizes with only a value (no object) is rejected" "$PUB" knowledge_writer "chk_structural_ref_object" \
  "INSERT INTO assertion (id,subject,predicate,value,scope,recorded_at,observed_at,evidence,criticality,value_state,review_status,extractor_tool,extractor_version,origin,onto_version,created_by_run) VALUES ('a:$(uid 920)','$SEG','realizes','{\"raw\":\"x\"}','{}',now(),now(),'$EV_OBS_SEG'::jsonb,'c1','observed','pending','tool','1','pipeline','onto-0.2','run-1');"
must_fail "personal/writer roles cannot shadow guard tables with TEMP tables" "$PUB" knowledge_writer "permission denied" "CREATE TEMP TABLE review_decision (id text);"
run_sql "$PUB" admin "SELECT count(*) FROM pg_proc p WHERE p.proname IN ('assertion_guard','premium_guard','release_manifest_guard') AND p.proconfig::text LIKE '%search_path=public, pg_temp%';"
if [ "$(printf '%s' "$out" | tr -d '[:space:]')" = "3" ]; then ok "guard functions pin search_path"; else bad "guard functions pin search_path" "$out"; fi

say "== I7: 가격 =="
seed_bases="INSERT INTO premium_comparison_basis VALUES
    ('cb-test', ARRAY['age','sex']), ('cb-fixture', ARRAY['age','sex']),
    ('cb-extended', ARRAY['age','sex','risk_class']);"
must_fail "I7 collection cannot register a comparison basis" "$PUB" data_writer "permission denied" "$seed_bases"
must_ok "I7 registers selected condition dimensions independently of observations" "$PUB" knowledge_writer "$seed_bases"
for dimensions in "'{}'" "'{age,age}'" "'{age,NULL}'" "'{age,\" \"}'"; do
  must_fail "I7 rejects a malformed required dimension set ($dimensions)" "$PUB" knowledge_writer \
    "premium_comparison_basis_required_condition_dimensions_check" \
    "INSERT INTO premium_comparison_basis VALUES ('cb-invalid', $dimensions);"
done
must_fail "I7 registered basis dimensions are immutable" "$PUB" admin "append_only" \
  "UPDATE premium_comparison_basis SET required_condition_dimensions='{age}' WHERE id='cb-test';"
must_fail "I7 eligible row without conditions is rejected" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(P 1 true accepted pipeline "'$RD_OK'" "'{}'::jsonb" "'none'" "'2026-01-01'" "'{conditions}'" "$SINGLE")"
must_fail "I7 raw row with undeclared missing conditions is rejected" "$PUB" data_writer "chk_premium_conditions_required" \
  "$(P 10 false pending pipeline NULL "NULL" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"
must_fail "I7 eligible row without package binding is rejected" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(P 2 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\"}'::jsonb" "NULL" "'2026-01-01'" "'{package_binding}'" "$SINGLE")"
must_fail "I7 eligible row without as-of date is rejected" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(P 3 true accepted pipeline "'$RD_OK'" "'{\"age\":\"40\"}'::jsonb" "'none'" "NULL" "'{as_of}'" "$SINGLE")"
must_fail "I7 eligible row that is still pending is rejected" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(P 4 true pending pipeline NULL "'{\"age\":\"40\"}'::jsonb" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"
must_ok "I7 raw row with empty conditions records the gap" "$PUB" data_writer \
  "$(P 5 false pending pipeline NULL "'{}'::jsonb" "'none'" "'2026-01-01'" "'{conditions}'" "$SINGLE")"
must_fail "I7 missing_dimensions with a NULL element cannot hide a blank package binding" "$PUB" data_writer "chk_premium_missing_no_null" \
  "$(P 12 false pending pipeline NULL "'{\"age\":\"40\"}'::jsonb" "NULL" "'2026-01-01'" "'{NULL}'")"
must_ok "I7 raw row with all three gaps is preserved" "$PUB" data_writer "$raw_with_gaps"
run_sql "$PUB" knowledge_writer "SELECT raw_amount, evidence = '$EV_OBS_RAW'::jsonb, observed_at IS NOT NULL,
  conditions IS NULL, package_binding IS NULL, source_as_of IS NULL, missing_dimensions, comparison_eligible
  FROM premium_observation WHERE id='premium:$(uid 301)';"
[ "$rc" -eq 0 ] && [ "$out" = '12000|t|t|t|t|t|{conditions,package_binding,as_of}|f' ] \
  && ok "I7 reads back amount, evidence, observation time, all gaps and false eligibility" || bad "raw readback" "$out"
# 같은 공유 계약 관측을 DB에 적재하고 표준 읽기 경로의 출력을 공유 검증기로 확인한다.
fixture_path="$repo_root/packages/schemas/codegen/tests/fixtures/PremiumObservation.raw.fixture.json"
if stored="$(psql_admin "$PUB" -At -v raw_fixture="$(cat "$fixture_path")" <<'SQL'
SET ROLE data_writer;
INSERT INTO premium_observation
SELECT (jsonb_populate_record(NULL::premium_observation,
    :'raw_fixture'::jsonb || jsonb_build_object('recorded_at', now(), 'derivation_kind', 'none'))).*;
SELECT jsonb_strip_nulls(p.content) - 'recorded_at'
FROM premium_observation_content p
WHERE p.id = (:'raw_fixture'::jsonb ->> 'id')
  AND NOT EXISTS (SELECT 1 FROM premium_comparison_candidates c WHERE c.id = p.id);
SQL
)" && verification="$(printf '%s\n' "$stored" | python3 -I -c '
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from validate import Validator

stored = json.load(sys.stdin)
expected = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
expected["derivation_kind"] = "none"
expected["observed_at"] = datetime.fromisoformat(expected["observed_at"].replace("Z", "+00:00")).isoformat()
errors = Validator().validate(stored, "PremiumObservation")
if errors or stored != expected:
    sys.exit(f"Shared fixture mismatch: {errors}; stored={stored!r}")
' "$repo_root/packages/schemas/codegen" "$fixture_path" 2>&1)"; then
  ok "I7 partial conditions round-trip outside comparison and pass the shared schema"
else
  bad "I7 shared raw fixture readback" "${verification:-$stored}"
fi
for field in evidence observed_at; do
  must_fail "I7 raw row requires $field" "$PUB" data_writer "null value in column \"$field\"" \
    "INSERT INTO premium_observation SELECT (jsonb_populate_record(NULL::premium_observation,
       to_jsonb(p) || jsonb_build_object('id','premium:$(uid 302)','$field',NULL))).*
       FROM premium_observation p WHERE id='premium:$(uid 301)';"
done
# 원문에 있는 0원도 금액이다. 미확인을 0원으로 채우지 않는다(I1).
price_amount() { # ID AMOUNT STATE — 같은 근거와 공백이 있는 행에서 금액·상태만 바꾼다
  printf "INSERT INTO premium_observation SELECT (jsonb_populate_record(NULL::premium_observation,
    to_jsonb(p) || jsonb_build_object('id','premium:%s','raw_amount',%s,'value_state','%s'))).*
    FROM premium_observation p WHERE id='premium:%s';" "$(uid "$1")" "$2" "$3" "$(uid 301)"
}
must_ok "I7 preserves a sourced observed zero with gaps" "$PUB" data_writer "$(price_amount 303 0 observed)"
must_ok "I7 preserves a sourced derived zero with gaps" "$PUB" data_writer "
  INSERT INTO premium_observation SELECT (jsonb_populate_record(NULL::premium_observation,
    to_jsonb(p) || jsonb_build_object('id','premium:$(uid 304)','raw_amount',0,'value_state','derived',
      'derivation_kind','period_total_over_count','derivation', jsonb_build_object(
          'kind','period_total_over_count','result_krw',0,'count',2,
          'inputs',jsonb_build_array(jsonb_build_object('amount_krw',0,'evidence_ref','$CL')))))).*
    FROM premium_observation p WHERE id='premium:$(uid 301)';"
must_fail "I7 missing price cannot become a stored zero" "$PUB" data_writer "chk_premium_amount_matches_value_state" "$(price_amount 305 0 not_found)"
must_fail "I7 negative raw price is rejected" "$PUB" data_writer "chk_premium_raw_amount" "$(price_amount 306 -1 observed)"
must_fail "I7 raw row rejects empty evidence" "$PUB" data_writer "premium_observation_evidence_check" \
  "INSERT INTO premium_observation SELECT (jsonb_populate_record(NULL::premium_observation,
    to_jsonb(p) || jsonb_build_object('id','premium:$(uid 302)','evidence','[]'::jsonb))).*
    FROM premium_observation p WHERE id='premium:$(uid 301)';"
must_fail "accepted price row without review_decision is rejected" "$PUB" knowledge_writer "chk_accepted_needs_decision" \
  "$(P 7 false accepted pipeline NULL "'{\"age\":\"40\"}'::jsonb" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"
must_ok "price row with conditions but blank package/as-of is preserved with honest missing_dimensions, not eligible" "$PUB" data_writer \
  "$(P 8 false pending pipeline NULL "'$condition_set'::jsonb" "NULL" "NULL" "'{package_binding,as_of}'")"
must_ok "complete accepted price row is eligible" "$PUB" knowledge_writer \
  "$(P 9 true accepted pipeline "'$RD_OK'" "'$condition_set'::jsonb" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"

bundle_price() { # ID ELIGIBLE MISSING_SQL COMPONENTS_SQL
  P "$1" "$2" accepted pipeline "'$RD_OK'" "'$condition_set'" "'source_bundle'" "'2026-01-01'" "$3" "$4"
}
must_ok "I7 reviewed bundle persists both coverage references and insured amounts" "$PUB" knowledge_writer \
  "$(bundle_price 310 true "'{}'" "$BUNDLE")"
run_sql "$PUB" knowledge_writer "SELECT components = $BUNDLE
    FROM premium_comparison_candidates WHERE id='premium:$(uid 310)';"
[ "$rc" -eq 0 ] && [ "$out" = t ] && ok "I7 eligible bundle composition round-trips" || bad "eligible bundle readback" "$out"
# Use the same full contract fixture that Rust promotes to a reviewed pipeline observation.
full_fixture="$repo_root/packages/schemas/codegen/tests/fixtures/PremiumObservation.full.fixture.json"
if stored="$(psql_admin "$PUB" -At -v full_fixture="$(cat "$full_fixture")" -v decision="$RD_OK" <<'SQL'
SET ROLE knowledge_writer;
SET TIME ZONE 'UTC';
INSERT INTO premium_observation
SELECT (jsonb_populate_record(NULL::premium_observation, :'full_fixture'::jsonb || jsonb_build_object(
    'comparison_eligible', true, 'origin', 'pipeline', 'review_status', 'accepted',
    'review_decision_id', :'decision', 'recorded_at', now(), 'derivation_kind', 'none'))).*;
WITH fixture AS (SELECT :'full_fixture'::jsonb AS content)
SELECT p.content @> (fixture.content || jsonb_build_object(
    'comparison_eligible', true, 'origin', 'pipeline', 'review_status', 'accepted',
    'review_decision_id', :'decision',
    'observed_at', (fixture.content ->> 'observed_at')::timestamptz,
    'source_published_at', (fixture.content ->> 'source_published_at')::timestamptz))
FROM premium_comparison_candidates c JOIN premium_observation_content p USING (id)
CROSS JOIN fixture WHERE c.id = fixture.content ->> 'id';
SQL
)" && [ "$stored" = t ]; then
  ok "I7 the shared reviewed bundle keeps all contract fields and qualifies for comparison"
else
  bad "I7 shared reviewed bundle comparison readback" "$stored"
fi
for incomplete in NULL "'null'" "'{}'" "'[]'" "$SINGLE" "'[$MAIN_COMPONENT,$MAIN_COMPONENT]'" \
    "jsonb_set($BUNDLE,'{1,cov_ref}','\"rider label\"')" \
    "($BUNDLE #- '{1,insured_amount_krw}')" \
    "jsonb_set($BUNDLE,'{1,insured_amount_krw}','null')" \
    "jsonb_set($BUNDLE,'{1,insured_amount_krw}','\"1000\"')" \
    "jsonb_set($BUNDLE,'{1,insured_amount_krw}','-1')" \
    "jsonb_set($BUNDLE,'{1,insured_amount_krw}','1.5')"; do
  must_fail "I7 rejects eligible bundle with incomplete components ($incomplete)" "$PUB" knowledge_writer "chk_premium_missing_components" \
    "$(bundle_price 311 true "'{}'" "$incomplete")"
done
must_fail "I7 declaring a component gap cannot grant comparison eligibility" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(bundle_price 312 true "'{components}'" "$SINGLE")"
must_ok "I7 retains the known part of an incomplete source bundle" "$PUB" knowledge_writer \
  "$(bundle_price 313 false "'{components}'" "$SINGLE")"
run_sql "$PUB" knowledge_writer "SELECT NOT comparison_eligible AND components = $SINGLE AND missing_dimensions = '{components}'
    FROM premium_observation WHERE id='premium:$(uid 313)';"
[ "$rc" -eq 0 ] && [ "$out" = t ] && ok "I7 partial composition and its gap round-trip" || bad "raw bundle readback" "$out"
without_insured_amount="($BUNDLE #- '{1,insured_amount_krw}')"
must_ok "I7 retains the observed premium when a component's insured amount is absent" "$PUB" knowledge_writer \
  "$(bundle_price 324 false "'{components}'" "$without_insured_amount")"
if stored_no_amt="$(psql_admin "$PUB" -At <<SQL
SET ROLE knowledge_writer;
SELECT jsonb_strip_nulls(p.content) - 'recorded_at'
FROM premium_observation_content p
WHERE p.id = 'premium:$(uid 324)'
  AND p.content @> jsonb_build_object(
      'value_state', 'observed', 'raw_amount', 12000, 'components', $without_insured_amount,
      'missing_dimensions', ARRAY['components'], 'comparison_eligible', false)
  AND NOT EXISTS (SELECT 1 FROM premium_comparison_candidates c WHERE c.id = p.id);
SQL
)" && [ -n "$stored_no_amt" ] && verify_no_amt="$(printf '%s\n' "$stored_no_amt" | python3 -I -c '
import json, sys
sys.path.insert(0, sys.argv[1])
from validate import Validator
doc = json.load(sys.stdin)
errors = Validator().validate(doc, "PremiumObservation")
if errors:
    sys.exit(f"Schema validation failed: {errors}")
' "$repo_root/packages/schemas/codegen" 2>&1)"; then
  ok "I7 the observed premium with absent insured amount stays outside comparison and passes the shared schema"
else
  bad "raw insured amount readback" "${verify_no_amt:-$stored_no_amt}"
fi

# Hold every other field fixed on the accepted bundle for each single-field rejection.
bundle_variant() {
  local fields="jsonb_build_object('$1', $2)"
  if [ "$#" -eq 3 ]; then fields="$fields || $3"; fi
  printf "INSERT INTO premium_observation SELECT (jsonb_populate_record(NULL::premium_observation,
    to_jsonb(p) || jsonb_build_object('id','premium:%s') || %s)).*
    FROM premium_observation p WHERE id='premium:%s';" "$(uid 314)" "$fields" "$(uid 310)"
}
must_fail "unknown payment cycle cannot qualify" "$PUB" knowledge_writer "chk_premium_valid_cycle" "$(bundle_variant payment_cycle "'UNKNOWN'")"

for field in comparison_basis_id payment_cycle product_ref sales_config_ref source_revision effective_from effective_to; do
  must_fail "I7 comparison requires $field" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" "$(bundle_variant "$field" NULL)"
done
must_fail "I7 product reference rejects a display name" "$PUB" knowledge_writer "chk_premium_priced_subject" \
  "$(bundle_variant product_ref "'display name'")"
must_fail "I7 sales configuration reference needs a sales configuration ID" "$PUB" knowledge_writer "chk_premium_priced_subject" \
  "$(bundle_variant sales_config_ref "'sc:wrong'")"
must_fail "I7 source revision needs an immutable raw reference" "$PUB" knowledge_writer "chk_premium_source_revision" \
  "$(bundle_variant source_revision "'price-table.html'")"
must_fail "I7 coverage-specific price must match its sole component" "$PUB" knowledge_writer "chk_premium_missing_components" \
  "$(bundle_variant coverage_ref "'cov:$TED/main'")"
must_fail "I7 coverage-specific price cannot name a different coverage" "$PUB" knowledge_writer "chk_premium_missing_components" \
  "$(bundle_variant coverage_ref "'cov:$TED/rider'" "jsonb_build_object('components', $SINGLE, 'package_binding', 'none')")"
must_ok "I7 accepts coverage-specific price with its matching component" "$PUB" knowledge_writer \
  "$(bundle_variant coverage_ref "'cov:$TED/main'" "jsonb_build_object('id','premium:$(uid 315)','components', $SINGLE, 'package_binding', 'none')")"
for date in 2025-12-31 2027-01-01 infinity; do
  must_fail "I7 comparison period must cover a valid basis date ($date)" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
    "$(bundle_variant source_as_of "'$date'")"
done
must_ok "I7 comparison includes the end of the effective period" "$PUB" knowledge_writer \
  "$(bundle_variant source_as_of "'2026-12-31'" "jsonb_build_object('id','premium:$(uid 316)')")"
must_fail "I7 rejects a reversed effective period" "$PUB" knowledge_writer "chk_premium_effective_period" \
  "$(bundle_variant effective_to "'2025-12-31'")"
must_fail "I7 rejects an open-ended period with an end date" "$PUB" knowledge_writer "chk_premium_effective_period" \
  "$(bundle_variant effective_open_ended true)"
must_ok "I7 accepts a confirmed open end beyond the original end date" "$PUB" knowledge_writer \
  "$(bundle_variant effective_to NULL "jsonb_build_object('id','premium:$(uid 317)','effective_open_ended', true,'source_as_of','2027-01-01')")"
must_fail "I7 a false open-end flag cannot supply a missing end date" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(bundle_variant effective_to NULL "jsonb_build_object('effective_open_ended', false)")"
for conditions in '{"age":"40","sex":"not_disclosed"}' '{"age":"40","sex":"\tNOT_DISCLOSED "}' \
    '{"age":"40","sex":"unknown"}' '{"age":"40","sex":"not_found"}' \
    '{"age":"40","sex":"unreadable"}' '{"age":"40","sex":"conflicting"}' '{"age":" "}' '{"":"40"}'; do
  must_fail "I7 comparison requires known condition values ($conditions)" "$PUB" knowledge_writer "chk_premium_missing_conditions" \
    "$(bundle_variant conditions "'$conditions'::jsonb")"
  must_fail "I7 raw row must declare its known condition gap ($conditions)" "$PUB" data_writer "chk_premium_missing_conditions" \
    "$(P 319 false pending pipeline NULL "'$conditions'::jsonb" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"
done
for conditions in '{"age":null,"sex":"male"}' '{"age":40}' '{"age":["40"]}'; do
  must_fail "I7 raw condition values must be strings even with a declared gap ($conditions)" \
    "$PUB" data_writer "chk_premium_condition_value_types" \
    "$(P 319 false pending pipeline NULL "'$conditions'::jsonb" "'none'" "'2026-01-01'" "'{conditions}'" "$SINGLE")"
done
must_fail "I7 eligible observations need a registered basis" "$PUB" knowledge_writer "chk_premium_basis_conditions" \
  "$(bundle_variant comparison_basis_id "'cb-unregistered'")"
must_fail "I7 comparison rejects an omitted dimension with no declared gap under the selected basis" \
  "$PUB" knowledge_writer "chk_premium_basis_conditions" "$(bundle_variant conditions "'{\"age\":\"40\"}'::jsonb")"
must_fail "I7 selecting an extended basis requires the additional dictionary dimension" \
  "$PUB" knowledge_writer "chk_premium_basis_conditions" "$(bundle_variant comparison_basis_id "'cb-extended'")"
must_fail "I7 raw row with an omitted required dimension needs a declared gap" \
  "$PUB" data_writer "chk_premium_basis_conditions" \
  "$(P 319 false pending pipeline NULL "'{\"age\":\"40\"}'::jsonb" "'none'" "'2026-01-01'" "'{}'" "$SINGLE")"
must_ok "I7 raw row records the omitted dimension of its registered basis" "$PUB" data_writer \
  "$(P 319 false pending pipeline NULL "'{\"age\":\"40\"}'::jsonb" "'none'" "'2026-01-01'" "'{conditions,sex}'" "$SINGLE")"
must_ok "I7 an explicit not_applicable satisfies the additional required dimension" "$PUB" knowledge_writer \
  "$(bundle_variant conditions "'{\"age\":\"40\",\"sex\":\"male\",\"risk_class\":\"not_applicable\"}'::jsonb" \
       "jsonb_build_object('id','premium:$(uid 323)','comparison_basis_id','cb-extended')")"
run_sql "$PUB" personal "SELECT count(*) FROM premium_comparison_candidates WHERE id='premium:$(uid 323)';"
if [ "$rc" -eq 0 ] && [ "$out" = 1 ]; then
  ok "I7 a complete observation with an explicit not_applicable qualifies under its basis"
else
  bad "09 extended basis readback" "$out"
fi
must_fail "I7 comparison requires an observed or derived amount" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(bundle_variant value_state "'conflicting'" "jsonb_build_object('raw_amount',null,'unknown_reason','conflicting values')")"
must_fail "I7 comparison requires a public price basis" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(bundle_variant price_basis "'contract_observed'")"
must_fail "I7 comparison requires a known package binding" "$PUB" knowledge_writer "chk_premium_raw_vs_eligible" \
  "$(bundle_variant package_binding "'unknown'")"

must_ok "I7 legacy as_of marker does not collide with conditions.as_of" "$PUB" data_writer \
  "$(P 13 false pending pipeline NULL "'{\"as_of\":\"2026-10-01\",\"age\":\"40\",\"sex\":\"male\"}'::jsonb" "'none'" NULL "'{as_of}'" "$SINGLE")"
must_ok "I7 canonical source_as_of marker is also accepted" "$PUB" data_writer \
  "$(P 14 false pending pipeline NULL "'$condition_set'::jsonb" "'none'" NULL "'{source_as_of}'" "$SINGLE")"
must_ok "I7 allows a scoped unknown dimension with the rest intact" "$PUB" data_writer \
  "$(P 15 false pending pipeline NULL "'{\"age\":\"40\",\"sex\":\"unknown\"}'" "'none'" "'2026-01-01'" "'{conditions.sex}'" "$SINGLE")"
must_fail "I7 a present condition cannot be marked missing" "$PUB" data_writer chk_premium_missing_conditions \
  "$(P 16 false pending pipeline NULL "'$condition_set'" "'none'" "'2026-01-01'" "'{conditions.sex}'" "$SINGLE")"
for marker in payment_cycle comparison_basis_id conditions.; do
  must_fail "I7 rejects a false or empty dimension marker ($marker)" "$PUB" data_writer chk_premium_reported_dimensions \
    "$(P 17 false pending pipeline NULL "'$condition_set'" "'none'" "'2026-01-01'" "'{$marker}'" "$SINGLE")"
done
# I8: 비교 자격은 납입주기와 비교 기준 없이는 줄 수 없다. 없으면 원시 관측으로 보존할 뿐이다.
must_ok "not eligible row without a payment cycle and basis is preserved" "$PUB" data_writer \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,conditions,package_binding,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 57)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'2026-01-01','{\"age\":\"40\"}'::jsonb,'none','{payment_cycle,comparison_basis_id,components}',false,'observed','pending','pipeline');"
# I1: 금액을 읽지 못한 상태는 0원이나 임의의 숫자로 저장하지 않고 NULL + 이유로 보존한다.
must_ok "unreadable price keeps a NULL amount with a reason" "$PUB" data_writer \
  "INSERT INTO premium_observation (id,evidence,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 46)','$EV_OBS_RAW'::jsonb,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'unreadable','가격표 스캔 판독 불가','pending','pipeline');"
must_fail "unreadable price cannot carry a numeric amount" "$PUB" data_writer "chk_premium_amount_matches_value_state" \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 47)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'unreadable','가격표 스캔 판독 불가','pending','pipeline');"
must_fail "an observed price without an amount is rejected" "$PUB" data_writer "chk_premium_amount_matches_value_state" \
  "INSERT INTO premium_observation (id,evidence,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 48)','$EV_OBS_RAW'::jsonb,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'observed','pending','pipeline');"
must_fail "an unknown price needs a non-blank reason" "$PUB" data_writer "chk_premium_unknown_reason_matches_value_state" \
  "INSERT INTO premium_observation (id,evidence,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 49)','$EV_OBS_RAW'::jsonb,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'not_found','  ','pending','pipeline');"
must_fail "an observed price cannot carry an unknown reason" "$PUB" data_writer "chk_premium_unknown_reason_matches_value_state" \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 50)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'observed','이유 없음','pending','pipeline');"
must_fail "derived result alone is insufficient" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(D 501 "'monthly'" period_total_over_count "'{\"result_krw\":12000}'::jsonb")"
must_fail "derived count required" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(D 502 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":24000,\"evidence_ref\":\"$CL\"}]}'::jsonb")"
must_fail "derived input evidence required" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(D 503 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"count\":2,\"result_krw\":12000,\"inputs\":[{\"amount_krw\":24000,\"evidence_ref\":\"\"}]}'::jsonb")"
must_fail "derived clause bounding box with a non-numeric coordinate is rejected" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(D 507 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"count\":2,\"result_krw\":12000,\"inputs\":[{\"amount_krw\":24000,\"evidence_ref\":\"clause:$SEG/art1#p1:docproc-text@1.0@.,.,1,1\"}]}'::jsonb")"
must_fail "derived clause page outside its segment is rejected" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(D 506 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"count\":2,\"result_krw\":12000,\"inputs\":[{\"amount_krw\":24000,\"evidence_ref\":\"clause:$SEG/art1#p15:docproc-text@1.0\"}]}'::jsonb")"
must_fail "derived division must reproduce the price" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(D 504 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"count\":2,\"result_krw\":12000,\"inputs\":[{\"amount_krw\":36000,\"evidence_ref\":\"$CL\"}]}'::jsonb")"
must_fail "rate derivation rejects malformed optional count" "$PUB" data_writer "chk_premium_structured_derivation" \
  "$(DT 505 "'table_derived'" "'monthly'" rate_table_reproduction "'{\"kind\":\"rate_table_reproduction\",\"count\":\"bad\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":12000,\"evidence_ref\":\"$CL\"}],\"rate_artifact_ref\":\"$CL\",\"reproduction_record_ref\":\"$CL\"}'::jsonb")"
must_fail "derived price without a derivation kind is rejected" "$PUB" data_writer "chk_premium_derivation_kind" \
  "$(D 32 "'monthly'" none NULL)"
must_fail "derived price with a free-text derivation is rejected" "$PUB" data_writer "chk_premium_derivation" \
  "$(D 33 "'monthly'" period_total_over_count "'\"trust me\"'::jsonb")"
must_fail "derived result that differs from the stored amount is rejected" "$PUB" data_writer "chk_premium_derivation" \
  "$(D 34 "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"result_krw\":13000,\"inputs\":[{\"amount_krw\":36000,\"evidence_ref\":\"$CL\"}],\"count\":3}'::jsonb")"
must_fail "rate_table_reproduction without artifact evidence is rejected" "$PUB" data_writer "chk_premium_rate_table_artifacts" \
  "$(D 35 "'monthly'" rate_table_reproduction "'{\"kind\":\"rate_table_reproduction\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":12000,\"evidence_ref\":\"$CL\"}]}'::jsonb")"
must_fail "annual_over_12 with a monthly payment cycle is rejected" "$PUB" data_writer "chk_premium_annual_requires_annual_cycle" \
  "$(D 36 "'monthly'" annual_over_12 "'{\"kind\":\"annual_over_12\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":144000,\"evidence_ref\":\"$CL\"}],\"count\":12}'::jsonb")"
must_ok "annual_over_12 with an annual payment cycle is stored" "$PUB" data_writer \
  "$(D 37 "'annual'" annual_over_12 "'{\"kind\":\"annual_over_12\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":144000,\"evidence_ref\":\"$CL\"}],\"count\":12}'::jsonb")"
# table_derived는 재현된 금액의 근거 유형이다. 관측 금액이나 다른 계산 종류에 붙이지 못한다.
must_fail "observed amount cannot use price_basis=table_derived" "$PUB" data_writer "chk_premium_table_derived_requires_derivation" \
  "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,source_as_of,payment_cycle,conditions,package_binding,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 38)','$EV_OBS_RAW'::jsonb,12000,'table_derived',now(),'2026-01-01','monthly','{\"age\":\"40\"}'::jsonb,'none','{components,comparison_basis_id}',false,'observed','pending','pipeline');"
must_fail "table_derived with a period-total derivation is rejected" "$PUB" data_writer "chk_premium_table_derived_requires_derivation" \
  "$(DT 39 "'table_derived'" "'monthly'" period_total_over_count "'{\"kind\":\"period_total_over_count\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":36000,\"evidence_ref\":\"$CL\"}],\"count\":3,\"rate_artifact_ref\":\"$CL\",\"reproduction_record_ref\":\"$CL\"}'::jsonb")"
# payment_cycle은 NULL일 수 있다. NULL에서 CHECK가 NULL(통과)이 되지 않아야 한다.
must_fail "annual_over_12 with a NULL payment cycle is rejected" "$PUB" data_writer "chk_premium_annual_requires_annual_cycle" \
  "$(D 40 "NULL" annual_over_12 "'{\"kind\":\"annual_over_12\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":144000,\"evidence_ref\":\"$CL\"}],\"count\":12}'::jsonb")"
# 산출물 근거는 JSON null/빈 문자열로 우회할 수 없어야 한다(`?`는 둘 다 통과시킨다).
must_fail "rate_table_reproduction with JSON-null artifact refs is rejected" "$PUB" data_writer "chk_premium_rate_table_artifacts" \
  "$(DT 41 "'table_derived'" "'monthly'" rate_table_reproduction "'{\"kind\":\"rate_table_reproduction\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":12000,\"evidence_ref\":\"$CL\"}],\"rate_artifact_ref\":null,\"reproduction_record_ref\":null}'::jsonb")"
must_fail "rate_table_reproduction with empty artifact refs is rejected" "$PUB" data_writer "chk_premium_rate_table_artifacts" \
  "$(DT 42 "'table_derived'" "'monthly'" rate_table_reproduction "'{\"kind\":\"rate_table_reproduction\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":12000,\"evidence_ref\":\"$CL\"}],\"rate_artifact_ref\":\"  \",\"reproduction_record_ref\":\"\"}'::jsonb")"
# 연납 금액 자체를 요율표로 재현한 경우에도 산출물 근거가 필요하다.
must_fail "table_derived annual_over_12 without rate artifacts is rejected" "$PUB" data_writer "chk_premium_rate_table_artifacts" \
  "$(DT 43 "'table_derived'" "'annual'" annual_over_12 "'{\"kind\":\"annual_over_12\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":144000,\"evidence_ref\":\"$CL\"}],\"count\":12}'::jsonb")"
must_ok "table_derived annual_over_12 with its annual amount's artifacts is stored" "$PUB" data_writer \
  "$(DT 44 "'table_derived'" "'annual'" annual_over_12 "'{\"kind\":\"annual_over_12\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":144000,\"evidence_ref\":\"$CL\"}],\"count\":12,\"rate_artifact_ref\":\"$CL\",\"reproduction_record_ref\":\"$CL\"}'::jsonb")"
must_ok "rate_table_reproduction with both artifact refs is stored" "$PUB" data_writer \
  "$(DT 45 "'table_derived'" "'monthly'" rate_table_reproduction "'{\"kind\":\"rate_table_reproduction\",\"result_krw\":12000,\"inputs\":[{\"amount_krw\":12000,\"evidence_ref\":\"$CL\"}],\"rate_artifact_ref\":\"$CL\",\"reproduction_record_ref\":\"$CL\"}'::jsonb")"

say "== K8: 공개 스키마에 개인 식별자 접두어 =="
for pfx in contract person upload del consent assume; do
  must_fail "K8 node.label with '$pfx:' is rejected" "$PUB" knowledge_writer "chk_no_private_ids" \
    "INSERT INTO node (id,kind,label,onto_version,origin) VALUES ('n:k8$pfx','Condition','$pfx:$(uid 1)','onto-0.2','pipeline');"
done
must_fail "K8 prefix in upper case is rejected" "$PUB" knowledge_writer "chk_no_private_ids" \
  "INSERT INTO node (id,kind,label,onto_version,origin) VALUES ('n:k8case','Condition','Contract:$(uid 1)','onto-0.2','pipeline');"
must_fail "K8 prefix hidden inside jsonb is rejected" "$PUB" knowledge_writer "chk_no_private_ids" \
  "INSERT INTO node (id,kind,attrs,onto_version,origin) VALUES ('n:k8json','Condition','{\"a\":{\"b\":[\"x\",\"person:$(uid 1)\"]}}','onto-0.2','pipeline');"
must_fail "K8 prefix hidden in a text[] column is rejected" "$PUB" data_writer "chk_no_private_ids" \
  "$(P 20 false pending pipeline NULL "'{\"age\":\"40\"}'::jsonb" "NULL" "NULL" "'{package_binding,as_of,upload:x}'")"
must_fail "K8 prefix in an assertion evidence ref is rejected" "$PUB" knowledge_writer "chk_no_private_ids" \
  "$(A 30 "n:x" has_condition "'n:y'" pending c1 pipeline NULL '[{"ref":"obs:src:a/2026-01-01T00:00:00Z/aaaaaaaaaaaaaaaa contract:1","role":"observation"}]')"
must_fail "K8 prefix in a gap subject is rejected" "$PUB" data_writer "chk_no_private_ids" \
  "INSERT INTO gap (id,subject,status) VALUES ('gap:$(uid 1)','consent:$(uid 1)','not_found');"
must_ok "K8 does not fire on 'model:' (contains 'del:' but is not a prefix)" "$PUB" knowledge_writer \
  "INSERT INTO node (id,kind,label,onto_version,origin) VALUES ('n:k8ok','Condition','model:abc','onto-0.2','pipeline');"

say "== accepted ⇒ ReviewDecision, fixture ⇒ not accepted =="
must_fail "accepted without review_decision_id is rejected" "$PUB" knowledge_writer "chk_accepted_needs_decision" \
  "$(A 40 "n:x" has_condition "'n:y'" accepted c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "accepted with an unknown review_decision is rejected" "$PUB" knowledge_writer "chk_accepted_needs_decision" \
  "$(A 41 "n:x" has_condition "'n:y'" accepted c1 pipeline "'rd:$(uid 99)'" "$EV_OBS_SEG")"
must_fail "accepted pointing at a hold decision is rejected" "$PUB" knowledge_writer "chk_accepted_needs_decision" \
  "$(A 42 "n:x" has_condition "'n:y'" accepted c1 pipeline "'$RD_HOLD'" "$EV_OBS_SEG")"
must_fail "origin=fixture accepted is rejected (even with a decision)" "$PUB" knowledge_writer "chk_fixture_never_accepted" \
  "$(A 43 "n:x" has_condition "'n:y'" accepted c1 fixture "'$RD_OK'" "$EV_OBS_SEG")"
must_ok "origin=fixture pending is allowed" "$PUB" knowledge_writer \
  "$(A 44 "n:x" has_condition "'n:y'" pending c1 fixture NULL "$EV_OBS_SEG")"
must_ok "origin=fixture hold and rejected are allowed" "$PUB" knowledge_writer \
  "$(A 45 "n:x" has_condition "'n:y'" hold c1 fixture NULL "$EV_OBS_SEG" NULL NULL "'extraction_uncertain'")$(A 46 "n:x" has_condition "'n:y'" rejected c1 fixture NULL "$EV_OBS_SEG")"
must_fail "hold without hold_reason is rejected" "$PUB" knowledge_writer "chk_assertion_hold_reason" \
  "$(A 47 "n:x" has_condition "'n:y'" hold c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "assertion with both object and value is rejected" "$PUB" knowledge_writer "chk_assertion_object_xor_value" \
  "INSERT INTO assertion (id,subject,predicate,object,value,scope,recorded_at,observed_at,evidence,criticality,value_state,review_status,extractor_tool,extractor_version,origin,onto_version,created_by_run) VALUES ('a:$(uid 48)','n:x','p','n:y','{\"raw\":\"1\"}','{}',now(),now(),'$EV_OBS_SEG','c1','observed','pending','t','1','pipeline','onto-0.2','r');"
must_fail "evidence with an unknown role is rejected" "$PUB" knowledge_writer "assertion_evidence_check" \
  "$(A 49 "n:x" has_condition "'n:y'" pending c1 pipeline NULL "[{\"ref\":\"$SEG\",\"role\":\"assumed\"}]")"
must_fail "basis evidence that is not a clause is rejected" "$PUB" knowledge_writer "assertion_evidence_check" \
  "$(A 50 "n:x" has_condition "'n:y'" pending c1 pipeline NULL "[{\"ref\":\"$RAW\",\"role\":\"basis\"}]")"
must_fail "assertion with empty evidence is rejected" "$PUB" knowledge_writer "assertion_evidence_check" \
  "$(A 51 "n:x" has_condition "'n:y'" pending c1 pipeline NULL '[]')"

say "== FK: realizes 대상, 구획→원본, 조항→구획 =="
must_ok "applies_to with a clause subject is stored (tbox domain TermsEdition|ClauseOccurrence)" "$PUB" knowledge_writer \
  "$(A 910 "$CL" applies_to "'n:y'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "applies_to with a missing edition subject is rejected" "$PUB" knowledge_writer "fk_realizes_edition" \
  "$(A 911 "ted:$(uid 98)" applies_to "'n:y'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "realizes to a missing edition is rejected" "$PUB" knowledge_writer "fk_realizes_edition" \
  "$(A 60 "$SEG" realizes "'ted:$(uid 99)'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "realizes from a missing segment is rejected" "$PUB" knowledge_writer "fk_realizes_segment" \
  "$(A 61 "seg:bbbbbbbbbbbb:p1-1:terms:segrule-1" realizes "'$TED'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "segment_of a missing raw asset is rejected" "$PUB" knowledge_writer "fk_segment_of_raw" \
  "$(A 62 "$SEG" segment_of "'raw:sha256:$(rep d 64)'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "edition_of a missing lineage is rejected" "$PUB" knowledge_writer "fk_edition_of_lineage" \
  "$(A 63 "$TED" edition_of "'tl:$(uid 99)'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "document_segment with a missing raw asset is rejected" "$PUB" data_writer "fk_segment_raw" \
  "INSERT INTO document_segment (id,raw_asset_id,page_from,page_to,doc_role,seg_rule_ver) VALUES ('seg:dddddddddddd:p1-1:terms:segrule-1','raw:sha256:$(rep d 64)',1,1,'terms','segrule-1');"
must_fail "clause with a missing segment is rejected" "$PUB" data_writer "fk_clause_segment" \
  "INSERT INTO clause (id,segment_id,page,quote_sha256) VALUES ('clause:seg:dddddddddddd:p1-1:terms:segrule-1/a#p1:docproc-text@1.0','seg:dddddddddddd:p1-1:terms:segrule-1',1,'$SHA_C');"
must_ok "valid pending realizes is stored" "$PUB" knowledge_writer \
  "$(A 64 "$SEG" realizes "'$TED'" pending c1 pipeline NULL "$EV_OBS_SEG")"

say "== K1·K14: C0 basis, realizes 지문 =="
must_fail "accepted c0 content assertion without accepted realizes on the segment is rejected" "$PUB" knowledge_writer "chk_c0_basis" \
  "$(A 70 "n:cov1" has_condition "'n:y'" accepted c0 pipeline "'$RD_OK'" "$EV_BASIS")"
must_fail "accepted realizes on a segment without fingerprint is rejected" "$PUB" knowledge_writer "chk_realizes_fingerprint" \
  "$(A 71 "$SEG_NOFP" realizes "'$TED'" accepted c1 pipeline "'$RD_OK'" "[{\"ref\":\"$SEG_NOFP\",\"role\":\"observation\"}]")"
must_fail "accepted realizes whose only evidence is the raw file hash is rejected (K14)" "$PUB" knowledge_writer "chk_realizes_fingerprint" \
  "$(A 72 "$SEG" realizes "'$TED'" accepted c1 pipeline "'$RD_OK'" "$EV_OBS_RAW")"
must_fail "accepted structural assertion without observation evidence is rejected" "$PUB" knowledge_writer "chk_structural_observation" \
  "$(A 73 "n:sc1" uses_edition "'$TED'" accepted c1 pipeline "'$RD_OK'" "$EV_BASIS")"
must_ok "accepted realizes with fingerprinted segment + segment observation + review decision" "$PUB" knowledge_writer \
  "$(A 74 "$SEG" realizes "'$TED'" accepted c1 pipeline "'$RD_OK'" "$EV_OBS_SEG")"
must_fail "accepted c0 whose basis clause is in a summary segment is rejected" "$PUB" knowledge_writer "chk_c0_basis" \
  "$(A 75 "n:cov1" has_condition "'n:y'" accepted c0 pipeline "'$RD_OK'" "$EV_BASIS_SUM")"
must_fail "accepted c0 with only cross_check evidence is rejected" "$PUB" knowledge_writer "chk_c0_basis" \
  "$(A 76 "n:cov1" has_condition "'n:y'" accepted c0 pipeline "'$RD_OK'" "[{\"ref\":\"$CL\",\"role\":\"cross_check\"}]")"
must_fail "accepted c0 whose basis clause does not exist is rejected" "$PUB" knowledge_writer "chk_c0_basis" \
  "$(A 77 "n:cov1" has_condition "'n:y'" accepted c0 pipeline "'$RD_OK'" "[{\"ref\":\"clause:$SEG/nope#p1:docproc-text@1.0\",\"role\":\"basis\"}]")"
must_ok "accepted c0 with a terms clause basis + accepted realizes + decision" "$PUB" knowledge_writer \
  "$(A 78 "n:cov1" has_condition "'n:y'" accepted c0 pipeline "'$RD_OK'" "$EV_BASIS")"
must_ok "c0 pending needs no basis yet" "$PUB" knowledge_writer \
  "$(A 79 "n:cov2" has_condition "'n:y'" pending c0 pipeline NULL "$EV_OBS_SEG")"

say "== 정정 사슬, 불변성 =="
must_fail "correction without correction_reason is rejected" "$PUB" knowledge_writer "chk_assertion_correction" \
  "$(A 80 "n:cov1" has_condition "'n:z'" pending c1 pipeline NULL "$EV_OBS_SEG" "'a:$(uid 78)'" NULL)"
must_fail "two assertions superseding the same one without a conflict are rejected at commit" "$PUB" knowledge_writer "chk_supersedes_linear" \
  "BEGIN;
$(A 81 "n:cov1" has_condition "'n:z'" pending c1 pipeline NULL "$EV_OBS_SEG" "'a:$(uid 44)'" "'error_correction'")
$(A 82 "n:cov1" has_condition "'n:w'" pending c1 pipeline NULL "$EV_OBS_SEG" "'a:$(uid 44)'" "'error_correction'")
COMMIT;"
must_ok "two superseders are fine when one Conflict row groups them (deferred)" "$PUB" knowledge_writer \
  "BEGIN;
$(A 83 "n:cov1" has_condition "'n:z'" pending c1 pipeline NULL "$EV_OBS_SEG" "'a:$(uid 45)'" "'error_correction'")
$(A 84 "n:cov1" has_condition "'n:w'" pending c1 pipeline NULL "$EV_OBS_SEG" "'a:$(uid 45)'" "'error_correction'")
INSERT INTO conflict (id,reason) VALUES ('conflict:$(uid 1)','competing corrections');
INSERT INTO conflict_member (conflict_id,assertion_id) VALUES ('conflict:$(uid 1)','a:$(uid 83)'),('conflict:$(uid 1)','a:$(uid 84)');
COMMIT;"
must_fail "UPDATE of an assertion is refused (append-only)" "$PUB" admin "append_only" "UPDATE assertion SET review_status='rejected' WHERE id='a:$(uid 44)';"
must_fail "DELETE of an assertion is refused (append-only, even for the owner)" "$PUB" admin "append_only" "DELETE FROM assertion WHERE id='a:$(uid 44)';"
must_fail "TRUNCATE of an assertion is refused" "$PUB" admin "append_only" "TRUNCATE assertion CASCADE;"
must_fail "UPDATE of a raw asset is refused" "$PUB" admin "append_only" "UPDATE raw_asset SET byte_length=1;"

say "== 릴리스 manifest (K15, B3·B5·B10) =="
must_ok "seed: clean production-eligible assertion and a test-environment one" "$PUB" knowledge_writer \
  "$(A 90 "n:cov3" has_condition "'n:y'" accepted c1 pipeline "'$RD_OK'" "$EV_OBS_SEG")$(A 91 "n:cov3" has_condition "'n:t'" accepted c1 pipeline "'$RD_TEST'" "$EV_OBS_SEG")"
must_fail "production release with a fixture assertion is rejected" "$PUB" knowledge_writer "chk_release_production_clean" \
  "$(R 1 production "$(members "[\"a:$(uid 44)\"]")")"
must_fail "production release with a test-environment decision is rejected (B10)" "$PUB" knowledge_writer "chk_release_production_clean" \
  "$(R 2 production "$(members "[\"a:$(uid 91)\"]")")"
must_fail "release naming a row that is not stored is rejected (I3)" "$PUB" knowledge_writer "chk_release_members" \
  "$(R 3 production "$(members "[\"a:$(uid 98)\"]")")"
must_fail "release members must be sorted and unique" "$PUB" knowledge_writer "chk_release_members" \
  "$(R 4 production "$(members "[\"a:$(uid 91)\",\"a:$(uid 90)\"]")")"
must_fail "release cannot name a null raw asset" "$PUB" knowledge_writer "chk_release_members" \
  "$(R 8 production "$(members '[]' | sed 's/"raw_assets":\[\]/"raw_assets":[null]/')")"
must_fail "release cannot name a null criteria release" "$PUB" knowledge_writer "chk_release_members" \
  "$(R 9 test "$(members '[]' | sed 's/}$/,"criteria_release_ref":null}/')")"
must_fail "release cannot supersede itself on insert" "$PUB" knowledge_writer "a release cannot supersede itself" \
  "$(R 10 production "$(members '[]')" engine-1 "$SHA_A" "'rel:20260101-10'")"
must_ok "test release may contain test-environment and fixture rows" "$PUB" knowledge_writer \
  "$(R 5 test "$(members "[\"a:$(uid 44)\",\"a:$(uid 91)\"]")")"
must_ok "clean production release is stored with the snapshot-qualified engine version" "$PUB" knowledge_writer \
  "$(R 6 production "$(members "[\"a:$(uid 90)\"]")" "0.2.0+snapshot-json-1")"
must_fail "frozen release content cannot be changed" "$PUB" knowledge_writer "permission denied" "UPDATE release_manifest SET engine_version='x' WHERE release_id='rel:20260101-6';"
must_fail "even the owner cannot change frozen release content" "$PUB" admin "append_only" "UPDATE release_manifest SET engine_version='x' WHERE release_id='rel:20260101-6';"
must_ok "withdrawal mark is allowed" "$PUB" knowledge_writer "UPDATE release_manifest SET withdrawn_at=now(), withdrawal_reason='error confirmed' WHERE release_id='rel:20260101-6';"
must_fail "a withdrawal cannot be undone" "$PUB" knowledge_writer "append_only" "UPDATE release_manifest SET withdrawn_at=NULL, withdrawal_reason=NULL WHERE release_id='rel:20260101-6';"
must_fail "a withdrawal reason cannot be rewritten" "$PUB" knowledge_writer "append_only" "UPDATE release_manifest SET withdrawal_reason='other' WHERE release_id='rel:20260101-6';"
must_fail "a release cannot supersede itself" "$PUB" knowledge_writer "append_only" "UPDATE release_manifest SET superseded_by='rel:20260101-5' WHERE release_id='rel:20260101-5' ;"
must_ok "superseded_by can be set once" "$PUB" knowledge_writer "UPDATE release_manifest SET superseded_by='rel:20260101-6' WHERE release_id='rel:20260101-5';"
must_fail "superseded_by cannot be re-pointed" "$PUB" knowledge_writer "append_only" "UPDATE release_manifest SET superseded_by=NULL WHERE release_id='rel:20260101-5';"
must_ok "seed: fixture node" "$PUB" knowledge_writer "INSERT INTO node (id,kind,label,onto_version,origin) VALUES ('n:fixnode','Condition','fixture node','onto-0.2','fixture');"
must_fail "production release with a fixture node is rejected" "$PUB" knowledge_writer "chk_release_production_clean" \
  "$(R 7 production "$(members "[]" | sed 's/"nodes":\[\]/"nodes":["n:fixnode"]/')")"
must_fail "release rows cannot be deleted" "$PUB" admin "append_only" "DELETE FROM release_manifest;"

say "== CodeSystem (B8) =="
must_fail "service CodeSystem without official source raw asset is rejected" "$PUB" knowledge_writer "chk_code_system_official_source" \
  "INSERT INTO code_system (id,name,revision,origin) VALUES ('codesys:kcd-9','KCD','9','pipeline');"
must_fail "fixture CodeSystem must carry the fixture- name" "$PUB" knowledge_writer "chk_code_system_fixture_name" \
  "INSERT INTO code_system (id,name,revision,origin) VALUES ('codesys:kcd-approx','approx','0','fixture');"
must_ok "fixture CodeSystem needs no source" "$PUB" knowledge_writer "INSERT INTO code_system (id,name,revision,origin) VALUES ('codesys:fixture-kcd-approx','approx','0','fixture');"
must_ok "official CodeSystem with raw asset + code list hash" "$PUB" knowledge_writer "INSERT INTO code_system (id,name,revision,raw_asset_id,codes_sha256,origin) VALUES ('codesys:kcd-9','KCD','9','$RAW','$SHA_B','pipeline');"

say "== 판단 기준(criteria) =="
CRIT_V1="crit:need-test@1"
must_ok "criterion + version 1 + source in one transaction" "$PUB" criteria_writer \
  "BEGIN;
INSERT INTO criteria.criterion (id,kind,label,scope) VALUES ('crit:need-test','priority_rule','label','{\"situations\":[],\"subjects\":[]}');
INSERT INTO criteria.criterion_version (id,criterion_id,version,valid_from,rationale,origin) VALUES ('$CRIT_V1','crit:need-test',1,'2026-01-01','why','pipeline');
INSERT INTO criteria.criterion_source (criterion_version_id,ref,evidence_kind) VALUES ('$CRIT_V1','raw:sha256:$SHA_A','public_statistic');
COMMIT;"
must_fail "criterion version without a source cannot commit" "$PUB" criteria_writer "chk_criterion_version_has_source" \
  "BEGIN;
INSERT INTO criteria.criterion (id,kind,label,scope) VALUES ('crit:nosrc','priority_rule','label','{\"situations\":[],\"subjects\":[]}');
INSERT INTO criteria.criterion_version (id,criterion_id,version,valid_from,rationale,origin) VALUES ('crit:nosrc@1','crit:nosrc',1,'2026-01-01','why','pipeline');
COMMIT;"
must_fail "version 2 that does not supersede version 1 is rejected" "$PUB" criteria_writer "chk_criterion_supersedes" \
  "BEGIN;
INSERT INTO criteria.criterion_version (id,criterion_id,version,valid_from,rationale,origin) VALUES ('crit:need-test@2','crit:need-test',2,'2026-01-01','why','pipeline');
INSERT INTO criteria.criterion_source (criterion_version_id,ref,evidence_kind) VALUES ('crit:need-test@2','raw:sha256:$SHA_A','statute');
COMMIT;"
must_fail "unknown source kind is rejected" "$PUB" criteria_writer "vocab_criterion_source_kind" \
  "BEGIN;
INSERT INTO criteria.criterion_version (id,criterion_id,version,valid_from,rationale,origin,supersedes,correction_reason) VALUES ('crit:need-test@2','crit:need-test',2,'2026-01-01','why','pipeline','$CRIT_V1','error_correction');
INSERT INTO criteria.criterion_source (criterion_version_id,ref,evidence_kind) VALUES ('crit:need-test@2','raw:sha256:$SHA_A','opinion');
COMMIT;"
must_ok "correction = new version superseding the old one (v1 stays)" "$PUB" criteria_writer \
  "BEGIN;
INSERT INTO criteria.criterion_version (id,criterion_id,version,valid_from,rationale,origin,supersedes,correction_reason) VALUES ('crit:need-test@2','crit:need-test',2,'2026-01-01','why','pipeline','$CRIT_V1','error_correction');
INSERT INTO criteria.criterion_source (criterion_version_id,ref,evidence_kind) VALUES ('crit:need-test@2','raw:sha256:$SHA_A','editorial');
COMMIT;"
[ "$(q "$PUB" "SELECT count(*) FROM criteria.criterion_version")" = "2" ] && ok "v1 was not erased by the correction" || bad "v1 missing after correction"
must_fail "a version cannot be superseded twice" "$PUB" criteria_writer "criterion_version_supersedes_key" \
  "BEGIN;
INSERT INTO criteria.criterion_version (id,criterion_id,version,valid_from,rationale,origin,supersedes,correction_reason) VALUES ('crit:need-test@3','crit:need-test',3,'2026-01-01','why','pipeline','$CRIT_V1','error_correction');
INSERT INTO criteria.criterion_source (criterion_version_id,ref,evidence_kind) VALUES ('crit:need-test@3','raw:sha256:$SHA_A','editorial');
COMMIT;"
must_fail "criterion version cannot be updated" "$PUB" admin "append_only" "UPDATE criteria.criterion_version SET rationale='x';"
must_fail "criterion text with a private prefix is rejected (K8)" "$PUB" criteria_writer "chk_no_private_ids" \
  "INSERT INTO criteria.criterion (id,kind,label,scope) VALUES ('crit:k8','priority_rule','assume:$(uid 1)@1','{\"situations\":[],\"subjects\":[]}');"

say "== I12: 역할 권한 (공개 DB) =="
must_fail "I12 personal cannot insert into a public table" "$PUB" personal "permission denied for table node" "INSERT INTO node (id,kind,onto_version,origin) VALUES ('n:p','Condition','onto-0.2','pipeline');"
must_fail "I12 personal cannot insert an assertion" "$PUB" personal "permission denied for table assertion" "$(A 120 "n:x" has_condition "'n:y'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "I12 personal cannot update a public table" "$PUB" personal "permission denied" "UPDATE release_manifest SET withdrawn_at=now(), withdrawal_reason='x';"
must_fail "I12 personal cannot delete from a public table" "$PUB" personal "permission denied" "DELETE FROM gap;"
must_fail "I12 personal cannot truncate a public table" "$PUB" personal "permission denied" "TRUNCATE node;"
must_fail "I12 personal cannot create objects in the public schema" "$PUB" personal "permission denied for schema public" "CREATE TABLE sneaky (x int);"
must_fail "I12 personal cannot insert into criteria" "$PUB" personal "permission denied" "INSERT INTO criteria.criterion (id,kind,label,scope) VALUES ('crit:p','priority_rule','l','{\"situations\":[],\"subjects\":[]}');"
must_ok "personal may read released knowledge" "$PUB" personal "SELECT count(*) FROM release_manifest; SELECT count(*) FROM assertion;"
must_fail "personal cannot read raw archive rows" "$PUB" personal "permission denied for table raw_asset" "SELECT * FROM raw_asset;"
must_fail "data_writer cannot write judgements (assertion)" "$PUB" data_writer "permission denied for table assertion" "$(A 121 "n:x" has_condition "'n:y'" pending c1 pipeline NULL "$EV_OBS_SEG")"
must_fail "data_writer cannot write criteria" "$PUB" data_writer "permission denied" "INSERT INTO criteria.criterion (id,kind,label,scope) VALUES ('crit:d','priority_rule','l','{\"situations\":[],\"subjects\":[]}');"
must_fail "knowledge_writer cannot write raw archive rows" "$PUB" knowledge_writer "permission denied for table raw_asset" "INSERT INTO raw_asset (id,sha256,byte_length,media_type,storage_key) VALUES ('raw:sha256:$(rep e 64)','$(rep e 64)',1,'application/pdf','k');"
must_fail "criteria_writer cannot write public knowledge" "$PUB" criteria_writer "permission denied for table node" "INSERT INTO node (id,kind,onto_version,origin) VALUES ('n:c','Condition','onto-0.2','pipeline');"
must_ok "data_writer writes observations" "$PUB" data_writer "INSERT INTO raw_asset (id,sha256,byte_length,media_type,storage_key) VALUES ('raw:sha256:$(rep e 64)','$(rep e 64)',1,'application/pdf','k');"
must_fail "nobody can delete (data_writer)" "$PUB" data_writer "permission denied" "DELETE FROM raw_asset;"
must_ok "acquisition tasks (operational state) can change" "$PUB" data_writer \
  "INSERT INTO gap (id,subject,status) VALUES ('gap:$(uid 2)','n:sc1','unqueried'); INSERT INTO acquisition_task (id,gap_id) VALUES ('task:$(uid 1)','gap:$(uid 2)'); UPDATE acquisition_task SET state='running', attempts=1;"

say "== 개인 영역 DB =="
PID="person:$(uid 1)"
must_ok "personal writes profile, consent, upload" "$PRV" personal \
  "INSERT INTO personal.profile (person_id) VALUES ('$PID');
INSERT INTO personal.consent (id,person_id,purpose,granted_at,version) VALUES ('consent:$(uid 1)','$PID','document_processing',now(),'v1');
INSERT INTO personal.upload (id,person_id,received_at,byte_length,sha256,storage_ref) VALUES ('upload:$(uid 1)','$PID',now(),10,'$SHA_A','priv/obj1');"
must_fail "unknown consent purpose is rejected" "$PRV" personal "consent_purpose_check" \
  "INSERT INTO personal.consent (id,person_id,purpose,granted_at,version) VALUES ('consent:$(uid 2)','$PID','marketing',now(),'v1');"
must_fail "snapshot 'matched' without a release/sales config is rejected" "$PRV" personal "chk_snapshot_match_has_config" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match) VALUES ('contract:$(uid 1)','$PID','matched');"
must_fail "snapshot component with an unknown fact_source is rejected" "$PRV" personal "vocab_fact_source" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 1)','$PID','unmatched','[{\"cov_ref\":\"c\",\"insured_amount_krw\":1,\"value_state\":\"observed\",\"fact_source\":\"guess\",\"confirm_party\":\"user\",\"as_of\":\"2026-01-01\"}]');"
must_ok "snapshot with vocabulary-valid components (contract: ids are legal here)" "$PRV" personal \
  "INSERT INTO personal.contract_snapshot (id,person_id,upload_id,version_match,components) VALUES ('contract:$(uid 1)','$PID','upload:$(uid 1)','unmatched','[{\"cov_ref\":\"c\",\"insured_amount_krw\":1000,\"value_state\":\"observed\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_ok "snapshot component keeps an unreadable amount unknown instead of a number" "$PRV" personal \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 2)','$PID','unmatched','[{\"cov_ref\":\"c\",\"value_state\":\"unreadable\",\"unknown_reason\":\"스캔 판독 불가\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_fail "snapshot component with an unknown state cannot carry an amount" "$PRV" personal "contract_snapshot_components_check" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 3)','$PID','unmatched','[{\"cov_ref\":\"c\",\"insured_amount_krw\":0,\"value_state\":\"unreadable\",\"unknown_reason\":\"스캔 판독 불가\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_fail "snapshot component without a reason for an unknown amount is rejected" "$PRV" personal "contract_snapshot_components_check" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 4)','$PID','unmatched','[{\"cov_ref\":\"c\",\"value_state\":\"not_found\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_fail "snapshot component with a known state but no amount is rejected" "$PRV" personal "contract_snapshot_components_check" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 5)','$PID','unmatched','[{\"cov_ref\":\"c\",\"value_state\":\"observed\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_fail "snapshot component with a JSON-null value_state is rejected (not treated as SQL NULL)" "$PRV" personal "contract_snapshot_components_check" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 6)','$PID','unmatched','[{\"cov_ref\":\"c\",\"value_state\":null,\"unknown_reason\":\"x\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
for key in cov_ref as_of; do
  must_fail "snapshot component rejects null $key" "$PRV" personal "contract_snapshot_components_check" \
    "UPDATE personal.contract_snapshot SET components=jsonb_set(components,'{0,$key}','null') WHERE id='contract:$(uid 1)';"
done
must_ok "an unknown component amount may still be null" "$PRV" personal \
  "UPDATE personal.contract_snapshot SET components=jsonb_set(components,'{0,insured_amount_krw}','null') WHERE id='contract:$(uid 2)';"
must_ok "assumption v1 then v2 superseding v1" "$PRV" personal \
  "INSERT INTO personal.user_assumption (id,version,person_id,kind,value,scope,recorded_at) VALUES ('assume:$(uid 1)',1,'$PID','income','{\"v\":1}','{}',now());
INSERT INTO personal.user_assumption (id,version,person_id,kind,value,scope,recorded_at,supersedes_version) VALUES ('assume:$(uid 1)',2,'$PID','income','{\"v\":2}','{}',now(),1);"
must_fail "assumption v2 without supersedes is rejected" "$PRV" personal "chk_assumption_supersedes_older" \
  "INSERT INTO personal.user_assumption (id,version,person_id,kind,value,scope,recorded_at) VALUES ('assume:$(uid 1)',3,'$PID','income','{}','{}',now());"
must_fail "an assumption cannot be an 'actual' fact" "$PRV" personal "user_assumption_fact_kind_check" \
  "INSERT INTO personal.user_assumption (id,version,person_id,kind,value,scope,recorded_at,fact_kind) VALUES ('assume:$(uid 2)',1,'$PID','income','{}','{}',now(),'actual');"
must_fail "evaluation without release_id is rejected (I16)" "$PRV" personal "release_id" \
  "INSERT INTO personal.evaluation (id,person_id,input_hash,result,input_freshness,knowledge_freshness,usage_restriction,reproducible,computed_at) VALUES ('eval:$(uid 1)','$PID','$SHA_A','{}','fresh','fresh','none',true,now());"
must_fail "evaluation with an unknown usage_restriction is rejected" "$PRV" personal "vocab_usage_restriction" \
  "INSERT INTO personal.evaluation (id,person_id,release_id,input_hash,result,input_freshness,knowledge_freshness,usage_restriction,reproducible,computed_at) VALUES ('eval:$(uid 1)','$PID','rel:20260101-6','$SHA_A','{}','fresh','fresh','blocked',true,now());"
must_ok "evaluation + dependency record" "$PRV" personal \
  "INSERT INTO personal.evaluation (id,person_id,release_id,input_hash,result,input_freshness,knowledge_freshness,usage_restriction,reproducible,computed_at) VALUES ('eval:$(uid 1)','$PID','rel:20260101-6','$SHA_A','{}','fresh','withdrawn','hold',true,now());
INSERT INTO personal.conclusion_dependency (conclusion_id,evaluation_id,deps,unknown_overlap,produced_by,computed_at) VALUES ('concl:1','eval:$(uid 1)','{\"assertions\":[],\"facts\":[],\"rules\":[],\"criteria\":[]}','[{\"ref\":\"n:x\",\"state\":\"ambiguous\"}]','engine_trace',now());"
must_fail "dependency with an unknown overlap state is rejected" "$PRV" personal "unknown_overlap" \
  "INSERT INTO personal.conclusion_dependency (conclusion_id,evaluation_id,deps,unknown_overlap,produced_by,computed_at) VALUES ('concl:2','eval:$(uid 1)','{\"assertions\":[],\"facts\":[],\"rules\":[],\"criteria\":[]}','[{\"ref\":\"n:x\",\"state\":\"maybe\"}]','compose',now());"
must_fail "dependency rejects a null required list" "$PRV" personal "conclusion_dependency_deps_check" \
  "UPDATE personal.conclusion_dependency SET deps=jsonb_set(deps,'{criteria}','null');"
for key in ref state; do
  must_fail "unknown overlap rejects null $key" "$PRV" personal "conclusion_dependency_unknown_overlap_check" \
    "UPDATE personal.conclusion_dependency SET unknown_overlap=jsonb_set(unknown_overlap,'{0,$key}','null');"
done
must_fail "plan item with an unknown action is rejected" "$PRV" personal "vocab_plan_action" \
  "INSERT INTO personal.plan (id,person_id,release_id,items) VALUES ('plan:$(uid 1)','$PID','rel:20260101-6','[{\"action\":\"cancel\"}]');"
must_ok "plan with vocabulary actions" "$PRV" personal "INSERT INTO personal.plan (id,person_id,release_id,items) VALUES ('plan:$(uid 1)','$PID','rel:20260101-6','[{\"action\":\"keep\"},{\"action\":\"add\"}]');"
must_fail "plan item rejects null action" "$PRV" personal "plan_items_check" \
  "UPDATE personal.plan SET items=jsonb_set(items,'{1,action}','null');"
for key in target state; do
  must_fail "deletion step rejects null $key" "$PRV" personal "deletion_job_steps_check" \
    "INSERT INTO personal.deletion_job (id,person_id,requested_at,steps) VALUES ('del:$(uid 1)','$PID',now(),
      jsonb_set('[{\"target\":\"raw\",\"state\":\"pending\"}]','{0,$key}','null'));"
done
must_fail "deletion step with an unknown target is rejected" "$PRV" personal "steps" \
  "INSERT INTO personal.deletion_job (id,person_id,requested_at,steps) VALUES ('del:$(uid 1)','$PID',now(),'[{\"target\":\"backup\",\"state\":\"pending\"}]');"
OTHER="person:$(uid 51)"
must_ok "second profile" "$PRV" personal "INSERT INTO personal.profile (person_id) VALUES ('$OTHER');"
must_fail "cross-person snapshot" "$PRV" personal "snapshot_upload_owner" \
  "INSERT INTO personal.contract_snapshot (id,person_id,upload_id,version_match) VALUES ('contract:$(uid 51)','$OTHER','upload:$(uid 1)','unmatched');"
must_fail "cross-person evaluation" "$PRV" personal "evaluation_snapshot_owner" \
  "INSERT INTO personal.evaluation VALUES ('eval:$(uid 51)','$OTHER','contract:$(uid 1)','rel:20260101-6',NULL,'$SHA_A','{}','fresh','fresh','none',true,now());"
must_fail "cross-person plan" "$PRV" personal "plan_snapshot_owner" \
  "INSERT INTO personal.plan VALUES ('plan:$(uid 51)','$OTHER','contract:$(uid 1)','rel:20260101-6','[]');"
must_fail "cross-person assumption" "$PRV" personal "fk_assumption_supersedes" \
  "INSERT INTO personal.user_assumption (id,version,person_id,kind,value,scope,recorded_at,supersedes_version) VALUES ('assume:$(uid 1)',3,'$OTHER','income','{}','{}',now(),2);"
must_ok "deletion job starts" "$PRV" personal "INSERT INTO personal.deletion_job (id,person_id,requested_at,steps) VALUES ('del:$(uid 1)','$PID',now(),'[{\"target\":\"raw\",\"state\":\"pending\"}]');"
must_fail "write after deletion started is rejected (ONJ-PS-S-031)" "$PRV" personal "ONJ-PS-S-031" \
  "INSERT INTO personal.upload (id,person_id,received_at,byte_length,sha256,storage_ref) VALUES ('upload:$(uid 2)','$PID',now(),10,'$SHA_A','priv/obj2');"
must_fail "late evaluation write is rejected too" "$PRV" personal "ONJ-PS-S-031" \
  "INSERT INTO personal.evaluation (id,person_id,release_id,input_hash,result,input_freshness,knowledge_freshness,usage_restriction,reproducible,computed_at) VALUES ('eval:$(uid 2)','$PID','rel:20260101-6','$SHA_A','{}','fresh','fresh','none',true,now());"
n_late="$(q "$PRV" "SELECT count(DISTINCT tgrelid) FROM pg_trigger WHERE tgname='reject_late_write'")"
[ "$n_late" = "8" ] && ok "reject_late_write covers all 8 personal data tables (incl. profile, consent)" || bad "reject_late_write coverage wrong" "triggers=$n_late (want 8)"
[ "$(q "$PRV" "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid WHERE t.tgname='reject_late_write' AND c.relname='deletion_job'")" = "0" ] \
  && ok "deletion_job has no late-write trigger (the deletion procedure writes it)" || bad "deletion_job must stay writable for the deletion procedure"
must_fail "late consent grant is rejected (ONJ-PS-S-031 covers consent)" "$PRV" personal "ONJ-PS-S-031" \
  "INSERT INTO personal.consent (id,person_id,purpose,granted_at,version) VALUES ('consent:$(uid 3)','$PID','document_processing',now(),'v1');"
must_fail "late consent withdrawal is rejected too" "$PRV" personal "ONJ-PS-S-031" \
  "UPDATE personal.consent SET withdrawn_at=now() WHERE id='consent:$(uid 1)';"
must_fail "late profile update is rejected (ONJ-PS-S-031 covers profile)" "$PRV" personal "ONJ-PS-S-031" \
  "UPDATE personal.profile SET created_at=now() WHERE person_id='$PID';"
must_fail "late upload UPDATE is rejected (not just INSERT)" "$PRV" personal "ONJ-PS-S-031" \
  "UPDATE personal.upload SET state='extracted' WHERE id='upload:$(uid 1)';"
must_ok "deletion job for a second person starts" "$PRV" personal \
  "INSERT INTO personal.deletion_job (id,person_id,requested_at,steps) VALUES ('del:$(uid 2)','person:$(uid 9)',now(),'[{\"target\":\"raw\",\"state\":\"pending\"}]');"
must_fail "re-creating a deleted person's profile is rejected" "$PRV" personal "ONJ-PS-S-031" \
  "INSERT INTO personal.profile (person_id) VALUES ('person:$(uid 9)');"
must_ok "the deletion procedure itself can still update its job (counter)" "$PRV" personal \
  "UPDATE personal.deletion_job SET late_writes_rejected_count=late_writes_rejected_count+1 WHERE person_id='$PID';"
must_ok "another person's profile and consent are unaffected" "$PRV" personal \
  "INSERT INTO personal.profile (person_id) VALUES ('person:$(uid 8)');
INSERT INTO personal.consent (id,person_id,purpose,granted_at,version) VALUES ('consent:$(uid 8)','person:$(uid 8)','service_required',now(),'v1');"
must_fail "immutable deletion owner" "$PRV" personal "permission denied" \
  "UPDATE personal.deletion_job SET person_id='$OTHER' WHERE person_id='$PID';"
must_ok "deletion progress allowed" "$PRV" personal \
  "UPDATE personal.deletion_job SET steps='[]' WHERE person_id='$PID';"
must_fail "the deletion record itself cannot be deleted" "$PRV" personal "permission denied" "DELETE FROM personal.deletion_job;"
for r in data_writer knowledge_writer criteria_writer; do
  must_fail "I12 $r cannot read personal data" "$PRV" "$r" "permission denied" "SELECT * FROM personal.profile;"
  must_fail "I12 $r cannot write personal data" "$PRV" "$r" "permission denied" "INSERT INTO personal.profile (person_id) VALUES ('person:$(uid 7)');"
done
must_fail "personal DB has no public knowledge tables" "$PRV" personal "does not exist" "SELECT * FROM assertion;"

say "== 개인 DB 01 → 03 업그레이드 =="
# 01_schema.sql은 고치지 않는다. 기존 설치(01~02)에 03을 적용해 value_state 계약이 실제로 추가되는지 본다.
psql_admin postgres -c "CREATE DATABASE \"$PUP\"" || exit 1
psql_admin "$PUP" --single-transaction -f "$db_dir/personal/00_roles.sql" -f "$db_dir/personal/01_schema.sql" \
  -f "$db_dir/personal/02_grants.sql" || exit 1
must_ok "schema before 03 stores a component without value_state" "$PUP" personal \
  "INSERT INTO personal.profile (person_id) VALUES ('person:$(uid 40)');
INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 40)','person:$(uid 40)','unmatched','[{\"cov_ref\":\"c\",\"insured_amount_krw\":1000,\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
if psql_admin "$PUP" --single-transaction -f "$db_dir/personal/03_components_value_state.sql" >/tmp/onjeon-dbtest-p03.$$ 2>&1; then
  bad "03 upgrade refuses components without value_state (expected rejection, but it succeeded)"
elif grep -qF "without a valid value_state" /tmp/onjeon-dbtest-p03.$$; then
  ok "03 upgrade refuses components without value_state with a clear message"
else
  bad "03 upgrade refuses components without value_state (wrong reason)" "$(cat /tmp/onjeon-dbtest-p03.$$)"
fi
rm -f /tmp/onjeon-dbtest-p03.$$
# contract_snapshot은 append_only가 아니므로 기존 행을 새 계약 모양으로 고친 뒤 다시 적용할 수 있다.
psql_admin "$PUP" --single-transaction -c "SET ROLE personal; UPDATE personal.contract_snapshot SET components='[{\"cov_ref\":\"c\",\"insured_amount_krw\":1000,\"value_state\":\"observed\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]' WHERE id='contract:$(uid 40)';" || exit 1
psql_admin "$PUP" --single-transaction -f "$db_dir/personal/03_components_value_state.sql" || exit 1
must_ok "03 upgrade keeps a corrected existing component" "$PUP" personal \
  "SELECT 1 FROM personal.contract_snapshot WHERE id='contract:$(uid 40)';"
must_ok "upgraded personal schema stores an unreadable amount with NULL and a reason" "$PUP" personal \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 41)','person:$(uid 40)','unmatched','[{\"cov_ref\":\"c\",\"value_state\":\"unreadable\",\"unknown_reason\":\"스캔 판독 불가\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_fail "upgraded personal schema rejects an unreadable amount stored as a number" "$PUP" personal "contract_snapshot_components_check" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 42)','person:$(uid 40)','unmatched','[{\"cov_ref\":\"c\",\"insured_amount_krw\":1000,\"value_state\":\"unreadable\",\"unknown_reason\":\"스캔 판독 불가\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"
must_fail "upgraded personal schema rejects an observed component without an amount" "$PUP" personal "contract_snapshot_components_check" \
  "INSERT INTO personal.contract_snapshot (id,person_id,version_match,components) VALUES ('contract:$(uid 43)','person:$(uid 40)','unmatched','[{\"cov_ref\":\"c\",\"value_state\":\"observed\",\"fact_source\":\"pdf_extracted\",\"confirm_party\":\"document\",\"as_of\":\"2026-01-01\"}]');"

say "== 개인 DB 04 → 05 업그레이드 =="
psql_admin "$PUP" --single-transaction -f "$db_dir/personal/04_person_isolation.sql" || exit 1
must_ok "04 allows a plan with JSON-null action" "$PUP" personal \
  "INSERT INTO personal.plan (id,person_id,release_id,items) VALUES ('plan:$(uid 40)','person:$(uid 40)','rel:20260101-6','[{\"action\":null}]');"
must_fail "05 rejects a null action in an existing plan" "$PUP" admin "plan_items_check" \
  "BEGIN; $(cat "$db_dir/personal/05_required_json_properties.sql") COMMIT;"
must_ok "repair the existing plan before retrying" "$PUP" personal \
  "UPDATE personal.plan SET items='[{\"action\":\"keep\"}]' WHERE id='plan:$(uid 40)';"
psql_admin "$PUP" --single-transaction -f "$db_dir/personal/05_required_json_properties.sql" || exit 1
must_fail "05 checks the action after upgrade" "$PUP" personal "plan_items_check" \
  "UPDATE personal.plan SET items='[{\"action\":null}]' WHERE id='plan:$(uid 40)';"

say "== 변이 시험: 제약을 풀면 같은 입력이 통과해야 한다 (시험이 그 제약을 보고 있다는 증거) =="
mutate() { # NAME DB SETUP_SQL VERIFY_SQL ROLE [TEMPLATE]  — 변이마다 새 복제본에서 하나만 푼다. 기본 복제본은 $PUB.
  local tpl="${6:-$PUB}"
  psql_admin postgres -c "DROP DATABASE IF EXISTS \"$MUT\"" >/dev/null 2>&1
  psql_admin postgres -c "CREATE DATABASE \"$MUT\" TEMPLATE \"$tpl\"" >/dev/null 2>&1 || { bad "mutation '$1': cannot clone database"; return; }
  run_sql "$MUT" admin "$3"
  [ $rc -ne 0 ] && { bad "mutation '$1': setup failed" "$out"; return; }
  run_sql "$MUT" "$5" "$4"
  if [ $rc -eq 0 ]; then ok "mutation '$1': input now passes, so the real constraint was what rejected it"; else bad "mutation '$1': still rejected after removing the constraint" "$out"; fi
}
mutate "chk_fixture_never_accepted" x "ALTER TABLE assertion DROP CONSTRAINT chk_fixture_never_accepted;" "$(A 200 "n:x" has_condition "'n:y'" accepted c1 fixture "'$RD_OK'" "$EV_OBS_SEG")" knowledge_writer
mutate "chk_accepted_needs_decision" x "ALTER TABLE assertion DROP CONSTRAINT chk_accepted_needs_decision; DROP TRIGGER assertion_guard ON assertion;" "$(A 201 "n:x" has_condition "'n:y'" accepted c1 pipeline NULL "$EV_OBS_SEG")" knowledge_writer
mutate "chk_premium_raw_vs_eligible" x "ALTER TABLE premium_observation DROP CONSTRAINT chk_premium_raw_vs_eligible;" "$(P 202 true accepted pipeline "'$RD_OK'" "'$condition_set'::jsonb" "NULL" "'2026-01-01'" "'{package_binding}'" "$SINGLE")" knowledge_writer
mutate "chk_no_private_ids" x "DROP TRIGGER chk_no_private_ids ON node;" "INSERT INTO node (id,kind,label,onto_version,origin) VALUES ('n:mut','Condition','contract:$(uid 1)','onto-0.2','pipeline');" knowledge_writer
mutate "I12 grants" x "GRANT INSERT ON node TO personal;" "INSERT INTO node (id,kind,onto_version,origin) VALUES ('n:mut2','Condition','onto-0.2','pipeline');" personal
mutate "fk_realizes_edition" x "ALTER TABLE assertion DROP CONSTRAINT fk_realizes_edition;" "$(A 203 "$SEG" realizes "'ted:$(uid 99)'" pending c1 pipeline NULL "$EV_OBS_SEG")" knowledge_writer
mutate "chk_structural_ref_object" x "ALTER TABLE assertion DROP CONSTRAINT chk_structural_ref_object;" "INSERT INTO assertion (id,subject,predicate,value,scope,recorded_at,observed_at,evidence,criticality,value_state,review_status,extractor_tool,extractor_version,origin,onto_version,created_by_run) VALUES ('a:$(uid 921)','$SEG','realizes','{\"raw\":\"x\"}','{}',now(),now(),'$EV_OBS_SEG'::jsonb,'c1','observed','pending','tool','1','pipeline','onto-0.2','run-1');" knowledge_writer
mutate "chk_premium_missing_no_null" x "ALTER TABLE premium_observation DROP CONSTRAINT chk_premium_missing_no_null;" "$(P 205 false pending pipeline NULL "'{\"age\":\"40\"}'::jsonb" "NULL" "'2026-01-01'" "'{NULL}'")" data_writer
mutate "chk_premium_missing_conditions" x "ALTER TABLE premium_observation DROP CONSTRAINT chk_premium_missing_conditions;" "$(bundle_variant conditions "'{\"age\":\"40\",\"sex\":\"not_disclosed\"}'::jsonb")" knowledge_writer
mutate "chk_premium_condition_value_types" x "ALTER TABLE premium_observation DROP CONSTRAINT chk_premium_condition_value_types;" "$(P 206 false pending pipeline NULL "'{\"age\":null,\"sex\":\"male\"}'::jsonb" "'none'" "'2026-01-01'" "'{conditions}'" "$SINGLE")" data_writer
mutate "premium_basis_guard" x "DROP TRIGGER premium_basis_guard ON premium_observation;" "$(bundle_variant conditions "'{\"age\":\"40\"}'::jsonb")" knowledge_writer
mutate "chk_premium_amount_matches_value_state" x "ALTER TABLE premium_observation DROP CONSTRAINT chk_premium_amount_matches_value_state;" "INSERT INTO premium_observation (id,evidence,raw_amount,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,unknown_reason,review_status,origin) VALUES ('premium:$(uid 208)','$EV_OBS_RAW'::jsonb,12000,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'unreadable','가격표 스캔 판독 불가','pending','pipeline');" data_writer
mutate "chk_premium_unknown_reason_matches_value_state" x "ALTER TABLE premium_observation DROP CONSTRAINT chk_premium_unknown_reason_matches_value_state;" "INSERT INTO premium_observation (id,evidence,price_basis,observed_at,conditions,missing_dimensions,comparison_eligible,value_state,review_status,origin) VALUES ('premium:$(uid 209)','$EV_OBS_RAW'::jsonb,'illustrative',now(),'{\"age\":\"40\"}'::jsonb,'{package_binding,as_of,payment_cycle,comparison_basis_id}',false,'not_found','pending','pipeline');" data_writer
mutate "chk_c0_basis" x "DROP TRIGGER assertion_guard ON assertion;" "$(A 204 "n:cov9" has_condition "'n:y'" accepted c0 pipeline "'$RD_OK'" "$EV_BASIS_SUM")" knowledge_writer
mutate "reject_late_write on consent" x "DROP TRIGGER reject_late_write ON personal.consent;" "INSERT INTO personal.consent (id,person_id,purpose,granted_at,version) VALUES ('consent:$(uid 4)','$PID','document_processing',now(),'v1');" personal "$PRV"
mutate "reject_late_write on profile" x "DROP TRIGGER reject_late_write ON personal.profile;" "INSERT INTO personal.profile (person_id) VALUES ('person:$(uid 9)');" personal "$PRV"

say "== 정적 검사 =="
sql_files="$(find "$db_dir" \( -name '*.sql' -o -name '*.sh' -o -name '*.py' \) | sort)"
migration_files="$(find "$db_dir" \( -name '*.sql' -o -name 'apply.sh' \) | sort)"
# shellcheck disable=SC2086
if grep -nE 'packages/fixtures|docs/blueprint/' $migration_files >/dev/null; then
  bad "B7: migrations must not reference fixture or blueprint-doc paths"; grep -nE 'packages/fixtures|docs/blueprint/' $migration_files
else ok "B7: no packages/fixtures or docs/blueprint reference in migrations"; fi
# apply.sh는 모든 파일을 단일 psql --single-transaction 호출로 적용해야 한다(부분 적용 금지).
for s in "$db_dir/public/apply.sh" "$db_dir/personal/apply.sh"; do
  if [ "$(grep -cE '^[[:space:]]*psql ' "$s")" = "1" ] && grep -E '^[[:space:]]*psql ' "$s" | grep -q -- '--single-transaction'; then
    ok "$(basename "$(dirname "$s")")/apply.sh: one psql --single-transaction invocation"
  else
    bad "$(basename "$(dirname "$s")")/apply.sh must apply everything in one psql --single-transaction invocation"
  fi
done
missing=""
for f in "$here"/[0-9]*.sql "$db_dir/criteria"/[0-9]*.sql; do
  grep -qF -- "$(basename "$f")" "$db_dir/public/apply.sh" || missing="$missing $(basename "$f")"
done
for f in "$db_dir/personal"/[0-9]*.sql; do
  grep -qF -- "$(basename "$f")" "$db_dir/personal/apply.sh" || missing="$missing personal/$(basename "$f")"
done
[ -z "$missing" ] && ok "apply.sh lists every migration file" || bad "apply.sh misses files:$missing"
# shellcheck disable=SC2086
if grep -nEi '(api[_-]?key|secret|token|passw(or)?d)[[:space:]]*[:=][[:space:]]*["'"'"'][A-Za-z0-9_-]{8,}' $sql_files >/dev/null; then bad "secret-looking literal found"; else ok "no secret-looking literals"; fi
# shellcheck disable=SC2086
if grep -nEi '\b(claude|gpt|gemini|llama|opus|sonnet|haiku)[-a-z0-9.]*[0-9]' $sql_files >/dev/null; then bad "model identifier found in db files"; else ok "no model identifier strings in db files"; fi

say ""
say "RESULT: passed=$pass failed=$fail"
[ "$fail" -eq 0 ] && { say "DB CONSTRAINTS: PASSED"; exit 0; }
say "DB CONSTRAINTS: FAILED"; exit 1
