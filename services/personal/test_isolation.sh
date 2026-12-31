#!/usr/bin/env bash
# Exercise actual public and private migrations on disposable local PostgreSQL.
set -euo pipefail
cd "$(dirname "$0")/../.."
worker=services/personal/compose.yaml
for setting in 'network_mode: none' 'read_only: true' 'user: "65531:65531"' 'cap_drop: [ALL]' 'security_opt: [no-new-privileges:true]'; do
    grep -Fq "$setting" "$worker"
done
if grep -Eiq 'env_file:|environment:|secrets:|volumes:|R2_|AWS_|credentials|privileged:' "$worker"; then
    echo 'Unexpected worker environment, mount or privilege' >&2
    exit 1
fi
echo 'PASS isolated personal worker definition'
report="$(mktemp)"
trap 'rm -f "$report"' EXIT
# Never inherit a configured database URL, user, service file or admin password.
env -i "PATH=$PATH" "ONJEON_PG_BIN=${ONJEON_PG_BIN:-}" LC_ALL=C bash infra/db/public/test.sh >"$report" 2>&1 || {
    grep -E '^FAIL' "$report" >&2 || true
    exit 1
}
for check in 'I12 personal cannot insert into a public table' 'I12 personal cannot update a public table' \
             'I12 personal cannot delete from a public table' 'I12 data_writer cannot read personal data'; do
    grep -F "PASS  $check" "$report"
done
echo 'PASS private/public role and deletion trigger regression suite'
cargo build --locked --quiet -p onjeon-personal --bin onjeon-personal
binary="${CARGO_TARGET_DIR:-target}/debug/onjeon-personal"
if [ -n "${ONJEON_PG_BIN:-}" ]; then
    PATH="$ONJEON_PG_BIN:$PATH"
elif ! command -v initdb >/dev/null 2>&1; then
    PATH="$(pg_config --bindir):$PATH"
fi
work="$(mktemp -d "${TMPDIR:-/tmp}/onjeon-personal.XXXXXX")"
cleanup() {
    env -i "PATH=$PATH" pg_ctl -D "$work/db" -m immediate stop >/dev/null 2>&1 || true
    rm -rf "$work"
    rm -f "$report"
}
trap cleanup EXIT
local_pg() {
    env -i "PATH=$PATH" "PGHOST=$work" PGUSER=postgres LC_ALL=C "$@"
}
local_pg initdb -D "$work/db" --encoding=UTF8 -A trust -U postgres >/dev/null
local_pg pg_ctl -D "$work/db" -o "-c listen_addresses='' -k $work" -l "$work/log" -w start >/dev/null
local_pg createdb synthetic_private
local_pg bash infra/db/personal/apply.sh synthetic_private
local_pg psql -Xq -v ON_ERROR_STOP=1 -d synthetic_private -c 'CREATE ROLE synthetic_personal LOGIN IN ROLE personal'
python3 -I services/personal/tests/isolated_cli.py "$binary" "$work"
