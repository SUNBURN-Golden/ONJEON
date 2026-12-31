"""Synthetic process transport -> disposable private PostgreSQL -> deletion trigger."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def document():
    text = "BT /F 10 Tf 40 700 Td 20 TL\n"
    for item in ("product=demo", "code=alpha", "date=2024-08-19", "insured_amount_krw=470021"):
        text += f"({item}) Tj T*\n"
    text += "ET\n"
    pdf = "%PDF-1.4\n"
    offsets = []
    for body in (
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font "
        "<< /F 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
        f"<< /Length {len(text)} >>\nstream\n{text}endstream",
    ):
        offsets.append(len(pdf))
        pdf += f"{len(offsets)} 0 obj\n{body}\nendobj\n"
    return (pdf + "xref\n0 6\n0000000000 65535 f \n"
            + "".join(f"{offset:010} 00000 n \n" for offset in offsets)
            + f"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{len(pdf)}\n%%EOF\n")


def sql(statement, *, rejected=False):
    env = {"PATH": os.environ["PATH"], "PGHOST": sys.argv[2], "PGDATABASE": "synthetic_private",
           "PGUSER": "synthetic_personal", "LC_ALL": "C"}
    result = subprocess.run(["psql", "-XqAt", "-v", "ON_ERROR_STOP=1"], env=env,
                            input=statement, capture_output=True, text=True)
    if rejected:
        if result.returncode == 0 or "ONJ-PS-S-031" not in result.stderr:
            raise RuntimeError("missing private late-write guard")
    elif result.returncode:
        raise RuntimeError("private database query failed")
    return result.stdout.strip()


def cli(child):
    def call(method, path, body=None, *, status=200, **parts):
        child.stdin.write(json.dumps(dict(method=method, path="/v1/" + path, body=body, **parts)) + "\n")
        child.stdin.flush()
        reply = json.loads(child.stdout.readline())
        if reply["status"] != status or reply["headers"]["Cache-Control"] != "private, no-store":
            raise RuntimeError("unexpected personal response")
        return reply["body"]

    for purpose in ("service_required", "document_processing"):
        call("POST", "consents", {"purpose": purpose, "version": "v1"})
    profile = call("POST", "profiles", {"relation_label": "self"})["profile_id"]
    pdf = document()
    key = call("POST", "policy-imports", {"profile_id": profile, "idempotency_key": "synthetic"},
               pdf_ascii=pdf)["upload_id"]
    details = call("GET", "policy-imports/" + key)
    if call("GET", "me/export")["contracts"] or len(details["extracted"]) != 4:
        raise RuntimeError("confirmation boundary broken")
    fields = [dict(field=f["field"], confirmed_value=f["read_value"], edited=False)
              for f in details["extracted"]]
    call("POST", "policy-imports/" + key + "/confirm", {"fields": fields})
    snapshot, = call("GET", "me/export")["contracts"]
    if snapshot["person_id"] != profile or snapshot["upload_id"] != key:
        raise RuntimeError("account mismatch")
    # Only hex is interpolated, and the synthetic record travels on stdin.
    payload = json.dumps(snapshot).encode().hex()
    row = f"select convert_from(decode('{payload}', 'hex'), 'UTF8')::jsonb as c"
    value = sql(f"""
        begin;
        insert into personal.profile(person_id) select c->>'person_id' from ({row}) s;
        insert into personal.upload(id, person_id, received_at, byte_length, sha256, storage_ref, state)
          select c->>'upload_id', c->>'person_id', now(), {len(pdf)}, '{hashlib.sha256(pdf.encode()).hexdigest()}',
            'synthetic-discarded', 'discarded' from ({row}) s;
        insert into personal.contract_snapshot(id,person_id,upload_id,release_id,sales_config_id,
            version_match,applied_editions,components,sensitivity,user_confirmed_at)
          select c->>'id', c->>'person_id', c->>'upload_id', c#>>'{{sales_config_ref,release_id}}',
            c#>>'{{sales_config_ref,sc_id}}', c#>>'{{sales_config_ref,match}}', c->'applied_editions',
            c->'components', c->>'sensitivity', (c->>'user_confirmed_at')::timestamptz from ({row}) s;
        commit;
        select components#>>'{{0,insured_amount_krw}}' from personal.contract_snapshot;
    """)
    if value != "470021":
        raise RuntimeError("snapshot round trip failed")
    job = call("DELETE", "me/data")
    status = call("GET", "me/deletion-jobs/" + job["deletion_job_id"])
    if [p["state"] for p in status["steps"]] != ["done"] * 6:
        raise RuntimeError("deletion incomplete")
    call("GET", "me/export", status=403)
    call("POST", "profiles", {"relation_label": "self"}, status=409)
    sql("""insert into personal.deletion_job(id,person_id,requested_at,steps)
             select 'del:01BX5ZZKBKACTAV9WEVGEMMVRY', person_id, now(), '[]'::jsonb from personal.profile;""")
    sql("update personal.contract_snapshot set components=components;", rejected=True)
    sql("""delete from personal.contract_snapshot;
           delete from personal.upload;
           delete from personal.profile;""")
    if sql("select count(*) from personal.deletion_job;") != "1":
        raise RuntimeError("tombstone was not preserved")


if __name__ == "__main__":
    if not Path(sys.argv[2]).is_dir() or not Path(sys.argv[2]).name.startswith("onjeon-personal."):
        raise SystemExit("requires disposable socket from test_isolation.sh")
    with subprocess.Popen([sys.argv[1], "--synthetic"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, env={"PATH": "/usr/bin:/bin"}) as child:
        try:
            cli(child)
        finally:
            child.stdin.close()
        if child.wait(timeout=10) or child.stderr.read():
            raise SystemExit("unexpected process output or failure")
    print("PASS synthetic PDF, isolated session, persisted snapshot, deletion ledger, late-write rejection")
