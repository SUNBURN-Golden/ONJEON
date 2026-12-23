# Audit 9 round 4 verification

The checker at `bcbb03e` and the revised checker evaluated the same synthetic
registry, task ledger, manifest and exports in memory. The manifest recorded
exit code 0 for every acceptance test throughout the replay.

| Evidence presented | Rows checked | Previous checker | Revised checker |
| --- | --- | --- | --- |
| Matching observations and named test output, with the reviewed terms-edition link | P04, P06, P07, P08, P10 | Closed | Closed |
| The named case passed in a fixture run with a different run ID. The trace recorded the replacement log's digest. | P06, P07, P08, P10 | Closed | Open |
| C0 terms clauses matched the approved source and claim. The basis and rehashed review records omitted the `realizes` link. | P04 | Closed | Open |

The regressions also vary the inputs while holding the run ID fixed and check
that a run binding printed by another test cannot satisfy the named case.
The P04 tests cover a different segment, a held or superseded link, and an
audit entry with a different predicate, invalid terms edition or fixture origin.
A native Rust libtest probe printed different markers from two passing cases
under `--show-output`. The checker associated each marker with its own case.
In separate native probes, P06 and P07 each closed with a matching run ID and
stayed open with a passing fixture-run log. The Flutter regressions used
synthetic machine reporter events. The Flutter CLI and Docker were unavailable.
[Readiness regression suite](../../tests/test_release_readiness.py)

| Command or suite | Observed result |
| --- | --- |
| Readiness and purpose-table Python suites | 48 and 9 passed |
| `python3 -m unittest discover -s tools/tests -v` | 1,892 tests run, 6 skipped, no failures |
| README offline Cargo suites | 567 workspace, 2 order, 4 scenario API and 4 ontology runner tests passed. One workspace regeneration test was ignored. |
| Daemon runner, Compose static and CI checker Python suites | 84, 41 and 21 tests run. Compose skipped one test because ShellCheck was unavailable. No failures. |
| Design bundle checker | 47/47 mechanical and 72/72 presence checks passed |
| `python3 -I tools/release_readiness/check.py --json` | Exit 1. All 20 product rows and all 64 features are open. |

P04, P06 and P08 still require actual public-disclosure review evidence. P07
and P10 still require approved real or redacted enrollment samples and the
corresponding observations. [ADR-0023](../../../docs/decisions/ADR-0023-제품-완료-증거의-출처.md)
