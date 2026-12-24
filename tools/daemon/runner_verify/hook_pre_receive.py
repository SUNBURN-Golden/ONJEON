"""Receive hooks of the verification remote (stand-in for a Git host's protected branch and its
short-lived push credentials). Runs inside `git receive-pack`; the pusher's credential arrives in RV_PUSH_CREDENTIAL.

Rules, in this order, for every ref a push updates:
  1. protected branches (main, release/*) accept no push at all           -> RV-REJECT protected_branch
  2. only refs/heads/task/T-MOCK-* are writable                           -> RV-REJECT ref_not_allowed
  3. the credential must be known, not revoked, not expired, of a name
     that may write, and issued for the task the branch belongs to        -> RV-REJECT permission_denied |
                                                                             credential_revoked | credential_expired |
                                                                             scope_mismatch
  4. builder writes require their current, active, unexpired lease and its ref -> RV-REJECT lease_unavailable |
                                                                             lease_not_current_or_not_active |
                                                                             lease_expired | scope_mismatch
     (preserve credentials are the daemon's separate handoff authority)
The proc-receive hook repeats authorization before preparing the ref transaction and again before
sending commit. It holds the task's lease fence through the ref update. Every ingress decision and
late rejection is appended to rv/push_log.jsonl.
"""
from contextlib import ExitStack
import fcntl
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from daemon.runner_verify.common import lease_fence, read_json, token_fence  # noqa: E402

GIT_DIR = os.environ.get("GIT_DIR", ".")
RV = os.path.join(GIT_DIR, "rv")
WRITERS = {"builder_write_credential", "preserve_credential"}
PROTECTED = (re.compile(r"^refs/heads/main$"), re.compile(r"^refs/heads/release/"))
WRITABLE = re.compile(r"^refs/heads/task/(T-MOCK-[A-Za-z0-9_-]+)-a\d+$")
ZERO_OID = "0" * 40


