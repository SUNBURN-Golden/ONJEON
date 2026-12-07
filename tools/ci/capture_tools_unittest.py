"""Capture the complete tools unittest output for the current VM evidence."""
import hashlib
import os
import platform
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ONTOLOGY_RUNNER = "docs/blueprint/proposals/온톨로지/검증/runner"
ONTOLOGY_TARGET = "target/audit8-ontology"
CODE_PATHS = (
    "tools", ".github/workflows", "packages/rules-engine", "packages/schemas", "data/registry",
    "Cargo.toml", "Cargo.lock", "infra/compose",
    "docs/blueprint/proposals/온톨로지",
    "docs/blueprint/proposals/설계검토_결과/daemon_rules.json",
    "docs/blueprint/proposals/설계검토_결과/tasks.json",
    ":(exclude)tools/evidence", ":(exclude)tools/tests/evidence", ":(exclude)tools/ci/evidence",
    ":(exclude)tools/daemon/reports", ":(exclude)packages/schemas/codegen/evidence",
)
COMMAND = ("-m", "unittest", "discover", "-s", "tools/tests", "-v")


def source_hash(root=ROOT):
    listing = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *CODE_PATHS], cwd=root,
    )
    digest = hashlib.sha256()
    for name in sorted(set(listing.split(b"\0")) - {b""}):
        path = root / os.fsdecode(name)
        if path.is_file():
            digest.update(name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main():
    expected = (ROOT / "tools/ci/evidence-python-version.txt").read_text(encoding="utf-8").strip()
    if platform.python_version() != expected:
        raise SystemExit(f"Use the evidence virtualenv with Python {expected} as shown in README.md")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    tree = source_hash()
    env = dict(os.environ, CARGO_NET_OFFLINE="true",
               ONJEON_ONTOLOGY_RUNNER=str(ROOT / ONTOLOGY_TARGET / "debug/ontology-case-runner"))
    env.pop("ONJEON_ARCHIVE_RAW", None)
    env.pop("ONJEON_ARCHIVE_DERIVED", None)
    subprocess.run(["cargo", "build", "--manifest-path", f"{ONTOLOGY_RUNNER}/Cargo.toml",
                    "--locked", "--target-dir", ONTOLOGY_TARGET], cwd=ROOT, env=env, stdout=sys.stderr, check=True)
    command = [sys.executable, *COMMAND]
    capture = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    final_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if tree != source_hash() or head != final_head:
        raise SystemExit("Tools unittest evidence inputs changed during capture")
    sys.stdout.buffer.write(
        (f"# capture HEAD: {head}\n# tools unittest source sha256: {tree}\n"
         f"$ target/test-venv/bin/python {' '.join(COMMAND)}\n").encode("ascii")
        + capture.stdout + f"exit code: {capture.returncode}\n".encode("ascii")
    )
    return capture.returncode


if __name__ == "__main__":
    sys.exit(main())
