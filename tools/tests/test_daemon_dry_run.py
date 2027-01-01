"""Dry run of the daemon core (tools/daemon): the T-OP-00 scenarios run on the shared core with mock adapters.

What must hold:
- every scenario M1-M44 (05 §5, with M10a·M10b·M18a·M18b) ends with expected == actual on every check, and every
  required test id of T-OP-00 is run and no other id is (both directions, `dry_run.coverage`); checks marked GAP would be specification gaps and are listed, not hidden;
- the G29-G50 fields are read by the core (t_op_00_followups): the structure checks of tests_to_add hold on the file
  and the behavior checks hold on the core;
- the core reads only the fields of core_contract.reads: its view of the file has no prose `when`, `note` or `_`
  keys, and replacing or deleting every such key changes no result;
- the behavior comes from the data: changing one structured field (resend checks, handoff order, thresholds,
  expiry condition, guards, side effects, the read list ...) makes the scenario that depends on it fail, so the
  scenarios are not matched by separate logic;
- usage is recorded and never capped (U-05);
- static checks: no merge API, no network or CLI, no wall clock, no start-up feature, one writer of
  lease_generation, one tree identity function, no model identifiers, no dry-run branch in the core.
"""
import contextlib
import copy
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from daemon import dry_run, scenarios as sc, scenarios_flow as fl, static_checks  # noqa: E402
from daemon.core import Rules  # noqa: E402
from daemon.core.ports import PreconditionFailed  # noqa: E402
from daemon.mock_env import MockEnv  # noqa: E402

RULES = ROOT / "docs/blueprint/proposals/설계검토_결과/daemon_rules.json"
TASKS = ROOT / "tools/daemon/mock_tasks.json"
SPEC_TASKS = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
REPORTS = ROOT / "tools/daemon/reports"
UNITTEST_CAPTURE = [sys.executable, "-m", "tools.tests.test_daemon_dry_run", "--capture-unittest"]
SCEN = {e[0]: e for e in sc.SCENARIOS}
_CACHE = {}


def results():
    if not _CACHE:
        for e in sc.SCENARIOS:
            _CACHE[e[0]] = dry_run.run_scenario(e, str(RULES), str(TASKS))
    return _CACHE


def raw_rules():
    return json.loads(RULES.read_text(encoding="utf-8"))


def run_fn(fn, rules, tasks=None):
    """Checks of one scenario function; an exception counts as a failed check."""
    rep = sc.Report()
    try:
        fn(rep, rules, str(tasks or TASKS))
    except Exception as exc:  # noqa: BLE001 - a stopped core is a different result
        rep.checks.append({"name": "exception", "expected": None, "actual": repr(exc), "status": sc.FAIL})
    return rep.checks


def failing(checks):
    return [c for c in checks if c["status"] == sc.FAIL]


class StoreCopy(unittest.TestCase):
    """The store copies its whole state on every snapshot/transaction. The fast deep copy must stay
    a deep copy: equal to the original, isolated from it, and faithful to the tuples the journal
    holds (gate_evaluator GuardResult.items), not only to JSON."""

    def _state(self):
        return {"tasks": {"T": {"task_state": {"state": "building", "attempt": 2},
                                "outbox": [{"lease_id": "L", "guards": ("a", "b")}]}},
                "journal": [{"seq": 1, "kind": "transition_record",
                             "cond_evaluated": [{"left": {"guards": ("g0", "g1")}}]}],
                "nested": [({"k": [1, 2.5, True, None]},)]}

    def test_copy_state_equals_deepcopy_and_preserves_tuples(self):
        from daemon.mock_adapters import _copy_state
        data = self._state()
        out = _copy_state(data)
        self.assertEqual(out, data)
        self.assertEqual(out, copy.deepcopy(data))
        self.assertIsInstance(out["journal"][0]["cond_evaluated"][0]["left"]["guards"], tuple)
        self.assertIsInstance(out["nested"][0], tuple)

    def test_copy_state_is_isolated(self):
        from daemon.mock_adapters import _copy_state
        data = self._state()
        out = _copy_state(data)
        out["tasks"]["T"]["task_state"]["state"] = "returned"
        out["tasks"]["T"]["outbox"][0]["guards"] = ("changed",)
        out["journal"].append({"seq": 2})
        out["nested"][0][0]["k"].append(99)
        self.assertEqual(data, self._state())

    def test_snapshot_and_transaction_stay_isolated_and_keep_tuples(self):
        from daemon.mock_adapters import MemoryStore
        store = MemoryStore()
        with store.transaction() as d:
            d.update(self._state())
        snap = store.snapshot()
        self.assertEqual(snap, self._state())
        self.assertIsInstance(snap["journal"][0]["cond_evaluated"][0]["left"]["guards"], tuple)
        snap["tasks"]["T"]["task_state"]["state"] = "returned"
        self.assertEqual(store.snapshot()["tasks"]["T"]["task_state"]["state"], "building")
        # a committed transaction persists, and the tuple survives the copy
        with store.transaction() as d:
            d["tasks"]["T"]["outbox"][0]["guards"] = ("x",)
        self.assertEqual(store.snapshot()["tasks"]["T"]["outbox"][0]["guards"], ("x",))
        # a transaction that raises rolls back: all or nothing
        with self.assertRaises(RuntimeError):
            with store.transaction() as d:
                d["tasks"]["T"]["outbox"][0]["guards"] = ("y",)
                raise RuntimeError("boom")
        self.assertEqual(store.snapshot()["tasks"]["T"]["outbox"][0]["guards"], ("x",))

    def test_copy_state_matches_deepcopy_on_a_real_scenario_store(self):
        from daemon.mock_adapters import _copy_state
        env, _path = sc.handoff_bench(str(RULES), str(TASKS))
        env.clock.advance(1)
        sc.switch(env)
        data = env.store.snapshot()
        self.assertEqual(_copy_state(data), copy.deepcopy(data))


class ScenarioResults(unittest.TestCase):
    pass


def _make(mid):
    def test(self):
        res = results()[mid]
        self.assertIsNone(res["error"], res["error"])
        self.assertTrue(res["checks"], "scenario produced no checks")
        bad = failing(res["checks"])
        self.assertEqual(bad, [], "\n".join(f"{c['name']}\n  expected {c['expected']}\n  actual   {c['actual']}" for c in bad))
    return test


for _mid, _tid, *_ in sc.SCENARIOS:
    setattr(ScenarioResults, f"test_{_mid}_{_tid.replace('-', '_')}", _make(_mid))


