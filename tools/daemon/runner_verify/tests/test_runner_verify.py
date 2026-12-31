"""Tests of the real executor verification tool (T-OP-09).

    python3 -m unittest tools/daemon/runner_verify/tests/test_runner_verify.py

Fast tests cover adapters, remote refusal, static checks and report logic. The scenario suite runs every R against
real processes and a local Git remote and allows PASS, PARTIAL or UNCONFIRMED with no failed check. It checks which
parts can be UNCONFIRMED on the host."""
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "tools"))

from daemon.core import Rules  # noqa: E402
from daemon.core.ports import CommitFailed, PushFailed  # noqa: E402
from daemon.runner_verify import cli, scn_handoff, secret_scan_preflight, cli_probe, hook_pre_receive, registry, remote, reporting, static_checks  # noqa: E402
from ci import capture_tools_unittest  # noqa: E402
from daemon.runner_verify.adapters import FileStore, ProcessFaults, PushRemote, RealGit, RemoteCredentials, classify_push_failure, exclude_pathspecs, token_sha  # noqa: E402
from daemon.runner_verify.common import DEFAULT_RULES, DEFAULT_TASKS, Layout, ClockFile, group_members, open_handles, read_jsonl  # noqa: E402
from daemon.runner_verify.context import Ctx  # noqa: E402
from daemon.runner_verify.proxy import ProviderProxy  # noqa: E402
from daemon.runner_verify.report import FAIL, GAP, PARTIAL, PASS, UNCONFIRMED, Rep  # noqa: E402

RULES = DEFAULT_RULES
TASKS_JSON = ROOT / "docs/blueprint/proposals/설계검토_결과/tasks.json"
RUN_SH = ROOT / "tools/daemon/runner_verify/run.sh"
CURRENT_EVIDENCE = ROOT / "tools/evidence/T-OP-09/audit9"
ARCHIVE = ROOT / "docs/vm_check/2026-10-16"
ARCHIVE_FILES = ("runner_verify.json", "runner_verify.log", "static_checks.log",
                 "unittest.log", "unittest_T-OP-00.log", "unittest_tools_tests.log")
TOOLS_UNITTEST_LOG = "unittest_tools_tests.log"
EVIDENCE_OPTIONS = ["--remote", "auto", "--no-cli", "--no-userns"]
_RESULTS = {}


def pause_receive_hook(test, remote_path, scratch, name, stage=None):
    """Pause a real receive at a known hook boundary using two files shared with the test."""
    hook = remote_path / "hooks" / name
    original = hook.with_suffix(".original") if hook.exists() else None
    if original:
        hook.rename(original)
    started, release = scratch / "receive-started", scratch / "receive-release"
    invoke = f"subprocess.run([{str(original)!r}], check=True)\n" if original else "sys.stdin.buffer.read()\n"
    hook.write_text(
        f"#!{sys.executable}\nimport pathlib, subprocess, sys, time\n" + invoke
        + f"if sys.argv[1:] == {([stage] if stage else [])!r}:\n"
        + f"    pathlib.Path({str(started)!r}).touch()\n"
        + f"    deadline = time.monotonic() + 10\n"
        + f"    while not pathlib.Path({str(release)!r}).exists():\n"
        + "        if time.monotonic() >= deadline: sys.exit(1)\n        time.sleep(0.02)\n", encoding="utf-8")
    hook.chmod(0o755)

    def restore():
        hook.unlink()
        if original:
            original.rename(hook)

    test.addCleanup(restore)
    return started, release


def wait_for_file(test, path):
    deadline = time.monotonic() + 5
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    test.assertTrue(path.exists(), f"{path.name} was not created")


def results():
    """Every scenario once (about five minutes)."""
    if not _RESULTS:
        cx = Ctx()
        for entry in registry.SCENARIOS:
            _RESULTS[entry[0]] = reporting.run_scenario(entry, cx)
    return _RESULTS


@lru_cache(maxsize=1)
def replayed_report():
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "runner_verify.json"
        run = subprocess.run(["bash", str(RUN_SH), *EVIDENCE_OPTIONS, "--report", str(output)], cwd=ROOT,
                             capture_output=True, text=True, timeout=360)
        if run.returncode:
            raise AssertionError(run.stdout + run.stderr)
        return json.loads(output.read_text(encoding="utf-8"))


def comparable_scenario(result, capture_time):
    """Keep check content and ID relationships while removing values specific to a run."""
    result = deepcopy(result)
    result["seconds"] = "<elapsed>"
    ids = {}

    def normalize(value, *, git_id=False):
        if isinstance(value, dict):
            fields = {
                key: normalize(item, git_id=key == "base_sha" or key.startswith("refs/heads/")
                               or (result["r"] == "R1" and key in {"old", "new"}))
                for key, item in value.items() if key != "inbox_seen"
            }
            if "inbox_seen" in value:
                # Deduplication keys have random suffixes. Preserve the task, generation and event kind.
                rows = sorted((key.rsplit("|", 1)[0], json.dumps(normalize(row), sort_keys=True))
                              for key, row in value["inbox_seen"].items())
                fields["inbox_seen"] = rows
            return fields
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, str):
            if re.fullmatch(r"01RV[0-9A-F]{22}", value) or (
                git_id and re.fullmatch(r"[0-9a-f]{40}", value) and value != "0" * 40
            ):
                return ids.setdefault(value, f"<id {len(ids) + 1}>")
            if re.fullmatch(r"tick [0-9]+\n", value):
                return "tick <iteration>\n"
        if type(value) is int:
            # The harness uses Unix seconds and filesystem nanoseconds near the capture time.
            if abs(value - capture_time) < 86400 or abs(value / 1_000_000_000 - capture_time) < 86400:
                return "<timestamp>"
        return value

    for check in result["checks"]:
        name = check["name"]
        # These trees contain files written by a loop whose iteration count depends on process timing.
        loop_tree = result["r"] in {"R3", "R11"} and name.endswith("quiescent_tree_oid")
        for field in ("expected", "actual"):
            value = check[field]
            if loop_tree or name == "원격 ref == 보존 커밋":
                check[field] = normalize(value, git_id=True)
            elif name == "격리 뒤 mtime 불변, tree OID 두 번 일치, 둘 다 quiescent_tree_oid와 같다":
                check[field] = [value[0], *(normalize(item, git_id=True) for item in value[1:])]
            elif name.startswith(("원격에는 B의 브랜치", "원격 브랜치 끝 == B의 커밋")):
                check[field] = [normalize(item, git_id=True) for item in value]
            elif name.endswith(("원격 ref == WIP, 다음 임대(세대 2)", "원격 ref == WIP",
                                "원격 ref == 보존 커밋, 커밋 tree == quiescent_tree_oid")):
                index = {"R4": 1, "R15": 2, "R16": 0}[result["r"]]
                value[index] = normalize(value[index], git_id=True)
    return normalize(result)


# ================================================================ fast tests
class InitTask(unittest.TestCase):
    def test_init_crash_exposes_only_unregistered_or_fully_evaluated_task(self):
        from daemon.runner_verify.harness import BASIC, world

        for point in ("store:before_rename", "store:after_rename"):
            with self.subTest(point=point), world() as w:
                crashed = w.daemon("init-task", BASIC, "--decision", "D-ORIGINAL", die_at=(point,))
                self.assertTrue(crashed.killed)
                if point == "store:before_rename":
                    self.assertNotIn(BASIC, w.snap()["tasks"])
                    self.assertEqual(w.daemon("init-task", BASIC, "--decision", "D-ORIGINAL").result["state"],
                                     "queued")
                else:
                    self.assertEqual(w.state(BASIC), "queued")
                before = w.layout.store.read_bytes()
                duplicate = w.daemon("init-task", BASIC, "--decision", "D-DUPLICATE")
                self.assertEqual(duplicate.rc, 3)
                self.assertEqual(duplicate.payload["error"], "PreconditionFailed")
                self.assertEqual(w.layout.store.read_bytes(), before)
                self.assertEqual(w.task(BASIC)["task_state"]["decisions_recorded"], ["D-ORIGINAL"])
                self.assertEqual([r["event"] for r in w.journal() if r["kind"] == "transition_record"],
                                 ["prereqs_satisfied"])

    def test_restart_rechecks_prereqs_for_existing_blocked_task(self):
        from daemon.runner_verify.harness import BASIC, world

        successor = "T-MOCK-SUCC"
        with world() as w:
            self.assertEqual(w.init_task(successor).result["state"], "blocked")
            self.assertTrue(w.restart().ok)
            self.assertEqual(w.state(successor), "blocked")
            w.init_task(BASIC).result
            # Recreate the saved blocked task from the old two-step init after its prerequisite was done.
            w.tamper(lambda d: d["tasks"][BASIC]["task_state"].update(state="done"))
            duplicate = w.init_task(successor)
            self.assertEqual(duplicate.rc, 3)
            self.assertEqual(duplicate.payload["error"], "PreconditionFailed")

            self.assertTrue(w.restart().ok)
            self.assertEqual(w.state(successor), "queued")
            self.assertEqual(w.task(successor)["lease_generation"], 0)
            self.assertTrue(w.restart().ok)
            self.assertEqual([r["event"] for r in w.journal()
                              if r["kind"] == "transition_record" and r["task_id"] == successor],
                             ["prereqs_satisfied"])

    def test_duplicate_init_rejects_without_rewriting_active_task(self):
        from daemon.runner_verify.harness import BASIC, world

        with world() as w:
            self.assertEqual(w.daemon("init-task", BASIC, "--decision", "D-ORIGINAL").result["state"], "queued")
            w.grant(BASIC).result
            lease = w.lease(BASIC)
            self.assertEqual(w.task(BASIC)["lease_generation"], 1)
            heartbeat = {
                "task_id": BASIC, "envelope_id": "FIRST-HEARTBEAT",
                "lease_id": lease["lease_id"], "lease_generation": lease["lease_generation"],
                "fencing_token": lease["fencing_token"], "at": w.clock.now(),
            }
            self.assertTrue(w.submit(BASIC, "first_heartbeat", heartbeat).result["accepted"])
            self.assertEqual(w.state(BASIC), "building")
            self.assertTrue(w.task(BASIC)["inbox_seen"])
            before = w.layout.store.read_bytes()

            duplicate = w.daemon("init-task", BASIC, "--decision", "D-DUPLICATE")
            self.assertEqual(duplicate.rc, 3)
            self.assertFalse(duplicate.ok)
            self.assertEqual(duplicate.payload["error"], "PreconditionFailed")
            self.assertIn(f"task already registered: {BASIC}", duplicate.payload["msg"])
            self.assertEqual(w.layout.store.read_bytes(), before)
            self.assertTrue(w.submit(BASIC, "heartbeat", dict(heartbeat, envelope_id="AFTER-DUPLICATE")).result["accepted"])
            self.assertEqual(w.state(BASIC), "building")

    def test_concurrent_init_registers_the_task_once(self):
        from concurrent.futures import ThreadPoolExecutor

        from daemon.runner_verify.harness import BASIC, world

        with world() as w, ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(w.daemon, "init-task", BASIC, "--decision", decision)
                        for decision in ("D-FIRST", "D-SECOND")]
            results = [attempt.result() for attempt in attempts]
            self.assertEqual(sorted(result.rc for result in results), [0, 3])
            self.assertEqual(w.state(BASIC), "queued")
            winner = ("D-FIRST", "D-SECOND")[[result.rc for result in results].index(0)]
            self.assertEqual(w.task(BASIC)["task_state"]["decisions_recorded"], [winner])
            self.assertEqual(w.task(BASIC)["lease_generation"], 0)


