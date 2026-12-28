# Audit 9 — T-OP-08 evidence provenance records

Audit 9 finding: the release-readiness judge checked that evidence logs exist,
not where they came from. T-OP-08's own author writes
`docs/release-readiness/**`, and 09 had no row-to-evidence-ID column, so a
fixture, copied test log or self-authored audit file could count as completion
evidence.

This change makes the judge validate an evidence record for every referenced
artifact and acceptance log:

- evidence IDs keyed in `readiness.json.evidence_records`;
- `kind` from a closed vocabulary; acceptance logs must be `acceptance_log`;
- a canonical, non-test `release_id`;
- `raw_asset_sha256` present in the Git-pinned R2 listing
  `docs/blueprint/validation/source_checks/archive_listing_raw.json`;
- a registered `producing_task` linked to an item that references the evidence;
- `environment` of `release`/`production` (reject `test`);
- `origin: "pipeline"` (reject `fixture`).

09 now has a `증거 ID` column for P01–P20. Each row's referenced evidence must
use that row's `E-P<nn>-` namespace (or the shared `E-SHARED-` prefix), and each
declared ID must have a referenced record. See [the checker contract](../../../release_readiness/README.md#evidence-provenance-records)
and [the decision](../../../docs/decisions/audit9-t-op-08-evidence-provenance.md).

## Scope of this evidence

This is a development-tool and plan-contract verification. It does not create or
review product disclosure, review, enrollment-sample or screen evidence. The
live registry stays empty: the judge still reports every product row and feature
open. All positive regression data is synthetic and lives in temporary
directories.

P07/P10 private enrollment originals do not have hashes in the public R2 list.
The decision records that their evidence registration format needs a separate
pinned private-source rule before those rows can close. This change does not
pretend otherwise.

## Verification

Run from the repository root.

| Command | Observed result | Log |
| --- | --- | --- |
| `python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v` | 58 tests passed | [readiness-tests.log](readiness-tests.log) |
| `python3 -I -m unittest discover -s tools/tests -p test_purpose_progress.py -v` | 10 tests passed | [progress-tests.log](progress-tests.log) |
| `python3 -m unittest discover -s tools/tests` | 1,950 tests, 6 skipped, 0 failed | [full-tools-tests.log](full-tools-tests.log) |
| `python3 -I tools/release_readiness/check.py --json` | Exit 1: rows open=20/closed=0, features open=64/closed=0 (expected incomplete) | [readiness-json.log](readiness-json.log) |
| `python3 -I tools/release_readiness/progress.py` | Exit 0: closed purpose rows 0/20 | [progress.log](progress.log) |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 47/47 mechanical, 72/72 presence checks passed | [spec-check.log](spec-check.log) |
| `python3 -I tools/ci/check_product_purpose.py` | Exit 0 | [product-purpose.log](product-purpose.log) |
| `python3 -I tools/decision_status.py` | Decision index and tables synchronized | [decision-status.log](decision-status.log) |
| `python3 -I tools/blueprint_status.py` | Exit 0, 45 ADR/DEC files | [blueprint-status.log](blueprint-status.log) |

The new regressions cover: a missing provenance record; `environment=test`;
`origin=fixture`; `rel:case-r26` and malformed release IDs; an off-listing raw
hash; an unlinked producer; a path under another task's directory; a row using
another row's evidence ID; a missing declared ID; an acceptance log with the
wrong kind; and malformed records, duplicate paths, unknown kinds/tasks and a
missing 09 evidence-ID column (input errors).
