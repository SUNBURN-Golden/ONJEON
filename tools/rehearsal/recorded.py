"""Acceptance checks over redacted rehearsal records. No network or deployment."""
from datetime import date, datetime, time
import hashlib
import html
import json
import math
import os
import re
import subprocess
import unicodedata

from . import preflight as p


def instant(value):
    p.require(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", value),
        "need an observation timestamp with time zone")
    ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    p.require(ts.tzinfo is not None and ts <= datetime.now(p.KST), "invalid observation time")
    return ts


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    result = subprocess.run(
        ["git", *args], cwd=p.ROOT, capture_output=True,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"},
    )
    p.require(result.returncode == 0, "missing candidate, decision or source history")
    return result.stdout


def check_metadata(obj):
    """Never treat a fixture, dry run, preview or local server as a deployment."""
    if isinstance(obj, float):
        p.require(math.isfinite(obj), "nonfinite measurement")
    if isinstance(obj, dict):
        for key, expected in (("environment", "rehearsal"), ("origin", "pipeline"),
                              ("mock", False), ("fixture_only", False), ("dry_run", False),
                              ("local", False), ("simulated_deployment", False)):
            if key in obj:
                p.require(type(obj[key]) is type(expected) and obj[key] == expected,
                          "non-rehearsal metadata")
        p.require(obj.get("publication_state") != "fixture_only"
                  and obj.get("profile") not in ("fixture", "mock", "local", "test", "preview"),
                  "local or fixture-only observations")
        for value in obj.values():
            check_metadata(value)
    elif isinstance(obj, list):
        for item in obj:
            check_metadata(item)


def deployment_id(value):
    p.require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]+", value)
              and not re.search(r"(?:^|[_.:-])(local|localhost|mock|fixture|test|preview|synthetic|loopback)(?:$|[_.:-])",
                                value, re.I), "invalid deployment ID")
    return value


def pinned(path, digest):
    p.require(path.is_file() and path.resolve() == path, "missing or indirect observation")
    data = path.read_bytes()
    p.require(sha256(data) == digest, "reviewed observation hash mismatch")
    document = json.loads(data, object_pairs_hook=p.fields)
    check_metadata(document)
    return document


def observation(task, name):
    # File names are constants in the adapter. Never follow an evidence-supplied path.
    path = p.EVIDENCE / task / name
    p.require(path.is_file(), f"missing {task}/{name}")
    audit = p.read(f"{task}/audit.json")
    check_metadata(audit)
    p.require(audit["task"] == task and audit["environment"] == "rehearsal"
              and audit["origin"] == "pipeline" and audit["verdict"] == "pass",
              "missing reviewed rehearsal record")
    deployment_id(audit["deployment_id"])
    instant(audit["reviewed_at"])
    return pinned(path, audit["sha256"][name]), audit


def check_decision(audit, commit):
    # DEC-D-03 itself only authorized local work and deferred staging until after S2.
    ref = audit["decision_ref"]
    p.require(isinstance(ref, str) and re.fullmatch(r"DEC-[A-Za-z0-9-]+", ref)
              and ref != "DEC-D-03", "missing D-03 follow-up decision")
    decision = git("cat-file", "blob", f"{commit}:docs/decisions/{ref}.md")
    text = decision.decode()
    # A follow-up needs an explicit owner disposition. Narrative mentions
    # (including a refusal or a quotation) confer no staging authority.
    rows = re.findall(r"^\|[ \t]*(decision_id|scope|decision|decided_by)[ \t]*\|([^|\n]+)\|[ \t]*$", text, re.M | re.I)
    expected = {"decision_id": ref, "scope": "DEC-D-03 rehearsal",
                "decision": "approved", "decided_by": "owner"}
    p.require(sha256(decision) == audit["decision_sha256"] and len(rows) == len(expected)
              and len([line for line in text.splitlines() if line.strip()]) == len(rows)
              and {key.lower(): value.strip() for key, value in rows} == expected,
              "missing explicit owner approval for D-03 rehearsal")


