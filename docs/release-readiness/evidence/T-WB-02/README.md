# T-WB-02 · offline console exercise

The test-only Rust adapter projects the verified S1 release and the independent held assertion into all 14 generated console GET response types. The approval and red-team columns describe proposal agreement and counterexample checks. Coordinates belong only to clause-level evidence. The segment row has no invented rectangle. Scope counts refer to the fixed test snapshot. Empty changes, impact, gap, acquisition, deletion and audit lists mean the test bundle includes no such records. The simulated threshold applies only to this exercise.

Run from the repository root with the standard Cargo environment.

```sh
python3 -I tools/task_tests/T-WB-02/check_projection.py
python3 -I tools/task_test_coverage.py --task T-WB-02
(cd apps/web && npm ci && npm test -- console)
```

The first command runs the Rust tests and compares the generated response set to the bundled fixture. On intentional S1 changes, inspect `target/console-fixture.json` before refreshing `apps/web/app/console/fixture.json`. The task registry lists no mandatory test IDs for T-WB-02. The native test results in [run.log](run.log) supply the execution evidence.

The browser test runs an optimized Next build on loopback. In a local exercise only, the server may set `ONJEON_CONSOLE_FIXTURE_ROLE` to `reader`, `operator` or `policy_owner` and `ONJEON_CONSOLE_FIXTURE_FACTORS=2`. Run `npm run start` after building. The default response to `/console` is 404. The browser cannot set the role or proof. The policy drill resets on reload and makes no network writes. Offline Rust tests verify authorization, generated request shape, request rejection before mutation and a process-local audit record.

These switches simulate a completed second factor for synthetic data only. There is no identity provider, credential issuance, real second-factor verification, live operational feed, persistent policy update or message delivery. The HTTP API keeps every console route disabled. Production access and authenticated operational evidence remain open.
