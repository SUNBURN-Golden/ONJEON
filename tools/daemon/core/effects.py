"""Side effects: every entry of transitions[].side_effects, noop_rules[].side_effects, on_fail.effects and
state_integrity.corruption.effects is {id, args}. The ids are core_contract.expected_outputs.side_effect_ids.

A handler turns one id into a state change and a side_effect_record. Which ids a transition runs, with which
args and in which order, is data. How an id acts on the store and on the adapters is the code below.
"""
import copy
import re

from . import lease as lease_mod
from . import secret_scan, usage
from .gate_evaluator import Ctx
from .ports import PreconditionFailed, QueryUnavailable, SpecGap


class Env:
    """What an effect may look at besides the store: the transition row, the event payload, the envelope."""

    def __init__(self, tr=None, payload=None, envelope=None, only_envelope=None, out=None, recs=None, restart_cleanup=None):
        self.tr, self.payload, self.envelope = tr, payload or {}, envelope
        self.only_envelope, self.out, self.recs = only_envelope, out, recs or []
        self.restart_cleanup = restart_cleanup


class LeaseFenceRequired(Exception):
    """Retry a renewal transaction with the task fence if it selects a different effect."""


def _queue_cleanup(d, task_id, action, lease_id, **args):
    pending = d.setdefault("pending_lease_cleanup", {}).setdefault(task_id, [])
    pending.append({"action": action, "lease_id": lease_id,
                    "generation": d["tasks"][task_id]["lease_generation"], **args})


def finish_lease_cleanup(core, task_id):
    """Run durable lease-end cleanup after commit. A crash leaves the actions available for restart."""
    store = core.ports.store
    with store.lease_fence(task_id):
        snapshot = store.snapshot()
        pending = snapshot.get("pending_lease_cleanup", {}).get(task_id)
        if not pending:
            return
        core.ports.faults.check("lease_cleanup:committed")
        results = []
        for item in pending:
            action, lease_id = item["action"], item["lease_id"]
            if lease_id is None and item["generation"] != snapshot["tasks"][task_id]["lease_generation"]:
                continue
            if action == "terminate_process":
                alive = core.ports.process.alive_count(task_id, lease_id=lease_id) > 0
                if alive:
                    core.ports.process.terminate_group(task_id, lease_id=lease_id)
                results.append((action, "terminated" if alive else "already_stopped", lease_id, {}))
            elif action == "revoke":
                name = item["credential"]
                core.ports.credentials.revoke(name, task_id, lease_id)
                results.append((action, "revoked", lease_id, {"credential": name}))
            elif action == "worktree_readonly":
                core.ports.worktree.set_readonly(item["path"])
                results.append((action, "readonly", lease_id, {"path": item["path"]}))
            else:
                raise SpecGap(f"unknown lease cleanup action {action!r}")
        with store.transaction(task_id) as d:
            remaining = d["pending_lease_cleanup"][task_id]
            del remaining[:len(pending)]
            if not remaining:
                del d["pending_lease_cleanup"][task_id]
            if not d["pending_lease_cleanup"]:
                del d["pending_lease_cleanup"]
            for action, outcome, lease_id, args in results:
                core.rec.result(d, task_id, action, outcome, lease_id=lease_id, **args)


def credential_name(core, sid):
    """The always_revoke entry a side-effect id stands for: expected_outputs.credential_of_effect (G36)."""
    table = core.rules.get("core_contract.expected_outputs.credential_of_effect")
    if sid not in table:
        raise SpecGap(f"credential_of_effect has no entry for {sid}")
    name = table[sid]
    if name not in core.rules.always_revoke:
        raise SpecGap(f"credential_of_effect[{sid}] = {name} is not in always_revoke")
    return name


