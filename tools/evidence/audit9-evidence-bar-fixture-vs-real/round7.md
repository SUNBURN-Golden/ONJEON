# Audit 9 round 7 verification

The checker at `3c4109b990a0a429407d4f77876f2045b67570ae` and the revised
checker evaluated the same temporary registry, qualifying task ledger, manifest
and synthetic exports in memory. The manifest retained exit code 0 for every
acceptance execution throughout the replay.

| Evidence presented | Rows checked | Previous checker | Revised checker |
| --- | --- | --- | --- |
| Matching observations, confirmed `TermsEdition` and bound named test outputs | P04, P08 | Closed | Closed |
| P04 `label-kinds-complete` log replaced with a same-name passing log marked `historical_fixture` and `is_service_evidence=false` (plain stdout or JSON run binding), with digest updated in `P04.json` | P04 | Closed | Open |
| P04 C0 `realizes` link marked `origin: fixture` and `decision.by: fixture_assumption` while leaving the review audit unchanged | P04 | Closed | Open |
| P04 C0 `realizes` link, rehashed audit and run binding pointing to a syntactically valid `TermsEditionId` that does not resolve to a confirmed `TermsEdition` | P04 | Closed | Open |
| P08 passing mobile test output reporting `publication_state: fixture_only` while the release export and observation reports stay `released` | P08 | Closed | Open |

A native `rustc --test` binary with `label_kinds_complete` and an unrelated
passing case ran under `--show-output`. P04 closed when the test emitted the
matching `ONJEON_ACCEPTANCE` binding for the disclosure, review decisions,
assertions, `realizes` link and confirmed terms edition, and stayed open when
the same case emitted a binding marked `historical_fixture` and
`is_service_evidence: false`. The regressions also check missing `run_id`,
separate production review decisions for `realizes`, overloaded `realizes`
assertion IDs, `identity_unconfirmed` / incomplete / fixture `TermsEdition`
records, and missing / `candidate` / `fixture_only` `publication_state` across
P08 exports and test output. [Readiness regression suite](../../tests/test_release_readiness.py)

| Command or suite | Observed result |
| --- | --- |
| Focused readiness and purpose-table suites | 49 and 9 passed |
| `CARGO_NET_OFFLINE=true python3 -m unittest discover -s tools/tests -v` | 1,893 tests ran, 6 skipped, zero failures |
| Offline Cargo suites (`--all`, `order-tests`, `scenario-api`, `ontology-case-runner`) | 568 workspace (1 ignored), 2 order, 4 scenario API and 4 ontology runner tests passed |
| Daemon runner, CI checkers and Compose static suites | 84, 21 and 41 (1 skipped, `shellcheck` unavailable) passed |
| Design bundle checker (`spec_check.py`), `check_product_purpose.py`, `blueprint_status.py`, `vocab_check.py`, `registry_check.py` | 47/47 mechanical and 72/72 presence checks passed; all static checkers passed |
| `python3 -I tools/release_readiness/check.py --json` | Exit 1. All 20 product rows and all 64 features are open. |

P04, P06 and P08 still require actual public-disclosure review evidence. P07
and P10 still require approved real or redacted enrollment samples and the
corresponding observations. [ADR-0023](../../../docs/decisions/ADR-0023-제품-완료-증거의-출처.md)
