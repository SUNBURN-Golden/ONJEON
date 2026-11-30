"""Exercise the refresh procedure with local stand-ins for its build commands."""
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


CODEGEN = Path(__file__).resolve().parent.parent
HEAD = "1" * 40
TREE_HASH = "2" * 64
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
            f"| `packages/schemas` 트리 sha256 (`codegen/evidence/` 제외) | `{'0' * 64}` |\n"
            f"| 로그 묶음 sha256 | `{'0' * 64}` |\n", encoding="utf-8",
        )
        self.before = self.evidence_bytes()
        for name in ("capture_evidence.sh", "refresh_evidence.sh"):
            shutil.copyfile(CODEGEN / name, self.codegen / name)
        self.stub("packages/schemas/codegen/tree_hash.sh", f"printf '%s\\n' {TREE_HASH}")
        self.stub("packages/schemas/codegen/build_check.sh", "echo captured build")
        self.stub("packages/schemas/codegen/check_compat.sh", "echo captured compatibility check")
        self.stub("bin/git", f'if [[ $1 == rev-parse ]]; then echo {HEAD}; fi')
        self.stub("bin/python3", "echo captured Python check")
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
  test "$(cat packages/schemas/codegen/evidence/generic_checks.log)" = 'previous capture' || exit 23
  echo 'validated staged evidence'
  [[ ${REFRESH_FAILURE:-} != validation ]]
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

    def refresh(self, failure=""):
        env = dict(os.environ, PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", REFRESH_FAILURE=failure)
        return subprocess.run(["bash", str(self.codegen / "refresh_evidence.sh")], cwd=self.root,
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

    def test_success_publishes_validated_logs_and_index(self):
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("validated staged evidence", result.stdout)
        index = (self.evidence / "EVIDENCE.md").read_text(encoding="utf-8")
        self.assertIn(f"`{HEAD}`", index)
        self.assertIn(f"`{TREE_HASH}`", index)
        digest = hashlib.sha256()
        for name in LOGS:
            contents = (self.evidence / name).read_bytes()
            self.assertNotEqual(contents, self.before[Path(name)])
            digest.update(f"{hashlib.sha256(contents).hexdigest()}  {name}\n".encode("ascii"))
        self.assertIn(f"`{digest.hexdigest()}`", index)
        self.assertIn(b"captured tools via test virtualenv", (self.evidence / "generic_checks.log").read_bytes())
        for name in ("ct03", "ct04"):
            path = Path(name) / "history.log"
            self.assertEqual((self.evidence / path).read_bytes(), self.before[path])


if __name__ == "__main__":
    unittest.main()