def new_handoff_record(core, task_id, lease, phase, preservation_state):
    keys = []
    for tr in core.rules.transitions:
        for eff in tr.get("side_effects", []):
            m = re.fullmatch(r"handoff_record\.attempts\.([A-Za-z_]\w*)", (eff.get("args") or {}).get("field", ""))
            if eff["id"] == "increment_counter" and m and m.group(1) not in keys:
                keys.append(m.group(1))
    return {"task_id": task_id, "lease_id": lease["lease_id"], "phase": phase,
            "preservation_state": preservation_state, "quiescent_tree_oid": None, "wip_commit_sha": None,
            "attempts": {k: 0 for k in keys}, "restart_count": 0, "token_revoked": False,
            "credentials_revoked": [], "worktree_readonly": False, "failure_log": []}


# ---------------------------------------------------------------- locating counter fields
def _locate(t, field):
    """('task_state.consecutive_failed_tests') -> (container, key)."""
    parts = field.split(".")
    root = parts[0]
    cur = t.get(root)
    if cur is None and root != "lease_generation":
        raise SpecGap(f"counter field has no record to live in: {field}")
    if root == "lease_generation":
        return t, "lease_generation"
    for seg in parts[1:-1]:
        cur = cur[seg]
    return cur, parts[-1]


# ---------------------------------------------------------------- handlers
def h_increment_counter(core, d, task_id, args, ctx, env):
    field = args["field"]
    if field == "lease_generation":
        raise SpecGap("lease_generation changes only inside issue_lease")
    t = d["tasks"][task_id]
    box, key = _locate(t, field)
    if "set" in args:
        box[key] = args["set"]
    else:
        box[key] = (box.get(key) or 0) + 1
    core.rec.side_effect(d, task_id, "increment_counter", field=field, value=box[key])


def h_end_lease(core, d, task_id, args, ctx, env):
    t = d["tasks"][task_id]
    lease = t.get("lease_record")
    if not lease:
        core.rec.diagnostic(d, task_id, "end_lease_without_lease", status=ctx.value(args.get("status")))
        return
    status = ctx.value(args["status"])
    active, recs = ctx.all(core.rules.get("concurrency.lease_end.applies_when"))
    if not active:
        # G34: end_lease changes only an active lease; an ended lease keeps the status it ended with
        core.rec.diagnostic(d, task_id, "end_lease_not_active", status=status, current=lease["status"])
        return
    lease["status"] = status
    core.rec.side_effect(d, task_id, "end_lease", lease_id=lease["lease_id"], lease_generation=lease["lease_generation"],
                         status=status)
    # The ended generation's own keys stay (a re-delivery of its envelope keeps its classification until the next
    # lease supersedes it); every older generation's keys are unreachable and go.
    lease_mod.prune_inbox_seen(t, lease["lease_generation"])
    listed = {e["id"] for e in (env.tr or {}).get("side_effects", [])}
    for sid in core.rules.get("concurrency.fencing.on_lease_end"):
        if sid in listed:
            continue  # the transition lists it itself; it runs there, once
        run_effect(core, d, task_id, {"id": sid}, Env(tr=env.tr, payload=env.payload, envelope=env.envelope, out=env.out))


def h_terminate_process(core, d, task_id, args, ctx, env):
    lease_id = (d["tasks"][task_id].get("lease_record") or {}).get("lease_id")
    _queue_cleanup(d, task_id, "terminate_process", lease_id)
    core.rec.side_effect(d, task_id, "terminate_process", lease_id=lease_id, queued=True)


def _revoke_one(core, d, task_id, sid, lease_id=None):
    if lease_id is None:
        lease_id = (d["tasks"][task_id].get("lease_record") or {}).get("lease_id")
    name = credential_name(core, sid)
    _queue_cleanup(d, task_id, "revoke", lease_id, credential=name)
    record_revocation(core, d, task_id, sid, name, lease_id)


