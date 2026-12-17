# Release readiness evidence scaffold

`check.py` implements the evidence-coverage portion of T-OP-08. It reads the
implementation task column for all P01–P20 in 09 and every item in
`tasks.json.feature_registry`. The manifest cannot reduce either denominator.
Both existing task commands check both sets; omitting `--purpose` selects the
canonical 09 document relative to the script, independent of the working directory.

```sh
python3 -I tools/release_readiness/check.py --registry docs/blueprint/proposals/설계검토_결과/tasks.json --evidence docs/release-readiness/evidence/
python3 -I tools/release_readiness/check.py --purpose docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md --registry docs/blueprint/proposals/설계검토_결과/tasks.json --evidence docs/release-readiness/evidence/ --json
python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v
```

Text output identifies each item and its incomplete reasons and prints
`purpose-rows-all-closed` and `release-readiness-rejects-incomplete` counts.
`--json` reports the same results in `rows`, `features`, `rows_counts` and
`features_counts`. Exit codes: **0** all evidence coverage checks pass,
**1** incomplete, **2** invalid/unreadable contract or manifest. A missing
evidence directory or missing manifest reports every item open (exit 1).
Missing or malformed `tasks_state.json` produces an input error (exit 2).
Use `--tasks-state PATH` to read a different ledger. Tests run in the existing CI
`tools/tests` discovery step; CI does not require the unfinished product to pass
the live readiness gate.

## Product purpose progress

Run `python3 -I tools/release_readiness/progress.py`. CI appends the Markdown
report to its job summary in the advisory Product purpose progress step.
Open rows return exit 0. Input errors return exit 2 with a diagnostic, and CI
continues to the test steps.

The report derives linked tasks for P01–P20 from 09 and uses all
`tasks.json` task IDs for the overall denominator, including developer tools.
**Merged tasks** counts recorded merge SHAs from the same task ledger the
checker uses. This includes historical merges awaiting state or evidence review.
Both tools can run from a shallow checkout.

- **Tasks with evidence files** counts linked tasks that have at least one
  nonempty regular file under `evidence/<task-id>/`. This is visible before
  T-OP-08 reviews and references the artifacts in the shared manifest.
- **Row evidence files present** counts present, valid completion artifacts
  out of the row's registered evidence references in `readiness.json`.
  `0/0` means the row has no registered references.
- **Closed** uses the same evidence checks as the judge. Every linked task needs
  a qualifying ledger record, and the row needs release artifacts and successful
  acceptance execution logs. P04, P06, P07, P08 and P10 also need the row
  provenance below. T-OP-08 determines release readiness.

## Task evidence ownership

Every task declares its own evidence path in `tasks.json` permissions, outputs
and conflict locks. Product tasks write their artifacts and acceptance logs to
`docs/release-readiness/evidence/<task-id>/`. T-OP-08 writes its audit reports and
acceptance logs to `docs/release-readiness/evidence/T-OP-08/`. Its aggregate
release-readiness grant lets it review the evidence and maintain the shared
`docs/release-readiness/evidence/readiness.json`. The `증거 ID` column in 09
fixes the evidence ID namespace for each purpose row; that column belongs to the
plan owner, so T-OP-08 cannot add a row-to-evidence mapping of its own.
References in the manifest
are relative to the evidence directory, e.g.
`T-DT-04/denominator-report.md` and `T-DT-04/acceptance.log`. Evidence may be
referenced by multiple purpose rows/features without copying it.

For axis 5, T-OP-08 consults the paths in `axis5_record_sources`, including
`tools/evidence/<task-id>/` for T-OP-00 and T-OP-09. The auditor cites existing
reports and records missing reports and unverified items. The audit can queue
with either or both daemon tasks unmerged.
Path grants do not waive data, privacy, publication or release decision gates.
Python CI discovery runs `test_evidence_paths.py` against every registered task
using the daemon's R-01 scope predicate.

## Version 1 task ledger

