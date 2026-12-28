"""Audit 9 CI contract and tool gates: the gates must run and fail closed.

The finding was that additive-only vocabulary changes were not enforced, that a
generator change emitting non-compiling TypeScript/Dart could pass CI, and that
the Compose and runner_verify suites were not wired to pull requests.

This module does not trust string presence alone. It runs the vocabulary step's
real shell against a temporary Git repository and runs build_check.sh with
missing and failing Node/Dart toolchains. The workflow itself is checked by
`tools/ci/check_ci_contract.py`; its mutation selftest is exercised here too.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))
import check_ci_contract as cc  # noqa: E402

BUILD_CHECK = ROOT / "packages/schemas/codegen/build_check.sh"
# Only the POSIX tools build_check.sh needs; no node/npm/npx/dart/tsc.
SYSTEM_TOOLS = ("python3", "git", "cp", "mkdir", "mktemp", "rm", "dirname", "tee", "grep")
FAKE_VOCAB = """import pathlib
import sys

args = sys.argv[1:]
assert args[0] == "--additive-since", args
path = pathlib.Path(args[1])
assert path.is_file(), path
pathlib.Path("seen-vocabulary.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
"""


def step_run(step_block):
    """The shell body of a step's `run: |` block, with the YAML indent removed."""
    for i, line in enumerate(step_block):
        if line.strip() == "run: |":
            body = step_block[i + 1:]
            return "\n".join(line[10:] if line.startswith("          ") else line
                             for line in body).strip("\n") + "\n"
    raise AssertionError("step has no run block: " + "\n".join(step_block))


def workflow_step(rel, needle):
    text = (ROOT / rel).read_text(encoding="utf-8")
    found = [(name, block) for name, block in cc.steps(text) if needle in "\n".join(block)]
    assert len(found) == 1, (rel, needle, [name for name, _ in found])
    return found[0]


def git(root, *args, check=True):
    return subprocess.run(["git", *args], cwd=root, check=check,
                          capture_output=True, text=True)


class VocabularyStepFailsClosed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "audit9@example.invalid")
        git(self.root, "config", "user.name", "audit9")
        (self.root / "tools").mkdir()
        (self.root / "tools/vocab_check.py").write_text(FAKE_VOCAB, encoding="utf-8")
        (self.root / "packages/schemas").mkdir(parents=True)
        self.vocab = self.root / "packages/schemas/vocabulary.json"
        self.vocab.write_text('{"version": "base"}\n', encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.vocab.write_text('{"version": "head"}\n', encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "head")
        self.runner_temp = self.root / "runner-temp"
        self.runner_temp.mkdir()

    def run_step(self, base_sha):
        script = step_run(workflow_step(cc.CI, "vocab_check.py --additive-since")[1])
        env = dict(os.environ, VOCABULARY_BASE_SHA=base_sha, RUNNER_TEMP=str(self.runner_temp))
        return subprocess.run(["bash", "-e", "-c", script], cwd=self.root, env=env,
                              capture_output=True, text=True, timeout=60)

    def seen(self):
        return (self.root / "seen-vocabulary.json").read_text(encoding="utf-8")

    def test_pull_request_base_is_the_additive_baseline(self):
        result = self.run_step(self.base)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual('{"version": "base"}\n', self.seen())

    def test_new_branch_falls_back_to_the_origin_main_merge_base(self):
        git(self.root, "update-ref", "refs/remotes/origin/main", self.base)
        result = self.run_step("0" * 40)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual('{"version": "base"}\n', self.seen())

    def test_malformed_base_sha_fails_before_the_checker_runs(self):
        result = self.run_step("not-a-sha")
        self.assertNotEqual(0, result.returncode)
        self.assertFalse((self.root / "seen-vocabulary.json").exists())

    def test_missing_base_vocabulary_fails_closed(self):
        git(self.root, "rm", "-q", "packages/schemas/vocabulary.json")
        git(self.root, "commit", "-q", "-m", "remove")
        gone = git(self.root, "rev-parse", "HEAD").stdout.strip()
        result = self.run_step(gone)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("vocabulary.json", result.stderr)


class BuildCheckFailsClosedWithoutToolchains(unittest.TestCase):
    def run_build(self, extra_tools=None, require="1"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        stub = Path(tmp.name)
        for name in SYSTEM_TOOLS:
            (stub / name).symlink_to(shutil.which(name))
        cargo = stub / "cargo"
        cargo.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        cargo.chmod(0o755)
        for name, content in (extra_tools or {}).items():
            tool = stub / name
            tool.write_text(content, encoding="utf-8")
            tool.chmod(0o755)
        env = dict(os.environ, PATH=str(stub), ONJ_REQUIRE_TOOLCHAINS=require)
        env.pop("TSC", None)
        return subprocess.run([shutil.which("bash"), str(BUILD_CHECK)], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=180)

    def test_missing_typescript_and_dart_fail_under_require(self):
        result = self.run_build(require="1")
        output = result.stdout + result.stderr
        self.assertEqual(1, result.returncode, output)
        self.assertIn("TypeScript: SKIPPED", output)
        self.assertIn("Dart: SKIPPED", output)
        self.assertIn("RESULT: incomplete", output)
        self.assertNotIn("RESULT: all three languages build", output)

    def test_missing_toolchains_not_required_are_reported_as_skipped(self):
        result = self.run_build(require="0")
        output = result.stdout + result.stderr
        self.assertEqual(3, result.returncode, output)
        self.assertIn("RESULT: incomplete", output)

    def test_non_compiling_typescript_fails_the_build(self):
        result = self.run_build({"tsc": "#!/bin/sh\nexit 1\n"}, require="1")
        output = result.stdout + result.stderr
        self.assertEqual(1, result.returncode, output)
        self.assertIn("TypeScript: FAILED", output)
        self.assertNotIn("RESULT: all three languages build", output)

    def test_non_analyzing_dart_fails_the_build(self):
        dart = ("#!/bin/sh\n"
                "case \"$1\" in\n"
                "  pub) exit 0 ;;\n"
                "  analyze) exit 1 ;;\n"
                "  *) exit 0 ;;\n"
                "esac\n")
        result = self.run_build({"dart": dart}, require="1")
        output = result.stdout + result.stderr
        self.assertEqual(1, result.returncode, output)
        self.assertIn("Dart: FAILED", output)
        self.assertNotIn("RESULT: all three languages build", output)


class WorkflowWiring(unittest.TestCase):
    def test_contract_checker_passes_on_the_live_workflows_and_its_selftest(self):
        self.assertEqual([], [f.render() for f in cc.check(ROOT)])
        self.assertEqual(0, cc.selftest())

    def test_compose_tests_step_is_unconditional(self):
        matches = [block for _, block in cc.steps((ROOT / cc.CI).read_text(encoding="utf-8"))
                   if "discover -s infra/compose/tests" in "\n".join(block)]
        self.assertEqual(1, len(matches))
        self.assertFalse(cc.conditional(matches[0]))

    def test_runner_verify_suite_is_unconditional_on_pull_requests(self):
        text = (ROOT / cc.RUNNER).read_text(encoding="utf-8")
        self.assertIn("pull_request", cc.triggers(text))
        matches = [block for _, block in cc.steps(text)
                   if "discover -s tools/daemon/runner_verify/tests" in "\n".join(block)]
        self.assertEqual(1, len(matches))
        self.assertFalse(cc.conditional(matches[0]))

    def test_vocabulary_gate_is_in_the_pull_request_job(self):
        text = (ROOT / cc.CI).read_text(encoding="utf-8")
        self.assertIn("pull_request", cc.triggers(text))
        matches = [block for _, block in cc.steps(text)
                   if "vocab_check.py --additive-since" in "\n".join(block)]
        self.assertEqual(1, len(matches))
        self.assertFalse(cc.conditional(matches[0]))
        self.assertIn("github.event.pull_request.base.sha", "\n".join(matches[0]))

    def test_contract_build_step_requires_node_and_dart(self):
        _, block = workflow_step(cc.CI, "build_check.sh")
        text = "\n".join(block)
        self.assertIn('ONJ_REQUIRE_TOOLCHAINS: "1"', text)
        self.assertIn("typescript@", text)
        self.assertIn("dartsdk", text)
        self.assertIn("node --version", text)
        self.assertIn("dart --version", text)
        self.assertFalse(cc.conditional(block))


if __name__ == "__main__":
    unittest.main()