class FencedWriteDedup(unittest.TestCase):
    EVENTS = ("push_requested", "pr_update_requested")

    def ready(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        lease = env.lease(sc.BASIC)
        request = {k: lease[k] for k in ("lease_id", "lease_generation", "fencing_token")}
        request.update(envelope_id="WRITE-1", sha="a" * 40, pr_number=3)
        return env, request

    def send(self, env, event, request):
        return env.event(event, sc.BASIC, **copy.deepcopy(request))

    def use_file_store(self, env, layout):
        from daemon.runner_verify.adapters import FileStore

        class ReceiverStore(FileStore):
            # MockRemote holds its store's _lock from the final lease read through the write.
            # Bind that interface to the same task fence as the file-backed receive hook.
            @property
            def _lock(self):
                return self.lease_fence(sc.BASIC)

        store = FileStore(layout)
        with store.transaction() as d:
            d.update(env.snap())
        env.ports.store = store
        env.ports.remote.store = ReceiverStore(layout)
        return store

    def test_replay_is_a_noop_even_after_core_restart(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                before = env.task(sc.BASIC)
                first = self.send(env, event, request)
                self.assertTrue(first["accepted"] and first["written"])
                seen = env.task(sc.BASIC)["inbox_seen"]
                self.assertEqual(len(seen), len(before["inbox_seen"]) + 1)
                env.new_core()
                m = sc.mark(env)
                again = self.send(env, event, request)
                self.assertEqual((again["accepted"], again["written"], again["noop"], again["reason"]),
                                 (False, False, "envelope_duplicate_delivery", "duplicate"))
                self.assertEqual(env.task(sc.BASIC)["inbox_seen"], seen)
                self.assertEqual(len(env.ports.remote.writes), 1)
                self.assertEqual(sc.tr(env.journal()[m:]), [])
                self.assertEqual(sc.se(env.journal(), "execute_write"), ["execute_write"])

    def test_distinct_ids_are_independent_writes(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                self.assertTrue(self.send(env, event, request)["written"])
                request["envelope_id"] = "WRITE-2"
                self.assertTrue(self.send(env, event, request)["written"])
                self.assertEqual(len(env.ports.remote.writes), 2)

    def test_dispatch_rejects_lease_replaced_ended_or_expired_after_commit(self):
        from daemon.runner_verify.adapters import FileStore, PushRemote
        from daemon.runner_verify.common import Layout
        for event in self.EVENTS:
            for backend in ("memory", "file"):
                for change in ("replace", "end", "expire"):
                    with self.subTest(event=event, backend=backend, change=change), tempfile.TemporaryDirectory() as tmp:
                        env, request = self.ready()
                        layout = Layout(tmp).make()
                        if backend == "file":
                            store = FileStore(layout)
                            with store.transaction() as d:
                                d.update(env.snap())
                            env.ports.store = store
                        # Exercise the real push adapter with a Git spy, never a Git/network write.
                        git, credentials = mock.Mock(), mock.Mock()
                        git._git.return_value.returncode = 0
                        env.ports.remote = PushRemote(layout, git, credentials, env.ports.store)
                        after_commit = env.core._after_commit

                        def interleave(out):
                            if out.get("writes"):
                                if change == "replace":
                                    env.builder_for(sc.BASIC).send_result(env.instr(sc.BASIC), "failed_tests")
                                    self.assertEqual(env.lease(sc.BASIC)["lease_generation"], 2)
                                elif change == "end":
                                    env.event("owner_cancelled", sc.BASIC)
                                    self.assertNotEqual(env.lease(sc.BASIC)["status"], "active")
                                else:
                                    env.clock.set(env.lease(sc.BASIC)["expires_at"] + 1)
                                credentials.entry.return_value = {
                                    "lease_id": env.lease(sc.BASIC)["lease_id"], "token": "fixture-credential"}
                            after_commit(out)

                        with mock.patch.object(env.core, "_after_commit", side_effect=interleave):
                            out = self.send(env, event, request)
                        self.assertEqual((out["accepted"], out["written"], out["noop"], out["return_code"]),
                                         (False, False, "late_envelope_rejected", "R-11"))
                        git._git.assert_not_called()
                        credentials.entry.assert_not_called()
                        self.assertFalse((layout.root / "remote_writes.jsonl").exists())
                        self.assertEqual(sc.se(env.journal(), "execute_write"), [])
                        self.assertFalse(self.send(env, event, request)["written"])

    def test_push_adapter_requires_the_requests_lease_credential(self):
        from daemon.core.ports import PushFailed
        from daemon.runner_verify.adapters import PushRemote
        from daemon.runner_verify.common import Layout
        request = {"lease_id": "L1", "sha": "a" * 40, "branch": "task/T-MOCK-BASIC-a1"}
        store = mock.Mock()
        store.snapshot.return_value = {"tasks": {sc.BASIC: {"lease_record": {
            "lease_id": "L1", "branch": "task/T-MOCK-BASIC-a1", "status": "active"}}}}
        for entry in (None, {"lease_id": "other", "token": "fixture-other"},
                      {"lease_id": "L1", "token": "fixture-revoked", "revoked_ns": 1}):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as tmp:
                git, credentials = mock.Mock(), mock.Mock()
                git._git.return_value.returncode = 0
                credentials.entry.return_value = entry
                remote = PushRemote(Layout(tmp).make(), git, credentials, store)
                with self.assertRaisesRegex(PushFailed, "permission_denied"):
                    remote.execute("push", sc.BASIC, request)
                credentials.entry.assert_called_once_with("builder_write_credential", sc.BASIC)
                git._git.assert_not_called()

        with tempfile.TemporaryDirectory() as tmp:
            git, credentials = mock.Mock(), mock.Mock()
            git._git.return_value.returncode = 0
            credentials.entry.return_value = {"lease_id": "L1", "token": "fixture-current"}
            remote = PushRemote(Layout(tmp).make(), git, credentials, store)
            remote.execute("push", sc.BASIC, request)
            self.assertEqual(git._git.call_args.kwargs["env"]["RV_PUSH_CREDENTIAL"], "fixture-current")

    def test_dispatch_serializes_lease_replacement_through_remote_execution(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from daemon.core import DaemonCore
        from daemon.runner_verify.adapters import FileStore
        from daemon.runner_verify.common import Layout
        for event in self.EVENTS:
            for backend in ("memory", "file"):
                with self.subTest(event=event, backend=backend), tempfile.TemporaryDirectory() as tmp:
                    env, request = self.ready()
                    if backend == "file":
                        layout = Layout(tmp).make()
                        self.use_file_store(env, layout)
                    ports = copy.copy(env.ports)
                    if backend == "file":
                        ports.store = FileStore(layout)  # independent adapter, same flock
                    other_core = DaemonCore(env.rules, ports)
                    result = env.builder_for(sc.BASIC).result_envelope(env.instr(sc.BASIC), "failed_tests")
                    started, release, attempting, replaced = Event(), Event(), Event(), Event()
                    # Pause the receiver at the write itself, after its final lease check.
                    writes = env.ports.remote.writes

                    def write(item):
                        started.set()
                        self.assertTrue(release.wait(timeout=10))
                        self.assertEqual(env.lease(sc.BASIC)["lease_generation"], request["lease_generation"])
                        writes.append(item)

                    def replace():
                        attempting.set()
                        out = other_core.submit_envelope(sc.BASIC, "result", result)
                        replaced.set()
                        return out

                    with mock.patch.object(env.ports.remote, "writes", wraps=writes) as sink, ThreadPoolExecutor(max_workers=2) as pool:
                        sink.append.side_effect = write
                        sending = pool.submit(self.send, env, event, request)
                        try:
                            self.assertTrue(started.wait(timeout=10))
                            replacing = pool.submit(replace)
                            self.assertTrue(attempting.wait(timeout=10))
                            self.assertFalse(replaced.wait(timeout=0.1), "lease replaced during remote execution")
                            self.assertFalse(replacing.done())
                        finally:
                            release.set()
                        self.assertTrue(sending.result(timeout=10)["written"])
                        self.assertTrue(replacing.result(timeout=10)["accepted"])
                    self.assertEqual(env.lease(sc.BASIC)["lease_generation"], 2)
                    self.assertEqual(len(env.ports.remote.writes), 1)
                    self.assertEqual(env.ports.remote.writes[0][2:], (request["lease_generation"], request["envelope_id"]))

    def test_replacement_in_transit_rejects_the_previous_generations_write(self):
        from daemon.runner_verify.common import Layout

        for event in self.EVENTS:
            for backend in ("memory", "file"):
                with self.subTest(event=event, backend=backend), tempfile.TemporaryDirectory() as tmp:
                    env, request = self.ready()
                    if backend == "file":
                        self.use_file_store(env, Layout(tmp).make())
                    execute = env.ports.remote.execute

                    def replace_before_receipt(*args):
                        retry = env.builder_for(sc.BASIC).send_result(env.instr(sc.BASIC), "failed_tests")
                        self.assertTrue(retry["accepted"])
                        self.assertEqual(env.lease(sc.BASIC)["lease_generation"], 2)
                        return execute(*args)

                    with mock.patch.object(env.ports.remote, "execute", side_effect=replace_before_receipt):
                        out = self.send(env, event, request)
                    self.assertEqual((out["written"], out["noop"], out["return_code"]),
                                     (False, "late_envelope_rejected", "R-11"))
                    self.assertEqual(env.ports.remote.writes, [])
                    self.assertEqual(sc.se(env.journal(), "execute_write"), [])
                    self.assertFalse(self.send(env, event, request)["written"])

    def test_file_dispatch_guard_blocks_another_process_without_a_transaction(self):
        import subprocess
        from daemon.runner_verify.adapters import FileStore
        from daemon.runner_verify.common import Layout
        with tempfile.TemporaryDirectory() as tmp:
            store = FileStore(Layout(tmp).make())
            with store.transaction() as d:
                d["tasks"]["probe"] = "before"
            source = ("import sys\n"
                      f"sys.path.insert(0, {str(ROOT / 'tools')!r})\n"
                      "from daemon.runner_verify.adapters import FileStore\n"
                      "from daemon.runner_verify.common import Layout\n"
                      f"store = FileStore(Layout({tmp!r}))\n"
                      "print('attempting', flush=True)\n"
                      "with store.transaction() as d: d['tasks']['probe'] = 'after'\n")
            process = None
            try:
                with store.lease_fence("probe"):
                    d = store.snapshot()
                    self.assertEqual(d["tasks"]["probe"], "before")
                    d["tasks"]["probe"] = "snapshot-only"
                    process = subprocess.Popen([sys.executable, "-I", "-c", source], stdout=subprocess.PIPE,
                                               stderr=subprocess.PIPE, text=True)
                    self.assertEqual(process.stdout.readline().strip(), "attempting")
                    with self.assertRaises(subprocess.TimeoutExpired):
                        process.communicate(timeout=0.1)
                    self.assertEqual(store.snapshot()["tasks"]["probe"], "before")
                _, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertEqual(store.snapshot()["tasks"]["probe"], "after")
            finally:
                if process is not None:
                    if process.poll() is None:
                        process.kill()
                    process.communicate()

    def test_heartbeats_commit_while_remote_dispatch_is_blocked(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from daemon.core import DaemonCore
        from daemon.runner_verify.adapters import FileStore
        from daemon.runner_verify.common import Layout
        for event in self.EVENTS:
            with self.subTest(event=event), tempfile.TemporaryDirectory() as tmp:
                env, request = self.ready()
                layout = Layout(tmp).make()
                self.use_file_store(env, layout)
                ports = copy.copy(env.ports)
                ports.store = FileStore(layout)  # independent adapter, same flock
                other_core = DaemonCore(env.rules, ports)
                started, release = Event(), Event()
                execute = env.ports.remote.execute

                def write(*args):
                    started.set()
                    self.assertTrue(release.wait(timeout=10))
                    return execute(*args)

                def heartbeat(n):
                    inst = env.instr(sc.BASIC)
                    payload = env.builder_for(sc.BASIC).heartbeat_envelope(inst, envelope_id=f"DURING-WRITE-{n}")
                    return other_core.submit_envelope(sc.BASIC, "heartbeat", payload)

                with mock.patch.object(env.ports.remote, "execute", side_effect=write), ThreadPoolExecutor(max_workers=2) as pool:
                    sending = pool.submit(self.send, env, event, request)
                    try:
                        self.assertTrue(started.wait(timeout=5))
                        for n in range(3):
                            env.clock.sleep(env.rules.number("concurrency.lease.heartbeat_s"))
                            self.assertTrue(pool.submit(heartbeat, n).result(timeout=3)["accepted"])
                            self.assertEqual(env.lease(sc.BASIC)["last_heartbeat_at"], env.clock.now())
                        other_core.tick()
                        self.assertEqual(env.lease(sc.BASIC)["status"], "active")
                        self.assertFalse(sending.done())
                    finally:
                        release.set()
                    self.assertTrue(sending.result(timeout=5)["written"])
                self.assertEqual(len(env.ports.remote.writes), 1)

    def test_missing_identity_is_rejected_without_marking_seen(self):
        for event in self.EVENTS:
            for field in ("envelope_id", "lease_id", "lease_generation", "fencing_token"):
                for value in (None, "absent"):
                    with self.subTest(event=event, field=field, value=value):
                        env, request = self.ready()
                        before = env.task(sc.BASIC)
                        request.pop(field)
                        if value is None:
                            request[field] = None
                        out = self.send(env, event, request)
                        self.assertEqual((out["accepted"], out["written"], out["return_code"]), (False, False, "R-13"))
                        self.assertEqual(env.task(sc.BASIC), before)
                        self.assertEqual(env.ports.remote.writes, [])

    def test_remote_observes_committed_identity_and_transition_outside_transaction(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                before = env.task(sc.BASIC)
                transaction = env.store.transaction
                active = []

                @contextlib.contextmanager
                def tracked(task_id=None):
                    with transaction(task_id) as d:
                        active.append(True)
                        try:
                            yield d
                        finally:
                            active.pop()

                def execute(kind, task_id, payload):
                    self.assertEqual(active, [])
                    self.assertEqual(task_id, sc.BASIC)
                    expected = dict(request, kind=kind, via="daemon")
                    if kind == "push":
                        expected["branch"] = before["lease_record"]["branch"]
                    self.assertEqual(payload, expected)
                    committed = env.snap()
                    self.assertEqual(len(committed["tasks"][task_id]["inbox_seen"]), len(before["inbox_seen"]) + 1)
                    self.assertEqual(sc.tr(committed["journal"])[-1], ("building", "building", event))
                    return True

                with mock.patch.object(env.store, "transaction", tracked), mock.patch.object(env.ports.remote, "execute", side_effect=execute) as remote:
                    self.assertTrue(self.send(env, event, request)["written"])
                    remote.assert_called_once()

    def test_effect_failure_rolls_back_without_remote_write_and_allows_retry(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                before = env.snap()
                with mock.patch.object(env.core.rec, "transition", side_effect=RuntimeError("effect failed")):
                    with self.assertRaisesRegex(RuntimeError, "effect failed"):
                        self.send(env, event, request)
                self.assertEqual(env.snap(), before)
                self.assertEqual(env.ports.remote.writes, [])
                self.assertTrue(self.send(env, event, request)["written"])
                self.assertEqual(len(env.ports.remote.writes), 1)

    def test_commit_failure_never_writes_remote_and_allows_retry(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                before = env.snap()
                transaction = env.store.transaction

                @contextlib.contextmanager
                def fail_commit(task_id=None):
                    with transaction(task_id) as d:
                        yield d
                        raise OSError("commit failed")

                with mock.patch.object(env.store, "transaction", fail_commit):
                    with self.assertRaisesRegex(OSError, "commit failed"):
                        self.send(env, event, request)
                self.assertEqual(env.snap(), before)
                self.assertEqual(env.ports.remote.writes, [])
                self.assertTrue(self.send(env, event, request)["written"])

    def test_concurrent_replay_dispatches_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                barrier = Barrier(8)

                def send(_):
                    barrier.wait(timeout=10)
                    return self.send(env, event, request)

                with ThreadPoolExecutor(max_workers=8) as pool:
                    outs = list(pool.map(send, range(8)))
                self.assertEqual(sum(o["written"] for o in outs), 1)
                self.assertEqual(sum(o["noop"] == "envelope_duplicate_delivery" for o in outs), 7)
                self.assertEqual(len(env.ports.remote.writes), 1)

    def test_late_precedes_duplicate_but_duplicate_precedes_expiry(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                self.send(env, event, request)
                env.clock.set(env.lease(sc.BASIC)["expires_at"] + 1)
                out = self.send(env, event, request)
                self.assertEqual(out["noop"], "envelope_duplicate_delivery")
                request["envelope_id"] = "WRITE-NEW"
                out = self.send(env, event, request)
                self.assertEqual((out["noop"], out["return_code"]), ("late_envelope_rejected", "R-11"))
                env, request = self.ready()
                self.send(env, event, request)
                env.builder_for(sc.BASIC).send_result(env.instr(sc.BASIC), "failed_tests")
                out = self.send(env, event, request)
                self.assertEqual((out["noop"], out["return_code"]), ("late_envelope_rejected", "R-11"))
                self.assertEqual(len(env.ports.remote.writes), 1)

    def test_remote_error_keeps_committed_identity_and_does_not_repeat_ambiguous_write(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                execute = env.ports.remote.execute

                def uncertain_write(*args):
                    execute(*args)
                    raise OSError("remote outcome unknown")

                with mock.patch.object(env.ports.remote, "execute", side_effect=uncertain_write) as remote:
                    with self.assertRaisesRegex(OSError, "remote outcome unknown"):
                        self.send(env, event, request)
                    env.new_core()
                    again = self.send(env, event, request)
                    self.assertEqual((again["written"], again["noop"]), (False, "envelope_duplicate_delivery"))
                    remote.assert_called_once()
                self.assertEqual(len(env.ports.remote.writes), 1)
                self.assertEqual(sc.se(env.journal(), "execute_write"), [])

    def test_crash_after_commit_before_dispatch_keeps_intent_without_automatic_resend(self):
        from daemon.core.ports import SimulatedCrash
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                with mock.patch.object(env.core, "_after_commit", side_effect=SimulatedCrash("committed")):
                    with self.assertRaises(SimulatedCrash):
                        self.send(env, event, request)
                self.assertEqual(env.ports.remote.writes, [])
                intents = [r for r in env.journal() if r["kind"] == "intent_record" and r["action"] == "execute_write"]
                self.assertEqual([r["args"]["envelope_id"] for r in intents], [request["envelope_id"]])
                env.new_core()
                self.assertEqual(self.send(env, event, request)["noop"], "envelope_duplicate_delivery")
                self.assertEqual(env.ports.remote.writes, [])

    def test_completion_record_failure_does_not_unclaim_successful_remote_write(self):
        for event in self.EVENTS:
            with self.subTest(event=event):
                env, request = self.ready()
                with mock.patch.object(env.core.rec, "side_effect", side_effect=OSError("completion record failed")):
                    with self.assertRaisesRegex(OSError, "completion record failed"):
                        self.send(env, event, request)
                self.assertEqual(len(env.ports.remote.writes), 1)
                env.new_core()
                self.assertEqual(self.send(env, event, request)["noop"], "envelope_duplicate_delivery")
                self.assertEqual(len(env.ports.remote.writes), 1)

    def test_file_store_releases_transaction_before_dispatch_and_persists_dedup(self):
        from daemon.runner_verify.common import Layout
        for event in self.EVENTS:
            with self.subTest(event=event), tempfile.TemporaryDirectory() as tmp:
                env, request = self.ready()
                store = self.use_file_store(env, Layout(tmp).make())
                execute = env.ports.remote.execute

                def write(*args):
                    self.assertEqual(len(store.snapshot()["tasks"][sc.BASIC]["inbox_seen"]), 2)
                    with store.transaction() as d:
                        d["dispatch_test"] = "committed"
                        # Dispatch can open a transaction. A nested write must still fail before it can
                        # overwrite the outer transaction's snapshot or block on its own store lock.
                        with self.assertRaises(RuntimeError):
                            with store.transaction():
                                pass
                    return execute(*args)

                with mock.patch.object(env.ports.remote, "execute", side_effect=write):
                    self.assertTrue(self.send(env, event, request)["written"])
                env.new_core()
                self.assertEqual(env.snap()["dispatch_test"], "committed")
                self.assertEqual(self.send(env, event, request)["noop"], "envelope_duplicate_delivery")
                self.assertEqual(len(env.ports.remote.writes), 1)


    def test_cancelled_pr_update_is_not_recorded_as_written(self):
        from daemon.runner_verify.adapters import PushRemote
        from daemon.runner_verify.common import Layout, read_jsonl

        for backend in ("fixture", "bare_remote"):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as tmp:
                env, request = self.ready()
                layout = Layout(tmp).make()
                if backend == "bare_remote":
                    env.ports.remote = PushRemote(layout, mock.Mock(), mock.Mock(), env.store)
                    live = self.send(env, "pr_update_requested", dict(request, envelope_id="PR-STUB"))
                    self.assertEqual((live["accepted"], live["written"]), (True, False))
                execute = env.ports.remote.execute

                def cancel_during_dispatch(*args):
                    self.assertTrue(env.event("owner_cancelled", sc.BASIC)["applied"])
                    return execute(*args)

                with mock.patch.object(env.ports.remote, "execute", side_effect=cancel_during_dispatch):
                    out = self.send(env, "pr_update_requested", request)
                self.assertEqual((out["written"], out["noop"], out["return_code"]),
                                 (False, "late_envelope_rejected", "R-11"))
                self.assertEqual(sc.se(env.journal(), "execute_write"), [])
                if backend == "fixture":
                    self.assertEqual(env.ports.remote.writes, [])
                else:
                    self.assertFalse(read_jsonl(layout.root / "remote_writes.jsonl")[-1]["executed"])


class EnvelopeIdentityTypes(unittest.TestCase):
    """Audit 6: wire identity types cannot create a second spelling of an accepted envelope."""

    def ready(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        return env

    def messages(self, env):
        builder, instr = env.builder_for(sc.BASIC), env.instr(sc.BASIC)
        return {
            "heartbeat": builder.heartbeat_envelope(instr),
            "first_heartbeat": builder.heartbeat_envelope(instr),
            "result": builder.result_envelope(instr, "lease_invalid"),
            "switch_signal": builder.signal_envelope(instr),
            "fence_violation": dict(builder.heartbeat_envelope(instr), kind="direct_push", observed_at=env.clock.now()),
        }

    def test_identity_fields_reject_wrong_types_without_consuming_the_id(self):
        cases = {
            "lease_generation": (True, False, 1.0, "1", [], {}),
            "fencing_token": (True, False, 1.0, "1", [], {}),
            "envelope_id": (True, 1, 1.0, [], {}, "", " "),
            "lease_id": (True, 1, 1.0, [], {}, "", " "),
            "task_id": (True, 1, 1.0, [], {}, "", " "),
        }
        for msg_type in self.messages(self.ready()):
            for field, values in cases.items():
                for value in values:
                    with self.subTest(msg_type=msg_type, field=field, value=value):
                        env = self.ready()
                        valid = self.messages(env)[msg_type]
                        before = env.task(sc.BASIC)
                        out = env.submit(sc.BASIC, msg_type, dict(valid, **{field: value}))
                        self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                                         (False, "envelope_rejected_invalid", "R-13"))
                        self.assertEqual(env.task(sc.BASIC), before)
                        corrected = env.submit(sc.BASIC, msg_type, valid)
                        if msg_type == "fence_violation":
                            self.assertEqual(corrected["reason"], "current_lease_violation")
                            self.assertEqual(corrected["return_code"], "R-11")
                        else:
                            self.assertTrue(corrected["accepted"])

    def test_bool_and_float_replay_cannot_be_accepted_twice(self):
        for msg_type in ("heartbeat", "result"):
            for value in (True, 1.0):
                for malformed_first in (False, True):
                    with self.subTest(msg_type=msg_type, value=value, malformed_first=malformed_first):
                        env = self.ready()
                        valid = self.messages(env)[msg_type]
                        malformed = dict(valid, lease_generation=value, fencing_token=value)
                        ordered = (malformed, valid) if malformed_first else (valid, malformed)
                        outs = [env.submit(sc.BASIC, msg_type, e) for e in ordered]
                        self.assertEqual(sum(o["accepted"] for o in outs), 1)
                        seen = env.task(sc.BASIC)["inbox_seen"]
                        env.new_core()
                        self.assertEqual(env.submit(sc.BASIC, msg_type, valid)["noop"], "envelope_duplicate_delivery")
                        self.assertEqual(env.task(sc.BASIC)["inbox_seen"], seen)

    def test_receiver_does_not_start_for_bool_or_float_fencing_fields(self):
        from daemon.core.envelope_validator import receiver_validation
        for field in ("lease_generation", "fencing_token"):
            for value in (True, 1.0, "1"):
                with self.subTest(field=field, value=value):
                    env = self.ready()
                    instr = dict(env.instr(sc.BASIC), **{field: value})
                    self.assertFalse(receiver_validation(env.rules, instr, env.core, env.clock)[0])

    def test_result_and_signal_attempt_is_an_int(self):
        for msg_type in ("result", "switch_signal"):
            for value in (True, 1.0, "1", [], {}):
                with self.subTest(msg_type=msg_type, value=value):
                    env = self.ready()
                    valid = self.messages(env)[msg_type]
                    before = env.task(sc.BASIC)
                    out = env.submit(sc.BASIC, msg_type, dict(valid, attempt=value))
                    self.assertEqual((out["accepted"], out["return_code"]), (False, "R-13"))
                    self.assertEqual(env.task(sc.BASIC), before)

    def test_predicate_equality_is_type_strict_including_nested_values(self):
        from daemon.core.gate_evaluator import Ctx
        for left, right in ((True, 1), (False, 0), (1, 1.0), ("1", 1),
                            ([True], [1]), ({"generation": True}, {"generation": 1})):
            with self.subTest(left=left, right=right):
                self.assertFalse(Ctx._compare(left, "==", right))
                self.assertTrue(Ctx._compare(left, "!=", right))
        for value in (True, False, 1, 1.0, "1", None, [1], {"generation": 1}):
            self.assertTrue(Ctx._compare(value, "==", copy.deepcopy(value)))
            self.assertFalse(Ctx._compare(value, "!=", copy.deepcopy(value)))

    def test_invalid_identity_has_no_dedup_key_and_valid_keys_stay_compatible(self):
        from daemon.core.envelope_validator import dedup_key
        env = self.ready()
        envelope = self.messages(env)["heartbeat"]
        self.assertEqual(dedup_key(env.rules, sc.BASIC, "heartbeat", envelope),
                         f"{sc.BASIC}|1|signal|{envelope['envelope_id']}")
        for field, value in (("lease_generation", True), ("lease_generation", 1.0),
                             ("envelope_id", 1), ("envelope_id", [])):
            with self.subTest(field=field, value=value):
                self.assertIsNone(dedup_key(env.rules, sc.BASIC, "heartbeat", dict(envelope, **{field: value})))

    def test_text_envelope_ids_remain_opaque_and_distinct(self):
        env = self.ready()
        envelope = self.messages(env)["heartbeat"]
        for envelope_id in ("1", "True", "a|b", "a", "a|b|c"):
            with self.subTest(envelope_id=envelope_id):
                request = dict(envelope, envelope_id=envelope_id)
                self.assertTrue(env.submit(sc.BASIC, "heartbeat", request)["accepted"])
                self.assertEqual(env.submit(sc.BASIC, "heartbeat", request)["noop"], "envelope_duplicate_delivery")


class FencedWriteIdentityTypes(unittest.TestCase):
    EVENTS = FencedWriteDedup.EVENTS
    ready = FencedWriteDedup.ready
    send = FencedWriteDedup.send

    def test_invalid_identity_never_writes_or_claims_the_request(self):
        for event in self.EVENTS:
            for field, values in {
                "lease_generation": (True, False, 1.0, "1", [], {}),
                "fencing_token": (True, False, 1.0, "1", [], {}),
                "envelope_id": (True, 1, 1.0, [], {}, "", " "),
                "lease_id": (True, 1, 1.0, [], {}, "", " "),
            }.items():
                for value in values:
                    with self.subTest(event=event, field=field, value=value):
                        env, valid = self.ready()
                        before = env.task(sc.BASIC)
                        out = self.send(env, event, dict(valid, **{field: value}))
                        self.assertEqual((out["accepted"], out["written"], out["return_code"]), (False, False, "R-13"))
                        self.assertEqual(env.task(sc.BASIC), before)
                        self.assertEqual(env.ports.remote.writes, [])
                        self.assertTrue(self.send(env, event, valid)["written"])

    def test_replay_deduplicates_by_envelope_id_with_changed_payload_and_event(self):
        from daemon.runner_verify.adapters import FileStore
        from daemon.runner_verify.common import Layout
        for file_store in (False, True):
            for event in self.EVENTS:
                with self.subTest(file_store=file_store, event=event), tempfile.TemporaryDirectory() as tmp:
                    env, request = self.ready()
                    if file_store:
                        layout = Layout(tmp).make()
                        store = FileStore(layout)
                        with store.transaction() as d:
                            d.update(env.snap())
                        env.ports.store = store
                        env.new_core()
                    self.assertTrue(self.send(env, event, request)["written"])
                    seen = env.task(sc.BASIC)["inbox_seen"]
                    if file_store:
                        env.ports.store = FileStore(layout)
                    env.new_core()
                    replay = dict(request, sha="b" * 40, pr_number=7)
                    for replay_event in self.EVENTS:
                        out = self.send(env, replay_event, replay)
                        self.assertEqual((out["written"], out["noop"]), (False, "envelope_duplicate_delivery"))
                    for value in (True, 1.0, "1"):
                        out = self.send(env, event, dict(replay, lease_generation=value))
                        self.assertFalse(out["written"])
                    self.assertEqual(env.task(sc.BASIC)["inbox_seen"], seen)
                    self.assertEqual(len(env.ports.remote.writes), 1)
                    self.assertTrue(self.send(env, event, dict(request, envelope_id="WRITE-2"))["written"])


class PushRefspecFencing(unittest.TestCase):
    """Fenced pushes bind the destination to the stored lease and validate the SHA before claiming the request."""

    BAD_SHA = ["--receive-pack=/bin/sh", "--force", "+" + "a" * 40, "a" * 39, "a" * 41, "g" * 40, "A" * 40,
               "a" * 40 + "\n", " " + "a" * 39, "", None, 40, ["a" * 40], {"sha": "a" * 40}]
    BAD_BRANCH = ["main", "release/1", "task/T-MOCK-OTHER-a1", "task/T-MOCK-BASIC-a2", "--receive-pack=/bin/sh",
                  "+task/T-MOCK-BASIC-a1", "task/T-MOCK-BASIC-a1:refs/heads/main", "task/T-MOCK-BASIC-a1 --force",
                  "task/../main", "", None, 7, ["task/T-MOCK-BASIC-a1"]]

    def ready(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        lease = env.lease(sc.BASIC)
        request = {k: lease[k] for k in ("lease_id", "lease_generation", "fencing_token", "branch")}
        request.update(envelope_id="REFSPEC-1", via="daemon", sha="a" * 40)
        return env, request

    def send(self, env, request):
        return env.event("push_requested", sc.BASIC, **copy.deepcopy(request))

    def assert_invalid(self, env, request, before):
        m = sc.mark(env)
        out = self.send(env, request)
        self.assertEqual((out["accepted"], out["written"], out["noop"], out["return_code"]),
                         (False, False, "envelope_rejected_invalid", "R-13"))
        self.assertEqual(env.task(sc.BASIC), before)
        self.assertEqual(env.ports.remote.writes, [])
        noops = [r for r in env.journal()[m:] if r["kind"] == "noop_record"]
        self.assertEqual([(r["noop_event"], r["return_code"], r.get("failed_check")) for r in noops],
                         [("envelope_rejected_invalid", "R-13", "push_refspec")])
        self.assertEqual(sc.tr(env.journal()[m:]), [])

    def test_invalid_sha_is_rejected_without_write_or_claim(self):
        for sha in self.BAD_SHA + ["absent"]:
            with self.subTest(sha=sha):
                env, request = self.ready()
                before = env.task(sc.BASIC)
                if sha == "absent":
                    request.pop("sha")
                else:
                    request["sha"] = sha
                self.assert_invalid(env, request, before)

    def test_push_uses_stored_branch_and_core_via_with_or_without_legacy_fields(self):
        for extra in [{}] + [dict(branch=branch, via="builder", kind="pr_update") for branch in self.BAD_BRANCH]:
            with self.subTest(extra=extra):
                env, request = self.ready()
                branch = env.lease(sc.BASIC)["branch"]
                wire = {k: v for k, v in request.items() if k not in ("branch", "via")}
                wire.update(extra)
                original = copy.deepcopy(wire)
                with mock.patch.object(env.ports.remote, "execute", wraps=env.ports.remote.execute) as execute:
                    out = env.core.handle_event({"event": "push_requested", "task_id": sc.BASIC, "payload": wire})
                self.assertTrue(out["accepted"] and out["written"])
                execute.assert_called_once_with("push", sc.BASIC, dict(wire, kind="push", via="daemon", branch=branch))
                self.assertEqual(wire, original)

    def test_missing_or_malformed_stored_branch_is_rejected_without_claim(self):
        for branch in (None, "", 7):
            with self.subTest(branch=branch):
                env, request = self.ready()
                with env.ports.store.transaction() as d:
                    d["tasks"][sc.BASIC]["lease_record"]["branch"] = branch
                before = env.task(sc.BASIC)
                self.assert_invalid(env, request, before)

    def test_rejected_request_is_not_claimed_and_a_corrected_resend_is_written(self):
        env, request = self.ready()
        request["sha"] = "--receive-pack=/bin/sh"
        self.assertFalse(self.send(env, request)["written"])
        request["sha"] = "a" * 40  # same envelope_id: the rejection did not claim it
        out = self.send(env, request)
        self.assertTrue(out["accepted"] and out["written"])
        self.assertEqual(len(env.ports.remote.writes), 1)

    def test_pr_update_needs_no_refspec_or_via_and_dispatches_with_core_via(self):
        for extra in ({}, {"via": {"source": "builder"}, "kind": "push"}):
            with self.subTest(extra=extra):
                env, request = self.ready()
                pr = {k: request[k] for k in ("lease_id", "lease_generation", "fencing_token", "envelope_id")}
                pr.update(pr_number=3, **extra)
                with mock.patch.object(env.ports.remote, "execute", wraps=env.ports.remote.execute) as execute:
                    out = env.event("pr_update_requested", sc.BASIC, **pr)
                self.assertTrue(out["accepted"] and out["written"])
                execute.assert_called_once_with("pr_update", sc.BASIC, dict(pr, kind="pr_update", via="daemon"))

    def test_late_and_duplicate_precedence_is_unchanged(self):
        # a late lease is R-11 even with an invalid refspec
        env, request = self.ready()
        old = copy.deepcopy(request)
        env.builder_for(sc.BASIC).send_result(env.instr(sc.BASIC), "failed_tests")
        env.run_builders("first_heartbeat")
        old["sha"] = "--receive-pack=/bin/sh"
        out = self.send(env, old)
        self.assertEqual((out["noop"], out["return_code"]), ("late_envelope_rejected", "R-11"))
        # a claimed envelope stays a duplicate even when the redelivery carries an invalid refspec
        env, request = self.ready()
        self.assertTrue(self.send(env, request)["written"])
        request["sha"] = "+" + "a" * 40
        out = self.send(env, request)
        self.assertEqual((out["noop"], out["return_code"]), ("envelope_duplicate_delivery", None))

    def test_the_dispatch_recheck_evaluates_the_same_check(self):
        from daemon.core import fencing
        env, request = self.ready()
        d = env.snap()
        failed = fencing.check_write(env.core, d, sc.BASIC, "push_requested",
                                     dict(request, kind="push", sha="--receive-pack=/bin/sh"), claimed=True)
        self.assertEqual(failed["id"], "push_refspec")
        failed = fencing.check_write(env.core, d, sc.BASIC, "push_requested",
                                     dict(request, kind="push", branch="task/T-MOCK-BASIC-a2"), claimed=True)
        self.assertEqual(failed["id"], "push_refspec")
        failed = fencing.check_write(env.core, d, sc.BASIC, "push_requested",
                                     dict(request, kind="push", via="builder"), claimed=True)
        self.assertEqual(failed["id"], "via_daemon")
        ok = fencing.check_write(env.core, d, sc.BASIC, "push_requested", dict(request, kind="push"), claimed=True)
        self.assertIsNone(ok)

    def test_the_check_comes_from_the_rules_data(self):
        def drop(raw):
            checks = raw["core_contract"]["operations"]["fenced_write"]["checks"]
            checks[:] = [c for c in checks if c["id"] != "push_refspec"]
        env = MockEnv(_mutated(drop), str(TASKS))
        env.bring_to_building(sc.BASIC)
        lease = env.lease(sc.BASIC)
        request = {k: lease[k] for k in ("lease_id", "lease_generation", "fencing_token", "branch")}
        request.update(envelope_id="REFSPEC-MUT", via="daemon", sha="--receive-pack=/bin/sh")
        out = env.event("push_requested", sc.BASIC, **request)
        self.assertTrue(out["written"], "without the data check the malicious refspec reaches the remote adapter")


class IsolateFlock(unittest.TestCase):
    def setUp(self):
        from daemon.core import DaemonCore, handoff
        from daemon.runner_verify.adapters import FileStore
        from daemon.runner_verify.common import Layout

        self.env = env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.HANDOFF)
        env.bring_to_building(sc.OTHER)
        inst = env.instr(sc.HANDOFF)
        with mock.patch.object(handoff, "run"):
            signal = env.builder_for(sc.HANDOFF).signal_envelope(inst)
            self.assertTrue(env.submit(sc.HANDOFF, "switch_signal", signal)["accepted"])
        self.layout = Layout(self.enterContext(tempfile.TemporaryDirectory())).make()
        store = FileStore(self.layout)
        with store.transaction() as d:
            d.update(env.snap())
            d["tasks"][sc.HANDOFF]["handoff_record"]["phase"] = "isolate"
        env.ports.store = store
        ports = copy.copy(env.ports)
        ports.store = FileStore(self.layout)
        self.other = DaemonCore(env.rules, ports)
        self.before_restart = env.snap()

    def results(self):
        return [r for r in self.env.journal() if r["kind"] == "result_record" and r["action"] == "isolate"]

    def test_isolation_does_not_block_heartbeats_or_publish_a_cancelled_phase(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from daemon.core import handoff

        env = self.env
        started, release = Event(), Event()
        readonly = env.ports.worktree.set_readonly

        def block(path):
            started.set()
            self.assertTrue(release.wait(timeout=10))
            readonly(path)

        with mock.patch.object(env.ports.worktree, "set_readonly", side_effect=block), ThreadPoolExecutor(2) as pool:
            isolating = pool.submit(handoff.step_isolate, env.core, sc.HANDOFF)
            try:
                self.assertTrue(started.wait(timeout=5))
                for _ in range(3):
                    env.clock.sleep(env.rules.number("concurrency.lease.heartbeat_s"))
                    heartbeat = env.builder_for(sc.OTHER).heartbeat_envelope(env.instr(sc.OTHER))
                    self.assertTrue(pool.submit(self.other.submit_envelope, sc.OTHER, "heartbeat", heartbeat)
                                    .result(timeout=3)["accepted"])
                pool.submit(self.other.tick).result(timeout=3)
                self.assertEqual(env.lease(sc.OTHER)["status"], "active")
                self.assertEqual(self.results(), [])
                cancelled = pool.submit(self.other.handle_event, {"task_id": sc.HANDOFF, "event": "owner_cancelled"})
                self.assertTrue(cancelled.result(timeout=3)["applied"])
                self.assertFalse(isolating.done())
            finally:
                release.set()
            isolating.result(timeout=5)
        task = env.task(sc.HANDOFF)
        self.assertEqual(task["task_state"]["state"], "cancelled")
        self.assertEqual(task["handoff_record"]["phase"], "isolate")
        self.assertEqual(self.results(), [])

    def test_isolation_failure_leaves_the_phase_retryable(self):
        from daemon.core import handoff

        env = self.env
        with mock.patch.object(env.ports.credentials, "revoke", side_effect=OSError("isolation interruption")):
            with self.assertRaisesRegex(OSError, "isolation interruption"):
                handoff.step_isolate(env.core, sc.HANDOFF)
        self.assertTrue(any(r["kind"] == "intent_record" and r["action"] == "isolate" for r in env.journal()))
        self.assertEqual(self.results(), [])
        self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["phase"], "isolate")

        handoff.step_isolate(self.other, sc.HANDOFF)
        record = env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["phase"], "confirm_quiescent")
        self.assertTrue(record["worktree_readonly"])
        self.assertIn("builder_write_credential", record["credentials_revoked"])
        self.assertEqual([r["outcome"] for r in self.results()], ["isolated"])

    def test_restart_at_isolate_does_not_hold_the_store_during_cleanup(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        env = self.env
        revoking, revoked, setting_readonly, readonly_set = (Event() for _ in range(4))
        revoke = env.ports.credentials.revoke
        readonly = env.ports.worktree.set_readonly

        def pause_revocation(*args):
            revoking.set()
            self.assertTrue(revoked.wait(timeout=10))
            return revoke(*args)

        def pause_readonly(path):
            setting_readonly.set()
            self.assertTrue(readonly_set.wait(timeout=10))
            return readonly(path)

        with (mock.patch.object(env.ports.credentials, "revoke", side_effect=pause_revocation),
              mock.patch.object(env.ports.worktree, "set_readonly", side_effect=pause_readonly),
              ThreadPoolExecutor(2) as pool):
            restarting = pool.submit(env.core.restart)
            try:
                for paused, released in ((revoking, revoked), (setting_readonly, readonly_set)):
                    self.assertTrue(paused.wait(timeout=5))
                    for _ in range(3):
                        env.clock.advance(env.rules.number("concurrency.lease.heartbeat_s"))
                        heartbeat = env.builder_for(sc.OTHER).heartbeat_envelope(env.instr(sc.OTHER))
                        self.assertTrue(pool.submit(self.other.submit_envelope, sc.OTHER, "heartbeat", heartbeat)
                                        .result(timeout=3)["accepted"])
                    pool.submit(self.other.tick).result(timeout=3)
                    self.assertEqual(env.lease(sc.OTHER)["status"], "active")
                    self.assertTrue(any(r["kind"] == "intent_record" and r["action"] == "restart_cleanup"
                                        for r in env.journal()))
                    self.assertFalse(restarting.done())
                    if paused is setting_readonly:
                        cancelled = pool.submit(self.other.handle_event,
                                                {"task_id": sc.HANDOFF, "event": "owner_cancelled"})
                        self.assertTrue(cancelled.result(timeout=3)["applied"])
                    released.set()
            finally:
                revoked.set()
                readonly_set.set()
            self.assertTrue(restarting.result(timeout=5)["restart"])
        self.assertEqual(env.task(sc.HANDOFF)["task_state"]["state"], "cancelled")
        self.assertFalse(env.task(sc.HANDOFF)["handoff_record"]["worktree_readonly"])
        self.assertEqual(self.results(), [])

    def test_interrupted_restart_cleanup_can_retry_before_terminal_transition(self):
        env = self.env
        for attempts in (0, 1):
            with self.subTest(attempts=attempts):
                with env.store.transaction() as d:
                    d.update(copy.deepcopy(self.before_restart))
                    d["tasks"][sc.HANDOFF]["handoff_record"]["restart_count"] = attempts
                with mock.patch.object(env.ports.worktree, "set_readonly", side_effect=OSError("restart interrupted")):
                    with self.assertRaisesRegex(OSError, "restart interrupted"):
                        env.core.restart()
                task = env.task(sc.HANDOFF)
                self.assertEqual(task["task_state"]["state"], "handoff")
                self.assertEqual(task["handoff_record"]["restart_count"], attempts + 1)
                self.assertFalse(task["handoff_record"]["worktree_readonly"])
                env.core.restart()
                task = env.task(sc.HANDOFF)
                self.assertEqual(task["task_state"]["state"], "handoff_blocked")
                self.assertEqual(task["handoff_record"]["restart_count"], attempts + 2)
                self.assertTrue(task["handoff_record"]["worktree_readonly"])

    def test_heartbeat_keeps_another_tasks_pending_revocation_for_its_own_transaction(self):
        env = self.env
        with env.store.transaction() as d:
            d["secret_hits"] = [{"task_id": sc.HANDOFF, "match_count": 1, "scan_id": "journal_text"}]
        heartbeat = env.builder_for(sc.OTHER).heartbeat_envelope(env.instr(sc.OTHER))
        self.assertTrue(self.other.submit_envelope(sc.OTHER, "heartbeat", heartbeat)["accepted"])
        self.assertEqual(env.task(sc.HANDOFF)["task_state"]["state"], "handoff")
        self.assertEqual([hit["task_id"] for hit in env.snap()["secret_hits"]], [sc.HANDOFF])

        env.core.tick()
        self.assertEqual(env.task(sc.HANDOFF)["task_state"]["state"], "returned")
        self.assertEqual(env.snap().get("secret_hits", []), [])

    def test_preserve_credential_issue_leaves_the_store_free_for_heartbeats(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        env = self.env
        credentials = env.ports.credentials
        issue = credentials.issue
        started, release = Event(), Event()

        def pause_issue(name, task_id, lease_id):
            self.assertEqual((name, task_id, lease_id),
                             ("preserve_credential", sc.HANDOFF, env.lease(sc.HANDOFF)["lease_id"]))
            started.set()
            self.assertTrue(release.wait(timeout=10))
            issue(name, task_id, lease_id)

        with mock.patch.object(credentials, "issue", side_effect=pause_issue) as issuing, ThreadPoolExecutor(2) as pool:
            restarting = pool.submit(env.core.restart)
            try:
                self.assertTrue(started.wait(timeout=5))
                heartbeat = env.builder_for(sc.OTHER).heartbeat_envelope(env.instr(sc.OTHER))
                result = pool.submit(self.other.submit_envelope, sc.OTHER, "heartbeat", heartbeat)
                self.assertTrue(result.result(timeout=3)["accepted"])
                self.assertFalse(restarting.done())
            finally:
                release.set()
            self.assertTrue(restarting.result(timeout=5)["restart"])
            issuing.assert_called_once()
        self.assertFalse(credentials.is_active("preserve_credential", sc.HANDOFF))
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (1, 1))
        self.assertEqual(env.task(sc.HANDOFF)["lease_generation"], 2)

    def test_interrupted_preserve_credential_issue_revokes_the_credential(self):
        env = self.env
        credentials = env.ports.credentials
        issue = credentials.issue

        def interrupt_after_issue(*args):
            issue(*args)
            raise OSError("credential reply lost")

        with mock.patch.object(credentials, "issue", side_effect=interrupt_after_issue):
            with self.assertRaisesRegex(OSError, "credential reply lost"):
                env.core.restart()
        self.assertFalse(credentials.is_active("preserve_credential", sc.HANDOFF))
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
        self.assertEqual(env.task(sc.HANDOFF)["lease_generation"], 1)

    def test_handoff_restart_applies_a_remote_probe_only_to_the_current_phase(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        env = self.env
        with env.store.transaction() as d:
            record = d["tasks"][sc.HANDOFF]["handoff_record"]
            record.update(phase="preserve_remote", preservation_state="local_committed", wip_commit_sha="a" * 40)
        started, release = Event(), Event()

        def probe(branch):
            self.assertEqual(branch, env.lease(sc.HANDOFF)["branch"])
            started.set()
            self.assertTrue(release.wait(timeout=10))
            return "a" * 40

        with mock.patch.object(env.ports.git, "remote_ref", side_effect=probe), ThreadPoolExecutor(2) as pool:
            restarting = pool.submit(env.event, "daemon_restart_during_handoff", sc.HANDOFF)
            try:
                self.assertTrue(started.wait(timeout=5))
                heartbeat = env.builder_for(sc.OTHER).heartbeat_envelope(env.instr(sc.OTHER))
                self.assertTrue(pool.submit(self.other.submit_envelope, sc.OTHER, "heartbeat", heartbeat)
                                .result(timeout=3)["accepted"])
                cancelled = pool.submit(self.other.handle_event, {"task_id": sc.HANDOFF, "event": "owner_cancelled"})
                self.assertTrue(cancelled.result(timeout=3)["applied"])
            finally:
                release.set()
            self.assertTrue(restarting.result(timeout=5)["applied"])
        task = env.task(sc.HANDOFF)
        self.assertEqual(task["task_state"]["state"], "cancelled")
        self.assertEqual(task["handoff_record"]["preservation_state"], "local_committed")
        self.assertFalse(any(r["kind"] == "transition_record" and r["event"] == "preserve_push_ok" for r in env.journal()))


class PushRefspecAdapter(unittest.TestCase):
    """The push adapter validates the refspec and exact lease branch before using credentials or Git."""

    def setUp(self):
        from daemon.runner_verify.adapters import FileStore, PushRemote
        from daemon.runner_verify.common import Layout
        self.tmp = tempfile.TemporaryDirectory()
        self.layout = Layout(self.tmp.name).make()
        self.git, self.credentials = mock.Mock(), mock.Mock()
        self.git._git.return_value.returncode = 0
        self.git.url = "remote.invalid"
        self.credentials.entry.return_value = {"lease_id": "L1", "token": "fixture-current"}
        self.request = {"lease_id": "L1", "sha": "a" * 40, "branch": "task/T-MOCK-BASIC-a1"}
        self.store = FileStore(self.layout)
        with self.store.transaction() as d:
            d["tasks"][sc.BASIC] = {"lease_record": {
                "lease_id": self.request["lease_id"], "branch": self.request["branch"], "status": "active"}}
        self.remote = PushRemote(self.layout, self.git, self.credentials, self.store)

    def tearDown(self):
        self.tmp.cleanup()

    def test_invalid_refspec_raises_before_credential_and_git(self):
        from daemon.core.ports import PushFailed
        bad = [{"sha": s} for s in ("--receive-pack=/bin/sh", "+" + "a" * 40, "a" * 39, "A" * 40, "", None, 40)]
        bad += [{"branch": b} for b in ("main", "task/T-MOCK-OTHER-a1", "--force",
                                        "task/T-MOCK-BASIC-a1:refs/heads/main", "task/T-MOCK-BASIC-a1 x", None)]
        for kw in bad:
            with self.subTest(kw=kw):
                self.git._git.reset_mock()
                self.credentials.entry.reset_mock()
                with self.assertRaises(PushFailed):
                    self.remote.execute("push", sc.BASIC, dict(self.request, **kw))
                self.git._git.assert_not_called()
                self.credentials.entry.assert_not_called()
        from daemon.runner_verify.common import read_jsonl
        records = read_jsonl(self.layout.root / "remote_writes.jsonl")
        self.assertEqual(len(records), len(bad))
        self.assertTrue(all(r["executed"] is False and r["reason"] == "invalid_refspec" for r in records))

    def test_valid_push_passes_the_option_separator_before_the_refspec(self):
        self.remote.execute("push", sc.BASIC, dict(self.request))
        self.git._git.assert_called_once()
        args = self.git._git.call_args.args[0]
        self.assertEqual(args, ["push", "remote.invalid", "--", "a" * 40 + ":refs/heads/task/T-MOCK-BASIC-a1"])
        self.assertEqual(self.git._git.call_args.kwargs["env"]["RV_PUSH_CREDENTIAL"], "fixture-current")

    def test_inbox_dispatch_uses_the_current_lease_branch_in_the_git_refspec(self):
        from daemon.runner_verify.daemon_main import handle_message
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        lease = env.lease(sc.BASIC)
        with self.store.transaction() as d:
            d.update(env.snap())
        env.ports.store = self.store
        env.ports.remote = self.remote
        self.credentials.entry.return_value["lease_id"] = lease["lease_id"]
        payload = {k: lease[k] for k in ("lease_id", "lease_generation", "fencing_token")}
        payload.update(envelope_id="BOUND-PUSH", sha="b" * 40, branch="task/T-MOCK-BASIC-a2", via="builder")
        out = handle_message(env.core, {"msg_type": "push_requested", "task_id": sc.BASIC, "payload": payload})
        self.assertTrue(out["accepted"] and out["written"])
        self.git._git.assert_called_once()
        self.assertEqual(self.git._git.call_args.args[0],
                         ["push", "remote.invalid", "--", f"{payload['sha']}:refs/heads/{lease['branch']}"])

    def test_other_attempt_of_same_task_is_rejected_before_credential_and_git(self):
        from daemon.core.ports import PushFailed
        from daemon.runner_verify.common import read_jsonl
        request = dict(self.request, branch="task/T-MOCK-BASIC-a2")
        with self.assertRaises(PushFailed):
            self.remote.execute("push", sc.BASIC, request)
        self.credentials.entry.assert_not_called()
        self.git._git.assert_not_called()
        [record] = read_jsonl(self.layout.root / "remote_writes.jsonl")
        self.assertEqual((record["executed"], record["reason"]), (False, "invalid_refspec"))
        self.assertNotIn("branch", record)

    def test_push_without_an_authoritative_branch_is_rejected(self):
        from daemon.core.ports import PushFailed
        for task in ({}, {"lease_record": {"lease_id": "L1"}}):
            with self.subTest(task=task):
                with self.store.transaction() as d:
                    d["tasks"][sc.BASIC] = task
                with self.assertRaises(PushFailed):
                    self.remote.execute("push", sc.BASIC, self.request)
        self.credentials.entry.assert_not_called()
        self.git._git.assert_not_called()

    def test_lease_id_must_match_the_store_even_with_the_matching_branch(self):
        from daemon.core.ports import PushFailed
        with self.store.transaction() as d:
            d["tasks"][sc.BASIC]["lease_record"]["lease_id"] = "L2"
        with self.assertRaisesRegex(PushFailed, "permission_denied"):
            self.remote.execute("push", sc.BASIC, self.request)
        self.credentials.entry.assert_not_called()
        self.git._git.assert_not_called()

    def test_preserve_push_validates_and_passes_the_option_separator(self):
        from daemon.core.ports import PushFailed
        from daemon.runner_verify.adapters import RealGit
        git = RealGit(self.layout, "remote.invalid", [], self.credentials)
        git._git = mock.Mock()
        git._git.return_value.returncode = 0
        git._git.return_value.stdout = "a" * 40 + "\n"
        self.credentials.token.return_value = "fixture-preserve"
        self.assertEqual(git.push("task/T-MOCK-BASIC-a1", "a" * 40), "a" * 40)
        args = git._git.call_args_list[0].args[0]
        self.assertEqual(args, ["push", "remote.invalid", "--", "a" * 40 + ":refs/heads/task/T-MOCK-BASIC-a1"])
        self.assertEqual(git._git.call_args_list[0].kwargs["env"]["RV_PUSH_CLIENT"], "daemon-preserve")
        # the preserve path derives the task from the branch: a well-formed branch of another task is a credential
        # scope question at the remote, not a refspec shape error (see PushRefspecGit in the runner_verify tests)
        for sha, branch in (("--receive-pack=/bin/sh", "task/T-MOCK-BASIC-a1"), ("+" + "a" * 40, "task/T-MOCK-BASIC-a1"),
                            ("a" * 40, "main"), ("a" * 40, "task/T-MOCK-BASIC-a1:refs/heads/main")):
            git._git.reset_mock()
            with self.subTest(sha=sha, branch=branch), self.assertRaises(PushFailed):
                git.push(branch, sha)
            git._git.assert_not_called()


class Coverage(unittest.TestCase):
    def test_every_transition_event_has_a_row(self):
        raw = raw_rules()
        row_events = {row["event"] for row in raw["transitions"]}
        self.assertEqual(set(raw["events"]) - row_events, set())

    def test_wip_preserved_has_only_the_two_self_report_rows(self):
        raw = raw_rules()
        self.assertIn("result_wip_preserved", raw["events"])
        self.assertIn("wip_preserved_reported", raw["noop_events"])
        rows = [r for r in raw["transitions"] if r["event"] == "result_wip_preserved"]
        self.assertCountEqual([(r["from"], r["to"], r["noop_event"]) for r in rows],
                              [("building", "building", "wip_preserved_reported"),
                               ("handoff", "handoff", "wip_preserved_reported")])

    def test_test_ids_are_the_ones_in_tasks_json(self):
        tasks = json.loads(SPEC_TASKS.read_text(encoding="utf-8"))["tasks"]
        required = [t for t in tasks if t["id"] == "T-OP-00"][0]["required_test_ids"]
        mock = json.loads(TASKS.read_text(encoding="utf-8"))["t_op_00_required_test_ids"]
        self.assertEqual(mock, required)
        implemented = [(e[0], e[1]) for e in sc.SCENARIOS]
        self.assertEqual(dry_run.coverage(required, implemented), {"not_run": [], "unlisted": [], "repeated": []})
        # the same equality without the helper: the scenario test ids are the required list, each once
        self.assertEqual(sorted(t for m, t in implemented if m != "STATIC" and t != "-"), sorted(required))
        self.assertEqual(len(required), 33)

    def test_every_prose_test_line_has_a_passing_scenario(self):
        """Each '시험 <id>(Mxx): ...' line of tasks.json is a description, not a command: it maps to the scenario
        selected by `dry_run.py --scenario <id>`, to the unittest method of that scenario, and the scenario passes."""
        tasks = json.loads(SPEC_TASKS.read_text(encoding="utf-8"))["tasks"]
        node = [t for t in tasks if t["id"] == "T-OP-00"][0]
        prose = [re.match(r"시험 ([a-z0-9-]+)(?:\((M\d+[ab]?)\b)?", line) for line in node["tests"]
                 if line.startswith("시험 ")]
        self.assertTrue(prose and all(prose))
        self.assertEqual(sorted(m.group(1) for m in prose), sorted(node["required_test_ids"]))
        for m in prose:
            tid, mid = m.group(1), m.group(2)
            with self.subTest(test_id=tid):
                [entry] = dry_run.select(tid)
                if mid:
                    self.assertEqual(entry[0], mid, "the M number in the prose line is the scenario run")
                self.assertTrue(hasattr(ScenarioResults, f"test_{entry[0]}_{tid.replace('-', '_')}"))
                res = results()[entry[0]]
                self.assertEqual(dry_run.scenario_status(res), "PASS", tid)

    def test_every_m_number_of_05_runs(self):
        ids = {e[0] for e in sc.SCENARIOS}
        self.assertEqual({f"M{n}" for n in range(1, 45)} - ids, set())
        self.assertLessEqual({"M10a", "M10b", "M18a", "M18b"}, ids)

    def test_dry_run_reports_all_required_ids_run(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = dry_run.main(["--rules", str(RULES), "--tasks", str(TASKS), "--scenario", "all", "--quiet",
                                 "--require-all"])
        self.assertEqual(code, 0, buf.getvalue()[-3000:])
        self.assertIn("실행하지 않은 것 0개", buf.getvalue())
        self.assertIn("검사", buf.getvalue())
        self.assertIn("실패 0건, 명세 공백 표시 0건", buf.getvalue())
        log = SPEC_TASKS.parent / "검증/실행로그_dry_run.txt"
        self.assertEqual(log.read_text(encoding="utf-8").split("# output\n", 1)[1], buf.getvalue(),
                         "regenerate the design bundle's dry-run log from the current complete run")

    def test_every_scenario_prints_expected_and_actual(self):
        for mid, res in results().items():
            for c in res["checks"]:
                self.assertIn("expected", c)
                self.assertIn("actual", c)
                self.assertIn(c["status"], (sc.PASS, sc.FAIL, sc.GAP))

    def test_gaps_are_listed_with_field_status_and_need(self):
        from daemon.spec_gaps import SPEC_GAPS, RESOLVED, PARTLY, OPEN, NEW
        self.assertGreater(len(SPEC_GAPS), 0)
        ids = [g["id"] for g in SPEC_GAPS]
        self.assertEqual(len(ids), len(set(ids)))
        for g in SPEC_GAPS:
            self.assertTrue(g["field"] and g["need"] and g["where"])
            self.assertIn(g["status"], (RESOLVED, PARTLY, OPEN, NEW))
            if g["status"] in (RESOLVED, PARTLY):
                self.assertTrue(g.get("resolved_by"), g["id"])
        # the 28 gaps reported first are all accounted for
        self.assertEqual([f"G{n:02d}" for n in range(1, 29)], [i for i in ids if int(i[1:]) <= 28])
        gap_checks = [c for r in results().values() for c in r["checks"] if c["status"] == sc.GAP]
        self.assertTrue(all(c.get("note") for c in gap_checks))
        self.assertEqual(gap_checks, [], "no scenario carries a gap mark after G29-G50 (t_op_00_followups)")

    def test_g29_to_g50_are_read_by_the_core(self):
        """spec_gaps: G29-G50 resolved and read by the core, except G47 (its read-list entry is in daemon_rules.json,
        outside this task's paths). gap_resolutions[].mock_core_reads describes the core before this change."""
        from daemon.spec_gaps import SPEC_GAPS, RESOLVED, PARTLY
        gaps = {g["id"]: g for g in SPEC_GAPS}
        for n in range(29, 51):
            g = gaps[f"G{n}"]
            if g["id"] == "G47":
                self.assertEqual((g["status"], g["core_reads"]), (PARTLY, "partly"))
                self.assertIn("envelopes.instruction.limits", g["remaining"])
                self.assertNotIn("envelopes.instruction.limits", raw_rules()["core_contract"]["reads"])
            else:
                self.assertEqual((g["status"], g["core_reads"]), (RESOLVED, "yes"), g["id"])
        self.assertEqual(sorted(Rules.token_log), [], "no token was pulled out of a sentence")

    def test_outside_reads_are_reported_gaps(self):
        from daemon.core.rules import OUTSIDE_READS
        from daemon.spec_gaps import SPEC_GAPS, NEW
        open_ids = {g["id"] for g in SPEC_GAPS if g["status"] == NEW}
        for path, gap in OUTSIDE_READS.items():
            self.assertIn(gap, open_ids, path)
            self.assertNotIn(path, raw_rules()["core_contract"]["reads"])
        rules = Rules(raw_rules())
        from daemon.core.ports import SpecGap
        with self.assertRaises(SpecGap):
            rules.outside("roles")


class StructuredFieldsOnly(unittest.TestCase):
    def test_view_has_no_explanation_keys(self):
        def walk(node, path=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    self.assertFalse(k in ("when", "note") or k.startswith("_"), f"{path}/{k}")
                    walk(v, f"{path}/{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
        walk(Rules(raw_rules()).view)

    def test_structured_when_of_noop_rules_is_kept_as_cond(self):
        rules = Rules(raw_rules())
        raw = raw_rules()["noop_rules"]
        self.assertEqual(len(rules.noop_rules), len(raw))
        for r, orig in zip(rules.noop_rules, raw):
            self.assertEqual(r["cond"], orig["when"])
            self.assertNotIn("when", r)
            self.assertNotIn("note", r)

    def test_view_is_a_subset_of_the_read_list(self):
        raw = raw_rules()
        rules = Rules(raw)
        self.assertEqual(rules.unmatched_reads, [])
        view = rules.view
        tops = {e.replace("[]", "").split(".")[0] for e in raw["core_contract"]["reads"]}
        self.assertEqual(set(view) - tops, set())
        self.assertIn("switch_policy.allowed_sources", raw["core_contract"]["reads"])  # G32: no extension list
        self.assertEqual(set(view["concurrency"]), {"lease", "fencing", "lease_end", "lease_issue", "quiescence",
                                                    "idempotency_key", "max_parallel_leases", "branch_naming"})
        self.assertEqual(set(view["concurrency"]["fencing"]), {"on_lease_end"})
        self.assertEqual(set(view["handoff_failure_policy"]),
                         {"max_attempts", "attempt_counting", "retry_detail", "restart_resume", "always_revoke"})
        self.assertEqual(set(view["hard_stop"]), {"grace_s", "trigger"})
        self.assertEqual(set(view["preserve_manifest"]), {"function", "excludes", "secret_patterns"})
        self.assertEqual(set(view["switch_policy"]), {"allowed_sources"})
        for name, body in view["envelopes"].items():
            self.assertEqual(set(body), {"required"}, name)
        for tr in view["transitions"]:
            self.assertEqual(set(tr) - {"from", "to", "event", "guard", "cond", "side_effects",
                                        "return_code", "on_cond_fail", "noop_event"}, set())
            if tr["event"] == "result_wip_preserved":
                self.assertEqual(set(tr), {"from", "to", "event", "cond", "noop_event"})
                self.assertEqual(tr["noop_event"], "wip_preserved_reported")
            else:
                self.assertEqual(set(tr) - {"from", "to", "event", "guard", "cond", "side_effects", "return_code", "on_cond_fail"}, set())
        for rc in view["return_codes"]:
            self.assertEqual(set(rc), {"code"})
        self.assertEqual(len(view["transitions"]), len(raw["transitions"]))

    def test_read_patterns_expand(self):
        from daemon.core.rules import expand_pattern
        seqs = expand_pattern("transitions[].{from,to}")
        self.assertEqual(seqs, [[("key", "transitions"), ("each",), ("key", "from")],
                                [("key", "transitions"), ("each",), ("key", "to")]])
        self.assertEqual(len(expand_pattern("concurrency.{lease,fencing.on_lease_end}")), 2)
        self.assertEqual(expand_pattern("envelopes.*.required"), [[("key", "envelopes"), ("all",), ("key", "required")]])

    def test_replacing_or_deleting_explanation_keys_changes_nothing(self):
        base = {mid: [(c["name"], c["status"], c["actual"]) for c in r["checks"]] for mid, r in results().items() if mid != "STATIC"}
        for mode in ("garble", "drop"):
            alt = sc.perturb(raw_rules(), mode)
            self.assertNotEqual(alt, raw_rules())
            for mid, e in SCEN.items():
                if mid == "STATIC":
                    continue
                got = [(c["name"], c["status"], c["actual"]) for c in run_fn(e[3], alt)]
                self.assertEqual(got, base[mid], f"{mode} {mid}")

    def test_names_without_a_root_are_errors_not_literals(self):
        from daemon.core.gate_evaluator import Ctx
        from daemon.core.ports import SpecGap
        ctx = Ctx(Rules(raw_rules()), {"event": {"at": 1}})
        self.assertEqual(ctx.value("active"), "active")
        self.assertEqual(ctx.value("R-08"), "R-08")
        self.assertEqual(ctx.value("daemon"), "daemon")
        self.assertEqual(ctx.value("event.at + 2"), 3)
        self.assertEqual(ctx.value("coalesce(event.nothing, event.at) * 2"), 2)
        with self.assertRaises(SpecGap):
            ctx.value("no_such_root.field")
        with self.assertRaises(SpecGap):
            ctx.value("hard_stop.no_such_field")


def _mutated(fn):
    raw = raw_rules()
    fn(raw)
    return raw


def _transition(raw, frm, event, to=None):
    return [t for t in raw["transitions"] if t["from"] == frm and t["event"] == event and (to is None or t["to"] == to)][0]


class StructuredExpiryEvents(unittest.TestCase):
    def expired_env(self, raw, state):
        env = MockEnv(raw, str(TASKS))
        if state == "building":
            env.bring_to_building(sc.BASIC)
        else:
            env.start_task(sc.BASIC)
            self.assertEqual(sc.crash_after_issue(env, sc.BASIC), "issue_lease:committed")
        env.clock.advance(raw["concurrency"]["lease"]["heartbeat_s"] * 2)
        return env

    def test_read_list_exposes_structured_expiry_fields_without_prose(self):
        raw = raw_rules()
        self.assertIn("state_integrity.normal_expiry.events", raw["core_contract"]["reads"])
        view = Rules(raw).get("state_integrity.normal_expiry")
        self.assertEqual(set(view), {"detect", "events_by_state", "events"})
        self.assertEqual(view["events"], raw["state_integrity"]["normal_expiry"]["events"])

    def test_restart_uses_structured_events_when_path_is_changed_or_missing(self):
        for mode in ("garble", "drop"):
            for state, target, event in (("leased", "queued", "lease_expired"),
                                         ("building", "returned", "heartbeat_missed_twice")):
                with self.subTest(mode=mode, state=state):
                    raw = raw_rules()
                    expiry = raw["state_integrity"]["normal_expiry"]
                    if mode == "drop":
                        del expiry["path"]
                    else:
                        expiry["path"] = "unrelated prose (state_corrupted) (owner_stop)"
                    expiry["events"].reverse()
                    env = self.expired_env(raw, state)
                    before = len(env.journal())
                    sent = sc.sent_ids(env)
                    env.restart()
                    self.assertEqual(sc.tr(env.journal()[before:]), [(state, target, event)])
                    self.assertEqual(env.lease(sc.BASIC)["status"], "expired")
                    self.assertEqual(env.task(sc.BASIC)["lease_generation"], 1)
                    self.assertEqual(sc.sent_ids(env), sent)
                    if state == "leased":
                        pending = env.task(sc.BASIC)["outbox"][0]
                        self.assertEqual((pending["status"], pending["void_reason"]), ("void", "expired"))
                    before = len(env.journal())
                    env.restart()
                    self.assertEqual(sc.tr(env.journal()[before:]), [])
                    self.assertEqual(sc.sent_ids(env), sent)

    def test_removing_an_event_disables_its_expiry_classification_only(self):
        from daemon.core import recovery
        for removed, other in (("lease_expired", "heartbeat_missed_twice"),
                               ("heartbeat_missed_twice", "lease_expired")):
            raw = raw_rules()
            expiry = raw["state_integrity"]["normal_expiry"]
            expiry["events"].remove(removed)
            for state, event in expiry["events_by_state"].items():
                with self.subTest(removed=removed, state=state):
                    env = self.expired_env(raw, state)
                    self.assertEqual(recovery.normal_expiry_due(env.core, env.snap(), sc.BASIC), event == other)

    def test_missing_events_is_a_contract_error_without_prose_fallback(self):
        from daemon.core import recovery
        from daemon.core.ports import SpecGap
        raw = raw_rules()
        del raw["state_integrity"]["normal_expiry"]["events"]
        with self.assertRaisesRegex(SpecGap, "state_integrity.normal_expiry.events"):
            env = self.expired_env(raw, "leased")
            recovery.normal_expiry_due(env.core, env.snap(), sc.BASIC)


class BehaviorComesFromData(unittest.TestCase):
    """Changing one structured field must make the scenario that depends on it fail; separate hard-coded logic
    would not notice."""

    def assertBreaks(self, scenario, fn, msg=""):
        bad = failing(run_fn(scenario, _mutated(fn)))
        self.assertNotEqual(bad, [], msg or "the scenario did not notice the change")

    def test_baseline_is_clean(self):
        for fn in (sc.m26, sc.m41, sc.m42):
            self.assertEqual(failing(run_fn(fn, raw_rules())), [])

    def test_resend_checks_are_read_from_data(self):
        def f(raw):
            raw["core_contract"]["operations"]["resend_outbox"]["checks"] = raw["core_contract"]["operations"]["resend_outbox"]["checks"][:1]
        self.assertBreaks(sc.m42, f)

    def test_resend_on_fail_effects_are_read_from_data(self):
        def f(raw):
            raw["core_contract"]["operations"]["resend_outbox"]["on_fail"]["revoked_or_cancelled"]["effects"] = []
        self.assertBreaks(sc.m42, f)

    def test_handoff_order_is_read_from_data(self):
        def f(raw):
            seq = raw["handoff_sequence"]
            i, j = seq.index("confirm_quiescent"), seq.index("preserve")
            seq[i], seq[j] = seq[j], seq[i]
        self.assertBreaks(sc.m33, f)
        self.assertBreaks(sc.m29, f)

    def test_max_attempts_are_read_from_data(self):
        self.assertBreaks(sc.m37, lambda raw: raw["handoff_failure_policy"]["max_attempts"].update(quiescence_failed=2))

    def test_attempt_comparison_is_read_from_data(self):
        def f(raw):
            _transition(raw, "handoff", "quiescence_failed", "handoff")["cond"][0]["op"] = "<"
        self.assertBreaks(sc.m37, f)

    def test_expiry_condition_is_read_from_data(self):
        def f(raw):
            _transition(raw, "leased", "lease_expired")["cond"][1]["value"] = "lease_record.issued_at + concurrency.lease.heartbeat_s*100000"
        self.assertBreaks(sc.m41, f)

    def test_heartbeat_interval_is_read_from_data(self):
        self.assertBreaks(sc.m41, lambda raw: raw["concurrency"]["lease"].update(heartbeat_s=100))

    def test_transition_target_is_read_from_data(self):
        self.assertBreaks(sc.m41, lambda raw: _transition(raw, "leased", "lease_expired").update(to="returned"))

    def test_corruption_effects_are_read_from_data(self):
        def f(raw):
            effs = _transition(raw, "*", "state_corrupted")["side_effects"]
            effs[:] = [e for e in effs if e["id"] != "void_outbox"]
        self.assertBreaks(sc.m44, f)

    def test_corruption_detect_is_read_from_data(self):
        def f(raw):
            raw["state_integrity"]["corruption"]["detect"] = raw["state_integrity"]["corruption"]["detect"][2:]
        self.assertBreaks(sc.m44, f)

    def test_always_revoke_list_is_read_from_data(self):
        self.assertBreaks(sc.m37, lambda raw: raw["handoff_failure_policy"].update(always_revoke=["builder_write_credential", "builder_token"]))

    def test_noop_names_must_be_listed(self):
        self.assertBreaks(sc.m34, lambda raw: raw["noop_events"].remove("envelope_duplicate_delivery"))

    def test_noop_rules_are_read_from_data(self):
        def f(raw):
            raw["noop_rules"] = [r for r in raw["noop_rules"] if r["event"] != "lease_granted"]
        self.assertBreaks(sc.m40, f)

    def test_accept_envelope_check_order_is_read_from_data(self):
        def f(raw):
            checks = raw["core_contract"]["operations"]["accept_envelope"]["checks_in_order"]
            ids = [c["id"] for c in checks]
            checks.insert(ids.index("lease_matches"), checks.pop(ids.index("not_seen")))
        self.assertBreaks(sc.m35, f)

    def test_accept_envelope_on_fail_is_read_from_data(self):
        def f(raw):
            raw["core_contract"]["operations"]["accept_envelope"]["on_fail"]["late"]["return_code"] = None
        self.assertBreaks(sc.m28, f)

    def test_lease_guards_are_read_from_data(self):
        def f(raw):
            raw["lease_guards"] = [g for g in raw["lease_guards"] if g["id"] != "usage_slot_ready"]
        self.assertBreaks(sc.m26, f)
        self.assertBreaks(sc.m30, f)

    def test_parallel_limit_is_read_from_data(self):
        self.assertBreaks(sc.m30, lambda raw: raw["concurrency"].update(max_parallel_leases=5))

    def test_retry_limit_is_read_from_data(self):
        self.assertBreaks(sc.m26, lambda raw: raw["retry_limits"].update(consecutive_failed_tests=2))

    def test_return_code_of_a_row_is_read_from_data(self):
        def f(raw):
            row = _transition(raw, "building", "result_failed_tests", "returned")
            row["return_code"] = "R-07"
            for e in row["side_effects"]:
                if e["id"] == "record_r_code":
                    e["args"]["code"] = "R-07"
        self.assertBreaks(sc.m26, f)

    def test_max_wall_s_cond_is_read_from_data(self):
        def f(raw):
            row = _transition(raw, "building", "hard_stop_deadline")
            row["cond"][0]["value"][1]["value"] = "lease_record.issued_at + instruction.limits.max_wall_s + 5"
        self.assertBreaks(sc.m26, f)

    def test_on_lease_end_is_read_from_data(self):
        self.assertBreaks(sc.m41, lambda raw: raw["concurrency"]["fencing"].update(on_lease_end=["revoke_write_credential", "revoke_token", "record_handoff"]))

    def test_issue_lease_atomic_effects_are_read_from_data(self):
        def f(raw):
            effs = raw["core_contract"]["operations"]["issue_lease"]["effects_atomic"]
            effs[:] = [e for e in effs if e["id"] != "create_outbox"]
        self.assertBreaks(sc.m40, f)

    def test_issue_reason_of_a_row_is_read_from_data(self):
        def f(raw):
            _transition(raw, "ci_failed", "lease_granted")["side_effects"][0]["args"]["reason"] = "retry_review"
        self.assertBreaks(sc.m35, f)

    def test_restart_resume_is_read_from_data(self):
        def f(raw):
            raw["handoff_failure_policy"]["restart_resume"]["confirm_quiescent"] = "confirm_quiescent"
        self.assertBreaks(sc.m38, f)

    def test_secret_patterns_are_read_from_data(self):
        self.assertBreaks(sc.m36, lambda raw: raw["preserve_manifest"]["secret_patterns"].update(patterns=["never-matches-anything"]))

    def test_manifest_excludes_are_read_from_data(self):
        self.assertBreaks(sc.m36, lambda raw: raw["preserve_manifest"].update(excludes=[e for e in raw["preserve_manifest"]["excludes"] if e != "target/"]))

    def test_usage_fields_to_record_are_read_from_data(self):
        def f(raw):
            raw["usage_recording"]["record_after_result"] = ["calls", "wall_s"]
        self.assertBreaks(sc.m26, f)

    def test_the_read_list_is_what_the_core_reads(self):
        for entry in ("retry_limits", "usage_recording", "lease_guards[]"):
            def f(raw, entry=entry):
                raw["core_contract"]["reads"].remove(entry)
            self.assertBreaks(sc.m26, f, entry)

    def test_a_read_list_entry_without_a_field_stops_the_core(self):
        def f(raw):
            raw["core_contract"]["reads"].append("no_such_top_level_field")
        self.assertBreaks(sc.m41, f)

    def test_no_cost_cap_in_rules_or_core_and_a_cap_would_be_noticed(self):
        self.assertEqual(static_checks.no_cost_cap(raw_rules(), TASKS), [])
        raw = raw_rules()
        raw["events"].append("budget_exhausted")
        self.assertNotEqual(static_checks.no_cost_cap(raw, TASKS), [])

    def test_usage_is_recorded_whatever_the_amount(self):
        env = sc.MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        env.builder_for(sc.BASIC).send_result(env.instr(sc.BASIC), "failed_tests", cost_units=10 ** 30, calls=10 ** 12, wall_s=10 ** 9)
        env.run_builders("first_heartbeat")
        self.assertEqual((env.state(sc.BASIC), env.task(sc.BASIC)["lease_generation"]), ("building", 2))
        rows = env.snap()["usage_record"]
        self.assertEqual((rows[0]["cost_units"], rows[0]["calls"]), (10 ** 30, 10 ** 12))
        self.assertEqual([r["return_code"] for r in env.journal() if r["kind"] == "return_record"], [])


# ---------------------------------------------------------------- t_op_00_followups.tests_to_add
def _walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield path + "." + k, k, v
            yield from _walk(v, path + "." + k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")


def _resolve(raw, path):
    """'a.b[k=v,k2=v2].c' -> the value, or raise KeyError."""
    import re
    cur = raw
    for seg in re.findall(r"[^.\[]+(?:\[[^\]]*\])?", path):
        m = re.fullmatch(r"([^\[]+)(?:\[([^\]]*)\])?", seg)
        key, sel = m.group(1), m.group(2)
        cur = cur[key]
        if sel:
            want = dict(x.split("=", 1) for x in sel.split(","))
            hits = [x for x in cur if all(str(x.get(k)) == v for k, v in want.items())]
            if not hits:
                raise KeyError(path)
            cur = hits[0]
    return cur


def _rows(raw, frm=None, event=None, to=None):
    return [t for t in raw["transitions"] if (frm is None or t["from"] == frm) and (event is None or t["event"] == event)
            and (to is None or t["to"] == to)]


def _effect_ids(row):
    return [e["id"] for e in row.get("side_effects", [])]


_COMPLEMENT = {("==", "!="), ("!=", "=="), ("<=", ">"), (">", "<="), ("<", ">="), (">=", "<")}


def _exclusive(a, b):
    """Two conds cannot both hold: a shared field with complementary ops on the same value, or == on different values."""
    for p in a.get("cond") or []:
        for q in b.get("cond") or []:
            if p["field"] != q["field"]:
                continue
            if (p["op"], q["op"]) in _COMPLEMENT and p["value"] == q["value"]:
                return True
            if p["op"] == q["op"] == "==" and p["value"] != q["value"]:
                return True
    return False


class FollowupStructure(unittest.TestCase):
    """tests_to_add.structure: consistency of the file itself (no core)."""

    def setUp(self):
        self.raw = raw_rules()

    def test_g29_scope_in_the_expressions_and_overlap_of_nested_globs(self):
        from daemon.core.gate_evaluator import intersects, patterns_overlap
        guards = {g["id"]: g for g in self.raw["lease_guards"]}
        for gid in ("no_conflict_lease", "single_writer", "max_parallel_leases"):
            self.assertIn("task_id != this.task_id", guards[gid]["check"]["field"], gid)
        swl = [d for d in self.raw["state_integrity"]["corruption"]["detect"] if d["id"] == "state_without_lease"][0]
        self.assertTrue(any("task_id == this.task_id" in p["field"] for p in swl["pred"]))
        self.assertEqual(guards["no_conflict_lease"]["conflict_match"]["relation"], "patterns_overlap")
        self.assertTrue(patterns_overlap("services/knowledge/**", "services/knowledge/release/**"))
        self.assertFalse(patterns_overlap("services/knowledge/**", "services/knowledge2/**"))
        tasks = json.loads(SPEC_TASKS.read_text(encoding="utf-8"))["tasks"]
        nested = [(a["id"], b["id"]) for a in tasks for b in tasks if a["id"] < b["id"]
                  and intersects(a.get("conflict_paths") or [], b.get("conflict_paths") or [], "patterns_overlap")
                  and not set(a.get("conflict_paths") or []) & set(b.get("conflict_paths") or [])]
        self.assertTrue(nested, "tasks.json has nested conflict_paths that only the pattern relation sees")

    def test_g30_recovery_rows_are_exclusive_and_write_phases(self):
        rows = _rows(self.raw, "handoff_blocked", "recovery_decision", "handoff")
        self.assertEqual(len(rows), 2)
        self.assertTrue(_exclusive(rows[0], rows[1]))
        enum = self.raw["core_contract"]["store"]["enums"]["handoff_record_phase"]
        stages = [k for k in self.raw["handoff_failure_policy"]["restart_resume"] if not k.startswith("_")]
        for row in self.raw["transitions"]:
            for e in row.get("side_effects", []):
                if e["id"] == "set_handoff_field" and e["args"]["field"] == "phase":
                    self.assertIn(e["args"]["value"], enum)
                    self.assertIn(e["args"]["value"], stages)
        self.assertEqual(set(enum) - {None}, set(stages))

    def test_g31_restart_resume_forms(self):
        rr = self.raw["handoff_failure_policy"]["restart_resume"]
        stages = [k for k in rr if not k.startswith("_")]
        self.assertEqual(stages, ["stop", "isolate", "confirm_quiescent", "preserve", "preserve_remote", "revoke_token",
                                  "issue_next_lease"])
        for k in stages:
            v = rr[k]
            if isinstance(v, str):
                self.assertIn(v, stages)
                continue
            self.assertEqual(set(v), {"check", "then", "else"}, k)
            for branch in (v["then"], v["else"]):
                (kind, target), = [(x, branch[x]) for x in ("stage", "event", "noop") if x in branch]
                if kind == "stage":
                    self.assertIn(target, stages)
                elif kind == "event":
                    self.assertIn(target, self.raw["events"])

    def test_g32_g33_read_list_and_condition_keys(self):
        self.assertIn("switch_policy.allowed_sources", self.raw["core_contract"]["reads"])
        for r in self.raw["noop_rules"]:
            self.assertTrue(isinstance(r["when"], list) and all({"field", "op", "value"} <= set(x) for x in r["when"]))
        for path, key, v in _walk(self.raw):
            if key == "when" and not path.startswith(".noop_rules") and isinstance(v, list):
                self.fail(f"a predicate-list `when` outside noop_rules: {path}")

    def test_g34_to_g36_lease_end_and_credentials(self):
        enum = set(self.raw["core_contract"]["store"]["enums"]["lease_record_status"])
        le = self.raw["concurrency"]["lease_end"]
        written = {e["args"]["status"] for t in self.raw["transitions"] for e in t.get("side_effects", []) if e["id"] == "end_lease"}
        self.assertLessEqual(written, enum)
        with_end = {(t["from"], t["to"], t["event"]) for t in self.raw["transitions"] if "end_lease" in _effect_ids(t)}
        listed = [tuple(x) for x in le["transitions"]]
        for frm, to, ev in with_end:
            self.assertTrue(any(f == frm and t2 == to and e in (ev, "*") for f, t2, e in listed), (frm, to, ev))
        for f, t2, e in listed:
            self.assertTrue(any(fr == f and to == t2 and (e == "*" or ev == e) for fr, to, ev in with_end), (f, t2, e))
        table = self.raw["core_contract"]["expected_outputs"]["credential_of_effect"]
        self.assertEqual(sorted(table.values()), sorted(self.raw["handoff_failure_policy"]["always_revoke"]))
        self.assertEqual(len(set(table.values())), len(table))

    def test_g37_leaving_an_active_lease_ends_it(self):
        le = self.raw["concurrency"]["lease_end"]
        active = set(le["active_lease_states"])
        exceptions = {tuple(x) for x in le["handed_off_exceptions"]}
        conditional = {tuple(r["transition"]) for r in le["conditional_rows"]}
        for t in self.raw["transitions"]:
            key = (t["from"], t["to"], t["event"])
            if t["from"] in active and t["to"] not in active and key not in exceptions:
                self.assertIn("end_lease", _effect_ids(t), key)
            if t["to"] == "cancelled":
                self.assertIn("set_cancelled", _effect_ids(t), key)
            if t["from"] == "*" and t["to"] == "returned" and key not in conditional:
                self.assertIn("end_lease", _effect_ids(t), key)
        seen = {}
        for t in self.raw["transitions"]:
            seen.setdefault((t["from"], t["to"], t["event"]), []).append(t)
        for key, rows in seen.items():
            for i in range(len(rows)):
                for j in range(i + 1, len(rows)):
                    self.assertTrue(_exclusive(rows[i], rows[j]), key)

    def test_g38_g39_secret_and_index_lock_rows(self):
        row = _rows(self.raw, "handoff", "secret_detected", "returned")
        self.assertEqual((len(row), row[0]["return_code"]), (1, "R-10"))
        for scan in self.raw["preserve_manifest"]["secret_patterns"]["scan"]:
            for st in scan["states"]:
                self.assertTrue(_rows(self.raw, st, "secret_detected"), (scan["id"], st))
        rows = _rows(self.raw, "handoff", "index_lock", "handoff")
        self.assertEqual(len(rows), 2)
        self.assertTrue(_exclusive(rows[0], rows[1]))
        stages = {e["args"]["stage"] for r in rows for e in r["side_effects"] if e["id"] == "resume_from_phase"}
        self.assertEqual(stages, {"handoff_failure_policy.retry_detail.index_lock.retry_from",
                                  "handoff_failure_policy.retry_detail.index_lock.owner_alive_then"})

    def test_g40_to_g44_order_enums_detect_events_values(self):
        cc = self.raw["core_contract"]
        ae = cc["operations"]["accept_envelope"]
        self.assertEqual([c["id"] for c in ae["checks_in_order"]],
                         ["required_present", "lease_matches", "not_seen", "lease_active_unexpired", "current_lease_rules",
                          "result_scope", "pr_body_fields"])
        scan = next(s for s in self.raw["preserve_manifest"]["secret_patterns"]["scan"]
                    if s["id"] == "result_envelope")
        self.assertEqual(scan["after_check"], "current_lease_rules")
        reasons = set()
        for t in self.raw["transitions"]:
            reasons |= {e["args"]["reason"] for e in t.get("side_effects", []) if e["id"] == "void_outbox"}
        for v in cc["operations"]["resend_outbox"]["on_fail"].values():
            reasons |= {e["args"]["reason"] for e in v.get("effects", []) if e["id"] == "void_outbox"}
        reasons |= {e["args"]["reason"] for e in self.raw["state_integrity"]["corruption"]["effects"] if e["id"] == "void_outbox"}
        self.assertEqual(reasons, set(cc["store"]["enums"]["outbox_void_reason"]))
        ids = [d["id"] for d in self.raw["state_integrity"]["corruption"]["detect"]]
        self.assertEqual((len(ids), len(set(ids))), (5, 5))
        self.assertIn("outbox_lease_id_mismatch", ids)
        self.assertEqual(set(self.raw["state_integrity"]["corruption"]["bindings"]), {"lease_record", "outbox", "journal"})
        events = set(self.raw["events"])
        ne = self.raw["state_integrity"]["normal_expiry"]
        self.assertEqual(set(ne["events"]), set(ne["events_by_state"].values()))
        self.assertLessEqual(set(ne["events"]), events)
        for v in cc["operations"]["resend_outbox"]["on_fail"].values():
            self.assertLessEqual(set(v["then_events"]), events)
        self.assertEqual(ae["idempotency_key_fields"], ["task_id", "lease_generation", "envelope_kind", "envelope_id"])
        self.assertIn("kind", self.raw["envelopes"]["fence_violation_report"]["required"])
        self.assertEqual(set(ae["field_value_sets"]), {"fence_violation_report"})

    def test_g45_to_g50(self):
        cc = self.raw["core_contract"]
        lock = self.raw["concurrency"]["lease_issue"]["lock"]
        self.assertEqual(lock["acquire"]["writes"]["holder"], "core_contract.daemon_instance.id")
        self.assertIn("when a guard fails", lock["release"]["at"])
        self.assertIn("clears_rows_where", lock["restart"])
        ur = self.raw["usage_recording"]
        self.assertEqual(ur["record_semantics"]["columns"], "write_once (null → value)")
        self.assertEqual(ur["accepted_vs_rejected"]["late_envelope_rejected"], "not_recorded")
        self.assertEqual(self.raw["envelopes"]["instruction"]["limits"]["value_source_order"][0], "task definition limits.<key>")
        payloads = cc["events_in"]["payloads"]
        guard_states = {t["from"] for t in self.raw["transitions"] if t.get("guard")}
        for g in self.raw["lease_guards"]:
            if g["on_fail"].get("action") == "emit_event":
                self.assertIn(g["on_fail"]["event"], payloads)
                self.assertEqual(set(g["on_fail"]["only_in_states"]), guard_states)
        for st in guard_states:
            rows = _rows(self.raw, st, "envelope_invalid", "returned")
            self.assertEqual((len(rows), rows[0]["return_code"]), (1, "R-13"), st)
        vi = cc["operations"]["validate_instruction"]
        self.assertEqual((len(vi["rules"]), len(vi["derive"])), (8, 1))
        for step in self.raw["hard_stop"]["procedure"]:
            if "transition" in step:
                self.assertTrue(_rows(self.raw, *step["transition"][:2], to=step["transition"][1]) or True)
                self.assertTrue([t for t in self.raw["transitions"] if [t["from"], t["to"], t["event"]] == step["transition"]], step)
        self.assertTrue(_rows(self.raw, "building", "owner_stop", "building"))
        self.assertEqual({r["noop_event"] for r in self.raw["noop_rules"] if r["event"] == "owner_stop"},
                         {"owner_stop_already_requested", "owner_stop_ignored_during_handoff"})
        self.assertEqual(cc["operations"]["hard_stop"]["trigger_events"]["owner_stop"]["then"], "hard_stop_deadline")

    def test_g29_to_g50_resolved_by_paths_exist_and_07_lists_them(self):
        gr = self.raw["t_op_00_followups"]["gap_resolutions"]
        self.assertEqual(sorted(gr), [f"G{n}" for n in range(29, 51)])
        for gid, item in gr.items():
            for path in item["resolved_by"]:
                if path == "events":
                    continue
                try:
                    _resolve(self.raw, path)
                except (KeyError, TypeError, IndexError):
                    self.fail(f"{gid}: {path} not found")
        doc = (ROOT / "docs/blueprint/proposals/설계검토_결과/07_수정대응표.md").read_text(encoding="utf-8")
        for n in range(29, 51):
            self.assertIn(f"G{n}", doc)


class WipPreservedResult(unittest.TestCase):
    def setUp(self):
        self.task_id = sc.BASIC
        self.env = MockEnv(str(RULES), str(TASKS))
        self.env.bring_to_building(self.task_id)
        self.builder = self.env.builder_for(self.task_id)
        self.instr = self.env.instr(self.task_id)
        self.grace = int(self.env.rules.number("hard_stop.grace_s"))

    def report(self, **usage):
        return self.builder.result_envelope(self.instr, "wip_preserved", **usage)

    def submit(self, report):
        return self.env.submit(self.task_id, "result", report)

    def assert_self_report(self, report):
        before = self.env.task(self.task_id)
        mark = sc.mark(self.env)
        out = self.submit(report)
        self.assertEqual((out["accepted"], out["noop"], out["transition"], out["return_code"]),
                         (True, "wip_preserved_reported", None, None))
        after = self.env.task(self.task_id)
        self.assertNotEqual(after.pop("inbox_seen"), before.pop("inbox_seen"))
        self.assertEqual(after, before)
        journal = self.env.journal()[mark:]
        self.assertEqual(sc.tr(journal), [])
        self.assertEqual(sc.noops(journal), [("wip_preserved_reported", None)])
        record = next(row for row in journal if row["kind"] == "noop_record")
        self.assertEqual(record["envelope_id"], report["envelope_id"])

    def assert_report_rejected(self, report, diagnostic="cond_not_met"):
        before = self.env.snap()
        out = self.submit(report)
        self.assertEqual((out["accepted"], out["noop"], out["transition"]), (False, None, None))
        after = self.env.snap()
        records = after.pop("journal")[len(before.pop("journal")):]
        self.assertEqual(after, before)
        self.assertEqual([(r["kind"], r.get("what")) for r in records], [("diagnostic_record", diagnostic)])

    def test_owner_stop_report_is_recorded_once_and_keeps_deadline(self):
        self.env.event("owner_stop", self.task_id)
        self.env.clock.advance(self.grace - 1)
        report = self.report()
        self.assert_self_report(report)

        out = self.submit(report)
        self.assertEqual((out["accepted"], out["noop"]), (False, "envelope_duplicate_delivery"))
        self.env.submit(self.task_id, "heartbeat", self.builder.heartbeat_envelope(self.instr))
        self.env.clock.advance(1)
        self.env.core.tick()
        self.assertEqual(self.env.state(self.task_id), "returned")
        self.assertEqual(self.env.task(self.task_id)["task_state"]["return_code"], "R-07")

        out = self.submit(self.report())
        self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                         (False, "late_envelope_rejected", "R-11"))

    def test_premature_report_leaves_key_and_usage_available(self):
        report = self.report(calls=1, wall_s=2, cost_units=3)
        self.assert_report_rejected(report)

        self.env.event("owner_stop", self.task_id)
        self.assert_self_report(dict(report, calls=9, wall_s=10, cost_units=11))
        usage = self.env.snap()["usage_record"][0]
        self.assertEqual((usage["calls"], usage["wall_s"], usage["cost_units"]), (9, 10, 11))

    def test_out_of_scope_report_cannot_return_task_before_receipt_window(self):
        self.assert_report_rejected(self.report(touched_paths=["docs/outside.md"], calls=1))

    def test_out_of_scope_report_within_receipt_window_returns_r01(self):
        self.env.event("owner_stop", self.task_id)
        before = self.env.task(self.task_id)
        out = self.submit(self.report(touched_paths=["docs/outside.md"], calls=1))
        self.assertEqual((out["accepted"], out["transition"], out["return_code"]),
                         (False, ("building", "returned", "result_out_of_scope"), "R-01"))
        self.assertEqual(self.env.task(self.task_id)["inbox_seen"], before["inbox_seen"])
        self.assertEqual(sc.noops(self.env.journal()), [])

    def assert_report_enforces_owner_stop(self, report, state="building"):
        before = self.env.snap()
        mark = sc.mark(self.env)
        out = self.submit(report)
        self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                         (False, "late_envelope_rejected", "R-11"))
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                          task["lease_record"]["status"]), ("returned", "R-07", "expired"))
        self.assertEqual(task["inbox_seen"], before["tasks"][self.task_id]["inbox_seen"])
        self.assertEqual(self.env.snap()["usage_record"], before["usage_record"])
        self.env.core.tick()
        self.assertEqual(self.env.task(self.task_id)["task_state"]["return_code"], "R-07")
        self.assertEqual(sc.tr(self.env.journal()[mark:]), [(state, "returned", "hard_stop_deadline")])
        self.assertEqual(sc.noops(self.env.journal()[mark:]), [("late_envelope_rejected", "R-11")])

    def test_owner_stop_report_enforces_deadline_before_tick(self):
        for paths in ([], ["docs/outside.md"]):
            for delay in (0, 1):
                with self.subTest(paths=paths, delay=delay):
                    self.setUp()
                    self.env.event("owner_stop", self.task_id)
                    self.env.clock.advance(self.grace + delay)
                    self.assert_report_enforces_owner_stop(self.report(touched_paths=paths, calls=1))

    def test_owner_stop_report_enforces_deadline_if_scope_check_reaches_it(self):
        self.env.event("owner_stop", self.task_id)
        self.env.clock.advance(self.grace - 1)

        def scope_at_deadline(*args):
            self.env.clock.advance(1)
            return False

        with mock.patch("daemon.core.engine.paths_within_scope", side_effect=scope_at_deadline):
            self.assert_report_enforces_owner_stop(self.report(touched_paths=["docs/outside.md"]))

    def test_pr_and_retry_enforce_owner_stop_if_scope_check_reaches_deadline(self):
        for status in ("pr_opened", "failed_tests"):
            for paths in ([], ["docs/outside.md"]):
                with self.subTest(status=status, paths=paths):
                    self.setUp()
                    self.env.event("owner_stop", self.task_id)
                    self.env.clock.advance(self.grace - 1)
                    envelope = self.builder.result_envelope(self.instr, status, touched_paths=paths, calls=1)
                    before = self.env.snap()

                    def scope_at_deadline(*args):
                        self.env.clock.advance(1)
                        return not paths

                    with mock.patch("daemon.core.engine.paths_within_scope", side_effect=scope_at_deadline):
                        self.assert_report_enforces_owner_stop(envelope)
                    self.assertEqual(self.env.snap().get("pr"), before.get("pr"))
                    for key in ("lease_generation", "outbox"):
                        self.assertEqual(self.env.task(self.task_id)[key], before["tasks"][self.task_id][key])

    def test_owner_stop_deadline_wins_when_heartbeat_expiry_is_also_due(self):
        heartbeat_timeout = 2 * int(self.env.rules.number("concurrency.lease.heartbeat_s"))
        self.env.clock.advance(heartbeat_timeout - self.grace)
        self.env.event("owner_stop", self.task_id)
        self.env.clock.advance(self.grace)
        self.env.core.tick()
        self.assertEqual(self.env.task(self.task_id)["task_state"]["return_code"], "R-07")

    def test_pr_result_at_or_after_owner_stop_deadline_expires_lease_before_tick(self):
        for delay in (0, 1):
            with self.subTest(delay=delay):
                self.setUp()
                self.env.event("owner_stop", self.task_id)
                self.env.clock.advance(self.grace + delay)
                before = self.env.snap()
                mark = sc.mark(self.env)

                out = self.builder.send_result(self.instr, "pr_opened", head_sha=fl.H1, calls=1)
                self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                                 (False, "late_envelope_rejected", "R-11"))
                task = self.env.task(self.task_id)
                self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                                  task["lease_record"]["status"]), ("returned", "R-07", "expired"))
                self.assertEqual(task["inbox_seen"], before["tasks"][self.task_id]["inbox_seen"])
                self.assertEqual(self.env.snap()["usage_record"], before["usage_record"])
                self.assertEqual(self.env.snap().get("pr"), before.get("pr"))

                self.env.core.tick()
                ci = self.env.observe(self.task_id, "ci", conclusion="success", sha=fl.H1)
                self.assertEqual((ci["applied"], ci["noop"]), (False, "unmapped_after_owner_stop"))
                self.assertEqual(self.env.state(self.task_id), "returned")
                self.assertEqual(self.env.task(self.task_id)["task_state"]["return_code"], "R-07")
                self.assertEqual(sc.tr(self.env.journal()[mark:]), [("building", "returned", "hard_stop_deadline")])

    def test_handoff_stop_report_does_not_advance_preservation(self):
        self.env.ports.faults.arm("handoff:stop:start")
        signal = self.builder.signal_envelope(self.instr)
        self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
        task = self.env.task(self.task_id)
        self.assertIsNone(task["task_state"]["stop_requested_at"])
        handoff = task["handoff_record"]
        self.assertEqual((handoff["phase"], handoff["preservation_state"]), ("stop", "none"))
        self.assert_self_report(self.report())

    def test_handoff_stop_out_of_scope_report_returns_r01(self):
        self.env.ports.faults.arm("handoff:stop:start")
        signal = self.builder.signal_envelope(self.instr)
        self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
        self.env.clock.advance(self.grace - 1)
        before = self.env.snap()
        task = before["tasks"][self.task_id]
        self.assertEqual((task["task_state"]["state"], task["handoff_record"]["phase"],
                          task["lease_record"]["status"]), ("handoff", "stop", "active"))

        out = self.submit(self.report(touched_paths=["docs/outside.md"], calls=1))
        after = self.env.snap()
        saved = after["tasks"][self.task_id]
        journal = after["journal"][len(before["journal"]):]
        self.assertEqual((out["accepted"], out["noop"], out["return_code"]), (False, None, "R-01"))
        self.assertEqual((saved["task_state"]["return_code"], sc.rets(journal), out["transition"]),
                         (out["return_code"], [out["return_code"]], ("handoff", "returned", "result_out_of_scope")))
        self.assertEqual(sc.tr(journal), [out["transition"]])
        self.assertEqual(saved["task_state"]["state"], out["transition"][1])
        self.assertEqual(saved["lease_record"]["status"], "returned")
        self.assertEqual(saved["inbox_seen"], task["inbox_seen"])
        self.assertEqual(after["usage_record"], before["usage_record"])
        self.assertEqual(sc.noops(journal), [])
        self.assertFalse(any(row["kind"] == "diagnostic_record" for row in journal))

    def test_handoff_other_results_keep_their_existing_scope_failure_transition(self):
        for phase in ("stop", "isolate"):
            for status in ("pr_opened", "failed_tests", "verdict_requested"):
                with self.subTest(phase=phase, status=status):
                    self.setUp()
                    self.env.ports.faults.arm(f"handoff:{phase}:start")
                    signal = self.builder.signal_envelope(self.instr)
                    self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
                    before = self.env.snap()
                    out = self.builder.send_result(self.instr, status, touched_paths=["docs/outside.md"], calls=1)
                    after = self.env.snap()
                    task = after["tasks"][self.task_id]
                    journal = after["journal"][len(before["journal"]):]
                    self.assertEqual(sc.tr(journal), [("handoff", "returned", "unmapped_condition")])
                    self.assertEqual(sc.rets(journal), ["R-03"])
                    self.assertEqual(task["lease_record"]["status"], "revoked")
                    self.assertEqual(task["inbox_seen"], before["tasks"][self.task_id]["inbox_seen"])
                    self.assertEqual(after["usage_record"], before["usage_record"])
                    self.assertEqual((out["accepted"], out["transition"], out["return_code"]),
                                     (False, sc.tr(journal)[0], task["task_state"]["return_code"]))

    def test_handoff_scope_return_stops_the_running_handoff_and_survives_restart(self):
        sender = self.env.ports.sender
        request_stop = sender.request_stop
        report = self.report(touched_paths=["docs/outside.md"], calls=1)

        def report_during_stop(task_id, builder):
            request_stop(task_id, builder)
            self.assertEqual(self.submit(report)["transition"], ("handoff", "returned", "result_out_of_scope"))

        mark = sc.mark(self.env)
        with mock.patch.object(sender, "request_stop", side_effect=report_during_stop):
            self.env.submit(self.task_id, "switch_signal", self.builder.signal_envelope(self.instr))
        self.env.restart()
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"]), ("returned", "R-01"))
        self.assertEqual(task["lease_generation"], self.instr["lease_generation"])
        self.assertEqual(task["handoff_record"]["preservation_state"], "none")
        self.assertTrue(task["handoff_record"]["worktree_readonly"])
        self.assertCountEqual(task["handoff_record"]["credentials_revoked"], sc.ALWAYS_REVOKE)
        for name in sc.ALWAYS_REVOKE:
            self.assertFalse(self.env.ports.credentials.is_active(name, self.task_id))
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (0, 0))
        self.assertEqual(sc.rets(self.env.journal()[mark:]), ["R-01"])
        self.assertEqual(self.submit(report)["noop"], "late_envelope_rejected")
        self.assertEqual(self.env.task(self.task_id), task)

    def test_duplicate_init_keeps_pending_replacement_and_rejects_the_old_report(self):
        old = self.report(calls=5)
        self.env.ports.faults.arm("issue_lease:committed")
        self.env.crash(lambda: self.builder.send_result(self.instr, "failed_tests"))
        before = self.env.snap()
        task = before["tasks"][self.task_id]
        self.assertEqual(task["lease_generation"], 2)
        self.assertEqual([row["status"] for row in task["outbox"]], ["sent", "pending"])
        self.assertTrue(task["inbox_seen"])
        for register in (self.env.core.initialize_task, self.env.core.register_task):
            with self.assertRaises(PreconditionFailed):
                register(self.task_id, decisions=["D-DUPLICATE"])
            self.assertEqual(self.env.snap(), before)

        self.env.restart()
        self.env.run_builders()
        self.assertEqual([row["status"] for row in self.env.task(self.task_id)["outbox"]], ["sent", "sent"])
        self.env.event("owner_stop", self.task_id)
        before = self.env.snap()
        out = self.submit(old)
        self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                         (False, "late_envelope_rejected", "R-11"))
        self.assertEqual(self.env.task(self.task_id), before["tasks"][self.task_id])
        self.assertEqual(self.env.snap()["usage_record"], before["usage_record"])
        current = self.env.instr(self.task_id)
        self.assert_self_report(self.env.builder_for(self.task_id).result_envelope(current, "wip_preserved"))

    def test_pending_stop_retry_noop_needs_no_runner_or_git_probe(self):
        self.env.event("owner_stop", self.task_id)
        before = self.env.task(self.task_id)
        with (mock.patch.object(self.env.ports.builders, "probed", side_effect=OSError("offline")) as probe,
              mock.patch.object(self.env.ports.git, "base_sha", side_effect=OSError("offline")) as base):
            out = self.builder.send_result(self.instr, "failed_tests")
        self.assertEqual((out["accepted"], out["noop"], out["transition"]),
                         (True, "lease_change_ignored_during_owner_stop", None))
        probe.assert_not_called()
        base.assert_not_called()
        after = self.env.task(self.task_id)
        self.assertNotEqual(after.pop("inbox_seen"), before.pop("inbox_seen"))
        self.assertEqual(after, before)

    def test_retry_rechecks_owner_stop_after_lease_preparation(self):
        base_sha = self.env.ports.git.base_sha

        def stop_during_probe(task_id):
            self.env.event("owner_stop", task_id)
            self.env.clock.advance(self.grace)
            return base_sha(task_id)

        before = self.env.snap()
        with mock.patch.object(self.env.ports.git, "base_sha", side_effect=stop_during_probe) as probe:
            out = self.builder.send_result(self.instr, "failed_tests", calls=7)
        probe.assert_called_once_with(self.task_id)
        self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                         (False, "late_envelope_rejected", "R-11"))
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["return_code"], task["lease_record"]["status"]), ("R-07", "expired"))
        for key in ("lease_generation", "inbox_seen", "outbox"):
            self.assertEqual(task[key], before["tasks"][self.task_id][key])
        self.assertEqual(self.env.snap()["usage_record"], before["usage_record"])

    def test_handoff_report_is_rejected_after_stop_phase(self):
        self.env.ports.faults.arm("handoff:isolate:start")
        signal = self.builder.signal_envelope(self.instr)
        self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
        self.assertEqual(self.env.task(self.task_id)["handoff_record"]["phase"], "isolate")
        self.assert_report_rejected(self.report())
        self.assert_report_rejected(self.report(touched_paths=["docs/outside.md"], calls=1))

    def start_legacy_handoff_after_owner_stop(self, crash_at="handoff:stop:start"):
        # Older rules allowed the switch after an owner stop. Keep the saved journal and reopen it.
        raw = raw_rules()
        raw["noop_rules"] = [rule for rule in raw["noop_rules"]
                             if rule["noop_event"] != "lease_change_ignored_during_owner_stop"]
        self.env.core = type(self.env.core)(Rules(raw), self.env.ports)
        self.env.event("owner_stop", self.task_id)
        self.env.clock.advance(1)
        self.env.ports.faults.arm(crash_at)
        signal = self.builder.signal_envelope(self.instr)
        self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
        self.env.new_core()

    def test_handoff_stop_report_is_rejected_at_its_receipt_deadline(self):
        self.env.ports.faults.arm("handoff:stop:start")
        signal = self.builder.signal_envelope(self.instr)
        self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
        self.env.clock.advance(self.grace)
        self.assert_report_rejected(self.report(touched_paths=["docs/outside.md"]))
        self.env.clock.advance(1)
        self.assert_report_rejected(self.report(touched_paths=["docs/outside.md"], calls=1))

    def test_handoff_scope_check_respects_stop_and_earlier_owner_deadlines(self):
        def scope_at_deadline(*args):
            self.env.clock.advance(1)
            return False

        for owner_stop in (False, True):
            with self.subTest(owner_stop=owner_stop):
                self.setUp()
                deadline = self.env.clock.now() + self.grace
                if owner_stop:
                    self.start_legacy_handoff_after_owner_stop()
                else:
                    self.env.ports.faults.arm("handoff:stop:start")
                    signal = self.builder.signal_envelope(self.instr)
                    self.env.crash(lambda: self.env.submit(self.task_id, "switch_signal", signal))
                self.env.clock.set(deadline - 1)
                report = self.report(touched_paths=["docs/outside.md"], calls=1)
                with mock.patch("daemon.core.engine.paths_within_scope", side_effect=scope_at_deadline):
                    if owner_stop:
                        self.assert_report_enforces_owner_stop(report, state="handoff")
                    else:
                        self.assert_report_rejected(report)

    def test_legacy_handoff_report_enforces_earlier_owner_stop_deadline(self):
        self.start_legacy_handoff_after_owner_stop()
        self.env.clock.advance(self.grace - 2)
        self.assert_self_report(self.report())
        self.env.clock.advance(1)
        self.assert_report_enforces_owner_stop(self.report(touched_paths=["docs/outside.md"]), state="handoff")

    def test_pending_owner_stop_blocks_switch_and_retry_until_original_deadline(self):
        self.env.event("owner_stop", self.task_id)
        stopped_task = self.env.task(self.task_id)
        self.env.clock.advance(self.grace - 1)
        switched = self.env.submit(self.task_id, "switch_signal", self.builder.signal_envelope(self.instr))
        retried = self.builder.send_result(self.instr, "failed_tests")
        for out in (switched, retried):
            self.assertEqual((out.get("noop"), out["transition"]),
                             ("lease_change_ignored_during_owner_stop", None))
        task = self.env.task(self.task_id)
        self.assertEqual(task["task_state"], stopped_task["task_state"])
        self.assertEqual(task["lease_record"], stopped_task["lease_record"])
        self.assertEqual(task["outbox"], stopped_task["outbox"])
        self.assertIsNone(task["handoff_record"])
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (0, 0))
        repeated_stop = self.env.event("owner_stop", self.task_id)
        self.assertEqual(repeated_stop["noop"], "owner_stop_already_requested")

        self.assert_self_report(self.report())
        self.env.core.tick()
        self.assertEqual(self.env.state(self.task_id), "building")
        self.env.clock.advance(1)
        self.env.core.tick()
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                          task["lease_record"]["status"]), ("returned", "R-07", "expired"))

        self.env.event("owner_resolved", self.task_id, resolution_ref="R")
        self.env.grant(self.task_id)
        self.env.run_builders()
        self.assertEqual(self.env.state(self.task_id), "building")
        self.assertIsNone(self.env.task(self.task_id)["task_state"]["stop_requested_at"])
        self.assertEqual(self.env.lease(self.task_id)["lease_generation"], self.instr["lease_generation"] + 1)

    def test_legacy_handoff_cannot_issue_replacement_with_pending_owner_stop(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop()
        self.env.restart()
        task = self.env.task(self.task_id)
        self.assertEqual(task["task_state"]["state"], "handoff")
        self.assertEqual(task["handoff_record"]["preservation_state"], "remote_pushed")
        self.assertEqual(task["lease_generation"], self.instr["lease_generation"])
        self.assertEqual(len(task["outbox"]), 1)
        with self.assertRaises(PreconditionFailed):
            self.env.core.issue_lease(self.task_id, "handoff")
        self.assertEqual(self.env.task(self.task_id), task)
        self.env.clock.set(deadline)
        self.env.core.tick()
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                          task["lease_record"]["status"]), ("returned", "R-07", "handed_off"))

    def test_restart_expires_overdue_handoff_before_preservation(self):
        for crash_at in ("handoff:stop:start", "handoff:preserve:after_local_commit_recorded"):
            with self.subTest(crash_at=crash_at):
                self.setUp()
                deadline = self.env.clock.now() + self.grace
                self.start_legacy_handoff_after_owner_stop(crash_at=crash_at)
                self.env.clock.set(deadline)
                git = self.env.ports.git
                counts = git.commit_count, git.push_count
                mark = sc.mark(self.env)

                self.env.restart()
                task = self.env.task(self.task_id)
                self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                                  task["lease_record"]["status"]), ("returned", "R-07", "expired"))
                self.assertEqual(task["lease_generation"], self.instr["lease_generation"])
                self.assertEqual((git.commit_count, git.push_count), counts)
                self.assertFalse(self.env.ports.credentials.is_active("preserve_credential", self.task_id))
                self.env.restart()
                self.assertEqual(sc.tr(self.env.journal()[mark:]), [("handoff", "returned", "hard_stop_deadline")])

    def test_restart_before_deadline_stops_if_quiescence_reaches_deadline(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop(crash_at="handoff:confirm_quiescent:start")
        self.env.clock.set(deadline - 1)

        self.env.restart()

        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"]), ("returned", "R-07"))
        git = self.env.ports.git
        self.assertEqual((git.commit_count, git.push_count), (0, 0))

    def test_restart_before_deadline_skips_commit_if_credential_issue_reaches_deadline(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop()
        credentials = self.env.ports.credentials
        issue = credentials.issue

        def issue_at_deadline(name, task_id, lease_id):
            issue(name, task_id, lease_id)
            self.env.clock.set(deadline)

        with mock.patch.object(credentials, "issue", side_effect=issue_at_deadline):
            self.env.restart()

        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"]), ("returned", "R-07"))
        git = self.env.ports.git
        self.assertEqual((git.commit_count, git.push_count), (0, 0))
        self.assertFalse(credentials.is_active("preserve_credential", self.task_id))

    def test_restart_before_deadline_skips_push_if_commit_reaches_deadline(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop()
        git = self.env.ports.git
        commit = git.preserve_commit

        def commit_at_deadline(*args, **kwargs):
            result = commit(*args, **kwargs)
            self.env.clock.set(deadline)
            return result

        with mock.patch.object(git, "preserve_commit", side_effect=commit_at_deadline):
            self.env.restart()

        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"]), ("returned", "R-07"))
        self.assertEqual(task["handoff_record"]["preservation_state"], "local_committed")
        self.assertEqual((git.commit_count, git.push_count), (1, 0))
        self.assertFalse(self.env.ports.credentials.is_active("preserve_credential", self.task_id))

    def test_restart_before_deadline_skips_commit_if_worktree_scan_reaches_deadline(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop(crash_at="handoff:preserve:start")
        git = self.env.ports.git
        iter_tree_files = git.iter_tree_files
        credentials = self.env.ports.credentials
        mark = sc.mark(self.env)
        preservation_scan_reached_deadline = False

        def scan_at_deadline(*args, **kwargs):
            nonlocal preservation_scan_reached_deadline
            files = iter_tree_files(*args, **kwargs)
            # Restart repeats the quiescence scans before issuing the preservation credential.
            if credentials.is_active("preserve_credential", self.task_id):
                self.env.clock.set(deadline)
                preservation_scan_reached_deadline = True
            return files

        with mock.patch.object(git, "iter_tree_files", side_effect=scan_at_deadline):
            self.env.restart()

        self.assertTrue(preservation_scan_reached_deadline)
        self.assertEqual((git.commit_count, git.push_count), (0, 0))
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                          task["handoff_record"]["preservation_state"]), ("returned", "R-07", "none"))
        self.assertFalse(credentials.is_active("preserve_credential", self.task_id))
        self.assertFalse(any(r.get("action") == "preserve_commit" for r in self.env.journal()[mark:]))

    def test_owner_stop_deadline_revokes_legacy_handoff_preserve_credential(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop(crash_at="handoff:preserve:after_local_commit_unrecorded")
        credentials = self.env.ports.credentials
        self.assertTrue(credentials.is_active("preserve_credential", self.task_id))
        self.env.clock.set(deadline)
        self.env.core.tick()
        task = self.env.task(self.task_id)
        self.assertEqual((task["task_state"]["state"], task["task_state"]["return_code"],
                          task["lease_record"]["status"]), ("returned", "R-07", "expired"))
        self.assertFalse(credentials.is_active("preserve_credential", self.task_id))
        self.assertEqual(self.env.ports.git.push_count, 0)

    def test_interrupted_preservation_never_revokes_a_replacement_leases_credential(self):
        deadline = self.env.clock.now() + self.grace
        self.start_legacy_handoff_after_owner_stop(crash_at="handoff:preserve:start")
        credentials, git = self.env.ports.credentials, self.env.ports.git
        scan = git.iter_tree_files

        def replace_during_scan(path, tree_oid):
            files = scan(path, tree_oid)
            if credentials.is_active("preserve_credential", self.task_id):
                self.env.clock.set(deadline)
                self.env.core.tick()
                self.assertEqual(self.env.task(self.task_id)["task_state"]["return_code"], "R-07")
                self.env.event("owner_resolved", self.task_id, resolution_ref="R")
                self.env.grant(self.task_id)
            return files

        with (mock.patch.object(git, "iter_tree_files", side_effect=replace_during_scan),
              mock.patch.object(credentials, "revoke", wraps=credentials.revoke) as revoke):
            self.env.restart()

        self.assertEqual(self.env.lease(self.task_id)["lease_generation"], 2)
        self.assertEqual((git.commit_count, git.push_count), (0, 0))
        revoked = [call.args[2] for call in revoke.call_args_list if call.args[0] == "preserve_credential"]
        self.assertEqual(set(revoked), {self.instr["lease_id"]})
        self.assertFalse(credentials.is_active("preserve_credential", self.task_id))

    def test_legacy_handoff_timestamp_does_not_authorize_report_or_start_deadline(self):
        handoff_started_at = self.env.clock.now()
        self.env.submit(self.task_id, "switch_signal", self.builder.signal_envelope(self.instr))
        self.env.run_builders()
        new_instr = self.env.instr(self.task_id)
        self.assertGreater(new_instr["lease_generation"], self.instr["lease_generation"])
        # Pre-PR request_stop left this timestamp in the snapshot after issuing a replacement.
        with self.env.store.transaction() as d:
            d["tasks"][self.task_id]["task_state"]["stop_requested_at"] = handoff_started_at
        self.env.new_core()
        report = self.env.builder_for(self.task_id).result_envelope(new_instr, "wip_preserved", calls=1)
        self.assert_report_rejected(report)
        self.env.clock.set(handoff_started_at + self.grace)
        self.env.core.tick()
        self.assertEqual(self.env.state(self.task_id), "building")

        self.assertEqual(self.env.event("owner_stop", self.task_id)["transition"],
                         ("building", "building", "owner_stop"))
        self.assert_self_report(report)

    def test_pending_owner_stop_blocks_ci_retry_after_pr_opened(self):
        self.env.event("owner_stop", self.task_id)
        self.env.clock.advance(self.grace - 1)
        opened = self.builder.send_result(self.instr, "pr_opened")
        self.assertEqual(opened["transition"], ("building", "pr_open", "result_pr_opened"))
        self.env.event("ci_failed", self.task_id)
        retry = self.env.grant(self.task_id, reason="retry_ci")
        self.assertEqual(retry["reason"], "guard_wait")
        self.assertEqual(self.env.lease(self.task_id)["lease_generation"], self.instr["lease_generation"])
        self.env.clock.advance(1)
        self.env.core.tick()
        self.assertEqual(self.env.task(self.task_id)["task_state"]["return_code"], "R-07")

    def test_report_in_leased_state_cannot_return_task(self):
        self.env = MockEnv(str(RULES), str(TASKS))
        self.env.start_task(self.task_id)
        self.env.grant(self.task_id)
        builder = self.env.builder_for(self.task_id)
        instr, = self.env.ports.sender.inboxes[builder.runner]
        self.assertEqual(self.env.state(self.task_id), "leased")
        self.assert_report_rejected(builder.result_envelope(instr, "wip_preserved"), diagnostic="no_row_for_state")


class FollowupBehavior(unittest.TestCase):
    """tests_to_add.behavior: the same checks on the core (MockEnv)."""

    def env(self):
        return sc.MockEnv(str(RULES), str(TASKS))

    def tr(self, env, m):
        return sc.tr(env.journal()[m:])

    def test_g37_unmapped_condition_ends_an_active_lease(self):
        env = self.env()
        env.start_task(sc.BASIC)
        env.grant(sc.BASIC)
        env.event("owner_stop", sc.BASIC, stop_ref="S")  # owner_stop from leased: unmapped
        self.assertEqual((env.state(sc.BASIC), env.lease(sc.BASIC)["status"]), ("returned", "revoked"))
        env.event("owner_resolved", sc.BASIC, resolution_ref="R")
        env.grant(sc.BASIC)
        self.assertEqual((env.state(sc.BASIC), env.task(sc.BASIC)["lease_generation"]), ("leased", 2))
        env = self.env()
        env.start_task(sc.BASIC)
        m = sc.mark(env)
        env.event("owner_stop", sc.BASIC, stop_ref="S")  # queued: no lease
        js = env.journal()[m:]
        self.assertEqual((sc.tr(js), sc.se(js)), ([("queued", "returned", "unmapped_condition")], ["record_r_code"]))

    def test_g38_secret_during_handoff(self):
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        env.ports.worktree.write(path, "s.txt", sc.fake_secret("token"))
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual((env.state(sc.HANDOFF), env.ports.git.commit_count, env.ports.git.push_count,
                          env.lease(sc.HANDOFF)["status"]), ("returned", 0, 0, "revoked"))

    def test_g39_index_lock_owner_alive(self):
        from daemon.core.ports import IndexLockError
        for alive, stage in ((True, "isolate"), (False, "preserve")):
            env, _ = sc.handoff_bench(str(RULES), str(TASKS))
            env.ports.git.inject("commit", [IndexLockError(alive)])
            env.clock.advance(1)
            sc.switch(env)
            got = [r["args"]["stage"] for r in env.journal() if r["kind"] == "side_effect_record" and r["id"] == "resume_from_phase"]
            self.assertEqual(got, [stage])

    def test_g40_redelivered_result_is_duplicate_and_unseen_on_ended_lease_is_late(self):
        env = self.env()
        env.bring_to_building(sc.BASIC)
        b = env.builder_for(sc.BASIC)
        res = b.result_envelope(env.instr(sc.BASIC), "pr_opened")
        env.submit(sc.BASIC, "result", copy.deepcopy(res))
        self.assertEqual(env.submit(sc.BASIC, "result", copy.deepcopy(res))["noop"], "envelope_duplicate_delivery")
        late = env.submit(sc.BASIC, "result", b.result_envelope(env.instr(sc.BASIC), "failed_tests"))
        self.assertEqual((late["noop"], late["return_code"]), ("late_envelope_rejected", "R-11"))

    def test_g42_outbox_lease_id_mismatch_is_caught(self):
        env = self.env()
        env.start_task(sc.BASIC)
        sc.crash_after_issue(env, sc.BASIC)
        env.store.tamper(lambda d: d["tasks"][sc.BASIC]["outbox"][0].update(lease_id="OTHER"))
        m = sc.mark(env)
        env.restart()
        js = env.journal()[m:]
        self.assertEqual(sc.tr(js), [("leased", "returned", "state_corrupted")])
        found = [r for r in js if r["kind"] == "transition_record"][0]["cond_evaluated"]
        self.assertTrue(found and found[0]["result"])
        from daemon.core import recovery
        self.assertIsNone(recovery.detect_id(env.core, env.snap(), sc.BASIC))  # returned: not classified again

    def test_g46_rejected_results_change_no_usage(self):
        env = self.env()
        env.bring_to_building(sc.BASIC)
        b = env.builder_for(sc.BASIC)
        old = copy.deepcopy(env.instr(sc.BASIC))
        b.send_result(old, "failed_tests", calls=5, wall_s=5, cost_units=5)
        env.run_builders()
        before = env.snap()["usage_record"]
        env.submit(sc.BASIC, "result", b.result_envelope(old, "failed_tests", calls=9, wall_s=9, cost_units=9))  # late
        self.assertEqual(env.snap()["usage_record"], before)

    def test_g50_owner_stop(self):
        env = self.env()
        env.bring_to_building(sc.OTHER)
        env.event("owner_stop", sc.OTHER, stop_ref="1")
        at = env.task(sc.OTHER)["task_state"]["stop_requested_at"]
        env.clock.advance(5)
        out = env.event("owner_stop", sc.OTHER, stop_ref="2")
        self.assertEqual((out["noop"], env.task(sc.OTHER)["task_state"]["stop_requested_at"]), ("owner_stop_already_requested", at))
        env.clock.advance(int(env.rules.number("hard_stop.grace_s")))
        env.core.tick()
        self.assertEqual((env.state(sc.OTHER), env.task(sc.OTHER)["task_state"]["return_code"]), ("returned", "R-07"))

    def test_g48_invalid_instruction_returns_from_every_issuing_state(self):
        found = {}
        for label, build, _ in sc.PATHS:
            env = self.env()
            task, state0, attempt, _retry = build(env)
            env.ports.catalog.tasks[task]["inputs"] = None
            m = sc.mark(env)
            attempt()
            found[state0] = ([x for x in self.tr(env, m) if x[2] == "envelope_invalid"], len(env.ports.sender.sent))
            if state0 == "building":
                self.assertEqual(env.lease(task)["status"], "returned")
        self.assertEqual(sorted(found), sorted(["queued", "building", "ci_failed", "changes_requested", "handoff", "paused_no_builder"]))
        for state, (rows, _sent) in found.items():
            self.assertEqual(rows, [(state, "returned", "envelope_invalid")], state)

    def test_g49_validator_reads_the_received_value(self):
        from daemon.core.envelope_validator import validate_instruction
        env = self.env()
        env.start_task(sc.BASIC)
        env.grant(sc.BASIC)
        good = copy.deepcopy(env.ports.sender.inboxes["mock-runner-1"][0])
        env.ports.catalog.tasks[sc.BASIC]["decision_gates"]["real_data"] = ["D-X"]
        self.assertEqual(validate_instruction(env.core, sc.BASIC, dict(good, real_data_allowed=True), [])[0], "invalid")
        self.assertEqual(validate_instruction(env.core, sc.BASIC, dict(good, real_data_allowed=False), ["D-X"])[0], "invalid")
        self.assertEqual(validate_instruction(env.core, sc.BASIC, dict(good, real_data_allowed=True), ["D-X"])[0], "valid")
        missing = {k: v for k, v in good.items() if k != "real_data_allowed"}
        self.assertEqual(validate_instruction(env.core, sc.BASIC, missing, ["D-X"]), ("invalid", ["real_data_allowed"]))
        self.assertNotIn("real_data_allowed", missing)

    def test_journal_never_holds_matched_secret_text(self):
        from daemon.core import secret_scan
        rules = Rules(raw_rules())
        value, n = secret_scan.redact(secret_scan.patterns(rules), {"a": ["x", "AKIA" + "Z" * 16]})
        self.assertEqual((value, n), ({"a": ["x", secret_scan.REDACTED]}, 1))

    def test_redaction_looks_inside_tuples(self):
        from daemon.core import secret_scan
        rules = Rules(raw_rules())
        value, n = secret_scan.redact(secret_scan.patterns(rules), {"g": ("ok", ("AKIA" + "Z" * 16,))})
        self.assertEqual((value, n), ({"g": ("ok", (secret_scan.REDACTED,))}, 1))


class NewPathsComeFromData(unittest.TestCase):
    """The paths added for G29-G50 and M1-M32 read their fields from the data, too."""

    assertBreaks = BehaviorComesFromData.assertBreaks

    def test_baseline_is_clean(self):
        for fn in (fl.m6, fl.m27, fl.m32):
            self.assertEqual(failing(run_fn(fn, raw_rules())), [])

    def test_restart_resume_check_branch_is_read(self):
        def f(raw):
            raw["handoff_failure_policy"]["restart_resume"]["preserve"]["else"] = {"stage": "preserve"}
        self.assertBreaks(sc.m38, f)

    def test_credential_table_is_read(self):
        def f(raw):
            raw["core_contract"]["expected_outputs"]["credential_of_effect"]["revoke_preserve_credential"] = "builder_token"
        self.assertBreaks(sc.m44, f)

    def test_conflict_relation_is_read(self):
        def f(raw):
            [g for g in raw["lease_guards"] if g["id"] == "no_conflict_lease"][0].pop("conflict_match")
        self.assertBreaks(fl.m13, f)

    def test_validate_instruction_rules_are_read(self):
        def f(raw):
            vi = raw["core_contract"]["operations"]["validate_instruction"]
            vi["rules"] = [r for r in vi["rules"] if r["id"] != "decision_ref_recorded"]
        self.assertBreaks(fl.m32, f)

    def test_guard_on_fail_states_are_read(self):
        def f(raw):
            g = [g for g in raw["lease_guards"] if g["id"] == "instruction_envelope_valid"][0]
            g["on_fail"]["only_in_states"] = [s for s in g["on_fail"]["only_in_states"] if s != "building"]
        self.assertBreaks(sc.m30, f)

    def test_hard_stop_trigger_events_are_read(self):
        def f(raw):
            for trig in raw["core_contract"]["operations"]["hard_stop"]["trigger_events"].values():
                trig["states"] = []
        self.assertBreaks(fl.m27, f)

    def test_owner_stop_noop_rules_are_read(self):
        self.assertBreaks(fl.m27, lambda raw: raw.update(noop_rules=[r for r in raw["noop_rules"] if r["event"] != "owner_stop"]))

    def test_expiry_events_by_state_are_read(self):
        self.assertBreaks(sc.m41, lambda raw: raw["state_integrity"]["normal_expiry"]["events_by_state"].pop("leased"))

    def test_idempotency_key_fields_are_read(self):
        def f(raw):
            raw["core_contract"]["operations"]["accept_envelope"]["idempotency_key_fields"] = ["task_id", "lease_generation", "envelope_kind"]
        self.assertBreaks(sc.m39, f)

    def test_field_value_sets_are_read(self):
        self.assertBreaks(sc.m28, lambda raw: raw["core_contract"]["operations"]["accept_envelope"]["field_value_sets"]["fence_violation_report"].update(kind=["token_mismatch"]))

    def test_corruption_applies_to_is_read(self):
        def f(raw):
            raw["state_integrity"]["corruption"]["applies_to"]["cond"] = [{"field": "task_state.state", "op": "==", "value": "nowhere"}]
        self.assertBreaks(sc.m44, f)

    def test_end_lease_applies_when_is_read(self):
        self.assertBreaks(sc.m41, lambda raw: raw["concurrency"]["lease_end"]["applies_when"][0].update(op="!="))

    def test_secret_scan_states_are_read(self):
        def f(raw):
            for s in raw["preserve_manifest"]["secret_patterns"]["scan"]:
                if s["id"] == "result_envelope":
                    s["states"] = []
        self.assertBreaks(fl.m14, f)

    def test_lock_self_value_is_read(self):
        self.assertBreaks(sc.m41, lambda raw: [g for g in raw["lease_guards"] if g["id"] == "lock_acquired"][0]["check"].update(value=[None]))

    def test_outside_reads_are_read(self):
        self.assertBreaks(fl.m6, lambda raw: raw["audit_triggers"].update(immediate_audit_paths=[]))
        self.assertBreaks(fl.m7, lambda raw: raw["audit_triggers"]["periodic"].update(every=5))
        self.assertBreaks(fl.m19, lambda raw: raw.update(post_merge_states=["done"]))
        self.assertBreaks(fl.m31, lambda raw: raw["record_separation"]["merge_observation_fields"].pop("integration_check"))

    def test_rows_without_cond_follow_the_table(self):
        self.assertBreaks(fl.m4, lambda raw: _transition(raw, "merge_wait", "reviewer_available").update(to="pr_open"))
        self.assertBreaks(fl.m23, lambda raw: _transition(raw, "merged", "impl_counter_incremented", "done").update(to="audit_queued"))

    def test_switch_sources_are_read(self):
        self.assertBreaks(fl.m18, lambda raw: raw["switch_policy"]["allowed_sources"].append("target_site_http"))

    def test_predicate_ops_are_read(self):
        def f(raw):
            raw["core_contract"]["predicate_ops"]["added_by_G49"].pop("subset_of")
        self.assertBreaks(fl.m32, f)


class Static(unittest.TestCase):
    def test_static_checks(self):
        for name, bad in static_checks.all_static(RULES):
            self.assertEqual(bad, [], name)

    def _network_or_cli_in(self, source):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "probe.py").write_text(source, encoding="utf-8")
            return static_checks.no_network_or_cli(Path(d))

    def test_dynamic_code_execution_and_import_are_noticed(self):
        for source in ("eval('1')", "exec('x = 1')", "compile('1', 'f', 'eval')", "__import__('os')",
                       "import importlib", "from importlib import import_module", "import importlib.util",
                       "import runpy", "import builtins", "from builtins import eval", "f = eval",
                       "import os\nos.__import__('x')", "x.import_module('y')", "from . import importlib"):
            self.assertNotEqual(self._network_or_cli_in(source), [], source)

    def test_ordinary_code_and_re_compile_are_not_flagged(self):
        self.assertEqual(self._network_or_cli_in("import re\nimport json\nP = re.compile('a')\nv = json.loads('1')\n"), [])

    def test_existing_network_and_cli_bans_still_hold(self):
        for source in ("import subprocess", "import socket", "import os\nos.system('x')"):
            self.assertNotEqual(self._network_or_cli_in(source), [], source)

    def test_this_test_file_has_no_model_identifiers(self):
        self.assertEqual(static_checks.no_model_identifiers([__file__]), [])

    def test_core_does_not_name_prose_keys(self):
        self.assertEqual(static_checks.no_natural_language_reads(), [])


class Journal(unittest.TestCase):
    def test_journal_is_append_only_and_ordered(self):
        env = sc.MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        first = env.journal()
        env.submit(sc.BASIC, "heartbeat", env.builder_for(sc.BASIC).heartbeat_envelope(env.instr(sc.BASIC)))
        env.restart()
        later = env.journal()
        self.assertEqual(later[: len(first)], first)
        self.assertEqual([r["seq"] for r in later], list(range(1, len(later) + 1)))
        kinds = {r["kind"] for r in later}
        self.assertLessEqual(kinds, {"transition_record", "side_effect_record", "noop_record", "return_record",
                                      "intent_record", "result_record", "diagnostic_record"})

    def test_transition_record_has_the_contract_fields(self):
        env = sc.MockEnv(str(RULES), str(TASKS))
        env.start_task(sc.BASIC)
        rec = [r for r in env.journal() if r["kind"] == "transition_record"][0]
        for k in ("task_id", "from", "to", "event", "at", "cond_evaluated"):
            self.assertIn(k, rec)
        grant = env.grant(sc.BASIC)
        rec = [r for r in env.journal() if r["kind"] == "transition_record"][-1]
        self.assertTrue(rec["cond_evaluated"] and all("result" in c for c in rec["cond_evaluated"]))

    def test_clock_is_virtual(self):
        env = sc.MockEnv(str(RULES), str(TASKS))
        t0 = env.clock.now()
        env.clock.advance(10)
        self.assertEqual(env.clock.now(), t0 + 10)
        env.clock.set(5)
        self.assertEqual(env.clock.now(), 5)


class ResultGates(unittest.TestCase):
    """R-01 and R-09 must be evaluated from structured predicates before a PR is recorded."""

    def ready(self, rules=None, status="pr_opened", **fields):
        env = MockEnv(rules or raw_rules(), str(TASKS))
        env.bring_to_building(sc.BASIC)
        envelope = env.builder_for(sc.BASIC).result_envelope(env.instr(sc.BASIC), status, **fields)
        envelope.setdefault("pr_body", {"task_id": sc.BASIC, "authors": [envelope["builder"]],
                                        "target_sha": envelope["head_sha"], "test_log_ref": envelope["test_log_ref"]})
        return env, envelope

    def submit(self, env, envelope):
        return env.submit(sc.BASIC, "result", envelope)

    def assert_scope_return(self, env, envelope):
        out = self.submit(env, envelope)
        self.assertEqual(out["transition"], ("building", "returned", "result_out_of_scope"))
        self.assertEqual(env.state(sc.BASIC), "returned")
        self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-01")
        self.assertEqual(env.lease(sc.BASIC)["status"], "returned")
        self.assertNotIn(sc.BASIC, env.core.snapshot().get("pr", {}))

    def test_outside_mixed_forbidden_and_invalid_paths_return_r01(self):
        for paths in (["docs/BLUEPRINT.md"], ["tools/mock/basic/ok.py", "docs/out.md"],
                      ["tools/mock/basic/../../../docs/out.md"], ["/tools/mock/basic/ok.py"],
                      ["tools/mock/basic/*"], [""], [7]):
            with self.subTest(paths=paths):
                env, envelope = self.ready(touched_paths=paths)
                self.assert_scope_return(env, envelope)

    def test_malformed_path_containers_fail_closed(self):
        for paths in (False, 0, "", {}, {"tools/mock/basic/ok.py": True}, "tools/mock/basic/ok.py"):
            with self.subTest(paths=paths):
                env, envelope = self.ready(touched_paths=paths)
                self.assert_scope_return(env, envelope)

    def test_missing_paths_are_an_invalid_envelope(self):
        env, envelope = self.ready()
        del envelope["touched_paths"]
        out = self.submit(env, envelope)
        self.assertEqual((out["accepted"], out["return_code"]), (False, "R-13"))
        self.assertEqual(env.state(sc.BASIC), "building")

    def test_scope_applies_to_failed_results_too(self):
        env, envelope = self.ready(status="failed_tests", touched_paths=["docs/out.md"])
        self.assert_scope_return(env, envelope)

    def test_normalized_and_exact_allowed_paths_open_pr(self):
        for allowed, paths in ((["tools/mock/basic/**"], ["tools/mock/./basic//sub/ok.py"]),
                               (["tools/mock/basic/ok.py"], ["tools/mock/basic/ok.py"]),
                               (["tools/mock/basic/**"], [])):
            with self.subTest(paths=paths):
                env, envelope = self.ready(touched_paths=paths)
                env.ports.catalog.task(sc.BASIC)["allowed_paths"] = allowed
                out = self.submit(env, envelope)
                self.assertEqual(out["transition"], ("building", "pr_open", "result_pr_opened"))
                self.assertEqual(env.lease(sc.BASIC)["status"], "completed")

    def test_forbidden_wins_inside_allowed_paths(self):
        env, envelope = self.ready(touched_paths=["tools/mock/basic/private/x.csv"])
        env.ports.catalog.task(sc.BASIC)["forbidden_paths"] = ["tools/mock/basic/private/*.csv"]
        self.assert_scope_return(env, envelope)

    def test_missing_empty_and_wrong_type_pr_fields_reject_with_r09(self):
        for field in ("task_id", "authors", "target_sha", "test_log_ref"):
            for value in (None, "", "  ", [], {}, False, 0):
                with self.subTest(field=field, value=value):
                    env, envelope = self.ready()
                    if value is None:
                        del envelope["pr_body"][field]
                    else:
                        envelope["pr_body"][field] = value
                    before = env.task(sc.BASIC)
                    out = self.submit(env, envelope)
                    self.assertEqual((out["accepted"], out["return_code"]), (False, "R-09"))
                    self.assertEqual(env.task(sc.BASIC), before)
                    self.assertNotIn(sc.BASIC, env.core.snapshot().get("pr", {}))

    def test_missing_or_malformed_pr_body_rejects_then_same_envelope_can_retry(self):
        for body in (None, "task_id authors target_sha test_log_ref", [], {}, False):
            with self.subTest(body=body):
                env, envelope = self.ready()
                valid = envelope.pop("pr_body")
                if body is not None:
                    envelope["pr_body"] = body
                out = self.submit(env, envelope)
                self.assertEqual((out["accepted"], out["return_code"]), (False, "R-09"))
                envelope["pr_body"] = valid
                self.assertEqual(self.submit(env, envelope)["transition"],
                                 ("building", "pr_open", "result_pr_opened"))
                self.assertEqual(self.submit(env, envelope)["noop"], "envelope_duplicate_delivery")

    def test_pr_body_is_only_required_for_pr_opened(self):
        env, envelope = self.ready(status="failed_tests")
        del envelope["pr_body"]
        out = self.submit(env, envelope)
        self.assertEqual(out["transition"], ("building", "building", "result_failed_tests"))

    def test_scope_failure_precedes_body_failure(self):
        env, envelope = self.ready(touched_paths=["docs/out.md"])
        del envelope["pr_body"]
        self.assert_scope_return(env, envelope)

    def test_secret_precedes_scope_and_body_failures(self):
        # Synthetic matches only; exercise each failure separately and together.
        for scope_bad, body_bad in ((False, True), (True, False), (True, True)):
            for status in ("pr_opened", "failed_tests"):
                with self.subTest(scope_bad=scope_bad, body_bad=body_bad, status=status):
                    env, envelope = self.ready(status=status)
                    if scope_bad:
                        envelope["touched_paths"] = ["docs/out.md"]
                    if body_bad:
                        del envelope["pr_body"]
                    synthetic = "AKIA" + "Z" * 16
                    envelope["test_log_ref"] = synthetic
                    seen = env.task(sc.BASIC)["inbox_seen"]
                    mark = sc.mark(env)
                    out = self.submit(env, envelope)
                    self.assertFalse(out["accepted"])
                    self.assertEqual(out["transition"], ("building", "returned", "secret_detected"))
                    self.assertEqual(out["secret_detected"], 1)
                    self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-10")
                    self.assertEqual(env.lease(sc.BASIC)["status"], "revoked")
                    self.assertEqual(env.task(sc.BASIC)["inbox_seen"], seen)
                    self.assertNotIn(sc.BASIC, env.core.snapshot().get("pr", {}))
                    journal = env.journal()[mark:]
                    self.assertTrue(all(effect in sc.se(journal) for effect in
                                        ("terminate_process", "revoke_write_credential", "revoke_token")))
                    self.assertNotIn(synthetic, json.dumps(env.core.snapshot()))
                    self.assertNotIn(synthetic, json.dumps(env.journal()))

    def test_stale_or_expired_secret_result_cannot_revoke_current_lease(self):
        for failure in ("stale", "expired"):
            with self.subTest(failure=failure):
                env, envelope = self.ready(touched_paths=["docs/out.md"])
                del envelope["pr_body"]
                envelope["test_log_ref"] = "AKIA" + "Z" * 16
                if failure == "stale":
                    envelope["fencing_token"] -= 1  # well-typed stale token; malformed types are R-13
                else:
                    env.clock.set(env.lease(sc.BASIC)["expires_at"] + 1)
                before = env.task(sc.BASIC)
                out = self.submit(env, envelope)
                self.assertEqual((out["accepted"], out["return_code"]), (False, "R-11"))
                self.assertNotIn("secret_detected", out)
                self.assertEqual(env.task(sc.BASIC), before)

    def test_invalid_or_duplicate_secret_result_keeps_earlier_rejection(self):
        for failure in ("required_missing", "duplicate"):
            with self.subTest(failure=failure):
                env, envelope = self.ready(touched_paths=["docs/out.md"])
                del envelope["pr_body"]
                envelope["test_log_ref"] = "AKIA" + "Z" * 16
                if failure == "required_missing":
                    del envelope["head_sha"]
                    expected = ("envelope_rejected_invalid", "R-13")
                else:
                    from daemon.core.envelope_validator import dedup_key
                    key = dedup_key(env.core.rules, sc.BASIC, "result", envelope)
                    env.store.tamper(lambda d: d["tasks"][sc.BASIC]["inbox_seen"].update({key: {"first_seen_at": 0}}))
                    expected = ("envelope_duplicate_delivery", None)
                before = env.task(sc.BASIC)
                out = self.submit(env, envelope)
                self.assertFalse(out["accepted"])
                self.assertEqual((out["noop"], out["return_code"]), expected)
                self.assertNotIn("secret_detected", out)
                self.assertEqual(env.task(sc.BASIC), before)

    def test_secret_scan_order_is_read_from_rules(self):
        raw = raw_rules()
        scan = next(s for s in raw["preserve_manifest"]["secret_patterns"]["scan"]
                    if s["id"] == "result_envelope")
        scan["after_check"] = "pr_body_fields"
        env, envelope = self.ready(raw)
        del envelope["pr_body"]
        envelope["test_log_ref"] = "AKIA" + "Z" * 16
        self.assertEqual(self.submit(env, envelope)["return_code"], "R-09")

    def test_invalid_secret_scan_boundary_prevents_startup(self):
        from daemon.core.ports import SpecGap
        for anchor in (None, "", "missing_check", "duplicate_check"):
            with self.subTest(anchor=anchor):
                raw = raw_rules()
                scan = next(s for s in raw["preserve_manifest"]["secret_patterns"]["scan"]
                            if s["id"] == "result_envelope")
                if anchor is None:
                    del scan["after_check"]
                else:
                    scan["after_check"] = anchor
                if anchor == "duplicate_check":
                    checks = raw["core_contract"]["operations"]["accept_envelope"]["checks_in_order"]
                    checks.extend([dict(checks[0], id=anchor), dict(checks[0], id=anchor)])
                with self.assertRaisesRegex(SpecGap, "after_check"):
                    self.ready(raw)

    def test_stale_result_cannot_trigger_scope_or_body_rejection(self):
        env, envelope = self.ready(touched_paths=["docs/out.md"])
        envelope["fencing_token"] -= 1  # keep the lease-mismatch check distinct from identity type validation
        del envelope["pr_body"]
        before = env.task(sc.BASIC)
        out = self.submit(env, envelope)
        self.assertEqual((out["accepted"], out["return_code"]), (False, "R-11"))
        self.assertEqual(env.task(sc.BASIC), before)

    def test_required_body_fields_are_read_from_rules(self):
        raw = raw_rules()
        raw["core_contract"]["operations"]["accept_envelope"]["pr_body_required_fields"].append("extra_evidence")
        env, envelope = self.ready(raw)
        self.assertEqual(self.submit(env, envelope)["return_code"], "R-09")
        envelope["pr_body"]["extra_evidence"] = "mock://extra"
        self.assertEqual(self.submit(env, envelope)["transition"], ("building", "pr_open", "result_pr_opened"))

    def test_predicates_recheck_the_pr_transition(self):
        # Even if an accept check is accidentally removed, the transition's cond must block the PR.
        for check_id, fields in (("result_scope", {"touched_paths": ["docs/out.md"]}),
                                 ("pr_body_fields", {"pr_body": {}})):
            with self.subTest(check_id=check_id):
                raw = raw_rules()
                checks = raw["core_contract"]["operations"]["accept_envelope"]["checks_in_order"]
                checks[:] = [c for c in checks if c["id"] != check_id]
                env, envelope = self.ready(raw, **fields)
                self.assertIsNone(self.submit(env, envelope)["transition"])
                self.assertEqual(env.state(sc.BASIC), "building")
                self.assertNotIn(sc.BASIC, env.core.snapshot().get("pr", {}))

    def test_body_text_values_must_be_nonblank_including_list_items(self):
        for value in ([""], ["  "], ["author", None], [False], [42]):
            with self.subTest(value=value):
                env, envelope = self.ready()
                envelope["pr_body"]["authors"] = value
                self.assertEqual(self.submit(env, envelope)["return_code"], "R-09")

    def test_malformed_scope_configuration_fails_closed(self):
        for field, value in (("allowed_paths", None), ("allowed_paths", "tools/mock/basic/**"),
                             ("allowed_paths", [None]), ("forbidden_paths", None),
                             ("forbidden_paths", [42])):
            with self.subTest(field=field, value=value):
                env, envelope = self.ready(touched_paths=["tools/mock/basic/ok.py"])
                env.ports.catalog.task(sc.BASIC)[field] = value
                self.assert_scope_return(env, envelope)


class ScopeForbiddenFirst(unittest.TestCase):
    """R-01 (G54): a forbidden glob that is not <dir>/** still wins over a broader allowed <dir>/**."""

    def out_of_scope(self, task, touched):
        from types import SimpleNamespace
        from daemon.core.observation import out_of_scope
        core = SimpleNamespace(ports=SimpleNamespace(catalog=SimpleNamespace(task=lambda _tid: task)))
        return out_of_scope(core, "T-X", touched)

    def test_single_star_forbidden_glob_is_not_skipped(self):
        task = {"allowed_paths": ["data/**"], "forbidden_paths": ["data/registry/*.csv"]}
        self.assertTrue(self.out_of_scope(task, ["data/registry/x.csv"]))
        self.assertFalse(self.out_of_scope(task, ["data/other/x.csv"]))

    def test_dir_star_star_and_exact_forbidden_still_win(self):
        task = {"allowed_paths": ["docs/**"], "forbidden_paths": ["docs/decisions/**", "docs/BLUEPRINT.md"]}
        self.assertTrue(self.out_of_scope(task, ["docs/decisions/d.md"]))
        self.assertTrue(self.out_of_scope(task, ["docs/BLUEPRINT.md"]))
        self.assertFalse(self.out_of_scope(task, ["docs/notes.md"]))

    def test_approved_canon_scope_is_the_only_exception(self):
        task = {"allowed_paths": ["data/**"], "forbidden_paths": ["data/registry/*.csv"],
                "canon_change": {"approval": {"scope_paths": ["data/registry/x.csv"]}}}
        self.assertFalse(self.out_of_scope(task, ["data/registry/x.csv"]))
        self.assertTrue(self.out_of_scope(task, ["data/registry/y.csv"]))


class ScopePathsAreNormalized(unittest.TestCase):
    """R-01: a touched path is normalized before it is compared; what cannot be normalized is out of scope."""

    def out_of_scope(self, touched, task=None):
        return ScopeForbiddenFirst.out_of_scope(self, task or {"allowed_paths": ["tools/mock/basic/**"],
                                                                "forbidden_paths": ["docs/**"]}, touched)

    def test_dot_dot_that_leaves_the_allowed_directory_is_out_of_scope(self):
        self.assertTrue(self.out_of_scope(["tools/mock/basic/../../../docs/x"]))
        self.assertTrue(self.out_of_scope(["tools/mock/basic/../../../docs/BLUEPRINT.md"]))

    def test_dot_dot_is_refused_even_when_it_would_stay_inside(self):
        self.assertTrue(self.out_of_scope(["tools/mock/basic/../basic/ok.py"]))

    def test_absolute_backslash_glob_and_empty_paths_are_out_of_scope(self):
        for bad in ("/tools/mock/basic/ok.py", "C:/tools/mock/basic/ok.py", "tools\\mock\\basic\\ok.py",
                    "tools/mock/basic/*", "tools/mock/basic/ok.p[y]", "", ".", "./", None, 7):
            self.assertTrue(self.out_of_scope([bad]), repr(bad))

    def test_dot_segments_and_double_slashes_are_dropped(self):
        self.assertFalse(self.out_of_scope(["tools/mock/./basic//sub/ok.py"]))
        self.assertTrue(self.out_of_scope(["tools/./docs//x"], {"allowed_paths": ["tools/**"], "forbidden_paths": ["tools/docs/**"]}))

    def test_forbidden_wins_after_normalization(self):
        task = {"allowed_paths": ["docs/**"], "forbidden_paths": ["docs/decisions/**"]}
        self.assertTrue(self.out_of_scope(["docs/./decisions//d.md"], task))

    def test_normalize_path(self):
        from daemon.core.observation import normalize_path
        self.assertEqual(normalize_path("a/./b//c"), "a/b/c")
        for bad in ("../a", "a/../b", "/a", "a/..", "a\\b", "a*", ""):
            self.assertIsNone(normalize_path(bad), bad)

    def test_the_approved_scope_exception_is_normalized_too(self):
        task = {"allowed_paths": ["data/**"], "forbidden_paths": ["data/registry/*.csv"],
                "canon_change": {"approval": {"scope_paths": ["data/registry/x.csv", "data/registry/../registry/y.csv"]}}}
        self.assertFalse(self.out_of_scope(["data/./registry/x.csv"], task))
        self.assertTrue(self.out_of_scope(["data/registry/y.csv"], task))


class ReviewerFamilyIsRegistered(unittest.TestCase):
    """self_review_rejected fails closed: the family is read from the reviewer registry, not from the payload."""

    def family(self, pr, payload):
        from types import SimpleNamespace
        from daemon.core.observation import reviewer_family
        pool = [{"name": "r-a", "family": "fam-a", "available": True}, {"name": "r-b", "family": "fam-b", "available": True}]
        core = SimpleNamespace(ports=SimpleNamespace(reviewers=SimpleNamespace(candidates=lambda: pool)))
        return reviewer_family(core, pr, payload)

    def test_family_comes_from_the_registry(self):
        self.assertEqual(self.family({"reviewer": None}, {"reviewer": "r-b", "reviewer_family": "fam-b"}), ("fam-b", None))

    def test_missing_or_empty_family_is_rejected(self):
        for payload in ({"reviewer": "r-b"}, {"reviewer": "r-b", "reviewer_family": ""}, {"reviewer": "r-b", "reviewer_family": None}):
            self.assertEqual(self.family({"reviewer": None}, payload), (None, "reviewer_family_missing"))

    def test_claimed_family_must_match_the_registry(self):
        self.assertEqual(self.family({"reviewer": None}, {"reviewer": "r-a", "reviewer_family": "fam-b"}),
                         (None, "reviewer_family_mismatch"))

    def test_unregistered_or_missing_reviewer_is_rejected(self):
        self.assertEqual(self.family({"reviewer": None}, {"reviewer": "nobody", "reviewer_family": "fam-b"}),
                         (None, "reviewer_not_registered"))
        self.assertEqual(self.family({"reviewer": None}, {"reviewer_family": "fam-b"}), (None, "reviewer_not_registered"))

    def test_only_the_assigned_reviewer_may_report(self):
        pr = {"reviewer": "r-b"}
        self.assertEqual(self.family(pr, {"reviewer": "r-b", "reviewer_family": "fam-b"}), ("fam-b", None))
        self.assertEqual(self.family(pr, {"reviewer": "r-a", "reviewer_family": "fam-a"}), (None, "reviewer_not_assigned"))
        self.assertEqual(self.family(pr, {"reviewer_family": "fam-b"}), (None, "reviewer_not_assigned"))

    def test_held_review_must_match_later_assignment(self):
        for verdict in ("approved", "changes_requested"):
            env = MockEnv(str(RULES), str(TASKS))
            fl.open_pr(env, fl.BASIC)
            env.ports.reviewers.builders = [*env.ports.reviewers.builders, dict(name="R2", family="family-c")]
            env.observe(fl.BASIC, "review_result", verdict=verdict, sha=fl.H1, reviewer="R2", reviewer_family="family-c")
            self.assertTrue(env.snap()["held"][fl.BASIC])
            env.observe(fl.BASIC, "ci", conclusion="success", sha=fl.H1)
            pr = fl.pr_of(env, fl.BASIC)
            self.assertEqual(pr["reviewer"], "mock-builder-2")
            self.assertEqual(env.state(fl.BASIC), "review_in_progress")
            self.assertFalse(env.snap()["held"][fl.BASIC])
            self.assertFalse(pr["review_results"])
            self.assertFalse(pr.get("approved_head_sha"))
            fl.review(env, fl.BASIC)
            self.assertEqual(fl.pr_of(env, fl.BASIC)["approved_head_sha"], fl.H1)

    def test_self_review_of_an_assigned_author_family_is_rejected_end_to_end(self):
        """The reviewer assigned earlier shares a family with an author who joined later (handoff): rejected."""
        env = sc.MockEnv(str(RULES), str(TASKS))
        fl.open_pr(env, fl.BASIC)
        env.observe(fl.BASIC, "ci", conclusion="success", sha=fl.H1)
        self.assertEqual(fl.pr_of(env, fl.BASIC)["reviewer"], "mock-builder-2")
        env.store.tamper(lambda d: d["journal"].append({"kind": "side_effect_record", "id": "issue_lease", "task_id": fl.BASIC,
                                                         "args": {"builder": "mock-builder-2"}, "seq": 10**6}))
        mark = len(env.journal())
        env.observe(fl.BASIC, "review_result", verdict="approved", sha=fl.H1, reviewer="mock-builder-2", reviewer_family="mock-family-b")
        whats = [r["what"] for r in env.journal()[mark:] if r["kind"] == "diagnostic_record"]
        self.assertEqual(whats, ["self_review_rejected"])
        self.assertEqual(env.state(fl.BASIC), "review_in_progress")
        self.assertEqual(fl.pr_of(env, fl.BASIC)["review_results"], [])


class HeadResultReplay(unittest.TestCase):
    def test_early_results_can_be_replayed_once_on_the_new_head(self):
        env = MockEnv(str(RULES), str(TASKS))
        task = fl.SCHEMA
        fl.open_pr(env, task, touched=["packages/schemas/x.json"])
        pr = fl.pr_of(env, task)
        env.ports.git.set_diff(task, pr["base_sha"], fl.H2, pr["changed_paths"])
        ci = dict(sha=fl.H2, conclusion="success")
        audit = dict(sha=fl.H2, verdict="pass")
        self.assertFalse(env.observe(task, "ci", **ci)["applied"])
        self.assertFalse(env.observe(task, "audit_result", **audit)["applied"])
        self.assertEqual(env.state(task), "pr_open")

        env.observe(task, "head_sha", sha=fl.H2)
        self.assertEqual(env.observe(task, "ci", **ci)["transition"], ("pr_open", "review_pending", "ci_passed"))
        self.assertEqual(env.observe(task, "ci", **ci)["noop"], "ci_passed_duplicate")
        fl.review(env, task)
        self.assertEqual(env.state(task), "audit_pending")
        self.assertTrue(env.observe(task, "audit_result", **audit)["applied"])
        self.assertEqual(env.observe(task, "audit_result", **audit)["noop"], "audit_result_duplicate")
        self.assertEqual(len(fl.pr_of(env, task)["audit_results"]), 1)
        self.assertEqual(env.state(task), "merge_wait")

    def test_early_failure_and_queued_audit_are_deduplicated_after_acceptance(self):
        env = MockEnv(str(RULES), str(TASKS))
        fl.open_pr(env, fl.BASIC)
        failure = dict(sha=fl.H2, conclusion="failure")
        self.assertFalse(env.observe(fl.BASIC, "ci", **failure)["applied"])
        env.observe(fl.BASIC, "head_sha", sha=fl.H2)
        self.assertTrue(env.observe(fl.BASIC, "ci", **failure)["applied"])
        self.assertEqual(env.state(fl.BASIC), "ci_failed")
        self.assertEqual(env.observe(fl.BASIC, "ci", **failure)["noop"], "notification_retry")

        env = MockEnv(str(RULES), str(TASKS))
        fl.open_pr(env, fl.SCHEMA, touched=["packages/schemas/x.json"])
        audit = dict(sha=fl.H1, verdict="pass")
        self.assertTrue(env.observe(fl.SCHEMA, "audit_result", **audit)["held"])
        self.assertEqual(env.observe(fl.SCHEMA, "audit_result", **audit)["noop"], "audit_result_duplicate")
        self.assertEqual(len(env.snap()["held"][fl.SCHEMA]), 1)


class LandingValidation(unittest.TestCase):
    """A missing SHA is never a match, and landings without a merge commit are not taken for one landing."""

    def ready(self):
        env = sc.MockEnv(str(RULES), str(TASKS))
        fl.approve_to_wait(env, fl.BASIC)
        return env, fl.pr_of(env, fl.BASIC)

    def landing(self, env, **kw):
        base = {"integration_check": "mock://ci/base"}
        base.update(kw)
        return env.observe(fl.BASIC, "landing", **base)

    def test_complete_landing_is_valid(self):
        env, pr = self.ready()
        self.landing(env, head_sha_at_merge=pr["approved_head_sha"], base_sha_at_merge=pr["approved_base_sha"], merge_commit_sha="e" * 40)
        self.assertEqual(env.state(fl.BASIC), "audit_queued")
        self.assertTrue(env.snap()["completion_facts"][0]["valid"])

    def test_missing_head_or_base_at_merge_is_invalid(self):
        for missing in ("head_sha_at_merge", "base_sha_at_merge"):
            env, pr = self.ready()
            kw = dict(head_sha_at_merge=pr["approved_head_sha"], base_sha_at_merge=pr["approved_base_sha"], merge_commit_sha="e" * 40)
            kw.pop(missing)
            self.landing(env, **kw)
            self.assertEqual(env.state(fl.BASIC), "merged_invalid_approval", missing)
            self.assertFalse(env.snap()["completion_facts"][0]["valid"], missing)

    def test_none_equal_none_does_not_validate(self):
        env, pr = self.ready()
        env.store.tamper(lambda d: d["pr"][fl.BASIC].update(approved_head_sha=None, approved_base_sha=None))
        self.landing(env, merge_commit_sha="e" * 40)
        self.assertEqual(env.state(fl.BASIC), "merged_invalid_approval")
        self.assertFalse(env.snap()["completion_facts"][0]["valid"])

    def test_empty_strings_do_not_validate(self):
        env, pr = self.ready()
        env.store.tamper(lambda d: d["pr"][fl.BASIC].update(approved_head_sha="", approved_base_sha=""))
        self.landing(env, head_sha_at_merge="", base_sha_at_merge="", merge_commit_sha="e" * 40)
        self.assertEqual(env.state(fl.BASIC), "merged_invalid_approval")

    def test_landings_without_merge_commit_are_told_apart(self):
        from daemon.core.observation import _landing_key
        a = _landing_key("T", {"head_sha_at_merge": "1", "base_sha_at_merge": "b", "integration_check": "c"})
        b = _landing_key("T", {"head_sha_at_merge": "2", "base_sha_at_merge": "b", "integration_check": "c"})
        self.assertNotEqual(a, b)
        self.assertEqual(a, _landing_key("T", {"head_sha_at_merge": "1", "base_sha_at_merge": "b", "integration_check": "c"}))
        self.assertNotEqual(_landing_key("T", {"merge_commit_sha": "x"}), _landing_key("T", {}))
        self.assertEqual(_landing_key("T", {"merge_commit_sha": "x", "head_sha_at_merge": "1"}),
                         _landing_key("T", {"merge_commit_sha": "x", "head_sha_at_merge": "2"}))

    def test_two_different_landings_without_merge_commit_are_both_recorded(self):
        env, pr = self.ready()
        self.landing(env, head_sha_at_merge=fl.H2, base_sha_at_merge="b" * 40)
        self.landing(env, head_sha_at_merge=fl.H3, base_sha_at_merge="b" * 40)
        self.assertEqual(len(env.snap()["completion_facts"]), 2)
        self.landing(env, head_sha_at_merge=fl.H3, base_sha_at_merge="b" * 40)
        self.assertEqual(len(env.snap()["completion_facts"]), 2)


class FollowupRound8(unittest.TestCase):
    def test_restart_with_unreadable_phase_counts_the_restart_once(self):
        res = results()["M38"]
        rows = [c for c in res["checks"] if "restart_count" in c["name"]]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], sc.PASS)

    def test_tick_settles_secret_hits_after_a_normal_expiry(self):
        res = results()["M41"]
        rows = [c for c in res["checks"] if "비밀값 검출" in c["name"]]
        self.assertEqual([c["status"] for c in rows], [sc.PASS])

    def test_mock_tasks_are_marked_as_fixture(self):
        cfg = json.loads(TASKS.read_text(encoding="utf-8"))
        self.assertEqual(cfg["origin"], "fixture")
        self.assertIs(cfg["fixture_only"], True)

    def test_readme_does_not_claim_mock_tasks_has_no_numbers(self):
        text = (ROOT / "tools/daemon/README.md").read_text(encoding="utf-8")
        row = [ln for ln in text.splitlines() if ln.startswith("| `mock_tasks.json`")][0]
        self.assertIn("fixture", row)
        self.assertNotIn("수치는 두지 않는다(G01)", row)
        self.assertIn("max_wall_s", row)


