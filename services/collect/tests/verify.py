import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "services/collect/evidence"
COMMANDS = [
    ["cargo", "fmt", "-p", "onjeon-collect", "--", "--check"],
    ["cargo", "clippy", "-p", "onjeon-collect", "--all-targets", "--", "-D", "warnings"],
    ["cargo", "test", "--workspace"],
    ["cargo", "build", "-p", "onjeon-collect"],
    ["python3", "-m", "unittest", "discover", "-s", "services/collect/tests", "-p", "test_*.py", "-v"],
    ["python3", "-m", "unittest", "discover", "-s", "tools/tests", "-v"],
    ["python3", "-I", "tools/ci/check_deps.py"],
    ["python3", "-I", "tools/ci/check_leak.py"],
    ["python3", "-I", "tools/ci/check_leak.py", "--selftest"],
    ["python3", "-I", "tools/ci/check_skeleton.py"],
    ["python3", "-I", "tools/ci/check_skeleton.py", "--selftest"],
]


def adapter_commands():
    """Retain all archive checks and the adapter PR's full verification order."""
    commands = [
        ["python3", "-B", *cmd[1:]] if cmd[0] == "python3" else list(cmd)
        for cmd in COMMANDS
    ]
    commands.insert(2, ["cargo", "test", "-p", "onjeon-collect", "adapters"])
    commands.append(["git", "diff", "--check"])
    return commands


def adapter_output():
    # Keep each T-DT-04 run separate from T-DT-01 and from earlier runs.
    parent = Path(tempfile.gettempdir()).resolve()
    if parent == ROOT or ROOT in parent.parents:
        raise ValueError("adapter evidence requires a temporary directory outside the checkout")
    return Path(tempfile.mkdtemp(prefix="onjeon-T-DT-04-", dir=parent))


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--adapters", action="store_true", help="T-DT-04 with fresh external logs")
    parser.add_argument("--base", help="full local comparison commit for --adapters")
    args = parser.parse_args(argv)
    adapters = args.adapters
    if adapters:
        if not args.base or not re.fullmatch("[0-9a-f]{40}", args.base):
            parser.error("--adapters requires a full --base SHA")
        subprocess.check_call(["git", "merge-base", "--is-ancestor", args.base, "HEAD"], cwd=ROOT)
    elif args.base is not None:
        parser.error("--base requires --adapters")
    results = []
    commands = adapter_commands() if adapters else COMMANDS
    output = adapter_output() if adapters else EVIDENCE
    if adapters:
        target = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        print(f"T-DT-04 evidence {output}", flush=True)
    for index, command in enumerate(commands):
        result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = result.stdout.decode(errors="replace").replace(str(ROOT), "<worktree>")
        name = f"verification-{index:02d}.log"
        (output / name).write_text("$ " + " ".join(command) + "\n" + text + f"\nexit_code={result.returncode}\n")
        results.append({"command": command, "exit_code": result.returncode, "log": name})
        if adapters and command == ["cargo", "test", "-p", "onjeon-collect", "adapters"]:
            results[-1]["passed_tests"] = sum(
                int(n) for n in re.findall(r"test result: ok\. (\d+) passed;", text)
            )
            results[-1]["required_acquisition_test"] = (
                "test adapters::acquisition_reason_not_counted ... ok" in text.splitlines()
            )
        print(f"exit={result.returncode}: {' '.join(command)}", flush=True)
    files = [ROOT / "Cargo.toml", ROOT / "Cargo.lock"] + sorted((ROOT / "services/collect").rglob("*.rs")) + sorted((ROOT / "services/collect/tests").glob("*.py")) + [ROOT / "services/collect/Cargo.toml"]
    manifest = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if adapters:
        current = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        ran_adapters = any(item.get("passed_tests", 0) > 0 and item.get("required_acquisition_test")
                           for item in results)
        success = target == current and ran_adapters and not any(r["exit_code"] for r in results)
        report = {
            "task_id": "T-DT-04",
            "base_sha": args.base,
            "target_sha": target,
            "end_sha": current,
            "target_sha_scope": "Local run on input HEAD. Verify clean tree, base and review independently.",
            "files_sha256": manifest,
            "all_checks_green": success,
            "results": results,
        }
        (output / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
        return int(not success)
    (EVIDENCE / "verification.json").write_text(json.dumps({"task_id": "T-DT-01", "base_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(), "files_sha256": manifest, "results": results}, indent=2) + "\n")
    return int(any(r["exit_code"] for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
