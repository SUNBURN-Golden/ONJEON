"""Real-format, synthetic-only corpus; no provider calls, commits or pushes.

Values are assembled at runtime so fixture source cannot be confused with a credential.
The Git integration exercises only a temporary index and tree, never a commit or remote.
"""
import contextlib
from concurrent.futures import ThreadPoolExecutor
import http.client
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from daemon import scenarios as sc
from daemon.core import Rules, secret_scan
from daemon.core.handoff import secret_files
from daemon.core.ports import CommitFailed, SimulatedCrash
from daemon.mock_env import MockEnv
from daemon.runner_verify import cli, daemon_main, secret_scan_preflight
from daemon.runner_verify.secret_scan_preflight import CASES, corpus, non_secret, source_examples
from daemon.runner_verify.adapters import RealGit
from daemon.runner_verify.common import Layout, read_jsonl

RULES = ROOT / "docs/blueprint/proposals/설계검토_결과/daemon_rules.json"
TASKS = ROOT / "tools/daemon/mock_tasks.json"

EXCLUDED = (
    ".env", ".env.local", ".ENV.LOCAL", "nested/.Env.production",
    "nested/cert.PEM", "private.KEY", "Credentials.JSON", "nested/SeCrEt.txt",
    "TARGET/keep.txt", "nested/Node_Modules/keep.txt",
)
KEPT = ("src/app.py", "nested/settings.json", "environment.txt", ".envoy", "keynote.md")


class SecretCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = Rules(json.loads(RULES.read_text(encoding="utf-8")))
        cls.pats = secret_scan.patterns(cls.rules)

    def test_corpus_labels_are_pinned(self):
        # Removing a format from corpus() must not silently remove it from the preflight too.
        self.assertEqual(set(corpus()), set(CASES))
        self.assertEqual(len(corpus()), 61)

    def test_real_format_corpus_is_detected_and_recursively_redacted(self):
        for label, value in corpus().items():
            with self.subTest(case=label):
                self.assertGreater(secret_scan.count(self.pats, value), 0)
                nested = {"details": ["safe", (value,)]}
                clean, hits = secret_scan.redact(self.pats, nested)
                self.assertGreater(hits, 0)
                self.assertEqual(clean, {"details": ["safe", (secret_scan.REDACTED,)]})
                self.assertEqual(secret_scan.count_in(self.pats, nested), hits)

    def test_nonsecret_boundaries_and_ordinary_digests_are_preserved(self):
        for label, value in non_secret().items():
            with self.subTest(case=label):
                self.assertEqual(secret_scan.redact(self.pats, value), (value, 0))
                self.assertEqual(secret_scan.count_in(self.pats, value), 0)

    def test_nested_keys_and_named_values_are_detected_without_losing_safe_entries(self):
        key = corpus()["github-classic"]
        value = {"details": [{"ok": True, key: "safe", "token": "a.b!", "password": "z",
                              "digest": "masked", secret_scan.REDACTED: "keep"}]}
        clean, hits = secret_scan.redact(self.pats, value)
        self.assertEqual(hits, 3)
        self.assertEqual(secret_scan.count_in(self.pats, value), hits)
        self.assertEqual(clean, {"details": [{"ok": True, "token": secret_scan.REDACTED,
                                             "password": secret_scan.REDACTED, "digest": "masked",
                                             secret_scan.REDACTED: "keep"}]})
        self.assertEqual(secret_scan.count_in(self.pats, clean), 0)

    def test_bare_32_and_64_hex_keys_are_detected_not_exempted(self):
        # The acceptance scope includes bare R2 keys. They are positive cases; only a digest
        # *value* (the assignment immediately before it) may be suppressed.
        hex32, hex64 = "a1" * 16, "b2" * 32
        for label, value in (("bare-32", hex32), ("bare-64", hex64),
                             ("json-bare-64", json.dumps({"value": hex64}))):
            with self.subTest(case=label):
                self.assertGreater(secret_scan.count(self.pats, value), 0)
                self.assertEqual(secret_scan.redact(self.pats, value), (secret_scan.REDACTED, 1))
        for label, value in (("checksum", 'checksum = "' + hex64 + '"'),
                             ("sha256", '"sha256": "' + hex64 + '"'),
                             ("sha256-line", "sha256:" + hex64),
                             ("tree-hash", 'tree_hash = "' + hex32 + '"'),
                             ("content-hash", '"content_hash": "' + hex64 + '"')):
            with self.subTest(case=label):
                self.assertEqual(secret_scan.count(self.pats, value), 0)

    def test_digest_exemption_is_limited_to_its_own_value(self):
        # A digest field must not hide a bare key elsewhere in the same minified object.
        digest, key32, key64 = "c3" * 32, "d4" * 16, "b2" * 32
        mixed = {
            "digest-then-bare": json.dumps({"sha256": digest, "value": key64}),
            "bare-then-digest": json.dumps({"value": key64, "sha256": digest}),
            "checksum-then-bare": 'checksum="' + digest + '" key="' + key64 + '"',
            "two-digests-then-bare": json.dumps(
                {"sha256": digest, "content_hash": "e5" * 32, "value": key32}),
        }
        for label, value in mixed.items():
            with self.subTest(case=label):
                self.assertEqual(secret_scan.count(self.pats, value), 1)
                self.assertEqual(secret_scan.redact(self.pats, value),
                                 (secret_scan.REDACTED, 1))
        # Only digest values remain exempt.
        digests_only = json.dumps({"sha256": digest, "content_hash": "e5" * 32})
        self.assertEqual(secret_scan.count(self.pats, digests_only), 0)

    def test_structured_digest_does_not_hide_other_values_or_secrets_in_the_same_field(self):
        digest, bare_key = "c3" * 32, "b2" * 32
        provider_key = corpus()["github-oauth"]
        nested = {"details": [{"sha256": digest, "value": bare_key, "content_hash": provider_key},
                              {"checksum": [bare_key], "archive_sha256": "prefix " + bare_key}]}
        expected = {"details": [{"sha256": digest, "value": secret_scan.REDACTED,
                                 "content_hash": secret_scan.REDACTED},
                                {"checksum": [secret_scan.REDACTED], "archive_sha256": secret_scan.REDACTED}]}
        self.assertEqual(secret_scan.count_in(self.pats, nested), 4)
        self.assertEqual(secret_scan.redact(self.pats, nested), (expected, 4))

    def test_large_single_line_checksum_manifest_exempts_only_adjacent_digests(self):
        digest, key = "c3" * 32, "b2" * 32
        entry = json.dumps({"archive_sha256": digest})
        # A single line over 2 MiB exercises many candidates without a line boundary to limit the search.
        manifest = "[" + (entry + ",") * (2 * 1024 * 1024 // len(entry))
        self.assertEqual(secret_scan.count(self.pats, manifest + entry + "]"), 0)
        self.assertEqual(secret_scan.count(self.pats, manifest + json.dumps({"value": key}) + "]"), 1)

    def test_corpus_stops_handoff_before_commit_or_push(self):
        for label, value in corpus().items():
            with self.subTest(case=label):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                suffix = "ini" if label.startswith("ini-") else "txt"
                env.ports.worktree.write(path, f"src/config.{suffix}", value)
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual((env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                                  env.lease(sc.HANDOFF)["status"]), ("returned", "R-10", "revoked"))
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
                self.assertEqual(secret_scan.count_in(self.pats, env.journal()), 0)

    def test_digest_bearing_files_do_not_stop_handoff(self):
        # Lock-file checksums and log hashes share the 32/64-hex shape but are not credentials.
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        hex32, hex64 = "a1" * 16, "b2" * 32
        env.ports.worktree.write(path, "Cargo.lock", 'checksum = "' + hex64 + '"\n')
        env.ports.worktree.write(path, "checksums.json",
                                 json.dumps({"sha256": hex64, "content_hash": hex32}) + "\n")
        env.ports.worktree.write(path, "build.log", "sha256:" + hex64 + "\n")
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "leased")
        self.assertGreaterEqual(env.ports.git.commit_count, 1)
        self.assertEqual(env.ports.git.push_count, 1)

    def test_password_source_forms_do_not_stop_handoff(self):
        shell_forms = {label: ("infra/" + label + ".sh", non_secret()[label])
                       for label in ("password-shell-positional", "password-shell-parameter-check",
                                     "password-documented-env-reference")}
        for case, (rel, text) in (source_examples() | shell_forms).items():
            with self.subTest(case=case):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                env.ports.worktree.write(path, rel, text + "\n")
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(env.state(sc.HANDOFF), "leased")
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (1, 1))

    def test_password_source_references_require_the_matching_path_and_expression(self):
        cases = (
            ("settings.conf", source_examples()["password-source-attribute"][1]),
            ("settings.conf", source_examples()["typescript-password-parser"][1]),
            ("src/settings.py", corpus()["env-password-dotted-identifier"]),
            ("src/settings.ts", corpus()["env-password-parentheses"]),
        )
        for rel, value in cases:
            with self.subTest(path=rel):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                env.ports.worktree.write(path, rel, value + "\n")
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))

    def test_mixed_digest_and_bare_key_stops_handoff_before_commit_or_push(self):
        # A digest on the line must not exempt a bare R2 key: the preservation scan has to return
        # R-10 before any commit or push, and the value must not reach the journal.
        digest, key = "c3" * 32, "b2" * 32
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        env.ports.worktree.write(path, "src/config.json",
                                 json.dumps({"sha256": digest, "value": key}))
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual((env.state(sc.HANDOFF),
                          env.task(sc.HANDOFF)["task_state"]["return_code"],
                          env.lease(sc.HANDOFF)["status"]), ("returned", "R-10", "revoked"))
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
        self.assertEqual(secret_scan.count_in(self.pats, env.journal()), 0)

    def test_corpus_rejects_result_signal_and_heartbeat_without_storing_values(self):
        cases = {label: {"items": [value]} for label, value in corpus().items()}
        cases["nested-key"] = {"items": [{corpus()["github-classic"]: True}]}
        cases["named-value"] = {"items": [{"password": "z"}]}
        for label, details in cases.items():
            for kind in ("result", "switch_signal", "heartbeat"):
                with self.subTest(case=label, kind=kind):
                    env = MockEnv(str(RULES), str(TASKS))
                    env.bring_to_building(sc.BASIC)
                    builder, instr = env.builder_for(sc.BASIC), env.instr(sc.BASIC)
                    if kind == "result":
                        envelope = builder.result_envelope(instr, "pr_opened")
                    elif kind == "switch_signal":
                        envelope = builder.signal_envelope(instr)
                    else:
                        envelope = builder.heartbeat_envelope(instr)
                    envelope["details"] = details
                    seen = env.task(sc.BASIC)["inbox_seen"]
                    out = env.submit(sc.BASIC, kind, envelope)
                    self.assertFalse(out["accepted"])
                    self.assertGreater(out["secret_detected"], 0)
                    self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-10")
                    self.assertEqual(env.lease(sc.BASIC)["status"], "revoked")
                    self.assertEqual(env.task(sc.BASIC)["inbox_seen"], seen)
                    self.assertEqual(secret_scan.count_in(self.pats, env.core.snapshot()), 0)
                    if label == "nested-key":
                        self.assertFalse(corpus()["github-classic"] in json.dumps(env.core.snapshot()))

    def test_stale_envelope_redacts_its_id_without_affecting_the_current_lease(self):
        for kind in ("heartbeat", "push_requested"):
            with self.subTest(kind=kind):
                env = MockEnv(str(RULES), str(TASKS))
                env.bring_to_building(sc.BASIC)
                lease = env.lease(sc.BASIC)
                envelope = env.builder_for(sc.BASIC).heartbeat_envelope(env.instr(sc.BASIC))
                secret_id = corpus()["github-oauth"]
                stale = dict(envelope, envelope_id=secret_id, lease_generation=lease["lease_generation"] - 1)
                before = env.task(sc.BASIC)
                mark = len(env.journal())
                if kind == "heartbeat":
                    out = env.submit(sc.BASIC, kind, stale)
                else:
                    out = env.core.handle_event({"event": kind, "task_id": sc.BASIC,
                                                 "payload": dict(stale, sha="a" * 40)})
                self.assertEqual((out["accepted"], out["noop"], out["return_code"]),
                                 (False, "late_envelope_rejected", "R-11"))
                self.assertEqual(env.task(sc.BASIC), before)
                records = env.journal()[mark:]
                self.assertEqual(sc.tr(records), [])
                rejection, = [r for r in records if r["kind"] == "noop_record"]
                self.assertEqual(rejection["envelope_id"], secret_scan.REDACTED)
                self.assertEqual(rejection["match_count"], 1)
                self.assertFalse(secret_id in json.dumps(env.core.snapshot()))
                self.assertTrue(env.submit(sc.BASIC, "heartbeat", envelope)["accepted"])

    def test_corpus_is_redacted_before_journal_append(self):
        for label, value in corpus().items():
            with self.subTest(case=label):
                env = MockEnv(str(RULES), str(TASKS))
                with env.ports.store.transaction() as data:
                    env.core.rec.diagnostic(data, sc.BASIC, "synthetic-corpus", details=[value])
                snapshot = env.core.snapshot()
                self.assertEqual(snapshot["journal"][-1]["details"], [secret_scan.REDACTED])
                self.assertGreater(snapshot["secret_hits"][-1]["match_count"], 0)
                self.assertEqual(secret_scan.count_in(self.pats, snapshot), 0)

    def test_structured_digests_are_accepted_in_envelopes(self):
        details = non_secret()["structured-digests"]["details"]
        for kind, method in (("result", "result_envelope"), ("switch_signal", "signal_envelope"),
                             ("heartbeat", "heartbeat_envelope")):
            with self.subTest(kind=kind):
                env = MockEnv(str(RULES), str(TASKS))
                env.bring_to_building(sc.BASIC)
                builder = env.builder_for(sc.BASIC)
                args = (env.instr(sc.BASIC), "pr_opened") if kind == "result" else (env.instr(sc.BASIC),)
                envelope = getattr(builder, method)(*args)
                envelope["details"] = details
                out = env.submit(sc.BASIC, kind, envelope)
                self.assertTrue(out["accepted"], out)

    def test_structured_digests_are_kept_in_the_journal(self):
        env = MockEnv(str(RULES), str(TASKS))
        details = non_secret()["structured-digests"]["details"]
        with env.ports.store.transaction() as data:
            env.core.rec.diagnostic(data, sc.BASIC, "synthetic-digests", details=details)
        snapshot = env.core.snapshot()
        self.assertEqual(snapshot["journal"][-1]["details"], details)
        self.assertFalse(snapshot.get("secret_hits"))

    def test_secret_dictionary_key_is_removed_before_journal_append(self):
        env = MockEnv(str(RULES), str(TASKS))
        key = corpus()["github-classic"]
        with env.ports.store.transaction() as data:
            env.core.rec.diagnostic(data, sc.BASIC, "synthetic-key", details=[{"keep": 1, key: 2}])
        snapshot = env.core.snapshot()
        self.assertEqual(snapshot["journal"][-1]["details"], [{"keep": 1}])
        self.assertEqual(snapshot["secret_hits"][-1]["match_count"], 1)
        self.assertFalse(key in json.dumps(snapshot))

    def test_secret_task_id_is_redacted_in_journal_and_pending_hit(self):
        env = MockEnv(str(RULES), str(TASKS))
        value = corpus()["github-classic"]
        with env.ports.store.transaction() as data:
            env.core.rec.diagnostic(data, value, "synthetic-task-id")
        snapshot = env.core.snapshot()
        self.assertEqual(snapshot["journal"][-1]["task_id"], secret_scan.REDACTED)
        self.assertEqual(snapshot["secret_hits"][-1]["task_id"], secret_scan.REDACTED)
        self.assertFalse(value in json.dumps(snapshot))

    def test_unreadable_manifest_blocks_handoff_without_saving_the_error(self):
        env, _ = sc.handoff_bench(str(RULES), str(TASKS))
        value = corpus()["github-classic"]
        with mock.patch.object(env.core.ports.git, "iter_tree_files",
                               side_effect=CommitFailed(value)):
            env.clock.advance(1)
            sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
        self.assertFalse(value in json.dumps(env.core.snapshot()))

    def test_deeply_nested_decodable_json_is_scanned_before_preservation(self):
        for label, obj in (("credential", r'{"tok\u0065n":"z!"}'), ("clean", r'{"not\u0065":"ordinary"}')):
            with self.subTest(case=label):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                depth = sys.getrecursionlimit() * 3 // 4
                text = "[" * depth + obj + "]" * depth
                self.assertIsInstance(json.loads(text), list)
                env.ports.worktree.write(path, "settings.json", text)
                env.clock.advance(1)
                sc.switch(env)
                calls = env.ports.git.commit_count, env.ports.git.push_count
                if label == "credential":
                    self.assertEqual(env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
                    self.assertEqual(calls, (0, 0))
                else:
                    self.assertEqual(env.state(sc.HANDOFF), "leased")
                    self.assertEqual(calls, (1, 1))

    def test_json_scan_failure_exhausts_preservation_retries(self):
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        text = r'[{"tok\u0065n":"z!"}]'
        loads = json.loads

        def decode(raw, **kwargs):
            if raw == text:
                raise RecursionError("synthetic JSON decoder depth limit")
            return loads(raw, **kwargs)

        env.ports.worktree.write(path, "settings.json", text)
        env.clock.advance(1)
        with mock.patch.object(json, "loads", side_effect=decode):
            sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
        record = env.task(sc.HANDOFF)["handoff_record"]
        attempts = env.core.rules.number("handoff_failure_policy.max_attempts.quiescence_failed") + 1
        self.assertEqual(record["attempts"]["quiescence_failed"], attempts)
        self.assertIsNone(record["quiescent_tree_oid"])
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
        self.assertTrue(all(failure["reason"] == "preserve_scan_failed" for failure in record["failure_log"]))


class QueueArchive(unittest.TestCase):
    def test_archive_uses_scanned_bytes_when_the_inbox_path_is_replaced(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        envelope = env.builder_for(sc.BASIC).heartbeat_envelope(env.instr(sc.BASIC))
        msg = {"msg_type": "heartbeat", "task_id": sc.BASIC, "envelope": envelope}
        raw = json.dumps(msg, indent=2).encode() + b"\r\n"
        secret_id = corpus()["github-oauth"]
        replacement = dict(msg, envelope=dict(envelope, envelope_id=secret_id))
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            layout = Layout(tmp).make()
            inbox = layout.daemon_inbox / "heartbeat.json"
            inbox.write_bytes(raw)
            archive = layout.daemon_done / inbox.name

            def replace_inbox(point):
                self.assertEqual(point, "drain:processed_unmoved")
                pending = inbox.with_suffix(".tmp")
                pending.write_text(json.dumps(replacement), encoding="utf-8")
                pending.replace(inbox)

            with mock.patch.object(env.ports.faults, "check", side_effect=replace_inbox):
                first, = daemon_main.op_drain(layout, env.core, None)
            self.assertTrue(first["outcome"]["accepted"])
            self.assertEqual(archive.read_bytes(), raw)
            self.assertTrue(inbox.exists())
            second, = daemon_main.op_drain(layout, env.core, None)
            self.assertFalse(second["outcome"]["accepted"])
            self.assertFalse(inbox.exists())
            archived = json.loads(archive.read_text(encoding="utf-8"))
            self.assertEqual(archived["envelope"]["envelope_id"], secret_scan.REDACTED)

    def test_deeply_nested_message_is_quarantined_and_the_next_heartbeat_is_processed(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        heartbeat = {"msg_type": "heartbeat", "task_id": sc.BASIC,
                     "envelope": env.builder_for(sc.BASIC).heartbeat_envelope(env.instr(sc.BASIC))}
        secret = "tZ!"
        # JSON parsing and the recursive scanner can reach their limits at different depths.
        # Exercise a credential whose field name also needs JSON decoding to be recognized.
        depth = 2 * sys.getrecursionlimit()
        nested = "[" * depth + r'{"tok\u0065n":' + json.dumps(secret) + "}" + "]" * depth
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            layout = Layout(tmp).make()
            (layout.daemon_inbox / "1.json").write_text(nested, encoding="utf-8")
            (layout.daemon_inbox / "2.json").write_text(json.dumps(heartbeat), encoding="utf-8")

            failed, accepted = daemon_main.op_drain(layout, env.core, None)

            self.assertEqual((failed["ok"], failed["error"], failed["msg"]),
                             (False, "RecursionError", secret_scan.REDACTED))
            self.assertEqual((accepted["name"], accepted["ok"], accepted["outcome"]["accepted"]),
                             ("2.json", True, True))
            self.assertFalse(list(layout.daemon_inbox.iterdir()))
            self.assertEqual(json.loads((layout.daemon_done / "1.json").read_text(encoding="utf-8")),
                             secret_scan.REDACTED)
            self.assertEqual(json.loads((layout.daemon_done / "1.json.out").read_text(encoding="utf-8")),
                             failed)
            self.assertEqual(json.loads((layout.daemon_done / "2.json").read_text(encoding="utf-8")),
                             heartbeat)
            self.assertFalse(secret in json.dumps(env.journal()))

    def test_secret_rejection_and_redelivery_never_archive_the_original_envelope(self):
        for interruption in (None, "processed-unmoved", "archive-rename-failed"):
            with self.subTest(interruption=interruption), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                env = MockEnv(str(RULES), str(TASKS))
                env.bring_to_building(sc.BASIC)
                envelope = env.builder_for(sc.BASIC).heartbeat_envelope(env.instr(sc.BASIC))
                key = corpus()["github-classic"]
                token = "queued" + "-synthetic!"
                envelope["details"] = [{key: "drop", "token": token, "keep": "safe"}]
                msg = {"msg_type": "heartbeat", "task_id": sc.BASIC, "envelope": envelope}
                layout = Layout(tmp).make()
                inbox = layout.daemon_inbox / "heartbeat.json"
                archive = layout.daemon_done / inbox.name
                inbox.write_text(json.dumps(msg), encoding="utf-8")

                if interruption == "processed-unmoved":
                    env.ports.faults.arm("drain:processed_unmoved")
                    with self.assertRaises(SimulatedCrash):
                        daemon_main.op_drain(layout, env.core, None)
                elif interruption == "archive-rename-failed":
                    with mock.patch.object(daemon_main.os, "replace", side_effect=OSError("archive rename failed")):
                        with self.assertRaisesRegex(OSError, "archive rename failed"):
                            daemon_main.op_drain(layout, env.core, None)
                if interruption:
                    self.assertFalse(inbox.exists())
                    self.assertTrue((layout.daemon_inflight / inbox.name).exists())
                    self.assertFalse(archive.exists())
                outcome, = daemon_main.op_drain(layout, env.core, None)
                self.assertTrue(outcome["ok"])
                self.assertFalse(outcome["outcome"]["accepted"])
                self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-10")
                self.assertFalse(inbox.exists())
                self.assertFalse(list(layout.daemon_inflight.iterdir()))
                self.assertEqual(json.loads(archive.read_text(encoding="utf-8"))["envelope"]["details"],
                                 [{"token": secret_scan.REDACTED, "keep": "safe"}])
                outputs = [archive.read_text(encoding="utf-8"),
                           archive.with_suffix(".json.out").read_text(encoding="utf-8"),
                           json.dumps(env.journal()), json.dumps(outcome)]
                self.assertTrue(all(key not in output and token not in output for output in outputs))

    def test_raw_matches_are_not_archived_when_redaction_cannot_keep_the_structure(self):
        for label, raw in {
            "malformed-utf8": b"\xff" + corpus()["github-classic"].encode(),
            "numeric-password": json.dumps({"pass" + "word": 321}).encode(),
        }.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                env = MockEnv(str(RULES), str(TASKS))
                layout = Layout(tmp).make()
                inbox = layout.daemon_inbox / "poison.json"
                inbox.write_bytes(raw)

                outcome, = daemon_main.op_drain(layout, env.core, None)

                self.assertFalse(outcome["ok"])
                self.assertEqual(outcome["msg"], secret_scan.REDACTED)
                self.assertFalse(inbox.exists())
                archive = layout.daemon_done / inbox.name
                self.assertEqual(json.loads(archive.read_text(encoding="utf-8")), secret_scan.REDACTED)
                self.assertEqual(json.loads(archive.with_suffix(".json.out").read_text(encoding="utf-8")),
                                 outcome)


class HttpLog(unittest.TestCase):
    def test_rejected_heartbeats_redact_the_envelope_id_before_logging(self):
        env = MockEnv(str(RULES), str(TASKS))
        env.bring_to_building(sc.BASIC)
        envelope = env.builder_for(sc.BASIC).heartbeat_envelope(env.instr(sc.BASIC))
        message = {"msg_type": "heartbeat", "task_id": sc.BASIC, "envelope": envelope}
        safe_id = envelope["envelope_id"]
        secret_id = corpus()["github-oauth"]
        unreadable_id = r'[{"tok\u0065n":"z!"}]'
        loads = json.loads
        args = SimpleNamespace(port=0, duration=5, delay_first_response=0)
        generation = envelope["lease_generation"]

        def decode(raw, **kwargs):
            if raw == unreadable_id:
                raise RecursionError("synthetic JSON decoder depth limit")
            return loads(raw, **kwargs)

        with tempfile.TemporaryDirectory(dir=ROOT) as tmp, ThreadPoolExecutor(max_workers=1) as pool, \
             mock.patch.object(json, "loads", side_effect=decode):
            layout = Layout(tmp).make()
            server = pool.submit(daemon_main.op_serve, layout, env.core, args)
            try:
                port_file = layout.root / "http_port"
                deadline = time.monotonic() + args.duration
                port = ""
                while not port and not server.done() and time.monotonic() < deadline:
                    if port_file.exists():
                        port = port_file.read_text(encoding="utf-8")
                    if not port:
                        time.sleep(0.01)
                self.assertTrue(port, "HTTP server did not publish its loopback port")
                for envelope_id, msg_generation, should_accept in (
                    (safe_id, generation, True),
                    (secret_id, generation - 1, False),
                    (unreadable_id, generation - 1, False),
                    (secret_id, generation, False),
                ):
                    envelope.update(envelope_id=envelope_id, lease_generation=msg_generation)
                    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=5)
                    try:
                        conn.request("POST", "/message", json.dumps(message))
                        response = conn.getresponse()
                        result = json.loads(response.read())
                    finally:
                        conn.close()
                    self.assertEqual((response.status, result["ok"], result["outcome"]["accepted"]),
                                     (200, True, should_accept))
                    if msg_generation != generation:
                        self.assertEqual(result["outcome"]["return_code"], "R-11")
                        self.assertEqual(env.lease(sc.BASIC)["status"], "active")
            finally:
                (layout.root / "http_stop").touch()
            self.assertEqual(server.result(), {"served": 4})
            self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-10")
            log_path = layout.root / "http_server.jsonl"
            self.assertFalse(secret_id in log_path.read_text(encoding="utf-8"))
            good, stale, unreadable, rejected = read_jsonl(log_path)
            self.assertEqual(good["envelope_id"], safe_id)
            self.assertEqual(rejected["envelope_id"], secret_scan.REDACTED)
            self.assertEqual(rejected["res"], result)
            for entry in (stale, unreadable):
                self.assertEqual(entry["envelope_id"], secret_scan.REDACTED)
                self.assertEqual(entry["res"]["outcome"]["return_code"], "R-11")


class GitManifest(unittest.TestCase):
    def test_mock_manifest_excludes_env_variants_and_case_variants(self):
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        for rel in EXCLUDED + KEPT:
            env.ports.worktree.write(path, rel, "ordinary text")
        files = env.ports.git.included_files(path)
        for rel in EXCLUDED:
            with self.subTest(excluded=rel):
                self.assertNotIn(rel, files)
        for rel in KEPT:
            self.assertIn(rel, files)

    def test_real_git_manifest_matches_mock_without_commits_or_pushes(self):
        # No remote is provisioned. Every subprocess is checked before it can run.
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            layout = Layout(tmp).make()
            layout.clone.mkdir()
            rules = Rules(json.loads(RULES.read_text(encoding="utf-8")))
            git = RealGit(layout, "unused", rules.get("preserve_manifest.excludes"), None)
            run = subprocess.run

            def local_git_only(args, **kwargs):
                self.assertEqual(args[0], "git")
                self.assertIn(args[1], {"init", "add", "write-tree", "ls-files", "ls-tree", "cat-file"})
                return run(args, **kwargs)

            with mock.patch("subprocess.run", side_effect=local_git_only):
                git._git(["init", "-q"], cwd=layout.clone)
                for rel in EXCLUDED + KEPT:
                    target = layout.clone / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text("ordinary text", encoding="utf-8")
                digest = "b2" * 32
                digest_files = {
                    "Cargo.lock": 'checksum = "' + digest + '"\n',
                    "manifest.json": json.dumps({"sha256": digest}) + "\n",
                }
                for rel, content in digest_files.items():
                    (layout.clone / rel).write_text(content, encoding="utf-8")
                expected = set(KEPT) | set(digest_files)
                files = git.included_files(layout.clone)
                self.assertEqual(set(files), expected)
                # Labeled digest values can be preserved.
                pats = secret_scan.patterns(rules)
                for rel, _content in digest_files.items():
                    self.assertEqual(secret_scan.count(pats, files[rel]), 0, rel)
                # included_files uses a throwaway index, so the default index never affects the
                # manifest and is never changed by it. Stage everything, then compare both sides.
                git._git(["add", "-A"], cwd=layout.clone)
                staged_before = git._git(["ls-files", "-s", "-z"], cwd=layout.clone).stdout
                self.assertEqual(set(git.included_files(layout.clone)), expected)
                staged_after = git._git(["ls-files", "-s", "-z"], cwd=layout.clone).stdout
                self.assertEqual(staged_after, staged_before)

    def test_real_manifest_scans_staged_bytes_across_and_beyond_the_old_limit(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            layout = Layout(tmp).make()
            layout.clone.mkdir()
            env, _ = sc.handoff_bench(str(RULES), str(TASKS))
            git = RealGit(layout, "unused", env.core.rules.get("preserve_manifest.excludes"), None)
            value = corpus()["github-classic"].encode()
            run = subprocess.run

            def local_git_only(args, **kwargs):
                self.assertEqual(args[0], "git")
                self.assertIn(args[1], {"init", "add", "write-tree", "ls-tree", "cat-file"})
                return run(args, **kwargs)

            with mock.patch("subprocess.run", side_effect=local_git_only):
                git._git(["init", "-q"], cwd=layout.clone)
                (layout.clone / "crosses.txt").write_bytes(b" " * (2_000_000 - 5) + value)
                (layout.clone / "late.txt").write_bytes(b"\xff" + b" " * (2 * 1024 * 1024) + value)
                (layout.clone / "clean.txt").write_bytes(b" " * (2 * 1024 * 1024) + b"ordinary text")
                (layout.clone / "link.txt").symlink_to(value.decode())
                cases = corpus()
                (layout.clone / "escaped-token.json").write_text(
                    cases["json-token-escaped-key"], encoding="utf-8")
                (layout.clone / "header.json").write_text(
                    cases["bearer-json-header-after-newline"], encoding="utf-8")
                (layout.clone / "config.txt").write_text(
                    cases["env-password-dotted-identifier"], encoding="utf-8")
                tree_oid = git.git_write_tree_oid(layout.clone)
                (layout.clone / "late.txt").unlink()
                with mock.patch.object(env.core.ports, "git", git):
                    self.assertEqual(secret_files(env.core, layout.clone, tree_oid),
                                     (["config.txt", "crosses.txt", "escaped-token.json", "header.json",
                                       "late.txt", "link.txt"], 6))

    def test_handoff_preserves_the_scanned_tree_when_a_file_changes_during_the_scan(self):
        env, _ = sc.handoff_bench(str(RULES), str(TASKS))
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            git = RealGit(Layout(tmp).make(), "unused", env.core.rules.get("preserve_manifest.excludes"), None)
            git.clone.mkdir()
            git._git(["init", "-q"])
            target = git.clone / "config.txt"
            target.write_text("ordinary text", encoding="utf-8")
            staged_oids = []
            read_blobs = []
            blob = git._git(["hash-object", str(target)]).stdout.strip()
            original_run = subprocess.run
            value = corpus()["json-token-with-space"]
            parent_oid, commit_oid = "a" * 40, "b" * 40

            def run(args, **kwargs):
                _, command, *params = args
                if command == "commit-tree":
                    self.assertEqual(len(staged_oids), 2)
                    self.assertEqual(params[:3], [staged_oids[-1], "-p", parent_oid])
                    self.assertEqual(read_blobs, [blob])
                    self.assertEqual(target.read_text(encoding="utf-8"), value)
                    index = original_run(["git", "ls-files", "-s", "--", target.name], **kwargs)
                    self.assertEqual(index.stdout.split()[1], blob)
                    return subprocess.CompletedProcess(args, 0, commit_oid + "\n", "")
                if command == "rev-parse":
                    answer = {"HEAD": parent_oid, "refs/remotes/origin/main": parent_oid,
                              f"{commit_oid}^{{tree}}": staged_oids[-1]}
                    return subprocess.CompletedProcess(args, 0, answer[params[0]] + "\n", "")
                if command == "update-ref":
                    return subprocess.CompletedProcess(args, 0, "", "")
                self.assertIn(command, {"add", "write-tree", "ls-tree", "cat-file", "read-tree"})
                result = original_run(args, **kwargs)
                if command == "write-tree":
                    staged_oids.append(result.stdout.strip())
                if command == "ls-tree":
                    self.assertEqual(params[-1], staged_oids[-1])
                if command == "cat-file":
                    read_blobs.append(params[-1])
                    target.write_text(value, encoding="utf-8")
                return result

            with mock.patch.object(env.core.ports, "git", git), \
                 mock.patch.object(env.core.ports.worktree, "path_for", return_value=str(git.clone)), \
                 mock.patch.object(git, "push", return_value=commit_oid) as push, \
                 mock.patch("subprocess.run", side_effect=run):
                env.clock.advance(1)
                sc.switch(env)
            self.assertEqual(env.state(sc.HANDOFF), "leased")
            self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["quiescent_tree_oid"], staged_oids[-1])
            push.assert_called_once_with("task/T-MOCK-HANDOFF-a1", commit_oid)

    def test_persistent_git_cat_file_timeouts_exhaust_handoff_retries(self):
        env, _ = sc.handoff_bench(str(RULES), str(TASKS))
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            git = RealGit(Layout(tmp).make(), "unused", env.core.rules.get("preserve_manifest.excludes"), None)
            git.clone.mkdir()
            git._git(["init", "-q"])
            (git.clone / "config.txt").write_text("ordinary text", encoding="utf-8")
            output = corpus()["github-classic"]
            original_run = subprocess.run
            failed_reads = []

            def run(args, **kwargs):
                self.assertIn(args[1], {"add", "write-tree", "ls-tree", "cat-file"})
                if args[1] == "cat-file":
                    failed_reads.append(args[-1])
                    raise subprocess.TimeoutExpired(args, kwargs["timeout"], output=output.encode())
                return original_run(args, **kwargs)

            with mock.patch.object(env.core.ports, "git", git), \
                 mock.patch.object(env.core.ports.worktree, "path_for", return_value=str(git.clone)), \
                 mock.patch.object(git, "preserve_commit") as commit, mock.patch.object(git, "push") as push, \
                 mock.patch("subprocess.run", side_effect=run):
                env.clock.advance(1)
                sc.switch(env)
            attempts = env.core.rules.number("handoff_failure_policy.max_attempts.quiescence_failed") + 1
            self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
            record = env.task(sc.HANDOFF)["handoff_record"]
            self.assertEqual(record["attempts"]["quiescence_failed"], attempts)
            self.assertEqual(len(failed_reads), attempts)
            self.assertIsNone(record["quiescent_tree_oid"])
            self.assertFalse(output in json.dumps(env.core.snapshot()))
            commit.assert_not_called()
            push.assert_not_called()


class RunnerPreflight(unittest.TestCase):
    def test_current_rules_cover_every_preflight_case(self):
        self.assertEqual(secret_scan_preflight.missing_cases(RULES), [])

    def test_preflight_rejects_rules_that_omit_bare_key_detection(self):
        # No exception in the corpus: removing the bare-key pattern must fail the preflight.
        original = json.loads(RULES.read_text(encoding="utf-8"))
        patterns = original["preserve_manifest"]["secret_patterns"]["patterns"]
        kept = [p for p in patterns if not p.startswith("(?<![A-Za-z0-9_])")]
        self.assertEqual(len(kept), len(patterns) - 1)
        original["preserve_manifest"]["secret_patterns"]["patterns"] = kept
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "rules.json"
            path.write_text(json.dumps(original), encoding="utf-8")
            failures = secret_scan_preflight.missing_cases(path)
        for label in ("bare-r2-key-32", "bare-r2-key-64", "bare-r2-key-json",
                      "bare-r2-key-mixed-with-digest"):
            self.assertIn(f"missing-format:{label}", failures)

    def test_empty_and_all_matching_patterns_are_rejected(self):
        original = json.loads(RULES.read_text(encoding="utf-8"))
        for patterns, expected in (([""], lambda f: f == "empty-pattern"),
                                   (["."], lambda f: f.startswith("non-secret:")),
                                   ([".*"], lambda f: f.startswith("non-secret:"))):
            with self.subTest(patterns=patterns), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                original["preserve_manifest"]["secret_patterns"]["patterns"] = patterns
                rules_path = Path(tmp) / "rules.json"
                rules_path.write_text(json.dumps(original), encoding="utf-8")
                failures = secret_scan_preflight.missing_cases(rules_path)
                self.assertTrue(any(expected(f) for f in failures), failures)

    def test_missing_or_invalid_patterns_stop_cli_before_any_scenario(self):
        original = json.loads(RULES.read_text(encoding="utf-8"))
        for patterns in ([], ["never-matches"], ["["], [""], ["."], [".*"]):
            with self.subTest(patterns=patterns), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                original["preserve_manifest"]["secret_patterns"]["patterns"] = patterns
                rules_path = Path(tmp) / "rules.json"
                rules_path.write_text(json.dumps(original), encoding="utf-8")
                report = Path(tmp) / "output" / "report.json"
                err = io.StringIO()
                with mock.patch.object(cli, "Ctx") as ctx, \
                     mock.patch.object(cli.reporting, "run_scenario") as scenario, \
                     contextlib.redirect_stderr(err):
                    code = cli.main(["--rules", str(rules_path), "--report", str(report), "--no-cli"])
                self.assertEqual(code, 1)
                self.assertIn("secret scan preflight failed", err.getvalue())
                ctx.assert_not_called()
                scenario.assert_not_called()
                self.assertFalse(report.parent.exists())

    def test_unreadable_and_malformed_rules_stop_cli(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "rules.json"
            for content in (None, "{", "{}"):
                with self.subTest(content=content):
                    if content is not None:
                        path.write_text(content, encoding="utf-8")
                    with mock.patch.object(cli, "Ctx") as ctx, \
                         contextlib.redirect_stderr(io.StringIO()) as err:
                        code = cli.main(["--rules", str(path), "--report", str(Path(tmp) / "r.json")])
                    self.assertEqual(code, 1)
                    self.assertIn("unreadable or invalid rules", err.getvalue())
                    ctx.assert_not_called()


if __name__ == "__main__":
    unittest.main()
