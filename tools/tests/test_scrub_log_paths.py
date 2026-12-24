"""Regression tests for tools/scrub_log_paths.py and committed log-path hygiene."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
import scrub_log_paths as slp  # noqa: E402

ORIGINAL_VM_LOG = ROOT / "docs/vm_check/2026-10-16/unittest_tools_tests.log"
REDACTED_VM_LOG = ROOT / "tools/evidence/audit8-unclosed-files-and-log-paths/unittest_tools_tests.redacted.log"
DAEMON_DRY_RUN_LOG = ROOT / "tools/daemon/reports/dry_run.log"
DAEMON_UNITTEST_LOG = ROOT / "tools/daemon/reports/unittest.log"


class ScrubLogPaths(unittest.TestCase):
    def test_scrub_replaces_worktree_temp_and_home_paths_without_touching_urls_or_synthetic_paths(self):
        sample = "\n".join([
            "warn ... /workspace/onjeon-run/wt/T-OP-09/tools/source_archive.py:319: name='/tmp/tmpsqsungrn/samples.csv'",
            "home ... /home/box/work/file.py and /Users/alice/work/file.py",
            "mac  ... /var/folders/ab/cdef012345/T/tmp9876/out.log",
            "url  ... https://example.invalid/tmp/file.html https://example.invalid/home/page",
            "mock ... /mock-checkout/tools/mock/basic/ok.py",
        ]) + "\n"
        scrubbed = slp.scrub_text(sample)
        self.assertEqual(scrubbed.splitlines(), [
            "warn ... <worktree>/tools/source_archive.py:319: name='<tempdir>/samples.csv'",
            "home ... <home>/work/file.py and <home>/work/file.py",
            "mac  ... <tempdir>/out.log",
            "url  ... https://example.invalid/tmp/file.html https://example.invalid/home/page",
            "mock ... /mock-checkout/tools/mock/basic/ok.py",
        ])
        self.assertEqual(slp.find_leaked_paths(scrubbed), [])
        # Idempotent on already-scrubbed text.
        self.assertEqual(slp.scrub_text(scrubbed), scrubbed)

    def test_find_leaked_paths_reports_all_ten_occurrences_in_synthetic_vm_log(self):
        synthetic = "\n".join([
            "case1 ... /workspace/onjeon-run/wt/T-OP-09/tools/source_archive.py:319: name='/tmp/tmpsqsungrn/samples.csv'",
            "case2 ... /workspace/onjeon-run/wt/T-OP-09/tools/source_archive.py:406: name='/tmp/tmpahvgp_dg/samples.csv'",
            "case3 ... /workspace/onjeon-run/wt/T-OP-09/tools/verify_sources.py:127: name='/workspace/onjeon-run/wt/T-OP-09/docs/blueprint/validation/samples.csv'",
            "case4 ... /workspace/onjeon-run/wt/T-OP-09/tools/verify_sources.py:127: name='/workspace/onjeon-run/wt/T-OP-09/docs/blueprint/validation/samples.csv'",
            "case5 ... /workspace/onjeon-run/wt/T-OP-09/tools/verify_sources.py:127: name='/workspace/onjeon-run/wt/T-OP-09/docs/blueprint/validation/samples.csv'",
        ]) + "\n"
        hits = slp.find_leaked_paths(synthetic)
        self.assertEqual(len(hits), 10)
        worktree_hits = [prefix for _, prefix in hits if prefix == "/workspace/onjeon-run/wt/T-OP-09/"]
        temp_hits = [prefix for _, prefix in hits if prefix.startswith("/tmp/tmp")]
        self.assertEqual(len(worktree_hits), 8)
        self.assertEqual(len(temp_hits), 2)

    def test_scrubbing_vm_log_matches_redacted_reference_and_preserves_counts(self):
        original = slp.read_utf8(ORIGINAL_VM_LOG)
        redacted = slp.read_utf8(REDACTED_VM_LOG)
        self.assertEqual(slp.scrub_text(original), redacted)
        self.assertEqual(slp.find_leaked_paths(redacted), [])
        self.assertEqual(len(original.splitlines()), len(redacted.splitlines()))
        self.assertEqual(len(redacted.splitlines()), 43)
        self.assertIn("Ran 305 tests in 72.701s", redacted)
        self.assertIn("OK (skipped=6)", redacted)
        self.assertEqual(redacted.count("<worktree>/"), 8)
        self.assertEqual(redacted.count("<tempdir>/"), 2)

    def test_cli_in_place_and_check_round_trip_on_copy_of_vm_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_path = Path(tmp) / "unittest_tools_tests.log"
            copy_path.write_text(slp.read_utf8(ORIGINAL_VM_LOG), encoding="utf-8", newline="")

            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = slp.main(["--in-place", str(copy_path)])
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(slp.read_utf8(copy_path), slp.read_utf8(REDACTED_VM_LOG))

            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = slp.main(["--check", str(copy_path)])
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())

    def test_cli_check_rejects_leaked_file_and_accepts_committed_daemon_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            leaked = Path(tmp) / "leaked.log"
            leaked.write_text("err /workspace/onjeon-run/wt/T-OP-09/tools/x.py /tmp/tmpabc123/a\n",
                              encoding="utf-8", newline="")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = slp.main(["--check", str(leaked)])
            self.assertEqual(code, 1)
            self.assertIn("leaked path prefix /workspace/onjeon-run/wt/T-OP-09/", out.getvalue())
            self.assertIn("leaked path prefix /tmp/tmpabc123/", out.getvalue())

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = slp.main([
                "--check",
                str(DAEMON_DRY_RUN_LOG),
                str(DAEMON_UNITTEST_LOG),
                str(REDACTED_VM_LOG),
            ])
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())

    def test_cli_stdout_mode_and_missing_file_exit_code(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = slp.main([str(ORIGINAL_VM_LOG)])
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(out.getvalue(), slp.read_utf8(REDACTED_VM_LOG))

        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist.log"
            for flag in ("--check", "--in-place", None):
                argv = [str(missing)] if flag is None else [flag, str(missing)]
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = slp.main(argv)
                self.assertEqual(code, 2, flag)
                self.assertIn("scrub_log_paths:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
