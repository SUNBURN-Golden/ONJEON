#!/usr/bin/env bash
# 공개 영역 DB(그리고 같은 DB의 criteria 스키마)에 스키마와 권한을 적용한다. 접속 정보는 psql 환경 변수(PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD) 또는
# 첫 인자의 접속 URL로 준다. 비밀번호를 명령줄에 쓰지 말고 환경 변수로 준다. 관리 역할(역할·스키마 생성 권한)로 실행한다.
# 전체 파일을 하나의 트랜잭션으로 적용한다: 뒤 파일이 실패하면 앞 파일의 역할·스키마·권한도 함께 롤백된다(부분 적용 없음).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target=()
[ $# -ge 1 ] && target=(--dbname "$1")
psql -v ON_ERROR_STOP=1 --no-psqlrc --quiet --single-transaction "${target[@]}" \
  -f "$here/00_roles.sql" \
  -f "$here/01_schema.sql" \
  -f "$here/../criteria/01_criteria.sql" \
  -f "$here/02_grants.sql" \
  -f "$here/../criteria/02_grants.sql" \
  -f "$here/03_engine_version.sql" \
  -f "$here/04_premium_derivation.sql" \
  -f "$here/05_premium_unknown_amount.sql" \
  -f "$here/06_premium_eligibility_state.sql" \
  -f "$here/07_premium_raw_conditions.sql" \
  -f "$here/08_premium_components.sql" \
  -f "$here/09_premium_comparison_basis.sql" \
  -f "$here/10_premium_integrity.sql" \
  -f "$here/11_serialize_corrections.sql" \
  -f "$here/12_manifest_and_edition_validation.sql"
