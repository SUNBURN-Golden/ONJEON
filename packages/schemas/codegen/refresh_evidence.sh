#!/usr/bin/env bash
# Capture and validate a complete replacement before publishing the evidence index.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."

codegen=packages/schemas/codegen
evidence="$codegen/evidence"
mode=${1:-}
if (( $# > 1 )) || [[ -n $mode && $mode != --check ]]; then
  echo 'usage: bash refresh_evidence.sh [--check]' >&2
  exit 2
fi
test_python=target/test-venv/bin/python
if ! "$test_python" -I -c '
import boto3
from botocore.session import get_session
from botocore.stub import Stubber

model = get_session().get_service_model("s3")
if "IfNoneMatch" not in model.operation_model("PutObject").input_shape.members:
    raise SystemExit("botocore lacks conditional S3 PutObject support")
'; then
  echo 'Set up target/test-venv with boto3 as shown in README.md before refreshing evidence.' >&2
  exit 1
fi

mkdir -p target
exec 9>target/audit8-evidence.lock
flock 9
stage=$(mktemp -d target/audit8-evidence.XXXXXX)
echo "Capturing schema evidence in $stage"

tree_hash() { bash "$codegen/tree_hash.sh"; }
capture() { bash "$codegen/capture_evidence.sh" "$@"; }
source_hash=$(tree_hash)
head=$(git rev-parse HEAD)
logs=(build_check.log cargo_test.log check_compat.log generic_checks.log rule02.log vocab_check.log)
unset CARGO_TARGET_DIR
export CARGO_NET_OFFLINE=true CARGO_TERM_COLOR=never RUST_TEST_THREADS=1
export ONJEON_ONTOLOGY_RUNNER="$PWD/target/audit8-ontology/debug/ontology-case-runner"

# Warm the default target so Cargo emits relative test paths and no compile paths in the logs.
cargo build --manifest-path docs/blueprint/proposals/온톨로지/검증/runner/Cargo.toml --locked --target-dir target/audit8-ontology
cargo clippy --locked --all-targets -- -D warnings
cargo test --all --locked --offline --no-run

capture env ONJ_REQUIRE_TOOLCHAINS=1 bash "$codegen/build_check.sh" >"$stage/build_check.log"
capture python3 tools/vocab_check.py >"$stage/vocab_check.log"
{
  capture git tag --list 'contracts-*'
  capture bash "$codegen/check_compat.sh" --selftest
  capture env ONJ_COMPAT_ALL_CLIENTS=1 bash "$codegen/check_compat.sh" --latest
  status=0
  capture env ONJ_REQUIRE_BASELINE=1 ONJ_COMPAT_ALL_CLIENTS=1 bash "$codegen/check_compat.sh" --latest || status=$?
} >"$stage/check_compat.log"
case "$status" in
  0|2) ;;
  *) exit "$status" ;;
esac
baseline_row=$(python3 -I "$codegen/compat_evidence.py" "$stage/check_compat.log")

# The Python suite reads these logs. Run that suite once the staged logs are complete.
capture env ONJ_COMPAT_ALL_CLIENTS=1 cargo test -p onjeon-contracts --locked --offline \
  -- --skip python_codegen_suite_passes >"$stage/cargo_test.log"
{
  cat "$stage/cargo_test.log"
  capture cargo test -p onjeon-contracts --locked --offline rule_02
} >"$stage/rule02.log"
{
  capture cargo fmt --all -- --check
  capture cargo clippy --locked --all-targets -- -D warnings
  capture env ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline \
    -- --skip python_codegen_suite_passes
  capture "$test_python" -m unittest discover -s tools/tests -v
  capture python3 tools/vocab_check.py
  capture python3 tools/validation_check.py
  capture python3 tools/validation_check.py --selftest
  capture python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
  capture python3 -I "$codegen/gen.py" --check
} >"$stage/generic_checks.log"

cp -R "$evidence/ct03" "$evidence/ct04" "$stage/"
logs_hash=$(cd "$stage" && sha256sum "${logs[@]}" | sha256sum | cut -d' ' -f1)
sed -E \
  -e "s/^(\| 수집 시작 시 HEAD \| \x60)[0-9a-f]{40}(\x60 \|)$/\1$head\2/" \
  -e "s/^(\| \x60packages\/schemas\x60 트리 sha256 .* \| \x60)[0-9a-f]{64}(\x60 \|)$/\1$source_hash\2/" \
  -e "s/^(\| 로그 묶음 sha256 \| \x60)[0-9a-f]{64}(\x60 \|)$/\1$logs_hash\2/" \
  -e "s~^\| 이전 계약 릴리스 호환 검사 \| .* \|$~$baseline_row~" \
  "$evidence/EVIDENCE.md" >"$stage/EVIDENCE.md"

ONJ_SCHEMA_EVIDENCE_DIR="$stage" ONJ_COMPAT_ALL_CLIENTS=1 "$test_python" -I -m unittest discover -s "$codegen/tests" -v
if [ "$(tree_hash)" != "$source_hash" ] || [ "$(git rev-parse HEAD)" != "$head" ]; then
  echo 'The schema tree or HEAD changed during capture. Run the refresh again.' >&2
  exit 1
fi

if [[ $mode == --check ]]; then
  status=0
  for log in "${logs[@]}"; do
    python3 -I "$codegen/evidence_diff.py" "$evidence/$log" "$stage/$log" || status=1
  done
  (( status == 0 )) || exit "$status"
  ONJ_SCHEMA_EVIDENCE_DIR="$evidence" "$test_python" -I -m unittest discover -s "$codegen/tests" -p test_evidence.py
  rm -rf -- "$stage"
  exit 0
fi

# Publish the index last. Its log digest detects an interruption during these moves.
for log in "${logs[@]}"; do
  mv "$stage/$log" "$evidence/$log"
done
mv "$stage/EVIDENCE.md" "$evidence/EVIDENCE.md"
rm -rf -- "$stage"
