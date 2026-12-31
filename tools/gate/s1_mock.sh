#!/usr/bin/env bash
# S1(a) is always synthetic. The claimed output is published only after the screen test.
set -euo pipefail
cd "$(dirname "$0")/../.."
export FLUTTER_SUPPRESS_ANALYTICS=true CARGO_NET_OFFLINE=true
command -v flutter >/dev/null || { echo 'Flutter SDK required for the live screen test' >&2; exit 1; }
command -v pdftotext >/dev/null
cargo build --locked --offline -p onjeon-api -p onjeon-ai-review -p onjeon-twin-runtime
(cd apps/mobile && flutter pub get --offline)
python3 -I tools/gate/s1_mock.py
