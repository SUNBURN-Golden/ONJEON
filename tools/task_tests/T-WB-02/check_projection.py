"""Compare the offline console response set to the current Rust S1 projection."""

import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "target" / "console-fixture.json"
BUNDLED = ROOT / "apps/web/app/console/fixture.json"


def main():
    OUTPUT.unlink(missing_ok=True)
    subprocess.run(
        ["cargo", "test", "--locked", "-p", "onjeon-api", "console"],
        env={**os.environ, "ONJEON_EXPORT_CONSOLE_FIXTURE": "1"},
        cwd=ROOT,
        check=True,
    )
    if json.loads(OUTPUT.read_bytes()) != json.loads(BUNDLED.read_bytes()):
        raise SystemExit("offline console snapshot diverged from the test release")
    print("console projection PASS · bundled fixture matches verified S1 and review audit")


if __name__ == "__main__":
    main()
