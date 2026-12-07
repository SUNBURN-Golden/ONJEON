"""Validate the current schema evidence and the format of historical evidence."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODEGEN = HERE.parent
sys.path.insert(0, str(CODEGEN))

from compat_evidence import SUMMARY_PREFIX, baseline_summary_row  # noqa: E402
from evidence_diff import comparable_lines, log_diff  # noqa: E402

EVIDENCE = Path(os.environ.get("ONJ_SCHEMA_EVIDENCE_DIR", CODEGEN / "evidence"))
LOGS = ["build_check.log", "cargo_test.log", "vocab_check.log", "check_compat.log", "rule02.log",
        "generic_checks.log"]
GENERIC_LOG = "generic_checks.log"
TOOLS_COMMAND = "target/test-venv/bin/python -m unittest discover -s tools/tests -v"
HEAD_ROW = re.compile(r"^\| 수집 시작 시 HEAD \| `([0-9a-f]{40})` \|$", re.M)
HEAD_TREE_ROW = re.compile(r"^\| 수집 시작 HEAD의 `packages/schemas` Git 트리 \| `([0-9a-f]{40})` \|$", re.M)
TREE_HASH_ROW = re.compile(
    r"^\| `packages/schemas` 트리 sha256 \(`codegen/evidence/` 제외\) \| `([0-9a-f]{64})` \|$",
    re.M,
)
LOGS_HASH_ROW = re.compile(r"^\| 수집 출처와 로그 묶음 sha256 \| `([0-9a-f]{64})` \|$", re.M)
# absolute paths, credentials, and the message cargo prints when two builds collide
LEAK = re.compile(
    r"/workspace|/home/|/Users/|[A-Z]:\\\\|AKIA[0-9A-Z]{12}|sk-[A-Za-z0-9]{16}|ghp_[A-Za-z0-9]{20}|"
    r"BEGIN [A-Z ]*PRIVATE KEY|Blocking waiting for file lock"
)
# versioned identifiers of the form name-N.N / name-N-N (tool or model versions quoted verbatim). Only
# the project's own tokens are allowed; tool versions belong in EVIDENCE.md's version table as plain text.
VERSIONED_NAME = re.compile(r"\b[a-z]+(?:-[a-z]+)*-[0-9]+(?:[.-][0-9]+)+\b", re.I)
ALLOWED_VERSIONED = re.compile(r"^(?:contracts-[0-9.]+|rule-0\.[0-9]+)$")


def exit_codes(text):
    return [int(m) for m in re.findall(r"^exit code: (\d+)$", text, re.M)]


def log_bundle_hash(evidence, *, head, head_tree, worktree_hash):
    digest = hashlib.sha256(f"{head}\n{head_tree}\n{worktree_hash}\n".encode("ascii"))
    for name in sorted(LOGS):
        log_hash = hashlib.sha256((evidence / name).read_bytes()).hexdigest()
        digest.update(f"{log_hash}  {name}\n".encode("ascii"))
    return digest.hexdigest()


class EvidenceFiles(unittest.TestCase):
    def read(self, name):
        path = EVIDENCE / name
        self.assertTrue(path.is_file(), f"missing {path}")
        return path.read_text(encoding="utf-8")

    def test_every_log_and_the_index_exist(self):
        for name in LOGS + ["EVIDENCE.md"]:
            self.read(name)

    def test_each_log_starts_with_its_command_and_records_exit_codes(self):
        for name in LOGS:
            with self.subTest(log=name):
                text = self.read(name)
                self.assertTrue(text.startswith("$ "), "first line must be the command")
                self.assertRegex(text.rstrip(), r"\nexit code: \d+$")
                self.assertEqual(len(re.findall(r"^\$ ", text, re.M)), len(exit_codes(text)))

    def test_build_check_log_proves_all_three_languages(self):
        text = self.read("build_check.log")
        self.assertIn("ONJ_REQUIRE_TOOLCHAINS=1", text.splitlines()[0])
        self.assertIn("Rust: built", text)
        self.assertIn("TypeScript: built, fixtures type-check", text)
        self.assertIn("TypeScript API runtime: fixture decoding, rejection and skeleton export tests passed", text)
        self.assertIn("Dart: analyzed, round-tripped and checked vocabulary", text)
        self.assertIn("RESULT: all three languages build", text)
        self.assertNotIn("SKIPPED", text)
        self.assertEqual(exit_codes(text), [0])

    def test_cargo_test_logs_pass(self):
        for name in ("cargo_test.log", "rule02.log"):
            text = self.read(name)
            self.assertNotIn("FAILED", text, name)
            self.assertNotIn("panicked", text, name)
            self.assertRegex(text, r"test result: ok\. \d+ passed; 0 failed", name)
            self.assertTrue(all(c == 0 for c in exit_codes(text)), name)

    def test_rule02_log_records_the_unconditional_round_trip(self):
        text = self.read("rule02.log")
        self.assertIn("$ cargo test -p onjeon-contracts --locked --offline rule_02\n", text)
        self.assertEqual(text.count("rule_02_contract_effects_round_trip ... ok"), 2)
        self.assertIn("legacy_evaluation_result_without_contract_effect_round_trips ... ok", text)
        self.assertEqual(exit_codes(text), [0, 0])
        self.assertNotIn("VACUOUS", text)

    def test_check_compat_log_runs_the_selftest_and_is_honest_about_the_baseline(self):
        text = self.read("check_compat.log")
        listing, selftest, latest, required = re.split(r"^\$ ", text, flags=re.M)[1:]
        listing_command, *tags, listing_status = listing.splitlines()
        self.assertEqual(listing_command, r"git tag --list contracts-\*")
        self.assertTrue(all(tag.startswith("contracts-") for tag in tags))
        self.assertEqual(listing_status, "exit code: 0")
        self.assertEqual(selftest.splitlines()[0], "bash packages/schemas/codegen/check_compat.sh --selftest")
        self.assertIn("structural diff: deleted field detected", selftest)
        self.assertIn("compile probe: previous client cannot read documents without the deleted field", selftest)
        self.assertIn("self-test ok", selftest)
        self.assertEqual(exit_codes(selftest), [0])
        command = "ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest"
        self.assertEqual(latest.splitlines()[0], f"env {command}")
        self.assertEqual(required.splitlines()[0], f"env ONJ_REQUIRE_BASELINE=1 {command}")
        rows = [line for line in self.read("EVIDENCE.md").splitlines() if line.startswith(SUMMARY_PREFIX)]
        self.assertEqual(rows, [baseline_summary_row(text)], "compatibility summary differs from the captured result")

    def test_vocab_check_log_passes(self):
        text = self.read("vocab_check.log")
        self.assertRegex(text, r"compatible with 1\.9\.0 \([0-9a-f]{40}\): \+\d+ axes, \+\d+ values")
        self.assertRegex(text, r"vocabulary ok: \d+ axes, \d+ values")
        self.assertEqual(exit_codes(text), [0])

    def test_index_names_every_log_and_pins_the_tree(self):
        text = self.read("EVIDENCE.md")
        for name in LOGS:
            self.assertIn(name, text)
        self.assert_capture_head_tree(text)
        self.assertIn("tree_hash.sh", text)
        self.assertIn("T-CT-01", text)

    def assert_capture_head_tree(self, index):
        head = self.index_value(HEAD_ROW, index)
        want = self.index_value(HEAD_TREE_ROW, index)
        git = ["git", "-C", str(CODEGEN)]
        commit = subprocess.run([*git, "cat-file", "-t", head], capture_output=True, text=True)
        self.assertEqual(commit.stdout.strip(), "commit", "schema capture HEAD must be a commit")
        tree_path = f"{head}:packages/schemas"
        kind = subprocess.run([*git, "cat-file", "-t", tree_path], capture_output=True, text=True)
        self.assertEqual(kind.stdout.strip(), "tree", "schema capture HEAD must contain packages/schemas")
        tree = subprocess.check_output([*git, "rev-parse", "--verify", tree_path], text=True).strip()
        self.assertEqual(tree, want, "schema capture HEAD has a different packages/schemas Git tree")

    def index_value(self, pattern, index):
        values = pattern.findall(index)
        self.assertEqual(len(values), 1, f"EVIDENCE.md must record one value for {pattern.pattern}")
        return values[0]

    def test_capture_head_from_before_schemas_is_rejected(self):
        index = self.read("EVIDENCE.md")
        roots = subprocess.check_output(["git", "-C", str(CODEGEN), "rev-list", "--max-parents=0",
                                         self.index_value(HEAD_ROW, index)], text=True).splitlines()
        for root in roots:
            with self.subTest(commit=root):
                changed = index.replace(self.index_value(HEAD_ROW, index), root)
                with self.assertRaisesRegex(AssertionError, "schema capture HEAD must contain packages/schemas"):
                    self.assert_capture_head_tree(changed)

    def test_capture_head_with_a_different_schema_tree_is_rejected(self):
        index = self.read("EVIDENCE.md")
        older_commit = "a521c445cde4f22c8199f72f8693e5131ef5cac5"  # the historical T-CT-01/02 capture
        changed = index.replace(self.index_value(HEAD_ROW, index), older_commit)
        with self.assertRaisesRegex(AssertionError, "schema capture HEAD has a different packages/schemas Git tree"):
            self.assert_capture_head_tree(changed)

    def test_tree_hash_matches_current_schema_tree(self):
        want = self.index_value(TREE_HASH_ROW, self.read("EVIDENCE.md"))
        schemas = CODEGEN.parent
        paths = (path for path in schemas.rglob("*") if path.is_file() and not path.is_symlink()
                 and CODEGEN / "evidence" not in path.parents and "__pycache__" not in path.parts)
        digest = hashlib.sha256()
        for path in sorted(paths, key=lambda path: os.fsencode(path.relative_to(schemas))):
            file_hash = hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii")
            name = os.fsencode(path.relative_to(schemas.parents[1]))
            if b"\\" in name or b"\n" in name or b"\r" in name:
                name = name.replace(b"\\", b"\\\\").replace(b"\n", b"\\n").replace(b"\r", b"\\r")
                file_hash = b"\\" + file_hash
            digest.update(file_hash + b"  " + name + b"\n")
        self.assertEqual(want, digest.hexdigest(), "schema evidence is stale; run refresh_evidence.sh")

    def test_log_bytes_match_the_index(self):
        self.assert_log_bundle_matches_index(self.read("EVIDENCE.md"))

    def assert_log_bundle_matches_index(self, index):
        self.assertEqual(self.index_value(LOGS_HASH_ROW, index),
                         log_bundle_hash(EVIDENCE, head=self.index_value(HEAD_ROW, index),
                                         head_tree=self.index_value(HEAD_TREE_ROW, index),
                                         worktree_hash=self.index_value(TREE_HASH_ROW, index)),
                         "evidence provenance or logs differ from the published index")

    def test_log_bundle_binds_capture_head(self):
        index = self.read("EVIDENCE.md")
        changed = HEAD_ROW.sub("| 수집 시작 시 HEAD | `" + "0" * 40 + "` |", index)
        with self.assertRaisesRegex(AssertionError, "evidence provenance or logs differ"):
            self.assert_log_bundle_matches_index(changed)

    def test_generic_checks_log_passes(self):
        text = self.read(GENERIC_LOG)
        self.assertEqual(exit_codes(text), [0] * 9)
        self.assertIn("Running tests/vocabulary.rs", text)
        self.assertRegex(text, r"Ran \d+ tests in ")

    def test_generic_checks_ran_the_boto_backed_tests(self):
        text = self.read(GENERIC_LOG)
        header = f"$ {TOOLS_COMMAND}\n"
        self.assertIn(header, text)
        tools_output = text.split(header, 1)[1].split("\nexit code:", 1)[0]
        for name in ("test_successful_last_admission_closes_before_reserving",
                     "test_r2_without_a_job_sends_nothing", "test_real_botocore_classes_when_installed"):
            with self.subTest(test=name):
                self.assertRegex(tools_output, rf"(?m)^{name} \(test_\w+\.\w+\.{name}\) \.\.\. ok$")
        missing_boto = r"(?im)^.*\.\.\. skipped '[^']*(?:boto.*(?:not installed|missing|needed)|requires botocore)"
        self.assertNotRegex(tools_output, missing_boto)

    def test_ct03_logs_are_complete_and_indexed(self):
        ct03 = EVIDENCE / "ct03"
        index = (ct03 / "EVIDENCE.md").read_text(encoding="utf-8")
        self.assertRegex(index, r"\b[0-9a-f]{64}\b", "sha256 of the packages/schemas tree")
        self.assertIn("tree_hash.sh", index)
        self.assertIn("T-CT-03", index)
        logs = sorted(ct03.glob("*.log"))
        self.assertTrue(logs)
        for path in logs:
            text = path.read_text(encoding="utf-8")
            self.assertIn(path.name, index, f"{path.name} not listed in ct03/EVIDENCE.md")
            self.assertTrue(text.startswith("$ "), f"{path.name}: first line must be the command")
            self.assertEqual(exit_codes(text)[-1:], [0], path.name)
            self.assertNotIn("FAILED", text, path.name)
        self.assertNotIn("SKIPPED", (ct03 / "build_check.log").read_text(encoding="utf-8"))

    def test_no_leaks(self):
        # subdirectories hold other tasks' evidence (ct03/) and are held to the same rules
        for path in sorted(p for p in EVIDENCE.rglob("*") if p.is_file()):
            name = str(path.relative_to(EVIDENCE))
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(LEAK.search(text), f"{name}: {LEAK.search(text) and LEAK.search(text).group(0)!r}")
            bad = [m for m in VERSIONED_NAME.findall(text) if not ALLOWED_VERSIONED.match(m)]
            self.assertEqual(bad, [], f"{name}: versioned identifiers quoted verbatim")


class GenericChecksReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.captured = Path(directory.name) / GENERIC_LOG
        with cls.captured.open("wb") as output:
            run = subprocess.run(["bash", str(CODEGEN / "capture_generic_checks.sh")],
                                 stdout=output, stderr=subprocess.PIPE, check=False)
        if run.returncode:
            tail = "\n".join(cls.captured.read_text(encoding="utf-8").splitlines()[-40:])
            raise AssertionError(f"generic checks exited {run.returncode}\n{run.stderr.decode()}\n{tail}")

    def assert_matches_replay(self, evidence):
        diff = log_diff(evidence / GENERIC_LOG, self.captured)
        self.assertFalse(diff, f"{GENERIC_LOG} differs from a fresh run; run refresh_evidence.sh\n{diff}")

    def test_generic_checks_log_matches_replay(self):
        self.assert_matches_replay(EVIDENCE)

    def test_trimmed_generic_checks_fails_with_updated_index(self):
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory)
            for name in LOGS:
                shutil.copyfile(EVIDENCE / name, evidence / name)
            log = evidence / GENERIC_LOG
            contents = log.read_bytes()
            line = re.search(rb"(?m)^test [^\r\n]+ \.\.\. ok\n", contents)
            self.assertIsNotNone(line, "expected a Rust test result to remove")
            log.write_bytes(contents[:line.start()] + contents[line.end():])
            original = (EVIDENCE / "EVIDENCE.md").read_text(encoding="utf-8")
            digest = log_bundle_hash(evidence, head=HEAD_ROW.search(original)[1],
                                     head_tree=HEAD_TREE_ROW.search(original)[1],
                                     worktree_hash=TREE_HASH_ROW.search(original)[1])
            updated = original.replace(LOGS_HASH_ROW.search(original)[1], digest)
            (evidence / "EVIDENCE.md").write_text(updated, encoding="utf-8")
            with mock.patch(__name__ + ".EVIDENCE", evidence):
                EvidenceFiles("test_log_bytes_match_the_index").test_log_bytes_match_the_index()
            with self.assertRaisesRegex(AssertionError, "differs from a fresh run") as error:
                self.assert_matches_replay(evidence)
            self.assertIn("\n+" + line[0].decode(), str(error.exception))


class EvidenceCapture(unittest.TestCase):
    def test_comparison_masks_only_elapsed_times(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "capture.log"
            log.write_text("    Finished `test` profile [unoptimized] target(s) in 1.25s\n"
                           "test timing_test ... ok\ntest result: ok. 1 passed; finished in 0.04s\n"
                           "Ran 2 tests in 0.12s\nOK (skipped=1)\n"
                           "✔ decode fixture (2.243084ms)\nℹ duration_ms 24.565593\n"
                           "exit code: 0\n", encoding="utf-8")
            self.assertEqual(list(comparable_lines(log)), [
                "    Finished `test` profile [unoptimized] target(s) in <elapsed>\n",
                "test timing_test ... ok\n", "test result: ok. 1 passed; finished in <elapsed>\n",
                "Ran 2 tests in <elapsed>\n", "OK (skipped=1)\n",
                "✔ decode fixture (<elapsed>)\n", "ℹ duration_ms <elapsed>\n", "exit code: 0\n",
            ])

    def test_capture_preserves_stdout_stderr_and_failure_status(self):
        command = "printf 'first\\n\\n'; printf 'detail\\n' >&2; printf 'last\\n'; exit 2"
        result = subprocess.run(
            ["bash", str(CODEGEN / "capture_evidence.sh"), "bash", "-c", command],
            capture_output=True, text=True,
        )
        header, output = result.stdout.split("\n", 1)
        self.assertTrue(header.startswith("$ bash -c "))
        self.assertEqual(output, "first\n\ndetail\nlast\nexit code: 2\n")
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