def append(name, record):
    fd = os.open(os.path.join(RV, name), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, (json.dumps(record, sort_keys=True) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


def credential_state(token):
    """Replay rv/tokens.jsonl: the entry of this token with its revocation, or None if it was never issued."""
    if not token:
        return None
    sha = hashlib.sha256(token.encode()).hexdigest()
    entry = None
    try:
        with open(os.path.join(RV, "tokens.jsonl"), encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                if rec.get("token_sha") != sha:
                    continue
                if rec["op"] == "issue":
                    entry = dict(rec, revoked_ns=None)
                elif rec["op"] == "revoke" and entry is not None:
                    entry["revoked_ns"] = rec["ts_ns"]
    except FileNotFoundError:
        return None
    return entry


def control(name):
    """Test controls placed next to the registry by the harness: a reason that rejects every push, and extra
    protected ref patterns (a remote that refuses the daemon's push)."""
    try:
        with open(os.path.join(RV, name), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return None


def lease_rejection(entry, ref):
    """Read committed lease authority and pending revocations without taking the global store lock."""
    builder = entry["name"] == "builder_write_credential"
    if not builder and not entry.get("lease_store"):
        return None
    try:
        snapshot = read_json(entry["lease_store"], {})
        pending = snapshot.get("pending_lease_cleanup", {}).get(entry["task_id"], [])
        if any(item.get("credential") == entry["name"] and item["lease_id"] in (None, entry["lease_id"])
               for item in pending):
            return "credential_revoked"
        if not builder:
            return None  # The daemon's preserve credential can outlive the builder's lease.
        lease = snapshot["tasks"][entry["task_id"]]["lease_record"]
        offset = 0.0
        try:
            with open(entry["lease_clock"], encoding="utf-8") as f:
                offset = float(json.load(f).get("offset", 0.0))
        except FileNotFoundError:
            pass  # ClockFile also uses offset 0 until the first clock advance.
        if not isinstance(lease, dict) or not math.isfinite(offset):
            return "lease_unavailable"
        if lease.get("lease_id") != entry["lease_id"] or lease.get("status") != "active":
            return "lease_not_current_or_not_active"
        if ref != "refs/heads/" + lease["branch"]:
            return "scope_mismatch"
        expires = lease["expires_at"]
        if type(expires) not in (int, float) or not math.isfinite(expires):
            return "lease_unavailable"
        if expires <= int(time.time() + offset):
            return "lease_expired"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return "lease_unavailable"
    return None


def decide(ref, token):
    forced = control("force_reject")
    if forced:
        return "rejected", forced["reason"], None
    for pat in PROTECTED:
        if pat.search(ref):
            return "rejected", "protected_branch", None
    for pattern in control("extra_protected.json") or []:
        if re.search(pattern, ref):
            return "rejected", "protected_branch", None
    m = WRITABLE.match(ref)
    if not m:
        return "rejected", "ref_not_allowed", None
    entry = credential_state(token)
    if entry is None:
        return "rejected", "permission_denied", None
    if entry["revoked_ns"] is not None:
        return "rejected", "credential_revoked", entry
    if entry["expires_ns"] <= time.time_ns():
        return "rejected", "credential_expired", entry
    if entry["name"] not in WRITERS or entry["task_id"] != m.group(1):
        return "rejected", "scope_mismatch", entry
    reason = lease_rejection(entry, ref)
    if reason:
        return "rejected", reason, entry
    return "accepted", "ok", entry


def log_decision(event, command, decision, reason, entry):
    old, new, ref = command
    append("push_log.jsonl", {
        "ts_ns": time.time_ns(), "event": event, "ref": ref, "old": old, "new": new,
        "decision": decision, "reason": reason, "client": os.environ.get("RV_PUSH_CLIENT", ""),
        "credential_name": (entry or {}).get("name"), "task_id": (entry or {}).get("task_id"),
        "lease_id": (entry or {}).get("lease_id")})


def read_packet():
    stream = sys.stdin.buffer
    length = int(stream.read(4), 16)
    if length == 0:
        return None
    if length < 4:
        raise ValueError("invalid proc-receive packet length")
    data = stream.read(length - 4)
    if len(data) != length - 4:
        raise ValueError("truncated proc-receive packet")
    return data


def send_packets(lines):
    stream = sys.stdout.buffer
    for line in lines:
        data = line.encode()
        stream.write(f"{len(data) + 4:04x}".encode() + data)
    stream.write(b"0000")
    stream.flush()


def ref_update_rejection(commands, token):
    for command in commands:
        decision, reason, entry = decide(command[2], token)
        if decision == "rejected":
            return command, reason, entry
    return None


def update_refs(commands, token):
    """Run the receiver's ref CAS. Object checks run before the fence, with the old OID pinned by Git."""
    for old, new, _ in commands:
        if new == ZERO_OID:
            return "deletion denied"
        if old != ZERO_OID and subprocess.run(["git", "merge-base", "--is-ancestor", old, new]).returncode:
            return "non-fast-forward"

    entry = credential_state(token)
    with ExitStack() as locks:
        fds = ()
        if entry and entry.get("lease_store"):
            fds = locks.enter_context(lease_fence(Path(entry["lease_store"]).parent, entry["task_id"]))
        if entry:
            fds += (locks.enter_context(token_fence(RV, entry["token_sha"])),)
        rejection = ref_update_rejection(commands, token)
        if rejection is None:
            updates = "".join(f"update {ref} {new} {old}\n" for old, new, ref in commands)
            # Git keeps the fences if the hook is interrupted and aborts on EOF before an explicit commit.
            try:
                with subprocess.Popen(["git", "update-ref", "--no-deref", "--stdin"], text=True,
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, pass_fds=fds) as git:
                    git.stdin.write(f"start\n{updates}prepare\n")
                    git.stdin.flush()
                    if git.stdout.readline() != "start: ok\n" or git.stdout.readline() != "prepare: ok\n":
                        return "ref update failed"
                    # Preparing can block in Git's ref locks or hooks long enough for time-based authority to expire.
                    rejection = ref_update_rejection(commands, token)
                    git.communicate("commit\n" if rejection is None else "abort\n")
            except BrokenPipeError:
                return "ref update failed"
            if rejection is None:
                return "ref update failed" if git.returncode else None
        command, reason, current = rejection
        log_decision("ref_commit", command, "rejected", reason, current)
        sys.stderr.write(f"RV-REJECT {reason}\n")
        return reason


def proc_receive(token):
    version, _, features = read_packet().strip().partition(b"\0")
    if version != b"version=1":
        raise ValueError("unsupported proc-receive protocol")
    if read_packet() is not None:
        raise ValueError("missing proc-receive version flush")
    atomic = b"atomic" in features.split()
    send_packets(["version=1\0atomic\n" if atomic else "version=1\n"])
    commands = []
    while (data := read_packet()) is not None:
        old, new, ref = data.decode().split()
        if not re.fullmatch(r"[0-9a-f]{40}", old) or not re.fullmatch(r"[0-9a-f]{40}", new):
            raise ValueError("invalid proc-receive object ID")
        commands.append((old, new, ref))
    batches = [commands] if atomic else [[command] for command in commands]
    replies = []
    for batch in batches:
        reason = update_refs(batch, token)
        for _, _, ref in batch:
            replies.append(f"ng {ref} {reason}\n" if reason else f"ok {ref}\n")
    send_packets(replies)
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "pre"
    token = os.environ.get("RV_PUSH_CREDENTIAL", "")
    if mode == "commit":
        return proc_receive(token)
    lines = [ln.split() for ln in sys.stdin.read().splitlines() if ln.strip()]
    if mode == "post":
        for old, new, ref in lines:
            append("push_log.jsonl", {"ts_ns": time.time_ns(), "event": "applied", "ref": ref, "old": old, "new": new,
                                       "pid": os.getppid()})
        return 0
    rejected = None
    for old, new, ref in lines:
        decision, reason, entry = decide(ref, token)
        log_decision("pre_receive", (old, new, ref), decision, reason, entry)
        if decision == "rejected" and rejected is None:
            rejected = reason
    if rejected:
        sys.stderr.write(f"RV-REJECT {rejected}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
