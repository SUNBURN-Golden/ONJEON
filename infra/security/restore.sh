#!/usr/bin/env bash
# Synthetic-only. No external database arguments, connection strings or credentials.
set -euo pipefail
(( $# == 0 )) || exit 2
cd "$(dirname "$0")/../.."
if [[ -n ${ONJEON_PG_BIN:-} ]]; then
    PATH="$ONJEON_PG_BIN:$PATH"
elif ! command -v initdb >/dev/null; then
    PATH="$(pg_config --bindir):$PATH"
fi
umask 077
work=$(mktemp -d /tmp/onjeon-restore.XXXXXXXX)
local_pg() {
    env -i "PATH=$PATH" "PGHOST=$work" "HOME=$work" PGUSER=postgres LC_ALL=C "$@"
}
cleanup() {
    local_pg pg_ctl -D "$work/db" -m immediate stop >/dev/null 2>&1 || true
    rm -rf "$work"
}
trap cleanup EXIT
sql() {
    local_pg psql -XqAt -v ON_ERROR_STOP=1 -d "$1"
}
local_pg initdb -D "$work/db" --encoding=UTF8 -A trust -U postgres >/dev/null
local_pg pg_ctl -D "$work/db" -o "-c listen_addresses='' -k $work" -l "$work/log" -w start >/dev/null
local_pg createdb synthetic_source
local_pg bash infra/db/personal/apply.sh synthetic_source
sql synthetic_source <<'SQL'
SET ROLE personal;
INSERT INTO personal.profile (person_id) VALUES
  ('person:01ARZ3NDEKTSV4RRFFQ69G5FAV'), ('person:01ARZ3NDEKTSV4RRFFQ69G5FAW');
SQL
local_pg pg_dump --format=custom -d synthetic_source -f "$work/snapshot"
sha256sum "$work/snapshot" >"$work/pin"
cp "$work/snapshot" "$work/control"
printf 'mutation' >>"$work/snapshot"
if sha256sum --status -c "$work/pin"; then exit 1; fi
mv "$work/control" "$work/snapshot"
sha256sum --status -c "$work/pin"
echo 'PASS snapshot mutation rejected'
# A request that arrived after the backup must still win.
sql synthetic_source <<'SQL'
SET ROLE personal;
INSERT INTO personal.deletion_job (id,person_id,requested_at,steps)
  VALUES ('del:01ARZ3NDEKTSV4RRFFQ69G5FAV','person:01ARZ3NDEKTSV4RRFFQ69G5FAV',now(),'[]');
DELETE FROM personal.profile WHERE person_id='person:01ARZ3NDEKTSV4RRFFQ69G5FAV';
SQL
local_pg createdb synthetic_recovery
# Isolate the recovery database until the current deletion ledger has been replayed.
sql synthetic_recovery <<'SQL'
REVOKE CONNECT, TEMPORARY ON DATABASE synthetic_recovery FROM PUBLIC, personal;
SQL
local_pg pg_restore --exit-on-error --single-transaction -d synthetic_recovery "$work/snapshot"
local_pg psql -Xq -v ON_ERROR_STOP=1 -d synthetic_source -c 'COPY personal.deletion_job TO STDOUT' |
    local_pg psql -Xq -v ON_ERROR_STOP=1 -d synthetic_recovery -c 'COPY personal.deletion_job FROM STDIN'
sql synthetic_recovery <<'SQL'
BEGIN;
DO $$
BEGIN
  IF (SELECT count(*) FROM personal.profile) <> 2
     OR (SELECT count(*) FROM personal.deletion_job) <> 1
     OR has_database_privilege('personal', current_database(), 'CONNECT')
  THEN RAISE EXCEPTION 'backup, ledger or isolation mismatch'; END IF;
END $$;
SET ROLE personal;
DELETE FROM personal.profile p USING personal.deletion_job d WHERE p.person_id=d.person_id;
DO $$
BEGIN
  IF (SELECT count(*) FROM personal.profile) <> 1 OR NOT EXISTS (
    SELECT FROM personal.profile WHERE person_id='person:01ARZ3NDEKTSV4RRFFQ69G5FAW'
  ) THEN RAISE EXCEPTION 'wrong profile restored'; END IF;
  BEGIN
    INSERT INTO personal.profile (person_id) VALUES ('person:01ARZ3NDEKTSV4RRFFQ69G5FAV');
    RAISE EXCEPTION 'late write accepted';
  EXCEPTION WHEN SQLSTATE '55000' THEN
    IF SQLERRM NOT LIKE 'ONJ-PS-S-031:%' THEN RAISE; END IF;
  END;
END $$;
RESET ROLE;
DO $$
DECLARE writer text;
BEGIN
  FOREACH writer IN ARRAY ARRAY['data_writer','knowledge_writer','criteria_writer'] LOOP
    IF has_database_privilege(writer,current_database(),'CONNECT')
       OR has_table_privilege(writer,'personal.profile','SELECT') THEN
      RAISE EXCEPTION 'public role can access restored profiles';
    END IF;
  END LOOP;
END $$;
GRANT CONNECT ON DATABASE synthetic_recovery TO personal;
COMMIT;
SQL
echo 'PASS restore isolated until post-backup deletion replay'
echo 'PASS survivor restored and deleted profile late write refused'
echo 'PASS public roles still denied access'
