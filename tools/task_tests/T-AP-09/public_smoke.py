"""Exercise the built S1 loopback server with public assumptions only."""

import http.client
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]


def run():
    server = subprocess.Popen(
        [ROOT / "target/debug/onjeon-api", ROOT / "docs/gates/s1/mock/release.json"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        url = urlsplit(server.stdout.readline().strip())
        if url.hostname != "127.0.0.1" or not url.port:
            raise RuntimeError("S1 loopback origin missing")
        for name, status, assumptions, outcome in [
            ("covered", "confirmed", {"covered": True}, "keep"),
            ("funded", "none_declared", {"can_self_fund": True}, "no_add"),
            ("incomplete", "confirmed", {"covered": False}, "hold"),
            ("review", "none_declared", {"can_self_fund": False}, "review_add"),
        ]:
            payload = {
                "idempotency_key": name,
                "concerns": ["accident"],
                "holdings_status": status,
                "explicit_assumptions": assumptions,
            }
            connection = http.client.HTTPConnection(url.hostname, url.port, timeout=5)
            try:
                connection.request(
                    "POST", "/v1/need-assessments", json.dumps(payload),
                    {"Content-Type": "application/json"},
                )
                response = connection.getresponse()
                doc = json.load(response)
                if response.status != 200 or response.getheader("cache-control") != "no-store":
                    raise AssertionError("expected non-cacheable success")
                if doc["verdict"] != outcome or not doc["reasons"] or "criteria_release_id" in doc:
                    raise AssertionError("unexpected verdict or unapproved criteria")
                kinds = [r["statement_kind"] for r in doc["reasons"]]
                if not set(kinds) <= {"fact", "user_assumption", "unknown"}:
                    raise AssertionError("unexpected basis")
                if len(doc["decisive_inputs"]) != int(outcome == "hold"):
                    raise AssertionError("unexpected decisive input count")
                print("public need PASS", name, outcome, ", ".join(kinds))
            finally:
                connection.close()
    finally:
        server.terminate()
        server.wait(timeout=5)


if __name__ == "__main__":
    run()
