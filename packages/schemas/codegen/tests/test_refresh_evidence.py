"""Exercise the refresh procedure with local stand-ins for its build commands."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


CODEGEN = Path(__file__).resolve().parent.parent
HEAD = "1" * 40
TREE_HASH = "2" * 64
HEAD_TREE = "3" * 40
LOGS = ("build_check.log", "cargo_test.log", "check_compat.log", "generic_checks.log", "rule02.log", "vocab_check.log")


class EvidenceRefresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.codegen = self.root / "packages/schemas/codegen"
        self.evidence = self.codegen / "evidence"
        for name in ("ct03", "ct04"):
            (self.evidence / name).mkdir(parents=True)
            (self.evidence / name / "history.log").write_text("historical log\n", encoding="utf-8")
        for name in LOGS:
            (self.evidence / name).write_text("previous capture\n", encoding="utf-8")
        (self.evidence / "EVIDENCE.md").write_text(
            f"| 수집 시작 시 HEAD | `{'0' * 40}` |\n"
            f"| 수집 시작 HEAD의 `packages/schemas` Git 트리 | `{'0' * 40}` |\n"
            f"| `packages/schemas` 트리 sha256 (`codegen/evidence/` 제외) | `{'0' * 64}` |\n"
            f"| 수집 출처와 로그 묶음 sha256 | `{'0' * 64}` |\n"
            "| 이전 계약 릴리스 호환 검사 | 이전 릴리스와의 호환성은 미검증이다. |\n", encoding="utf-8",
        )
        self.before = self.evidence_bytes()
        for name in ("capture_evidence.sh", "capture_generic_checks.sh", "compat_evidence.py",
                     "evidence_diff.py", "refresh_evidence.sh"):
            shutil.copyfile(CODEGEN / name, self.codegen / name)
        self.stub("packages/schemas/codegen/tree_hash.sh", f"printf '%s\\n' {TREE_HASH}")
        self.stub("packages/schemas/codegen/build_check.sh", "echo captured build")
        self.stub("packages/schemas/codegen/check_compat.sh", f"""
selftest() {{
  echo '   structural diff: deleted field detected'
  echo '   compile probe: previous client cannot read documents without the deleted field'
  echo 'self-test ok'
}}
if [[ $1 == --selftest ]]; then
  selftest
  exit 0
fi
if [[ -z $REFRESH_BASELINE || $REFRESH_BASELINE == setup-error ]]; then
  if [[ ${{ONJ_REQUIRE_BASELINE:-0}} == 1 ]]; then
    if [[ $REFRESH_BASELINE == setup-error ]]; then
      echo 'error: the compile probe could not be prepared or built' >&2
    else
      echo 'error: no previous contracts-* tag in HEAD history; ONJ_REQUIRE_BASELINE=1 requires a previous release' >&2
    fi
    exit 2
  fi
  echo 'BASELINE: no previous contracts-* tag in HEAD history; nothing to compare with.'
  selftest
  exit 0
fi
tag=contracts-0.1.0
if [[ $REFRESH_BASELINE == different-tag && ${{ONJ_REQUIRE_BASELINE:-0}} == 1 ]]; then
  tag=contracts-0.2.0
fi
echo "== structural diff against $tag ({HEAD})"
if [[ $REFRESH_BASELINE == major ]]; then
  echo "compatible with $tag (breaking, major bumped)"
else
  echo "compatible with $tag"
fi
""")
        self.stub("bin/git", f"""
if [[ $1 == rev-parse ]]; then
  if [[ $* == 'rev-parse --verify {HEAD}:packages/schemas' ]]; then
    echo {HEAD_TREE}
  elif [[ $* == 'rev-parse HEAD' ]]; then
    echo {HEAD}
  else
    exit 1
  fi
elif [[ $* == 'cat-file -t {HEAD_TREE}' ]]; then
  if [[ $REFRESH_FAILURE == not-tree ]]; then
    echo blob
  else
    echo tree
  fi
elif [[ -n $REFRESH_BASELINE && $REFRESH_BASELINE != setup-error ]]; then
  echo contracts-0.1.0
fi
""")
        self.stub("bin/python3", """
if [[ $2 == packages/schemas/codegen/compat_evidence.py || $2 == packages/schemas/codegen/evidence_diff.py ]]; then
  exec "$REFRESH_TEST_PYTHON" "$@"
fi
echo captured Python check
""")
        self.stub("bin/cargo", """
if [[ ${REFRESH_FAILURE:-} == capture && $* == 'test --all --locked --offline -- --skip python_codegen_suite_passes' ]]; then
  echo 'workspace test failed' >&2
  exit 17
fi
echo captured Rust check
""")
        self.stub("target/test-venv/bin/python", """
if [[ $1 == -I && $2 == -c ]]; then
  [[ ${REFRESH_FAILURE:-} != dependency ]]
elif [[ $* == '-m unittest discover -s tools/tests -v' ]]; then
  echo 'captured tools via test virtualenv'
else
  test -f "$ONJ_SCHEMA_EVIDENCE_DIR/EVIDENCE.md" || exit 21
  test -f "$ONJ_SCHEMA_EVIDENCE_DIR/ct04/history.log" || exit 22
  echo 'validated staged evidence'
  [[ ${REFRESH_FAILURE:-} != validation ]] || exit 1
  "$REFRESH_TEST_PYTHON" -I -m unittest discover -s "$REFRESH_CODEGEN/tests" -p test_evidence.py -k check_compat_log
