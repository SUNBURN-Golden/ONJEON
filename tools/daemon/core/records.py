"""Journal records (core_contract.expected_outputs). The journal is append-only and lives in the store.

Every record passes the journal_text secret scan (preserve_manifest.secret_patterns.scan[journal_text], G38) before
it is appended: a matching string is replaced and only the match count is kept. The hit is queued in the store and
turned into a secret_detected event by the engine at the end of the operation (transition_engine.settle_secrets).
"""

from . import secret_scan
from .ports import SpecGap


def owner_stop_deadline(journal, task_id):
    """Find the current attempt's owner stop in both old and new journals.

    Older snapshots used the same timestamp for a switch and an owner stop. Each
    request_stop effect follows the transition that caused it in the same transaction.
    """
    deadline = None
    for record in reversed(journal):
        if record.get("task_id") != task_id:
            continue
        if record["kind"] == "side_effect_record":
            if record["id"] == "increment_attempt":
                break
            if record["id"] == "request_stop":
                deadline = record["args"]["deadline"]
        elif record["kind"] == "transition_record":
            if record["event"] == "owner_stop":
                return deadline
            deadline = None
    return None


class Recorder:
    def __init__(self, rules, clock):
        self.rules = rules
        self.clock = clock
        self._ids = set(rules.get("core_contract.expected_outputs.side_effect_ids"))
        self._noops = set(rules.noop_events)
        self._pats = secret_scan.patterns(rules)

    def _add(self, d, kind, **fields):
        clean, hits = secret_scan.redact(self._pats, fields)
        if hits:
            d.setdefault("secret_hits", []).append({"task_id": clean.get("task_id"), "scan_id": "journal_text",
                                                    "match_count": hits, "record_kind": kind})
        rec = {"seq": len(d["journal"]) + 1, "kind": kind}
        rec.update(clean)
        d["journal"].append(rec)
        return rec

    def transition(self, d, task_id, frm, to, event, cond_evaluated, source="transitions"):
        return self._add(d, "transition_record", task_id=task_id, **{"from": frm}, to=to, event=event,
                         at=self.clock.now(), cond_evaluated=cond_evaluated, source=source)

    def side_effect(self, d, task_id, sid, **args):
        if sid not in self._ids:
            raise SpecGap(f"side effect id not in expected_outputs.side_effect_ids: {sid}")
        return self._add(d, "side_effect_record", task_id=task_id, id=sid, at=self.clock.now(), args=args)

    def noop(self, d, task_id, noop_event, envelope_id=None, return_code=None, *, rejected_envelope=False, **extra):
        if noop_event is not None and noop_event not in self._noops:
            raise SpecGap(f"noop event not in noop_events: {noop_event}")
        if rejected_envelope:
            # A rejected envelope's ID is diagnostic data and has no authority over the lease.
            try:
                envelope_id, hits = secret_scan.redact(self._pats, envelope_id)
                if hits:
                    extra["match_count"] = hits
            except (secret_scan.ScanIncomplete, RecursionError):
                envelope_id = secret_scan.REDACTED
                extra["scan_incomplete"] = True
        rec = self._add(d, "noop_record", task_id=task_id, noop_event=noop_event, envelope_id=envelope_id,
                        at=self.clock.now(), return_code=return_code, **extra)
        if return_code:
            self.side_effect(d, task_id, "record_r_code", code=return_code, via="noop_record")
        return rec

    def returned(self, d, task_id, code):
        if not self.rules.return_code_known(code):
            raise SpecGap(f"return code not in return_codes: {code}")
        rec = self._add(d, "return_record", task_id=task_id, return_code=code,
                        to=self.rules.return_target(code), at=self.clock.now())
        self.side_effect(d, task_id, "record_r_code", code=code, via="return_record")
        return rec

    def intent(self, d, task_id, action, **args):
        return self._add(d, "intent_record", task_id=task_id, action=action, args=args, at=self.clock.now())

    def result(self, d, task_id, action, outcome, **args):
        return self._add(d, "result_record", task_id=task_id, action=action, outcome=outcome, args=args,
                         at=self.clock.now())

    def diagnostic(self, d, task_id, what, **fields):
        # Internal diagnostics. Not one of the contract's six record kinds.
        return self._add(d, "diagnostic_record", task_id=task_id, what=what, at=self.clock.now(), **fields)