def record_revocation(core, d, task_id, sid, name, lease_id):
    t = d["tasks"][task_id]
    hr = t.get("handoff_record")
    if hr is not None and hr["lease_id"] != lease_id:
        hr = None  # Late cleanup must not mark a different handoff's credentials as revoked.
    first = hr is None or name not in hr["credentials_revoked"]
    if hr is not None and name not in hr["credentials_revoked"]:
        hr["credentials_revoked"].append(name)
    if first:
        core.rec.side_effect(d, task_id, sid, credential=name, lease_id=lease_id)


def h_revoke_write_credential(core, d, task_id, args, ctx, env):
    _revoke_one(core, d, task_id, "revoke_write_credential")


def h_revoke_preserve_credential(core, d, task_id, args, ctx, env):
    _revoke_one(core, d, task_id, "revoke_preserve_credential", args.get("lease_id"))


def h_revoke_token(core, d, task_id, args, ctx, env):
    # the lease status is end_lease's to change (store.enums.lease_record_status_set_by); this revokes the token only
    _revoke_one(core, d, task_id, "revoke_token")


def h_revoke_all(core, d, task_id, args, ctx, env):
    t = d["tasks"][task_id]
    lease_id = (t.get("lease_record") or {}).get("lease_id")
    names = list(ctx.value(args["which"]))
    if env.restart_cleanup is None:
        for name in names:
            _queue_cleanup(d, task_id, "revoke", lease_id, credential=name)
    hr = t["handoff_record"]
    fresh = []
    for name in names:
        if name not in hr["credentials_revoked"]:
            hr["credentials_revoked"].append(name)
            fresh.append(name)
    core.rec.side_effect(d, task_id, "revoke_all", which=names, newly_revoked=fresh)


def h_worktree_readonly(core, d, task_id, args, ctx, env):
    t = d["tasks"][task_id]
    hr = t.get("handoff_record")
    if env.restart_cleanup is None:
        lease_id = hr["lease_id"] if hr else (t.get("lease_record") or {})["lease_id"]
        path = core.ports.worktree.path_for(task_id, lease_id)
        _queue_cleanup(d, task_id, "worktree_readonly", lease_id, path=path)
    else:
        path = env.restart_cleanup["path"]
    if hr is not None:
        hr["worktree_readonly"] = bool(ctx.value(args.get("value", True)))
    core.rec.side_effect(d, task_id, "worktree_readonly", path=path)


def h_record_handoff(core, d, task_id, args, ctx, env):
    t = d["tasks"][task_id]
    hr = t.get("handoff_record") or {}
    lease = t.get("lease_record") or {}
    core.rec.side_effect(d, task_id, "record_handoff", lease_id=lease.get("lease_id"),
                         preservation_state=hr.get("preservation_state"), wip_commit_sha=hr.get("wip_commit_sha"),
                         quiescent_tree_oid=hr.get("quiescent_tree_oid"))


def h_renew_lease(core, d, task_id, args, ctx, env):
    lease = d["tasks"][task_id].get("lease_record")
    if not lease:
        return
    at = ctx.value(args["last_heartbeat_at"])
    lease["last_heartbeat_at"] = at
    lease["expires_at"] = at + core.rules.number("concurrency.lease.ttl_s")
    core.rec.side_effect(d, task_id, "renew_lease", last_heartbeat_at=at, expires_at=lease["expires_at"])


def h_void_outbox(core, d, task_id, args, ctx, env):
    lease_mod.void_pending(core, d, task_id, ctx.value(args["reason"]), only_envelope=env.only_envelope)


def h_record_r_code(core, d, task_id, args, ctx, env):
    code = ctx.value(args["code"])
    d["tasks"][task_id]["task_state"]["return_code"] = code
    core.rec.returned(d, task_id, code)


def h_set_cancelled(core, d, task_id, args, ctx, env):
    d["tasks"][task_id]["task_state"]["cancelled"] = True
    core.rec.side_effect(d, task_id, "set_cancelled")


