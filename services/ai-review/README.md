# onjeon-ai-review

T-KN-05 and T-KN-06 implement P3 and the test path of P4. The release boundary is B3/B10 in 02_구현계약 §8.

`Worker::extract` takes a typed source and a family label. Only the gateway can call a provider. Structured output is bound to a confirmed terms segment, physical page, rectangle and exact quote. The worker checks field shape, original numeric token and denomination, dates and anchors, unresolved dependencies, and evidence identity. The supported subset covers fixed won amounts, day or calendar-month waiting periods with an explicit anchor and inclusion rule, and a segment-to-edition relation. Other forms require separate extraction logic. Ambiguous source boundaries, unresolved definitions or footnotes and known non-fixed amounts are refused.

`Pending::store` passes the pending C-20 record to the append-only knowledge repository, which checks its source path and observed-asset allowlist. Keep this snapshot and the subsequent review result distinct. The worker has no file or network tools for source instructions. Persistence belongs to the orchestrator. There is no production provider, publication path or database update in this crate.

`Worker::review` independently re-extracts the field with another family, rechecks code constraints and asks the red team for counterexamples and source conflicts. A missing independent family leaves the original pending. Disagreements, counterexamples and conflicts produce a hold. Malformed responses and gateway failures yield no decision. The local policy uses two scripted families and marks reuse of the approver family for red team as degraded. The audit binds successful gateway call records, input and proposal digests, reviewed assertion and decision. It contains no source text or raw model IDs. `Reviewed::verify()` checks in-memory links and hashes. A digest by itself cannot authenticate a provider.

## S1 test use

```rust
use onjeon_ai_review::fixture_only::{mock_review, review_realization};
let reviewed = mock_review(false).unwrap();
assert!(reviewed.verify());
let amount = reviewed.assertion.value.as_ref().unwrap().normalized.as_ref().unwrap().as_i64();
assert_eq!(amount, Some(5_000_000));
let relation = review_realization(&reviewed).unwrap();
assert!(relation.verify());
assert_eq!(mock_review(true).unwrap().decision.outcome, "hold");
```

The synthetic records use the evidence-chain example's join keys. Callers must reject test decisions at service release. Production review remains disabled pending D-02. The O03 dictionary and mappings need a separately registered data-policy review. No label is promoted by a model's response. See [the candidate dictionary](../../data/label-dictionary/README.md).

```sh
cargo test --locked --offline -p onjeon-ai-review extraction
cargo test --locked --offline -p onjeon-ai-review review
python3 services/ai-review/tests/source_instructions.py
```

The last command pipes a generated synthetic PDF through host `pdftotext` to check instruction handling. It does not qualify a docproc production image. Synthetic runs provide no evidence of provider independence, real cross-document accuracy, official KCD mappings or spend.
