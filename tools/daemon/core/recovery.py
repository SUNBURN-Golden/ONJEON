"""restart_recovery, normal expiry and state corruption (state_integrity)."""
from . import effects, lease as lease_mod, observation, transition_engine
from .records import owner_stop_deadline


def enforce_owner_stop(core, d, task_id):
    """Apply the scheduled owner stop inside the transaction for the operation that reached its deadline."""
    trigger = core.rules.get("core_contract.operations.hard_stop.trigger_events.owner_stop")
    if d["tasks"][task_id]["task_state"]["state"] not in trigger["states"]:
        return False
    deadline = owner_stop_deadline(d["journal"], task_id)
    if deadline is None or core.clock.now() < deadline:
        return False
    out = transition_engine.try_event(core, d, task_id, trigger["then"])
    return out is not None and out["applied"]


def _expiry_rows(core, state):
    """G43: select the state's mapped event from the structured expiry list and transition rows."""
    ev = core.rules.get("state_integrity.normal_expiry.events_by_state").get(state)
    if ev is None or ev not in core.rules.get("state_integrity.normal_expiry.events"):
        return []
    return [tr["event"] for tr in core.rules.transitions if tr["event"] == ev and tr["from"] == state][:1]


def normal_expiry_due(core, d, task_id):
    t = d["tasks"][task_id]
    state = t["task_state"]["state"]
    if not t.get("lease_record") or not _expiry_rows(core, state):
        return False
    ok, _ = core.ctx(d, task_id).all(core.rules.get("state_integrity.normal_expiry.detect"))
    return ok


def follow_up(core, d, task_id, events, payload):
    """Try the follow-up events in order; the first one that moves the task wins."""
    for ev in events:
        out = transition_engine.try_event(core, d, task_id, ev, payload)
        if out is not None and out["applied"]:
            return out
    return None


def expire(core, d, task_id):
    """The existing expiry transition (lease_expired / heartbeat_missed_twice)."""
    state = d["tasks"][task_id]["task_state"]["state"]
    out = follow_up(core, d, task_id, _expiry_rows(core, state), {})
    if out is None:
        lease_mod.void_pending(core, d, task_id, "expired")
    return out


def detect_id(core, d, task_id):
    """The id of the first state_integrity.corruption.detect item that holds (detect_order first_true_wins), or
    None. Only tasks that corruption.applies_to.cond selects are classified (G42)."""
    ctx = core.ctx(d, task_id)
    applies, _ = ctx.all(core.rules.get("state_integrity.corruption.applies_to.cond"))
    if not applies:
        return None
    for item in core.rules.get("state_integrity.corruption.detect"):
        ok, _ = ctx.all(item["pred"])
        if ok:
            return item["id"]
    return None


def corrupt(core, d, task_id, found):
    """state_corrupted: the contract's own event; its row carries the effects and the R code."""
    return transition_engine.apply_event(core, d, task_id, core.rules.get("state_integrity.corruption.event"),
                                         {"detect_id": found})


def restart_recovery(core):
    """core_contract.operations.restart_recovery.order, per task."""
    lease_mod.clear_foreign_locks(core)  # lock.restart: before classification
    snap = core.snapshot()
    post = []
    for task_id in sorted(snap["tasks"]):
        effects.finish_lease_cleanup(core, task_id)
        # Classify corruption and stop deadlines before normal expiry, resend or resume.
        with core._transaction(task_id) as d:
            found = detect_id(core, d, task_id)
            if found:
                corrupt(core, d, task_id, found)
                continue
            if enforce_owner_stop(core, d, task_id):
                continue
            if normal_expiry_due(core, d, task_id):
                expire(core, d, task_id)
                continue
            if d["tasks"][task_id]["task_state"]["state"] == "blocked":
                observation.evaluate_prereqs(core, d, task_id)
                transition_engine.settle_secrets(core, d, task_id)
        # 2 normal: resend pending, sent waits for a heartbeat
        lease_mod.resend_outbox(core, task_id, "daemon_restart")
        # 3 handoff in progress: resume from handoff_record.phase
        state = core.snapshot()["tasks"][task_id]["task_state"]["state"]
        if state == "handoff":
            post.append(("restart_handoff", task_id))
    return post
