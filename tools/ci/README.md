# tools/ci: zone, leak and skeleton checks (T-CT-06)

Static checkers and their rule file. Rules: `infra/ci/deps.json`. Skeleton flags: `packages/schemas/feature_flags.json`. Sources: 01_code_design section 2 (allowed dependencies, O15), 02_implementation_contract 7.1, Part 3 sections 52.3 and 58, invariants I10 and I11.

## Commands

```text
python3 -I tools/ci/check_deps.py              # zone dependencies, provider-SDK rule (manifests and imports)
python3 -I tools/ci/check_leak.py              # I10, I11, 52.3
python3 -I tools/ci/check_leak.py --selftest   # one planted violation per rule, each must fail for its own rule id
python3 -I tools/ci/check_release_copy.py    # I15 across web, mobile and display API sources and resources
python3 -I tools/ci/check_release_copy.py --selftest
bash tools/drills/rollback.sh               # offline I16 regression with synthetic releases
python3 -I tools/ci/check_skeleton.py          # flags off, no exposure in app code or config (static)
python3 -I tools/ci/check_skeleton.py --base-url http://HOST:PORT   # also probe inactive routes on a running server
python3 -I tools/ci/check_bootstrap.py --strict-paths  # bootstrap-clean-main (static task and repo checks)
python3 -I tools/ci/check_build_evidence.py    # real next/flutter builds and rehearsal-environment deploy are required
python3 -I tools/ci/check_build_evidence.py --selftest
python3 -I tools/ci/check_ci_contract.py       # PR trigger, additive-only vocabulary, Node/Dart contract builds, Compose and runner_verify suites
python3 -I tools/ci/check_ci_contract.py --selftest
python3 -I tools/ci/check_product_purpose.py   # 09 P01..P20 evidence owners and product-purpose test IDs
python3 -I tools/ci/check_history_denominator.py # past editions, two-path AI denominator survey, independent I17 basis, daily check rate
python3 -I tools/ci/check_history_denominator.py --selftest
python3 -I tools/ci/check_row_task_links.py   # 09 row evidence cites row tasks/tests; Q10, need verdicts, holdings states match the vocabulary
python3 -I tools/ci/check_row_task_links.py --selftest
python3 -I tools/ci/check_ux_test_result.py --contract  # T-UX-01 carries DEC-D-16 PREREG, confirmation round and thresholds into completion
python3 -I tools/ci/check_ux_test_result.py --result PATH # validate one confirmation-round result record
python3 -I tools/ci/check_ux_test_result.py --selftest
python3 -I tools/ci/check_pr_body_traceability.py --body-file FILE   # PR body names a tasks.json task ID, node ID (labelled or bare `auditN-...`), or 09 P row
python3 -I tools/ci/check_pr_body_traceability.py --selftest
python3 -I tools/blueprint_status.py          # §11 date/index matches every ADR/DEC path and content
python3 -I tools/blueprint_counts.py          # §11 engine test/doctest, real-clause, mutation and vocabulary counts
python3 -I tools/registry_check.py            # registry IDs, source references, canonical vocabulary and access evidence (read-only)
python3 -I -m unittest discover -s tools/tests -p test_product_purpose.py -v
python3 -I tools/ci/check_<name>.py --selftest # every checker has one
python3 -I -m unittest discover -s tools/ci/tests
```

Exit codes: 0 clean, 1 findings, 2 usage or unreadable input. Every finding has a rule id (`DEP-ZONE`, `LEAK-I11-LOG`, ...). A selftest case passes only when its planted violation yields the intended id, so a check cannot pass for the wrong reason.

## What each one proves, and does not

