# Audit 9 round 3 verification

The checker at `d592128335e7ee24b230f9abc5ab279fef59a19a` and the revised checker read the same temporary registry, qualifying task ledger, manifest and exported files. The following substitutions used synthetic data. The acceptance manifest retained exit code 0 throughout.

| Evidence presented | Rows checked | Previous checker | Revised checker |
| --- | --- | --- | --- |
| Consistent reviewed exports and a completed named pass | P04, P06, P07, P08, P10 | All five closed | All five closed |
| Each required log replaced with zero passed and one ignored, with the new digest in its trace | P04, P06, P07, P08, P10 | All five closed | All five open |
| `rel:case-r26` in the trace, calculation, release and mobile reports, with `release_kind: production` and `publication_state: fixture_only` | P08 | Closed | Open |
| Accepted C1 가입 제약 claim with only a summary clause, including the changed clause in the approval, basis export and rehashed audit | P04 | Closed | Open |
| Hold trace with the same run ID and zero engine calls, pointing to a different decision and raw disclosure | P06 | Closed | Open |

The regressions also check each P08 release condition independently, a hold that pairs one registered decision with another registered decision's source, and an eligible C1 enrollment restriction supported by a business-method clause. The runner tests cover skipped and similarly named cases, an incomplete Cargo suite, and Flutter start/completion events with different IDs. The Flutter reader was exercised with synthetic reporter events. [Readiness regression suite](../../tests/test_release_readiness.py)

A temporary Rust test binary exercised the P04 checker with native libtest output. With `label_kinds_complete` ignored and the unrelated test passing, libtest exited 0 and P04 stayed open. Running the same binary with `--include-ignored` executed both cases successfully. Registering that output and its digest closed P04 in the temporary registry.

| Command or suite | Observed result |
| --- | --- |
| `python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v` | 44 passed |
| `python3 -I -m unittest discover -s tools/tests -p test_purpose_table_decision_sync.py -v` | 9 passed |
| `python3 -m unittest discover -s tools/tests -v` | 1,888 run, 0 failures, 6 skipped. Five require archived source artifacts or extraction prerequisites. One exercises an older botocore configuration. |
| README offline Cargo test suites | 567 workspace, 2 order, 4 scenario API and 4 ontology runner tests passed. The workspace runner ignored one fixture regeneration test. |
| Daemon runner verification / Compose static discovery | 84 runner tests passed. Compose ran 41 tests with the ShellCheck test skipped because the executable was unavailable. |
| Design bundle `spec_check.py` | 47/47 mechanical checks and 72/72 presence checks passed |
| `python3 -I tools/release_readiness/check.py --json` | Exit 1. All 20 product rows and all 64 features open, including each affected row. |

The live registry still needs approved real or redacted enrollment evidence for P07 and P10, and actual public-disclosure review evidence for P04, P06 and P08. [ADR-0023](../../../docs/decisions/ADR-0023-제품-완료-증거의-출처.md)
