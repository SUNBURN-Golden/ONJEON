#!/usr/bin/env bash
# Build and test the three generated clients: Rust, TypeScript and Dart.
#
#   bash packages/schemas/codegen/build_check.sh           # a missing TypeScript/Dart toolchain is reported as SKIPPED
#   ONJ_REQUIRE_TOOLCHAINS=1 bash .../build_check.sh       # CI: a missing toolchain is a failure
#
# TSC="node /path/to/tsc.js" (or /path/to/tsc) selects the TypeScript compiler (default: tsc on PATH, then `npx --no-install tsc`).
# A SKIPPED language was NOT built; the summary line says so and exits 3 unless nothing is required.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(git -C "$here" rev-parse --show-toplevel)"
require="${ONJ_REQUIRE_TOOLCHAINS:-0}"
failed=0; skipped=0

echo "== generated files are up to date"
python3 -I "$here/gen.py" --check || failed=1

echo "== Rust: cargo build --locked -p onjeon-contracts -p onjeon-api-types (default and --features skeleton)"
(cd "$repo" && cargo build --locked -p onjeon-contracts --quiet) && echo "Rust: built" || { echo "Rust: FAILED"; failed=1; }
(cd "$repo" && cargo build --locked -p onjeon-api-types --quiet \
  && cargo build --locked -p onjeon-api-types --features skeleton --quiet) \
  && echo "Rust API: built (default and skeleton feature)" || { echo "Rust API: FAILED"; failed=1; }

echo "== TypeScript: tsc + Node fixture decoding"
tsc_cmd=()
if [ -n "${TSC:-}" ]; then read -r -a tsc_cmd <<<"$TSC"
elif command -v tsc >/dev/null 2>&1; then tsc_cmd=(tsc)
elif command -v npx >/dev/null 2>&1 && (cd "$here" && npx --no-install tsc --version >/dev/null 2>&1); then tsc_cmd=(npx --no-install tsc)
fi
if [ "${#tsc_cmd[@]}" -eq 0 ]; then
  echo "TypeScript: SKIPPED (no tsc; set TSC='node /path/to/tsc.js')"; skipped=1
else
  ts_scratch="$(mktemp -d)"
  mkdir -p "$ts_scratch/ts" "$ts_scratch/ts-api"
  cp -R "$here/generated/ts/." "$ts_scratch/ts/"
  cp -R "$here/generated/ts-api/." "$ts_scratch/ts-api/"
  # Check both typed fixtures and expected type errors.
  if python3 -I "$here/ts_fixtures.py" "$ts_scratch/ts" \
      && "${tsc_cmd[@]}" -p "$ts_scratch/ts/tsconfig.json"; then
    echo "TypeScript: built, fixtures type-check ($("${tsc_cmd[@]}" --version))"
    if ! command -v node >/dev/null 2>&1; then
      echo "TypeScript runtime: SKIPPED (no node)"; skipped=1
    elif "${tsc_cmd[@]}" -p "$ts_scratch/ts/tsconfig.json" --noEmit false \
        --module Node16 --moduleResolution Node16 --outDir "$ts_scratch/ts-runtime" \
        && node "$here/tests/ts_roundtrip.cjs" "$ts_scratch/ts-runtime/index.js" "$here/tests/fixtures" "$here/../vocabulary.json"; then
      echo "TypeScript runtime: fixture decoding, vocabulary parity and rejection tests passed"
    else
      echo "TypeScript runtime: FAILED"; failed=1
    fi
  else echo "TypeScript: FAILED"; failed=1; fi
  if python3 -I "$here/ts_api_fixtures.py" "$ts_scratch/ts-api" \
      && "${tsc_cmd[@]}" -p "$ts_scratch/ts-api/tsconfig.json"; then
    echo "TypeScript API: built, fixtures type-check, skeleton not exported by index.ts"
    if ! command -v node >/dev/null 2>&1; then
      echo "TypeScript API runtime: SKIPPED (no node)"; skipped=1
    elif "${tsc_cmd[@]}" -p "$ts_scratch/ts-api/tsconfig.json" --noEmit false \
        --module Node16 --moduleResolution Node16 --outDir "$ts_scratch/api-runtime" \
        && node "$here/tests/ts_api_roundtrip.cjs" "$ts_scratch/api-runtime" "$here/tests/api_fixtures"; then
      echo "TypeScript API runtime: fixture decoding, rejection and skeleton export tests passed"
    else
      echo "TypeScript API runtime: FAILED"; failed=1
    fi
  else echo "TypeScript API: FAILED"; failed=1; fi
  rm -rf "$ts_scratch"
fi

echo "== Dart: dart analyze + fixture round trip"
if command -v dart >/dev/null 2>&1; then
  scratch="$(mktemp -d)"
  cp -R "$here/generated/dart/." "$scratch/"   # pub writes .dart_tool/pubspec.lock; keep them out of the repo
  mkdir -p "$scratch/bin" && cp "$here/tests/dart_roundtrip.dart" "$scratch/bin/roundtrip.dart"
  if (cd "$scratch" && dart pub get --offline >/dev/null 2>&1 \
      && dart analyze --fatal-infos --fatal-warnings . \
      && dart run bin/roundtrip.dart "$here/tests/fixtures" "$here/../vocabulary.json"); then
    echo "Dart: analyzed, round-tripped and checked vocabulary ($(dart --version 2>&1))"
  else echo "Dart: FAILED"; failed=1; fi
  rm -rf "$scratch"
  api_scratch="$(mktemp -d)"
  mkdir -p "$api_scratch/dart" "$api_scratch/dart-api"
  cp -R "$here/generated/dart/." "$api_scratch/dart/"
  cp -R "$here/generated/dart-api/." "$api_scratch/dart-api/"
  mkdir -p "$api_scratch/dart-api/bin" && cp "$here/tests/dart_api_roundtrip.dart" "$api_scratch/dart-api/bin/api_roundtrip.dart"
  # a file that uses the skeleton through the default entry point must NOT analyze
  printf "import 'package:onjeon_api/onjeon_api.dart';\nvoid main() { print(skeletonOperations); }\n" > "$api_scratch/dart-api/bin/leak.dart"
  if (cd "$api_scratch/dart-api" && dart pub get --offline >/dev/null 2>&1; \
      dart analyze --fatal-infos --fatal-warnings lib bin/api_roundtrip.dart && dart run bin/api_roundtrip.dart "$here/tests/api_fixtures") \
     && (cd "$api_scratch/dart-api" && ! dart analyze bin/leak.dart 2>&1 | tee "$api_scratch/leak.out" >/dev/null; grep -q skeletonOperations "$api_scratch/leak.out"); then
    echo "Dart API: analyzed, round-tripped, skeleton not exported by onjeon_api.dart"
  else echo "Dart API: FAILED"; failed=1; fi
  rm -rf "$api_scratch"
else
  echo "Dart: SKIPPED (dart SDK not installed)"; skipped=1
fi

if [ "$failed" -ne 0 ]; then echo "RESULT: FAILED"; exit 1; fi
if [ "$skipped" -ne 0 ]; then
  echo "RESULT: incomplete - at least one language was skipped (see above)"
  [ "$require" = "1" ] && exit 1
  exit 3
fi
echo "RESULT: all three languages build"
