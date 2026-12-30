"""accept_envelope and fenced_write: ordered checks, then the noop kinds (late, duplicate, invalid) or the
event transition. The checks, their fail keys and the on_fail table are all read from core_contract.operations."""
import re

from . import effects, envelope_validator as ev, observation, recovery, secret_scan, transition_engine, usage
from .ports import SpecGap

_SCANNED = ("result", "signal", "heartbeat")  # secret_patterns.scan[result_envelope].target
_SHA40 = re.compile(r"[0-9a-f]{40}")


def secret_scan_after(rules):
    """Resolve the scan's ordered-check boundary; a missing/ambiguous anchor must not skip scanning."""
    anchor = secret_scan.scan_spec(rules, "result_envelope").get("after_check")
    checks = rules.get("core_contract.operations.accept_envelope.checks_in_order")
    if not isinstance(anchor, str) or sum(c["id"] == anchor for c in checks) != 1:
        raise SpecGap("result_envelope.after_check must name exactly one accept_envelope check")
    return anchor


def event_for(core, msg_type, envelope, task_id=None):
    if msg_type == "result":
        return observation.result_event(core, task_id or envelope.get("task_id"), envelope)
    return msg_type


def _report(core, d, task_id, on_fail, envelope, check_id, fkey):
    """Apply one on_fail entry: a noop record (with an R code) or a transition event."""
    out = {"accepted": False, "noop": None, "return_code": None, "transition": None, "post": [], "reason": fkey}
    if "noop_event" in on_fail:
        core.rec.noop(d, task_id, on_fail["noop_event"], envelope_id=envelope.get("envelope_id"),
                      return_code=on_fail.get("return_code"), rejected_envelope=True, failed_check=check_id,
                      reason=fkey)
        out.update(noop=on_fail["noop_event"], return_code=on_fail.get("return_code"))
    else:
        res = transition_engine.apply_event(core, d, task_id, on_fail["transition_event"], {}, envelope=envelope)
        # A row's on_cond_fail can return the task through a different transition.
        if not res["applied"] and res["emitted"]:
            res, = res["emitted"]
        code = d["tasks"][task_id]["task_state"]["return_code"] if res["applied"] else None
        out.update(transition=res["transition"], post=res["post"], return_code=code, applied=res["applied"])
    return out


def _secret_check(core, d, task_id, msg_type, envelope):
    """scan[result_envelope]: after its named lease check, before inbox_seen, in the states it names. A match is
    secret_detected (R-10); the envelope is not marked seen and not processed further."""
    spec = secret_scan.scan_spec(core.rules, "result_envelope")
    if ev.envelope_type(core.rules, msg_type) not in _SCANNED or d["tasks"][task_id]["task_state"]["state"] not in spec["states"]:
        return None
    n = secret_scan.count_in(secret_scan.patterns(core.rules), envelope)
    if not n:
        return None
    event = core.rules.get("preserve_manifest.secret_patterns.on_match.event")
    res = transition_engine.apply_event(core, d, task_id, event, secret_scan.event_payload(core.rules, "result_envelope", n))
    return {"accepted": False, "noop": None, "return_code": None, "transition": res["transition"], "post": res["post"],
            "secret_detected": n}


def _receipt(core, d, task_id, name, envelope, *, record):
    """Return (receipt, rejection) after scope validation. An invalid report may only test the row."""
    res = transition_engine.apply_event(core, d, task_id, name, {}, envelope=envelope, record_receipt=record)
    if res.get("noop") is None:
        return None, {"accepted": False, "noop": None, "return_code": None, "transition": None, "post": [],
                      "reason": "receipt_not_allowed"}
    return res, None


def check_envelope(core, d, task_id, msg_type, envelope):
    """Run the ordered checks and record a rejection, without claiming an admissible envelope."""
    if msg_type == "result":
        # Both the preflight and the final transaction must see an elapsed stop before any result check.
        recovery.enforce_owner_stop(core, d, task_id)
    rules = core.rules
    t = d["tasks"][task_id]
    key = ev.dedup_key(rules, task_id, msg_type, envelope)
    missing = ev.missing_fields(rules, msg_type, envelope)
    view = ev.check_view(rules, msg_type, envelope)
    funcs = {
        "envelope.required": lambda _a: missing,
        "inbox_seen[key]": lambda _a: t["inbox_seen"].get(key),
    }
    ctx = core.ctx(d, task_id, envelope=view, funcs=funcs)
    spec = rules.get("core_contract.operations.accept_envelope")
    lease_checked = False
    failed = None
    for check in spec["checks_in_order"]:
        ok, _rec = ctx.predicate(check["pred"])
        if not ok:
            failed = check
            break
        if check["id"] == "lease_active_unexpired":
            lease_checked = True
        if check["id"] == core.envelope_secret_scan_after:
            found = _secret_check(core, d, task_id, msg_type, envelope)
            if found is not None:
                return found
    # Scope and body validation can cross the deadline. Check before claiming the
    # result or applying its failure, preserving earlier identity and duplicate checks.
    if msg_type == "result" and lease_checked and recovery.enforce_owner_stop(core, d, task_id):
        return _report(core, d, task_id, spec["on_fail"]["expired"], envelope, "lease_active_unexpired", "expired")
    if failed is None:
        return None
    fkey = failed["fail_key"]
    on_fail = spec["on_fail"][fkey]
    name = event_for(core, msg_type, envelope, task_id)
    if "transition_event" in on_fail and name in core.receipt_only_events:
        # A failed scope check may only transition the task while the receipt window is open.
        _, rejected = _receipt(core, d, task_id, name, envelope, record=False)
        if rejected is not None:
            return rejected
    return _report(core, d, task_id, on_fail, envelope, failed["id"], fkey)