| Check | Proves | Does not prove |
|---|---|---|
| `check_deps` | Cargo, package.json, pubspec, pyproject and requirements manifests, and Rust/TS/Dart imports, stay inside the zone table; provider SDKs appear only under `services/ai-gateway`. Default deny: a `Cargo.toml`, `package.json` or `pubspec.yaml` in no zone fails (pyproject and requirements files are checked for provider SDKs only). The provider-SDK list is an explicit list, not exhaustive; extend `infra/ci/deps.json` when a new SDK appears | DB role grants, credential separation (personal has no R2 token), the `krw` arithmetic lint, "knowledge reads data stores only, not code". Python imports are checked for provider SDKs only. A dev-dependency exception (`dependency_exceptions`) lets that package import the target anywhere in the package, not only in test code |
| `check_leak` | Textual hits: ad/commission fields in sort/rank/recommend context; sensitivity labels in public serializers, analytics/crash code, agent modules, the AI gateway; log/print calls naming a label or private field; analytics event calls with literal fields outside the allowed list | Data flow. camelCase and PascalCase identifiers are matched through a snake_case form, but other renamings (aliases, abbreviations) are not. A sensitive value passed through an untyped variable is invisible. Multi-line log calls are matched on the first line only. The runtime leak tests of T-PS-04 are the other half |
| `check_release_copy` | I15 textual hits for review-claim phrases (`전문가 검수`, `검수 완료`) across `apps/web`, `apps/mobile`, `services/api/src` and `services/scenario-api/src` source and display resources, normalizing HTML entities, Unicode/whitespace escapes, NFKC and format characters; the selftest plants one violation per surface and escape form | Assembled or rendered copy, dynamic responses, release distribution text and translations produced at build time. It matches two phrase pairs only, not paraphrases or images. T-OP-07 owns the rendered/distributed surfaces |
| `check_skeleton` | Every skeleton flag defaults to false and names a gate; no config switches one on; app code does not reference a skeleton flag or route; with `--base-url`, inactive routes answer 404/501 | Without `--base-url` it says nothing about any server. No server or screen exists yet, so today this guards the file and the tree only |
| `check_bootstrap` | Checks task prerequisites, input availability and references in completion criteria (spec_check G1, G2, G31). A path found in a test command can come from the repo or a prerequisite, or the task can create it within its path permissions. The `시험 …` descriptions are skipped for command path checks. CI uses `--strict-paths` to fail on unavailable paths | Test execution and runtime writes. The real sample build is T-CT-07 |
| `check_build_evidence` | The task contract requires real `next build` and `flutter build` acceptance on the web/mobile features, and a rehearsal-environment task (T-OP-11) deploys those artifacts to a rehearsal environment before T-OP-07 runs. It also requires T-OP-07 to consume the deploy scripts and completion criteria to name the deployed environment | That any build or deploy ran. The execution logs belong to T-WB-01, T-MB-03 and T-OP-11; production deployment is still blocked by D-03/D-20 |
| `check_ci_contract` | `ci.yml` and `runner-verify.yml` trigger on pull requests; `ci.yml` runs the Compose tests and `vocab_check.py --additive-since` against the pull-request base (with an `origin/main` merge-base fallback for a new branch); the contract step sets `ONJ_REQUIRE_TOOLCHAINS=1`, installs TypeScript and the Dart SDK, verifies Node and Dart, and runs `build_check.sh`; `runner-verify.yml` runs the full runner_verify suite; no gate has `if:`, `continue-on-error:` or `needs:`; and `ci.yml` runs this checker. `--selftest` plants one violation per rule | That GitHub ran the workflows, that either language compiled on this machine, or that any suite passed. Build, compatibility and test logs are separate evidence. It does not inspect `sources.yml` or the release-readiness evidence |
| `check_history_denominator` | T-DT-04 enumerates on-sale, discontinued and revised editions; T-DT-07 requires two different-path investigation agents plus a comparison agent, per-path DiscoveryManifest, and rejects completeness/전수 from agreement or capture estimates; T-AP-04 requires an independent denominator basis (not a self-referential one) and the I17 lint; T-DT-05 and the `daily-ops` feature measure `일일 확인 달성률` with failures/not-attempted separated; 09 P01 links the tasks and evidence. Every finding is planner-only | That any survey ran, any data was collected, any rate was measured, or that P01/M3 is complete |
| `check_row_task_links` | Every task and registered test named in a 09 row's evidence is implemented in that row; P01's Q10 evidence carries T-TW-01; T-AP-09's need-flow test covers the canonical `need_verdict` codes and does not treat `unknown` as a verdict; "가입내역 상태 N 가지", `home_states_N`, the P10 evidence and the readiness judge all match the canonical `policy_holdings_status` states. Mutations cover each rule | That any cited test runs, screen exists or P row closes. It reads the plan, registry and vocabulary only |
| `check_product_purpose` | All nineteen product-purpose test IDs from 09 §6 and P06's profile rejection ID are in `required_test_ids` on every assigned task (§6 and P06/P16/P17), with `PURPOSE-OWNER` reporting the task and missing ID; P02/P03/P06/P08/P16–P20 include their required evidence owners (`PURPOSE-ROW-OWNER`); every P01..P20 implementation task exists in tasks.json. Missing, duplicate or malformed rows fail closed | That registered tests execute or any product-purpose row has completion evidence |
| `check_ux_test_result` | T-UX-01's completion criteria carry DEC-D-16 §2–§5 (frozen PREREG with owner confirmation, discovery round only, 12+ fresh non-expert participants on virtual contracts, per-task 80%/90%, the three-person repeated-misunderstanding failure, k/n reporting, and "recording numbers is not completion"); T-OP-08 and 09 P18/P19 require a passing `ux_confirmation` result; T-OP-06 cannot turn an unresolved note into completion evidence. With `--result`, the result record itself is checked against DEC-D-16. `--selftest` plants one violation per rule | That any study ran, that participants existed, or that P18/P19 are complete. The result file belongs to T-UX-01; this checker is a contract and record validator, not release evidence |
| `check_pr_body_traceability` | The PR body names a `tasks.json` task ID that exists, an out-of-list node ID (labelled, or a bare `auditN-...` slug as the orchestrator emits it), or an 09 P row (P01..P20). Reading the body rather than the template means a missing or edited template cannot leave a PR untraceable | That the task or P row is complete, that evidence exists, or that the PR implements what it names. It does not modify the PR template |