class Adapters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.layout = Layout(self.tmp.name).make()

    def tearDown(self):
        self.tmp.cleanup()

    def test_store_transaction_is_all_or_nothing(self):
        store = FileStore(self.layout)
        with store.transaction() as d:
            d["tasks"]["a"] = 1
        with self.assertRaises(RuntimeError):
            with store.transaction() as d:
                d["tasks"]["b"] = 2
                raise RuntimeError("body failed")
        self.assertEqual(store.snapshot()["tasks"], {"a": 1})

    def test_store_refuses_nested_transactions(self):
        store = FileStore(self.layout)
        with store.transaction():
            with self.assertRaises(RuntimeError):
                with store.transaction():
                    pass

    def test_isolation_ignores_a_process_registered_for_a_different_lease(self):
        from daemon.runner_verify import adapters

        proc = adapters.GroupProcessControl(self.layout)
        proc.register("task", 1234, 1234, "replacement", "runner")
        with mock.patch.object(adapters, "group_members", return_value=[(1234, "S")]) as members:
            with mock.patch.object(adapters.os, "killpg") as kill:
                self.assertEqual(proc.alive_count("task", lease_id="old"), 0)
                proc.terminate_group("task", lease_id="old")
                kill.assert_not_called()
            members.assert_not_called()
            self.assertEqual(proc.alive_count("task", lease_id="replacement"), 1)

    def test_store_preserves_a_live_writers_temp_file(self):
        tmp = self.layout.store_dir / f".state.json.{os.getpid()}.12345678.tmp"
        tmp.write_text('{"tasks":', encoding="utf-8")

        FileStore(self.layout)

        self.assertTrue(tmp.is_file())
        self.assertEqual(tmp.read_text(encoding="utf-8"), '{"tasks":')

    def test_store_survives_a_kill_in_the_middle_of_a_write(self):
        code = ("import sys; sys.path.insert(0, %r)\n"
                "from daemon.runner_verify.adapters import FileStore, ProcessFaults\n"
                "from daemon.runner_verify.common import Layout\n"
                "s = FileStore(Layout(%r), ProcessFaults(die_at={'store:torn_write': 0}))\n"
                "with s.transaction() as d: d['tasks']['x'] = 'new'\n") % (str(ROOT / "tools"), self.tmp.name)
        with FileStore(self.layout).transaction() as d:
            d["tasks"]["x"] = "old"
        res = subprocess.run([sys.executable, "-I", "-c", code])
        self.assertEqual(res.returncode, -9)
        self.assertEqual(len(list(self.layout.store_dir.glob(".state.json.*.tmp"))), 1)
        self.assertEqual(FileStore(self.layout).snapshot()["tasks"]["x"], "old")
        self.assertEqual(list(self.layout.store_dir.glob(".state.json.*.tmp")), [], "a stale temp file is cleaned at start")

    def test_clock_offset_and_scaled_sleep(self):
        clock = ClockFile(self.layout.clock)
        base = clock.now()
        clock.add(100)
        self.assertGreaterEqual(clock.now(), base + 100)
        self.assertEqual([s["kind"] for s in clock.shifts()], ["advance"])

    def test_exclude_pathspecs_cover_the_manifest(self):
        pats = exclude_pathspecs([".git/", "target/", ".env", "*.pem"])
        self.assertEqual(pats, [":(exclude,glob,icase)**/target/**", ":(exclude,glob,icase)**/.env", ":(exclude,glob,icase)**/*.pem"])

    def test_push_failure_classes(self):
        mk = lambda err: type("R", (), {"stderr": err, "stdout": "", "returncode": 1})()
        self.assertEqual(classify_push_failure(mk("RV-REJECT credential_revoked")), "permission_denied")
        self.assertEqual(classify_push_failure(mk("RV-REJECT protected_branch")), "protected_branch")
        self.assertEqual(classify_push_failure(mk("fatal: unable to connect to 127.0.0.1: Connection refused")), "network")
        self.assertEqual(classify_push_failure(mk("something else")), "other")

    def test_faults_kill_only_the_armed_point(self):
        faults = ProcessFaults(die_at={"p": 1})
        faults.check("other")
        faults.check("p")  # first hit skipped
        self.assertTrue(faults.fails("x") is False)

    def test_changed_paths_is_the_real_diff(self):
        """audit6-daemon-scope-from-real-diff: merge-base(base, head)..head with renames as delete+add; a commit
        on main after the branch point is not in the PR's scope; an unknown sha is QueryUnavailable (fail closed)."""
        from daemon.runner_verify.adapters import RealGit
        from daemon.runner_verify.remote import git_env
        from daemon.core.ports import QueryUnavailable
        clone = self.layout.clone
        clone.mkdir()
        env = git_env(self.layout.home)

        def git(*args):
            res = subprocess.run(["git", *args], cwd=clone, env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            return res.stdout.strip()

        git("init", "-q", "-b", "main")
        (clone / "base.txt").write_text("base\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "base")
        base = git("rev-parse", "HEAD")
        git("checkout", "-qb", "task")
        git("mv", "base.txt", "renamed.txt")
        (clone / "tools").mkdir()
        (clone / "tools" / "new.py").write_text("x = 1\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "work")
        head = git("rev-parse", "HEAD")
        git("checkout", "-q", "main")
        (clone / "main_only.txt").write_text("m\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "main moves on")
        rg = RealGit(self.layout, self.layout.root / "remote.git", [],
                     RemoteCredentials(self.layout, self.layout.root / "remote.git", 60))
        self.assertEqual(rg.changed_paths("T-MOCK-X", base, head), ["base.txt", "renamed.txt", "tools/new.py"])
        with self.assertRaises(QueryUnavailable):
            rg.changed_paths("T-MOCK-X", base, "1" * 40)
        with self.assertRaises(QueryUnavailable):
            rg.changed_paths("T-MOCK-X", "", head)


class RemoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.tmp.name) / "home"
        cls.home.mkdir()
        cls.path = remote.provision(Path(cls.tmp.name) / "r.git", cls.home)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def push(self, ref, token, force=False):
        RemoteTests.n = getattr(RemoteTests, "n", 0) + 1
        wt = Path(self.tmp.name) / f"wt{RemoteTests.n}"
        env = remote.git_env(self.home)
        remote.run_git(["clone", "-q", str(self.path), str(wt)], env=env)
        (wt / "f.txt").write_text(f"{ref}{token}{RemoteTests.n}", encoding="utf-8")
        remote.run_git(["add", "-A"], cwd=wt, env=env)
        remote.run_git(["commit", "-q", "-m", "x"], cwd=wt, env=env)
        env["RV_PUSH_CREDENTIAL"] = token or ""
        return remote.run_git(["push"] + (["--force"] if force else []) + [str(self.path), f"HEAD:{ref}"], cwd=wt, env=env, check=False)

    def test_protected_main_refuses_even_a_valid_credential(self):
        remote.register_token(self.path, token_sha("t-main"), "builder_write_credential", "T-MOCK-BASIC", "L1", 600)
        res = self.push("refs/heads/main", "t-main", force=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("RV-REJECT protected_branch", res.stderr)

    def test_only_task_branches_of_mock_tasks_are_writable(self):
        remote.register_token(self.path, token_sha("t-other"), "builder_write_credential", "T-MOCK-BASIC", "L1", 600)
        res = self.push("refs/heads/feature/x", "t-other")
        self.assertIn("RV-REJECT ref_not_allowed", res.stderr)

    def test_credential_lifecycle_decides_the_push(self):
        ref = "refs/heads/task/T-MOCK-BASIC-a1"
        res = self.push(ref, "never-issued")
        self.assertIn("RV-REJECT permission_denied", res.stderr)
        layout = Layout(Path(self.tmp.name) / "authority").make()
        with FileStore(layout).transaction() as d:
            d["tasks"]["T-MOCK-BASIC"] = {"lease_record": {
                "lease_id": "L1", "status": "active", "branch": ref.removeprefix("refs/heads/"),
                "expires_at": ClockFile(layout.clock).now() + 600}}
        remote.register_token(self.path, token_sha("t-live"), "builder_write_credential", "T-MOCK-BASIC", "L1", 600,
                              lease_layout=layout)
        self.assertEqual(self.push(ref, "t-live").returncode, 0)
        remote.revoke_token(self.path, token_sha("t-live"))
        self.assertIn("RV-REJECT credential_revoked", self.push(ref, "t-live", force=True).stderr)
        remote.register_token(self.path, token_sha("t-wrong"), "builder_write_credential", "T-MOCK-OTHER", "L2", 600)
        self.assertIn("RV-REJECT scope_mismatch", self.push(ref, "t-wrong", force=True).stderr)
        remote.register_token(self.path, token_sha("t-old"), "builder_write_credential", "T-MOCK-BASIC", "L3", -5)
        self.assertIn("RV-REJECT credential_expired", self.push(ref, "t-old", force=True).stderr)

    def test_every_decision_is_logged(self):
        log = remote.push_log(self.path)
        self.assertTrue(log)
        self.assertTrue(all("ts_ns" in e and "ref" in e for e in log))

    def test_urls_and_the_product_repository_are_refused(self):
        for bad in ("https://example.invalid/x.git", "git@example.invalid:x/y.git", str(ROOT), str(ROOT / ".git")):
            with self.assertRaises(remote.RemoteRefused, msg=bad):
                remote.check_accepts(bad)

    def test_an_unmarked_bare_repository_is_refused(self):
        plain = Path(self.tmp.name) / "plain.git"
        subprocess.run(["git", "init", "-q", "--bare", str(plain)], check=True)
        with self.assertRaises(remote.RemoteRefused):
            remote.check_accepts(plain)

    def test_a_marked_repository_is_accepted(self):
        self.assertEqual(remote.check_accepts(self.path), self.path)

    def test_a_remote_without_ref_commit_routing_is_refused(self):
        old = remote.run_git(["config", "--get", "receive.procReceiveRefs"], cwd=self.path).stdout.strip()
        self.addCleanup(remote.run_git, ["config", "receive.procReceiveRefs", old], cwd=self.path)
        remote.run_git(["config", "--unset", "receive.procReceiveRefs"], cwd=self.path)
        with self.assertRaisesRegex(remote.RemoteRefused, "ref update configuration"):
            remote.check_accepts(self.path)

    def test_git_without_proc_receive_cannot_provision_or_reuse_a_remote(self):
        legacy = subprocess.CompletedProcess(["git", "help", "--config"], 0, "receive.denyDeletes\n", "")
        path = Path(self.tmp.name) / "no-proc-receive.git"
        with mock.patch.object(remote, "run_git", return_value=legacy):
            with self.assertRaisesRegex(remote.RemoteRefused, "Git with proc-receive support"):
                remote.provision(path, self.home)
            with self.assertRaisesRegex(remote.RemoteRefused, "Git with proc-receive support"):
                remote.check_accepts(self.path)
        self.assertFalse(path.exists())


class PushRefspecGit(unittest.TestCase):
    """audit6-daemon-push-refspec-validation, against a real git remote: the push adapters refuse an option-shaped
    or +force-prefixed sha and a branch that is not the lease's task branch before git runs, and a valid push passes
    -- before the refspec so no part of the request can be read as a git option."""

    BRANCH = "task/T-MOCK-BASIC-a1"

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.tmp.name) / "home"
        cls.home.mkdir()
        cls.path = remote.provision(Path(cls.tmp.name) / "r.git", cls.home)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.layout_tmp = tempfile.TemporaryDirectory()
        self.layout = Layout(self.layout_tmp.name).make()
        env = remote.git_env(self.layout.home)
        remote.run_git(["clone", "-q", str(self.path), str(self.layout.clone)], env=env)
        (self.layout.clone / "f.txt").write_text("refspec fixture\n", encoding="utf-8")
        remote.run_git(["add", "-A"], cwd=self.layout.clone, env=env)
        remote.run_git(["commit", "-q", "-m", "refspec fixture"], cwd=self.layout.clone, env=env)
        self.sha = remote.run_git(["rev-parse", "HEAD"], cwd=self.layout.clone, env=env).stdout.strip()
        store = FileStore(self.layout)
        with store.transaction() as d:
            d["tasks"]["T-MOCK-BASIC"] = {"lease_record": {
                "lease_id": "L1", "branch": self.BRANCH, "status": "active",
                "expires_at": ClockFile(self.layout.clock).now() + 600}}
        self.credentials = RemoteCredentials(self.layout, str(self.path), 600)
        self.credentials.issue("builder_write_credential", "T-MOCK-BASIC", "L1")
        self.git = RealGit(self.layout, str(self.path), [], self.credentials)
        self.push_remote = PushRemote(self.layout, self.git, self.credentials, store)
        self.request = {"lease_id": "L1", "sha": self.sha, "branch": self.BRANCH}

    def tearDown(self):
        self.layout_tmp.cleanup()

    def pushes(self, spy):
        return [c.args[0] for c in spy.call_args_list if c.args[0][:1] == ["push"]]

    def decisions(self):
        return [e for e in remote.push_log(self.path) if e["event"] == "pre_receive"]

    def test_valid_push_passes_the_option_separator_and_lands_on_the_remote(self):
        with mock.patch.object(self.git, "_git", wraps=self.git._git) as spy:
            self.push_remote.execute("push", "T-MOCK-BASIC", dict(self.request))
        self.assertEqual(self.pushes(spy), [["push", str(self.path), "--", f"{self.sha}:refs/heads/{self.BRANCH}"]])
        self.assertEqual(remote.refs(self.path, self.home).get(f"refs/heads/{self.BRANCH}"), self.sha)
        last = self.decisions()[-1]
        self.assertEqual((last["decision"], last["reason"], last["ref"], last["client"]),
                         ("accepted", "ok", f"refs/heads/{self.BRANCH}", "daemon-fenced"))

    def test_receiver_rechecks_authority_after_the_adapter_has_chosen_the_token(self):
        store = FileStore(self.layout)
        request = dict(self.request, branch="task/T-MOCK-BASIC-a7")
        original = store.snapshot()["tasks"]["T-MOCK-BASIC"]["lease_record"]
        original["branch"] = request["branch"]
        git = self.git._git
        refs_before = remote.refs(self.path, self.home)
        for changes, reason in (
            ({"lease_id": "L2"}, "lease_not_current_or_not_active"),
            ({"status": "revoked"}, "lease_not_current_or_not_active"),
            ({"expires_at": 0}, "lease_expired"),
            ({"branch": "task/T-MOCK-BASIC-a2"}, "scope_mismatch"),
        ):
            with self.subTest(changes=changes):
                with store.transaction() as d:
                    d["tasks"]["T-MOCK-BASIC"]["lease_record"] = original

                def send(args, **kwargs):
                    with store.transaction() as d:
                        d["tasks"]["T-MOCK-BASIC"]["lease_record"].update(changes)
                    return git(args, **kwargs)

                with mock.patch.object(self.git, "_git", side_effect=send), self.assertRaises(PushFailed):
                    self.push_remote.execute("push", "T-MOCK-BASIC", request)
                self.assertEqual(self.decisions()[-1]["reason"], reason)
                self.assertEqual(remote.refs(self.path, self.home), refs_before)

    def test_receiver_rejects_lease_changes_after_pre_receive_approval(self):
        from concurrent.futures import ThreadPoolExecutor

        started, release = pause_receive_hook(self, self.path, self.layout.root, "pre-receive")
        store = FileStore(self.layout)
        refs_before = remote.refs(self.path, self.home)
        for changes, reason in (
            ({"status": "revoked"}, "lease_not_current_or_not_active"),
            ({"lease_id": "L2"}, "lease_not_current_or_not_active"),
            ({"expires_at": 0}, "lease_expired"),
            (None, "credential_revoked"),
        ):
            with self.subTest(changes=changes), ThreadPoolExecutor(1) as pool:
                started.unlink(missing_ok=True)
                release.unlink(missing_ok=True)
                with store.transaction("T-MOCK-BASIC") as d:
                    d["tasks"]["T-MOCK-BASIC"]["lease_record"].update(
                        lease_id="L1", status="active", expires_at=ClockFile(self.layout.clock).now() + 600)
                push = pool.submit(self.push_remote.execute, "push", "T-MOCK-BASIC", self.request)
                try:
                    wait_for_file(self, started)
                    self.assertEqual(self.decisions()[-1]["decision"], "accepted")
                    self.assertEqual(remote.refs(self.path, self.home), refs_before)
                    if changes is None:
                        self.credentials.revoke("builder_write_credential", "T-MOCK-BASIC", "L1")
                    else:
                        with store.transaction("T-MOCK-BASIC") as d:
                            d["tasks"]["T-MOCK-BASIC"]["lease_record"].update(changes)
                finally:
                    release.touch()
                with self.assertRaises(PushFailed):
                    push.result(timeout=5)
                self.assertEqual(remote.refs(self.path, self.home), refs_before)
                record = remote.push_log(self.path)[-1]
                self.assertEqual((record["event"], record["decision"], record["reason"]),
                                 ("ref_commit", "rejected", reason))

    def test_revocation_for_the_old_lease_keeps_the_replacement_credential(self):
        self.credentials.issue("builder_write_credential", "T-MOCK-BASIC", "L2")
        current = self.credentials.entry("builder_write_credential", "T-MOCK-BASIC")
        self.credentials.revoke("builder_write_credential", "T-MOCK-BASIC", "L1")
        self.assertEqual(self.credentials.entry("builder_write_credential", "T-MOCK-BASIC"), current)
        with mock.patch.object(hook_pre_receive, "RV", str(self.path / "rv")):
            self.assertIsNone(hook_pre_receive.credential_state(current["token"])["revoked_ns"])

    def test_atomic_push_preserves_both_refs_when_one_update_is_denied(self):
        task_id = "T-MOCK-BASIC"
        self.credentials.issue("preserve_credential", task_id, "L1")
        env = {"RV_PUSH_CREDENTIAL": self.credentials.token("preserve_credential", task_id)}
        refs = ["refs/heads/task/T-MOCK-BASIC-a81", "refs/heads/task/T-MOCK-BASIC-a80"]
        base = self.git._git(["rev-parse", "HEAD^"]).stdout.strip()
        push = ["push", "--atomic", str(self.path), "--"]
        self.git._git(push + [f"{self.sha}:{ref}" for ref in refs], env=env)
        tree = self.git._git(["rev-parse", "HEAD^{tree}"]).stdout.strip()
        ahead = self.git._git(["commit-tree", tree, "-p", self.sha, "-m", "atomic fixture"]).stdout.strip()
        res = self.git._git(push + [f"{ahead}:{refs[0]}", f"+{base}:{refs[1]}"], env=env, check=False)
        self.assertNotEqual(res.returncode, 0, res.stderr)
        self.assertIn("non-fast-forward", res.stderr)
        remote_refs = remote.refs(self.path, self.home)
        self.assertEqual([remote_refs[ref] for ref in refs], [self.sha, self.sha])

    def test_invalid_refspec_never_reaches_git_or_the_remote(self):
        bad = [{"sha": s} for s in ("--receive-pack=/bin/sh", "--force", "+" + self.sha, self.sha[:39], self.sha + "0",
                                    "A" * 40, "", None, 40)]
        bad += [{"branch": b} for b in ("main", "task/T-MOCK-OTHER-a1", "task/T-MOCK-BASIC-a2", "--force",
                                        self.BRANCH + ":refs/heads/main", self.BRANCH + " --force", "", None)]
        refs_before, log_before = remote.refs(self.path, self.home), remote.push_log(self.path)
        for kw in bad:
            with self.subTest(kw=kw):
                with mock.patch.object(self.git, "_git", wraps=self.git._git) as spy:
                    with self.assertRaises(PushFailed):
                        self.push_remote.execute("push", "T-MOCK-BASIC", dict(self.request, **kw))
                self.assertEqual(self.pushes(spy), [])
        self.assertEqual(remote.refs(self.path, self.home), refs_before)
        self.assertEqual(remote.push_log(self.path), log_before)
        records = read_jsonl(self.layout.root / "remote_writes.jsonl")
        self.assertEqual(len(records), len(bad))
        self.assertTrue(all(r["executed"] is False and r["reason"] == "invalid_refspec" for r in records))

    def test_preserve_push_passes_the_option_separator_and_validates(self):
        branch = "task/T-MOCK-BASIC-a2"  # its own branch: the shared remote keeps the other tests' refs
        self.credentials.issue("preserve_credential", "T-MOCK-BASIC", "L1")
        with mock.patch.object(self.git, "_git", wraps=self.git._git) as spy:
            self.assertEqual(self.git.push(branch, self.sha), self.sha)
        self.assertEqual(self.pushes(spy), [["push", str(self.path), "--", f"{self.sha}:refs/heads/{branch}"]])
        last = self.decisions()[-1]
        self.assertEqual((last["decision"], last["reason"], last["client"]), ("accepted", "ok", "daemon-preserve"))
        for sha, b in (("--receive-pack=/bin/sh", branch), ("+" + self.sha, branch),
                       (self.sha[:39], branch), (self.sha, "main"), (self.sha, branch + ":refs/heads/main")):
            with self.subTest(sha=sha, branch=b):
                with mock.patch.object(self.git, "_git", wraps=self.git._git) as spy:
                    with self.assertRaises(PushFailed):
                        self.git.push(b, sha)
                self.assertEqual(spy.call_args_list, [])
        # a well-formed branch of another task passes the shape check (the task is derived from the branch); no
        # credential is issued for that task, so the push carries an empty token and the remote refuses it
        with mock.patch.object(self.git, "_git", wraps=self.git._git) as spy:
            with self.assertRaises(PushFailed):
                self.git.push("task/T-MOCK-OTHER-a1", self.sha)
        self.assertEqual(len(self.pushes(spy)), 1)
        last = self.decisions()[-1]
        self.assertEqual((last["decision"], last["reason"]), ("rejected", "permission_denied"))


class RunnerProbeFlock(unittest.TestCase):
    def test_replayed_grant_skips_runner_and_git_even_when_they_are_unavailable(self):
        from daemon.runner_verify.harness import BASIC, world

        with world() as w:
            w.init_task(BASIC).result
            w.grant(BASIC).result
            core = w.core()
            for state in ("leased", "building"):
                if state == "building":
                    msg = w.envelope_msg(w.latest_instruction(BASIC), "first_heartbeat")
                    self.assertTrue(core.submit_envelope(BASIC, msg["msg_type"], msg["envelope"])["accepted"])
                before, mark = w.task(BASIC), w.mark()
                with (mock.patch.object(core.ports.builders, "probed", side_effect=OSError("runner offline")) as probe,
                      mock.patch.object(core.ports.git, "base_sha", side_effect=CommitFailed()) as git):
                    out = core.handle_event({"event": "lease_granted", "task_id": BASIC,
                                             "payload": {"reason": "from_queue"}})
                self.assertEqual(out["noop"], "lease_granted_duplicate")
                self.assertEqual(w.task(BASIC), before)
                self.assertEqual([r.get("noop_event") for r in w.journal()[mark:]], ["lease_granted_duplicate"])
                probe.assert_not_called()
                git.assert_not_called()

    def slow_probe(self, w):
        from daemon.runner_verify.common import atomic_write_json, read_json

        script, started, release = [w.layout.root / name for name in ("probe.py", "probe.started", "probe.release")]
        script.write_text(
            "import pathlib, sys, time\n"
            "assert sys.argv[1:] == ['--version']\n"
            f"with pathlib.Path({str(started)!r}).open('a') as f:\n    f.write('probe\\n')\n"
            f"while not pathlib.Path({str(release)!r}).exists():\n    time.sleep(0.02)\n", encoding="utf-8")
        config = read_json(w.layout.config)
        builder = config["builders"][0]
        builder["probe"] = [sys.executable, str(script)]
        atomic_write_json(w.layout.config, config)
        return started, release, builder["name"]

    def test_a_blocked_version_probe_does_not_delay_heartbeats_in_other_processes(self):
        from daemon.runner_verify.harness import BASIC, OTHER, world

        with world() as w:
            w.init_task(BASIC).result
            w.grant(BASIC).result
            inst = w.latest_instruction(BASIC)
            first = w.envelope_msg(inst, "first_heartbeat")
            self.assertTrue(w.submit(BASIC, first["msg_type"], first["envelope"]).result["accepted"])
            w.init_task(OTHER).result

            started, release, builder = self.slow_probe(w)

            with w.daemon_async("grant", OTHER) as granting:
                try:
                    wait_for_file(self, started)
                    for _ in range(3):
                        w.advance(w.heartbeat_s())
                        heartbeat = w.envelope_msg(inst, "heartbeat")
                        out = w.submit(BASIC, "heartbeat", heartbeat["envelope"], timeout=3).result
                        self.assertTrue(out["accepted"], out)
                    w.tick(timeout=3).result
                    self.assertEqual(w.lease(BASIC)["status"], "active")
                    self.assertIsNone(granting.poll())
                finally:
                    release.touch()
                    out, err = granting.communicate(timeout=15)
            self.assertEqual(granting.returncode, 0, (out, err))
            self.assertEqual(w.lease(OTHER)["builder"], builder)
            self.assertEqual(started.read_text(encoding="utf-8").splitlines(), ["probe"])

    def test_the_http_server_handles_heartbeats_while_a_retry_probes_a_runner(self):
        import http.client
        from concurrent.futures import ThreadPoolExecutor
        from daemon.runner_verify.harness import BASIC, OTHER, world

        with world() as w:
            instructions = {}
            for task in (BASIC, OTHER):
                w.init_task(task).result
                w.grant(task).result
                inst = instructions[task] = w.latest_instruction(task)
                first = w.envelope_msg(inst, "first_heartbeat")
                self.assertTrue(w.submit(task, first["msg_type"], first["envelope"]).result["accepted"])
            started, release, _ = self.slow_probe(w)
            port_file = w.layout.root / "http_port"
            stop_file = w.layout.root / "http_stop"

            def post(message, timeout):
                conn = http.client.HTTPConnection("127.0.0.1", int(port_file.read_text()), timeout=timeout)
                try:
                    conn.request("POST", "/message", body=json.dumps(message))
                    return json.loads(conn.getresponse().read())["outcome"]
                finally:
                    conn.close()

            with w.daemon_async("serve", "--duration", "30") as server, ThreadPoolExecutor(2) as pool:
                try:
                    try:
                        wait_for_file(self, port_file)
                        result = w.envelope_msg(instructions[OTHER], "result")
                        retry = pool.submit(post, result, 15)
                        wait_for_file(self, started)
                        replay = pool.submit(post, result, 15)
                        for _ in range(3):
                            w.advance(w.heartbeat_s())
                            self.assertTrue(post(w.envelope_msg(instructions[BASIC], "heartbeat"), 3)["accepted"])
                        self.assertFalse(retry.done())
                    finally:
                        release.touch()
                    self.assertTrue(retry.result(timeout=5)["accepted"])
                    self.assertEqual(replay.result(timeout=5)["noop"], "late_envelope_rejected")
                finally:
                    stop_file.touch()
                    server.communicate(timeout=10)
            self.assertEqual(w.lease(OTHER)["lease_generation"], 2)


class LeaseCleanupFlock(unittest.TestCase):
    def test_lease_end_waiting_for_isolation_credentials_does_not_block_a_third_task(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        from daemon.core import DaemonCore, effects, handoff
        from daemon.runner_verify import adapters
        from daemon.runner_verify.harness import BASIC, HANDOFF, OTHER, world

        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
            rules_path = Path(tmp) / "rules.json"
            rules = json.loads(RULES.read_text(encoding="utf-8"))
            rules["concurrency"]["max_parallel_leases"] = 3
            rules_path.write_text(json.dumps(rules), encoding="utf-8")
            w = self.enterContext(world(rules=rules_path))
            instructions = {}
            for task in (BASIC, HANDOFF, OTHER):
                w.init_task(task).result
                self.assertTrue(w.grant(task).result["applied"])
                instr = instructions[task] = w.latest_instruction(task)
                msg = w.envelope_msg(instr, "first_heartbeat")
                self.assertTrue(w.submit(task, msg["msg_type"], msg["envelope"]).result["accepted"])
                self.assertTrue(w.daemon("issue-credential", task, "builder_write_credential", instr["lease_id"])
                                .result["issued"])
            isolator = w.core()
            ending = DaemonCore(w.rules, adapters.build_ports(w.layout))
            lease = w.lease(HANDOFF)
            def stage_handoff(d):
                t = d["tasks"][HANDOFF]
                t["task_state"]["state"] = "handoff"
                t["handoff_record"] = effects.new_handoff_record(isolator, HANDOFF, lease, "isolate", "none")

            w.tamper(stage_handoff)
            isolation_writing, release_isolation, end_waiting = (Event() for _ in range(3))
            persist = adapters.atomic_write_json
            mutate = ending.ports.credentials._mutate

            def pause_isolation(path, data):
                if path == isolator.ports.credentials.path and not isolation_writing.is_set():
                    isolation_writing.set()
                    self.assertTrue(release_isolation.wait(timeout=10))
                return persist(path, data)

            def observe_end_wait(task, fn):
                end_waiting.set()
                return mutate(task, fn)

            with (mock.patch.object(adapters, "atomic_write_json", side_effect=pause_isolation),
                  mock.patch.object(ending.ports.credentials, "_mutate", side_effect=observe_end_wait)):
                isolating = pool.submit(handoff.step_isolate, isolator, HANDOFF)
                try:
                    self.assertTrue(isolation_writing.wait(timeout=3))
                    cancelled = pool.submit(ending.handle_event, {"task_id": BASIC, "event": "owner_cancelled"})
                    self.assertTrue(end_waiting.wait(timeout=3))
                    self.assertFalse(cancelled.done())
                    for _ in range(3):
                        w.advance(w.heartbeat_s())
                        beat = w.envelope_msg(instructions[OTHER], "heartbeat")
                        self.assertTrue(w.submit(OTHER, beat["msg_type"], beat["envelope"], timeout=3)
                                        .result["accepted"])
                    self.assertEqual(w.lease(BASIC)["status"], "revoked")
                    self.assertFalse(isolating.done())
                finally:
                    release_isolation.set()
                self.assertEqual(isolating.result(timeout=5), handoff.HANDLED)
                self.assertTrue(cancelled.result(timeout=5)["applied"])
            w.tick(timeout=3).result
            self.assertEqual(w.lease(OTHER)["status"], "active")
            self.assertFalse(w.snap().get("pending_lease_cleanup"))
            for task in (BASIC, HANDOFF):
                self.assertFalse(w.ports().credentials.is_active("builder_write_credential", task))


class CredentialLeaseFencing(unittest.TestCase):
    """Audit 6: a 7200 s credential cannot authorize a builder after its 3600 s lease expires, even without
    tick/restart/revoke. Exercise the actual credential issuer and pre-receive hook on a throwaway remote."""

    def setUp(self):
        from daemon.runner_verify.harness import BASIC, world
        self.task = BASIC
        self.w = self.enterContext(world())
        self.w.init_task(self.task).result
        self.w.grant(self.task).result
        self.instr = self.w.latest_instruction(self.task)
        self.assertTrue(self.issue()["issued"])
        self.token = self.w.ports().credentials.token("builder_write_credential", self.task)
        self.head = self.w.git(["rev-parse", "HEAD"]).stdout.strip()

    def issue(self, name="builder_write_credential"):
        return self.w.daemon("issue-credential", self.task, name, self.instr["lease_id"]).result

    def advance_head(self):
        tree = self.w.git(["rev-parse", "HEAD^{tree}"]).stdout.strip()
        self.head = self.w.git(["commit-tree", tree, "-p", self.head, "-m", "lease fencing fixture"]).stdout.strip()

    def push(self, token=None):
        self.advance_head()
        return self.w.git(["push", str(self.w.remote), "--", f"{self.head}:refs/heads/{self.instr['branch']}"],
                          check=False, env={"RV_PUSH_CREDENTIAL": token or self.token, "RV_PUSH_CLIENT": "builder"})

    def assert_rejected(self, reason, token=None):
        refs_before = self.w.remote_refs()
        result = self.push(token)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RV-REJECT " + reason, result.stderr)
        self.assertEqual(self.w.remote_refs(), refs_before)
        record = self.w.push_log()[-1]
        self.assertEqual((record["event"], record["decision"], record["reason"]),
                         ("pre_receive", "rejected", reason))

    def test_expiry_blocks_direct_push_without_daemon_cleanup(self):
        self.assertEqual(self.push().returncode, 0)
        self.w.advance(self.w.ttl() + 1)
        # The credential is still live on its independent real clock and the stored lease still says active.
        with mock.patch.object(hook_pre_receive, "RV", str(self.w.remote / "rv")):
            entry = hook_pre_receive.credential_state(self.token)
            self.assertGreater(entry["expires_ns"], hook_pre_receive.time.time_ns())
        self.assertEqual(self.w.lease(self.task)["status"], "active")
        self.assertTrue(self.w.ports().credentials.is_active("builder_write_credential", self.task))
        self.assert_rejected("lease_expired")

    def test_exact_expiry_boundary_is_rejected(self):
        expiry = self.w.lease(self.task)["expires_at"]
        ref = "refs/heads/" + self.instr["branch"]
        with mock.patch.object(hook_pre_receive, "RV", str(self.w.remote / "rv")):
            with mock.patch.object(hook_pre_receive.time, "time", return_value=expiry - 1):
                self.assertEqual(hook_pre_receive.decide(ref, self.token)[:2], ("accepted", "ok"))
            with mock.patch.object(hook_pre_receive.time, "time", return_value=expiry):
                self.assertEqual(hook_pre_receive.decide(ref, self.token)[:2], ("rejected", "lease_expired"))

    def test_ref_update_serializes_only_with_its_own_lease(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        from daemon.runner_verify.harness import OTHER

        started, release = pause_receive_hook(self, self.w.remote, self.w.layout.root,
                                              "reference-transaction", stage="prepared")
        self.w.init_task(OTHER).result
        self.w.grant(OTHER).result
        inst = self.w.latest_instruction(OTHER)
        first = self.w.envelope_msg(inst, "first_heartbeat")
        self.assertTrue(self.w.submit(OTHER, first["msg_type"], first["envelope"]).result["accepted"])
        refs_before = self.w.remote_refs()
        cancelling = Event()

        def cancel():
            cancelling.set()
            return self.w.event("owner_cancelled", self.task).result

        with ThreadPoolExecutor(2) as pool:
            push = pool.submit(self.push)
            try:
                wait_for_file(self, started)
                cancelled = pool.submit(cancel)
                self.assertTrue(cancelling.wait(timeout=3))
                first = self.w.envelope_msg(self.instr, "first_heartbeat")
                self.assertTrue(self.w.submit(self.task, first["msg_type"], first["envelope"],
                                              timeout=3).result["accepted"])
                for _ in range(3):
                    self.w.advance(self.w.heartbeat_s())
                    for instruction in (self.instr, inst):
                        heartbeat = self.w.envelope_msg(instruction, "heartbeat")
                        self.assertTrue(self.w.submit(instruction["task_id"], heartbeat["msg_type"],
                                                      heartbeat["envelope"], timeout=3).result["accepted"])
                self.w.tick(timeout=3).result
                self.assertFalse(cancelled.done())
                self.assertFalse(push.done())
                self.assertEqual(self.w.lease(self.task)["status"], "active")
                self.assertEqual(self.w.lease(OTHER)["status"], "active")
                self.assertEqual(self.w.remote_refs(), refs_before)
            finally:
                release.touch()
            self.assertEqual(push.result(timeout=5).returncode, 0)
            self.assertTrue(cancelled.result(timeout=5)["applied"])
        self.assertEqual(self.w.remote_refs()["refs/heads/" + self.instr["branch"]], self.head)
        self.assertEqual(self.w.lease(self.task)["status"], "revoked")

    def queue_fenced_push(self):
        msg = self.w.envelope_msg(self.instr, "push_requested", sha=self.head)
        msg["payload"] = msg.pop("envelope")
        self.w.queue_file(msg, name="push.json")
        return msg

    def test_waiting_expiry_rechecks_a_renewal_committed_during_the_ref_update(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        first = self.w.envelope_msg(self.instr, "first_heartbeat")
        self.assertTrue(self.w.submit(self.task, first["msg_type"], first["envelope"]).result["accepted"])
        started, release = pause_receive_hook(self, self.w.remote, self.w.layout.root,
                                              "reference-transaction", stage="prepared")
        core = self.w.core()
        expiring = Event()
        fence = core.ports.store.lease_fence

        def observe_expiry(task_id):
            expiring.set()
            return fence(task_id)

        with (mock.patch.object(core.ports.store, "lease_fence", side_effect=observe_expiry),
              ThreadPoolExecutor(2) as pool):
            push = pool.submit(self.push)
            try:
                wait_for_file(self, started)
                self.w.advance(2 * self.w.heartbeat_s() + 1)
                expiry_tick = pool.submit(core.tick)
                self.assertTrue(expiring.wait(timeout=3))
                self.assertFalse(expiry_tick.done())
                heartbeat = self.w.envelope_msg(self.instr, "heartbeat")
                self.assertTrue(self.w.submit(self.task, heartbeat["msg_type"], heartbeat["envelope"],
                                              timeout=3).result["accepted"])
                self.assertFalse(expiry_tick.done())
            finally:
                release.touch()
            self.assertEqual(push.result(timeout=5).returncode, 0)
            expiry_tick.result(timeout=5)
        self.assertEqual(self.w.lease(self.task)["status"], "active")
        self.assertEqual(self.w.state(self.task), "building")

    def test_receiver_rejection_after_lease_end_archives_an_r11_outcome(self):
        from concurrent.futures import ThreadPoolExecutor

        started, release = pause_receive_hook(self, self.w.remote, self.w.layout.root, "pre-receive")
        msg = self.queue_fenced_push()
        refs_before, mark = self.w.remote_refs(), self.w.mark()
        with ThreadPoolExecutor(1) as pool:
            draining = pool.submit(self.w.drain)
            try:
                wait_for_file(self, started)
                self.assertTrue(self.w.event("owner_cancelled", self.task, timeout=3).result["applied"])
            finally:
                release.touch()
            [done] = draining.result(timeout=5).result
        self.assertTrue(done["ok"], done)
        self.assertEqual((done["outcome"]["noop"], done["outcome"]["return_code"], done["outcome"]["written"]),
                         ("late_envelope_rejected", "R-11", False))
        last = self.w.push_log()[-1]
        self.assertEqual((last["event"], last["decision"], last["reason"]),
                         ("ref_commit", "rejected", "credential_revoked"))
        self.assertEqual(self.w.remote_refs(), refs_before)
        journal = self.w.journal()[mark:]
        self.assertEqual([r["envelope_id"] for r in journal if r.get("noop_event") == "late_envelope_rejected"],
                         [msg["payload"]["envelope_id"]])
        self.assertFalse(any(r.get("id") == "execute_write" for r in journal))
        self.assertEqual(self.w.event("push_requested", self.task, msg["payload"]).result["noop"],
                         "envelope_duplicate_delivery")

    def test_receiver_expiry_rejection_records_r11_with_the_credential_still_active(self):
        self.assert_receiver_expiry_rejection("pre-receive")

    def test_prepared_ref_transaction_rejects_lease_expiry(self):
        self.assertEqual(self.push().returncode, 0)
        self.advance_head()
        self.assert_receiver_expiry_rejection("reference-transaction", stage="prepared")

    def assert_receiver_expiry_rejection(self, hook, stage=None):
        from concurrent.futures import ThreadPoolExecutor

        started, release = pause_receive_hook(self, self.w.remote, self.w.layout.root, hook, stage)
        msg = self.queue_fenced_push()
        refs_before, mark = self.w.remote_refs(), self.w.mark()
        push_mark = len(self.w.push_log())
        with ThreadPoolExecutor(1) as pool:
            draining = pool.submit(self.w.drain)
            try:
                wait_for_file(self, started)
                self.assertEqual(self.w.push_log()[-1]["decision"], "accepted")
                self.assertEqual(self.w.remote_refs(), refs_before)
                self.w.advance(self.w.ttl() + 1)
            finally:
                release.touch()
            [done] = draining.result(timeout=5).result
        self.assertEqual(self.w.remote_refs(), refs_before)
        self.assertTrue(done["ok"], done)
        self.assertEqual((done["outcome"]["noop"], done["outcome"]["return_code"], done["outcome"]["written"]),
                         ("late_envelope_rejected", "R-11", False))
        self.assertEqual(self.w.lease(self.task)["status"], "active")
        self.assertTrue(self.w.ports().credentials.is_active("builder_write_credential", self.task))
        ingress, rejection = self.w.push_log()[push_mark:]
        self.assertEqual((ingress["event"], rejection["event"], rejection["decision"], rejection["reason"]),
                         ("pre_receive", "ref_commit", "rejected", "lease_expired"))
        journal = self.w.journal()[mark:]
        self.assertEqual([r["envelope_id"] for r in journal if r.get("noop_event") == "late_envelope_rejected"],
                         [msg["payload"]["envelope_id"]])
        self.assertFalse(any(r.get("id") == "execute_write" for r in journal))

    def test_revoked_credential_of_a_live_lease_keeps_the_push_failure(self):
        remote.revoke_token(self.w.remote, token_sha(self.token))
        self.queue_fenced_push()
        mark = self.w.mark()
        [done] = self.w.drain().result
        self.assertFalse(done["ok"], done)
        self.assertEqual(done["error"], "PushFailed")
        self.assertFalse(any(r.get("noop_event") == "late_envelope_rejected" for r in self.w.journal()[mark:]))

    def test_credential_expiry_still_blocks_a_live_lease(self):
        ref = "refs/heads/" + self.instr["branch"]
        with mock.patch.object(hook_pre_receive, "RV", str(self.w.remote / "rv")):
            expiry = hook_pre_receive.credential_state(self.token)["expires_ns"]
            with mock.patch.object(hook_pre_receive.time, "time_ns", return_value=expiry):
                self.assertEqual(hook_pre_receive.decide(ref, self.token)[:2], ("rejected", "credential_expired"))

    def test_heartbeat_renewal_keeps_the_same_credential_usable(self):
        msg = self.w.envelope_msg(self.instr, "first_heartbeat")
        self.assertTrue(self.w.submit(self.task, msg["msg_type"], msg["envelope"]).result["accepted"])
        original_expiry = self.w.lease(self.task)["expires_at"]
        self.w.advance(self.w.ttl() - 10)
        msg = self.w.envelope_msg(self.instr, "heartbeat")
        self.assertTrue(self.w.submit(self.task, msg["msg_type"], msg["envelope"]).result["accepted"])
        self.assertGreater(self.w.lease(self.task)["expires_at"], original_expiry)
        self.w.advance(20)
        self.assertGreater(self.w.clock.now(), original_expiry)
        self.assertEqual(self.push().returncode, 0)
        self.w.advance(self.w.ttl())
        self.assert_rejected("lease_expired")

    def test_ended_and_replaced_leases_block_unrevoked_credentials(self):
        original = self.w.lease(self.task)
        for status in ("expired", "revoked", "returned"):
            with self.subTest(status=status):
                self.w.tamper(lambda d: d["tasks"][self.task]["lease_record"].update(status=status))
                self.assert_rejected("lease_not_current_or_not_active")
        self.w.tamper(lambda d: d["tasks"][self.task].update(
            lease_record=dict(original, lease_id="replacement-lease", status="active")))
        self.assert_rejected("lease_not_current_or_not_active")

    def test_missing_or_malformed_authority_fails_closed(self):
        original = self.w.layout.store.read_bytes()
        for content in (None, b"{", b"null", b'{"tasks": {}}',
                        b'{"tasks": {"T-MOCK-BASIC": {"lease_record": null}}}'):
            with self.subTest(content=content):
                if content is None:
                    self.w.layout.store.unlink()
                else:
                    self.w.layout.store.write_bytes(content)
                self.assert_rejected("lease_unavailable")
                self.w.layout.store.write_bytes(original)
        for content in ("{", "null", '{"offset": "NaN"}'):
            with self.subTest(clock=content):
                self.w.layout.clock.write_text(content, encoding="utf-8")
                self.assert_rejected("lease_unavailable")

    def test_malformed_lease_expiry_fails_closed(self):
        for expiry in (None, "future", True, float("nan"), float("inf")):
            with self.subTest(expiry=expiry):
                self.w.tamper(lambda d: d["tasks"][self.task]["lease_record"].update(expires_at=expiry))
                self.assert_rejected("lease_unavailable")

    def test_unbound_builder_credential_fails_closed(self):
        remote.register_token(self.w.remote, token_sha("unbound-fixture"), "builder_write_credential",
                              self.task, self.instr["lease_id"], 7200)
        self.assert_rejected("lease_unavailable", "unbound-fixture")

    def test_expired_lease_cannot_obtain_or_replace_builder_credentials(self):
        self.w.advance(self.w.ttl() + 1)
        before = self.w.cred_log()
        for name in ("builder_write_credential", "builder_token"):
            with self.subTest(name=name):
                self.assertEqual(self.issue(name), {"issued": False, "reason": "lease_expired"})
        self.assertEqual(self.w.cred_log(), before)

    def test_daemon_preserve_credential_can_write_after_lease_expiry(self):
        self.w.advance(self.w.ttl() + 1)
        self.w.ports().credentials.issue("preserve_credential", self.task, self.instr["lease_id"])
        token = self.w.ports().credentials.token("preserve_credential", self.task)
        self.assertEqual(self.push(token).returncode, 0)
        remote.revoke_token(self.w.remote, token_sha(token))
        self.assert_rejected("credential_revoked", token)

    def test_committed_cleanup_fences_preserve_writes_and_restarts_after_a_crash(self):
        credentials = self.w.ports().credentials
        credentials.issue("preserve_credential", self.task, self.instr["lease_id"])
        preserve = credentials.token("preserve_credential", self.task)
        self.w.tamper(lambda d: d["tasks"][self.task].update(outbox=[]))
        self.assertTrue(self.w.restart(die_at=["lease_cleanup:committed"]).killed)
        self.assertEqual(self.w.lease(self.task)["status"], "revoked")
        self.assertTrue(credentials.is_active("builder_write_credential", self.task))
        self.assertTrue(credentials.is_active("preserve_credential", self.task))
        self.assert_rejected("credential_revoked", preserve)
        self.w.restart().result
        self.assertFalse(self.w.snap().get("pending_lease_cleanup"))
        self.assertFalse(credentials.is_active("builder_write_credential", self.task))
        self.assertFalse(credentials.is_active("preserve_credential", self.task))


class StatusRules(unittest.TestCase):
    def test_429_is_a_usage_limit_only_through_the_status_channel(self):
        self.assertEqual(cli_probe.signals_from_stream([{"error_status": 429}], {"api_error_status": 429}), ["usage_limit"])
        self.assertEqual(cli_probe.signals_from_stream([], {"api_error_status": None}), [])

    def test_service_unavailable_needs_three_in_a_row(self):
        two = [{"error_status": 503}, {"error_status": 503}]
        three = two + [{"error_status": 503}]
        self.assertEqual(cli_probe.signals_from_stream(two, {"api_error_status": None}), [])
        self.assertEqual(cli_probe.signals_from_stream(three, {"api_error_status": None}), ["service_unavailable"])
        self.assertEqual(cli_probe.signals_from_stream([{"error_status": 503}, {"error_status": 429}, {"error_status": 503}], None), ["usage_limit"])

    def test_auth_failure(self):
        self.assertEqual(cli_probe.signals_from_stream([{"error_status": 401}], {"api_error_status": 401}), ["auth_failure"])

    def test_exit_codes_enter_the_profile_only_if_unique_to_the_situation(self):
        same = {"429": [{"rc": 1}], "503": [{"rc": 1}], "401": [{"rc": 1}], "ok": [{"rc": 0}]}
        row = cli_probe.exit_code_row(same)
        self.assertEqual((row["limit_exit_codes"], row["unavailable_exit_codes"], row["confirmed"]), ([], [], False))
        split = {"429": [{"rc": 75}], "503": [{"rc": 69}], "500": [{"rc": 69}], "401": [{"rc": 1}], "ok": [{"rc": 0}]}
        row = cli_probe.exit_code_row(split)
        self.assertEqual((row["limit_exit_codes"], row["unavailable_exit_codes"], row["confirmed"]), ([75], [69], True))
        overlap = {"429": [{"rc": 2}], "401": [{"rc": 2}], "503": [{"rc": 3}], "ok": [{"rc": 0}]}
        self.assertEqual(cli_probe.exit_code_row(overlap)["limit_exit_codes"], [])

    def test_stream_parser_keeps_only_structured_fields(self):
        text = "\n".join([json.dumps({"type": "system", "subtype": "init", "model": "SHOULD-NOT-BE-KEPT", "session_id": "S"}),
                          json.dumps({"type": "system", "subtype": "api_retry", "attempt": 1, "error_status": 429, "error": "rate_limit"}),
                          json.dumps({"type": "result", "is_error": True, "api_error_status": 429, "terminal_reason": "api_error",
                                      "usage": {"input_tokens": 3, "output_tokens": 4}, "total_cost_usd": 0.5})])
        parsed = cli_probe.parse_stream(text)
        self.assertNotIn("SHOULD-NOT-BE-KEPT", json.dumps(parsed))
        self.assertEqual(parsed["retries"][0]["error_status"], 429)
        self.assertEqual(parsed["result"]["api_error_status"], 429)

    def test_every_cli_target_without_a_proxy_path_says_why(self):
        for t in cli_probe.TARGETS:
            if not t["proxy"]:
                self.assertTrue(t["unconfirmed_reason"], t["id"])


class ProxyTests(unittest.TestCase):
    def test_modes_and_metering(self):
        import http.client
        px = ProviderProxy("429").start()
        try:
            host, port = px.url.replace("http://", "").split(":")
            def post():
                conn = http.client.HTTPConnection(host, int(port), timeout=5)
                try:
                    conn.request("POST", "/v1/messages", json.dumps({"messages": [{"role": "user", "content": "hello"}]}))
                    return conn.getresponse().status
                finally:
                    conn.close()

            self.assertEqual(post(), 429)
            px.set_mode("ok")
            self.assertEqual(post(), 200)
            self.assertEqual([c["status"] for c in px.message_calls()], [429, 200])
            self.assertGreater(px.message_calls()[1]["tokens_in"], 0)
        finally:
            px.stop()


class DrainGuardWait(unittest.TestCase):
    """audit2-daemon-guard-fail-partial-commit: an envelope the core did not take because a lease guard waits
    (issue_lease.on_guard_wait) stays pending, so the next drain delivers it again."""

    def test_a_waiting_envelope_is_delivered_again(self):
        from types import SimpleNamespace
        from daemon.runner_verify import daemon_main
        class Core:
            rules = Rules(json.loads(RULES.read_text(encoding="utf-8")))
            guard_wait = rules.get("core_contract.operations.issue_lease.on_guard_wait")
            ports = SimpleNamespace(faults=SimpleNamespace(check=lambda point: None))
            waiting = True

            def submit_envelope(self, task_id, kind, envelope):
                if self.waiting and envelope["envelope_id"] == "WAIT":
                    return {"accepted": False, "applied": False, "transition": None,
                            "reason": self.guard_wait["result"]}
                return {"accepted": True, "transition": ("building", "pr_open", "result_pr_opened")}

        with tempfile.TemporaryDirectory() as tmp:
            layout = Layout(tmp).make()
            for name, eid in (("1.json", "WAIT"), ("2.json", "TAKEN")):
                (layout.daemon_inbox / name).write_text(json.dumps(
                    {"msg_type": "result", "task_id": "T", "envelope": {"envelope_id": eid}}), encoding="utf-8")
            core = Core()
            done = daemon_main.op_drain(layout, core, None)
            self.assertEqual([(r["name"], r["outcome"]["accepted"]) for r in done], [("1.json", False), ("2.json", True)])
            self.assertEqual(sorted(p.name for p in layout.daemon_inflight.iterdir()), ["1.json"])
            self.assertEqual(sorted(p.name for p in layout.daemon_done.iterdir()), ["2.json", "2.json.out"])

            core.waiting = False
            retried, = daemon_main.op_drain(layout, core, None)
            self.assertEqual((retried["name"], retried["outcome"]["accepted"]), ("1.json", True))
            self.assertFalse(list(layout.daemon_inflight.iterdir()))

    def test_stale_failed_tests_report_is_rejected_without_probes_or_base_sha(self):
        from daemon.core import DaemonCore
        from daemon.runner_verify import daemon_main
        from daemon.runner_verify.harness import BASIC, world

        with world() as w:
            w.init_task(BASIC).result
            w.grant(BASIC).result
            instr = w.latest_instruction(BASIC)
            first = w.envelope_msg(instr, "first_heartbeat")
            self.assertTrue(w.submit(BASIC, first["msg_type"], first["envelope"]).result["accepted"])
            old = w.envelope_msg(instr, "result", status="failed_tests")
            retry = w.envelope_msg(instr, "result", status="failed_tests")
            self.assertTrue(w.submit(BASIC, retry["msg_type"], retry["envelope"]).result["accepted"])
            self.assertEqual(w.lease(BASIC)["lease_generation"], instr["lease_generation"] + 1)
            w.queue_file(old, name="stale.json")
            core = DaemonCore(w.rules, w.ports())

            with (mock.patch.object(core.ports.builders, "probed", side_effect=OSError("runner offline")) as probe,
                  mock.patch.object(core.ports.git, "base_sha", side_effect=OSError("Git offline")) as git):
                [done] = daemon_main.op_drain(w.layout, core, None)
            self.assertTrue(done["ok"], done)
            self.assertEqual((done["outcome"]["noop"], done["outcome"]["return_code"]),
                             ("late_envelope_rejected", "R-11"))
            self.assertEqual(json.loads((w.layout.daemon_done / "stale.json.out").read_text()), done)
            probe.assert_not_called()
            git.assert_not_called()


class DrainPoisonMessage(unittest.TestCase):
    """audit6-daemon-drain-poison-message: one inbox file failing with an exception outside the old catch list
    (a PushFailed, a timeout, `"envelope": "x"`) stopped the whole drain, so every later file stayed undelivered
    until leases expired. Any failing message is now quarantined — moved to daemon_done with an ok:False record,
    the original file preserved — and the drain delivers the rest. Unparseable JSON is quarantined too instead of
    staying in the inbox forever."""

    def _run_drain(self, files, exc):
        """files: [(name, message-or-raw-text)]; the fake core raises exc for envelope_id POISON."""
        from types import SimpleNamespace
        from daemon.runner_verify import daemon_main

        class Core:
            rules = Rules(json.loads(RULES.read_text(encoding="utf-8")))
            guard_wait = {"result": "guard_wait"}
            ports = SimpleNamespace(faults=SimpleNamespace(check=lambda point: None))

            def submit_envelope(self, task_id, kind, envelope):
                if envelope.get("envelope_id") == "POISON":
                    raise exc
                if envelope.get("envelope_id") == "WAIT":
                    return {"accepted": False, "reason": "guard_wait"}
                return {"accepted": True}

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        layout = Layout(tmp.name).make()
        for name, msg in files:
            text = msg if isinstance(msg, str) else json.dumps(msg)
            (layout.daemon_inbox / name).write_text(text, encoding="utf-8")
        return layout, daemon_main.op_drain(layout, Core(), None)

    def test_any_exception_quarantines_the_file_and_the_drain_continues(self):
        from daemon.core.ports import PushFailed
        good = {"msg_type": "heartbeat", "task_id": "T", "envelope": {"envelope_id": "GOOD"}}
        poison = {"msg_type": "heartbeat", "task_id": "T", "envelope": {"envelope_id": "POISON"}}
        for exc in (PushFailed("network"), TimeoutError("git push timed out"),
                    subprocess.TimeoutExpired(["git", "push"], timeout=120),
                    AttributeError("'str' object has no attribute 'get'"), TypeError("string indices must be integers")):
            with self.subTest(exc=type(exc).__name__):
                layout, done = self._run_drain([("1.json", good), ("2.json", poison), ("3.json", good)], exc)
                self.assertEqual([(r["name"], r["ok"]) for r in done],
                                 [("1.json", True), ("2.json", False), ("3.json", True)])
                self.assertEqual(done[1]["error"], type(exc).__name__)
                self.assertIn(str(exc)[:300], done[1]["msg"])
                self.assertEqual(list(layout.daemon_inbox.iterdir()), [], "the drain emptied the inbox")
                self.assertEqual(sorted(p.name for p in layout.daemon_done.iterdir()),
                                 ["1.json", "1.json.out", "2.json", "2.json.out", "3.json", "3.json.out"])
                out = json.loads((layout.daemon_done / "2.json.out").read_text(encoding="utf-8"))
                self.assertEqual((out["ok"], out["error"]), (False, type(exc).__name__))
                self.assertEqual((layout.daemon_done / "2.json").read_text(encoding="utf-8"), json.dumps(poison),
                                 "the quarantined original is preserved for inspection")

    def test_unparseable_json_is_quarantined_not_left_in_the_inbox(self):
        good = {"msg_type": "heartbeat", "task_id": "T", "envelope": {"envelope_id": "GOOD"}}
        layout, done = self._run_drain([("1.json", "{not json"), ("2.json", good)], None)
        self.assertEqual([(r["name"], r["ok"]) for r in done], [("1.json", False), ("2.json", True)])
        self.assertEqual(done[0]["error"], "JSONDecodeError")
        self.assertEqual(list(layout.daemon_inbox.iterdir()), [])
        self.assertEqual((layout.daemon_done / "1.json").read_text(encoding="utf-8"), "{not json")

    def test_a_poison_file_does_not_disturb_guard_wait_redelivery(self):
        from daemon.core.ports import PushFailed
        wait = {"msg_type": "heartbeat", "task_id": "T", "envelope": {"envelope_id": "WAIT"}}
        poison = {"msg_type": "heartbeat", "task_id": "T", "envelope": {"envelope_id": "POISON"}}
        good = {"msg_type": "heartbeat", "task_id": "T", "envelope": {"envelope_id": "GOOD"}}
        layout, done = self._run_drain([("1.json", wait), ("2.json", poison), ("3.json", good)], PushFailed("network"))
        self.assertEqual([(r["name"], r["ok"]) for r in done],
                         [("1.json", True), ("2.json", False), ("3.json", True)])
        self.assertEqual([p.name for p in layout.daemon_inflight.iterdir()], ["1.json"],
                         "the waiting envelope remains pending for the next drain")

    def test_real_drain_quarantines_poison_and_delivers_the_rest(self):
        """The real daemon process over the real adapters: `"envelope": "x"` raises AttributeError in the core,
        an unissued credential makes the remote adapter raise PushFailed, bad JSON never parses — and the valid
        heartbeat after them is still accepted (leased→building) in the same drain."""
        from daemon.runner_verify.harness import BASIC
        with Ctx().world() as w:
            self.assertTrue(w.init_task(BASIC).ok)
            self.assertTrue(w.grant(BASIC).ok)
            lease = w.lease(BASIC)
            base = {"task_id": BASIC, "lease_id": lease["lease_id"],
                    "lease_generation": lease["lease_generation"], "fencing_token": lease["fencing_token"]}
            w.queue_file({"msg_type": "heartbeat", "task_id": BASIC, "envelope": "x"}, name="1-poison-envelope.json")
            (w.layout.daemon_inbox / "2-poison-json.json").write_text("{not json", encoding="utf-8")
            w.queue_file({"msg_type": "push_requested", "task_id": BASIC,
                          "payload": dict(base, envelope_id="POISON-PUSH", sha="0" * 40)}, name="3-poison-push.json")
            w.queue_file({"msg_type": "first_heartbeat", "task_id": BASIC,
                          "envelope": dict(base, envelope_id="GOOD-HB", at=w.clock.now())}, name="4-good.json")
            res = w.drain()
            self.assertTrue(res.ok, res.payload or res.stderr)
            done = res.result
            self.assertEqual([r["name"] for r in done],
                             ["1-poison-envelope.json", "2-poison-json.json", "3-poison-push.json", "4-good.json"])
            self.assertEqual([r["ok"] for r in done], [False, False, False, True])
            self.assertEqual([r["error"] for r in done[:3]], ["AttributeError", "JSONDecodeError", "PushFailed"])
            self.assertTrue(done[3]["outcome"]["accepted"])
            self.assertEqual(w.state(BASIC), "building", "the heartbeat after the poison files still moved the task")
            self.assertEqual(list(w.layout.daemon_inbox.glob("*.json")), [])
            for r in done[:3]:
                out = json.loads((w.layout.daemon_done / (r["name"] + ".out")).read_text(encoding="utf-8"))
                self.assertEqual((out["ok"], out["error"]), (False, r["error"]))
                self.assertTrue((w.layout.daemon_done / r["name"]).exists(), "the original is preserved")

    def test_real_drain_archives_bad_json_and_non_objects_only_once(self):
        from daemon.runner_verify.harness import BASIC

        invalid = [(b"{not json", "JSONDecodeError"), (b"\xff", "UnicodeDecodeError")]
        invalid += [(json.dumps(value).encode("utf-8"), "TypeError")
                    for value in (None, False, 1, 1.5, "heartbeat", [{"msg_type": "heartbeat"}])]
        with Ctx().world() as w:
            self.assertTrue(w.init_task(BASIC).ok)
            self.assertTrue(w.grant(BASIC).ok)
            lease = w.lease(BASIC)
            files = {}
            for i, (raw, error) in enumerate(invalid):
                name = f"{i:02d}-invalid.json"
                files[name] = raw, error
                (w.layout.daemon_inbox / name).write_bytes(raw)
            good = w.queue_file({"msg_type": "first_heartbeat", "task_id": BASIC, "envelope": {
                "task_id": BASIC, "envelope_id": "AFTER-INVALID", "lease_id": lease["lease_id"],
                "lease_generation": lease["lease_generation"], "fencing_token": lease["fencing_token"],
                "at": w.clock.now(),
            }}, name="99-good.json")

            drained = w.drain()
            self.assertTrue(drained.ok, drained.payload or drained.stderr)
            self.assertEqual([r["name"] for r in drained.result], [*files, good])
            for result in drained.result[:-1]:
                name = result["name"]
                raw, error = files[name]
                with self.subTest(name=name, error=error):
                    self.assertEqual((result["ok"], result["error"]), (False, error))
                    self.assertEqual((w.layout.daemon_done / name).read_bytes(), raw)
                    record = (w.layout.daemon_done / f"{name}.out").read_text(encoding="utf-8")
                    self.assertEqual(json.loads(record), result)
                    if error == "TypeError":
                        self.assertEqual(result["msg"], "inbox message must be a JSON object")
            self.assertTrue(drained.result[-1]["outcome"]["accepted"])
            self.assertEqual(w.state(BASIC), "building")
            self.assertEqual(list(w.layout.daemon_inbox.iterdir()), [])
            self.assertEqual(w.drain().result, [])

    def test_real_drain_quarantines_poison_at_the_filename_limit(self):
        from daemon.runner_verify.harness import BASIC

        with Ctx().world() as w:
            self.assertTrue(w.init_task(BASIC).ok)
            self.assertTrue(w.grant(BASIC).ok)
            lease = w.lease(BASIC)
            limit = os.pathconf(w.layout.daemon_inbox, "PC_NAME_MAX")
            repeated, padding = divmod(limit - len("2-.json"), len(os.fsencode("한")))
            files = {
                "1-" + "x" * (limit - len("1-.json")) + ".json": (b"{not json", "JSONDecodeError"),
                "2-" + "한" * repeated + "x" * padding + ".json": (b"[]", "TypeError"),
            }
            for name, (raw, _) in files.items():
                self.assertEqual(len(os.fsencode(name)), limit)
                (w.layout.daemon_inbox / name).write_bytes(raw)
            good = w.queue_file({"msg_type": "first_heartbeat", "task_id": BASIC, "envelope": {
                "task_id": BASIC, "envelope_id": "AFTER-LONG-NAMES", "lease_id": lease["lease_id"],
                "lease_generation": lease["lease_generation"], "fencing_token": lease["fencing_token"],
                "at": w.clock.now(),
            }}, name="3-good.json")

            drained = w.drain()
            self.assertTrue(drained.ok, drained.payload or drained.stderr)
            self.assertEqual([r["name"] for r in drained.result], [*files, good])
            for result in drained.result[:-1]:
                name = result["name"]
                raw, error = files[name]
                self.assertEqual((result["ok"], result["error"]), (False, error))
                archived = w.layout.daemon_done / name
                self.assertEqual(archived.read_bytes(), raw)
                self.assertEqual(json.loads(archived.with_suffix(".log").read_text(encoding="utf-8")), result)
            self.assertTrue(drained.result[-1]["outcome"]["accepted"])
            self.assertEqual(w.state(BASIC), "building")
            self.assertEqual(list(w.layout.daemon_inbox.iterdir()), [])
            self.assertEqual(w.drain().result, [])

    def test_an_inbox_error_can_be_recorded_and_printed_with_escaped_unicode(self):
        from daemon.runner_verify.harness import BASIC

        with Ctx().world() as w:
            self.assertTrue(w.init_task(BASIC).ok)
            kind = "invalid\ud800\u2028message"
            name = w.queue_file({"msg_type": kind, "task_id": BASIC, "envelope": {}}, name="invalid-unicode.json")
            raw = (w.layout.daemon_inbox / name).read_bytes()

            drained = w.drain()
            self.assertTrue(drained.ok, drained.payload or drained.stderr)
            self.assertEqual(len(drained.stdout.splitlines()), 1)
            result, = drained.result
            self.assertEqual((result["ok"], result["error"]), (False, "SpecGap"))
            self.assertIn(kind, result["msg"])
            self.assertEqual((w.layout.daemon_done / name).read_bytes(), raw)
            record = (w.layout.daemon_done / f"{name}.out").read_text(encoding="utf-8")
            self.assertEqual(json.loads(record), result)
            self.assertEqual(w.drain().result, [])

    def test_an_unexpected_operation_failure_still_answers_rv_result(self):
        """The top-level catch (the finding's second site): a failure outside the old catch list — here a missing
        config makes build_core raise TypeError — still prints the one RV_RESULT line the harness parses."""
        from daemon.runner_verify.harness import DAEMON_MAIN
        with tempfile.TemporaryDirectory() as tmp:
            Layout(tmp).make()  # no config.json
            res = subprocess.run([sys.executable, "-I", DAEMON_MAIN, "--state", tmp, "drain"],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 3)
            line = next(l for l in res.stdout.splitlines() if l.startswith("RV_RESULT "))
            payload = json.loads(line[len("RV_RESULT "):])
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["error"], "TypeError")
            self.assertIn("trace", payload)

    def test_http_delivery_answers_a_poison_message_and_keeps_serving(self):
        import http.client
        import time
        from daemon.runner_verify.common import read_jsonl
        from daemon.runner_verify.harness import BASIC
        with Ctx().world() as w:
            self.assertTrue(w.init_task(BASIC).ok)
            self.assertTrue(w.grant(BASIC).ok)
            lease = w.lease(BASIC)
            proc = w.daemon_async("serve", "--port", "0", "--duration", "30")
            try:
                port_file = w.layout.root / "http_port"
                deadline = time.time() + 10
                while not port_file.exists() and time.time() < deadline:
                    time.sleep(0.05)
                port = int(port_file.read_text(encoding="utf-8"))

                def post(body):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    try:
                        conn.request("POST", "/message", body)
                        resp = conn.getresponse()
                        return resp.status, json.loads(resp.read())
                    finally:
                        conn.close()

                status, res = post("{not json")
                self.assertEqual((status, res["ok"], res["error"]), (200, False, "JSONDecodeError"))
                status, res = post("[]")
                self.assertEqual((status, res["ok"], res["error"]), (200, False, "TypeError"))
                status, res = post(json.dumps({"msg_type": "heartbeat", "task_id": BASIC, "envelope": "x"}))
                self.assertEqual((status, res["ok"], res["error"]), (200, False, "AttributeError"))
                good = {"msg_type": "first_heartbeat", "task_id": BASIC,
                        "envelope": dict(envelope_id="HTTP-GOOD", task_id=BASIC, lease_id=lease["lease_id"],
                                         lease_generation=lease["lease_generation"],
                                         fencing_token=lease["fencing_token"], at=w.clock.now())}
                status, res = post(json.dumps(good))
                self.assertEqual((status, res["ok"]), (200, True))
                self.assertTrue(res["outcome"]["accepted"])
                log = read_jsonl(w.layout.root / "http_server.jsonl")
                self.assertEqual([e["res"]["ok"] for e in log], [False, False, False, True])
            finally:
                (w.layout.root / "http_stop").write_text("1", encoding="utf-8")
                proc.communicate(timeout=15)


class ReportLogic(unittest.TestCase):
    def test_scenario_status(self):
        cases = (
            ((), UNCONFIRMED),
            ((PASS,), PASS),
            ((UNCONFIRMED,), UNCONFIRMED),
            ((PASS, UNCONFIRMED), PARTIAL),
            ((GAP,), PARTIAL),
            ((PASS, GAP), PARTIAL),
            ((UNCONFIRMED, GAP), PARTIAL),
            ((PASS, UNCONFIRMED, GAP), PARTIAL),
            ((PASS, UNCONFIRMED, GAP, FAIL), FAIL),
        )
        for checks, expected in cases:
            with self.subTest(checks=checks):
                rep = Rep()
                record = {
                    PASS: lambda: rep.eq("matched", 1, 1),
                    FAIL: lambda: rep.eq("mismatch", 1, 2),
                    UNCONFIRMED: lambda: rep.unconfirmed("no measurement", "unavailable"),
                    GAP: lambda: rep.gap("specification gap", "differs from the text"),
                }
                for check in checks:
                    record[check]()
                self.assertEqual(rep.status(), expected)

    def test_a_failure_is_recorded_as_a_failure(self):
        def boom(rep, cx):
            rep.eq("before", 1, 1)
            raise RuntimeError("scenario cannot run")
        res = reporting.run_scenario(("RX", None, "t", boom, [], []), Ctx())
        self.assertEqual(res["status"], FAIL)
        self.assertIn("scenario cannot run", res["error"])

    def test_registry_covers_r1_to_r22_and_all_required_test_ids(self):
        self.assertEqual([e[0] for e in registry.SCENARIOS], [f"R{i}" for i in range(1, 23)])
        spec = next(t for t in json.loads(TASKS_JSON.read_text(encoding="utf-8"))["tasks"] if t["id"] == "T-OP-09")
        self.assertEqual(sorted(registry.REQUIRED_TEST_IDS), sorted(spec["required_test_ids"]))
        self.assertEqual({e[1] for e in registry.SCENARIOS if e[1]}, set(spec["required_test_ids"]))

    def test_spec_tests_name_the_runner_script(self):
        spec = next(t for t in json.loads(TASKS_JSON.read_text(encoding="utf-8"))["tasks"] if t["id"] == "T-OP-09")
        self.assertTrue(spec["tests"][0].startswith("bash tools/daemon/runner_verify/run.sh"))
        self.assertTrue(RUN_SH.exists())


class StaticChecks(unittest.TestCase):
    def test_all_static_checks_pass(self):
        for name, bad in static_checks.all_static(RULES):
            self.assertEqual(bad, [], name)

    def test_checks_can_fail(self):
        self.assertNotEqual(static_checks.no_leak_in_outputs('{"session_id": "x"}'), [])
        self.assertNotEqual(static_checks.no_leak_in_outputs("id 123e4567-e89b-12d3-a456-426614174000"), [])
        self.assertNotEqual(static_checks.no_model_identifiers(extra_texts=[("t", "model " + "son" + "net-9")]), [])
        self.assertNotEqual(static_checks.secrets_absent(RULES, extra_texts=[("t", "api" + "_key = '" + "x" * 20 + "'")]), [])
        self.assertNotEqual(static_checks.runner_profile_confirmed_only({"cli": {"limit_exit_codes": [1], "unavailable_exit_codes": [], "confirmed": False}}), [])
        self.assertEqual(static_checks.runner_profile_confirmed_only({"cli": {"limit_exit_codes": [], "unavailable_exit_codes": [], "confirmed": False}}), [])

    def test_secret_scan_static_check_uses_per_value_digest_context(self):
        digest, key = "c3" * 32, "b2" * 32
        self.assertEqual(static_checks.secrets_absent(
            RULES, extra_texts=[("digest", 'checksum = "' + digest + '"')]), [])
        self.assertNotEqual(static_checks.secrets_absent(
            RULES, extra_texts=[("mixed", json.dumps({"sha256": digest, "value": key}))]), [])

    def test_secret_scan_detects_dotted_sendgrid_json_and_accepts_40_char_result_paths(self):
        sg_json = secret_scan_preflight.corpus()["json-api-key-sendgrid"]
        self.assertEqual(
            static_checks.secrets_absent(RULES, extra_texts=[("sendgrid", sg_json)]),
            ["sendgrid: secret pattern match"],
        )
        for path in ("src/consumer/coverage/benefitdetailmodel.json", "src/consumer/coverage/BenefitDetailModel.json"):
            self.assertEqual(static_checks.secrets_absent(RULES, extra_texts=[("path", path)]), [])

    def test_secret_scan_detects_single_case_bare_aws_keys_in_static_checks_and_real_handoff(self):
        from daemon.runner_verify.harness import HANDOFF, rets, world
        from daemon.runner_verify.scn_fence import accepted_pushes
        cases = secret_scan_preflight.corpus()
        labels = (
            "bare-aws-secret-key-upper",
            "bare-aws-secret-key-upper-symbols",
            "bare-aws-secret-key-lower",
            "bare-aws-secret-key-lower-symbols",
            "bare-aws-secret-key-digits-symbols",
        )
        for label in labels:
            with self.subTest(case=label):
                self.assertEqual(
                    static_checks.secrets_absent(RULES, extra_texts=[(label, cases[label])]),
                    [f"{label}: secret pattern match"],
                )
        for label in ("bare-aws-secret-key-upper", "bare-aws-secret-key-lower"):
            with self.subTest(handoff=label):
                raw_key = cases[label]
                with world() as w:
                    go = str(w.layout.root / "go")
                    script = [
                        {"op": "write", "path": "src/key.txt", "content": raw_key + "\n"},
                        {"op": "wait_file", "path": go},
                        {"op": "switch_signal"},
                        {"op": "sleep", "s": 3600},
                    ]
                    _instr, a, _ = w.lease_to_building(HANDOFF, script)
                    w.wait_log(a, "write", count=1)
                    refs_before = w.remote_refs()
                    m = w.mark()
                    open(go, "w").close()
                    w.wait_log(a, "switch_signal")
                    w.drain().result
                    js = w.journal()[m:]
                    self.assertEqual((w.state(HANDOFF), rets(js)), ("returned", ["R-10"]))
                    self.assertEqual(w.remote_refs(), refs_before)
                    self.assertEqual(accepted_pushes(w), [])
                    self.assertNotIn(raw_key, json.dumps(w.journal()))

    def test_real_handoff_blocks_when_worktree_has_unreadable_directory(self):
        from daemon.runner_verify.harness import HANDOFF, world
        from daemon.runner_verify.scn_fence import accepted_pushes
        for label, mode, rel in (
            ("unreadable-000", 0o000, "private/work.txt"),
            ("nonsearch-444-nested", 0o444, "private/inner/work.txt"),
        ):
            with self.subTest(mode=label):
                with world() as w:
                    go = str(w.layout.root / "go")
                    script = [
                        {"op": "write", "path": "src/ok.txt", "content": "ok\n"},
                        {"op": "write", "path": rel, "content": "important work\n"},
                        {"op": "wait_file", "path": go},
                        {"op": "switch_signal"},
                        {"op": "sleep", "s": 3600},
                    ]
                    instr, a, _ = w.lease_to_building(HANDOFF, script)
                    w.wait_log(a, "write", count=2)
                    private_dir = Path(instr["worktree"]) / "private"
                    os.chmod(private_dir, mode)
                    refs_before = w.remote_refs()
                    m = w.mark()
                    open(go, "w").close()
                    w.wait_log(a, "switch_signal")
                    res = w.drain()
                    self.assertTrue(res.ok, res.stderr or res.payload)
                    t = w.task(HANDOFF)
                    hr = t["handoff_record"]
                    self.assertEqual(w.state(HANDOFF), "handoff_blocked")
                    self.assertEqual(hr["attempts"].get("quiescence_failed"), 4)
                    self.assertEqual(scn_handoff.commits_on(w, instr), 0)
                    self.assertEqual(w.remote_refs(), refs_before)
                    self.assertEqual(accepted_pushes(w), [])
                    self.assertTrue(hr["worktree_readonly"])
                    self.assertEqual(
                        sorted(hr["credentials_revoked"]),
                        ["builder_token", "builder_write_credential", "preserve_credential"],
                    )
                    self.assertEqual([e["args"]["reason"] for e in w.journal()[m:] if e.get("id") == "append_failure_log"],
                                     ["preserve_scan_failed"] * 4)

    def test_real_handoff_blocks_secret_removed_in_later_local_commit(self):
        from daemon.runner_verify.harness import HANDOFF, rets, world
        from daemon.runner_verify.scn_fence import accepted_pushes
        sg_json = secret_scan_preflight.corpus()["json-api-key-sendgrid"]
        raw_key = json.loads(sg_json)["api_key"]
        with world() as w:
            go = str(w.layout.root / "go")
            script = [
                {"op": "write", "path": "src/config.json", "content": sg_json + "\n"},
                {"op": "git_commit", "message": "commit credential"},
                {"op": "delete", "path": "src/config.json"},
                {"op": "git_commit", "message": "remove credential"},
                {"op": "wait_file", "path": go},
                {"op": "switch_signal"},
                {"op": "sleep", "s": 3600},
            ]
            instr, a, _ = w.lease_to_building(HANDOFF, script)
            w.wait_log(a, "git_commit", count=2)
            refs_before = w.remote_refs()
            m = w.mark()
            open(go, "w").close()
            w.wait_log(a, "switch_signal")
            w.drain().result
            js = w.journal()[m:]
            self.assertEqual((w.state(HANDOFF), rets(js)), ("returned", ["R-10"]))
            self.assertEqual(w.remote_refs(), refs_before)
            self.assertEqual(accepted_pushes(w), [])
            self.assertNotIn(raw_key, json.dumps(w.journal()))

    def test_secret_scan_checks_every_corpus_format_in_sources_fixtures_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, fixture = Path(tmp) / "example.py", Path(tmp) / "example.json"
            cases = secret_scan_preflight.corpus()
            source.write_text("\n".join(cases.values()), encoding="utf-8")
            with mock.patch.object(static_checks, "sources", return_value=[source]), \
                    mock.patch.object(static_checks, "fixtures", return_value=[fixture]):
                for label, value in cases.items():
                    with self.subTest(case=label):
                        serialized = json.dumps({"origin": "fixture", "fixture_only": True, "details": [value]})
                        fixture.write_text(serialized, encoding="utf-8")
                        self.assertEqual(static_checks.secrets_absent(RULES, extra_texts=[("report", serialized)]),
                                         [f"{name}: secret pattern match" for name in (source.name, fixture.name, "report")])

    def test_secret_scan_reports_unreadable_sources_and_continues(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing, invalid = Path(tmp) / "missing.py", Path(tmp) / "invalid.py"
            invalid.write_bytes(b"\xff")
            key = secret_scan_preflight.corpus()["github-oauth"]
            with mock.patch.object(static_checks, "sources", return_value=[missing, invalid]):
                self.assertEqual(static_checks.secrets_absent(RULES, extra_texts=[("report", key)]),
                                 ["missing.py: secret scan unreadable", "invalid.py: secret scan unreadable",
                                  "report: secret pattern match"])

    def test_all_static_reports_unreadable_inputs_and_scans_remaining_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing, invalid, fixture, missing_fixture = (Path(tmp) / name for name in (
                "missing.py", "invalid.py", "fixture.json", "missing.json"))
            invalid.write_bytes(b"\xff")
            fixture.write_text(json.dumps({"origin": "fixture", "fixture_only": True,
                                           "value": secret_scan_preflight.corpus()["json-api-key"]}), encoding="utf-8")
            with mock.patch.object(static_checks, "sources", return_value=static_checks.sources() + [missing]), \
                    mock.patch.object(static_checks, "test_sources", return_value=[invalid]), \
                    mock.patch.object(static_checks, "fixtures", return_value=[fixture, missing_fixture]):
                violations = [item for _, items in static_checks.all_static(RULES) for item in items]
            self.assertEqual(violations, ["missing.py: secret scan unreadable", "invalid.py: secret scan unreadable",
                                          "missing.json: secret scan unreadable", "fixture.json: secret pattern match"])

    def test_a_merge_function_would_be_caught(self):
        import ast
        tree = ast.parse("def merge_it():\n    pass\n")
        names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and "merge" in n.name.lower()]
        self.assertEqual(names, ["merge_it"])

    def test_the_tool_never_writes_outside_its_own_paths_by_construction(self):
        # nothing in the package opens a path under the repository root for writing except through the state directory
        for p in static_checks.sources():
            src = p.read_text(encoding="utf-8")
            self.assertNotRegex(src, r"open\([^)]*ROOT[^)]*['\"]w", p.name)


class Cli(unittest.TestCase):
    def run_without_remote(self, report, actual="public result", *, evidence=None):
        def scenario(rep, _cx):
            rep.eq("test result", "public result", actual)
            if evidence is not None:
                rep.evid("details", evidence)

        entry = ("R1", None, "reporting test", scenario, [], [])
        with mock.patch.object(reporting, "select", return_value=[entry]), \
                mock.patch.object(scn_handoff, "userns_available", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(["--report", str(report), "--no-cli", "--quiet"])

    def test_runner_writes_all_outputs_when_reporting_checks_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "runner_verify.json"
            digest = "b2" * 32
            evidence = {"sha256": digest, "items": [json.dumps({"api_key": "short"})]}
            self.assertEqual(self.run_without_remote(report, evidence=evidence), 0)
            self.assertEqual({p.name for p in report.parent.iterdir()}, {
                "RESULTS.md", "exit_code_table.md", "runner_verify.json", "runner_verify.log", "static_checks.log", "summary.json"})
            checks = json.loads(report.read_text(encoding="utf-8"))["static_checks"]
            self.assertTrue(all(not check["violations"] for check in checks))

    def test_runner_withholds_output_with_a_secret_and_records_safe_diagnostics(self):
        key = secret_scan_preflight.corpus()["github-oauth"]
        for target in ("scenario", "summary", "static diagnostics"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as tmp:
                report = Path(tmp) / "runner_verify.json"
                if target == "summary":
                    patch = mock.patch.object(reporting, "render_summary_json", return_value=[{"value": key}])
                elif target == "static diagnostics":
                    patch = mock.patch.object(static_checks, "all_static", return_value=[("test", [key])])
                else:
                    patch = contextlib.nullcontext()
                with patch, mock.patch.object(Path, "write_text", autospec=True, side_effect=Path.write_text) as writes:
                    self.assertEqual(self.run_without_remote(report, key if target == "scenario" else "public result"), 1)
                self.assertFalse(report.exists())
                self.assertTrue(all(key not in write.args[1] for write in writes.call_args_list))
                outputs = {write.args[0].name: write.args[1] for write in writes.call_args_list}
                self.assertTrue(set(outputs) <= {"static_checks.log"})
                if target != "static diagnostics":
                    self.assertIn("secret pattern match", outputs["static_checks.log"])
                    self.assertIn("summary.json" if target == "summary" else "runner_verify.log", outputs["static_checks.log"])

    def test_runner_withholds_quotes_escaped_by_json_serialization(self):
        snippet = secret_scan_preflight.corpus()["json-api-key"]
        for target, data in (("report", {"items": [snippet]}), ("report", {snippet: "detail"}),
                             ("summary.json", {"items": [snippet]})):
            with self.subTest(target=target, snippet_is_key=snippet in data), tempfile.TemporaryDirectory() as tmp:
                report = Path(tmp) / "runner_verify.json"
                summary = (mock.patch.object(reporting, "render_summary_json", return_value=[data])
                           if target == "summary.json" else contextlib.nullcontext())
                with summary, mock.patch.object(Path, "write_text", autospec=True) as writes:
                    self.assertEqual(self.run_without_remote(report, evidence=data if target == "report" else None), 1)
                writes.assert_called_once()
                path, logged = writes.call_args.args
                self.assertEqual(path.name, "static_checks.log")
                self.assertIn(f"{target}: secret pattern match", logged)
                self.assertNotIn(json.loads(snippet)["api_key"], logged)

    def test_runner_scans_the_final_json_after_adding_static_violations(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "runner_verify.json"
            pats, missing = secret_scan_preflight.check(RULES)
            # This test pattern matches a value only when serialized into the final JSON.
            pats.append(re.compile(r'"violations": \[\s+"SyntheticDiagnostic"'))
            with mock.patch.object(secret_scan_preflight, "check", return_value=(pats, missing)), \
                    mock.patch.object(static_checks, "all_static", return_value=[("test", ["SyntheticDiagnostic"])]), \
                    mock.patch.object(Path, "write_text") as writes:
                self.assertEqual(self.run_without_remote(report), 1)
            writes.assert_not_called()

    def test_runner_writes_a_report_for_unreadable_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            report, missing = Path(tmp) / "runner_verify.json", Path(tmp) / "missing.py"
            with mock.patch.object(static_checks, "sources", return_value=static_checks.sources() + [missing]):
                self.assertEqual(self.run_without_remote(report), 1)
            violations = [item for check in json.loads(report.read_text(encoding="utf-8"))["static_checks"]
                          for item in check["violations"]]
            self.assertEqual(violations, ["missing.py: secret scan unreadable"])
            self.assertIn(violations[0], (report.parent / "static_checks.log").read_text(encoding="utf-8"))

    def test_a_remote_url_is_refused_with_exit_code_2(self):
        with tempfile.TemporaryDirectory() as d:
            res = subprocess.run(["bash", str(RUN_SH), "--remote", "https://example.invalid/x.git", "--report", f"{d}/r.json"],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 2)
            self.assertIn("remote refused", res.stderr)

    def test_scenarios_end_to_end_write_every_output_file(self):
        with tempfile.TemporaryDirectory() as d:
            res = subprocess.run(["bash", str(RUN_SH), "--report", f"{d}/runner_verify.json", "--scenario", "R1,R19,R20", "--no-cli"],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            names = sorted(p.name for p in Path(d).iterdir())
            self.assertEqual(names, ["RESULTS.md", "exit_code_table.md", "runner_verify.json", "runner_verify.log", "static_checks.log", "summary.json"])
            report = json.loads((Path(d) / "runner_verify.json").read_text(encoding="utf-8"))
            self.assertEqual(report["target"]["tree_hash"], reporting.source_tree_hash(RULES, DEFAULT_TASKS))
            self.assert_report_logs_match(Path(d), report)
            self.assertEqual([(r["r"], r["status"]) for r in report["results"]],
                             [("R1", PARTIAL), ("R19", PASS), ("R20", PASS)])
            self.assertEqual(report["summary"]["status_counts"], {PASS: 2, FAIL: 0, PARTIAL: 1, UNCONFIRMED: 0})
            self.assertEqual(report["summary"]["gaps"], 1)
            self.assertEqual(report["required_test_ids"]["late-write-fenced"], [{"r": "R1", "status": PARTIAL}])
            r1 = report["results"][0]
            self.assertEqual([c["status"] for c in r1["checks"]].count(GAP), 1)
            self.assertEqual(len(r1["findings"]), 1)
            overview = (Path(d) / "RESULTS.md").read_text(encoding="utf-8")
            self.assertRegex(overview, r"\| R1 \|[^\n]+\*\*PARTIAL\*\* \| 14/15 \|")
            self.assertIn("PASS 2, FAIL 0, PARTIAL 1, UNCONFIRMED 0", overview)
            self.assertIn("- **GAP** R1", overview)
            log = (Path(d) / "runner_verify.log").read_text(encoding="utf-8")
            self.assertRegex(log, r"== R1 late-write-fenced:[^\n]+\[PARTIAL\]")
            self.assertIn("[GAP] R1", log)
            self.assertRegex(res.stdout, r"R1\s+late-write-fenced\s+PARTIAL")
            self.assertTrue(report["product_branch_check"]["refs_unchanged"])
            self.assertEqual(report["product_branch_check"]["merge_calls"], 0)
            self.assertIn("가동 승인이 아니다", report["vm_approval"])
            self.assertFalse(report["environment"]["vm_verified"])
            # the exit-code table keeps every CLI without a measured value as unconfirmed
            table = (Path(d) / "exit_code_table.md").read_text(encoding="utf-8")
            self.assertIn("미확인", table)

    def test_checked_in_result_files_are_consistent_with_their_report(self):
        archived_report = (ARCHIVE / "runner_verify.json").read_text(encoding="utf-8")
        report = json.loads(archived_report)
        self.assertEqual([r["r"] for r in report["results"]], [f"R{i}" for i in range(1, 23)])
        self.assertTrue(all(v != "not run" for v in report["required_test_ids"].values()))
        for profile in report["runner_profile"].values():
            if not profile["confirmed"]:
                self.assertEqual((profile["limit_exit_codes"], profile["unavailable_exit_codes"]), ([], []))
        self.assertEqual(static_checks.no_leak_in_outputs(archived_report), [])
        self.assertEqual(report["product_branch_check"]["merge_calls"], 0)
        self.assertTrue(report["product_branch_check"]["refs_unchanged"])
        self.assert_report_logs_match(ARCHIVE, report)

    def test_archived_evidence_is_bound_to_published_source(self):
        record = json.loads((CURRENT_EVIDENCE / "archive-2026-10-16.json").read_text(encoding="utf-8"))
        commit = record["published_source_commit"]
        self.assertRegex(commit, r"^[0-9a-f]{40}$")
        self.assertCountEqual(record["files_sha256"], ARCHIVE_FILES)
        for name in ARCHIVE_FILES:
            with self.subTest(file=name):
                self.assert_archived_file(record, ARCHIVE / name)

        report = json.loads((ARCHIVE / "runner_verify.json").read_text(encoding="utf-8"))
        self.assertEqual(report["target"]["parent_commit"], reporting.git_out("rev-parse", f"{commit}^"))
        rules, tasks = DEFAULT_RULES.relative_to(ROOT), DEFAULT_TASKS.relative_to(ROOT)
        snapshot = subprocess.check_output(["git", "archive", commit, "tools/daemon", str(rules), str(tasks)],
                                           cwd=ROOT)
        with tempfile.TemporaryDirectory() as directory, tarfile.open(fileobj=io.BytesIO(snapshot)) as archive:
            root = Path(directory)
            archive.extractall(root, filter="data")
            self.assertEqual(record["published_source_tree_sha256"],
                             reporting.source_tree_hash(root / rules, root / tasks, root=root))

    def assert_archived_file(self, record, path):
        commit = record["published_source_commit"]
        original = subprocess.check_output(["git", "show", f"{commit}:{path.relative_to(ROOT)}"], cwd=ROOT)
        self.assertEqual(record["files_sha256"][path.name], hashlib.sha256(original).hexdigest())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), record["files_sha256"][path.name],
                         f"{path.name} differs from the published archive")

    def test_archived_unittest_logs_reject_header_only_copies(self):
        record = json.loads((CURRENT_EVIDENCE / "archive-2026-10-16.json").read_text(encoding="utf-8"))
        for name in ("unittest.log", "unittest_T-OP-00.log", "unittest_tools_tests.log"):
            with self.subTest(file=name):
                path = ARCHIVE / name
                header = path.read_bytes().splitlines(keepends=True)[0]
                with mock.patch.object(Path, "read_bytes", return_value=header):
                    with self.assertRaisesRegex(AssertionError, "differs from the published archive"):
                        self.assert_archived_file(record, path)

    def test_historical_tools_unittest_excerpt_is_identified(self):
        record = json.loads((CURRENT_EVIDENCE / "archive-2026-10-16.json").read_text(encoding="utf-8"))
        excerpt = (ARCHIVE / TOOLS_UNITTEST_LOG).read_text(encoding="utf-8")
        named = len(re.findall(r"(?m)^test_\w+ \(", excerpt))
        reported = int(re.search(r"(?m)^Ran (\d+) tests in ", excerpt)[1])
        self.assertLess(named, reported)
        self.assertEqual(record["excerpts"], {
            TOOLS_UNITTEST_LOG: {"named_test_rows": named, "reported_test_count": reported},
        })

    def assert_report_logs_match(self, directory, report):
        for name, render in (("runner_verify.log", reporting.render_log),
                             ("static_checks.log", reporting.render_static_log)):
            with self.subTest(log=name):
                self.assertMultiLineEqual(
                    (directory / name).read_text(encoding="utf-8"), render(report),
                    f"{name} differs from the complete rendered report",
                )

    def test_current_evidence_matches_source_tree_and_log_bodies(self):
        report = json.loads((CURRENT_EVIDENCE / "runner_verify.json").read_text(encoding="utf-8"))
        self.assertRegex(report["target"]["parent_commit"], r"^[0-9a-f]{40}$")
        subprocess.run(["git", "cat-file", "-e", f"{report['target']['parent_commit']}^{{commit}}"], cwd=ROOT, check=True)
        self.assertEqual(report["target"]["tree_hash"], reporting.source_tree_hash(RULES, DEFAULT_TASKS),
                         "local runner evidence is stale; see tools/daemon/runner_verify/README.md")
        self.assert_report_logs_match(CURRENT_EVIDENCE, report)
        self.assert_replayed_observations(report, replayed_report())

    def assert_replayed_observations(self, report, fresh):
        self.assertEqual(report["target"]["tree_hash"], fresh["target"]["tree_hash"])
        self.assertEqual(report["summary"], fresh["summary"])
        for field in ("required_test_ids", "runner_profile"):
            self.assertEqual(report[field], fresh[field], field)
        comparable = []
        for capture in (report, fresh):
            capture_time = datetime.fromisoformat(capture["generated_at"]).timestamp()
            for result in capture["results"]:
                for check in result["checks"]:
                    if check["status"] == PASS:
                        self.assertEqual(check["actual"], check["expected"], check["name"])
            comparable.append({
                **capture,
                "target": {"tree_hash": capture["target"]["tree_hash"]},
                "generated_at": "<capture time>",
                "results": [comparable_scenario(result, capture_time) for result in capture["results"]],
            })
        recorded, observed = comparable
        self.assertMultiLineEqual(reporting.render_static_log(recorded), reporting.render_static_log(observed))
        self.assertMultiLineEqual(reporting.render_log(recorded), reporting.render_log(observed))
        for left, right in zip(recorded["results"], observed["results"], strict=True):
            for field in ("evidence", "findings"):
                self.assertEqual(left[field], right[field], f"{left['r']} {field}")
        for field in ("with_cli", "with_userns", "unshare_mount_namespace", "time_scale", "worlds", "remote_kind",
                      "vm_verified", "vm_note"):
            self.assertEqual(report["environment"][field], fresh["environment"][field], field)
        for field in ("refs_unchanged", "remotes_unchanged", "test_remote_pushes", "merge_calls",
                      "refs_applied_outside_task_branches"):
            self.assertEqual(report["product_branch_check"][field], fresh["product_branch_check"][field], field)
        self.assertEqual(report["vm_approval"], fresh["vm_approval"])

    def test_matching_logs_with_changed_observations_fail_replay(self):
        fresh = replayed_report()
        for kind in ("scenario", "static", "fixture tree hash", "R9 changed code", "R9 missing observation"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                changed = deepcopy(fresh)
                if kind == "scenario":
                    for row in changed["results"]:
                        row["checks"].clear()
                elif kind == "static":
                    changed["static_checks"].clear()
                elif kind == "fixture tree hash":
                    r14 = next(row for row in changed["results"] if row["r"] == "R14")
                    check = next(check for check in r14["checks"] if check["name"].startswith("기준: 변경 없는 작업 트리"))
                    self.assertRegex(check["actual"], r"^[0-9a-f]{40}$")
                    check["expected"] = check["actual"] = "f" * 40
                else:
                    r9 = next(row for row in changed["results"] if row["r"] == "R9")
                    check = next(check for check in r9["checks"] if check["name"].startswith("죽기 직전에 쓴 하트비트"))
                    self.assertEqual([row["return_code"] for row in check["actual"]], ["R-11"])
                    if kind == "R9 changed code":
                        check["expected"][0]["return_code"] = "R-99"
                        check["actual"][0]["return_code"] = "R-99"
                    else:
                        check["expected"].clear()
                        check["actual"].clear()
                path = Path(directory)
                (path / "runner_verify.log").write_text(reporting.render_log(changed), encoding="utf-8")
                (path / "static_checks.log").write_text(reporting.render_static_log(changed), encoding="utf-8")
                self.assert_report_logs_match(path, changed)
                with self.assertRaises(AssertionError):
                    self.assert_replayed_observations(changed, fresh)

    def test_no_cli_reports_only_used_components(self):
        report = replayed_report()
        self.assertFalse(report["environment"]["with_cli"])
        for row in report["results"]:
            if row["r"] in {"R6", "R7", "R9", "R10"}:
                with self.subTest(scenario=row["r"]):
                    self.assertTrue(any(check["status"] == UNCONFIRMED for check in row["checks"]))
                    self.assertNotRegex(" ".join(row["real_components"]), r"(?i)cli|프록시")
        self.assertEqual(report["results"][6]["real_components"], [])
        with mock.patch.object(cli_probe, "find") as find, mock.patch.object(cli_probe, "version") as version:
            reporting.run_scenario(registry.SCENARIOS[6], Ctx(with_cli=False))
        find.assert_not_called()
        version.assert_not_called()

    def test_source_tree_hash_tracks_changes_to_rules_tasks_and_executed_code(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = ["rules.json", "tasks.json", "tools/daemon/__init__.py", "tools/daemon/mock_adapters.py",
                      "tools/daemon/core/fencing.py", "tools/daemon/runner_verify/fixtures/standin_builders.json",
                      "tools/daemon/runner_verify/run.sh"]
            for name in inputs:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"original\n")
            rules, tasks = (root / name for name in inputs[:2])
            original = reporting.source_tree_hash(rules, tasks, root=root)
            for name in inputs:
                with self.subTest(input=name):
                    path = root / name
                    path.write_bytes(b"changed\n")
                    self.assertNotEqual(reporting.source_tree_hash(rules, tasks, root=root), original)
                    path.write_bytes(b"original\n")
            output = root / "tools/daemon/runner_verify/tests/__pycache__/runner.pyc"
            output.parent.mkdir(parents=True)
            output.write_bytes(b"ignored")
            self.assertEqual(reporting.source_tree_hash(rules, tasks, root=root), original)

    def test_input_change_during_capture_preserves_the_existing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            tasks = Path(directory) / "tasks.json"
            tasks.write_bytes(DEFAULT_TASKS.read_bytes())
            output = Path(directory) / "runner_verify.json"
            output.write_text("previous report\n", encoding="utf-8")

            def change_input(*args):
                tasks.write_bytes(tasks.read_bytes() + b"\n")
                return {}

            with mock.patch.object(reporting, "run_scenario", side_effect=change_input), \
                    mock.patch.object(sys, "stderr", new_callable=io.StringIO) as stderr:
                code = cli.main(["--tasks", str(tasks), "--report", str(output),
                                 "--scenario", "R1", "--no-cli", "--quiet"])
            self.assertEqual(code, 1)
            self.assertIn("inputs changed", stderr.getvalue())
            self.assertEqual(output.read_text(encoding="utf-8"), "previous report\n")
            self.assertFalse((output.parent / "runner_verify.log").exists())


# ================================================================ the scenarios
class ToolsUnittestSourceHash(unittest.TestCase):
    def test_hash_tracks_worktree_sources_and_ignores_its_own_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
            log = root / "tools/evidence/T-OP-09/audit9/unittest_tools_tests.log"
            inputs = [root / name for name in ("tools/tests/test_example.py", "docs/BLUEPRINT.md",
                      "tools/tests/evidence/audit1_independent_review_path/review_records.log",
                      "docs/vm_check/2026-10-16/runner_verify.json", "services/ai-gateway/README.md")]
            for path in (*inputs, log):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("original\n", encoding="utf-8")
            original = capture_tools_unittest.source_hash(root)
            log.write_text("new capture\n", encoding="utf-8")
            self.assertEqual(capture_tools_unittest.source_hash(root), original)
            for path in inputs:
                with self.subTest(input=path.relative_to(root)):
                    path.write_text("changed input\n", encoding="utf-8")
                    self.assertNotEqual(capture_tools_unittest.source_hash(root), original)
                    path.unlink()
                    self.assertNotEqual(capture_tools_unittest.source_hash(root), original)
                    path.write_text("original\n", encoding="utf-8")
                    self.assertEqual(capture_tools_unittest.source_hash(root), original)


class ToolsUnittestEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = subprocess.run(
            ["target/test-venv/bin/python", "-I", "tools/ci/capture_tools_unittest.py"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", timeout=600,
        )
        if run.returncode:
            raise AssertionError(f"tools unittest capture exited {run.returncode}\n{run.stderr}\n{run.stdout[-6000:]}")
        cls.replayed = run.stdout
        cls.published = (CURRENT_EVIDENCE / TOOLS_UNITTEST_LOG).read_text(encoding="utf-8")

    def assert_unittest_matches_replay(self, published):
        header, _, body = published.partition("\n")
        sha = re.fullmatch(r"# capture HEAD: ([0-9a-f]{40})", header)
        self.assertIsNotNone(sha, "tools unittest log must record its capture HEAD")
        subprocess.run(["git", "cat-file", "-e", sha[1] + "^{commit}"], cwd=ROOT, check=True)
        self.assertEqual(body.split("\n", 1)[0],
                         f"# tools unittest source sha256: {capture_tools_unittest.source_hash()}",
                         "tools unittest evidence source hash is stale")
        elapsed = r"(?m)^(Ran \d+ tests? in )\d+(?:\.\d+)?s$"
        observed = self.replayed.partition("\n")[2]
        self.assertMultiLineEqual(re.sub(elapsed, r"\1<elapsed>", body),
                                  re.sub(elapsed, r"\1<elapsed>", observed),
                                  "tools unittest evidence body differs from replay")

    def test_complete_tools_unittest_log_matches_replay(self):
        self.assert_unittest_matches_replay(self.published)

    def test_trimmed_tools_unittest_log_with_original_hash_and_summary_fails_replay(self):
        row = re.search(r"(?m)^test_[^\n]+ \.\.\. ok\n", self.published)
        self.assertIsNotNone(row)
        shortened = self.published[:row.start()] + self.published[row.end():]
        with self.assertRaisesRegex(AssertionError, "evidence body differs from replay"):
            self.assert_unittest_matches_replay(shortened)

    def test_tools_unittest_log_with_stale_source_hash_fails_replay(self):
        stale = re.sub(r"(?m)^(# tools unittest source sha256: )[0-9a-f]{64}$",
                       lambda m: m[1] + "0" * 64, self.published)
        with self.assertRaisesRegex(AssertionError, "source hash is stale"):
            self.assert_unittest_matches_replay(stale)


class Scenarios(unittest.TestCase):
    pass


def _make(rid):
    def test(self):
        res = results()[rid]
        self.assertIsNone(res["error"], res["error"])
        self.assertTrue(res["checks"], "scenario produced no checks")
        bad = [c for c in res["checks"] if c["status"] == FAIL]
        self.assertEqual(bad, [], "\n".join(f"{c['name']}\n  expected {c['expected']}\n  actual   {c['actual']}" for c in bad))
        self.assertIn(res["status"], (PASS, PARTIAL, UNCONFIRMED))
    return test


for _entry in registry.SCENARIOS:
    setattr(Scenarios, f"test_{_entry[0]}_{(_entry[1] or 'decision-gate-and-resume').replace('-', '_')}", _make(_entry[0]))


class ScenarioAggregates(unittest.TestCase):
    def test_every_required_test_id_was_run_and_none_failed(self):
        res = results()
        ran = {r["test_id"]: [] for r in res.values() if r["test_id"]}
        for r in res.values():
            if r["test_id"]:
                ran[r["test_id"]].append(r["status"])
        self.assertEqual(sorted(ran), sorted(registry.REQUIRED_TEST_IDS))
        for tid, statuses in ran.items():
            self.assertNotIn(FAIL, statuses, tid)

    def test_unconfirmed_parts_are_exactly_the_ones_without_a_path_on_this_host(self):
        """A part may be UNCONFIRMED only for a runner path that has no confirmed way to be driven here."""
        allowed = re.compile(r"Cursor CLI|grokbuild CLI|Devin CLI|Claude Code\(GLM 프로필\)|대체 모델 경로|가득 찬 디스크|claude CLI|실제 CLI")
        for r in results().values():
            for c in r["checks"]:
                if c["status"] == UNCONFIRMED:
                    self.assertRegex(c["name"], allowed, f"{r['r']}: {c['name']}")

    def test_the_exit_code_profile_of_the_real_cli_is_empty_unless_confirmed(self):
        table = results()["R7"]["evidence"]["exit_code_table"]
        row = table["cli-claude"]["exit_codes"]
        if row:
            self.assertEqual(bool(row["limit_exit_codes"] or row["unavailable_exit_codes"]), row["confirmed"])

    def test_no_secret_or_raw_output_in_the_results(self):
        text = json.dumps(list(results().values()), ensure_ascii=False, default=str)
        self.assertEqual(static_checks.no_leak_in_outputs(text), [])
        self.assertEqual(static_checks.no_model_identifiers(extra_texts=[("results", text)]), [])
        self.assertEqual(static_checks.secrets_absent(RULES, extra_texts=[("results", text)]), [])


if __name__ == "__main__":
    unittest.main()
