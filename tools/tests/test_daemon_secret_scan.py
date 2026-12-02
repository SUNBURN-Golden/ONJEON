"""Real-format, synthetic-only corpus; no provider calls or remote pushes.

Values are assembled at runtime so fixture source cannot be confused with a credential.
Local Git integration tests run inside temporary directories with mock pushes only, never touching
the product repository's `.git` or any remote.
"""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from daemon import scenarios as sc
from daemon.core import DaemonCore, Rules, handoff, secret_scan
from daemon.core.ports import IndexLockError, PushFailed
from daemon.mock_env import MockEnv
from daemon.runner_verify import cli, secret_scan_preflight, static_checks
from daemon.runner_verify.secret_scan_preflight import CASES, corpus, non_secret
from daemon.runner_verify.adapters import RealGit
from daemon.runner_verify.common import Layout

RULES = ROOT / "docs/blueprint/proposals/설계검토_결과/daemon_rules.json"
TASKS = ROOT / "tools/daemon/mock_tasks.json"

EXCLUDED = (
    ".env", ".env.local", ".ENV.LOCAL", "nested/.Env.production",
    "nested/cert.PEM", "private.KEY", "Credentials.JSON", "nested/SeCrEt.txt",
    "TARGET/keep.txt", "nested/Node_Modules/keep.txt",
)
KEPT = ("src/app.py", "nested/settings.json", "environment.txt", ".envoy", "keynote.md")
PUBLIC_FILES = (
    "data/registry/excluded_or_historical.csv",
    "docs/research/2026-10-10_source_survey/C_life.md",
)


class SecretCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = Rules(json.loads(RULES.read_text(encoding="utf-8")))
        cls.pats = secret_scan.patterns(cls.rules)

    def test_corpus_labels_are_pinned(self):
        # Removing a format from corpus() must not silently remove it from the preflight too.
        self.assertEqual(set(corpus()), set(CASES))
        self.assertEqual(len(corpus()), 48)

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

    def test_serialized_json_strings_keep_assignment_context(self):
        digest = "c3" * 32
        example = json.dumps({"sha256": digest, "api_key": "short"})
        snippet = corpus()["json-api-key"]
        self.assertEqual(secret_scan.count(self.pats, json.dumps({"example": example})), 0)
        for data in ({"example": [snippet]}, {snippet: "example"}):
            with self.subTest(location="key" if snippet in data else "value"):
                self.assertEqual(secret_scan.count(self.pats, json.dumps(data)), 1)
        escaped_key = snippet.replace('"api_key"', r'"\u0061pi_key"')
        self.assertEqual(secret_scan.count(self.pats, escaped_key), 1)
        malformed = r'{"invalid": "\q", "example": ' + json.dumps(snippet) + "}"
        self.assertEqual(secret_scan.count(self.pats, malformed), 1)
        unterminated = '"' + r'\"' * 10_000 + "\n"
        self.assertEqual(secret_scan.count(self.pats, unterminated + snippet), 1)

    def test_corpus_stops_handoff_before_commit_or_push(self):
        for label, value in corpus().items():
            with self.subTest(case=label):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                env.ports.worktree.write(path, "src/config.txt", value)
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

    def test_public_values_and_product_paths_do_not_stop_handoff(self):
        for rel in (*PUBLIC_FILES, "apps/mobile/pubspec.yaml", "apps/mobile/pubspec.lock",
                    "packages/schemas/openapi/personal.v1.yaml", "packages/schemas/codegen/gen.py",
                    "packages/schemas/codegen/schema_model.py", "tools/ci/check_leak.py",
                    "tools/evidence/audit6-daemon-push-refspec-validation/before.log"):
            with self.subTest(file=rel):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                env.ports.worktree.write(path, rel, (ROOT / rel).read_text(encoding="utf-8"))
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(env.state(sc.HANDOFF), "leased")
                self.assertGreaterEqual(env.ports.git.commit_count, 1)
                self.assertEqual(env.ports.git.push_count, 1)

    def test_public_context_does_not_exempt_another_value(self):
        ordinary = non_secret()
        key = corpus()["bare-aws-secret-key-path-shaped"]
        for label, public in (("registry", ordinary["registry-company-name"]),
                              ("route", ordinary["public-http-route"]),
                              ("codegen-path", ordinary["codegen-output-path"]),
                              ("schema-properties", ordinary["schema-property-path"])):
            with self.subTest(label=label):
                self.assertEqual(secret_scan.count(self.pats, public), 0)
                self.assertEqual(secret_scan.count(self.pats, public + " " + key), 1)
        # All four documented extensionless/single-case public strings remain strictly context-scoped:
        # outside their exact surrounding syntax they are indistinguishable from bare AWS keys.
        standalone = {
            "registry": ordinary["registry-company-name"].split(",")[1],
            "route": ordinary["public-http-route"].split()[1].split("{")[0],
            "codegen-path": ordinary["codegen-output-path"].split()[0],
            "schema-properties": ordinary["schema-property-path"].split()[0],
        }
        for label, value in standalone.items():
            with self.subTest(label=label):
                self.assertEqual(secret_scan.count(self.pats, value), 1)
                self.assertEqual(secret_scan.count(self.pats, json.dumps({"value": value})), 1)

    def test_bare_aws_keys_still_match_in_plain_text_and_json(self):
        bare_keys = (
            "/zZ8G" * 8,
            "zZ8+/" * 8,
            "zZ8G" * 10,
            "AbCz" * 10,
            "AbCz" * 9 + "/EfG",
            "AbCz/" * 8,
            # Single-case uppercase, lowercase, and digits+symbols 40-char non-hex keys.
            "Z9G8" * 10,
            "Z9+/" * 10,
            "/Z9G8" * 8,
            "G" * 40,
            "/".join(("ABCD" * 3, "EFGH" * 3, "IJKL" * 3 + "MN")),
            "z9g8" * 10,
            "z9+/" * 10,
            "/z9g8" * 8,
            "g" * 40,
            "/".join(("abcd" * 3, "efgh" * 3, "ijkl" * 3 + "mn")),
            "89+/" * 10,
        )
        for key in bare_keys:
            self.assertEqual(len(key), 40)
            for text in (key, json.dumps({"$ref": "#/components/schemas/ProfileCreateRequest", "value": key})):
                with self.subTest(key=key, json=text != key):
                    self.assertEqual(secret_scan.count(self.pats, text), 1)
                    self.assertEqual(
                        static_checks.secrets_absent(RULES, extra_texts=[("bare-aws", text)]),
                        ["bare-aws: secret pattern match"],
                    )
        named = json.dumps({"aws_secret_access_key": "/".join(("abcd" * 3, "efgh" * 3, "ijkl" * 3 + "Mn"))})
        self.assertGreater(secret_scan.count(self.pats, named), 0)

    def test_result_accepts_valid_40_char_stem_paths_and_still_rejects_credentials(self):
        valid_paths = (
            ("packages/schemas/codegen/evidence/rule02.log", "packages/schemas/codegen/evidence/**"),
            ("packages/schemas/codegen/evidence/rule02.log.backup", "packages/schemas/codegen/evidence/**"),
            ("src/consumer/coverage/benefitdetailmodel.json", "src/consumer/coverage/**"),
            ("src/consumer/coverage/BenefitDetailModel.json", "src/consumer/coverage/**"),
            ("services/personal/src/consultation/share.rs", "services/personal/src/consultation/**"),
            ("services/consumer/coverage/models/README.md", "services/consumer/coverage/models/**"),
            ("apps/web/components/PolicyDetailCardItem.tsx", "apps/web/components/**"),
        )
        self.assertTrue((ROOT / "packages/schemas/codegen/evidence/rule02.log").is_file())
        for path, allowed_glob in valid_paths:
            with self.subTest(path=path):
                self.assertEqual(secret_scan.count(self.pats, path), 0)
                env = MockEnv(str(RULES), str(TASKS))
                env.ports.catalog.task(sc.BASIC)["allowed_paths"].append(allowed_glob)
                env.bring_to_building(sc.BASIC)
                envelope = env.builder_for(sc.BASIC).result_envelope(
                    env.instr(sc.BASIC), "pr_opened", touched_paths=[path])
                out = env.submit(sc.BASIC, "result", envelope)
                self.assertTrue(out["accepted"], path)
                self.assertEqual(env.state(sc.BASIC), "pr_open")

        for label in ("bare-aws-secret-key-path-shaped", "bare-aws-secret-key",
                      "bare-aws-secret-key-upper", "bare-aws-secret-key-lower",
                      "bare-aws-secret-key-digits-symbols"):
            key = corpus()[label]
            for location in ("details", "touched_paths"):
                with self.subTest(label=label, location=location):
                    env = MockEnv(str(RULES), str(TASKS))
                    env.ports.catalog.task(sc.BASIC)["allowed_paths"].append("src/consumer/coverage/**")
                    env.bring_to_building(sc.BASIC)
                    paths = [key] if location == "touched_paths" else ["src/consumer/coverage/benefitdetailmodel.json"]
                    envelope = env.builder_for(sc.BASIC).result_envelope(
                        env.instr(sc.BASIC), "pr_opened", touched_paths=paths,
                        details=key if location == "details" else None)
                    out = env.submit(sc.BASIC, "result", envelope)
                    self.assertFalse(out["accepted"])
                    self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-10")
                    self.assertNotIn(key, json.dumps(env.core.snapshot()))

    def test_quoted_dotted_api_keys_including_sendgrid_stop_handoff_and_static_checks(self):
        sg_id = "abCD12" * 3 + "efGH"
        sg_key = "SG." + sg_id + "." + "xyZW98_" * 6 + "a"
        self.assertEqual(len(sg_key), 69)
        sg_json = json.dumps({
            "api_key": sg_key,
            "api_key_id": sg_id,
            "name": "My API Key",
            "scopes": ["mail.send", "alerts.create"],
        })
        generic_dotted_key = "ak." + "ab12" * 4 + "." + "cd34" * 5
        cases = {
            "sendgrid-json": (sg_json, sg_key),
            "sendgrid-single-quoted": ("'api_key': '" + sg_key + "'", sg_key),
            "sendgrid-env-quoted": ('API_KEY="' + sg_key + '"', sg_key),
            "sendgrid-env-unquoted": ("SENDGRID_API_KEY=" + sg_key, sg_key),
            "sendgrid-nested-json": (json.dumps({"details": sg_json}), sg_key),
            "generic-dotted-json": (json.dumps({"api_key": generic_dotted_key}), generic_dotted_key),
            "generic-dotted-single-quoted": ("'api_key': '" + generic_dotted_key + "'", generic_dotted_key),
        }
        for label, (payload, raw_secret) in cases.items():
            with self.subTest(case=label):
                self.assertGreater(secret_scan.count(self.pats, payload), 0)
                self.assertEqual(
                    static_checks.secrets_absent(RULES, extra_texts=[("payload", payload)]),
                    ["payload: secret pattern match"],
                )
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                env.ports.worktree.write(path, "src/config.json", payload)
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(
                    (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                     env.lease(sc.HANDOFF)["status"]),
                    ("returned", "R-10", "revoked"),
                )
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
                self.assertNotIn(raw_secret, json.dumps(env.core.snapshot()))
        for label, safe in (
            ("source-attr", "token = self.credentials.token(name, task_id)"),
            ("source-module", "token = base64.b64encode(data)"),
            ("short-dotted-json", json.dumps({"api_key": "v1.short.key"})),
        ):
            with self.subTest(safe=label):
                self.assertEqual(secret_scan.count(self.pats, safe), 0)
                self.assertEqual(static_checks.secrets_absent(RULES, extra_texts=[("safe", safe)]), [])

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
        for label, value in corpus().items():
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
                    envelope["details"] = {"items": [value]}
                    seen = env.task(sc.BASIC)["inbox_seen"]
                    out = env.submit(sc.BASIC, kind, envelope)
                    self.assertFalse(out["accepted"])
                    self.assertGreater(out["secret_detected"], 0)
                    self.assertEqual(env.task(sc.BASIC)["task_state"]["return_code"], "R-10")
                    self.assertEqual(env.lease(sc.BASIC)["status"], "revoked")
                    self.assertEqual(env.task(sc.BASIC)["inbox_seen"], seen)
                    self.assertEqual(secret_scan.count_in(self.pats, env.core.snapshot()), 0)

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


