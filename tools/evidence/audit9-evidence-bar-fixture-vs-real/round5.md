# Audit 9 round 5 verification

The reported traceback points to the `audit9-i7-store-vs-reject` worktree. At
the start of this round, the published digest matched the schema tree in
`audit9-evidence-bar-fixture-vs-real`. The Rust launcher embedded its build
checkout through `CARGO_MANIFEST_DIR`, so a reused binary could read evidence
from that checkout.

The replay started the original binary in an alternate package directory
containing a one-case Python suite. It loaded the build checkout's suite and
reported `test_tree_hash_matches_current_schema_tree` against the edited
schema tree and the old index. From the same alternate package directory,
the revised binary discovered the one-case suite and printed its expected
marker. The regression exercises the same path lookup during `cargo test`.
The tree-hash check still rejected a copy of the pre-change index against the
edited schema tree.
[Rust regression](../../../packages/schemas/src/tests.rs)

| Suite | Observed result |
| --- | --- |
| Schema evidence refresh | Six logs regenerated. Rust, TypeScript and Dart builds passed. All 158 Python codegen tests passed, including the synthetic previous-tag compatibility checks. The checkout had no earlier `contracts-*` tag for an actual release comparison. [Schema evidence index](../../../packages/schemas/codegen/evidence/EVIDENCE.md) |
| `cargo test --all --locked --offline` with `ONJ_COMPAT_ALL_CLIENTS=1` | 568 Rust tests passed, 1 ignored. Both the nested Python codegen suite and the alternate-directory regression passed against the published evidence. |
| Python tool suite | 1,892 tests ran, 6 skipped, zero failures |
| Focused readiness and purpose-table suites | 48 and 9 passed |
| Separate Cargo suites | 2 order, 4 scenario API and 4 ontology runner tests passed |
| Daemon runner, CI checkers and Compose static smoke | 84, 21 and 41 passed. Compose live smoke was skipped because Docker Compose was unavailable. |
| Design bundle checker | 47/47 mechanical and 72/72 presence checks passed |

The live readiness check exited 1 with 20 open product rows and 64 open
features. P04, P06 and P08 require evidence from review of actual public
disclosures. P07 and P10 require approved real or redacted enrollment samples
and the linked observations. [ADR-0023](../../../docs/decisions/ADR-0023-제품-완료-증거의-출처.md)
