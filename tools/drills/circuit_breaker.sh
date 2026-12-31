#!/usr/bin/env bash
# No deployment, thresholds or data arguments are accepted.
set -euo pipefail
(( $# == 0 )) || exit 2
cd "$(dirname "$0")/../.."
for case in circuit_breaker manifest_swap; do
    result=$(cargo test --quiet --offline --locked -p onjeon-api --lib "ops::tests::$case" -- --exact --format pretty --color never)
    [[ $(grep -Fxc "test ops::tests::$case ... ok" <<<"$result") == 1 ]]
    grep -Fq 'test result: ok. 1 passed; 0 failed; 0 ignored;' <<<"$result"
    printf 'PASS offline API ops::tests::%s\n' "$case"
done