class ManifestExcludes(unittest.TestCase):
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
                # A digest-bearing file is preserved but is not a secret; a bare 64-hex value
                # without a credential name must not stop the handoff.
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


class RealPreserveScan(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT))
        self.layout = Layout(tmp).make()
        self.layout.clone.mkdir()
        self.env, self.path = sc.handoff_bench(str(RULES), str(TASKS))
        self.git = RealGit(self.layout, "unused", self.env.core.rules.get("preserve_manifest.excludes"), None)
        self.run_subprocess = subprocess.run

        def local_index_only(args, **kwargs):
            self.assertEqual(args[0], "git")
            self.assertIn(args[1], {"init", "config", "add", "write-tree", "ls-tree", "cat-file", "rev-parse",
                                    "hash-object", "replace", "commit-tree", "update-ref"})
            return self.run_subprocess(args, **kwargs)

        self.enterContext(mock.patch("subprocess.run", side_effect=local_index_only))
        self.git._git(["init", "-q"], cwd=self.layout.clone)
        self.enterContext(mock.patch.object(
            self.env.ports.git, "git_write_tree_oid",
            side_effect=lambda _path, **kw: self.git.git_write_tree_oid(self.layout.clone, **kw)))
        self.enterContext(mock.patch.object(
            self.env.ports.git, "iter_included_files", side_effect=self.scan_adapter))

    def scan_adapter(self, _path, *, tree_oid=None):
        return self.git.iter_included_files(self.layout.clone, tree_oid=tree_oid)

    def assert_blocked(self, event, reason):
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        retries = self.env.core.rules.get(f"handoff_failure_policy.max_attempts.{event}")
        self.assertEqual(self.env.task(sc.HANDOFF)["handoff_record"]["attempts"][event], retries + 1)
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (0, 0))
        journal = json.dumps(self.env.journal())
        self.assertIn(reason, journal)
        self.assertNotIn("private details", journal)

    def assert_returned_without_preserving(self):
        self.assertEqual(self.env.state(sc.HANDOFF), "returned")
        self.assertEqual(self.env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (0, 0))

    def test_handoff_detects_content_after_and_across_the_old_limit(self):
        key = corpus()["github-oauth"].encode()
        boundary = 2_000_000
        for name, offset in (("late.bin", boundary + 256), ("across.bin", boundary - 6)):
            (self.layout.clone / name).write_bytes(b"\xff\x00" + b" " * (offset - 2) + key + b"\n")
        (self.layout.clone / "empty.txt").touch()
        self.assertEqual(handoff.secret_files(self.env.core, self.path), (["across.bin", "late.bin"], 2))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key.decode(), json.dumps(self.env.journal()))

    def test_public_files_pass_the_git_blob_scan_and_other_values_still_block(self):
        for rel in PUBLIC_FILES:
            target = self.layout.clone / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / rel).read_bytes())
        self.assertEqual(handoff.secret_files(self.env.core, self.path), ([], 0))

        key = corpus()["bare-aws-secret-key-path-shaped"]
        target = self.layout.clone / PUBLIC_FILES[0]
        with target.open("a", encoding="utf-8") as csv_file:
            csv_file.write("\n" + key + "\n")
        self.assertEqual(handoff.secret_files(self.env.core, self.path), ([PUBLIC_FILES[0]], 1))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_handoff_scans_utf8_blob_created_from_utf16le_worktree_file(self):
        key = corpus()["github-oauth"]
        (self.layout.clone / ".gitattributes").write_text("config.txt working-tree-encoding=UTF-16LE\n")
        data = (key + "\n").encode("utf-16le")
        (self.layout.clone / "config.txt").write_bytes(data)
        pats = secret_scan.patterns(self.env.core.rules)
        self.assertEqual(secret_scan.count(pats, data.decode("utf-8")), 0)
        self.assertEqual(handoff.secret_files(self.env.core, self.path), (["config.txt"], 1))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_handoff_detects_secrets_in_bom_marked_git_blobs(self):
        key = corpus()["github-oauth"]
        encodings = ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")
        files = sorted(f"{encoding}.txt" for encoding in encodings)
        for encoding in encodings:
            (self.layout.clone / f"{encoding}.txt").write_bytes(("\ufeff" + key + "\n").encode(encoding))
        self.assertEqual(handoff.secret_files(self.env.core, self.path), (files, len(files)))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_handoff_detects_secrets_in_bomless_git_blobs(self):
        key = corpus()["github-oauth"]
        encodings = ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")
        files = sorted(f"{encoding}.txt" for encoding in encodings)
        for encoding in encodings:
            # The first run of ASCII can be far from the start of a wide text file.
            content = "한글" * 128 + "\n" + key + "\n"
            (self.layout.clone / f"{encoding}.txt").write_bytes(content.encode(encoding))
        self.assertEqual(handoff.secret_files(self.env.core, self.path), (files, len(files)))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_handoff_detects_credentials_inside_serialized_json_strings(self):
        snippet = corpus()["json-api-key"]
        for name, details in (("value.json", {"items": [snippet]}), ("key.json", {snippet: "example"})):
            (self.layout.clone / name).write_text(json.dumps(details), encoding="utf-8")
        self.assertEqual(handoff.secret_files(self.env.core, self.path), (["key.json", "value.json"], 2))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(json.loads(snippet)["api_key"], json.dumps(self.env.journal()))

    def test_clean_wide_blobs_do_not_stop_handoff(self):
        example = json.dumps({"sha256": "c3" * 32, "api_key": "short"})
        content = json.dumps({"example": example}) + "\n"
        for encoding in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
            for label, bom in (("bom", "\ufeff"), ("plain", "")):
                (self.layout.clone / f"{encoding}-{label}.json").write_bytes((bom + content).encode(encoding))
        included = self.git.included_files(self.layout.clone)
        self.assertEqual({text for name, text in included.items() if name.endswith("-bom.json")}, {content})
        self.assertEqual(handoff.secret_files(self.env.core, self.path), ([], 0))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (1, 1))

    def test_malformed_utf16_blob_blocks_after_quiescence_retries(self):
        (self.layout.clone / "config.txt").write_bytes(b"\xfe\xff\x00")
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_blocked("quiescence_failed", "preserve_scan_or_tree_failed")

    def test_scan_reads_symlink_blob_from_snapshot_without_following_target(self):
        target = self.layout.clone / "target"
        target.mkdir()
        (target / "file.txt").write_text(corpus()["github-oauth"], encoding="utf-8")
        link = self.layout.clone / "link"
        link.symlink_to("target/file.txt")
        oid = self.git.git_write_tree_oid(self.layout.clone)
        link.unlink()
        link.symlink_to("absent")
        self.assertEqual(dict(self.scan_adapter(self.path, tree_oid=oid)), {"link": b"target/file.txt"})
        self.assertEqual(self.git.included_files(self.layout.clone), {"link": "absent"})

    def test_blob_replacement_does_not_hide_staged_content(self):
        key = corpus()["github-oauth"]
        (self.layout.clone / "config.txt").write_text(key, encoding="utf-8")
        oid = self.git.git_write_tree_oid(self.layout.clone)
        listing = self.git._git(["ls-tree", oid]).stdout
        blob = listing.split()[2]
        (self.layout.clone / "clean.txt").write_text("ordinary text", encoding="utf-8")
        replacement = self.git._git(["hash-object", "-w", "clean.txt"]).stdout.strip()
        self.git._git(["replace", blob, replacement])
        self.assertEqual(handoff.secret_files(self.env.core, self.path, oid), (["config.txt"], 1))

    def test_non_utf8_path_does_not_stop_a_clean_handoff(self):
        self.git._git(["config", "core.autocrlf", "true"])
        name = os.fsdecode(b"config-\xff\t\n.txt")
        (self.layout.clone / name).write_text("ordinary text\n", encoding="utf-8")
        self.assertEqual(self.git.included_files(self.layout.clone), {name: "ordinary text\n"})
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (1, 1))

    def test_non_utf8_path_with_secret_is_excluded_and_logged_safely(self):
        name = os.fsdecode(b"config-\xff.txt")
        (self.layout.clone / name).write_text(corpus()["github-oauth"], encoding="utf-8")
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        journal = json.dumps(self.env.journal(), ensure_ascii=False).encode("utf-8")
        self.assertIn(b"config-\\\\udcff.txt", journal)

    def test_unreadable_blob_blocks_after_quiescence_retries(self):
        key = corpus()["github-oauth"]
        (self.layout.clone / "config.txt").write_text("ordinary text", encoding="utf-8")
        run = self.run_subprocess

        def missing_blob(args, **kwargs):
            if args[1] == "cat-file":
                return subprocess.CompletedProcess(args, 1, key.encode(), b"private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch.object(self, "run_subprocess", side_effect=missing_blob):
            sc.switch(self.env)
        self.assert_blocked("quiescence_failed", "preserve_scan_or_tree_failed")
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_git_add_stderr_warning_on_zero_exit_blocks_after_quiescence_retries(self):
        # Even when Git exits 0, any stderr warning during staging (e.g. unreadable directory)
        # must fail closed instead of accepting a partial tree, and stderr must not leak.
        key = corpus()["github-oauth"]
        (self.layout.clone / "ok.txt").write_text("ordinary text\n", encoding="utf-8")
        run = self.run_subprocess

        def warn_on_add(args, **kwargs):
            res = run(args, **kwargs)
            if args[1] == "add":
                warn = f"warning: could not open directory '{key}/': Permission denied\n".encode()
                return subprocess.CompletedProcess(res.args, 0, res.stdout, warn)
            return res

        self.env.clock.advance(1)
        with mock.patch.object(self, "run_subprocess", side_effect=warn_on_add):
            sc.switch(self.env)
        self.assert_blocked("quiescence_failed", "preserve_scan_or_tree_failed")
        self.assertNotIn(key, json.dumps(self.env.journal()))
        self.assertEqual(list(self.layout.tmp.iterdir()), [])

    def test_unreadable_worktree_directories_block_handoff_without_partial_tree(self):
        if os.geteuid() == 0:
            self.skipTest("root bypasses POSIX directory mode restrictions")
        # Git exits 0 with a stderr warning for 000/111 dirs and for 444 dirs containing subdirs.
        modes = (
            ("unreadable-000", 0o000, False, False),
            ("exec-only-111", 0o111, False, False),
            ("nonsearch-444-nested-dir", 0o444, True, False),
            ("tracked-unreadable-000", 0o000, False, True),
        )
        for label, mode, nested_dir, tracked in modes:
            with self.subTest(mode=label):
                with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                    layout = Layout(tmp).make()
                    layout.clone.mkdir()
                    env, path = sc.handoff_bench(str(RULES), str(TASKS))
                    git = RealGit(layout, "unused", env.core.rules.get("preserve_manifest.excludes"), None)
                    git._git(["init", "-q"], cwd=layout.clone)
                    # Also verify core.autocrlf=true does not mask unreadable-dir warnings.
                    git._git(["config", "core.autocrlf", "true"], cwd=layout.clone)
                    (layout.clone / "ok.txt").write_text("ordinary text\n", encoding="utf-8")
                    secret_dir_name = "private-" + corpus()["github-oauth"]
                    blocked = layout.clone / secret_dir_name
                    target_dir = blocked / "inner" if nested_dir else blocked
                    target_dir.mkdir(parents=True)
                    (target_dir / "work.txt").write_text("unpreserved work\n", encoding="utf-8")
                    if tracked:
                        git._git(["add", "-A"], cwd=layout.clone)
                        base_tree = git._git(["write-tree"], cwd=layout.clone).stdout.strip()
                        base_commit = git._git(["commit-tree", base_tree, "-m", "base"], cwd=layout.clone).stdout.strip()
                        git._git(["update-ref", "--no-deref", "HEAD", base_commit], cwd=layout.clone)
                    os.chmod(blocked, mode)
                    try:
                        with (mock.patch.object(env.ports.git, "git_write_tree_oid",
                                                side_effect=lambda _p, **kw: git.git_write_tree_oid(layout.clone, **kw)),
                              mock.patch.object(env.ports.git, "iter_included_files",
                                                side_effect=lambda _p, *, tree_oid=None: git.iter_included_files(
                                                    layout.clone, tree_oid=tree_oid))):
                            env.clock.advance(1)
                            sc.switch(env)
                    finally:
                        os.chmod(blocked, 0o700)
                    self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
                    retries = env.core.rules.get("handoff_failure_policy.max_attempts.quiescence_failed")
                    self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["attempts"]["quiescence_failed"], retries + 1)
                    self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
                    journal = json.dumps(env.journal())
                    self.assertIn("preserve_scan_or_tree_failed", journal)
                    self.assertNotIn(secret_dir_name, journal)
                    self.assertEqual(list(layout.tmp.iterdir()), [])

    def test_directory_becoming_unreadable_before_commit_blocks_preserve_commit(self):
        if os.geteuid() == 0:
            self.skipTest("root bypasses POSIX directory mode restrictions")
        (self.layout.clone / "ok.txt").write_text("ordinary text\n", encoding="utf-8")
        private = self.layout.clone / "private"
        private.mkdir()
        (private / "work.txt").write_text("important work\n", encoding="utf-8")
        self.addCleanup(lambda: os.chmod(private, 0o700))

        def chmod_then_commit(_path, branch, message, *, expected_tree_oid):
            os.chmod(private, 0o000)
            return self.git.preserve_commit(self.layout.clone, branch, message, expected_tree_oid=expected_tree_oid)

        self.env.clock.advance(1)
        with mock.patch.object(self.env.ports.git, "preserve_commit", side_effect=chmod_then_commit) as commit:
            sc.switch(self.env)
        commit.assert_called_once()
        self.assert_blocked("quiescence_failed", "preserve_scan_or_tree_failed")
        self.assertEqual(self.env.task(sc.HANDOFF)["handoff_record"]["attempts"]["preserve_commit_failed"], 1)

    def test_unreadable_excluded_directory_does_not_stop_clean_handoff(self):
        if os.geteuid() == 0:
            self.skipTest("root bypasses POSIX directory mode restrictions")
        (self.layout.clone / "ok.txt").write_text("ordinary text\n", encoding="utf-8")
        excluded_dir = self.layout.clone / "node_modules"
        excluded_dir.mkdir()
        (excluded_dir / "pkg.js").write_text("module.exports = 1;\n", encoding="utf-8")
        os.chmod(excluded_dir, 0o000)
        self.addCleanup(lambda: os.chmod(excluded_dir, 0o700))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (1, 1))

    def test_git_decode_error_blocks_after_quiescence_retries(self):
        run = self.run_subprocess

        def undecodable_output(args, **kwargs):
            if args[1] == "write-tree":
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch.object(self, "run_subprocess", side_effect=undecodable_output):
            sc.switch(self.env)
        self.assert_blocked("quiescence_failed", "preserve_scan_or_tree_failed")
        self.assertEqual(list(self.layout.tmp.iterdir()), [])

    def test_git_spawn_error_blocks_after_quiescence_retries(self):
        self.env.clock.advance(1)
        with mock.patch.object(self, "run_subprocess", side_effect=PermissionError("private details")):
            sc.switch(self.env)
        self.assert_blocked("quiescence_failed", "preserve_scan_or_tree_failed")

    def test_git_listing_timeout_retries_and_preserves_after_clean_reads(self):
        (self.layout.clone / "config.txt").write_text("ordinary text", encoding="utf-8")
        scans = self.env.ports.git.iter_included_files
        run = self.run_subprocess

        def fail_second_listing(args, **kwargs):
            if args[1] == "ls-tree" and scans.call_count == 2:
                raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch.object(self, "run_subprocess", side_effect=fail_second_listing):
            sc.switch(self.env)
        # 2 scans on failed quiescence + 2 on clean quiescence + 1 pre-commit + 1 pre-push.
        self.assertEqual(scans.call_count, 6)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.assertEqual((self.env.ports.git.commit_count, self.env.ports.git.push_count), (1, 1))
        journal = json.dumps(self.env.journal())
        self.assertIn("preserve_scan_or_tree_failed", journal)
        self.assertNotIn("private details", journal)

    def test_blob_timeout_on_precommit_rescan_blocks_after_commit_retries(self):
        target = self.layout.clone / "link"
        target.symlink_to("absent")
        scans = self.env.ports.git.iter_included_files
        run = self.run_subprocess

        def fail_precommit_only(args, **kwargs):
            if args[1] == "cat-file" and scans.call_count % 3 == 0:
                raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch.object(self, "run_subprocess", side_effect=fail_precommit_only):
            sc.switch(self.env)
        self.assert_blocked("preserve_commit_failed", "preserve_scan_incomplete")
        retries = self.env.core.rules.get("handoff_failure_policy.max_attempts.preserve_commit_failed")
        self.assertEqual(scans.call_count, 3 * (retries + 1))

    def test_change_after_scan_prevents_commit_and_is_scanned_on_retry(self):
        def change_then_commit(_path, branch, message, *, expected_tree_oid):
            (self.layout.clone / "config.txt").write_text(corpus()["github-oauth"], encoding="utf-8")
            return self.git.preserve_commit(self.layout.clone, branch, message, expected_tree_oid=expected_tree_oid)

        self.env.clock.advance(1)
        with mock.patch.object(self.env.ports.git, "preserve_commit", side_effect=change_then_commit) as commit:
            sc.switch(self.env)
        commit.assert_called_once()
        self.assert_returned_without_preserving()
        self.assertIn("tree_oid_mismatch", json.dumps(self.env.journal()))

    def test_index_lock_before_scan_requires_quiescence_before_commit(self):
        stage = self.env.ports.git.git_write_tree_oid
        original_stage = stage.side_effect

        def fail_first_stage(path, **kwargs):
            if stage.call_count == 1:
                raise IndexLockError(owner_pid_alive=False)
            return original_stage(path, **kwargs)

        stage.side_effect = fail_first_stage
        self.env.clock.advance(1)
        commit = self.env.ports.git.preserve_commit
        with mock.patch.object(self.env.ports.git, "preserve_commit", wraps=commit) as preserve:
            sc.switch(self.env)
        preserve.assert_called_once()
        self.assertIsNotNone(preserve.call_args.kwargs["expected_tree_oid"])
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        attempts = self.env.task(sc.HANDOFF)["handoff_record"]["attempts"]
        self.assertEqual((attempts["index_lock"], attempts["preserve_commit_failed"]), (1, 1))

    def test_git_timeout_starting_commit_blocks_after_commit_retries(self):
        run = self.run_subprocess

        def fail_reading_head(args, **kwargs):
            if args[1] == "rev-parse":
                raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with (mock.patch.object(self, "run_subprocess", side_effect=fail_reading_head),
              mock.patch.object(self.env.ports.git, "preserve_commit", side_effect=lambda _path, *a, **kw:
                                self.git.preserve_commit(self.layout.clone, *a, **kw))):
            sc.switch(self.env)
        self.assert_blocked("preserve_commit_failed", "git_error")


