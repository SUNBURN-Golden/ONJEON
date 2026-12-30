"""handoff_sequence driver: stop, isolate, confirm_quiescent, preserve (commit, push), revoke_token,
issue_next_lease.

The order of the steps comes from handoff_sequence. What a failure does comes from transitions[]: the failure
event is fed back, the row counts the attempt, compares it with handoff_failure_policy.max_attempts and either
sets the next phase (resume_from_phase) or goes to handoff_blocked. After a push is recorded the preserve_push_ok
row itself revokes the token, ends the lease and moves the phase on to issue_next_lease.

After a daemon restart the transitions decide where to resume (daemon_restart_during_handoff, restart_resume
{check, then, else}: an existing local commit is found by its tree OID and an existing remote ref is compared with
wip_commit_sha there, G31). The step functions below only do their own step.
"""
from . import effects, lease as lease_mod, recovery, secret_scan
from .ports import CommitFailed, DiskFullError, IndexLockError, PushFailed, QueryUnavailable, SimulatedCrash, SpecGap

WAIT = "wait"
HANDLED = "handled"  # the failure was already turned into transitions by the engine


def _info(core, task_id):
    t = core.snapshot()["tasks"][task_id]
    hr = t["handoff_record"]
    lease = t["lease_record"]
    return t, hr, lease, core.ports.worktree.path_for(task_id, hr["lease_id"])


def _effect(core, d, task_id, sid, **args):
    effects.run_effect(core, d, task_id, {"id": sid, "args": args}, effects.Env())


# ---------------------------------------------------------------- secret patterns and the tree identity function
def _scan_entries(core, entries):
    pats = secret_scan.patterns(core.rules)
    flagged, n = [], 0
    for rel, content in entries:
        k = secret_scan.count_file(pats, content, path=rel)
        if k:
            flagged.append(rel.encode("utf-8", errors="backslashreplace").decode("utf-8"))
            n += k
    return flagged, n


def secret_files(core, path, tree_oid):
    """Inspect the immutable snapshot, never the current working files."""
    return _scan_entries(core, core.ports.git.iter_tree_files(path, tree_oid))


def _scan_preservation(core, task_id, step, path, oid, lease, tip=None):
    """Check both objects the handoff will carry. Pin the parent before leaving the scan."""
    scan_id = "preserve_files"
    flagged, matches = secret_files(core, path, oid)
    if not flagged:
        scan_id = "preserve_history"
        if tip is None:
            tip = core.ports.git.head_sha(path)
        history = core.ports.git.history_texts(path, lease.get("base_sha"), tip)
        flagged, matches = _scan_entries(core, history)
    if not flagged:
        return None, tip
    if "handoff" not in secret_scan.scan_spec(core.rules, scan_id)["states"]:
        raise SpecGap(f"{scan_id} scan has no handoff state")
    with core.ports.store.transaction(task_id) as d:
        # A scan may outlive its lease. Never apply a stale hit to a replacement.
        current = d["tasks"][task_id]
        if (current["task_state"]["state"] != "handoff"
                or current["handoff_record"]["lease_id"] != lease["lease_id"]):
            return HANDLED, tip
        core.rec.result(d, task_id, step, "secret_detected", files=flagged, match_count=matches, scan_id=scan_id)
    event = core.rules.get("preserve_manifest.secret_patterns.on_match.event")
    return (event, secret_scan.event_payload(core.rules, scan_id, matches)), tip


def tree_oid(core, path):
    fn = getattr(core.ports.git, core.rules.get("preserve_manifest.function"))
    return fn(path)


# ---------------------------------------------------------------- steps
def step_stop(core, task_id):
    t, hr, lease, path = _info(core, task_id)
    with core.ports.store.transaction(task_id) as d:
        core.rec.intent(d, task_id, "stop", lease_id=hr["lease_id"])
    core.ports.sender.request_stop(task_id, lease["builder"])
    grace = int(core.rules.number("hard_stop.grace_s"))
    waited = 0
    while core.ports.process.alive_count(task_id) > 0 and waited < grace:
        core.clock.sleep(1)
        waited += 1
    stopped = core.ports.process.alive_count(task_id) == 0
    with core.ports.store.transaction(task_id) as d:
        core.rec.result(d, task_id, "stop", "stopped" if stopped else "grace_expired", waited_s=waited)
    return None


