"""Event dispatch over transitions[]: pick the row by from/event, evaluate cond and guard, apply side_effects.

Everything a row does comes from its own fields: cond, guard, side_effects (in order; order=before_cond
effects run before any cond of the event is looked at, once), return_code, on_cond_fail. A row with noop_event
records receipt without applying a transition. noop_rules are checked before row selection.
Receipt-only events need a matching row. Other events without a row become unmapped_condition (returned, R-03).
A lease guard that fails runs its own on_fail (lease_guards[].on_fail: wait, or emit_event, G48).
A failure that only waits is marked
`guard_wait` in the outcome when the row has no explicit on_cond_fail fallback; the caller's transaction is then
discarded (operations.issue_lease.on_guard_wait, engine._txn), so nothing the event wrote before the guard was looked at stays (audit2-daemon-guard-fail-partial-commit).

No caller names the destination: rows that share (from, event) are told apart by their cond (merged -> audit_queued /
done on impl_counter_incremented: event.docs_only, audit2-daemon-docs-pr-never-done).
"""
import json

from . import effects, lease as lease_mod, secret_scan
from .ports import PreconditionFailed, SpecGap


def _issue_reason(tr):
    for e in tr.get("side_effects", []):
        if e["id"] == "issue_lease":
            return (e.get("args") or {}).get("reason")
    return None


def row_for_issue(core, d, task_id, reason):
    """The row that issues a lease for `reason` out of the task's current state (for a direct issue_lease call)."""
    state = d["tasks"][task_id]["task_state"]["state"]
    for tr in core.rules.transitions:
        if tr["from"] == state and _issue_reason(tr) == reason:
            return tr
    return None


def _noop_rule(core, d, task_id, name, payload, envelope):
    for rule in core.rules.noop_rules:
        if rule["event"] != name:
            continue
        ctx = core.ctx(d, task_id, event=payload, envelope=envelope)
        ok, _ = ctx.all(rule.get("cond"))
        if ok:
            return rule
    return None


def require_event_preparation(core, d, task_id, name, payload, *, envelope=None):
    # The result preflight runs before apply_event. A matching noop rule takes precedence
    # over every lease-issuing row, just as it does during dispatch.
    if envelope is not None and _noop_rule(core, d, task_id, name, payload, envelope) is not None:
        return
    state = d["tasks"][task_id]["task_state"]["state"]
    for tr in core.rules.transitions:
        if tr["event"] == name and tr["from"] in (state, "*"):
            reason = _issue_reason(tr)
            if reason is not None and payload.get("reason") in (None, reason):
                core.require_lease_preparation(task_id)
                return


def _guard_on_fail(core, d, task_id, gr, out, event, tr, payload, envelope):
    """lease_guards[].on_fail of the guards that failed. emit_event runs only in its states and only when the
    guards it depends on passed; otherwise the row fallback runs, or the event waits."""
    state = d["tasks"][task_id]["task_state"]["state"]
    passed = {n for n, ok in gr.items if ok}
    for guard in core.rules.view["lease_guards"]:
        on_fail = guard.get("on_fail") or {}
        if guard["id"] not in gr.failed or on_fail.get("action") != "emit_event":
            continue
        if state not in on_fail["only_in_states"] or not set(on_fail["only_if_guards_passed"]) <= passed:
            continue
        payload = {}
        for k, v in on_fail["payload"].items():
            payload[k] = gr.missing_fields if v == guard["check_function"] + ".missing_fields" else v
        out["emitted"].append(apply_event(core, d, task_id, on_fail["event"], payload))
        return
    if _on_cond_fail(core, d, task_id, tr, payload, envelope, out):
        return
    out["guard_wait"] = {"event": event, "failed": gr.failed}  # every failed guard waits: nothing of this event may be kept