class PreserveRestartAndRefReconciliation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new_raw = json.loads(RULES.read_text(encoding="utf-8"))
        cls.new_rules = Rules(cls.new_raw)
        cls.new_pats = secret_scan.patterns(cls.new_rules)

    def _old_rules_missing_gho(self):
        raw = copy.deepcopy(self.new_raw)
        patterns = raw["preserve_manifest"]["secret_patterns"]["patterns"]
        replaced = [p.replace("(?:ghp_|ghs_|gho_)", "(?:ghp_|ghs_)") for p in patterns]
        self.assertNotEqual(replaced, patterns)
        raw["preserve_manifest"]["secret_patterns"]["patterns"] = replaced
        old_rules = Rules(raw)
        token = corpus()["github-oauth"]
        self.assertEqual(secret_scan.count(secret_scan.patterns(old_rules), token), 0)
        self.assertEqual(secret_scan.count(self.new_pats, token), 1)
        return raw

    def _upgrade_and_restart(self, env):
        env.ports.faults.armed.clear()
        env.raw = copy.deepcopy(self.new_raw)
        env.rules = Rules(env.raw)
        env.core = DaemonCore(env.rules, env.ports)
        return env.core.restart()

    def _make_real_repo(self, *, rules=None, author_name="Test Runner"):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT))
        layout = Layout(tmp).make()
        layout.clone.mkdir()
        env, path = sc.handoff_bench(rules if rules is not None else str(RULES), str(TASKS))
        extra_env = {
            "GIT_AUTHOR_NAME": author_name,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_AUTHOR_EMAIL": "runner@example.invalid",
            "GIT_COMMITTER_EMAIL": "runner@example.invalid",
        }
        git = RealGit(layout, "unused", env.core.rules.get("preserve_manifest.excludes"), None,
                      extra_env=extra_env)
        real_run = subprocess.run

        def local_plumbing_only(args, **kwargs):
            self.assertEqual(args[0], "git")
            self.assertNotIn(args[1], {"push", "fetch", "pull", "ls-remote", "clone"})
            return real_run(args, **kwargs)

        self.enterContext(mock.patch("subprocess.run", side_effect=local_plumbing_only))
        git._git(["init", "-q"], cwd=layout.clone)
        (layout.clone / "base.txt").write_text("base\n", encoding="utf-8")
        git._git(["add", "base.txt"], cwd=layout.clone)
        base_tree = git._git(["write-tree"], cwd=layout.clone).stdout.strip()
        base_commit = git._git(["commit-tree", base_tree, "-m", "base"], cwd=layout.clone).stdout.strip()
        git._git(["update-ref", "--no-deref", "HEAD", base_commit], cwd=layout.clone)
        git._git(["update-ref", "refs/remotes/origin/main", base_commit], cwd=layout.clone)
        env.ports.store.tamper(lambda d: d["tasks"][sc.HANDOFF]["lease_record"].update(base_sha=base_commit))
        self.enterContext(mock.patch.object(
            env.ports.git, "base_sha", side_effect=lambda _task_id=None: base_commit))
        self.enterContext(mock.patch.object(
            env.ports.git, "git_write_tree_oid",
            side_effect=lambda _p, **kw: git.git_write_tree_oid(layout.clone, **kw)))
        self.enterContext(mock.patch.object(
            env.ports.git, "iter_included_files",
            side_effect=lambda _p, **kw: git.iter_included_files(layout.clone, **kw)))
        self.enterContext(mock.patch.object(
            env.ports.git, "iter_unpushed_commit_files",
            side_effect=lambda _p, commit_ref, base_sha, **kw: git.iter_unpushed_commit_files(
                layout.clone, commit_ref, base_sha, **kw)))
        self.enterContext(mock.patch.object(
            env.ports.git, "preserve_commit",
            side_effect=lambda _p, *a, **kw: git.preserve_commit(layout.clone, *a, **kw)))
        self.enterContext(mock.patch.object(
            env.ports.git, "commit_tree_oid",
            side_effect=lambda _p, sha: git.commit_tree_oid(layout.clone, sha)))
        self.enterContext(mock.patch.object(
            env.ports.git, "find_commit_by_tree",
            side_effect=lambda branch, oid: git.find_commit_by_tree(branch, oid)))
        return layout, env, path, git, base_commit, real_run

    def _local_git_commit(self, layout, git, message="local commit", *, parents=None, env=None, update_head=True):
        git._git(["add", "-A"], cwd=layout.clone)
        tree = git._git(["write-tree"], cwd=layout.clone).stdout.strip()
        cmd = ["commit-tree", tree]
        if parents is None:
            head = git._git(["rev-parse", "HEAD"], cwd=layout.clone).stdout.strip()
            parents = [head]
        for parent in parents:
            cmd += ["-p", parent]
        cmd += ["-m", message]
        sha = git._git(cmd, cwd=layout.clone, env=env).stdout.strip()
        if update_head:
            git._git(["update-ref", "--no-deref", "HEAD", sha], cwd=layout.clone)
        return sha

    def test_restart_recovery_scans_recovered_commit_before_push_mock(self):
        token = corpus()["github-oauth"]
        points = (
            ("handoff:preserve:after_local_commit_unrecorded", "none"),
            ("handoff:preserve:after_local_commit_recorded", "local_committed"),
        )
        for point, expected_pres in points:
            for clean_worktree in (False, True):
                with self.subTest(point=point, clean_worktree=clean_worktree):
                    env, path = sc.handoff_bench(self._old_rules_missing_gho(), str(TASKS))
                    env.ports.worktree.write(path, "src/config.txt", token + "\n")
                    env.clock.advance(1)
                    env.ports.faults.arm(point)
                    hit = env.crash(lambda: sc.switch(env))
                    self.assertEqual(hit, point)
                    self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (1, 0))
                    self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["preservation_state"], expected_pres)
                    if clean_worktree:
                        env.ports.worktree.write(path, "src/config.txt", "clean\n")

                    self._upgrade_and_restart(env)
                    self.assertEqual(
                        (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                         env.lease(sc.HANDOFF)["status"]),
                        ("returned", "R-10", "revoked"),
                    )
                    self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (1, 0))
                    self.assertEqual(env.ports.git.remote, {})
                    self.assertFalse(env.ports.credentials.is_active("preserve_credential", sc.HANDOFF))
                    self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)
                    self.assertNotIn(token, json.dumps(env.core.snapshot()))
                    push_hits = [r for r in env.journal()
                                 if r["kind"] == "result_record" and r["action"] == "preserve_push"
                                 and r["outcome"] == "secret_detected"]
                    self.assertEqual(len(push_hits), 1)
                    self.assertEqual(push_hits[0]["args"]["files"], ["src/config.txt"])

    def test_recovery_decision_retry_scans_local_commit_before_push(self):
        token = corpus()["github-oauth"]
        env, path = sc.handoff_bench(self._old_rules_missing_gho(), str(TASKS))
        env.ports.worktree.write(path, "src/config.txt", token + "\n")
        env.ports.git.inject("push", [PushFailed("permission_denied")])
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
        self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["preservation_state"], "local_committed")
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (1, 0))
        env.ports.worktree.write(path, "src/config.txt", "clean\n")
        env.ports.git.injected["push"] = []

        env.raw = copy.deepcopy(self.new_raw)
        env.rules = Rules(env.raw)
        env.core = DaemonCore(env.rules, env.ports)
        env.event("recovery_decision", sc.HANDOFF, recovery_ref="REC-SECRET", action="retry")
        self.assertEqual(
            (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
             env.lease(sc.HANDOFF)["status"]),
            ("returned", "R-10", "revoked"),
        )
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (1, 0))
        self.assertEqual(env.ports.git.remote, {})
        self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)
        self.assertNotIn(token, json.dumps(env.core.snapshot()))

    def test_restart_recovery_scans_real_git_commit_tree_ignoring_worktree_and_replace(self):
        token = corpus()["github-oauth"]
        for point in ("handoff:preserve:after_local_commit_unrecorded",
                      "handoff:preserve:after_local_commit_recorded"):
            with self.subTest(point=point):
                layout, env, _path, git, base_commit, _run = self._make_real_repo(
                    rules=self._old_rules_missing_gho())
                branch = env.lease(sc.HANDOFF)["branch"]
                target = layout.clone / "src/config.txt"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(token + "\n", encoding="utf-8")
                env.clock.advance(1)
                env.ports.faults.arm(point)
                self.assertEqual(env.crash(lambda: sc.switch(env)), point)
                self.assertEqual(env.ports.git.push_count, 0)
                wip_sha = git._git(["rev-parse", f"refs/heads/{branch}"], cwd=layout.clone).stdout.strip()
                self.assertEqual(
                    git._git(["rev-list", "--count", f"refs/heads/{branch}", f"^{base_commit}"],
                             cwd=layout.clone).stdout.strip(),
                    "1",
                )
                # Clean the worktree file and replace the commit object with a clean commit;
                # pre-push scanning must still inspect the real commit tree.
                target.write_text("clean\n", encoding="utf-8")
                clean_tree = git.git_write_tree_oid(layout.clone)
                clean_commit = git._git(["commit-tree", clean_tree, "-p", base_commit, "-m", "clean"],
                                        cwd=layout.clone).stdout.strip()
                git._git(["replace", wip_sha, clean_commit], cwd=layout.clone)

                self._upgrade_and_restart(env)
                self.assertEqual(
                    (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                     env.lease(sc.HANDOFF)["status"]),
                    ("returned", "R-10", "revoked"),
                )
                self.assertEqual(env.ports.git.push_count, 0)
                self.assertEqual(env.ports.git.remote, {})
                self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)
                self.assertNotIn(token, json.dumps(env.core.snapshot()))

    def test_prepush_commit_scan_timeout_retries_or_blocks_without_pushing(self):
        for persistent in (False, True):
            with self.subTest(persistent=persistent):
                layout, env, _path, git, base_commit, real_run = self._make_real_repo()
                branch = env.lease(sc.HANDOFF)["branch"]
                (layout.clone / "work.txt").write_text("ordinary text\n", encoding="utf-8")
                env.clock.advance(1)
                env.ports.faults.arm("handoff:preserve:after_local_commit_recorded")
                self.assertEqual(env.crash(lambda: sc.switch(env)),
                                 "handoff:preserve:after_local_commit_recorded")
                wip_sha = env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]
                failed_once = {"n": 0}

                def fail_commit_read(args, **kwargs):
                    if args[1] == "cat-file" and len(args) >= 4 and args[2] == "commit" and args[3] == wip_sha:
                        if persistent or failed_once["n"] == 0:
                            failed_once["n"] += 1
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
                    return real_run(args, **kwargs)

                with mock.patch("subprocess.run", side_effect=fail_commit_read):
                    env.restart()

                journal = json.dumps(env.journal())
                self.assertIn("preserve_scan_incomplete", journal)
                self.assertNotIn("private details", journal)
                self.assertEqual(
                    git._git(["rev-list", "--count", f"refs/heads/{branch}", f"^{base_commit}"],
                             cwd=layout.clone).stdout.strip(),
                    "1",
                )
                if persistent:
                    self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
                    self.assertEqual(env.ports.git.push_count, 0)
                    self.assertEqual(env.ports.git.remote, {})
                else:
                    self.assertEqual(env.state(sc.HANDOFF), "leased")
                    self.assertEqual(env.ports.git.push_count, 1)
                    self.assertEqual(env.ports.git.remote[branch], wip_sha)
                    self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["attempts"]["preserve_push_failed"], 1)

    def test_timeout_after_refs_advance_reconciles_without_duplicate_wip_commits(self):
        scenarios = (
            "final_rev_parse_timeout",
            "head_update_timeout_before_write",
            "head_update_timeout_after_write",
            "branch_update_timeout_after_write",
        )
        for mode in scenarios:
            with self.subTest(mode=mode):
                layout, env, _path, git, base_commit, real_run = self._make_real_repo()
                branch = env.lease(sc.HANDOFF)["branch"]
                branch_ref = f"refs/heads/{branch}"
                (layout.clone / "work.txt").write_text("work\n", encoding="utf-8")
                state = {"triggered": False, "first_commit": None, "refs_at_timeout": None}

                def inject_timeout(args, **kwargs):
                    self.assertEqual(args[0], "git")
                    self.assertNotIn(args[1], {"push", "fetch", "pull", "ls-remote", "clone"})
                    if not state["triggered"]:
                        if mode == "final_rev_parse_timeout" and args[1] == "rev-parse" and len(args) >= 3 and args[2].endswith("^{tree}"):
                            state["triggered"] = True
                            state["first_commit"] = args[2].removesuffix("^{tree}")
                            b_sha = real_run(["git", "rev-parse", branch_ref], cwd=layout.clone,
                                             capture_output=True, text=True).stdout.strip()
                            h_sha = real_run(["git", "rev-parse", "HEAD"], cwd=layout.clone,
                                             capture_output=True, text=True).stdout.strip()
                            state["refs_at_timeout"] = (b_sha, h_sha)
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
                        if mode == "head_update_timeout_before_write" and args[1] == "update-ref" and "HEAD" in args:
                            state["triggered"] = True
                            state["first_commit"] = args[-1]
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
                        if mode == "head_update_timeout_after_write" and args[1] == "update-ref" and "HEAD" in args:
                            state["triggered"] = True
                            state["first_commit"] = args[-1]
                            real_run(args, **kwargs)
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
                        if mode == "branch_update_timeout_after_write" and args[1] == "update-ref" and branch_ref in args:
                            state["triggered"] = True
                            state["first_commit"] = args[-1]
                            real_run(args, **kwargs)
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
                    return real_run(args, **kwargs)

                env.clock.advance(1)
                with mock.patch("subprocess.run", side_effect=inject_timeout):
                    sc.switch(env)

                self.assertTrue(state["triggered"])
                first_commit = state["first_commit"]
                self.assertIsNotNone(first_commit)
                if mode == "final_rev_parse_timeout":
                    self.assertEqual(state["refs_at_timeout"], (first_commit, first_commit))
                self.assertEqual(env.state(sc.HANDOFF), "leased")
                hr = env.task(sc.HANDOFF)["handoff_record"]
                self.assertEqual(hr["attempts"]["preserve_commit_failed"], 1)
                self.assertEqual(hr["wip_commit_sha"], first_commit)
                self.assertEqual(env.ports.git.push_count, 1)
                self.assertEqual(env.ports.git.remote[branch], first_commit)
                self.assertEqual(
                    git._git(["rev-list", "--count", branch_ref, f"^{base_commit}"],
                             cwd=layout.clone).stdout.strip(),
                    "1",
                )
                self.assertEqual(git._git(["rev-parse", branch_ref], cwd=layout.clone).stdout.strip(), first_commit)
                self.assertEqual(git._git(["rev-parse", "HEAD"], cwd=layout.clone).stdout.strip(), first_commit)
                self.assertNotIn("private details", json.dumps(env.journal()))

    def test_preserve_commit_reconciliation_distinguishes_new_lease_on_identical_tree(self):
        layout, env, _path, git, base_commit, _run = self._make_real_repo(author_name="온전 시험")
        branch = env.lease(sc.HANDOFF)["branch"]
        (layout.clone / "work.txt").write_text("same content\n", encoding="utf-8")
        tree = git.git_write_tree_oid(layout.clone)
        msg1 = f"WIP lease_id=L1 lease_generation=1 tree={tree}"
        msg2 = f"WIP lease_id=L2 lease_generation=2 tree={tree}"

        first = git.preserve_commit(layout.clone, branch, msg1, expected_tree_oid=tree)
        reconciled = git.preserve_commit(layout.clone, branch, msg1, expected_tree_oid=tree)
        self.assertEqual(reconciled, first)
        self.assertEqual(
            git._git(["rev-list", "--count", f"refs/heads/{branch}", f"^{base_commit}"],
                     cwd=layout.clone).stdout.strip(),
            "1",
        )

        second = git.preserve_commit(layout.clone, branch, msg2, expected_tree_oid=tree)
        self.assertNotEqual(second["wip_commit_sha"], first["wip_commit_sha"])
        self.assertEqual(second["commit_tree_oid"], tree)
        self.assertEqual(
            git._git(["rev-list", "--count", f"refs/heads/{branch}", f"^{base_commit}"],
                     cwd=layout.clone).stdout.strip(),
            "2",
        )
        self.assertEqual(git.preserve_commit(layout.clone, branch, msg2, expected_tree_oid=tree), second)
        self.assertEqual(
            git._git(["rev-list", "--count", f"refs/heads/{branch}", f"^{base_commit}"],
                     cwd=layout.clone).stdout.strip(),
            "2",
        )

    def test_unpushed_ancestor_commit_secret_blocks_handoff_mock(self):
        for label in ("github-oauth", "json-api-key-sendgrid"):
            with self.subTest(case=label):
                secret = corpus()[label]
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                env.ports.worktree.write(path, "src/config.txt", secret + "\n")
                env.ports.git.commit_local(path, message="add credential")
                env.ports.worktree.delete(path, "src/config.txt")
                env.ports.git.commit_local(path, message="remove credential")
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(
                    (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                     env.lease(sc.HANDOFF)["status"]),
                    ("returned", "R-10", "revoked"),
                )
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
                self.assertEqual(env.ports.git.remote, {})
                self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)
                self.assertNotIn(secret, json.dumps(env.core.snapshot()))

    def test_unpushed_ancestor_commit_secret_blocks_handoff_real_git(self):
        cases = (
            ("removed-gho", corpus()["github-oauth"].encode() + b"\n"),
            ("removed-sendgrid-json", corpus()["json-api-key-sendgrid"].encode() + b"\n"),
            ("removed-past-2mb", b"\xff\x00" + b" " * 2_000_256 + corpus()["github-oauth"].encode() + b"\n"),
        )
        for label, payload in cases:
            with self.subTest(case=label):
                layout, env, _path, git, _base_commit, _run = self._make_real_repo()
                branch = env.lease(sc.HANDOFF)["branch"]
                target = layout.clone / "src/config.txt"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                self._local_git_commit(layout, git, "add credential")
                target.unlink()
                self._local_git_commit(layout, git, "remove credential")
                # The worktree and HEAD tree are completely clean, yet HEAD's ancestor holds the secret.
                self.assertEqual(handoff.secret_files(env.core, _path), ([], 0))
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(
                    (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                     env.lease(sc.HANDOFF)["status"]),
                    ("returned", "R-10", "revoked"),
                )
                self.assertEqual(env.ports.git.push_count, 0)
                self.assertEqual(env.ports.git.remote, {})
                self.assertIsNone(git._optional_ref(f"refs/heads/{branch}", layout.clone))
                self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)

    def test_unpushed_excluded_file_merge_orphan_and_metadata_secrets_blocked_real_git(self):
        token = corpus()["github-oauth"]
        for mode in ("excluded_env", "merge_side_parent", "orphan_chain", "commit_message", "author_header"):
            with self.subTest(mode=mode):
                layout, env, _path, git, base_commit, _run = self._make_real_repo()
                if mode == "excluded_env":
                    (layout.clone / ".env").write_text(token + "\n", encoding="utf-8")
                    self._local_git_commit(layout, git, "commit excluded env")
                    # Leave .env on disk: git_write_tree_oid excludes it, so the WIP tree is clean.
                    self.assertEqual(handoff.secret_files(env.core, _path), ([], 0))
                elif mode == "merge_side_parent":
                    (layout.clone / "side.txt").write_text(token + "\n", encoding="utf-8")
                    side = self._local_git_commit(layout, git, "side secret", parents=[base_commit], update_head=False)
                    (layout.clone / "side.txt").unlink()
                    self._local_git_commit(layout, git, "clean merge", parents=[base_commit, side])
                elif mode == "orphan_chain":
                    (layout.clone / "orphan.txt").write_text(token + "\n", encoding="utf-8")
                    o1 = self._local_git_commit(layout, git, "orphan secret", parents=[])
                    (layout.clone / "orphan.txt").unlink()
                    self._local_git_commit(layout, git, "orphan clean", parents=[o1])
                elif mode == "commit_message":
                    self._local_git_commit(layout, git, f"oops {token}")
                elif mode == "author_header":
                    self._local_git_commit(layout, git, "clean message", env={"GIT_AUTHOR_NAME": token})

                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(
                    (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                     env.lease(sc.HANDOFF)["status"]),
                    ("returned", "R-10", "revoked"),
                )
                self.assertEqual(env.ports.git.push_count, 0)
                self.assertEqual(env.ports.git.remote, {})
                self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)
                self.assertNotIn(token, json.dumps(env.core.snapshot()))

    def test_restart_and_retry_scan_unpushed_ancestors_ignoring_replace_and_ref_tampering_real_git(self):
        token = corpus()["github-oauth"]
        modes = (
            "after_local_commit_unrecorded",
            "after_local_commit_recorded",
            "recovery_decision_retry",
        )
        for mode in modes:
            with self.subTest(mode=mode):
                layout, env, _path, git, base_commit, _run = self._make_real_repo(
                    rules=self._old_rules_missing_gho())
                branch = env.lease(sc.HANDOFF)["branch"]
                target = layout.clone / "src/config.txt"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(token + "\n", encoding="utf-8")
                c1 = self._local_git_commit(layout, git, "commit secret under old rules")
                secret_blob = git._git(["rev-parse", f"{c1}:src/config.txt"], cwd=layout.clone).stdout.strip()
                target.unlink()
                c2 = self._local_git_commit(layout, git, "remove secret before handoff")
                env.clock.advance(1)
                if mode == "recovery_decision_retry":
                    env.ports.git.inject("push", [PushFailed("permission_denied")])
                    sc.switch(env)
                    self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
                    self.assertEqual(env.task(sc.HANDOFF)["handoff_record"]["preservation_state"], "local_committed")
                    env.ports.git.injected["push"] = []
                else:
                    point = f"handoff:preserve:{mode}"
                    env.ports.faults.arm(point)
                    self.assertEqual(env.crash(lambda: sc.switch(env)), point)
                self.assertEqual(env.ports.git.push_count, 0)
                wip_sha = git._git(["rev-parse", f"refs/heads/{branch}"], cwd=layout.clone).stdout.strip()
                # Confirm the WIP commit tree itself is clean while its ancestor c1 holds the secret.
                self.assertEqual(handoff.secret_files(env.core, _path, git.commit_tree_oid(layout.clone, wip_sha)), ([], 0))
                # Tamper with git replace (both commit and blob) and local origin/main ref.
                clean_blob = git._git(["hash-object", "-w", "base.txt"], cwd=layout.clone).stdout.strip()
                git._git(["replace", secret_blob, clean_blob], cwd=layout.clone)
                git._git(["replace", c1, base_commit], cwd=layout.clone)
                git._git(["update-ref", "refs/remotes/origin/main", c2], cwd=layout.clone)

                if mode == "recovery_decision_retry":
                    env.raw = copy.deepcopy(self.new_raw)
                    env.rules = Rules(env.raw)
                    env.core = DaemonCore(env.rules, env.ports)
                    env.event("recovery_decision", sc.HANDOFF, recovery_ref="REC-ANCESTOR", action="retry")
                else:
                    self._upgrade_and_restart(env)

                self.assertEqual(
                    (env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                     env.lease(sc.HANDOFF)["status"]),
                    ("returned", "R-10", "revoked"),
                )
                self.assertEqual(env.ports.git.push_count, 0)
                self.assertEqual(env.ports.git.remote, {})
                self.assertFalse(env.ports.credentials.is_active("preserve_credential", sc.HANDOFF))
                self.assertEqual(secret_scan.count_in(self.new_pats, env.core.snapshot()), 0)
                self.assertNotIn(token, json.dumps(env.core.snapshot()))
                push_hits = [r for r in env.journal()
                             if r["kind"] == "result_record" and r["action"] == "preserve_push"
                             and r["outcome"] == "secret_detected"]
                self.assertEqual(len(push_hits), 1)
                self.assertIn(f"{c1[:12]}:src/config.txt", push_hits[0]["args"]["files"])

    def test_clean_local_commits_preserve_and_push_normally_real_git(self):
        layout, env, _path, git, base_commit, _run = self._make_real_repo()
        branch = env.lease(sc.HANDOFF)["branch"]
        (layout.clone / "step1.txt").write_text("first clean commit\n", encoding="utf-8")
        self._local_git_commit(layout, git, "clean commit 1")
        (layout.clone / "step2.txt").write_text("second clean commit\n", encoding="utf-8")
        self._local_git_commit(layout, git, "clean commit 2")
        (layout.clone / "uncommitted.txt").write_text("uncommitted clean work\n", encoding="utf-8")
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "leased")
        self.assertEqual(env.ports.git.push_count, 1)
        wip_sha = env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]
        self.assertEqual(env.ports.git.remote[branch], wip_sha)
        self.assertEqual(
            git._git(["rev-list", "--count", wip_sha, f"^{base_commit}"], cwd=layout.clone).stdout.strip(),
            "3",
        )

    def test_unpushed_ancestor_scan_timeout_and_invalid_base_fail_closed(self):
        for persistent in (False, True):
            with self.subTest(persistent=persistent):
                layout, env, _path, git, _base_commit, real_run = self._make_real_repo()
                (layout.clone / "work.txt").write_text("ordinary text\n", encoding="utf-8")
                self._local_git_commit(layout, git, "clean local commit")
                env.clock.advance(1)
                env.ports.faults.arm("handoff:preserve:after_local_commit_recorded")
                self.assertEqual(env.crash(lambda: sc.switch(env)),
                                 "handoff:preserve:after_local_commit_recorded")
                wip_sha = env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]
                hits = {"n": 0}

                def fail_rev_list(args, **kwargs):
                    if args[1] == "rev-list" and wip_sha in args:
                        if persistent or hits["n"] == 0:
                            hits["n"] += 1
                            raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
                    return real_run(args, **kwargs)

                with mock.patch("subprocess.run", side_effect=fail_rev_list):
                    env.restart()

                journal = json.dumps(env.journal())
                self.assertIn("preserve_scan_incomplete", journal)
                self.assertNotIn("private details", journal)
                if persistent:
                    self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
                    self.assertEqual(env.ports.git.push_count, 0)
                    self.assertEqual(env.ports.git.remote, {})
                else:
                    self.assertEqual(env.state(sc.HANDOFF), "leased")
                    self.assertEqual(env.ports.git.push_count, 1)

        # Invalid/unknown base_sha fails closed before pushing.
        layout, env, _path, git, _base_commit, _run = self._make_real_repo()
        (layout.clone / "work.txt").write_text("ordinary text\n", encoding="utf-8")
        env.clock.advance(1)
        env.ports.faults.arm("handoff:preserve:after_local_commit_recorded")
        self.assertEqual(env.crash(lambda: sc.switch(env)),
                         "handoff:preserve:after_local_commit_recorded")
        env.ports.store.tamper(lambda d: d["tasks"][sc.HANDOFF]["lease_record"].update(base_sha="0" * 40))
        env.restart()
        self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
        self.assertEqual(env.ports.git.push_count, 0)
        self.assertEqual(env.ports.git.remote, {})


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

    def test_preflight_rejects_a_path_shape_exception_for_bare_aws_keys(self):
        original = json.loads(RULES.read_text(encoding="utf-8"))
        patterns = original["preserve_manifest"]["secret_patterns"]["patterns"]
        index, = (i for i, pattern in enumerate(patterns) if "[A-Za-z0-9+/]{40}" in pattern)
        # The round 2 pattern mistook any lowercase or lowerCamelCase path for a public value.
        patterns[index] = (r"(?<![A-Za-z0-9_+/])(?!(?<=[.#])/)"
                           r"(?!(?:[a-z]{3,}(?:[A-Z][a-z]+)*/){2,}"
                           r"(?:[a-z]{3,}(?:[A-Z][a-z]+)*)?(?![A-Za-z0-9_+/]))"
                           r"(?![A-Fa-f0-9]{40})[A-Za-z0-9+/]{40}(?![A-Za-z0-9_+/])")
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "rules.json"
            path.write_text(json.dumps(original), encoding="utf-8")
            failures = secret_scan_preflight.missing_cases(path)
        self.assertIn("missing-format:bare-aws-secret-key-path-shaped", failures)
        self.assertIn("missing-format:bare-aws-secret-key-path-shaped-json", failures)

    def test_preflight_rejects_mixed_case_requirement_for_bare_aws_keys(self):
        original = json.loads(RULES.read_text(encoding="utf-8"))
        patterns = original["preserve_manifest"]["secret_patterns"]["patterns"]
        index, = (i for i, pattern in enumerate(patterns) if "[A-Za-z0-9+/]{40}" in pattern)
        # Round 8 required both uppercase and lowercase letters, missing single-case bare keys.
        patterns[index] = (
            r"(?<![A-Za-z0-9_+/])(?<![A-Za-z0-9][.-])(?!(?<=\.)/)(?!(?<=#)/)"
            r"(?![A-Fa-f0-9]{40})(?=[A-Za-z0-9+/]{0,39}[A-Z])(?=[A-Za-z0-9+/]{0,39}[a-z])"
            r"(?!properties/required/(?:additionalProperties)(?=[ \t]+\())"
            r"[A-Za-z0-9+/]{40}(?![A-Za-z0-9_+/])(?![.-][A-Za-z0-9])"
        )
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "rules.json"
            path.write_text(json.dumps(original), encoding="utf-8")
            failures = secret_scan_preflight.missing_cases(path)
        for label in (
            "bare-aws-secret-key-upper",
            "bare-aws-secret-key-upper-symbols",
            "bare-aws-secret-key-lower",
            "bare-aws-secret-key-lower-symbols",
            "bare-aws-secret-key-digits-symbols",
        ):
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