def _at_phase(d, task_id, lease_id, phase):
    t = d["tasks"][task_id]
    hr = t["handoff_record"]
    return (t["task_state"]["state"] == "handoff" and hr["phase"] == phase
            and hr["lease_id"] == lease_id and (t["lease_record"] or {}).get("lease_id") == lease_id)


def step_isolate(core, task_id):
    _, hr, _, path = _info(core, task_id)
    lease_id = hr["lease_id"]
    with core.ports.store.transaction(task_id) as d:
        if not _at_phase(d, task_id, lease_id, "isolate"):
            return WAIT
        core.rec.intent(d, task_id, "isolate")
    alive = core.ports.process.alive_count(task_id, lease_id=lease_id) > 0
    if alive:
        core.ports.process.terminate_group(task_id, lease_id=lease_id)
    core.ports.worktree.set_readonly(path)
    sid = "revoke_write_credential"
    name = effects.credential_name(core, sid)
    core.ports.credentials.revoke(name, task_id, lease_id)
    with core.ports.store.transaction(task_id) as d:
        if not _at_phase(d, task_id, lease_id, "isolate"):
            return WAIT
        core.rec.side_effect(d, task_id, "terminate_process", lease_id=lease_id, terminated=alive)
        d["tasks"][task_id]["handoff_record"]["worktree_readonly"] = True
        core.rec.side_effect(d, task_id, "worktree_readonly", path=path)
        effects.record_revocation(core, d, task_id, sid, name, lease_id)
        core.rec.result(d, task_id, "isolate", "isolated")
        next_phase = _next_phase(core, "isolate")
        d["tasks"][task_id]["handoff_record"]["phase"] = next_phase
    return WAIT if next_phase == "isolate" else HANDLED


def step_confirm_quiescent(core, task_id):
    t, hr, lease, path = _info(core, task_id)
    window = core.rules.number("concurrency.quiescence.window_s")
    with core.ports.store.transaction(task_id) as d:
        d["tasks"][task_id]["handoff_record"]["quiescent_tree_oid"] = None
        core.rec.intent(d, task_id, "confirm_quiescent", window_s=window)
    reasons = []
    try:
        if core.ports.process.alive_count(task_id) > 0:
            reasons.append("process_alive")
        m1, o1 = core.ports.worktree.max_mtime(path), tree_oid(core, path)
        core.clock.sleep(window)
        m2, o2 = core.ports.worktree.max_mtime(path), tree_oid(core, path)
        if core.ports.process.alive_count(task_id) > 0 and "process_alive" not in reasons:
            reasons.append("process_alive")
        if core.ports.worktree.open_write_handles(path) > 0:
            reasons.append("open_write_handle")
        if m1 != m2:
            reasons.append("mtime_changed")
        if o1 != o2:
            reasons.append("tree_oid_changed")
        if not reasons:
            hit, _ = _scan_preservation(core, task_id, "confirm_quiescent", path, o2, lease)
            if hit:
                return hit
    except IndexLockError as e:
        return ("index_lock", {"owner_pid_alive": e.owner_pid_alive})
    except DiskFullError:
        return ("disk_full", {})
    except (CommitFailed, QueryUnavailable, secret_scan.ScanIncomplete):
        return ("quiescence_failed", {"reason": "preserve_scan_failed"})
    if reasons:
        with core.ports.store.transaction(task_id) as d:
            core.rec.result(d, task_id, "confirm_quiescent", "not_quiescent", reasons=reasons)
        return ("quiescence_failed", {"reason": ",".join(reasons)})
    with core.ports.store.transaction(task_id) as d:
        if not _at_phase(d, task_id, hr["lease_id"], "confirm_quiescent"):
            return HANDLED
        d["tasks"][task_id]["handoff_record"]["quiescent_tree_oid"] = o2
        core.rec.result(d, task_id, "confirm_quiescent", "quiescent", quiescent_tree_oid=o2)
    return None


