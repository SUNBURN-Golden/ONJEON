"""Keep the Compose, registry, and contract gates active on the code CI workflow."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runner_verify_workflow import ROOT, block, workflow_lines  # noqa: E402


class CodeCIWorkflow(unittest.TestCase):
    def setUp(self):
        self.lines = workflow_lines(".github/workflows/ci.yml")
        self.jobs = block(self.lines, "jobs:")

    def step(self, job_name, step_name):
        job = block(self.jobs, f"  {job_name}:")
        step = block(job, f"      - name: {step_name}")
        self.assertNotRegex("\n".join(job[:job.index("    steps:")] + step),
                            r"(?m)^ +(?:if|needs|continue-on-error):")
        return step

    def test_compose_smoke_requires_static_tests_and_live_docker(self):
        step = self.step("compose-smoke", "Local storage and network isolation")
        self.assertEqual(block(step, "        env:"), [
            '          ONJEON_SMOKE_SKIP_STATIC: "0"',
            '          ONJEON_SMOKE_STATIC_ONLY: "0"',
        ])
        self.assertIn("        shell: bash", step)
        self.assertEqual(block(step, "        run: |"), [
            "          shellcheck --version",
            '          python3 -m venv "$RUNNER_TEMP/compose-venv"',
            '          "$RUNNER_TEMP/compose-venv/bin/python" -m pip install -r infra/compose/tests/requirements.txt',
            '          PATH="$RUNNER_TEMP/compose-venv/bin:$PATH" bash infra/compose/smoke.sh',
        ])

    def test_application_suites_use_the_loopback_api(self):
        step = self.step("applications", "Flutter and web tests against the loopback mock release")
        script = block(step, "        run: |")
        self.assertIn("          export ONJEON_API_URL", script)
        self.assertIn("          (cd apps/mobile && flutter test --no-pub test compare)", script)
        self.assertIn("          (cd apps/web && npm test && npm test -- status-api && npm test -- console)", script)

    def test_docproc_live_sandbox_and_rehearsal_are_required(self):
        sandbox = self.step("document-processing", "Document extraction and live sandbox isolation")
        self.assertIn("        run: DOCPROC_SANDBOX_REQUIRE_LIVE=1 bash services/docproc/test_sandbox.sh", sandbox)
        rehearsal = self.step("rules-engine", "Rehearsal preflight and recorded evidence regressions")
        self.assertIn("        run: python3 -I -m unittest discover -s tools/rehearsal -v", rehearsal)

    def test_compose_policy_regressions_use_the_test_dependencies(self):
        step = self.step("rules-engine", "Local Compose policy and probe regressions")
        self.assertEqual(block(step, "        run: |"), [
            '          python3 -m venv "$RUNNER_TEMP/compose-venv"',
            '          "$RUNNER_TEMP/compose-venv/bin/python" -m pip install -r infra/compose/tests/requirements.txt',
            '          "$RUNNER_TEMP/compose-venv/bin/python" -I -m unittest discover -s infra/compose/tests -v',
        ])

    def test_registry_normalization_and_read_only_integrity_both_run(self):
        for name, command in (
            ("Registry normalization regressions",
             "python3 -m unittest discover -s tools/tests -p test_registry_normalize.py -v"),
            ("Registry CSV references and access evidence", "python3 -I tools/registry_check.py"),
        ):
            with self.subTest(step=name):
                self.assertIn(f"        run: {command}", self.step("rules-engine", name))

    def test_vocabulary_gate_compares_against_the_event_base(self):
        step = self.step("rules-engine", "Vocabulary (additive changes, generated doc, deprecated names, registry CSVs)")
        self.assertIn(
            "          VOCABULARY_BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.before }}",
            block(step, "        env:"),
        )
        script = block(step, "        run: |")
        self.assertIn('          [[ "$VOCABULARY_BASE_SHA" =~ ^[0-9a-f]{40}$ ]]', script)
        self.assertIn('          vocab_base_sha="$VOCABULARY_BASE_SHA"', script)
        self.assertIn('          if [[ "$vocab_base_sha" == 0000000000000000000000000000000000000000 ]]; then', script)
        self.assertIn('            vocab_base_sha=$(git merge-base HEAD refs/remotes/origin/main)', script)
        self.assertIn('          git show "$vocab_base_sha:packages/schemas/vocabulary.json" > "$vocab_baseline"', script)
        self.assertIn('          python3 tools/vocab_check.py --additive-since "$vocab_baseline"', script)

    def test_workspace_tests_run_without_rule_02_opt_in(self):
        step = self.step("rules-engine",
                         "Test (golden, mutation, soundness, loader, real clauses, screen numbers)")
        self.assertEqual(step, ["        run: cargo test --all --locked"])

    def test_code_and_runner_replay_use_the_same_python_environment(self):
        job = block(self.jobs, "  rules-engine:")
        self.assertIn("    runs-on: ubuntu-24.04", job)
        self.assertIn("          python-version-file: tools/ci/evidence-python-version.txt", job)
        setup = self.step("rules-engine", "Python test dependency (pinned environment for evidence replay)")
        run = block(setup, "        run: |")
        self.assertEqual(run, [
            "          python3 -m venv target/test-venv",
            "          source target/test-venv/bin/activate",
            "          python3 -m pip install --quiet -r tools/ci/requirements-evidence.txt",
        ])
        self.assertLess(job.index("          python-version-file: tools/ci/evidence-python-version.txt"), job.index(run[0]))
        self.assertLess(job.index(run[-1]), job.index("        run: cargo test --all --locked"))

    def test_contract_builds_and_compatibility_require_all_three_clients(self):
        job = block(self.jobs, "  rules-engine:")
        self.assertTrue(any(line.strip().startswith("fetch-depth: 0") for line in job))
        step = self.step("rules-engine", "Generated contract builds and previous tagged client compatibility")
        self.assertEqual(block(step, "        env:"), [
            '          ONJ_COMPAT_ALL_CLIENTS: "1"',
            '          ONJ_REQUIRE_BASELINE: "1"',
            '          ONJ_REQUIRE_TOOLCHAINS: "1"',
        ])
        self.assertIn("        shell: bash", step)
        script = block(step, "        run: |")
        self.assertRegex("\n".join(script), r"\btypescript@\d+\.\d+\.\d+\b")
        self.assertRegex("\n".join(script), r"/stable/release/\d+\.\d+\.\d+/sdk/")
        self.assertTrue(any("sha256sum --check" in line for line in script))
        self.assertIn("          bash packages/schemas/codegen/build_check.sh", script)
        self.assertIn("          bash packages/schemas/codegen/check_compat.sh --latest", script)
        self.assertIn(
            "          python3 -I -m unittest discover -s packages/schemas/codegen/tests "
            "-p test_compat.py -k all_clients -k stale_probe_lockfile -v",
            script,
        )

    def test_rust_jobs_install_the_pin_before_cargo_and_use_lockfiles(self):
        self.assertRegex("\n".join(block(self.lines, "env:")), r'^  RUSTUP_TOOLCHAIN: "\d+\.\d+\.\d+"$')
        for name in ("rules-engine", "design-specs"):
            with self.subTest(job=name):
                job = block(self.jobs, f"  {name}:")
                install = self.step(name, "Install pinned Rust toolchain")
                self.assertTrue(install[0].startswith('        run: rustup toolchain install "$RUSTUP_TOOLCHAIN" '))
                cargo_lines = [line for line in job if re.search(r"\bcargo (?:build|test|clippy)\b", line)]
                self.assertTrue(cargo_lines)
                for line in cargo_lines:
                    self.assertLess(job.index(install[0]), job.index(line))
                    self.assertIn("--locked", line.split())

    def test_contract_builds_use_workspace_lockfile(self):
        script = (ROOT / "packages/schemas/codegen/build_check.sh").read_text(encoding="utf-8")
        builds = [line for line in script.splitlines() if "cargo build" in line and not line.startswith("echo ")]
        self.assertEqual(len(builds), 3)
        for line in builds:
            self.assertIn("--locked", line.split())