## Rule file notes

- `leak.i11.sensitive_labels` must contain every non-public code of the `sensitivity` axis in `packages/schemas/vocabulary.json`; a new code there fails `LEAK-VOCAB-DRIFT` until it is added.
- `leak.analytics.allowed_fields` is empty: there is no analytics event schema yet, so any literal field key in an event call fails. The task that defines the event schema fills it.
- `allow` entries (`leak.i10.allow`, `leak.i11.allow`) need `rule`, `path`, `reason`; an entry without a reason fails `LEAK-RULES`. Prefer an allow entry with a reason over loosening a pattern.
- `dependency_exceptions` allows the test-only dev dependencies for contract round trips, ontology golden cases, and scenario API release fixtures. Source imports must match the exception's `import_paths`. An unused exception is reported as a warning.
- `api` may depend on `onjeon-personal-client` and `personal` on `onjeon-docproc-personal`. Those crate names are placeholders for the personal-client and personal-deployment crates (01 section 2); rename them in `deps.json` when the crates exist.
- `inactive_response.statuses` ([404, 501]) in the flags file is a choice of this task, not a documented decision: the task that registers the routes may narrow it.

## Skeleton non-exposure test template

`templates/test_skeleton_unexposed.py.tmpl` is copied into the api/web/mobile task that registers routes or screens. It fails (never skips) when the server URL or the UI route list is not supplied. It is exercised against a local stub server in `tests/test_ci_checkers.py`, green and red, but no real app route exists yet.

## CI wiring

`design-specs` runs the bootstrap checker's self-tests, the task registry with
`--strict-paths`, the task path regressions, the history/denominator plan checker,
the row/task link checker and the consumer-comprehension contract checker. An
unavailable test command path or a plan that drops past editions, the two-path
survey, the independent I17 basis, the daily check rate, a row evidence link, a
need verdict, a canonical holdings state, or the DEC-D-16 confirmation-round
requirements fails the job.
[Audit 9 path evidence](../evidence/audit9-plan-task-path-defects/README.md) ·
[Audit 9 history/denominator evidence](../evidence/audit9-plan-history-and-denominator-gaps/README.md) ·
[Audit 9 row/task evidence](../evidence/audit9-09-row-task-mismatch/README.md) ·
[Audit 9 UX closure evidence](../evidence/audit9-t-ux-01-closure-without-pass/README.md).

`ci.yml` runs `tools/ci/check_ci_contract.py` in `rules-engine` right after the
workflow security gate, so a deleted, conditioned or softened contract/toolchain
step fails before the suites it wires. The checker reads the workflows only; the
gates themselves are executed by the steps it requires. [Audit 9 CI contract
evidence](../evidence/audit9-ci-contract-and-tool-gates/README.md).

`ci.yml` runs `python3 -I tools/registry_check.py` before dependency installation
and Rust builds. It reuses `vocab_check.lint_registry` and checks entity/source
ID uniqueness, `listed_in`, entity-bearing access purposes/source IDs and access
evidence consistency. Artifact filenames in probe/source purposes are preserved.
For the dated FISIS/Fine cross-check it also requires both list IDs for each
insurer, references to the corresponding list sources and matching successful
retrieval records. [Audit 7 evidence](../../docs/blueprint/audits/2026-11-19_registry_supervisory_crosscheck.md).
`tools/tests/test_registry_check.py` runs through Python discovery and executes
the declared CI command against disposable clean and regressed registries.
It also checks the corrected Hyundai note and rejects legacy excluded-row
status values. This is a local registry integrity gate, not proof of source
preservation, product enumeration or release readiness.
[Audit 6 evidence](../../docs/blueprint/audits/2026-11-16_registry_csv_ci_check.md).

`ci.yml` runs `tools/blueprint_counts.py` after the Rust tests. It compares the
generated §11 inventory with Cargo's registered tests for `onjeon-rules-engine`
(unit/integration tests and doctests separately), real-clause rule JSON files
(excluding case tables), `validation_check.mutations()` and canonical vocabulary
axes. Ignored tests count as registered; this check does not claim they passed.
After changing those sources, run `python3 -I tools/blueprint_counts.py --write`
and review the diff. Only the marked counts block changes; historical test and
R2 observations remain dated evidence. The existing Python discovery step runs
`test_blueprint_counts.py`, including stale numbers, source additions, malformed
listings, missing/duplicate/misplaced blocks, read-only checks and explicit writes.
[Audit 2 evidence](../../docs/blueprint/audits/2026-10-27_blueprint_11_counts.md).

