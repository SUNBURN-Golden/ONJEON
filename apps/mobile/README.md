# ONJEON consumer app (T-MB-01, T-MB-02)

In the labelled S1 example, 홈 reads a coverage and 만약에 submits the two scenario facts. Both screens put conditions first. Tap a confirmed amount to read its clause, page, coordinates and provenance from the same release. Leaving the example hides those results.

## Try the connected example

Run the S1 API on a loopback port. From this directory, set `ONJEON_API_URL` to that origin and run

```sh
flutter pub get
flutter test --no-pub test/live_coverage_test.dart --reporter expanded
```

Look for `screen-evidence-chain PASS`. The headless Flutter test uses the generated HTTP client and skips when the URL is absent. For PNGs of the coverage, clause and scenario, set `ONJEON_CAPTURE_DIR` to a writable folder and `ONJEON_TEST_FONT` to a local TTF with Korean glyphs. These captures use a 390 × 844 logical viewport. The shared test also has a device entry point in `integration_test/coverage_test.dart`, which requires a configured platform runner. Set the device's loopback origin via `--dart-define=ONJEON_API_URL=…`.

To use the example in an app build with a platform runner, set `--dart-define=ONJEON_API_URL=…` and `--dart-define=ONJEON_COVERAGE_ID=cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/art7`. Choose 예시로 둘러보기. An unconfigured build keeps the disconnected notices. The example has no policy upload or personal inputs.

## What is here

| Part | Where | Source |
|---|---|---|
| Four tabs 홈 / 만약에 / 내 설계 / 내 정보, common 증거 보기 route | `lib/app/` (`routes.dart`, `router.dart`, `shell.dart`) | Part 3 section 44.1 |
| Three entry points 예시로 둘러보기 / 처음부터 준비하기 / 가입내역 PDF 올리기 | `lib/screens/entry_points.dart`, first-run `/entry`, top of 홈 until one is chosen | Part 3 section 43.4 |
| Example mode: banner `화면 예시 · 실제 견적 아님` plus `synthetic=true` on every screen while on | `SyntheticFrame` (MaterialApp builder, every route) in `lib/app/shell.dart`, `AppSession.synthetic` | design spec C1, section 9 |
| Seven state frames (loading, empty, partial, undecidable, stale, error, changed) and `ScreenStateFrame` | `lib/states/` | Part 3 section 44.2, design spec section 9 |
| Coverage, scenario, evidence | `lib/features/coverage_detail/`, `lib/features/evidence/` | T-MB-02, S1 |
| Design tokens | `packages/design-tokens/tokens.json` to `lib/design/tokens.g.dart` | design spec section 3 |
| Amount-arithmetic lint | `tool/krw_lint.dart` (`dart run tool/krw_lint.dart`) | design spec section 11, Part 3 section 44.5 |

Tab state survives tab switches (`StatefulShellRoute`). `/entry` is the first-run location; every tab and `/evidence/:ref` also open by deep link with no choice made, so reading coverage and source text never needs a PDF, family history, consent or a consultation (R01).

## Rules the tests enforce

- The generated `onjeon_api` client is the sole transport. `test/no_http_outside_client_test.dart` checks app imports and dependencies.
- `test/coverage_detail_test.dart` covers the seven read states, missing evidence, mismatched releases, changed facts and unsupported amounts. The screens format server amounts in won. If a source cannot be joined to its archived raw document, the app withholds the fact.
- **Generated holdings labels.** The empty frame and the 내 정보 tab use `PolicyHoldingsStatus.screenKo` from `onjeon_contracts`. Widget tests cover all five vocabulary labels.
- **Skeleton surfaces are not exposed.** Paths, flag ids and features come from `packages/schemas/feature_flags.json`; no registered route, tab or source string matches them, and deep links to them land on the not-found screen (`test/skeleton_unexposed_test.dart`). The same file runs the CI probe `probe_ui_routes` from `tools/ci/check_skeleton.py` on the real route table.
- **No amount arithmetic in screen code.** `tool/krw_lint.dart` rejects `+ - * / ~/ %`, compound assignment, `++`/`--`, negation, `.abs() .round() .floor() .ceil() .truncate() .clamp() .remainder() .toDouble()` and `fold`/`reduce`/`sum` on any identifier containing `krw`, and on one level of local aliases. It is textual and reads across line breaks. It does not see through parentheses around an operand. It does not follow an amount that is renamed to a name without `krw`; the generated types keep the suffix so that review can rely on it. `test/krw_lint_test.dart` plants 25 violations and 11 allowed uses and scans all of `lib/`.
- **Tokens do not drift.** `python3 -I packages/design-tokens/gen_dart.py --check` and `test/design_tokens_test.dart`.
- **Accessibility regressions on the shell.** `test/accessibility_test.dart` checks rendered contrast, heading and reading order, tab activation through the semantics tree, and entry, banner and tab controls at 200% text on a 360 px viewport. `test/states_test.dart` exercises the seven state frames at the same scale. Release-screen and assistive-technology evidence is tracked in [ADR-0021](../../docs/decisions/ADR-0021-첫-출시-최소-접근성.md).

## Run

```text
(cd apps/mobile && flutter pub get && flutter analyze && flutter test && dart run tool/krw_lint.dart)
python3 -I packages/design-tokens/gen_dart.py --check
python3 -I -m unittest discover -s packages/design-tokens/tests
python3 -I tools/ci/check_deps.py && python3 -I tools/ci/check_leak.py && python3 -I tools/ci/check_skeleton.py
```

`flutter test` needs `python3` on the path for the skeleton probe test; a missing interpreter fails the test, it does not skip. Logs of the last run are in `evidence/`.

## Known limits and open items

- **Not wired in CI.** `.github/workflows/` is outside this task. `flutter analyze`, `flutter test` and the token check must be added to `ci.yml` by whoever owns it.
- **No platform folders** (`android/`, `ios/`, `web/`). Bundle ids, signing and the app store identity are a separate decision, so `flutter create` has not been run.
- **Font family is undecided** (design spec section 13); none is named and the platform UI font is used.
- **Token values are the spec's measurements** (position +-2dp, colour +-6) and become final in P0. The reference-image overlay check (design spec section 12.1) is not done: it needs the final tokens and real screens.
- **The seven frames exist; the all-screens x seven-states capture catalog does not.** It belongs with the real screens (WP40). Today `test/states_test.dart` renders each frame, its wording and its rule (2-second slow-load sentence, no total on partial, no large figure on undecidable, last result kept on error, cause shown on changed).
- **Screen-state names are an app-side axis,** not part of `vocabulary.json` (that file is outside this task). If the contract later defines them, generate them instead of keeping `ScreenState` and `ChangeCause`.
- **Entry point 3 only navigates to 내 정보.** The PDF import is T-MB-04; the holdings status stays "not uploaded yet" and nothing claims otherwise.
- This is a layout and wiring check by widget tests. It is not a usability result and says nothing about product accuracy.

## Synthetic coverage, comparisons and needs

The local gate now traverses the comparison and 내 설계 tabs as well. It exercises four explicit situations and checks the matching decision, including “추가 가입 없음”. The budget slider never substitutes for missing premium data. The isolated PlanChanges widget accepts the generated private PlanDiff type. It has no authenticated device backend in this build. The public test listener rejects private routes.

Run `flutter test --no-pub compare` for the comparison viewport and `flutter test --no-pub test/my_design` for loss visibility and late-response handling. The headless binding and local asset bundle leave Android packaging, the full platform screen catalog and device accessibility verification open.