fi
""")

    def stub(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def evidence_bytes(self):
        return {path.relative_to(self.evidence): path.read_bytes()
                for path in self.evidence.rglob("*") if path.is_file()}

    def refresh(self, failure="", baseline="", mode=()):
        env = dict(os.environ, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}",
                   REFRESH_FAILURE=failure, REFRESH_BASELINE=baseline, REFRESH_TEST_PYTHON=sys.executable,
                   REFRESH_CODEGEN=str(CODEGEN), ONJ_REQUIRE_BASELINE="0")
        return subprocess.run(["bash", str(self.codegen / "refresh_evidence.sh"), *mode], cwd=self.root,
                              env=env, capture_output=True, text=True, timeout=20)

    def test_late_capture_failure_preserves_prior_index_and_logs(self):
        result = self.refresh("capture")
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertEqual(self.evidence_bytes(), self.before)
        staged_log, = self.root.glob("target/audit8-evidence.*/generic_checks.log")
        self.assertTrue(staged_log.read_text(encoding="utf-8").endswith("workspace test failed\nexit code: 17\n"))

    def test_missing_boto_dependency_aborts_before_capture(self):
        result = self.refresh("dependency")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Set up target/test-venv with boto3", result.stderr)
        self.assertEqual(self.evidence_bytes(), self.before)
        self.assertEqual(list(self.root.glob("target/audit8-evidence.*/")), [])

    def test_failed_stage_validation_preserves_prior_index_and_logs(self):
        result = self.refresh("validation")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("validated staged evidence", result.stdout)
        self.assertEqual(self.evidence_bytes(), self.before)

    def test_head_without_a_schema_tree_preserves_prior_index_and_logs(self):
        result = self.refresh("not-tree")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("capture HEAD must contain the packages/schemas directory", result.stderr)
        self.assertEqual(self.evidence_bytes(), self.before)

    def test_success_publishes_validated_logs_and_index(self):
        index_path = self.evidence / "EVIDENCE.md"
        index = index_path.read_text(encoding="utf-8")
        index = index.replace("이전 릴리스와의 호환성은 미검증이다.", "이전 클라이언트 탐침을 통과했다.")
        index_path.write_text(index, encoding="utf-8")
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("validated staged evidence", result.stdout)
        index = index_path.read_text(encoding="utf-8")
        self.assertIn(f"`{HEAD}`", index)
        self.assertIn(f"`{HEAD_TREE}`", index)
        self.assertIn(f"`{TREE_HASH}`", index)
        self.assertIn("이전 릴리스와의 호환성은 미검증이다.", index)
        self.assertNotIn("이전 클라이언트 탐침을 통과했다.", index)
        digest = hashlib.sha256(f"{HEAD}\n{HEAD_TREE}\n{TREE_HASH}\n".encode("ascii"))
        for name in LOGS:
            contents = (self.evidence / name).read_bytes()
            self.assertNotEqual(contents, self.before[Path(name)])
            digest.update(f"{hashlib.sha256(contents).hexdigest()}  {name}\n".encode("ascii"))
        self.assertIn(f"`{digest.hexdigest()}`", index)
        self.assertIn(b"captured tools via test virtualenv", (self.evidence / "generic_checks.log").read_bytes())
        for name in ("ct03", "ct04"):
            path = Path(name) / "history.log"
            self.assertEqual((self.evidence / path).read_bytes(), self.before[path])

    def test_check_diffs_every_changed_log_without_publishing(self):
        refreshed = self.refresh()
        self.assertEqual(refreshed.returncode, 0, refreshed.stderr)
        before = self.evidence_bytes()
        result = self.refresh(mode=("--check",))
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.evidence_bytes(), before)
        log = self.evidence / "generic_checks.log"
        log.write_bytes(log.read_bytes().replace(b"captured tools via test virtualenv\n", b""))
        log = self.evidence / "build_check.log"
        log.write_bytes(log.read_bytes().replace(b"captured build\n", b""))
        modified = self.evidence_bytes()
        result = self.refresh(mode=("--check",))
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("+captured build", result.stdout)
        self.assertIn("+captured tools via test virtualenv", result.stdout)
        self.assertEqual(self.evidence_bytes(), modified)

    def test_passing_tag_replaces_the_previous_no_baseline_summary(self):
        result = self.refresh(baseline="compatible")
        self.assertEqual(result.returncode, 0, result.stderr)
        index = (self.evidence / "EVIDENCE.md").read_text(encoding="utf-8")
        self.assertIn("Rust·TypeScript·Dart 클라이언트 탐침을 통과했다.", index)
        self.assertNotIn("이전 릴리스와의 호환성은 미검증이다.", index)

    def test_declared_major_break_reports_the_skipped_probes(self):
        result = self.refresh(baseline="major")
        self.assertEqual(result.returncode, 0, result.stderr)
        index = (self.evidence / "EVIDENCE.md").read_text(encoding="utf-8")
        self.assertIn("이전 클라이언트 탐침은 건너뛰었다.", index)
        self.assertNotIn("Rust·TypeScript·Dart 클라이언트 탐침을 통과했다.", index)

    def test_different_tag_results_abort_without_publishing(self):
        result = self.refresh(baseline="different-tag")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("does not contain matching --latest and required-baseline results", result.stderr)
        self.assertEqual(self.evidence_bytes(), self.before)

    def test_compatibility_setup_error_aborts_without_publishing(self):
        result = self.refresh(baseline="setup-error")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("does not contain matching --latest and required-baseline results", result.stderr)
        self.assertEqual(self.evidence_bytes(), self.before)


if __name__ == "__main__":
    unittest.main()