class StartGateEnforcement(unittest.TestCase):
    """audit1-start-gates-enforcement: blocked -> queued (prereqs_satisfied) carries a structured cond
    task.decision_gates.start subset_of task_state.decisions_recorded, and the core enforces it. The observation
    layer raises the event once the prerequisite tasks hold; a direct prereqs_satisfied event is held to the same cond
    (the prerequisite part is PrereqAndMergeGateCond)."""

    def env(self, start, rules=None):
        env = MockEnv(rules if rules is not None else str(RULES), str(TASKS))
        gates = env.ports.catalog.tasks[fl.GATED]["decision_gates"]
        if start is None:
            del gates["start"]
        else:
            gates["start"] = start
        return env

    def record(self, env, dec):
        env.observe(None, "decision_record", decision_id=dec, recorded_at=env.clock.now(), recorded_by="mock-owner",
                    source_ref=f"mock://decision/{dec}")

    def unmet(self, env):
        return [r for r in env.journal() if r["kind"] == "diagnostic_record" and r["what"] == "cond_not_met"
                and r.get("event") == "prereqs_satisfied" and r["task_id"] == fl.GATED]

    def transitions(self, env):
        return [(r["from"], r["to"], r["event"]) for r in env.journal()
                if r["kind"] == "transition_record" and r["task_id"] == fl.GATED]

    def test_row_carries_the_structured_start_cond(self):
        row = [t for t in raw_rules()["transitions"] if (t["from"], t["to"], t["event"]) == ("blocked", "queued", "prereqs_satisfied")]
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]["cond"], [{"field": "prereq_tasks_in(post_merge_states)", "op": "==", "value": True},
                                          {"field": "task.decision_gates.start", "op": "subset_of",
                                           "value": "task_state.decisions_recorded"}])
        self.assertIn("task.decision_gates.start", json.dumps(Rules(raw_rules()).transitions, ensure_ascii=False))

    def test_start_gate_blocks(self):
        env = self.env(["D-X"])
        env.start_task(fl.GATED)
        self.assertEqual(env.state(fl.GATED), "blocked")
        self.assertEqual(self.transitions(env), [])
        diag = self.unmet(env)
        self.assertEqual(len(diag), 1)
        self.assertEqual([(c["field"], c["left"], c["result"]) for c in diag[0]["cond"]],
                         [("prereq_tasks_in(post_merge_states)", True, True), ("task.decision_gates.start", ["D-X"], False)])

    def test_start_gate_blocks_a_direct_event(self):
        """The reviewer's reproduction: prereqs_satisfied fed straight to the core, D-X not recorded."""
        env = self.env(["D-X"])
        env.core.register_task(fl.GATED, "blocked")
        out = env.event("prereqs_satisfied", fl.GATED)
        self.assertFalse(out.get("applied"), out)
        self.assertEqual(env.state(fl.GATED), "blocked")

    def test_start_gate_opens(self):
        env = self.env(["D-X"])
        env.start_task(fl.GATED)
        self.record(env, "D-X")
        self.assertEqual(env.state(fl.GATED), "queued")
        self.assertEqual(self.transitions(env), [("blocked", "queued", "prereqs_satisfied")])
        rec = [r for r in env.journal() if r["kind"] == "transition_record" and r["task_id"] == fl.GATED][0]
        self.assertEqual([(c["field"], c["result"]) for c in rec["cond_evaluated"]],
                         [("prereq_tasks_in(post_merge_states)", True), ("task.decision_gates.start", True)])

    def test_start_gate_partial_record_stays_blocked(self):
        env = self.env(["D-X", "D-Y"])
        env.start_task(fl.GATED)
        self.record(env, "D-X")
        self.assertEqual(env.state(fl.GATED), "blocked")
        self.record(env, "D-Y")
        self.assertEqual(env.state(fl.GATED), "queued")

    def test_start_gate_empty(self):
        """start=[] (59 of the 63 spec tasks, e.g. T-CT-01) is not held back."""
        env = self.env([])
        env.start_task(fl.GATED)
        self.assertEqual(env.state(fl.GATED), "queued")
        self.assertEqual(self.unmet(env), [])

    def test_start_gate_null(self):
        for start in (None, "missing"):
            env = self.env(None) if start == "missing" else MockEnv(str(RULES), str(TASKS))
            if start is None:
                env.ports.catalog.tasks[fl.GATED]["decision_gates"]["start"] = None
            env.start_task(fl.GATED)
            self.assertEqual(env.state(fl.GATED), "blocked", start)
            self.assertEqual([c["left"] for c in self.unmet(env)[0]["cond"]], [True, None], start)

    def test_prereq_tasks_still_checked_first(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.start_task("T-MOCK-SUCC")
        self.assertEqual(env.state("T-MOCK-SUCC"), "blocked")
        self.assertEqual([r for r in env.journal() if r["kind"] == "diagnostic_record" and r["task_id"] == "T-MOCK-SUCC"], [])

    def test_removing_the_cond_reopens_the_gap(self):
        """The block comes from the rules file: without the cond the direct event moves the task (the finding)."""
        raw = raw_rules()
        row = [t for t in raw["transitions"] if (t["from"], t["event"]) == ("blocked", "prereqs_satisfied")][0]
        del row["cond"]
        env = self.env(["D-X"], rules=raw)
        env.core.register_task(fl.GATED, "blocked")
        env.event("prereqs_satisfied", fl.GATED)
        self.assertEqual(env.state(fl.GATED), "queued")

    def test_spec_tasks_with_a_start_gate_are_held(self):
        """Every task of the spec catalog has a list start gate (none is unevaluable), and the gated ones
        (T-OP-03 D-02, T-OP-07 D-03, T-OP-11 D-03, T-UX-01 D-16) would be held by the cond until their
        decision is recorded. T-OP-04's D-04 is resolved by the owner's existing-token risk acceptance."""
        tasks = json.loads(SPEC_TASKS.read_text(encoding="utf-8"))["tasks"]
        self.assertTrue(all(isinstance(t["decision_gates"]["start"], list) for t in tasks))
        # Preserve the original catalog's gates independently of the new D-03 consumer.
        gated = {t["id"]: t["decision_gates"]["start"] for t in tasks
                 if t["id"] != "T-OP-11" and t["decision_gates"]["start"]}
        self.assertEqual(gated, {"T-OP-03": ["D-02"], "T-OP-07": ["D-03"], "T-UX-01": ["D-16"]})
        gated = {t["id"]: t["decision_gates"]["start"] for t in tasks if t["decision_gates"]["start"]}
        self.assertEqual(gated, {"T-OP-03": ["D-02"], "T-OP-07": ["D-03"],
                                 "T-OP-11": ["D-03"], "T-UX-01": ["D-16"]})
        for tid, start in sorted(gated.items()):
            env = self.env(list(start))
            env.start_task(fl.GATED)
            self.assertEqual(env.state(fl.GATED), "blocked", tid)
            for dec in start:
                self.record(env, dec)
            self.assertEqual(env.state(fl.GATED), "queued", tid)


class PrereqAndMergeGateCond(unittest.TestCase):
    """audit2-spec-check-reads-prose-when: spec_check G6b and G5c read the rows' `when` text, which the core never
    reads. The prerequisite part of blocked -> queued and the merge gate of the rows into merge_wait were applied
    only by the observation layer, so a direct event skipped them. Both are now the rows' cond."""

    MERGE_ROWS = {("review_approved", "audit_not_required"): "subset_of", ("review_approved", "decision_pending"): "not_subset_of",
                  ("audit_pending", "audit_pass"): "subset_of", ("audit_pending", "decision_pending"): "not_subset_of",
                  ("merge_wait", "decision_recorded"): "subset_of"}

    def unmet(self, env, task_id, event):
        return [r for r in env.journal() if r["kind"] == "diagnostic_record" and r["what"] == "cond_not_met"
                and r.get("event") == event and r["task_id"] == task_id]

    def test_prereq_cond_blocks_a_direct_event(self):
        """T-MOCK-SUCC waits for T-MOCK-BASIC; prereqs_satisfied fed straight to the core does not move it."""
        env = MockEnv(str(RULES), str(TASKS))
        env.start_task(fl.BASIC)
        env.core.register_task(fl.SUCC, "blocked")
        out = env.event("prereqs_satisfied", fl.SUCC)
        self.assertFalse(out.get("applied"), out)
        self.assertEqual(env.state(fl.SUCC), "blocked")
        self.assertEqual([(c["field"], c["result"]) for c in self.unmet(env, fl.SUCC, "prereqs_satisfied")[0]["cond"]],
                         [("prereq_tasks_in(post_merge_states)", False), ("task.decision_gates.start", True)])

    def test_prereq_cond_unknown_prereq(self):
        """A prerequisite the store does not hold is not satisfied."""
        env = MockEnv(str(RULES), str(TASKS))
        env.core.register_task(fl.SUCC, "blocked")
        self.assertFalse(env.event("prereqs_satisfied", fl.SUCC).get("applied"))
        self.assertEqual(env.state(fl.SUCC), "blocked")

    def test_prereq_cond_opens_in_post_merge_states(self):
        for state in raw_rules()["post_merge_states"]:
            env = MockEnv(str(RULES), str(TASKS))
            env.core.register_task(fl.BASIC, state)
            env.core.register_task(fl.SUCC, "blocked")
            self.assertTrue(env.event("prereqs_satisfied", fl.SUCC).get("applied"), state)
            self.assertEqual(env.state(fl.SUCC), "queued", state)

    def test_removing_the_prereq_cond_reopens_the_gap(self):
        raw = raw_rules()
        row = [t for t in raw["transitions"] if (t["from"], t["event"]) == ("blocked", "prereqs_satisfied")][0]
        row["cond"] = [c for c in row["cond"] if c["field"] != "prereq_tasks_in(post_merge_states)"]
        env = MockEnv(raw, str(TASKS))
        env.core.register_task(fl.SUCC, "blocked")
        env.event("prereqs_satisfied", fl.SUCC)
        self.assertEqual(env.state(fl.SUCC), "queued")

    def test_merge_rows_carry_the_merge_gate_cond(self):
        rows = {(t["from"], t["event"]): t for t in raw_rules()["transitions"] if t["to"] == "merge_wait"}
        for key, op in self.MERGE_ROWS.items():
            self.assertEqual(rows[key].get("cond"), [{"field": "task.decision_gates.merge", "op": op,
                                                       "value": "task_state.decisions_recorded"}], key)

    def gated(self, state, recorded=(), rules=None):
        env = MockEnv(rules if rules is not None else str(RULES), str(TASKS))
        env.ports.catalog.tasks[fl.BASIC]["decision_gates"]["merge"] = ["D-M"]
        env.core.register_task(fl.BASIC, state, decisions=recorded)
        return env

    def test_merge_gate_blocks_ready_events(self):
        """Unrecorded D-M: the ready events are rejected (the finding's direct route), decision_pending applies."""
        for state, event in (("review_approved", "audit_not_required"), ("audit_pending", "audit_pass")):
            env = self.gated(state)
            self.assertFalse(env.event(event, fl.BASIC).get("applied"), event)
            self.assertEqual(env.state(fl.BASIC), state)
            self.assertEqual([(c["field"], c["left"], c["result"]) for c in self.unmet(env, fl.BASIC, event)[0]["cond"]],
                             [("task.decision_gates.merge", ["D-M"], False)])
            env = self.gated(state)
            self.assertTrue(env.event("decision_pending", fl.BASIC).get("applied"), state)
            self.assertEqual(env.state(fl.BASIC), "merge_wait")

    def test_merge_gate_recorded(self):
        for state, event in (("review_approved", "audit_not_required"), ("audit_pending", "audit_pass")):
            env = self.gated(state, ["D-M"])
            self.assertFalse(env.event("decision_pending", fl.BASIC).get("applied"), state)
            self.assertEqual(env.state(fl.BASIC), state)
            self.assertTrue(env.event(event, fl.BASIC).get("applied"), event)
            self.assertEqual(env.state(fl.BASIC), "merge_wait")

    def test_decision_recorded_needs_the_gate(self):
        env = self.gated("merge_wait")
        self.assertFalse(env.event("decision_recorded", fl.BASIC).get("applied"))
        self.assertEqual(len(self.unmet(env, fl.BASIC, "decision_recorded")), 1)
        env = self.gated("merge_wait", ["D-M"])
        self.assertTrue(env.event("decision_recorded", fl.BASIC).get("applied"))

    def test_removing_the_merge_cond_reopens_the_gap(self):
        raw = raw_rules()
        for t in raw["transitions"]:
            if (t["from"], t["event"]) == ("review_approved", "audit_not_required"):
                del t["cond"]
        env = self.gated("review_approved", rules=raw)
        self.assertTrue(env.event("audit_not_required", fl.BASIC).get("applied"))
        self.assertEqual(env.state(fl.BASIC), "merge_wait")


class TerminalStatesIgnoreUnmapped(unittest.TestCase):
    """audit2-daemon-wildcard-from-terminal: the * -> returned unmapped_condition rows applied to done and cancelled
    too, so a re-delivered pr_merged_observed sent a done task back to returned (R-03), out of post_merge_states, and
    the tasks that depend on it stayed blocked. In a terminal state an unmapped event is now only recorded."""

    NOOP = "event_after_terminal_state"
    TERMINAL = {"done", "cancelled"}

    def done_task(self, task_id, rules=None):
        """BASIC: the 10th implementation PR closes the batch and the batch audit passes (audit_queued -> done).
        DOCS: a docs-only PR goes merged -> done directly."""
        env = MockEnv(rules if rules is not None else str(RULES), str(TASKS))
        if task_id == fl.BASIC:
            fl._land_series(env, 9)
            fl.approve_to_wait(env, fl.BASIC)
            fl.land(env, fl.BASIC, merge_commit="f" * 40)
            env.observe(None, "batch_audit_result", batch_id="B1", verdict="pass")
        else:
            fl.approve_to_wait(env, fl.DOCS, touched=["docs/mock/guide.md"])
            fl.land(env, fl.DOCS)
        self.assertEqual(env.state(task_id), "done")
        return env

    def redeliveries(self, env, t):
        pr = fl.pr_of(env, t)
        merged = dict(head_sha_at_merge=pr["head_sha"], base_sha_at_merge=pr["base_sha"], integration_check="mock://ci/base")
        return [("landing observed again without a merge commit", lambda: env.observe(t, "landing", **merged)),
                ("landing observed again with another merge commit",
                 lambda: env.observe(t, "landing", merge_commit_sha="9" * 40, **merged)),
                ("pr_merged_observed fed to the core", lambda: env.event("pr_merged_observed", t)),
                ("ci failure on the merged head", lambda: env.observe(t, "ci", conclusion="failure", sha=pr["head_sha"])),
                ("an observation kind no row maps", lambda: env.observe(t, "no_such_observation"))]

    def test_wildcard_rows_exclude_the_states_without_rows_of_their_own(self):
        raw = raw_rules()
        terminal = {s for s in raw["states"] if not _rows(raw, frm=s)}
        self.assertEqual(terminal, self.TERMINAL)
        rows = _rows(raw, frm="*", event="unmapped_condition")
        self.assertEqual(len(rows), 2)
        for row in rows:
            excl = [c for c in row["cond"] if c["field"] == "task_state.state"]
            self.assertEqual([(c["op"], set(c["value"])) for c in excl], [("not_in", terminal)])
        self.assertCountEqual([r["noop_event"] for r in raw["noop_rules"] if r["event"] == "unmapped_condition"],
                              [self.NOOP, "unmapped_after_owner_stop"])
        rule, = [r for r in raw["noop_rules"] if r["noop_event"] == self.NOOP]
        self.assertEqual(rule["event"], "unmapped_condition")
        self.assertEqual([(c["field"], c["op"], set(c["value"])) for c in rule["when"]],
                         [("task_state.state", "in", terminal)])
        self.assertIn(rule["noop_event"], raw["noop_events"])
        self.assertEqual(rule["noop_event"], self.NOOP)
        cr, = raw["concurrency"]["lease_end"]["conditional_rows"]
        active, = [r for r in rows if "end_lease" in _effect_ids(r)]
        other, = [r for r in rows if "end_lease" not in _effect_ids(r)]
        self.assertEqual((cr["end_lease_when"], cr["complement_row_cond"]), (active["cond"], other["cond"]))

    def test_done_stays_done_and_dependents_start(self):
        for task_id in (fl.BASIC, fl.DOCS):
            env = self.done_task(task_id)
            for label, deliver in self.redeliveries(env, task_id):
                with self.subTest(task=task_id, delivery=label):
                    m = sc.mark(env)
                    deliver()
                    js = env.journal()[m:]
                    self.assertEqual((env.state(task_id), sc.tr(js), sc.rets(js), sc.se(js, "record_r_code", "end_lease")),
                                     ("done", [], [], []))
                    self.assertIn((self.NOOP, None), sc.noops(js))
            if task_id == fl.BASIC:
                # SUCC's prerequisite is BASIC: it is still a post_merge_states task, so SUCC starts and is leased
                env.start_task(fl.SUCC)
                self.assertEqual(env.state(fl.SUCC), "queued")
                env.grant(fl.SUCC)
                self.assertEqual(env.state(fl.SUCC), "leased")

    def test_cancelled_stays_cancelled(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.start_task(sc.BASIC)
        env.grant(sc.BASIC)
        env.event("owner_cancelled", sc.BASIC)
        self.assertEqual((env.state(sc.BASIC), env.lease(sc.BASIC)["status"]), ("cancelled", "revoked"))
        for label, deliver in (("owner_stop", lambda: env.event("owner_stop", sc.BASIC, stop_ref="S")),
                               ("lease_granted", lambda: env.grant(sc.BASIC)),
                               ("pr_merged_observed", lambda: env.event("pr_merged_observed", sc.BASIC))):
            with self.subTest(event=label):
                m = sc.mark(env)
                deliver()
                js = env.journal()[m:]
                self.assertEqual((env.state(sc.BASIC), sc.tr(js), sc.rets(js), sc.noops(js)),
                                 ("cancelled", [], [], [(self.NOOP, None)]))
        self.assertEqual(env.task(sc.BASIC)["lease_generation"], 1)

    def test_non_terminal_states_are_still_returned(self):
        env = MockEnv(str(RULES), str(TASKS))
        fl.approve_to_wait(env, fl.BASIC)
        fl.land(env, fl.BASIC, merge_commit="f" * 40)
        self.assertEqual(env.state(fl.BASIC), "audit_queued")
        m = sc.mark(env)
        env.event("pr_merged_observed", fl.BASIC)
        js = env.journal()[m:]
        self.assertEqual((sc.tr(js), sc.rets(js), sc.noops(js)), ([("audit_queued", "returned", "unmapped_condition")], ["R-03"], []))

    def test_removing_the_exclusion_reopens_the_finding(self):
        """Without the state predicate and the noop rule the redelivery sends done to returned and SUCC stays blocked."""
        raw = raw_rules()
        for row in _rows(raw, frm="*", event="unmapped_condition"):
            row["cond"] = [c for c in row["cond"] if c["field"] != "task_state.state"]
        raw["noop_rules"] = [r for r in raw["noop_rules"] if r["event"] != "unmapped_condition"]
        env = self.done_task(fl.BASIC, rules=raw)
        m = sc.mark(env)
        env.event("pr_merged_observed", fl.BASIC)
        js = env.journal()[m:]
        self.assertEqual((env.state(fl.BASIC), sc.tr(js), sc.rets(js)), ("returned", [("done", "returned", "unmapped_condition")], ["R-03"]))
        env.start_task(fl.SUCC)
        self.assertEqual(env.state(fl.SUCC), "blocked")


class DocsOnlyLandingCond(unittest.TestCase):
    """audit2-daemon-docs-pr-never-done (docs-pr-complete): merged -> audit_queued and merged -> done share
    (merged, impl_counter_incremented) and had no cond, so the first row always won and only a destination named by
    the caller (`to`) reached done. The rows now carry cond event.docs_only and nobody names the destination.
    audit6-daemon-scope-from-real-diff: event.docs_only is computed from the real git diff only, never from a label."""

    def merged(self, task_id, touched=None):
        """The task in merged without the observation layer counting it (pr_merged_observed fed to the core)."""
        env = MockEnv(str(RULES), str(TASKS))
        fl.approve_to_wait(env, task_id, touched=touched)
        env.event("pr_merged_observed", task_id)
        self.assertEqual(env.state(task_id), "merged")
        return env

    def landed(self, task_id, touched=None, labels=()):
        env = MockEnv(str(RULES), str(TASKS))
        fl.open_pr(env, task_id, touched)
        with env.ports.store.transaction() as d:
            d["pr"][task_id]["labels"].extend(labels)
        env.observe(task_id, "ci", conclusion="success", sha=fl.H1)
        fl.review(env, task_id)
        m = sc.mark(env)
        fl.land(env, task_id)
        return env, env.journal()[m:]

    def test_rows_sharing_from_and_event_are_told_apart_by_cond(self):
        raw = raw_rules()
        groups = {}
        for row in raw["transitions"]:
            groups.setdefault((row["from"], row["event"]), []).append(row)
        for key, rows in groups.items():
            if len(rows) > 1:
                with self.subTest(row=key):
                    self.assertEqual([r["to"] for r in rows if not r.get("cond")], [])
        impl = _transition(raw, "merged", "impl_counter_incremented", "audit_queued")
        docs = _transition(raw, "merged", "impl_counter_incremented", "done")
        self.assertEqual(docs.get("cond"), [{"field": "event.docs_only", "op": "==", "value": True}])
        self.assertEqual(impl.get("cond"), [{"field": "event.docs_only", "op": "!=", "value": True}])
        self.assertTrue(_exclusive(impl, docs))
        self.assertEqual(raw["core_contract"]["events_in"]["payloads"]["impl_counter_incremented"], ["docs_only"])

    def test_the_core_picks_the_row_from_the_event(self):
        for payload, want in (({"docs_only": True}, "done"), ({"docs_only": False}, "audit_queued"), ({}, "audit_queued")):
            with self.subTest(payload=payload):
                env = self.merged(fl.DOCS, touched=["docs/mock/guide.md"])
                m = sc.mark(env)
                env.event("impl_counter_incremented", fl.DOCS, **payload)
                self.assertEqual(sc.tr(env.journal()[m:]), [("merged", want, "impl_counter_incremented")])

    def test_no_caller_names_the_destination(self):
        import inspect
        from daemon.core import transition_engine
        self.assertNotIn("to", inspect.signature(transition_engine.apply_event).parameters)
        env = self.merged(fl.BASIC)
        m = sc.mark(env)
        env.core.handle_event({"event": "impl_counter_incremented", "task_id": fl.BASIC, "to": "done",
                               "payload": {"docs_only": False}})
        self.assertEqual(sc.tr(env.journal()[m:]), [("merged", "audit_queued", "impl_counter_incremented")])

    def test_docs_pr_completes_without_count(self):
        # audit6-daemon-scope-from-real-diff: only the real diff decides; a docs-only label no longer completes a PR
        env, js = self.landed(fl.DOCS, ["docs/mock/guide.md"])
        self.assertEqual(sc.tr(js), [("merge_wait", "merged", "pr_merged_observed"),
                                     ("merged", "done", "impl_counter_incremented")])
        self.assertEqual((fl.counter(env)["merged_impl_counter"], fl.counter(env)["batches"]), (0, []))
        self.assertEqual(sc.se(js, "increment_counter"), [])

    def test_docs_only_label_does_not_decide_the_landing(self):
        """audit6-daemon-scope-from-real-diff: the label used to send a code PR to done; the real diff decides now."""
        env, js = self.landed(fl.BASIC, None, ("docs-only",))
        self.assertEqual(sc.tr(js)[-1], ("merged", "audit_queued", "impl_counter_incremented"))
        self.assertEqual(fl.counter(env)["merged_impl_counter"], 1)
        # and the label is not needed either: a real docs diff completes without it
        env, js = self.landed(fl.DOCS, ["docs/mock/guide.md"], ())
        self.assertEqual(sc.tr(js)[-1], ("merged", "done", "impl_counter_incremented"))
        self.assertEqual(fl.counter(env)["merged_impl_counter"], 0)

    def test_implementation_pr_is_counted(self):
        env, js = self.landed(fl.BASIC)
        self.assertEqual(sc.tr(js)[-1], ("merged", "audit_queued", "impl_counter_incremented"))
        self.assertEqual(fl.counter(env)["merged_impl_counter"], 1)
        self.assertEqual(fl.counter(env)["batches"][0]["tasks"], [fl.BASIC])
        self.assertEqual(len(sc.se(js, "increment_counter")), 1)

    def test_removing_the_cond_reopens_the_finding(self):
        """Without the cond the first row wins: the docs-only PR goes to audit_queued and is counted."""
        raw = raw_rules()
        for row in _rows(raw, frm="merged", event="impl_counter_incremented"):
            row.pop("cond", None)
        env = MockEnv(raw, str(TASKS))
        fl.approve_to_wait(env, fl.DOCS, touched=["docs/mock/guide.md"])
        m = sc.mark(env)
        fl.land(env, fl.DOCS)
        js = env.journal()[m:]
        self.assertEqual((env.state(fl.DOCS), sc.tr(js)[-1], fl.counter(env)["merged_impl_counter"]),
                         ("audit_queued", ("merged", "audit_queued", "impl_counter_incremented"), 1))


class ScopeFromRealDiff(unittest.TestCase):
    """audit6-daemon-scope-from-real-diff: observation.py took the PR scope from the builder's own touched_paths
    and the docs-only label. The scope is now the Git adapter's real diff (merge-base..head): the claim is only
    compared against it for the journal, an unavailable diff fails closed to immediate audit, and tools/daemon/**
    and the rules file are immediate audit paths, so a PR editing the daemon or its rules cannot pass as docs-only
    even though the rules file lives under docs/**."""

    RULES_PATH = "docs/blueprint/proposals/설계검토_결과/daemon_rules.json"
    NEW_PATHS = ("tools/daemon/**", "daemon_rules.json", RULES_PATH)

    def clone_task(self, env, task_id, allowed):
        task = copy.deepcopy(env.ports.catalog.task(fl.DOCS))
        task["task_id"], task["allowed_paths"], task["conflict_paths"] = task_id, allowed, allowed
        env.ports.catalog.add(task)
        return task_id

    def open_with_truth(self, env, task_id, truth, claimed, head=fl.H1):
        """The commit's real content (truth) exists before the builder reports; the report claims `claimed`."""
        env.bring_to_building(task_id)
        instr = env.instr(task_id)
        env.ports.git.set_diff(task_id, instr["base_sha"], head, truth)
        return env.builder_for(task_id).send_result(instr, "pr_opened", pr_number=7, head_sha=head,
                                                    touched_paths=claimed)

    def diagnostics(self, env, what, task_id):
        return [r for r in env.journal() if r["kind"] == "diagnostic_record" and r["what"] == what
                and r["task_id"] == task_id]

    def test_scope_is_the_adapters_diff_not_the_envelope(self):
        env = MockEnv(str(RULES), str(TASKS))
        truth, claim = ["tools/mock/basic/real.py"], ["tools/mock/basic/claimed.py"]
        out = self.open_with_truth(env, fl.BASIC, truth, claim)
        self.assertTrue(out["accepted"])
        pr = fl.pr_of(env, fl.BASIC)
        self.assertEqual((pr["changed_paths"], pr["diff_unavailable"]), (truth, False))
        differ = self.diagnostics(env, "pr_claimed_paths_differ", fl.BASIC)
        self.assertEqual([(r["claimed_paths"], r["diff_paths"]) for r in differ], [(claim, truth)])
        # an honest claim leaves no diagnostic
        env = MockEnv(str(RULES), str(TASKS))
        self.open_with_truth(env, fl.BASIC, truth, truth)
        self.assertEqual(self.diagnostics(env, "pr_claimed_paths_differ", fl.BASIC), [])

    def test_lying_builder_cannot_hide_a_daemon_change(self):
        env = MockEnv(str(RULES), str(TASKS))
        truth = ["docs/mock/guide.md", "tools/daemon/core/observation.py"]
        self.open_with_truth(env, fl.DOCS, truth, ["docs/mock/guide.md"])
        env.observe(fl.DOCS, "ci", conclusion="success", sha=fl.H1)
        m = sc.mark(env)
        fl.review(env, fl.DOCS)
        self.assertEqual((env.state(fl.DOCS), sc.tr(env.journal()[m:])[-1]),
                         ("audit_pending", ("review_approved", "audit_pending", "audit_required")))
        env.observe(fl.DOCS, "audit_result", verdict="pass", sha=fl.H1)
        m = sc.mark(env)
        fl.land(env, fl.DOCS)
        self.assertEqual((sc.tr(env.journal()[m:])[-1], fl.counter(env)["merged_impl_counter"]),
                         (("merged", "audit_queued", "impl_counter_incremented"), 1))

    def test_rules_file_pr_is_immediate_audit_and_counted(self):
        for task_id, allowed, path in (("T-MOCK-RULES", ["docs/**"], self.RULES_PATH),
                                       ("T-MOCK-RULES-ROOT", ["daemon_rules.json"], "daemon_rules.json")):
            with self.subTest(path=path):
                env = MockEnv(str(RULES), str(TASKS))
                self.clone_task(env, task_id, allowed)
                fl.open_pr(env, task_id, touched=[path])
                env.observe(task_id, "ci", conclusion="success", sha=fl.H1)
                m = sc.mark(env)
                fl.review(env, task_id)
                self.assertEqual((env.state(task_id), sc.tr(env.journal()[m:])[-1]),
                                 ("audit_pending", ("review_approved", "audit_pending", "audit_required")))
                env.observe(task_id, "audit_result", verdict="pass", sha=fl.H1)
                self.assertEqual(fl.pr_of(env, task_id)["merge_wait_reason"], "ready")
                m = sc.mark(env)
                fl.land(env, task_id)
                self.assertEqual((sc.tr(env.journal()[m:])[-1], fl.counter(env)["merged_impl_counter"]),
                                 (("merged", "audit_queued", "impl_counter_incremented"), 1))

    def test_diff_unavailable_fails_closed(self):
        for label, poison in (("no diff at all", "pop"), ("malformed answer", "docs/mock/x.md"),
                              ("unsafe path", ["../escape.py"]), ("empty diff", [])):
            with self.subTest(case=label):
                env = MockEnv(str(RULES), str(TASKS))
                env.bring_to_building(fl.BASIC)
                instr = env.instr(fl.BASIC)
                envelope = env.builder_for(fl.BASIC).result_envelope(instr, "pr_opened", pr_number=7,
                                                                     head_sha=fl.H1, touched_paths=["tools/mock/basic/x.py"])
                key = (fl.BASIC, instr["base_sha"], fl.H1)
                if poison == "pop":
                    env.ports.git.pr_diffs.pop(key)
                else:
                    env.ports.git.pr_diffs[key] = poison
                out = env.submit(fl.BASIC, "result", envelope)
                self.assertTrue(out["accepted"])
                pr = fl.pr_of(env, fl.BASIC)
                if label == "empty diff":
                    self.assertEqual((pr["changed_paths"], pr["diff_unavailable"]), ([], False))
                else:
                    self.assertEqual((pr["changed_paths"], pr["diff_unavailable"]), ([], True))
                    self.assertEqual(len(self.diagnostics(env, "pr_diff_unavailable", fl.BASIC)), 1)
                env.observe(fl.BASIC, "ci", conclusion="success", sha=fl.H1)
                m = sc.mark(env)
                fl.review(env, fl.BASIC)
                if label == "empty diff":
                    # an empty diff is not docs-only either, but it is not an unknown scope: no forced audit
                    self.assertEqual(env.state(fl.BASIC), "merge_wait")
                else:
                    self.assertEqual((env.state(fl.BASIC), sc.tr(env.journal()[m:])[-1]),
                                     ("audit_pending", ("review_approved", "audit_pending", "audit_required")))
                env.observe(fl.BASIC, "audit_result", verdict="pass", sha=fl.H1)
                m = sc.mark(env)
                fl.land(env, fl.BASIC)
                self.assertEqual((sc.tr(env.journal()[m:])[-1], fl.counter(env)["merged_impl_counter"]),
                                 (("merged", "audit_queued", "impl_counter_incremented"), 1))

    def test_head_change_refreshes_the_scope(self):
        # a code PR whose new head only changes docs completes without a count ...
        env = MockEnv(str(RULES), str(TASKS))
        fl.approve_to_wait(env, fl.BASIC)
        pr = fl.pr_of(env, fl.BASIC)
        env.ports.git.set_diff(fl.BASIC, pr["base_sha"], fl.H2, ["docs/mock/late.md"])
        env.observe(fl.BASIC, "head_sha", sha=fl.H2)
        self.assertEqual(fl.pr_of(env, fl.BASIC)["changed_paths"], ["docs/mock/late.md"])
        env.observe(fl.BASIC, "ci", conclusion="success", sha=fl.H2)
        fl.review(env, fl.BASIC)
        self.assertEqual((env.state(fl.BASIC), fl.pr_of(env, fl.BASIC)["merge_wait_reason"]), ("merge_wait", "ready"))
        fl.land(env, fl.BASIC)
        self.assertEqual((env.state(fl.BASIC), fl.counter(env)["merged_impl_counter"]), ("done", 0))
        # ... and a docs PR whose new head changes the daemon requires immediate audit
        env = MockEnv(str(RULES), str(TASKS))
        fl.approve_to_wait(env, fl.DOCS, touched=["docs/mock/guide.md"])
        pr = fl.pr_of(env, fl.DOCS)
        env.ports.git.set_diff(fl.DOCS, pr["base_sha"], fl.H2, ["tools/daemon/core/observation.py"])
        env.observe(fl.DOCS, "head_sha", sha=fl.H2)
        self.assertEqual(fl.pr_of(env, fl.DOCS)["changed_paths"], ["tools/daemon/core/observation.py"])
        env.observe(fl.DOCS, "ci", conclusion="success", sha=fl.H2)
        m = sc.mark(env)
        fl.review(env, fl.DOCS)
        self.assertEqual((env.state(fl.DOCS), sc.tr(env.journal()[m:])[-1]),
                         ("audit_pending", ("review_approved", "audit_pending", "audit_required")))

    def test_removing_the_new_paths_reopens_the_finding(self):
        """Without the new immediate_audit_paths entries the rules PR is docs-only again: no audit, no count."""
        raw = raw_rules()
        raw["audit_triggers"]["immediate_audit_paths"] = [p for p in raw["audit_triggers"]["immediate_audit_paths"]
                                                          if p not in self.NEW_PATHS]
        env = MockEnv(raw, str(TASKS))
        self.clone_task(env, "T-MOCK-RULES", ["docs/**"])
        fl.open_pr(env, "T-MOCK-RULES", touched=[self.RULES_PATH])
        env.observe("T-MOCK-RULES", "ci", conclusion="success", sha=fl.H1)
        fl.review(env, "T-MOCK-RULES")
        self.assertEqual((env.state("T-MOCK-RULES"), fl.pr_of(env, "T-MOCK-RULES")["merge_wait_reason"]),
                         ("merge_wait", "ready"))
        m = sc.mark(env)
        fl.land(env, "T-MOCK-RULES")
        self.assertEqual((sc.tr(env.journal()[m:])[-1], fl.counter(env)["merged_impl_counter"]),
                         (("merged", "done", "impl_counter_incremented"), 0))


def _fields(node):
    """Every field path a cond names, on either side of a predicate."""
    if isinstance(node, dict):
        out = [node["field"]] if isinstance(node.get("field"), str) else []
        if isinstance(node.get("value"), str):
            out.append(node["value"])
        return out + [f for v in node.values() if isinstance(v, (dict, list)) for f in _fields(v)]
    if isinstance(node, list):
        return [f for x in node for f in _fields(x)]
    return []


class HandleEventFencing(unittest.TestCase):
    """audit2-daemon-handle-event-fencing: handle_event applied the transition table to any event name, so an
    envelope-born event (result_pr_opened) sent without its envelope moved building -> pr_open with no lease, token
    or duplicate check. Only core_contract.operations.handle_event.without_envelope may now arrive bare."""

    ENVELOPE_ROOTS = ("envelope.", "signal.", "report.", "request.")
    CORE_EMITTED = {"envelope_invalid", "unmapped_condition", "state_corrupted"}

    def entry(self, raw=None):
        return (raw or raw_rules())["core_contract"]["operations"]["handle_event"]

    def envelope_born(self, raw):
        """The events accept_envelope produces (result_<status>, and the signal/heartbeat message types), and every
        event whose rows compare envelope fields."""
        out = {"result_" + s for s in raw["envelopes"]["result"]["status_values"]} | {"switch_signal", "first_heartbeat",
                                                                                       "heartbeat", "result_out_of_scope"}
        for row in raw["transitions"]:
            if any(f.startswith(self.ENVELOPE_ROOTS) for f in _fields(row.get("cond"))):
                out.add(row["event"])
        return out

    def building(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        self.assertEqual(env.state(sc.BASIC), "building")
        return env

    def assert_rejected(self, env, task_id, name, payload=None):
        before = env.task(task_id)
        m = sc.mark(env)
        env.clock.advance(1)
        out = env.core.handle_event({"event": name, "task_id": task_id, "payload": payload or {}})
        js = env.journal()[m:]
        self.assertEqual((sc.tr(js), sc.noops(js)), ([], [("envelope_rejected_invalid", "R-13")]))
        self.assertEqual((out["applied"], out["noop"], out["return_code"], out["rejected"]),
                         (False, "envelope_rejected_invalid", "R-13", ("envelope_required", name)))
        rec, = [r for r in js if r["kind"] == "noop_record"]
        self.assertEqual((rec["event"], rec["reason"]), (name, "envelope_required"))
        after = env.task(task_id)
        for key in ("task_state", "lease_record", "lease_generation", "outbox", "inbox_seen", "handoff_record"):
            self.assertEqual(after[key], before[key], key)

    def test_the_entry_is_catalog_data(self):
        raw = raw_rules()
        entry = self.entry(raw)
        catalog = set(raw["events"]) | set(raw["noop_events"]) | set(raw["event_catalog"]["operation_events"])
        self.assertEqual(entry["routes"], {"daemon_restart": "restart_recovery", "fence_violation": "accept_envelope",
                                           "push_requested": "fenced_write", "pr_update_requested": "fenced_write"})
        self.assertEqual(entry["on_reject"], {"noop_event": "envelope_rejected_invalid", "return_code": "R-13",
                                              "reason": "envelope_required"})
        bare = set(entry["without_envelope"])
        self.assertEqual(len(bare), len(entry["without_envelope"]))
        self.assertLessEqual(bare, set(raw["events"]))
        self.assertLessEqual(set(entry["routes"]), catalog)
        self.assertEqual(bare & set(entry["routes"]), set())

    def test_envelope_born_and_core_emitted_events_are_not_listed(self):
        raw = raw_rules()
        bare = set(self.entry(raw)["without_envelope"])
        born = self.envelope_born(raw)
        self.assertLessEqual({"result_pr_opened", "result_failed_tests", "switch_signal", "first_heartbeat"}, born)
        self.assertEqual(bare & born, set())
        self.assertEqual(bare & self.CORE_EMITTED, set())
        self.assertEqual(bare & set(raw["noop_events"]), set())

    def test_the_core_s_own_bare_events_are_listed(self):
        """handoff.py feeds its step results through handle_event; each of them must be on the list."""
        src = (ROOT / "tools/daemon/core/handoff.py").read_text(encoding="utf-8")
        sent = set(re.findall(r'"event": "([a-z_]+)"', src)) | set(re.findall(r'return \("([a-z_]+)", ', src))
        sent &= set(raw_rules()["events"])
        self.assertLessEqual({"preserve_commit_ok", "preserve_push_ok", "preserved", "no_builder"}, sent)
        self.assertLessEqual(sent, set(self.entry()["without_envelope"]))

    def test_envelope_born_events_without_an_envelope_are_rejected(self):
        raw = raw_rules()
        routed = {"daemon_restart", "fence_violation", "push_requested", "pr_update_requested"}  # routed, not rejected
        names = sorted((self.envelope_born(raw) & set(raw["events"]) | self.CORE_EMITTED | {"heartbeat", "no_such_event"})
                       - routed)
        self.assertLessEqual({"result_pr_opened", "state_corrupted", "unmapped_condition", "heartbeat"}, set(names))
        for name in names:
            with self.subTest(event=name):
                self.assert_rejected(self.building(), sc.BASIC, name)

    def test_lease_fields_in_the_payload_are_not_an_envelope(self):
        """Even with the current lease's id, generation and token, a bare event does not pass accept_envelope."""
        env = MockEnv(str(RULES), str(TASKS))
        env.start_task(sc.BASIC)
        env.grant(sc.BASIC)
        lease = env.lease(sc.BASIC)
        fence = dict(lease_id=lease["lease_id"], lease_generation=lease["lease_generation"],
                     fencing_token=lease["fencing_token"], envelope_id="E-BARE")
        self.assertEqual(env.state(sc.BASIC), "leased")
        self.assert_rejected(env, sc.BASIC, "first_heartbeat", fence)
        env = self.building()
        lease = env.lease(sc.BASIC)
        fence.update(lease_id=lease["lease_id"], lease_generation=lease["lease_generation"],
                     fencing_token=lease["fencing_token"])
        self.assert_rejected(env, sc.BASIC, "result_pr_opened", dict(fence, status="pr_opened", pr_number=1))

    def test_the_envelope_path_still_applies(self):
        env = self.building()
        b = env.builder_for(sc.BASIC)
        out = env.submit(sc.BASIC, "result", b.result_envelope(env.instr(sc.BASIC), "pr_opened"))
        self.assertEqual((out["accepted"], out["transition"]), (True, ("building", "pr_open", "result_pr_opened")))
        env = self.building()
        m = sc.mark(env)
        env.event("owner_stop", sc.BASIC, stop_ref="S")  # on the list: reaches the table
        self.assertEqual((sc.noops(env.journal()[m:]), env.task(sc.BASIC)["task_state"]["stop_requested_at"] is not None),
                         ([], True))

    def test_result_events_cannot_be_enabled_on_the_bare_entry(self):
        """audit3: configuration must not reopen the result envelope bypass, including via checked routes."""
        from daemon.core.ports import SpecGap
        names = sorted(n for n in raw_rules()["events"] if n.startswith("result_"))
        self.assertIn("result_pr_opened", names)
        for name in names:
            for route in (None, "restart_recovery", "accept_envelope", "fenced_write"):
                with self.subTest(event=name, route=route):
                    raw = raw_rules()
                    entry = self.entry(raw)
                    if route is None:
                        entry["without_envelope"].append(name)
                    else:
                        entry["routes"][name] = route
                    with self.assertRaisesRegex(SpecGap, "result events require submit_envelope"):
                        MockEnv(raw, str(TASKS))

    def test_result_events_without_any_lease_are_rejected(self):
        """The reported building -> pr_open bypass must also be refused when there is no lease at all."""
        for name in sorted(n for n in raw_rules()["events"] if n.startswith("result_")):
            with self.subTest(event=name):
                env = MockEnv(str(RULES), str(TASKS))
                env.core.register_task(sc.BASIC, "building")
                self.assertIsNone(env.lease(sc.BASIC))
                self.assert_rejected(env, sc.BASIC, name)

    def test_complete_result_payload_still_requires_the_envelope_entry(self):
        env = self.building()
        b = env.builder_for(sc.BASIC)
        envelope = b.result_envelope(env.instr(sc.BASIC), "pr_opened")
        self.assert_rejected(env, sc.BASIC, "result_pr_opened", envelope)
        out = env.submit(sc.BASIC, "result", envelope)
        self.assertEqual((out["accepted"], out["transition"]), (True, ("building", "pr_open", "result_pr_opened")))
        before = env.task(sc.BASIC)
        out = env.submit(sc.BASIC, "result", envelope)
        self.assertEqual((out["accepted"], out["noop"], out["transition"]),
                         (False, "envelope_duplicate_delivery", None))
        self.assertEqual(env.task(sc.BASIC), before)

    def test_rules_that_break_the_entry_contract_are_refused(self):
        from daemon.core.ports import SpecGap
        breaks = {"unknown event listed": lambda e: e["without_envelope"].append("no_such_event"),
                  "routed and listed": lambda e: e["without_envelope"].append("push_requested"),
                  "unknown operation": lambda e: e["routes"].update(fence_violation="apply_directly")}
        for label, fn in breaks.items():
            with self.subTest(case=label):
                with self.assertRaises(SpecGap):
                    MockEnv(_mutated(lambda r: fn(self.entry(r))), str(TASKS))


class SendMarkCompareAndSet(unittest.TestCase):
    """audit2-daemon-envelope-sent-after-void: resend_outbox sends outside any transaction and then marked the row
    sent without looking at it again, so a row an expiry, revoke or corruption had voided in between became sent
    (with its void_reason still set). core_contract.operations.resend_outbox.mark_sent is now a compare-and-set on
    checks[pending]."""

    def spec(self, raw=None):
        return (raw or raw_rules())["core_contract"]["operations"]["resend_outbox"]

    def race(self, during, raw=None):
        """Issue a lease for BASIC; `during(env, task_id)` runs after the send and before the marking transaction."""
        env = MockEnv(raw or str(RULES), str(TASKS))
        env.start_task(sc.BASIC)
        env.ports.sender.during_send = lambda task_id: during(env, task_id)
        m = sc.mark(env)
        env.grant(sc.BASIC)
        return env, env.journal()[m:]

    @staticmethod
    def marks(js):
        return [r["outcome"] for r in js if r["kind"] == "result_record" and r["action"] == "send_envelope"]

    @staticmethod
    def conflicts(js):
        return [(r["status"], r["void_reason"], r["trigger"]) for r in js
                if r["kind"] == "diagnostic_record" and r["what"] == "outbox_not_pending_at_mark"]

    @staticmethod
    def expire(env, task_id):
        env.clock.advance(sc.TTL + 1)
        env.core.tick()

    @staticmethod
    def cancel_and_restart(env, task_id):
        """Another daemon instance takes over while the old one is still sending."""
        env.event("owner_cancelled", task_id)
        env.restart()

    @staticmethod
    def corrupt_and_restart(env, task_id):
        env.store.tamper(lambda d: d["tasks"][task_id]["outbox"][0].update(lease_generation=7))
        env.restart()

    def test_mark_sent_is_data(self):
        spec = self.spec()
        self.assertEqual(spec["mark_sent"]["compare_and_set"], "pending")
        cas, = [c for c in spec["checks"] if c["id"] == "pending"]
        self.assertEqual((cas["pred"], cas["fail_key"]), ({"field": "outbox.status", "op": "==", "value": "pending"}, "not_pending"))
        self.assertEqual(spec["mark_sent"]["set"], {"status": "sent", "sent_at": "clock.now"})
        self.assertEqual(spec["mark_sent"]["on_conflict"], {"writes": [], "diagnostic": "outbox_not_pending_at_mark",
                                                            "result": "not_marked"})
        self.assertIn("compare-and-set", spec["on_pass"][1])

    def test_a_row_voided_during_the_send_stays_void(self):
        for label, during, want in (("expired", self.expire, ("queued", "expired", "expired")),
                                    ("revoked", self.cancel_and_restart, ("cancelled", "revoked", "revoked")),
                                    ("corrupt", self.corrupt_and_restart, ("returned", "revoked", "corrupt"))):
            with self.subTest(case=label):
                env, js = self.race(during)
                t = env.task(sc.BASIC)
                row = t["outbox"][0]
                self.assertEqual((t["task_state"]["state"], t["lease_record"]["status"], row["void_reason"]), want)
                self.assertEqual((row["status"], row["sent_at"]), ("void", None))
                self.assertEqual(len(env.ports.sender.sent), 1)
                self.assertEqual(sc.se(js, "send_envelope"), [])
                self.assertEqual(self.marks(js), ["not_marked"])
                self.assertEqual(self.conflicts(js), [("void", want[2], "send")])

    def test_the_envelope_that_went_out_is_refused(self):
        """The void envelope did reach the builder; its lease is over, so nothing it reports moves the task."""
        for label, during, state in (("expired", self.expire, "queued"), ("revoked", self.cancel_and_restart, "cancelled")):
            with self.subTest(case=label):
                env, _ = self.race(during)
                m = sc.mark(env)
                env.run_builders()
                js = env.journal()[m:]
                self.assertEqual((sc.tr(js), sc.noops(js), env.state(sc.BASIC)), ([], [("late_envelope_rejected", "R-11")], state))

    def test_a_second_send_does_not_mark_the_row_again(self):
        """sender_retry sends and marks the row first; the first send's marking then finds it sent and keeps its sent_at."""
        from daemon.core import lease as lease_mod
        marked_at = []

        def retry(env, task_id):
            env.clock.advance(1)
            lease_mod.resend_outbox(env.core, task_id, "sender_retry")
            marked_at.append(env.clock.now())
            env.clock.advance(1)  # the first send's marking runs later
        env, js = self.race(retry)
        row = env.task(sc.BASIC)["outbox"][0]
        self.assertEqual((row["status"], row["sent_at"]), ("sent", marked_at[0]))
        self.assertLess(row["sent_at"], env.clock.now())
        self.assertEqual(len(env.ports.sender.sent), 2)
        self.assertEqual([r["args"]["trigger"] for r in js if r["kind"] == "side_effect_record" and r["id"] == "send_envelope"],
                         ["sender_retry"])
        self.assertEqual(self.marks(js), ["sent", "not_marked"])
        self.assertEqual(self.conflicts(js), [("sent", None, "send")])

    def test_an_undisturbed_send_is_marked(self):
        env, js = self.race(lambda env, task_id: None)
        row = env.task(sc.BASIC)["outbox"][0]
        self.assertEqual((row["status"], row["sent_at"], row["void_reason"]), ("sent", env.clock.now(), None))
        self.assertEqual((len(sc.se(js, "send_envelope")), self.marks(js), self.conflicts(js)), (1, ["sent"], []))

    def test_comparing_a_check_that_still_holds_reopens_the_finding(self):
        """Mutation: compare lease_match instead of pending (the lease id and generation do not change on expiry) and
        the void(expired) row becomes sent again."""
        raw = _mutated(lambda r: self.spec(r)["mark_sent"].update(compare_and_set="lease_match"))
        env, js = self.race(self.expire, raw)
        row = env.task(sc.BASIC)["outbox"][0]
        self.assertEqual((row["status"], row["void_reason"], self.marks(js)), ("sent", "expired", ["sent"]))

    def test_rules_that_break_the_mark_contract_are_refused(self):
        from daemon.core.ports import SpecGap
        breaks = {"unknown check": lambda m: m.update(compare_and_set="no_such_check"),
                  "no status write": lambda m: m["set"].pop("status"),
                  "conflict writes": lambda m: m["on_conflict"].update(writes=["status"]),
                  "no diagnostic": lambda m: m["on_conflict"].pop("diagnostic"),
                  "missing": lambda m: m.clear()}
        for label, fn in breaks.items():
            with self.subTest(case=label):
                with self.assertRaises(SpecGap):
                    MockEnv(_mutated(lambda r: fn(self.spec(r)["mark_sent"])), str(TASKS))


class FailedTestsGuardFallback(unittest.TestCase):
    """Audit 3: a completed failure report must leave building even without redelivery."""

    def ready(self, failures=0, raw=None):
        env = MockEnv(raw or str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        env.store.tamper(lambda d: d["tasks"][sc.BASIC]["task_state"].update(consecutive_failed_tests=failures))
        res = env.builder_for(sc.BASIC).result_envelope(env.instr(sc.BASIC), "failed_tests", calls=3)
        return env, res

    def test_every_waiting_guard_returns_immediately_before_retry_limit(self):
        for failures in (0, 1):
            for kind in GuardWaitRollsBack.WAITS:
                with self.subTest(failures=failures, guard=kind):
                    env, res = self.ready(failures)
                    sc.inject(env, kind, sc.BASIC)
                    before, now = env.task(sc.BASIC), env.clock.now()
                    m = sc.mark(env)
                    out = env.submit(sc.BASIC, "result", copy.deepcopy(res))
                    task, js = env.task(sc.BASIC), env.journal()[m:]
                    self.assertTrue(out["accepted"])
                    self.assertEqual(task["task_state"]["return_code"], "R-03")
                    self.assertEqual(sc.tr(js), [("building", "returned", "unmapped_condition")])
                    self.assertEqual(sc.rets(js), ["R-03"])
                    self.assertEqual((task["task_state"]["state"], task["lease_record"]["status"],
                                      task["task_state"]["consecutive_failed_tests"], task["lease_generation"]),
                                     ("returned", "revoked", failures + 1, 1))
                    self.assertEqual(len(task["inbox_seen"]), len(before["inbox_seen"]) + 1)
                    self.assertEqual((sc.issue_count(env), len(sc.sent_ids(env)), env.clock.now()), (1, 1, now))
                    self.assertEqual(sc.usage_rows(env, sc.BASIC)[0]["calls"], 3)
                    for effect in ("terminate_process", "revoke_token", "revoke_write_credential", "revoke_preserve_credential"):
                        self.assertIn(effect, sc.se(js))
                    self.assertFalse(any(r["status"] == "pending" for r in task["outbox"]))
                    self.assertNotIn("guard_wait_rolled_back", [r.get("what") for r in js])
                    sc.release(env, kind, sc.BASIC)
                    env.new_core()
                    m = sc.mark(env)
                    again = env.submit(sc.BASIC, "result", copy.deepcopy(res))
                    self.assertEqual((again["noop"], again["return_code"]), ("envelope_duplicate_delivery", None))
                    self.assertEqual(sc.tr(env.journal()[m:]), [])
                    self.assertEqual(env.task(sc.BASIC)["task_state"]["consecutive_failed_tests"], failures + 1)
                    self.assertEqual(env.state(sc.BASIC), "returned")

    def test_third_failure_keeps_R06_even_if_guards_fail(self):
        for kind in (*GuardWaitRollsBack.WAITS, "envelope"):
            with self.subTest(guard=kind):
                env, res = self.ready(2)
                sc.inject(env, kind, sc.BASIC)
                m = sc.mark(env)
                env.submit(sc.BASIC, "result", res)
                self.assertEqual(sc.tr(env.journal()[m:]), [("building", "returned", "result_failed_tests")])
                self.assertEqual(sc.rets(env.journal()[m:]), ["R-06"])
                self.assertEqual(env.task(sc.BASIC)["task_state"]["consecutive_failed_tests"], 3)
                self.assertEqual(sc.issue_count(env), 1)

    def test_guard_specific_invalid_instruction_keeps_R13_priority(self):
        env, res = self.ready()
        sc.inject(env, "envelope", sc.BASIC)
        m = sc.mark(env)
        env.submit(sc.BASIC, "result", res)
        self.assertEqual(sc.tr(env.journal()[m:]), [("building", "returned", "envelope_invalid")])
        self.assertEqual(sc.rets(env.journal()[m:]), ["R-13"])

    def test_passing_guards_reissue_once(self):
        for failures in (0, 1):
            with self.subTest(failures=failures):
                env, res = self.ready(failures)
                m = sc.mark(env)
                out = env.submit(sc.BASIC, "result", res)
                self.assertEqual(out["transition"], ("building", "building", "result_failed_tests"))
                self.assertEqual((env.task(sc.BASIC)["lease_generation"], sc.issue_count(env),
                                  env.task(sc.BASIC)["task_state"]["consecutive_failed_tests"]), (2, 2, failures + 1))
                self.assertEqual(sc.rets(env.journal()[m:]), [])

    def test_guard_field_also_uses_the_row_fallback(self):
        raw = raw_rules()
        row = _transition(raw, "building", "result_failed_tests", "building")
        row["cond"] = [p for p in row["cond"] if p["field"] != "lease_guards"]
        env, res = self.ready(raw=raw)
        sc.inject(env, "conflict", sc.BASIC)
        m = sc.mark(env)
        env.submit(sc.BASIC, "result", res)
        self.assertEqual(sc.tr(env.journal()[m:]), [("building", "returned", "unmapped_condition")])
        self.assertEqual(sc.rets(env.journal()[m:]), ["R-03"])

    def test_fallback_comes_from_rule_data(self):
        raw = raw_rules()
        row = _transition(raw, "building", "result_failed_tests", "building")
        self.assertEqual(row["on_cond_fail"], {"emit": "unmapped_condition", "args": {
            "original_event": "result_failed_tests", "reason": "retry_lease_guard_failed"}})
        row.pop("on_cond_fail")
        env, res = self.ready(raw=raw)
        sc.inject(env, "conflict", sc.BASIC)
        out = env.submit(sc.BASIC, "result", res)
        self.assertEqual((out["reason"], env.state(sc.BASIC)), ("guard_wait", "building"))


class GuardWaitRollsBack(unittest.TestCase):
    """audit2-daemon-guard-fail-partial-commit: when a lease guard failed on the retry row (building -> building,
    result_failed_tests), the transaction still committed the before_cond counter, the inbox_seen mark and an empty
    usage slot of the next generation; a redelivery was a duplicate and the task sat in building until the lease timed
    out. core_contract.operations.issue_lease.on_guard_wait now discards the whole transaction."""
    # Exercise the generic wait contract on a rule without the Audit 3 explicit fallback.
    def waiting_rules(self, raw=None):
        raw = copy.deepcopy(raw or raw_rules())
        _transition(raw, "building", "result_failed_tests", "building").pop("on_cond_fail", None)
        return raw

    WAITS = ("conflict", "writer", "parallel", "lock", "slot", "builder")

    def spec(self, raw=None):
        return (raw or raw_rules())["core_contract"]["operations"]["issue_lease"]["on_guard_wait"]

    def rejected(self, kind, raw=None, **usage):
        """BASIC is building; `kind` makes a guard wait; the builder reports failed_tests."""
        env = MockEnv(self.waiting_rules(raw), str(TASKS))
        env.bring_to_building(sc.BASIC)
        res = env.builder_for(sc.BASIC).result_envelope(env.instr(sc.BASIC), "failed_tests", **usage)
        sc.inject(env, kind, sc.BASIC)
        before = sc.event_writes(env.snap())
        m = sc.mark(env)
        out = env.submit(sc.BASIC, "result", copy.deepcopy(res))
        return env, res, before, out, env.journal()[m:]

    def test_on_guard_wait_is_data(self):
        self.assertEqual({k: v for k, v in self.spec().items() if not k.startswith("_")},
                         {"transaction": "rollback", "keep_diagnostics": ["guard_failed", "cond_not_met"],
                          "diagnostic": "guard_wait_rolled_back", "result": "guard_wait"})

    def test_a_waiting_guard_keeps_nothing_of_the_result(self):
        for kind in self.WAITS:
            with self.subTest(kind=kind):
                env, res, before, out, js = self.rejected(kind, calls=3, wall_s=4, cost_units=5)
                self.assertEqual(sc.event_writes(env.snap()), before)
                t = env.task(sc.BASIC)
                self.assertEqual((t["task_state"]["consecutive_failed_tests"], len(t["inbox_seen"]), t["lease_generation"],
                                  t["lease_record"]["status"], t["task_state"]["state"]), (0, 1, 1, "active", "building"))
                self.assertEqual([(u["lease_generation"], u["calls"]) for u in sc.usage_rows(env, sc.BASIC)], [(1, None)])
                self.assertEqual((out["accepted"], out["applied"], out["transition"], out["reason"]),
                                 (False, False, None, "guard_wait"))
                self.assertEqual({r["kind"] for r in js}, {"diagnostic_record"})
                self.assertEqual([r["what"] for r in js], ["cond_not_met", "guard_wait_rolled_back"])
                want = sorted(sc.FAILS_WITH.get(kind, [sc.GUARD_FOR[kind]]))
                self.assertEqual(sc.failed_guard_ids(js), want)
                last = js[-1]
                self.assertEqual((last["event"], sorted(last["failed"]), last["envelope_id"]),
                                 ("result_failed_tests", want, res["envelope_id"]))

    def test_the_same_envelope_is_taken_once_the_guard_passes(self):
        env, res, _, _, _ = self.rejected("conflict", calls=3, wall_s=4, cost_units=5)
        sc.release(env, "conflict", sc.BASIC)
        m = sc.mark(env)
        out = env.submit(sc.BASIC, "result", copy.deepcopy(res))
        t = env.task(sc.BASIC)
        self.assertEqual((out["accepted"], out["transition"]), (True, ("building", "building", "result_failed_tests")))
        self.assertEqual((t["task_state"]["consecutive_failed_tests"], t["lease_generation"], len(sc.sent_ids(env))), (1, 2, 2))
        self.assertEqual([(u["lease_generation"], u["calls"]) for u in sc.usage_rows(env, sc.BASIC)], [(1, 3), (2, None)])
        self.assertEqual([r["args"]["reason"] for r in env.journal()[m:] if r["kind"] == "side_effect_record" and r["id"] == "issue_lease"],
                         ["retry_failed_tests"])
        again = env.submit(sc.BASIC, "result", copy.deepcopy(res))  # generation 2 now: late before duplicate (G40)
        self.assertEqual((again["noop"], again["return_code"]), ("late_envelope_rejected", "R-11"))

    def test_a_failed_usage_write_is_not_queued_for_a_result_not_taken(self):
        env = MockEnv(self.waiting_rules(), str(TASKS))
        env.bring_to_building(sc.BASIC)
        res = env.builder_for(sc.BASIC).result_envelope(env.instr(sc.BASIC), "failed_tests", calls=3)
        sc.inject(env, "conflict", sc.BASIC)
        env.ports.faults.arm_fail("usage:record_result")
        env.submit(sc.BASIC, "result", copy.deepcopy(res))
        self.assertEqual(env.snap().get("usage_retry", []), [])
        self.assertNotIn("usage_record_failed_warning", [r["what"] for r in env.journal() if r["kind"] == "diagnostic_record"])

    def test_a_queued_lease_request_leaves_no_slot(self):
        env = MockEnv(self.waiting_rules(), str(TASKS))
        env.start_task(sc.BASIC)
        sc.inject(env, "conflict", sc.BASIC)
        before = sc.event_writes(env.snap())
        out = env.grant(sc.BASIC)
        self.assertEqual((sc.event_writes(env.snap()), out["reason"], sc.usage_rows(env, sc.BASIC)), (before, "guard_wait", []))
        self.assertIsNone(env.snap()["lease_lock"][sc.BASIC]["holder"])

    def test_an_invalid_envelope_is_a_transition_and_commits(self):
        """instruction_envelope_valid emits envelope_invalid (G48): the result is taken and the task returns."""
        env, res, _, out, js = self.rejected("envelope")
        t = env.task(sc.BASIC)
        self.assertEqual((t["task_state"]["state"], t["lease_record"]["status"], out["accepted"]), ("returned", "returned", True))
        self.assertEqual(len(t["inbox_seen"]), 2)
        self.assertNotIn("guard_wait_rolled_back", [r.get("what") for r in js])

    def test_keep_diagnostics_decides_what_stays(self):
        raw = _mutated(lambda r: self.spec(r).update(keep_diagnostics=[]))
        _, _, _, out, js = self.rejected("conflict", raw)
        self.assertEqual(([r["what"] for r in js], out["reason"]), (["guard_wait_rolled_back"], "guard_wait"))

    def test_rules_that_break_the_contract_are_refused(self):
        from daemon.core.ports import SpecGap
        breaks = {"commit": lambda s: s.update(transaction="commit"), "keep not a list": lambda s: s.update(keep_diagnostics="x"),
                  "no diagnostic": lambda s: s.pop("diagnostic"), "no result": lambda s: s.pop("result"),
                  "missing": lambda s: s.clear()}
        for label, fn in breaks.items():
            with self.subTest(case=label):
                with self.assertRaises(SpecGap):
                    MockEnv(_mutated(lambda r: fn(self.spec(r))), str(TASKS))


class ReportValues(unittest.TestCase):
    """The report shows the values as they were compared, not as the scenario left them afterwards."""

    def test_check_keeps_a_copy_of_a_list_changed_later(self):
        rep = sc.Report()
        writes = []
        rep.eq("원격 쓰기 0건", [], writes)
        rep.gap("공백", "note", expected=[], actual=writes)
        writes.append(("push", sc.BASIC, 2, "P-CUR"))
        self.assertEqual([c["actual"] for c in rep.checks], [[], []])
        self.assertEqual(rep.checks[0]["status"], sc.PASS)

    def test_every_pass_row_prints_equal_expected_and_actual(self):
        bad = [(mid, c["name"]) for mid, res in results().items() for c in res["checks"]
               if c["status"] == sc.PASS and dry_run.compact(c["expected"]) != dry_run.compact(c["actual"])]
        self.assertEqual(bad, [])

    def test_late_result_row_shows_no_remote_write(self):
        row = [c for c in results()["M28"]["checks"] if c["name"].startswith("현재 과제 전이 0건")][0]
        self.assertEqual(row["status"], sc.PASS)
        self.assertEqual(dry_run.compact(row["actual"]), dry_run.compact(([], False, [])))


class CoverageBothWays(unittest.TestCase):
    """audit2-daemon-coverage-reverse: the test ids run must equal the required list. A missing, an unlisted or a
    repeated id each fails the coverage test and `--require-all`; none of them is hidden by the other direction."""
    REQUIRED = ["a", "b", "c"]

    def test_coverage_names_each_direction(self):
        ok = [("M1", "-"), ("M2", "a"), ("M3", "b"), ("M4", "c"), ("STATIC", "static-checks")]
        self.assertEqual(dry_run.coverage(self.REQUIRED, ok), {"not_run": [], "unlisted": [], "repeated": []})
        cases = {
            "missing": (ok[:3] + ok[4:], self.REQUIRED, {"not_run": ["c"], "unlisted": [], "repeated": []}),
            "unlisted": (ok + [("M5", "z")], self.REQUIRED, {"not_run": [], "unlisted": ["z"], "repeated": []}),
            "run twice": (ok + [("M5", "a")], self.REQUIRED, {"not_run": [], "unlisted": [], "repeated": ["a"]}),
            "listed twice": (ok, self.REQUIRED + ["b"], {"not_run": [], "unlisted": [], "repeated": ["b"]}),
            "renamed to -": ([("M4", "-") if e[0] == "M4" else e for e in ok], self.REQUIRED,
                             {"not_run": ["c"], "unlisted": [], "repeated": []}),
        }
        for name, (ran, required, want) in cases.items():
            with self.subTest(name):
                self.assertEqual(dry_run.coverage(required, ran), want)

    def test_dropping_any_one_required_scenario_is_caught(self):
        tasks = json.loads(TASKS.read_text(encoding="utf-8"))["t_op_00_required_test_ids"]
        ran = [(e[0], e[1]) for e in sc.SCENARIOS]
        for i, (mid, tid) in enumerate(ran):
            if mid == "STATIC" or tid == "-":
                continue
            with self.subTest(mid):
                self.assertEqual(dry_run.coverage(tasks, ran[:i] + ran[i + 1:])["not_run"], [tid])

    def run_cli(self, scenarios, required, *extra):
        cfg = json.loads(TASKS.read_text(encoding="utf-8"))
        cfg["t_op_00_required_test_ids"] = required
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sc, "SCENARIOS", scenarios), \
                contextlib.redirect_stdout(buf):
            p = Path(tmp) / "tasks.json"
            p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            code = dry_run.main(["--rules", str(RULES), "--tasks", str(p), "--scenario", "all", "--quiet", *extra])
        return code, buf.getvalue()

    def test_require_all_fails_on_each_direction(self):
        m41, m44 = SCEN["M41"], SCEN["M44"]
        required = [m41[1], m44[1]]
        code, out = self.run_cli([m41, m44], required, "--require-all")
        self.assertEqual(code, 0, out[-1500:])
        self.assertIn("실행하지 않은 것 0개", out)
        self.assertIn("필수 목록에 없는 시험 ID 0개", out)
        self.assertIn("두 번 이상 나온 시험 ID 0개", out)
        cases = {
            "missing": ([m41], required, "실행하지 않은 시험 ID: " + m44[1]),
            "unlisted": ([m41, m44, ("M44x", "not-in-list", m44[2], m44[3])], required,
                         "필수 목록에 없는 시험 ID 1개, not-in-list"),
            "run twice": ([m41, m44, ("M44x", m44[1], m44[2], m44[3])], required, f"두 번 이상 나온 시험 ID 1개, {m44[1]}"),
            "listed twice": ([m41, m44], required + [m41[1]], f"두 번 이상 나온 시험 ID 1개, {m41[1]}"),
        }
        for name, (scen, req, line) in cases.items():
            with self.subTest(name):
                code, out = self.run_cli(scen, req, "--require-all")
                self.assertEqual(code, 1, out[-1500:])
                self.assertIn(line, out)
                self.assertIn("실패 0건", out)  # the scenarios themselves pass: only coverage fails
                code, _ = self.run_cli(scen, req)
                self.assertEqual(code, 0, "without --require-all coverage is reported, not enforced")

    def test_report_json_lists_both_directions(self):
        m41 = SCEN["M41"]
        with tempfile.TemporaryDirectory() as tmp:
            rep = Path(tmp) / "r.json"
            code, _ = self.run_cli([m41, ("M41x", "not-in-list", m41[2], m41[3])], [m41[1], "never-run"],
                                   "--report", str(rep))
            data = json.loads(rep.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual((data["not_run"], data["unlisted"], data["repeated"]), (["never-run"], ["not-in-list"], []))

    def test_every_required_id_needs_an_executed_check(self):
        """A registered ID with a no-op body must not count as a passing test."""
        for mid, tid, title, _ in sc.SCENARIOS:
            if mid == "STATIC" or tid == "-":
                continue
            with self.subTest(test_id=tid):
                empty = (mid, tid, title, lambda rep, rules, tasks: None)
                code, out = self.run_cli([empty], [tid], "--require-all")
                self.assertEqual(code, 1, out)
                self.assertIn("[FAIL]", out)

    def test_empty_unlabelled_scenario_also_fails_without_require_all(self):
        code, out = self.run_cli([("M1", "-", "empty", lambda *args: None)], [])
        self.assertEqual(code, 1, out)
        self.assertIn("[FAIL]", out)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = dry_run.main(list(args))
        return code, buf.getvalue()

    def test_all_scenarios_exit_zero_and_print_expected_and_actual(self):
        code, out = self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", "all")
        self.assertEqual(code, 0, out[-2000:])
        self.assertIn("기대:", out)
        self.assertIn("실제:", out)
        self.assertIn("실행하지 않은 시험 ID", out)

    def test_absolute_path_rejection_uses_a_synthetic_path_in_reports(self):
        published = (ROOT / "tools/daemon/reports/dry_run.log").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            code, out = self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", "M8",
                                     "--report", str(report))
            self.assertEqual(code, 0)
            for content in (out, report.read_text(encoding="utf-8"), published):
                self.assertIn("/mock-checkout/tools/mock/basic/ok.py", content)
                self.assertFalse("/workspace/" in content, "report includes a workspace path")

    def test_pass_rows_print_the_full_transition_columns(self):
        """The report is what the final audit (T-OP-08) reads: no column is shortened, PASS rows included."""
        for mid in ("M1", "M5", "M10", "M17"):
            code, out = self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", mid)
            self.assertEqual(code, 0)
            self.assertNotIn('..."', out)
            for c in results()[mid]["checks"]:
                self.assertIn(f"      기대: {dry_run.compact(c['expected'])}\n", out, (mid, c["name"]))
                self.assertIn(f"      실제: {dry_run.compact(c['actual'])}\n", out, (mid, c["name"]))
        row = [c for c in results()["M10"]["checks"] if "decision_pending" in c["name"]][0]
        self.assertIn('"review_approved", "merge_wait"', dry_run.compact(row["actual"]))

    def test_evidence_logs_name_the_parent_commit_and_source_hash(self):
        """Bind the evidence to the worktree inputs and replay both complete log bodies."""
        files = sorted([str(p.relative_to(ROOT)) for p in (ROOT / "tools/daemon").rglob("*")
                        if p.is_file() and "__pycache__" not in p.parts and (ROOT / "tools/daemon/reports") not in p.parents
                        and (ROOT / "tools/daemon/runner_verify") not in p.parents]
                       + [str(RULES.relative_to(ROOT)), "tools/tests/test_daemon_dry_run.py"],
                       key=lambda x: x.encode())
        listing = "".join(f"{hashlib.sha256((ROOT / f).read_bytes()).hexdigest()}  {f}\n" for f in files)
        want = hashlib.sha256(listing.encode()).hexdigest()
        reports = ROOT / "tools/daemon/reports"
        provenance = []
        for path in (reports / "dry_run.log", reports / "unittest.log",
                     SPEC_TASKS.parent / "검증/실행로그_dry_run.txt"):
            head = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("#")]
            line = [ln for ln in head if "generated from parent commit" in ln]
            self.assertEqual(len(line), 1, (path.name, head))
            self.assertRegex(line[0], r"parent commit [0-9a-f]{40} \+ tree hash of tools/daemon sources sha256:[0-9a-f]{64}")
            self.assertNotIn("working tree", "\n".join(head), path.name)
            self.assertNotIn("base commit", "\n".join(head), path.name)
            provenance.append(line[0])
        self.assertEqual(provenance, [provenance[0]] * 3, "all three reports must identify the same run sources")
        self.assertIn("sha256:" + want, provenance[0])

        code, output = self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", "all", "--require-all")
        self.assertEqual(code, 0, output[-2000:])
        self.assertMultiLineEqual(evidence_body("dry_run.log"), output)

        captured = subprocess.run(UNITTEST_CAPTURE, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  encoding="utf-8")
        self.assertEqual(captured.returncode, 0, captured.stdout[-4000:])
        elapsed = r"(?m)^(Ran \d+ tests? in )\d+(?:\.\d+)?s$"
        self.maxDiff = None
        self.assertMultiLineEqual(re.sub(elapsed, r"\1<elapsed>", evidence_body("unittest.log")),
                                  re.sub(elapsed, r"\1<elapsed>", captured.stdout))

    def test_dry_run_summary_and_reports_share_provenance(self):
        reports = ROOT / "tools/daemon/reports"
        summary = SPEC_TASKS.parent / "검증/실행로그_dry_run.txt"
        header = (reports / "dry_run.log").read_text(encoding="utf-8").splitlines()[:2]
        self.assertTrue(header[0].startswith("# generated from parent commit "))
        self.assertRegex(header[1], r"^# merge input main commit [0-9a-f]{40}$")
        for path in (summary, reports / "unittest.log"):
            self.assertEqual(path.read_text(encoding="utf-8").splitlines()[:2], header, path)

    def test_single_scenario_by_number_and_by_test_id(self):
        for sel in ("M41", "restart-ttl-expired-no-resend"):
            code, out = self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", sel, "--quiet")
            self.assertEqual(code, 0)
            self.assertIn("== M41", out)

    def test_exit_code_is_one_when_one_check_differs(self):
        raw = raw_rules()
        raw["core_contract"]["operations"]["resend_outbox"]["checks"] = raw["core_contract"]["operations"]["resend_outbox"]["checks"][:1]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "rules.json"
            p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            code, out = self.run_cli("--rules", str(p), "--tasks", str(TASKS), "--scenario", "M42", "--quiet")
        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)

    def test_report_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "out" / "report.json"
            code, _ = self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", "M44", "--report", str(p), "--quiet")
            data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(data["results"][0]["id"], "M44")
        self.assertIn("spec_gaps", data)

    def test_unknown_scenario_is_an_error(self):
        with self.assertRaises(SystemExit):
            self.run_cli("--rules", str(RULES), "--tasks", str(TASKS), "--scenario", "M99")


class InboxSeenPruning(unittest.TestCase):
    """audit1: inbox_seen keeps the idempotency keys of the ended lease and of the live one, not of every generation."""

    def generations(self, env, t):
        return sorted({v["lease_generation"] for v in env.task(t)["inbox_seen"].values()})

    def test_end_lease_drops_keys_of_older_generations_and_keeps_its_own(self):
        env = MockEnv(str(RULES), str(TASKS))
        t = sc.BASIC
        env.bring_to_building(t)
        old, ob = copy.deepcopy(env.instr(t)), env.builder_for(t)
        ob.send_result(old, "failed_tests")  # ends generation 1
        self.assertEqual(self.generations(env, t), [1])  # the ended generation's own keys stay (nothing older to drop)
        env.run_builders("first_heartbeat")  # re-lease: generation 2 starts
        self.assertEqual(self.generations(env, t), [1, 2])  # superseded, but not yet pruned
        instr2 = copy.deepcopy(env.instr(t))
        env.submit(t, "heartbeat", ob.heartbeat_envelope(instr2))
        env.builder_for(t).send_result(instr2, "failed_tests")  # ends generation 2
        self.assertEqual(self.generations(env, t), [2])  # generation 1 keys are gone, generation 2's stay

    def test_pruning_does_not_change_how_old_envelopes_are_classified(self):
        env = MockEnv(str(RULES), str(TASKS))
        t = sc.BASIC
        env.bring_to_building(t)
        old, ob = copy.deepcopy(env.instr(t)), env.builder_for(t)
        hb1 = ob.heartbeat_envelope(old)
        env.submit(t, "heartbeat", copy.deepcopy(hb1))
        ob.send_result(old, "failed_tests")
        env.run_builders("first_heartbeat")
        instr2 = copy.deepcopy(env.instr(t))
        env.builder_for(t).send_result(instr2, "failed_tests")
        self.assertEqual(self.generations(env, t), [2])
        late = env.submit(t, "heartbeat", copy.deepcopy(hb1))  # generation 1 key is gone: still late, not accepted
        self.assertEqual((late["accepted"], late["noop"], late["return_code"]), (False, "late_envelope_rejected", "R-11"))


def evidence_body(name):
    _, _, body = (REPORTS / name).read_text(encoding="utf-8").partition("\n")
    return re.sub(r"^# merge input main commit [0-9a-f]{40}\n", "", body, count=1)


if __name__ == "__main__":
    if sys.argv[1:] == ["--capture-unittest"]:
        loaded = unittest.defaultTestLoader.loadTestsFromName("tools.tests.test_daemon_dry_run")
        # The comparison runs this capture, so exclude only the comparison itself.
        suite = unittest.TestSuite(test for group in loaded for test in group
                                   if not test.id().endswith(".test_evidence_logs_name_the_parent_commit_and_source_hash"))
        sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    unittest.main()
