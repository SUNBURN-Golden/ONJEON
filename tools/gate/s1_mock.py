"""Replay S1(a). No external providers, deployment credentials or remote HTTP."""
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, ProxyHandler, build_opener
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from s1_source import source_pdf, QUOTE

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve() / "debug"
HTTP = build_opener(ProxyHandler({}))


def require(value, problem):
    if not value:
        raise RuntimeError(problem)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


@contextmanager
def server(path, *flags):
    process = subprocess.Popen([BIN / "onjeon-api", path, *flags], stdout=subprocess.PIPE, text=True)
    try:
        base = process.stdout.readline().strip()
        require(base.startswith("http://127.0.0.1:") and base.removeprefix("http://127.0.0.1:").isdigit(), "expected loopback listener")
        yield base
    finally:
        process.terminate()
        process.wait(timeout=10)


def fetch(base, path, body=None, status=200):
    data = None if body is None else json.dumps(body).encode()
    request = Request(base + path, data, {"Content-Type": "application/json"})
    try:
        res = HTTP.open(request, timeout=8)
    except HTTPError as exc:
        res = exc
    with res:
        require(res.status == status, f"{path}: expected {status}, received {res.status}")
        if path.startswith("/personal/") or data:
            require(res.headers["Cache-Control"] == "no-store", "cache policy")
        return json.load(res)


def validate_source(e):
    data = source_pdf()
    raw = e["raw"]
    clause = e["clause"]
    require(sha(data) == raw["sha256"] == e["observation"]["sha256"] and
            len(data) == raw["bytes"] == e["observation"]["bytes"], "synthetic source changed")
    page = str(clause["page"])
    bbox = subprocess.check_output(["pdftotext", "-f", page, "-l", page, "-bbox", "-", "-"], input=data)
    words = ElementTree.fromstring(bbox).findall(".//{*}word")
    require(" ".join(w.text for w in words) == QUOTE == clause["quote"], "synthetic text changed")
    x0, y0, x1, y1 = clause["bbox"]
    for item in words:
        x, y, u, v = [float(item.attrib[key]) for key in ("xMin", "yMin", "xMax", "yMax")]
        require(x0 <= x < u <= x1 and y0 <= y < v <= y1, "text outside source coordinates")
    return len(words)


