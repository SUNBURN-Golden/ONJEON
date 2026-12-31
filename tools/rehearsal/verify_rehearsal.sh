#!/usr/bin/env bash
# Offline record validation only. Never provisions an environment or fetches artifacts.
set -euo pipefail
if (( $# != 4 )) || [[ $1 != --environment || $2 != rehearsal || $3 != --weeks || $4 != 4 ]]; then
    echo 'usage: bash tools/rehearsal/verify_rehearsal.sh --environment rehearsal --weeks 4' >&2
    exit 2
fi
exec python3 -I "$(dirname "$0")/preflight.py"
