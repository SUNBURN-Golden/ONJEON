# Audit 9 — T-UX-01 closure without a passing confirmation round

Audit 9 finding: T-UX-01 required the acceptance thresholds to be recorded in
PREREG, not met. DEC-D-16's 12-or-more fresh-participant confirmation round was
not carried into the task contract, so merging T-UX-01 could close 09 P18/P19
whatever the study results were. T-OP-06's "unresolved items are written as
unresolved" pattern showed the same record-only closure.

This change makes "recorded" and "passed" different states:

- `T-UX-01` completion criteria and tests carry DEC-D-16 §2–§5: a frozen,
  owner-confirmed PREREG before the first session; round 1 (8–12) for problem
  discovery only; a separate confirmation round of at least 12 fresh
  non-expert participants using virtual contracts only; per-task thresholds
  U1/U2/U3/U5 ≥80% and U4/U6/U7 ≥90%; no task with three or more participants
  repeating the same misunderstanding; k/n reporting; retesting failed tasks
  with new participants; and an explicit rule that recording the numbers,
  writing only PREREG, or running only round 1 does not close the task or P18/P19.
- `tools/ci/ux_result.py` validates the confirmation-round result record against
  those rules. `tools/ci/check_ux_test_result.py` exposes `--contract`,
  `--result PATH` and `--selftest`.
- `tools/release_readiness/check.py` requires a passing `ux_confirmation` record
  for P18 and P19. A missing record, hash mismatch, failing task, too-small
  sample, included round-1 data, or false owner confirmation leaves both rows
  open. `T-OP-08`'s closure criteria and `purpose-rows-all-closed` test description
  state the same rule.
- `T-OP-06` now states that an unresolved security-check item is not completion
  evidence for another purpose row.

## Scope of this evidence

This is a development-tool and plan-contract verification. It does not run a
user study, recruit participants, create PREREG, or create P18/P19 completion
evidence. T-UX-01 remains incomplete, and the live readiness registry remains
empty: the judge still reports all 20 rows and all 64 features open. All positive
test data is synthetic and lives in temporary directories, and this directory is
not release evidence.

The study result record is self-authored by the task that runs the study. The
validator enforces the frozen PREREG hash, owner-confirmation marker, sample and
per-task numbers; it cannot prove that human participants existed. Human review
of the study remains with T-OP-08 and the owner.

## Verification

Run from the repository root. Observed results:

| Command | Result | Log |
| --- | --- | --- |
| `python3 -I tools/ci/check_ux_test_result.py --contract` | exit 0 | [ux-contract.log](ux-contract.log) |
| `python3 -I tools/ci/check_ux_test_result.py --selftest` | 8 violations caught for their intended rule, 1 clean case | [ux-selftest.log](ux-selftest.log) |
| `python3 -I -m unittest discover -s tools/tests -p test_audit9_ux_test_closure.py -v` | 13 tests passed | [targeted-tests.log](targeted-tests.log) |
| `python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v` | 59 tests passed | [targeted-tests.log](targeted-tests.log) |
| `python3 -m unittest discover -s tools/tests` | 1,964 tests, 6 skipped, 0 failed | [full-tools-tests.log](full-tools-tests.log) |
| `cargo test --all --locked --offline` | exit 0 | [cargo-test.log](cargo-test.log) |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 47/47 mechanical, 72/72 presence | [spec-check.log](spec-check.log) |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | exit 0 | [bootstrap.log](bootstrap.log) |
| `python3 -I tools/ci/check_product_purpose.py` | exit 0 | [product-purpose.log](product-purpose.log) |
| `python3 -I tools/ci/check_history_denominator.py --selftest` / normal | exit 0 / exit 0 | [history-selftest.log](history-selftest.log), [history.log](history.log) |
| `python3 -I tools/ci/check_build_evidence.py --selftest` / normal | exit 0 / exit 0 | [build-selftest.log](build-selftest.log), [build.log](build.log) |
| `python3 -I tools/decision_status.py` | synchronized | [decision-status.log](decision-status.log) |
| `python3 -I tools/blueprint_status.py` | 45 ADR/DEC files | [blueprint-status.log](blueprint-status.log) |
| `python3 -I tools/release_readiness/check.py --json` | exit 1; 20 rows open, 64 features open (expected) | [readiness-json.log](readiness-json.log) |
| `python3 -I tools/release_readiness/progress.py` | exit 0; 0/20 purpose rows closed | [progress.log](progress.log) |

The new regressions cover: a missing result record; a tampered hash; U7 and the
other tasks below their own 80%/90% numbers; three participants repeating the
same misunderstanding; an 11-person confirmation sample; round-1 data included
in the confirmation round; a false owner-confirmation flag; a PREREG frozen
after the first session; a non-confirmation round; personal/health/family data
use; a missing U7 explanation-versus-source task; reporting that claims
understanding before confirmation; and failed tasks not retested.
