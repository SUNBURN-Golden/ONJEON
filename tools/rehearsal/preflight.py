"""Cross-check recorded deployment and daily observations, offline and read only."""
from datetime import date, datetime, timedelta, timezone
import html
import json
from pathlib import Path
import re
import runpy
import subprocess
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/release-readiness/evidence"
COPY = runpy.run_path(str(ROOT / "tools/ci/check_release_copy.py"))
KST = timezone(timedelta(hours=9))
SCREENS = {"loading", "empty", "partial", "undecidable", "stale", "error", "changed", "ready"}


class Blocked(ValueError):
    """A diagnostic safe to print without reflecting observation content."""


def require(ok, message):
    if not ok:
        raise Blocked(message)


def fields(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate JSON member")
    return dict(pairs)


def read(name):
    path = EVIDENCE / name
    require(path.is_file() and not path.is_symlink() and path.resolve() == path,
            f"missing or indirect evidence {name}")
    return json.loads(path.read_bytes(), object_pairs_hook=fields)


def release(record):
    require(record["environment"] == "rehearsal", "wrong environment")
    commit = record["commit"]
    require(re.fullmatch("[0-9a-f]{40}", commit), "invalid commit")
    hashes = {}
    for surface, command in (("web", "next build"), ("mobile", "flutter build")):
        artifact = record[surface]
        digest = artifact["sha256"]
        require(artifact["command"] == command and artifact["commit"] == commit, "build mismatch")
        require(re.fullmatch("[0-9a-f]{64}", digest) and artifact["deployed_sha256"] == digest,
                "artifact mismatch")
        hashes[surface] = digest
    require(hashes["web"] != hashes["mobile"], "indistinguishable builds")
    require(record["smoke"] == {"/": 200, "/coverage": 200, "app": "opened"}, "missing smoke")
    rollback = record["rollback"]
    require(rollback["candidate"] == commit and rollback["previous"] == rollback["restored"]
            and re.fullmatch("[0-9a-f]{40}", rollback["previous"]) and rollback["previous"] != commit,
            "rollback did not restore the previous release")
    return {"commit": commit, "artifacts": hashes}


def daily(deployment, rows, today):
    identity = release(deployment)
    start = date.fromisoformat(deployment["first_full_day_kst"])
    require(start + timedelta(days=28) <= today, "four weeks have not elapsed")
    require(len(rows) == 28, "missing daily observations")
    for i, row in enumerate(rows):
        require(row["day_kst"] == (start + timedelta(days=i)).isoformat(), "nonconsecutive observations")
        require(row["environment"] == "rehearsal" and row["release"] == identity, "changed release")
        require(type(row["critical_errors"]) is int and row["critical_errors"] == 0,
                "critical errors or missing judgement")
        require(type(row["sessions"]) is int and row["sessions"] > 0, "no activity")


def check_copy(value):
    require(isinstance(value, str) and value.strip(), "empty observation")
    text = COPY["UNICODE_ESCAPE"].sub(COPY["decode_escape"], html.unescape(value))
    text = COPY["WHITESPACE_ESCAPE"].sub(" ", text)
    text = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")
    require(not any(pattern.search(text) for pattern in COPY["PATTERNS"].values()), "I15 claim observed")


def surfaces(deployment, observations):
    require(observations["release"] == release(deployment)
            and observations["environment"] == "rehearsal", "wrong rendered release")
    for platform in ("web", "mobile"):
        expected = deployment["screens"][platform]
        captured = observations[platform]
        require(isinstance(expected, dict) and expected and set(expected) == set(captured),
                "incomplete screen inventory")
        if platform == "web":
            require({"/", "/coverage"} <= set(expected), "missing public routes")
        for screen in expected:
            states = captured[screen]
            require(isinstance(expected[screen], list) and set(states) in ({"ready"}, SCREENS)
                    and sorted(states) == sorted(expected[screen]),
                    "missing screen state")
            for row in states.values():
                require(set(row) == {"rendered", "accessibility_name"}, "missing rendered text or name")
                for value in row.values():
                    check_copy(value)
        for channel in ("distribution", "assembled_response"):
            check_copy(observations[channel][platform])


def main():
    deployment = read("T-OP-11/deployment.json")
    commit = release(deployment)["commit"]
    require(subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=ROOT,
                           capture_output=True).returncode == 0, "unknown candidate commit")
    daily(deployment, read("T-OP-07/days.json"), datetime.now(KST).date())
    surfaces(deployment, read("T-OP-07/surfaces.json"))
    print("Offline evidence consistency only. Deployment and completeness still require review.")


if __name__ == "__main__":
    try:
        main()
    except Blocked as exc:
        raise SystemExit(f"rehearsal preflight blocked: {exc}")
    except (KeyError, ValueError, TypeError, OSError, AttributeError, OverflowError) as exc:
        raise SystemExit(f"rehearsal preflight blocked ({type(exc).__name__})")