The integration maintainer updates [docs/blueprint/progress/tasks_state.json](../../docs/blueprint/progress/tasks_state.json)
after verifying the task's merge on the integration branch and reviewing its
observed state and evidence reference. `tasks.json` supplies task IDs and
acceptance requirements. This example shows the ledger format with synthetic values.

```json
{
  "version": 1,
  "tasks": {
    "T-DT-04": {
      "state": "done",
      "merge_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "evidence_path": "T-DT-04/denominator-report.md"
    }
  }
}
```

Key each entry by a registered task ID. The three fields are required and accept
`null` for facts still unverified. A linked task qualifies when its observed
state is `merged`, `audit_queued` or `done`, its `merge_sha` is a full lowercase
Git SHA, and `evidence_path` resolves to a nonempty regular file inside the
evidence directory. The state set matches `daemon_rules.post_merge_states`.
An absent task entry, a nonqualifying state (including `merged_invalid_approval`),
an absent SHA or unusable evidence leaves affected rows and features open.
Duplicate keys, unknown task IDs and malformed records are input errors.

The initial ledger preserves 20 Git-verified merge SHAs from the advisory report.
Their approved states and evidence references are `null` pending review.
[Migration and verification](../../docs/blueprint/audits/2026-11-24_task_state_ledger.md).

## Version 1 evidence manifest

The evidence directory contains `readiness.json` for reviewed row and feature
completion evidence. An empty manifest is shown below. Existing version 1
manifests may still contain `task_states`. The reader validates that legacy field
for compatibility and uses the ledger as the sole source of task state.
`evidence_records` is optional only while nothing is registered; every artifact
or execution log referenced by a row or feature must have one.

```json
{"version": 1, "evidence_records": {}, "rows": {}, "features": {}}
```

`rows` is keyed by P01–P20; `features` is keyed by the feature registry IDs.
Missing entries stay open. An individual item record has this shape (illustration
only; these files and outcomes are not supplied by the scaffold):

```json
{
  "environment": "release",
  "evidence": ["T-DT-04/denominator-report.md", "T-WB-01/screens.png"],
  "acceptance_tests": [
    {"name": "history-editions-enumerated", "log": "T-DT-04/acceptance.log", "exit_code": 0},
    {"name": "denominator-two-path-survey", "log": "T-DT-07/discovery.log", "exit_code": 0},
    {"name": "denominator-agreement-not-completeness", "log": "T-DT-07/discovery.log", "exit_code": 0},
    {"name": "coverage-denominator-basis-independent", "log": "T-AP-04/coverage.log", "exit_code": 0},
    {"name": "daily-check-achievement-rate", "log": "T-DT-05/schedule.log", "exit_code": 0},
    {"name": "Q10", "log": "T-PS-02/history-e2e.log", "exit_code": 0}
  ]
}
```