def deployment():
    doc, audit = observation("T-OP-11", "deployment.json")
    identity = p.release(doc)
    candidate = identity["commit"]
    p.require(doc["origin"] == "pipeline" and doc["deployment_id"] == audit["deployment_id"]
              and doc["web"]["runtime"] == "next" and doc["mobile"]["runtime"] == "installed_app",
              "need deployed Next and installed Flutter app observations")
    p.require(all(type(doc["smoke"][route]) is int for route in ("/", "/coverage")), "invalid HTTP status")
    p.require(all(digest not in (sha256(b""), "0" * 64) for digest in identity["artifacts"].values()),
              "empty build digest")
    p.require(instant(doc["deployed_at"]) <= instant(audit["reviewed_at"]), "review predates deployment")
    git("merge-base", "--is-ancestor", candidate, "HEAD")
    git("cat-file", "-e", doc["rollback"]["restored"] + "^{commit}")
    check_decision(audit, candidate)
    return doc


def observed_run(name):
    record, audit = observation("T-OP-07", name)
    doc = deployment()
    reviewed = instant(audit["reviewed_at"])
    p.require(audit["deployment_id"] == doc["deployment_id"] and instant(doc["deployed_at"]) <= reviewed,
              "wrong deployment or early rehearsal review")
    return doc, record, reviewed


def operating_days():
    doc, rows, reviewed = observed_run("days.json")
    start = date.fromisoformat(doc["first_full_day_kst"])
    p.require(instant(doc["deployed_at"]) <= datetime.combine(start, time.min, p.KST),
              "first observation predates deployment")
    # Whole days must have elapsed at the time of independent review.
    p.daily(doc, rows, reviewed.astimezone(p.KST).date())
    return rows


def inventory(commit):
    """Find the minimum public route inventory at the deployed source revision."""
    prefix = "apps/web/app/(public)/"
    files = git("ls-tree", "-r", "--name-only", "-z", commit, "--", prefix).decode().split("\0")
    web = {"/" + path[len(prefix):-len("page.tsx")].rstrip("/")
           for path in files if path.startswith(prefix) and path.endswith("/page.tsx")}
    routes = git("cat-file", "blob", f"{commit}:apps/mobile/lib/app/routes.dart").decode()
    mobile = set(re.findall(r"""static\s+const\s+\w+\s*=\s*['"](/[^'"]+)['"]""", routes))
    p.require({"/", "/coverage"} <= web and {"/home", "/entry"} <= mobile, "unknown release routes")
    return {"web": web, "mobile": mobile}


def visible(text):
    # Whitespace, format controls and escaped whitespace cannot stand in for
    # rendered release copy or an accessibility name.
    text = p.COPY["UNICODE_ESCAPE"].sub(p.COPY["decode_escape"], html.unescape(text))
    text = p.COPY["WHITESPACE_ESCAPE"].sub(" ", text)
    return any(unicodedata.category(char)[0] not in {"C", "Z", "M"} for char in text)


def check_routes(captures, routes):
    for platform, paths in routes.items():
        p.require(paths <= set(captures[platform]), "public route missing from rendered observations")
        for states in captures[platform].values():
            for row in states.values():
                p.require(all(visible(value) for value in row.values()), "empty rendered state")
    # A manifest which removes the same screen from both lists must still fail.
    # Seven non-ready states are required on data screens (Part 3 §44.2).
    for path in routes["mobile"] - {"/entry"}:
        p.require(set(captures["mobile"][path]) == p.SCREENS, "missing mobile data-screen states")
    for channel in ("distribution", "assembled_response"):
        values = captures[channel]
        p.require(set(values) == {"web", "mobile"} and all(visible(text) for text in values.values()),
                  "incomplete copy channel")


def rendered():
    doc, captures, _ = observed_run("surfaces.json")
    p.surfaces(doc, captures)
    check_routes(captures, inventory(doc["commit"]))
    return captures