def _on_cond_fail(core, d, task_id, tr, payload, envelope, out):
    """A row's explicit fallback follows guard-specific events and precedes a generic wait."""
    emit = (tr or {}).get("on_cond_fail")
    if not emit:
        return False
    ctx = core.ctx(d, task_id, event=payload, envelope=envelope)
    args = {k: ctx.value(v) for k, v in (emit.get("args") or {}).items()}
    out["emitted"].append(apply_event(core, d, task_id, emit["emit"], args, envelope))
    return True


def try_event(core, d, task_id, name, payload=None):
    """Apply `name` only if a row leads out of the current state and its cond holds. Otherwise nothing at all is
    recorded (clock-driven checks: normal expiry, hard stop deadline, follow-up events)."""
    state = d["tasks"][task_id]["task_state"]["state"]
    for tr in core.rules.transitions:
        if tr["event"] == name and tr["from"] in (state, "*"):
            ctx = core.ctx(d, task_id, event=payload)
            if ctx.all(tr.get("cond"))[0]:
                return apply_event(core, d, task_id, name, payload)
    return None


def settle_secrets(core, d, scope):
    """journal_text hits queued by the recorder become secret_detected in the states the scan names."""
    hits = d.pop("secret_hits", [])
    if not hits:
        return
    spec = secret_scan.scan_spec(core.rules, "journal_text")
    event = core.rules.get("preserve_manifest.secret_patterns.on_match.event")
    totals = {}
    for h in hits:
        task_id = h["task_id"]
        if task_id not in d["tasks"]:
            continue
        if scope is not None and task_id != scope:
            # A secret event can revoke a lease. Keep it for a transaction with the right task scope.
            d.setdefault("secret_hits", []).append(h)
        else:
            totals[task_id] = totals.get(task_id, 0) + h["match_count"]
    for task_id, n in totals.items():
        if d["tasks"][task_id]["task_state"]["state"] in spec["states"]:
            apply_event(core, d, task_id, event, secret_scan.event_payload(core.rules, "journal_text", n))
        else:
            core.rec.diagnostic(d, task_id, "secret_redacted_outside_scan_states", match_count=n)