def h_increment_attempt(core, d, task_id, args, ctx, env):
    ts = d["tasks"][task_id]["task_state"]
    ts["attempt"] += 1
    ts["return_code"] = None
    ts["stop_requested_at"] = None
    core.rec.side_effect(d, task_id, "increment_attempt", attempt=ts["attempt"])


def h_create_handoff_record(core, d, task_id, args, ctx, env):
    t = d["tasks"][task_id]
    t["handoff_record"] = new_handoff_record(core, task_id, t["lease_record"], ctx.value(args["phase"]),
                                             ctx.value(args["preservation_state"]))
    core.rec.side_effect(d, task_id, "create_handoff_record", phase=t["handoff_record"]["phase"],
                         preservation_state=t["handoff_record"]["preservation_state"])


def h_request_stop(core, d, task_id, args, ctx, env):
    ts = d["tasks"][task_id]["task_state"]
    if args.get("record_owner_stop"):
        ts["stop_requested_at"] = ctx.value("clock.now")
    core.rec.side_effect(d, task_id, "request_stop", deadline=ctx.value(args.get("deadline")))


def h_append_failure_log(core, d, task_id, args, ctx, env):
    hr = d["tasks"][task_id]["handoff_record"]
    event = ctx.value(args["event"])
    # failure_log is a log: the same journal_text scan applies before anything is kept (the record below queues the hit)
    reason, _n = secret_scan.redact(secret_scan.patterns(core.rules), env.payload.get("reason"))
    hr["failure_log"].append({"event": event, "at": core.clock.now(), "reason": reason})
    core.rec.side_effect(d, task_id, "append_failure_log", event=event, reason=env.payload.get("reason"))


def h_reset_attempts(core, d, task_id, args, ctx, env):
    hr = d["tasks"][task_id]["handoff_record"]
    for k in hr["attempts"]:
        hr["attempts"][k] = 0
    core.rec.side_effect(d, task_id, "reset_attempts")


def h_set_preservation_state(core, d, task_id, args, ctx, env):
    hr = d["tasks"][task_id]["handoff_record"]
    hr["preservation_state"] = ctx.value(args["value"])
    core.rec.side_effect(d, task_id, "set_preservation_state", value=hr["preservation_state"])


def h_set_handoff_field(core, d, task_id, args, ctx, env):
    hr = d["tasks"][task_id]["handoff_record"]
    field = args["field"]
    value = ctx.value(args["value"])
    if field == "phase" and value not in core.rules.phase_values:
        raise SpecGap(f"set_handoff_field(phase) value {value!r} is not in store.enums.handoff_record_phase")
    hr[field] = value
    core.rec.side_effect(d, task_id, "set_handoff_field", field=field, value=value)


_COMPARE = re.compile(r"^\s*(\S+)\s*(==|!=)\s*(\S+)\s*$")


def _restart_query(core, check, args):
    port_name, _, method = check["query"].partition(".")
    fn = getattr(getattr(core.ports, port_name, None), method, None)
    if not callable(fn):
        raise SpecGap(f"restart check query {check['query']!r} has no adapter")
    return fn(*args)


def _restart_answer(check, ctx, result):
    m = _COMPARE.match(check["true_when"])
    if not m or m.group(1) != "result":
        raise SpecGap(f"true_when is not `result <op> <expression>`: {check['true_when']!r}")
    rhs = None if m.group(3) == "null" else ctx.value(m.group(3))
    return Ctx._compare(result, m.group(2), rhs)