An item needs nonempty completion artifacts, nonempty acceptance execution logs,
and integer exit code 0 for every registered execution. Every path in `evidence`
and every `acceptance_tests[].log` must also resolve to exactly one
`evidence_records` entry described below. For features, every name in the
contract's `acceptance_tests` must have a matching execution entry. Each purpose
row requires a named acceptance execution. P01 and P18 require all executions
listed under [Partial scope](#partial-scope). Five other rows require specific
executions and input provenance. P18/P19 require a passing DEC-D-16
`ux_confirmation` result (see below). Duplicate test names, fixture/test
environments, missing or empty files, directories, absolute
paths, `..` and symlinks escaping the evidence directory fail closed. Artifact
paths are relative to that directory. JSON keys must be unique; unknown IDs and
record fields are errors. Logs are read as artifacts and never executed.

### Evidence provenance records

`evidence_records` maps a stable evidence ID to the provenance of one artifact.
IDs are unique, match `E-<alnum>(-<alnum>)*`, and a record's `path` must be
unique. A row's evidence IDs come from the `증거 ID` column in 09: every ID
referenced by that row must equal or start with `E-P<nn>-` (or the shared
`E-SHARED-` prefix when several rows review the same artifact). Every declared
row ID must have at least one referenced record. Feature evidence uses
`E-F-<feature-id>-` or `E-SHARED-`.

```json
{
  "E-P01-01": {
    "path": "T-DT-04/denominator-report.md",
    "kind": "coverage_report",
    "release_id": "rel:20261201-1",
    "raw_asset_sha256": "<64 lowercase hex>",
    "producing_task": "T-DT-04",
    "environment": "release",
    "origin": "pipeline"
  }
}
```

The checker fails the affected item when any of the following is not true:

- `kind` is one of `raw_asset`, `disclosure_record`, `release_record`,
  `coverage_report`, `review_audit`, `screen_capture`, `acceptance_log` or
  `sample_approval`; an acceptance execution's log record must be
  `acceptance_log`.
- `release_id` matches `rel:<yyyymmdd>-<n>` and is not a test/fixture/synthetic,
  golden, case or mock release.
- `raw_asset_sha256` is a lowercase SHA-256 present in the Git-pinned R2 listing
  `docs/blueprint/validation/source_checks/archive_listing_raw.json`
  (`objects/sha256/<aa>/<bb>/<sha>` maps to the same digest).
- `producing_task` is a registered task linked to at least one item that
  references the record. When the path begins with a task directory, that
  directory must equal `producing_task`. T-OP-08 cannot close a row with its own
  audit files.
- `environment` is `release` or `production`; `test` is rejected.
- `origin` is `pipeline`; `fixture` is rejected.

Malformed record shapes, unknown kinds, unknown task IDs, duplicate paths and
invalid IDs are input errors (exit 2). A record that is well formed but fails a
provenance rule leaves the referencing items open. These checks let T-OP-08
reject a fixture or self-authored file even though a nonempty log exists. They
do not replace the human review of the artifact's meaning, which stays with
T-OP-08 and the owner decisions in ADR-0023.

### Row provenance

For each row below, register a reviewed JSON trace as `origin` and include its
path in the row's `evidence`. The trace identifies the `row`, input `kind`,
passing test's `acceptance_log` and `acceptance_log_sha256`. Its `artifacts`
object maps the roles in the table to registered JSON exports. Register
decision exports, audits, clause basis records and screen captures in the same
evidence list. Older incomplete registrations stay open.

All five rows identify the observation run with a nonempty `run_id`. Use that
ID on the row's execution results and in the named test's output. A report can
cover multiple roles if it contains each role's observed fields. An export
marked `is_service_evidence: false`, `fixture_only: true` or with a test
environment, fixture origin or historical profile leaves the row open. All
SHA-256 values are lowercase hex digests of the referenced file's exact bytes.

| Row | Acceptance test | Input kind | Required artifact roles |
| --- | --- | --- | --- |
| P04 | `label-kinds-complete` | `public_disclosure` | `disclosure`, `d02`, `label_dictionary` |
| P06 | `profile-historical-vs-service` | `public_disclosure` | `disclosure`, `d02`, `service_constraints`, `fixture_rejection`, `hold_trace` |
| P07 | `partial-hold-independent-contract-kept` | `real_enrollment_pdf` or `redacted_enrollment_pdf` | `sample_approval`, `confirmed_snapshot`, `contract_detail`, `partial_hold` |
| P08 | `integration_test what_if_boundary_days` | `released_product_twin` | `disclosure`, `d02`, `release`, `boundary_calculation`, `mobile_boundary` |
| P10 | `integration_test home_states_5` | same kinds as P07 | `sample_approval`, `confirmed_snapshot`, `calculation`, `holdings_states_api`, `holdings_states_screens` |

For these five rows, `acceptance_log` points to the runner output from the
registered execution. The checker reads the same bytes whose digest it verifies.

- P04, P06 and P07 use Cargo's plain libtest output. The named case must have
  one `ok` result in a completed, successful test binary. Rust function names
  can use underscores for the registered hyphens and can have a module prefix.
  Pass `--show-output` after Cargo's `--` so libtest retains the passing case's
  captured stdout under its fully qualified name.
- P08 and P10 use the JSON event stream from `flutter test --machine` on the
  integration suite. Keep reporter stdout in the log. The suite path must
  contain the `integration_test` directory. Use the case name in the table
  with or without the `integration_test ` prefix. Its start and visible,
  successful, unskipped completion must share a test ID, and the run must
  finish successfully.

For all five rows, the named test emits exactly one line starting with
`ONJEON_ACCEPTANCE ` followed by a JSON object with `run_id`, `kind` and the
fields below. Emit the values observed by the test as it runs. For Flutter,
use `print` inside the test so the reporter attributes the message to its test
ID between start and completion.

| Row | Additional run binding fields |
| --- | --- |
| P04 | `disclosure_ids`, `review_decision_ids`, `assertion_ids` (the counted label assertions), `realizes_assertion_ids` and `terms_edition_ids` (empty lists when no C0 claims exist) |
| P06 | `profile: "service_conformance"`, `review_decision_ids` and `disclosure_ids` from the constraints report, plus `review_decision_id` and `disclosure_id` from the hold path |
| P07 and P10 | `sample_id` and `snapshot_id` from the approved enrollment run |
| P08 | `release_id` and `publication_state: "released"` of the production twin used in the boundary calculation and display |

#### UX confirmation round (P18 and P19)

P18 and P19 additionally require a passing DEC-D-16 confirmation round. Their
manifest records add `ux_confirmation: {"path": ..., "sha256": ...}` where the
path is relative to the evidence directory and the digest is the exact bytes of
the result file. Recording PREREG, freezing the thresholds, or running only the
8-12 person discovery round does not satisfy this field; a missing or failing
record leaves both rows open.

The result file is validated by `tools/ci/ux_result.py` (also exposed as
`python3 -I tools/ci/check_ux_test_result.py --result PATH`). It must contain:

- `schema: "onjeon.ux-confirmation.v1"` and a `prereg` object whose relative
  `path`/`sha256` match a frozen PREREG committed before the first session.
  PREREG must record the owner's confirmation or override, the DEC-D-16
  per-task thresholds (U1/U2/U3/U5 80%, U4/U6/U7 90%), a 12-person minimum and
  the three-person repeated-misunderstanding failure.
- `round` with `kind: "confirmation"`, `round_1_included: false`, at least 12
  fresh participants, `participants_non_experts: true`, `virtual_contract_only:
  true` and no personal, health or family data.
- `tasks` for exactly U1–U7 with per-task `k`, `n` (equal to the confirmation
  sample) and `same_misunderstanding_max`. Every task must meet its own
  threshold; no task may have three or more participants repeat the same
  misunderstanding. U7 records `kind: "explanation_vs_source"` for 09 P18.
- `reporting` with k/n reporting and small-sample limits stated, and
  `claims_before_confirmation: false`; `failed_tasks_retested: true`.

This is a record-format and threshold gate, not proof that a study ran or that
the product is understood. It does not replace the human review of the study.

#### Public disclosure and review

For P04, P06 and P08 the `disclosure` export has `kind: "public_disclosure"`
and a list of preserved `disclosure_ids` in `raw:sha256:<64 hex>` form.
The `d02` export records `gate: "D-02"` and `fulfilled: true`.

The trace maps each `review_decisions` ID (`rd:<ULID>`) to a production
decision export. The checker compares the following fields across records.

| Decision export | Audit export named by `audit_log` |
| --- | --- |
| `id` equals the registered decision ID | `review_decision_id` equals that ID |
| `disclosure_id` belongs to the preserved sources | Same `disclosure_id` |
| `environment: "production"` and `outcome` | Same `outcome` and `provider_kind: "live"` |
| `provider_family_labels` | Same set of at least two distinct family labels |
| `audit_log_sha256` | Digest of this audit file |

P04 and P08 require accepted decisions. P06 also accepts hold or rejected
decisions with corresponding audit outcomes.

**P04.** The dictionary export has `approved: true` and a `label_kinds` list
including all ten T-KN-08 kinds. The trace's `label_kinds` object maps every
dictionary kind to a distinct `assertion_id`, `origin: "pipeline"`,
`review_status: "accepted"`, `decision.by: "review_decision"`, the approving
`review_decision_id`, `clause_ref` and registered `basis` path. In each decision,
`approved_assertion_ids` enumerates the IDs keyed in its audit's
`approved_assertions`. For each counted ID, the audit supplies the approved
`label_kind`, `clause_ref`, `origin: "pipeline"` and `criticality`. The public
disclosure basis export maps the clause in `clauses` to the reviewed original's
raw ID. The embedded source hash prefix must match. A C0 clause must belong
to a terms, rider terms or annex segment linked to a confirmed `TermsEdition`
under K1, K14 and K16. In the basis export's `realizes` map, key the link by
the clause's `SegmentRef` and record `assertion_id`, `origin: "pipeline"`,
`review_status: "accepted"`, `decision.by: "review_decision"` (with any `ref`
matching `review_decision_id`), `review_decision_id`, `terms_edition_id`
(`ted:<ULID>`) and `current: true`. The named production decision must review
the same disclosure. Its `approved_assertions` entry for the link ID records
`predicate: "realizes"`, the exact segment as `subject`, `terms_edition_id` as
`object`, `origin: "pipeline"` and `edition_status: "confirmed"`. The basis
export's `terms_editions` map must resolve `terms_edition_id` to a non-fixture
`TermsEdition` record with matching `id`, `edition_status: "confirmed"`,
`accepted_realizes` containing the link's `assertion_id`, and no missing parts
or unreviewed mismatches. A `realizes` assertion ID cannot also be counted as a
label kind. For `가입 제약` (enrollment restrictions) at C1 or C2, a
`business_method` clause is also eligible. A summary can serve only as a
cross-check for an enrollment restriction. Several assertions may cite the same
clause. [Implementation contract §6a](../../docs/blueprint/proposals/설계검토_결과/02_구현계약.md#6a-근거-정책-주장-종류별-허용-근거-f12-대응)

**P06.** The trace records `profile: "service_conformance"`,
`fixture_rejected: true` and integer `hold_engine_calls: 0`. Each of the three
observations specifies that profile, `is_service_evidence: true`, the public
disclosure kind and the matching run ID. The constraints report lists the
reviewed `review_decision_ids`, their `disclosure_ids`, and integer
`violations: 0`. The loader report records `fixture_rejected: true` for its
negative probe. The hold trace records integer `hold_engine_calls: 0` and the
`review_decision_id` and `disclosure_id` observed on that path. The decision's
audit must name that exact source. An export can also supply singleton
`review_decision_ids` and `disclosure_ids` for this pair. A combined report
covering several decisions identifies the individual hold with the singular
fields and lists the corresponding audited sources in its plural fields.

**P08.** The trace's `release_id` matches the production release export's `id`
and the shared `ReleaseId` schema (`rel:<yyyymmdd>-<n>`). The export has
`release_kind: "production"`, `publication_state: "released"` and the same
`review_decision_ids` as the trace. The trace, both boundary reports and the
mobile test's run binding all record the same release, run, twin kind and
`publication_state: "released"`. The calculation's `boundary_results` maps
`reduction` and `exemption` to references identifying the normalized
boundary-day results. The mobile export supplies the independently observed
`displayed_results` and a capture for each result. The two result maps must
agree.

#### Approved enrollment samples and screens

For P07 and P10 the approval and snapshot exports both identify the trace's
opaque `sample_id` and real or redacted PDF `kind`. The approval records
`gate: "D-17"` and `approved_for_use: true`. The snapshot has a nonempty
`id` and `user_confirmed: true`. The rows can reuse these exports. Each
execution result in either row records the same sample ID, kind, snapshot ID
(`snapshot_id`) and the row's run ID. Keep the source PDF in the approved
private environment. Use opaque references for sensitive field values.

- **P07** compares the snapshot's `confirmed_fields` with the contract detail's
  `displayed_fields`. Both maps identify the edition, coverages and amounts
  under `edition`, `coverages` and `amounts`. Register a `contract_detail`
  capture. The partial-hold export records `dependent_status` as `partial`
  or `held` and `independent_kept: true`.
- **P10** binds the confirmed state's result to the calculation's `result_ref`.
  Report every canonical `policy_holdings_status` observation
  (`confirmed`, `pending_confirmation`, `none_declared`, `unknown`, `skipped`)
  as `states` in the API export and `displayed_states` in the screen export.
  In this normalized projection, `confirmed` carries
  `{"result_ref": "<observed result>"}`, `none_declared` carries
  `{"basis": "user_declaration"}`, and `pending_confirmation`, `unknown` and
  `skipped` each carry `{"holdings_amount": null}`; none of the three may be
  used as a calculation result. Register a capture for each state.

A screen export's `captures` maps each required observation key to
`{"path": "<registered capture>", "sha256": "<digest>"}`. T-OP-08 verifies
the exports against their source systems, reviews the original clauses and
sample approvals, and checks the recorded observations against the redacted
captures. The checker validates the exported identities, outcomes and bytes.
[ADR-0023](../../docs/decisions/ADR-0023-제품-완료-증거의-출처.md)

## Partial scope

Apply the scope column of [09 §6](../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#6-최종-관문과의-연결)
only to the requirement named by the decision. Every linked task and the
row's release evidence remain mandatory. Both the judge and progress report
check the following requirements independently of the scope text.

- **P01**. ADR-0018 excludes mutual aid (공제) from the survey denominator.
  The in-scope insurers and postal insurance still require a `coverage_report`
  in `evidence` and all six acceptance names in the P01 example above.
  `Q10` denotes the end-to-end selection of a historical edition by enrollment
  date. Review the report for counts, gaps, independent surveys, rendered
  coverage and daily check results.
- **P18**. BLUEPRINT §1 A7 defers automatic proposal comparison. Anonymous
  access to source clauses and factual conditions still requires a
  `screen_capture` in `evidence`, the passing `ux_confirmation` result and
  these acceptance names from the entry-points feature, T-MB-02 and T-UX-01.
  - `flutter integration_test entry_points`
  - `누출 시험: 전환 전 서버 요청 본문에 건강 필드 없음`
  - `condition-labels-factual`
  - `ux-prereg-frozen`
  - `ux-confirmation-round-passed`
  - `ux-u7-explanation-vs-source`

For these names the checker verifies log registration, provenance and exit
codes. T-OP-08 reviews the contents of the logs, reports and captures.

## Exclusions and limits

No current row or feature has an approved **whole-item** exclusion. Version 1
rejects every exclusion request (`excluded` other than false or a nonempty
`scope_decision`), including requests embedded in the feature registry. Its
`excluded` count is therefore zero. ADR-0018's narrower denominator, D-18's
publication gate, and P18's deferred automatic comparison do not remove their
rows. Supporting future whole-item exclusions requires a reviewed canonical
scope change and a checker update that verifies that authority; a manifest
cannot grant it.

The checker verifies state strings, SHA format, coverage metadata, local
artifact presence and the provenance record described above. The integration
maintainer verifies the merge SHA against Git and the approval record. T-OP-08
reviews evidence freshness, actual-data coverage and screen semantics. Positive
tests use synthetic temporary files to verify checker mechanics. Keep regression
logs under `tools/evidence/` and use reviewed actual-data, actual-screen and
release artifacts for completion evidence.
