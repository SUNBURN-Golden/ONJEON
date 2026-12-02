#!/usr/bin/env bash
set -eu

ops_dir=$(cd -- "$(dirname -- "$0")" && pwd)
fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
export ONJEON_CRAWLER_BASE="$fixture/box fixture"
mkdir -p "$ONJEON_CRAWLER_BASE/state" "$fixture/bin"
touch "$ONJEON_CRAWLER_BASE/state/ENABLE_EXECUTE"
echo '{"network_enabled":true}' > "$ONJEON_CRAWLER_BASE/crawler.json"
export ONJEON_CRAWLER_ALLOW_NETWORK=1

# Observe the launch at the runner boundary without starting a collector or opening a socket.
cat > "$fixture/bin/onjeon-collect" <<'RUNNER'
#!/usr/bin/env bash
printf '%s\n' "$ONJEON_CRAWLER_ALLOW_NETWORK" "$@" >> "$ONJEON_CRAWLER_BASE/invocations"
RUNNER
chmod +x "$fixture/bin/onjeon-collect"
PATH="$fixture/bin:$PATH" bash "$ops_dir/launch_scheduled.sh"
printf '%s\n' 0 run --loop --dry-run --base-dir "$ONJEON_CRAWLER_BASE" \
    --config "$ONJEON_CRAWLER_BASE/crawler.json" > "$fixture/expected"
diff -u "$fixture/expected" "$ONJEON_CRAWLER_BASE/invocations"
