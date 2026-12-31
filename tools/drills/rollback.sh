#!/usr/bin/env bash
# Offline drill for the rollback contract. Takes no deployment parameters.
set -euo pipefail

if (( $# )); then
    printf '%s\n' 'usage: bash tools/drills/rollback.sh' >&2
    exit 2
fi

python3 -I - <<'PY'
import hashlib
import json
import tempfile
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root, name, rule, source):
    release = root / name
    release.mkdir()
    artifacts = {"rule.json": rule, "source.txt": source}
    for filename, content in artifacts.items():
        (release / filename).write_bytes(content)
    path = release / "manifest.json"
    path.write_text(json.dumps({"release_id": name,
                                "artifacts": {filename: digest(release / filename) for filename in artifacts}}))
    return path


def activate(root, candidate, expected_hash):
    """Validate both stored artifacts before replacing the local active pointer."""
    if digest(candidate) != expected_hash:
        raise ValueError("manifest hash mismatch")
    entry = json.loads(candidate.read_bytes())
    for filename, expected in entry["artifacts"].items():
        if digest(candidate.with_name(filename)) != expected:
            raise ValueError(f"{filename} hash mismatch")
    staged = root / "active.next"
    staged.write_text(entry["release_id"] + "\n")
    staged.replace(root / "active")


def allowed(root, coverage):
    # Model the service use restriction separately from the frozen release.
    active = (root / "active").read_text().strip()
    notices = json.loads((root / "notices.json").read_bytes())
    return coverage not in notices.get(active, [])


with tempfile.TemporaryDirectory(prefix="onjeon-rollback-") as tmp:
    root = Path(tmp)
    older = manifest(root, "rel-old", b'{"revision":1}', b"fixture disclosure v1")
    newer = manifest(root, "rel-new", b'{"revision":2}', b"fixture disclosure v2")
    notices = root / "notices.json"
    notices.write_text(json.dumps({"rel-old": ["cov-affected"]}))
    originals = {path: path.read_bytes() for path in (*older.parent.iterdir(), *newer.parent.iterdir(), notices)}
    old_hash = digest(older)
    activate(root, newer, digest(newer))
    assert (root / "active").read_text() == "rel-new\n"
    assert allowed(root, "cov-affected")

    for path, reason in ((older, "manifest hash mismatch"),
                         (older.with_name("rule.json"), "rule.json hash mismatch"),
                         (older.with_name("source.txt"), "source.txt hash mismatch")):
        path.write_bytes(b"tampered")
        try:
            activate(root, older, old_hash)
        except ValueError as exc:
            assert str(exc) == reason
            assert (root / "active").read_text() == "rel-new\n"
            assert not (root / "active.next").exists()
        else:
            raise AssertionError(f"rollback accepted a tampered {path.name}")
        path.write_bytes(originals[path])

    # A reader holding the active file open keeps the previous generation.
    with (root / "active").open() as prior:
        activate(root, older, old_hash)
        assert prior.read() == "rel-new\n", "active manifest was updated in place"
    assert (root / "active").read_text() == "rel-old\n"
    assert not (root / "active.next").exists()
    assert all(path.read_bytes() == content for path, content in originals.items())
    assert not allowed(root, "cov-affected")
    assert allowed(root, "cov-unaffected")
    print("fixture_only: rollback swaps the active manifest; frozen files and notices are preserved")
PY