def h_resume_from_phase(core, d, task_id, args, ctx, env):
    t = d["tasks"][task_id]
    hr = t["handoff_record"]
    spec = ctx.value(args["stage"])
    if isinstance(spec, str) or spec is None:
        if spec not in core.rules.phase_values:
            raise SpecGap(f"resume stage {spec!r} is not a handoff_record phase")
        hr["phase"] = spec
        core.rec.side_effect(d, task_id, "resume_from_phase", stage=spec, phase=hr["phase"])
        return
    check = spec["check"]
    if check["kind"] == "store":
        _restart_branch(core, d, task_id, spec, ctx.all(check["pred"])[0], None)
    elif check["kind"] == "adapter" and env.out is not None:
        env.out.setdefault("restart_queries", []).append({
            "task_id": task_id, "spec": spec, "event": env.tr["event"], "handoff": copy.deepcopy(hr),
            "lease_id": (t["lease_record"] or {}).get("lease_id"), "args": [ctx.value(a) for a in check["args"]],
        })
    else:
        raise SpecGap(f"restart check kind {check['kind']!r} needs an after-commit outcome")


def stage_restart_cleanup(core, d, task_id, tr, payload, recs):
    t = d["tasks"][task_id]
    ctx = core.ctx(d, task_id, event=payload)
    actions = []
    for eff in tr["side_effects"]:
        if eff["id"] == "revoke_all":
            actions.append(("revoke_all", list(ctx.value(eff["args"]["which"]))))
        elif eff["id"] == "worktree_readonly":
            actions.append(("worktree_readonly", t["handoff_record"]["lease_id"]))
    lease_id = (t["lease_record"] or {}).get("lease_id")
    core.rec.intent(d, task_id, "restart_cleanup", lease_id=lease_id)
    return {"task_id": task_id, "lease_id": lease_id, "handoff": copy.deepcopy(t["handoff_record"]),
            "tr": tr, "payload": payload, "recs": recs, "actions": actions}


def _restart_is_current(t, pending):
    return (t["task_state"]["state"] == pending["tr"]["from"]
            and t["handoff_record"] == pending["handoff"]
            and (t["lease_record"] or {}).get("lease_id") == pending["lease_id"])


def finish_restart_cleanup(core, pending):
    from . import transition_engine

    task_id = pending["task_id"]
    if not _restart_is_current(core.snapshot()["tasks"][task_id], pending):
        return {}
    path = None
    for action, value in pending["actions"]:
        if action == "revoke_all":
            for name in value:
                core.ports.credentials.revoke(name, task_id, pending["lease_id"])
        else:
            path = core.ports.worktree.path_for(task_id, value)
            core.ports.worktree.set_readonly(path)

    def apply(d):
        out = {}
        if _restart_is_current(d["tasks"][task_id], pending):
            transition_engine.apply_restart(core, d, pending, path, out)
        return out

    return core._txn(task_id, apply)


def finish_restart_query(core, pending):
    from . import transition_engine

    task_id, spec = pending["task_id"], pending["spec"]
    check = spec["check"]
    available = True
    try:
        result = _restart_query(core, check, pending["args"])
    except QueryUnavailable:
        available, result = False, None

    def apply(d):
        t = d["tasks"][task_id]
        hr = t["handoff_record"]
        lease_id = (t["lease_record"] or {}).get("lease_id")
        if t["task_state"]["state"] != "handoff" or hr != pending["handoff"] or lease_id != pending["lease_id"]:
            return {}
        ctx = core.ctx(d, task_id)
        if [ctx.value(a) for a in check["args"]] != pending["args"]:
            return {}
        if available:
            _restart_branch(core, d, task_id, spec, _restart_answer(check, ctx, result), result)
        else:
            # The phase cannot be verified. The existing null-phase transition closes the handoff.
            hr["phase"] = None
            core.rec.side_effect(d, task_id, "resume_from_phase", check=check["id"], holds=None, phase=None)
            return transition_engine.apply_event(core, d, task_id, pending["event"], {}, recount=False)
        return {}

    return core._txn(task_id, apply)