def screen(base, out):
    env = dict(os.environ, ONJEON_API_URL=base, ONJEON_CAPTURE_DIR=str(out))
    run = subprocess.run(["flutter", "test", "--no-pub", "test/live_coverage_test.dart", "--reporter", "expanded"],
                         cwd=ROOT / "apps/mobile", env=env, timeout=150, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    lines = [line for line in run.stdout.splitlines() if line.startswith("screen-evidence-chain PASS")]
    if run.returncode or len(lines) != 1:
        raise RuntimeError(run.stdout)
    need = "need-verdict PASS · keep no_add hold review_add"
    require(need in run.stdout, "missing four need verdicts")
    (out / "need.log").write_text(need + "\n", encoding="utf-8")
    for name in ["conditions", "coverage", "comparison", "scenario", "evidence", "need"]:
        require((out / (name + ".png")).read_bytes().startswith(b"\x89PNG"), "missing screen")
    (out / "screen.log").write_text(lines[0] + "\n", encoding="utf-8")
    return lines[0]


def run(out):
    subprocess.run([BIN / "s1-release", out], check=True)
    release_file = out / "release.json"
    release = json.loads(release_file.read_bytes())
    audit = json.loads((out / "audit.json").read_bytes())
    shadow = json.loads((out / "shadow.json").read_bytes())
    require(shadow == {"cases": 5, "differences": [], "unexplained_count": 0}, "shadow differences")
    require(release["environment"] == audit["environment"] == "test" and audit["service_rejected"] is True,
            "unsafe release")
    families = ["mock-a", "mock-b"]
    for decision in audit["decisions"]:
        require(decision["environment"] == "test" and decision["outcome"] == "accepted"
                and sorted(decision["provider_family_labels"]) == families
                and decision["audit_log_sha256"] == release["decision_hashes"][decision["id"]], "review linkage")
    e = release["evidence"]
    def record_hash(value):
        return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())

    records = {record_hash(r): r for r in audit["review_records"]}
    require(release["review_decisions"] == audit["decisions"]
            and release["review_records"] == audit["review_records"][:-1], "frozen reviews")
    for assertion in e["assertions"]:
        record = records[release["decision_hashes"][assertion["review_decision_id"]]]
        require(record["assertion_sha256"] == record_hash(assertion)
                and record["clause_sha256"] == record_hash(e["clause"]), "reviewed evidence mismatch")
    n_words = validate_source(e)
    manifest = release["manifest"]
    rule = json.loads(release["rule_file"])
    require(sha(release["rule_file"].encode()) == manifest["rule_files"]["rules/fixed-accident.json"],
            "rule hash")
    cov, ref = e["coverage"], e["clause"]["id"]
    cover_path = "/v1/coverages/" + quote(cov, safe="")
    evidence_path = "/v1/evidence/" + quote(ref, safe="")
    scenario = "/v1/scenarios"
    request = {"cov_id": cov, "idempotency_key": "probe", "facts": {"accident": True, "excluded": False}}
    with server(release_file) as base:
        fetch(base, "/personal/disabled", status=404)
        cover = fetch(base, cover_path)
        source = fetch(base, evidence_path)
        payment = fetch(base, scenario, request)
        require(fetch(base, scenario, request) == payment and fetch(base, "/health")["engine_calls"] == 1,
                "idempotency")
        fetch(base, scenario, dict(request, facts={}), 409)
        bad = fetch(base, scenario, dict(request, facts={"accident": "yes"}), 400)
        require(bad["code"] == "ONJ-AP-V-001", "unknown value")
        missing = fetch(base, scenario, dict(request, facts={}, idempotency_key="missing"))
        excluded = fetch(base, scenario, dict(request, facts={"accident": True, "excluded": True}, idempotency_key="excluded"))
        require(missing["display_status"] == "input_missing" and missing["evaluation"]["missing_inputs"]
                and not missing["explain"]["amounts"] and excluded["display_status"] == "not_applicable"
                and not excluded["explain"]["amounts"], "undetermined / excluded")
        require(all(item["release_id"] == manifest["release_id"] for item in (cover, source, payment, rule)), "release mix")
        require(source["ref"] == ref and source["quote_shown"] and QUOTE in source["chain"][0]["display"]
                and [s["ref"] for s in source["chain"]] ==
                [ref, e["segment"]["id"], e["edition"]["id"], e["raw"]["id"], e["observation"]["id"]],
                "broken chain")
        amount = cover["layers"][0]["lines"][0]["amounts"][0]
        require(amount["source"] == ref and ref in rule["evidence_refs"] == payment["evaluation"]["evidence_refs"]
                and amount["krw"] == payment["explain"]["amounts"][0]["krw"] ==
                payment["evaluation"]["payout"]["amount"]["krw"] == 5_000_000, "source or payout mismatch")
        trace = screen(base, out)
    with server(release_file, "--no-quote") as base:
        hidden = fetch(base, evidence_path)
        require(not hidden["quote_shown"] and QUOTE not in str(hidden), "D-12 off")
    held = audit["held_decision"]
    require(held["environment"] == "test" and held["outcome"] == "hold"
            and audit["held_assertion"]["review_status"] == "hold", "missing held input")
    with server(release_file, "--held-review", out / "audit.json") as base:
        blocked = fetch(base, scenario, request)
        gap = fetch(base, "/v1/gaps")["items"][0]
        require(gap["gap_id"] in blocked["remaining_gaps"] and gap["task_state"] == "pending_review",
                "missing public acquisition state")
        calls = fetch(base, "/health")["engine_calls"]
        require(not calls and "evaluation" not in blocked and blocked["blocked_by"] and blocked["remaining_gaps"]
                and blocked["display_status"] == "hold", "held evaluation")
    with tempfile.TemporaryDirectory() as tmp:
        broken = Path(tmp) / "broken.json"
        release["evidence"]["clause"]["bbox"] = []
        write(broken, release)
        with server(broken) as base:
            response = fetch(base, cover_path)
            require(response["display_status"] == "data_missing" and "krw" not in str(response)
                    and "evaluation" not in fetch(base, scenario, request) and not fetch(base, "/health")["engine_calls"],
                    "missing coordinates must suppress payment")
    write(out / "api.json", dict(coverage=cover, scenario=payment, evidence=source, blocked=blocked))
    write(out / "report.json", dict(
        task="T-OP-10", environment="test", status="pass", provider_families=families,
        release_id=manifest["release_id"], content_sha256=manifest["content_sha256"],
        clause=ref, words_in_box=n_words, held_engine_calls=calls, shadow_reports=1,
        shadow_basis="first test release: candidate vs serialized rule", service_rejected=audit["service_rejected"],
        screen_trace=trace, command="bash tools/gate/s1_mock.sh",
        sha256={p.name: sha(p.read_bytes()) for p in out.iterdir()}))
    print(trace)
    print("T-OP-10 PASS environment=test held_engine_calls=0 shadow_reports=1 service_rejected=true")


if __name__ == "__main__":
    (ROOT / "target").mkdir(exist_ok=True)
    run(Path(tempfile.mkdtemp(prefix="s1-mock-", dir=ROOT / "target")))
