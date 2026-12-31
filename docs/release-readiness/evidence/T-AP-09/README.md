# Public need assessment · S1

The loopback POST accepts an `accident` concern, the generated holdings status and optional boolean `covered` and `can_self_fund` assumptions. A confirmed status plus explicit coverage can support `keep`. Self-funding can support `no_add`. A known gap and an explicit inability to self-fund can support `review_add`. Missing decisive facts produce `hold` with one question. Held or invalid evidence withholds the conclusion and suppresses questions that cannot resolve a source problem.

A public caller's holdings status is hypothetical. It cannot prove an actual contract. Reasons point to the frozen accepted assertion and clause, exact request assumption keys or an explicit unknown. The public server accepts no personal information, ad fees, scores, ranks, amounts, defaults or approval records. There is no private contract resolution, persistent assumption history, approved criteria evaluation, criteria correction impact or consumer screen in this exercise. Those tasks remain open. D-08 stays closed.

```sh
cargo test --locked -p onjeon-api need
cargo build --locked -p onjeon-api --bin onjeon-api
python3 -I tools/task_tests/T-AP-09/public_smoke.py
python3 -I tools/task_test_coverage.py --task T-AP-09
```

See [run.log](run.log) for the Rust and loopback results on the synthetic S1 release.

The five required-ID adapters exercise public loopback responses, changed assumption keys, unsupported claims and corrections, generated private reason shapes, role-specific evidence substitutions, paid-field independence, and score/rank rejection in both schemas. The correction check verifies affected version IDs in the criteria store. Private ledger resolution, saved-result impact notifications and participant testing require separate evidence.