R2 workflow credential scope is guarded by `tools/tests/test_workflow_secret_scope.py`,
discovered by the existing Python unit-test step. The endpoint, verifier credentials
and ledger credentials must appear only in the step-level `env` of the two archive
consumers in `sources.yml`. Mutations cover workflow/job scope, installer/action/other-job
exposure and missing, duplicate or incorrect bindings. This stdlib contract test expects
the current block-style step/env layout; it is not a general YAML parser. Existing
`test_workflow_pins.py` and `test_workflow_check.py` guard full action SHAs and `ci.yml`'s
read-only token permissions. [Audit 2 evidence](../../docs/blueprint/audits/2026-10-26_ci_secrets_step_scope.md).

`ci.yml` runs the token policy and action-pin checks immediately after checkout,
before installing dependencies or building Rust. The policy requires
`contents: read` at workflow scope and in any job-level permissions block, and
`persist-credentials: false` in every checkout's inputs across the CI, source,
PR traceability and runner verification workflows. `test_ci_workflow_security.py`
runs that shell block on local workflow copies with mutations to the permissions, checkout
inputs and every action reference.
[Audit 7 evidence](../../docs/blueprint/audits/2026-11-20_ci_permissions_and_pins.md).

`pr-traceability.yml` passes `github.event.pull_request.body` to
`check_pr_body_traceability.py` after running its self-test.

The §11 decision-index guard runs through `tools/tests/test_blueprint_status.py`
in the existing Python unit-test CI step. On every ADR/DEC addition, edit,
removal or rename, review the affected §11 status/gate rows, then run
`python3 -I tools/blueprint_status.py --write`. This stamps §11 with the current
UTC date and regenerates only its full file index and content digest. Status
rows still need review; index freshness does not approve gates or prove a
milestone or a product-purpose row complete. No record change means an older
snapshot date remains valid. [Audit 1 evidence](../../docs/blueprint/audits/2026-10-26_blueprint_s11_refresh.md).

The product-purpose guard runs through `tools/tests/test_product_purpose.py`, discovered by the existing `python3 -m unittest discover -s tools/tests -v` CI step. It checks the live bundle and exercises missing IDs, missing assigned owners and dangling row tasks using temporary inputs. A test ID registered elsewhere cannot replace a required owner. The live UX matrix also checks that the test descriptions exist and that 03's IDs and completion criteria match tasks.json. `spec_check.py` G12/G12c now also require every 09 §6 ID to be registered and to match the static list; this companion adds the per-task ownership checks and needs no workflow change. [Audit 3 evidence](../../docs/blueprint/audits/2026-10-29_tasks_purpose_test_ids.md) · [Audit 9 evidence](../evidence/audit9-spec-check-blind-spots/README.md).

Audit 6 adds P06's `profile-historical-vs-service` on T-KN-04 and P17's `no-composite-score` on T-AP-09 to the ownership guard. Removing either task from its purpose row also fails even if its ID remains registered. The existing first-view and non-hidden-condition registrations remain covered. [Audit 6 evidence](../../docs/blueprint/audits/2026-11-17_purpose_table_test_id_mapping.md).

`ci.yml` runs `python3 -I tools/check_tracked_secrets.py` before dependency
installation. The gate checks the entire index for paths under root `var/`,
`raw/`, and `derived/`, plus `*.sqlite3`, `.env*`, `*.pem`, `*.key`,
`credentials*`, paths inside `.aws/`, `*.tfstate`, and `.venv` components.
The index gate includes files staged with `git add -f`.
`infra/compose/.env.example` is the tracked template exception. The root
`.gitignore` excludes `/var/`, `/raw/`, and `/derived/` at the repository root
and `*.sqlite3`, `.env*`, and `.venv/` at any depth. This covers SQLite files in
`packages/schemas/` without changing its checksummed ignore file. The subtree
rules also cover credentials, Terraform state, and virtual environments.
`tools/tests/test_gitignore.py` tests ordinary staging with the root and
subtree rules independently. [Audit 7 evidence](../evidence/audit7-gitignore-secrets/README.md).

Local verification and environment limits: [Audit 1 product-purpose evidence](evidence/audit1-product-purpose.md).

`ci.yml` runs the I10 paid-input and I15 release-copy source checks and their
planted violations, the offline I16 rollback drill, and `tools/ci/tests`. The
phrase lint scans web routes and resources, mobile application resources and
display API source. T-OP-07 captures assembled text, rendered surfaces and
release distribution copy. T-OP-08 checks the
[invariant test table](../../docs/blueprint/INVARIANT_TESTS.md) against task
registrations and the evidence manifest. The remaining standalone checkers
retain their separate local commands above.
