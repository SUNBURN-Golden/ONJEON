#!/usr/bin/env bash
# Compile only the collector and its normal dependencies. No service, DB or network.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
paths="$(cargo tree --offline --locked -p onjeon-collect --edges normal,build --prefix none)"
if grep -E '^onjeon-' <<<"$paths" | grep -Ev '^onjeon-(collect|contracts) ' >&2; then
    echo "unexpected service dependency in standalone data build" >&2
    exit 1
fi
cargo build --locked --offline -p onjeon-collect --lib --bin onjeon-collect
