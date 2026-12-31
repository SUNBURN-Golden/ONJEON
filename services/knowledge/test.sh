#!/usr/bin/env bash
# The normal suite and the dedicated suite both execute the PostgreSQL cases.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ $# == 0 ]]; then
    exec cargo test --locked -p onjeon-knowledge -- --include-ignored --nocapture
fi
[[ $# == 1 && "$1" == --fixture ]] || exit 64

# Private fixture protocol. Each test owns a process, a socket and a data directory.
# Only the readiness line goes to the parent. Never use a supplied database.
umask 077
unset ONJEON_KNOWLEDGE_TEST_DB ONJEON_DB_ADMIN_URL DATABASE_URL
for key in "${!PG@}"; do unset "$key"; done
pgbin="${ONJEON_PG_BIN:-}"
if [[ -z "$pgbin" ]]; then
    for d in /usr/lib/postgresql/*/bin; do
        if [[ -x "$d/initdb" ]]; then pgbin="$d"; fi
    done
fi
[[ "$pgbin" == /* ]] || { echo "Disposable PostgreSQL binaries missing" >&2; exit 1; }
for cmd in pg_ctl initdb createdb postgres psql; do
    [[ -x "$pgbin/$cmd" ]] || { echo "Missing fixture binary: $cmd" >&2; exit 1; }
done
export PATH="$pgbin:$PATH"
cluster="$(mktemp -d /tmp/onjeon-kn04.XXXXXXXXXX)"
started=0
# A successful initdb reports a random data path, and pg_ctl prints a timing-
# dependent progress bar. Keep both on failure without polluting replay logs.
fixture_step() {
    local status
    "$@" >"$cluster/step.log" && return 0
    status=$?
    cat "$cluster/step.log" >&2
    return "$status"
}
cleanup() {
    rc=$?
    trap - EXIT
    if [[ "$started" == 1 || -e "$cluster/data/postmaster.pid" ]]; then
        if ! fixture_step "$pgbin/pg_ctl" -D "$cluster/data" -m immediate -w -t 45 stop >&2; then
            echo "Fixture shutdown failed. Preserving its directory." >&2
            exit 1
        fi
    fi
    rm -rf -- "$cluster" || exit 1
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
fixture_step "$pgbin/initdb" -D "$cluster/data" -A trust -U postgres >&2
fixture_step "$pgbin/pg_ctl" -D "$cluster/data" -o "-c listen_addresses='' -k $cluster -p 5432 -c fsync=off" \
    -l "$cluster/server.log" -w -t 45 start >&2
started=1
export PGHOST="$cluster" PGPORT=5432 PGUSER=postgres PGDATABASE=knowledge_fixture_only
"$pgbin/createdb" "$PGDATABASE" >&2
bash infra/db/public/apply.sh >&2
"$pgbin/psql" -X -q -v ON_ERROR_STOP=1 --single-transaction -f services/knowledge/migrations/001_repository.sql >&2
fixture_step "$pgbin/postgres" --version
printf '%s\n' "$cluster"
# EOF from the test releases this fixture, including on a test panic.
rc=0
IFS= read -r -t 900 _ || rc=$?
[[ "$rc" == 1 ]] || exit 1