def _commit_part(core, task_id):
    t, hr, lease, path = _info(core, task_id)
    if hr["preservation_state"] != "none":
        return None
    snapshot_oid = hr["quiescent_tree_oid"]
    if snapshot_oid is None:
        return ("quiescence_failed", {"reason": "quiescent_tree_missing"})
    msg = f"WIP lease_id={hr['lease_id']} lease_generation={lease['lease_generation']} tree={snapshot_oid}"
    try:
        hit, parent = _scan_preservation(core, task_id, "preserve_commit", path, snapshot_oid, lease)
        if hit:
            return hit
        with core._transaction(task_id) as d:
            if _preservation_stopped(core, d, task_id, hr):
                return HANDLED
            core.rec.intent(d, task_id, "preserve_commit", quiescent_tree_oid=snapshot_oid)
        res = core.ports.git.preserve_commit(path, lease["branch"], msg, tree_oid=snapshot_oid, parent_sha=parent)
    except (QueryUnavailable, secret_scan.ScanIncomplete):
        return ("preserve_commit_failed", {"reason": "preserve_scan_incomplete"})
    except IndexLockError as e:
        return ("index_lock", {"owner_pid_alive": e.owner_pid_alive})
    except DiskFullError:
        return ("disk_full", {})
    except CommitFailed as e:
        return ("preserve_commit_failed", {"reason": e.reason})
    core.ports.faults.check("handoff:preserve:after_local_commit_unrecorded")
    out = core.handle_event({"event": "preserve_commit_ok", "task_id": task_id,
                             "payload": {"commit_tree_oid": res["commit_tree_oid"], "wip_commit_sha": res["wip_commit_sha"]}})
    if not out["applied"]:
        return HANDLED if out.get("emitted") else ("preserve_commit_failed", {"reason": "tree_oid_mismatch"})
    with core.ports.store.transaction(task_id) as d:
        core.rec.result(d, task_id, "preserve_commit", "committed", wip_commit_sha=res["wip_commit_sha"])
    return None


def _push_part(core, task_id):
    t, hr, lease, path = _info(core, task_id)
    if hr["preservation_state"] != "local_committed":
        return None
    core.ports.faults.check("handoff:preserve:after_local_commit_recorded")
    # Recovery can resume directly here, with a new ruleset and a different HEAD.
    try:
        tip = hr["wip_commit_sha"]
        oid = core.ports.git.commit_tree_oid(path, tip)
        if oid != hr["quiescent_tree_oid"]:
            return ("preserve_push_failed", {"reason": "tree_oid_mismatch"})
        hit, _ = _scan_preservation(core, task_id, "preserve_push", path, oid, lease, tip)
        if hit:
            return hit
    except IndexLockError as e:
        return ("index_lock", {"owner_pid_alive": e.owner_pid_alive})
    except DiskFullError:
        return ("disk_full", {})
    except (CommitFailed, QueryUnavailable, secret_scan.ScanIncomplete):
        return ("preserve_push_failed", {"reason": "preserve_scan_incomplete"})
    with core._transaction(task_id) as d:
        if _preservation_stopped(core, d, task_id, hr):
            return HANDLED
        core.rec.intent(d, task_id, "preserve_push", wip_commit_sha=hr["wip_commit_sha"])
    try:
        ref = core.ports.git.push(lease["branch"], hr["wip_commit_sha"])
    except PushFailed as e:
        return ("preserve_push_failed", {"reason": e.reason})
    core.ports.faults.check("handoff:preserve:after_push_unrecorded")
    out = core.handle_event({"event": "preserve_push_ok", "task_id": task_id, "payload": {"remote_ref_sha": ref}})
    if not out["applied"]:
        return ("preserve_push_failed", {"reason": "remote_ref_mismatch"})
    with core.ports.store.transaction(task_id) as d:
        core.rec.result(d, task_id, "preserve_push", "pushed", remote_ref_sha=ref)
    return None


def _preservation_stopped(core, d, task_id, hr):
    return (not _at_phase(d, task_id, hr["lease_id"], hr["phase"])
            or recovery.enforce_owner_stop(core, d, task_id))


def _with_preserve_credential(core, task_id, fn):
    name = effects.credential_name(core, "revoke_preserve_credential")
    hr = core.snapshot()["tasks"][task_id]["handoff_record"]
    lease_id = None
    crashed = False
    try:
        # Serialize issuance with lease changes, without holding the store during credential I/O.
        with core.ports.store.lease_fence(task_id):
            effects.finish_lease_cleanup(core, task_id)
            with core._transaction(task_id) as d:
                if _preservation_stopped(core, d, task_id, hr):
                    return HANDLED
                lease_id = hr["lease_id"]
            core.ports.credentials.issue(name, task_id, lease_id)
            with core._transaction(task_id) as d:
                if _preservation_stopped(core, d, task_id, hr):
                    return HANDLED
                rec = d["tasks"][task_id]["handoff_record"]
                if name in rec["credentials_revoked"]:
                    rec["credentials_revoked"].remove(name)  # issued again for this attempt
        return fn()
    except SimulatedCrash:
        crashed = True  # a dead process runs no finally
        raise
    finally:
        # Issuance can succeed even if the response is lost. Cleanup belongs to that lease,
        # including when the task has already moved to the next generation.
        if lease_id is not None and not crashed:
            with core._transaction(task_id) as d:
                _effect(core, d, task_id, "revoke_preserve_credential", lease_id=lease_id)


