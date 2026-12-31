#!/usr/bin/env bash
# Run the commands in generic_checks.log with the same output order for capture and replay.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."

codegen=packages/schemas/codegen
test_python=target/test-venv/bin/python
if ! "$test_python" -I -c '
import platform
from pathlib import Path

from botocore.session import get_session

expected = Path("tools/ci/evidence-python-version.txt").read_text(encoding="utf-8").strip()
if platform.python_version() != expected:
    raise SystemExit(f"evidence capture requires Python {expected}")
model = get_session().get_service_model("s3")
if "IfNoneMatch" not in model.operation_model("PutObject").input_shape.members:
    raise SystemExit("botocore lacks conditional S3 PutObject support")
'; then
  echo 'Set up target/test-venv with boto3 as shown in README.md before capturing evidence.' >&2
  exit 1
fi

exec 8>target/schema-generic-checks.lock
flock 8
unset CARGO_TARGET_DIR
unset ONJEON_ARCHIVE_RAW ONJEON_ARCHIVE_DERIVED
# Keep profile descriptions and test binary suffixes reproducible across local and CI runs.
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_INCREMENTAL=0
export CARGO_NET_OFFLINE=true CARGO_TERM_COLOR=never RUST_TEST_THREADS=1
export ONJEON_ONTOLOGY_RUNNER="$PWD/target/audit8-ontology/debug/ontology-case-runner"

# Warm the default target so Cargo emits relative test paths and no compile paths in the log.
cargo build --manifest-path docs/blueprint/proposals/온톨로지/검증/runner/Cargo.toml --locked --target-dir target/audit8-ontology >&2
cargo clippy --locked --all-targets -- -D warnings >&2
cargo test --all --locked --offline --no-run >&2

capture() { bash "$codegen/capture_evidence.sh" "$@"; }
capture cargo fmt --all -- --check
capture cargo clippy --locked --all-targets -- -D warnings
# This Rust test launches the Python suite that replays this script.
capture env ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline \
  -- --skip python_codegen_suite_passes
capture "$test_python" -m unittest discover -s tools/tests -v
capture python3 tools/vocab_check.py
capture python3 tools/validation_check.py
capture python3 tools/validation_check.py --selftest
capture python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
capture python3 -I "$codegen/gen.py" --check
