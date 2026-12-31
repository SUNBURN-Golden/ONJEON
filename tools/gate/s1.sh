#!/usr/bin/env bash
# S1(b) checks only independently reviewed real evidence. No network or data collection.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
exec python3 -I "$root/tools/task_tests/T-OP-02/s1.py"