def step_preserve(core, task_id):
    def work():
        res = _commit_part(core, task_id)
        if res is not None:
            return res
        return _push_part(core, task_id)

    return _with_preserve_credential(core, task_id, work)


def step_preserve_remote(core, task_id):
    return _with_preserve_credential(core, task_id, lambda: _push_part(core, task_id))


def step_revoke_token(core, task_id):
    """Reached only when the phase says revoke_token (a restart in that phase): end the lease as handed off, which
    runs on_lease_end (revoke_token, record_handoff, ...), then mark the token revoked."""
    with core._transaction(task_id) as d:
        lease = d["tasks"][task_id]["lease_record"]
        if lease["status"] not in ("handed_off",):
            _effect(core, d, task_id, "end_lease", status="handed_off")
        hr = d["tasks"][task_id]["handoff_record"]
        hr["token_revoked"] = True
        lease_mod.void_pending(core, d, task_id, "revoked")
        core.rec.side_effect(d, task_id, "set_handoff_field", field="token_revoked", value=True)
    return None


def step_issue_next_lease(core, task_id):
    out = core.handle_event({"event": "preserved", "task_id": task_id, "payload": {}})
    if not out["applied"] and core.snapshot()["tasks"][task_id]["task_state"]["state"] == "handoff":
        out = core.handle_event({"event": "no_builder", "task_id": task_id, "payload": {}})
    return None if out["applied"] or out.get("emitted") else WAIT


STEPS = {"stop": step_stop, "isolate": step_isolate, "confirm_quiescent": step_confirm_quiescent,
         "preserve": step_preserve, "preserve_remote": step_preserve_remote, "revoke_token": step_revoke_token,
         "issue_next_lease": step_issue_next_lease}


def _next_phase(core, phase):
    """The phase after `phase`: handoff_sequence order. A stage the sequence does not list (preserve_remote)
    follows the sequence stage that precedes it among restart_resume's stage ids."""
    seq, stages = core.rules.sequence, core.rules.stages
    base = phase
    if base not in seq:
        before = [s for s in stages[:stages.index(base)] if s in seq]
        base = before[-1]
    i = seq.index(base)
    return seq[i + 1] if i + 1 < len(seq) else base


# ---------------------------------------------------------------- driver
def run(core, task_id):
    with core.ports.store.handoff_lock(task_id):
        _run(core, task_id)


def _run(core, task_id):
    for _ in range(500):
        t = core.snapshot()["tasks"][task_id]
        if t["task_state"]["state"] != "handoff":
            return
        phase = t["handoff_record"]["phase"]
        if phase is None:
            return
        core.ports.faults.check(f"handoff:{phase}:start")
        if phase not in STEPS:
            raise SpecGap(f"no step for phase {phase}")
        result = STEPS[phase](core, task_id)
        if result == WAIT:
            return
        if result == HANDLED:
            continue
        if result is None:
            with core.ports.store.transaction(task_id) as d:
                if not _at_phase(d, task_id, t["handoff_record"]["lease_id"], phase):
                    continue
                nxt = _next_phase(core, phase)
                if nxt == phase:
                    return
                d["tasks"][task_id]["handoff_record"]["phase"] = nxt
            continue
        event, payload = result
        core.handle_event({"event": event, "task_id": task_id, "payload": payload})
    raise SpecGap("handoff did not settle within 500 steps")


def resume(core, task_id):
    """daemon_restart_during_handoff: the transitions decide resume or handoff_blocked (and re-apply the write
    ban and the credential revocation); on resume the sequence continues from the phase they set."""
    with core.ports.store.handoff_lock(task_id):
        if core.snapshot()["tasks"][task_id]["task_state"]["state"] != "handoff":
            return {"applied": False}
        out = core.handle_event({"event": "daemon_restart_during_handoff", "task_id": task_id, "payload": {}})
        if out["applied"]:
            _run(core, task_id)
        return out
