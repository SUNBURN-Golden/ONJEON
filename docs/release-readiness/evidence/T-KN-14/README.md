# T-KN-14 · D-08 preflight

`cargo test --locked -p onjeon-criteria` ran 56 tests including the four application tests, archived-source and raw-file checks. `python3 -I tools/task_test_coverage.py --task T-KN-14` verified the required adapter. [Run output](run.log) covers a closed gate, membership filtering, approval fields, editorial and default rejection, corrected versions and release integrity.

The [application contract](../../../../data/criteria/applications/README.md) describes the offline scope. There are no service approval records, verified approver identities, approved defaults or consumer-facing criteria evaluations. A successful structural preflight is insufficient to authorize service.
