#!/usr/bin/env bash
set -eu

# DEC-O17 permits manual collection only. Keep every scheduled invocation in dry-run.
base=${ONJEON_CRAWLER_BASE:-/workspace/onjeon-crawler}
export ONJEON_CRAWLER_ALLOW_NETWORK=0
exec onjeon-collect run --loop --dry-run --base-dir "$base" --config "$base/crawler.json"
