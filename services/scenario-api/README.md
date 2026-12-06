# Scenario calculation adapter

`create_scenario` and `evaluate_coverage` accept the generated public and personal request types. Supply the selected coverage, the request trace ID and a release-pinned scenario context. The adapter prepares request facts, runs the twin runtime, and returns a generated `ScenarioResult`. HTTP routing, authentication, coverage selection and release metadata come from the caller.

For an event list, an explicit empty assumption or user confirmation means no events in the scope being evaluated. Supply server-verified facts only after confirming the entire scope for the coverage and event window. A bare empty list in the ordinary facts map means unknown. The precedence is assumptions, ordinary facts, user-confirmed facts, then server-verified facts, with later values taking priority.

An amount calculation issue sets the display status to `hold`. The adapter builds the explanation from `CalculationIssueCode::screen_ko()` when the vocabulary supplies a screen label.

Both entry points return a held `ScenarioResult` when a required date calculation exceeds the supported range. Its `result_code` is `ONJ-TW-U-011`, with an empty `blocked_by` and no `evaluation`. The public API uses this as its HTTP 200 body. The personal API places it in `results[].result`.

For invalid calculation input the adapter returns `ScenarioError::Http` with status 400 and code `ONJ-TW-V-013`. A required arithmetic overflow or rule defect returns status 500 and code `ONJ-TW-X-012`. Each error body carries the caller’s trace ID. Reversed dates use the origin of the failing operands to select the response. [Calculation error decision](../../docs/decisions/audit9-engine-error-policy.md)

Run the service tests from the repository root.

```sh
cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api
```
