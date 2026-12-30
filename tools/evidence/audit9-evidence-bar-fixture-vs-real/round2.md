# Audit 9 evidence substitutions, 2026-12-01

The same temporary evidence directory, successful executions and post-merge task ledger were passed to the checker at `751caeb` and the revised checker. All input records in this comparison are synthetic test records. The repository release registry was checked separately.

| Substitution | Rows | At `751caeb` | Revised checker |
|---|---|---|---|
| Complete, internally consistent temporary exports | P04, P06, P07, P08, P10 | Five closed | Five closed |
| Repeat one assertion across the ten kinds and use the registered historical r26 report as its basis | P04 | Closed | Open |
| Replace the service constraints report with the historical profile copied from `tasks.json`, including `is_service_evidence: false` | P06 | Closed | Open |
| Replace contract detail with a synthetic PDF result for another snapshot | P07 | Closed | Open |
| Replace the mobile boundary observation with a golden result for another release | P08 | Closed | Open |
| Replace the four-state API observation with a synthetic PDF result for another snapshot | P10 | Closed | Open |
| Replace the decision ID in a live-family audit and recompute the digest in the cited decision | P04, P06, P08 | Three closed | Three open |

The P06, P07, P08 and P10 swaps preserve the entire row trace. The regression suite also changes each report independently, including the sample or release ID alone, run ID alone, observed result, family labels, original clause, approval target and capture digest. It checks that the affected row stays open with usable task evidence and that consistent reports can close the row. [Executable regressions](../../tests/test_release_readiness.py)

## Verification

| Command from repository root | Result |
|---|---|
| `python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v` | 39 tests passed |
| `python3 -I -m unittest discover -s tools/tests -p test_purpose_table_decision_sync.py -v` | 9 tests passed, including ADR-0023 synchronization |
| `python3 -I tools/ci/check_product_purpose.py` and `python3 -I tools/blueprint_status.py` | Purpose table ownership checks passed and the index matched 45 ADR/DEC files |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 47/47 mechanical and 72/72 presence checks passed |
| `python3 -I tools/release_readiness/check.py --json` | Expected exit 1. Product rows open 20, closed 0. Features open 64, closed 0. Each of the five affected rows is open. |
| `python3 -I tools/release_readiness/progress.py` | Closed purpose rows 0/20 |

Full discovery with `python3 -m unittest discover -s tools/tests -v` ran 1,883 tests with zero failures and six skips. Five skips require archived originals or their extraction prerequisites. One covers an older botocore configuration.

The README's four offline Rust test commands passed with 567 workspace tests, 2 order tests, 4 scenario API tests and 4 ontology runner tests. Cargo ignored the fixture regeneration test. The runner verification suite passed all 84 tests. Compose static discovery ran 41 tests with the ShellCheck test skipped because the executable was unavailable.

T-OP-08 still needs reviewed actual-data exports before closing the affected rows. [Completion decision](../../../docs/decisions/ADR-0023-제품-완료-증거의-출처.md)