def _restart_branch(core, d, task_id, spec, holds, result):
    from . import transition_engine

    hr = d["tasks"][task_id]["handoff_record"]
    branch = spec["then"] if holds else spec["else"]
    core.rec.side_effect(d, task_id, "resume_from_phase", check=spec["check"]["id"], holds=holds,
                         branch="then" if holds else "else", stage=branch.get("stage"), emit=branch.get("event"))
    if "stage" in branch:
        if branch["stage"] not in core.rules.phase_values:
            raise SpecGap(f"restart_resume branch stage {branch['stage']!r} is not a phase")
        hr["phase"] = branch["stage"]
    elif "event" in branch:
        sub = core.ctx(d, task_id, extra_vars={"check": {"result": result}})
        payload = {k: sub.value(v) for k, v in (branch.get("payload") or {}).items()}
        transition_engine.apply_event(core, d, task_id, branch["event"], payload)
    elif "noop" not in branch:
        raise SpecGap(f"restart_resume branch has no stage, event or noop: {branch}")


def h_issue_lease(core, d, task_id, args, ctx, env):
    reason = ctx.value(args["reason"])
    lease_mod.issue_lease(core, d, task_id, reason, env.tr, env.recs)
    if env.out is not None:
        env.out["post"].append(("issued", task_id))


def h_execute_write(core, d, task_id, args, ctx, env):
    kind = ctx.value(args["kind"])
    if env.out is None:
        raise SpecGap("execute_write requires an after-commit outcome")
    env.out.setdefault("writes", []).append({"kind": kind, "task_id": task_id, "event": env.tr["event"],
                                            "request": copy.deepcopy(env.payload)})
    core.rec.intent(d, task_id, "execute_write", kind=kind, envelope_id=env.payload.get("envelope_id"))


def h_record_transition(core, d, task_id, args, ctx, env):
    state = d["tasks"][task_id]["task_state"]["state"]
    core.rec.transition(d, task_id, state, state, env.tr["event"], env.recs)


def h_record_usage(core, d, task_id, args, ctx, env):
    usage.record_result(core, d, task_id, env.envelope or {})


HANDLERS = {
    "increment_counter": h_increment_counter, "end_lease": h_end_lease, "terminate_process": h_terminate_process,
    "revoke_write_credential": h_revoke_write_credential, "revoke_preserve_credential": h_revoke_preserve_credential,
    "revoke_token": h_revoke_token, "revoke_all": h_revoke_all, "worktree_readonly": h_worktree_readonly,
    "record_handoff": h_record_handoff, "renew_lease": h_renew_lease, "void_outbox": h_void_outbox,
    "record_r_code": h_record_r_code, "set_cancelled": h_set_cancelled, "increment_attempt": h_increment_attempt,
    "create_handoff_record": h_create_handoff_record, "request_stop": h_request_stop,
    "append_failure_log": h_append_failure_log, "reset_attempts": h_reset_attempts,
    "set_preservation_state": h_set_preservation_state, "set_handoff_field": h_set_handoff_field,
    "resume_from_phase": h_resume_from_phase, "issue_lease": h_issue_lease, "execute_write": h_execute_write,
    "record_transition": h_record_transition, "record_usage": h_record_usage,
}


def _ctx_for(core, d, task_id, env):
    return core.ctx(d, task_id, event=env.payload, envelope=env.envelope)


def run_effect(core, d, task_id, eff, env):
    sid = eff["id"]
    if sid != "renew_lease" and core.renewal_only():
        raise LeaseFenceRequired()
    if sid not in core.rules.get("core_contract.expected_outputs.side_effect_ids"):
        raise SpecGap(f"side effect id not in side_effect_ids: {sid}")
    handler = HANDLERS.get(sid)
    if handler is None:
        raise SpecGap(f"no handler for side effect {sid}")
    handler(core, d, task_id, dict(eff.get("args") or {}), _ctx_for(core, d, task_id, env), env)


def is_before_cond(eff):
    return (eff.get("args") or {}).get("order") == "before_cond"


def run_effects(core, d, task_id, effects, env, skip_before_cond=False):
    for eff in effects or []:
        if skip_before_cond and is_before_cond(eff):
            continue
        run_effect(core, d, task_id, eff, env)
