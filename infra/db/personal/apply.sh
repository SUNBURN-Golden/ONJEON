#!/usr/bin/env bash
# 개인 영역 DB에 스키마와 권한을 적용한다. 공개 영역 DB와 다른 DB(다른 서버)에 적용한다. 접속 정보는 psql 환경 변수 또는 첫 인자의 접속 URL.
# 전체 파일을 하나의 트랜잭션으로 적용한다: 뒤 파일이 실패하면 앞 파일의 역할·스키마·권한도 함께 롤백된다(부분 적용 없음).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target=()
[ $# -ge 1 ] && target=(--dbname "$1")
psql -v ON_ERROR_STOP=1 --no-psqlrc --quiet --single-transaction "${target[@]}" \
  -f "$here/00_roles.sql" \
  -f "$here/01_schema.sql" \
  -f "$here/02_grants.sql" \
  -f "$here/03_components_value_state.sql" \
  -f "$here/04_person_isolation.sql" \
  -f "$here/05_required_json_properties.sql"