def apply_event(core, d, task_id, name, payload=None, envelope=None, recount=True, *, record_receipt=True):
    """recount=False: the event is fed back by an effect of the row that already counted it (before_cond
    increment_counter), so the counter is not incremented a second time.
    record_receipt=False checks a receipt row without recording acceptance of an invalid envelope."""
    rules = core.rules
    t = d["tasks"][task_id]
    ts = t["task_state"]
    payload = dict(payload or {})
    out = {"applied": False, "transition": None, "post": [], "rejected": None, "emitted": []}
    if name not in core.known_events:
        payload["original_event"] = name
        name = "unmapped_condition"
    rule_events = {r["event"] for r in rules.noop_rules}
    rule = _noop_rule(core, d, task_id, name, payload, envelope)
    if rule is not None:
        core.rec.noop(d, task_id, rule["noop_event"], envelope_id=(envelope or payload).get("envelope_id"))
        effects.run_effects(core, d, task_id, rule.get("side_effects"), effects.Env(payload=payload, envelope=envelope))
        out["noop"] = rule["noop_event"]
        return out
    if name in rules.noop_events and name not in rule_events:
        core.rec.noop(d, task_id, name, envelope_id=(envelope or payload).get("envelope_id"))
        out["noop"] = name
        return out
    cands = [tr for tr in rules.transitions if tr["event"] == name and tr["from"] in (ts["state"], "*")]
    cands.sort(key=lambda tr: tr["from"] == "*")
    if name in rules.noop_events or not cands:
        core.rec.diagnostic(d, task_id, "no_row_for_state", event=name, state=ts["state"])
        if name in core.receipt_only_events:
            out["rejected"] = ("state", ts["state"])
            return out
        if name == "unmapped_condition":
            raise SpecGap("unmapped_condition has no row")
        return apply_event(core, d, task_id, "unmapped_condition", {"original_event": name}, envelope)
    if core._issues_lease(name):
        require_event_preparation(core, d, task_id, name, payload)
    # order=before_cond effects: once per distinct effect, before any cond of this event is evaluated
    pre, seen = [], set()
    for tr in cands:
        for eff in tr.get("side_effects", []):
            if effects.is_before_cond(eff) and (recount or eff["id"] != "increment_counter"):
                key = json.dumps(eff, sort_keys=True)
                if key not in seen:
                    seen.add(key)
                    pre.append(eff)
    effects.run_effects(core, d, task_id, pre, effects.Env(payload=payload, envelope=envelope))
    first_fail, guard_fail = None, None
    for tr in cands:
        reason = _issue_reason(tr)
        if reason is not None and payload.get("reason") not in (None, reason):
            continue  # lease_granted asked for another reason
        ctx = core.ctx(d, task_id, event=payload, envelope=envelope, reason=reason)
        ok, recs = ctx.all(tr.get("cond"))
        if reason is not None and not ok and any(r["field"] == "lease_guards" and not r["result"] for r in recs):
            guard_fail = guard_fail or lease_mod.run_guards(core, d, task_id, reason)
        if ok and tr.get("guard"):
            gr = lease_mod.run_guards(core, d, task_id, reason or "from_queue")
            if not gr.all_pass:
                core.rec.diagnostic(d, task_id, "guard_failed", event=name, guard=tr["guard"], failed=gr.failed)
                out["rejected"] = ("guard", gr.failed)
                _guard_on_fail(core, d, task_id, gr, out, name, tr, payload, envelope)
                return out
        if not ok:
            if first_fail is None:
                first_fail = (tr, recs)
            continue
        if "noop_event" in tr:
            out["noop"] = tr["noop_event"]
            if record_receipt:
                core.rec.noop(d, task_id, tr["noop_event"], envelope_id=(envelope or payload).get("envelope_id"))
        else:
            _apply(core, d, task_id, tr, recs, payload, envelope, out)
        return out
    tr, recs = first_fail if first_fail else (None, [])
    core.rec.diagnostic(d, task_id, "cond_not_met", event=name, state=ts["state"], cond=recs)
    out["rejected"] = ("cond", recs)
    if guard_fail is not None:
        _guard_on_fail(core, d, task_id, guard_fail, out, name, tr, payload, envelope)
        return out
    _on_cond_fail(core, d, task_id, tr, payload, envelope, out)
    return out


def apply_restart(core, d, pending, path, out):
    _apply(core, d, pending["task_id"], pending["tr"], pending["recs"], pending["payload"],
           None, out, restart_cleanup={"path": path})


def _apply(core, d, task_id, tr, recs, payload, envelope, out, restart_cleanup=None):
    t = d["tasks"][task_id]
    ts = t["task_state"]
    frm, to, name = ts["state"], tr["to"], tr["event"]
    if name == "daemon_restart_during_handoff" and restart_cleanup is None:
        out["restart_cleanup"] = effects.stage_restart_cleanup(core, d, task_id, tr, payload, recs)
        return
    effs = tr.get("side_effects", [])
    issues = any(e["id"] == "issue_lease" for e in effs)
    out["applied"] = True
    out["transition"] = (frm, to, name)
    if not issues:
        # a row that issues a lease gets its transition record and its new state from issue_lease (effects_atomic)
        core.rec.transition(d, task_id, frm, to, name, recs)
        ts["state"] = to
    env = effects.Env(tr=tr, payload=payload, envelope=envelope, out=out, recs=recs, restart_cleanup=restart_cleanup)
    effects.run_effects(core, d, task_id, effs, env, skip_before_cond=True)
    code = tr.get("return_code")
    if code and not any(e["id"] == "record_r_code" for e in effs):
        raise SpecGap(f"transition {frm}->{to} {name} has return_code {code} but no record_r_code side effect")
    if to == "handoff" and frm != "handoff":
        out["post"].append(("handoff", task_id))