def accept(core, d, task_id, msg_type, envelope):
    """Recheck against the state in the transaction that claims the envelope."""
    rejected = check_envelope(core, d, task_id, msg_type, envelope)
    if rejected is not None:
        return rejected
    name = event_for(core, msg_type, envelope, task_id)
    if msg_type == "result" and core._issues_lease(name):
        # Prepare before result accounting, which can consume a one-shot adapter failure.
        transition_engine.require_event_preparation(core, d, task_id, name, {}, envelope=envelope)
    out = {"accepted": True, "noop": None, "return_code": None, "transition": None, "post": []}
    res = None
    if name in core.receipt_only_events:
        res, rejected = _receipt(core, d, task_id, name, envelope, record=True)
        if rejected is not None:
            return rejected
    t = d["tasks"][task_id]
    key = ev.dedup_key(core.rules, task_id, msg_type, envelope)
    t["inbox_seen"][key] = {"first_seen_at": core.clock.now(), "lease_generation": envelope.get("lease_generation")}
    if msg_type == "result":
        usage.record_result(core, d, task_id, envelope)  # record_after_result: never stops anything
    if res is None:
        res = transition_engine.apply_event(core, d, task_id, name, {}, envelope=envelope)
    if res["transition"] and res["transition"][1] == "pr_open":
        observation.on_pr_opened(core, d, task_id, envelope)
    out["transition"] = res["transition"]
    out["post"] = res["post"]
    out["noop"] = res.get("noop")
    out["emitted"] = res.get("emitted", [])
    if res.get("guard_wait"):
        # engine._txn discards this transaction: inbox_seen, the usage writes and the counter are not kept
        out["guard_wait"] = dict(res["guard_wait"], envelope_id=envelope.get("envelope_id"))
    return out


def reject_without_envelope(core, d, task_id, event, on_reject):
    """core_contract.operations.handle_event.on_reject: an event that arrived without an envelope and is not on
    without_envelope. Recorded only (like an envelope with every required field missing); no transition."""
    core.rec.noop(d, task_id, on_reject["noop_event"], return_code=on_reject.get("return_code"),
                  reason=on_reject["reason"], event=event)
    return {"applied": False, "accepted": False, "noop": on_reject["noop_event"],
            "return_code": on_reject.get("return_code"), "transition": None, "post": [],
            "rejected": (on_reject["reason"], event)}


def push_refspec_valid(request, lease):
    """Validate the supplied SHA and recheck the bound branch against the current lease at dispatch."""
    if request.get("kind") != "push":
        return True
    sha, branch = request.get("sha"), request.get("branch")
    return (isinstance(sha, str) and _SHA40.fullmatch(sha) is not None
            and isinstance(branch, str) and bool(lease.get("branch")) and branch == lease["branch"])


def check_write(core, d, task_id, event, request, claimed=False):
    """Return the first failed check. Dispatch rechecks fencing, skipping only its already-claimed identity."""
    spec = core.rules.get("core_contract.operations.fenced_write")
    t = d["tasks"][task_id]
    key = ev.dedup_key(core.rules, task_id, event, request)
    funcs = {
        "request.required": lambda _a: ev.invalid_fields(request, spec["required_fields"]),
        "inbox_seen[key]": lambda _a: t["inbox_seen"].get(key),
        "push_refspec_valid": lambda _a: push_refspec_valid(request, t.get("lease_record") or {}),
    }
    ctx = core.ctx(d, task_id, envelope=request, funcs=funcs)
    for check in spec["checks"]:
        if claimed and check["id"] == "not_seen":
            continue
        ok, rec = ctx.predicate(check["pred"])
        if not ok:
            return check
    return None


def reject_write(core, d, task_id, request, check):
    spec = core.rules.get("core_contract.operations.fenced_write")
    out = _report(core, d, task_id, spec["on_fail"][check["fail_key"]], request, check["id"], check["fail_key"])
    out["written"] = False
    return out


def check_write_delivery(core, d, write, receiver_rejected_lease):
    task_id, request = write["task_id"], write["request"]
    check = check_write(core, d, task_id, write["event"], request, claimed=True)
    if receiver_rejected_lease and (check is None or check["fail_key"] != "late"):
        check = {"id": "receiver_lease", "fail_key": "late"}
    return reject_write(core, d, task_id, request, check) if check else {}


def fenced_write(core, d, task_id, event, kind, request):
    """Check and claim the request atomically; stage remote writes for after the store commit."""
    spec = core.rules.get("core_contract.operations.fenced_write")
    t = d["tasks"][task_id]
    # The event and the stored lease define the write's routing metadata.
    request = dict(request, kind=kind, via="daemon")
    if kind == "push":
        request["branch"] = (t["lease_record"] or {}).get("branch")
    failed = check_write(core, d, task_id, event, request)
    if failed:
        return reject_write(core, d, task_id, request, failed)
    key = ev.dedup_key(core.rules, task_id, event, request)
    t["inbox_seen"][key] = {"first_seen_at": core.clock.now(), "lease_generation": request["lease_generation"]}
    state = t["task_state"]["state"]
    out = {"accepted": True, "noop": None, "return_code": None, "transition": None, "post": [],
           "writes": [], "written": False}
    env = effects.Env(tr={"event": event, "from": state, "to": state}, payload=request, envelope=request, out=out)
    effects.run_effects(core, d, task_id, spec["on_pass"], env)
    return out
