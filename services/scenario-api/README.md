# Scenario calculation adapter

`create_scenario` and `evaluate_coverage` accept the generated public and personal request types. Supply the selected coverage, the request trace ID and a release-pinned scenario context. The adapter prepares request facts, runs the twin runtime, and returns a generated `ScenarioResult`. HTTP routing, authentication, coverage selection and release metadata come from the caller.

For a `class_money_list` input in the linked rule, an explicit empty assumption or user confirmation means no events in the scope being evaluated. Supply server-verified facts only after confirming the entire scope for the coverage and event window. A bare empty list in the ordinary facts map means unknown for this input type. An empty array supplied for a scalar input fails type validation. The precedence is assumptions, ordinary facts, user-confirmed facts, then server-verified facts, with later values taking priority.

An amount calculation issue sets the display status to `hold`. The adapter builds the explanation from `CalculationIssueCode::screen_ko()` when the vocabulary supplies a screen label.

Both entry points return a held `ScenarioResult` when a required date calculation exceeds the supported range. Its `result_code` is `ONJ-TW-U-011`, with an empty `blocked_by` and no `evaluation`. The public API uses this as its HTTP 200 body. The personal API places it in `results[].result`.

For invalid calculation input the adapter returns `ScenarioError::Http` with status 400 and code `ONJ-TW-V-013`. A required arithmetic overflow or rule defect returns status 500 and code `ONJ-TW-X-012`. Each error body carries the caller’s trace ID. Reversed dates use the origin of the failing operands to select the response. [Calculation error decision](../../docs/decisions/audit9-engine-error-policy.md)

The same source check applies to diagnosis codes and dates consumed by an ontology or time-stage judgement, including facts declared only in the rule’s outside-input declaration. A malformed request value returns 400. A malformed server-verified value returns 500. A missing or null diagnosis code leaves the judgement unknown. When a code is present, the adapter checks its format even if the as-of date is missing.

A time window requires its anchor and event dates. Omitting a required request date returns 400. With valid dates, a window ending beyond 2199 retains its unknown time-stage judgement. Reading that judgement raises the same date-range error as a DSL date calculation, so a required window gives a held result and a decisive boolean sibling can still determine eligibility. A pinned rule with an invalid duration (for example, zero days) returns the internal 500 response.

Run the service tests from the repository root.

```sh
cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api
```
