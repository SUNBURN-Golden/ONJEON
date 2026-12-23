#!/usr/bin/env bash
# Frame a line-oriented command's combined stdout and stderr without editing it.
set -u
if [ "$#" -eq 0 ]; then
  echo "usage: bash capture_evidence.sh command [args ...]" >&2
  exit 2
fi

printf '$'
printf ' %q' "$@"
printf '\n'
status=0
"$@" 2>&1 || status=$?
printf 'exit code: %s\n' "$status"
exit "$status"
