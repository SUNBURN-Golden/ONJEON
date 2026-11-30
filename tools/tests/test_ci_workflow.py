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
            '          python3 -m venv "$RUNNER_TEMP/compose-venv"',
            '          "$RUNNER_TEMP/compose-venv/bin/python" -m pip install -r infra/compose/tests/requirements.txt',
            '          source "$RUNNER_TEMP/compose-venv/bin/activate"',
            "          shellcheck --version",
            "          bash infra/compose/smoke.sh",
        ])

    def test_compose_policy_uses_its_yaml_test_dependency(self):
        name = "Local Compose policy and probe regressions"
        step = self.step("rules-engine", name)
        job = block(self.jobs, "  rules-engine:")
        self.assertLess(job.index("      - name: Registry CSV references and access evidence"),
                        job.index(f"      - name: {name}"))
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

    def test_workspace_tests_require_rule_02(self):
        step = self.step("rules-engine",
                         "Test (golden, mutation, soundness, loader, real clauses, screen numbers)")
        self.assertIn('          ONJ_REQUIRE_RULE_02: "1"', block(step, "        env:"))
        self.assertIn("        run: cargo test --all --locked", step)

    def test_contract_builds_and_compatibility_require_all_three_clients(self):
        job = block(self.jobs, "  rules-engine:")
        self.assertTrue(any(line.strip().startswith("fetch-depth: 0") for line in job))
        step = self.step("rules-engine", "Generated contract builds and previous tagged client compatibility")
        self.assertEqual(block(step, "        env:"), [
            '          ONJ_COMPAT_ALL_CLIENTS: "1"',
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
