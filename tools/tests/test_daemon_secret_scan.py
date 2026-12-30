"""Synthetic credentials and local Git objects only. No provider calls or remote pushes.

Values are assembled at runtime so fixture source cannot be confused with a credential.
Git integration tests use disposable repositories and mock the push boundary.
"""
import contextlib
import copy
import os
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
from daemon.core import DaemonCore, Rules, handoff, secret_scan
from daemon.core.handoff import secret_files
from daemon.core.ports import CommitFailed, IndexLockError, PushFailed, QueryUnavailable, SimulatedCrash
from daemon.mock_env import MockEnv
from daemon.runner_verify import cli, daemon_main, secret_scan_preflight, static_checks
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
        self.assertEqual(len(corpus()), 85)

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

    def test_serialized_json_strings_keep_assignment_context(self):
        digest = "c3" * 32
        example = json.dumps({"sha256": digest, "api_key": "short"})
        snippet = corpus()["json-api-key"]
        self.assertEqual(secret_scan.count(self.pats, json.dumps({"example": example})), 0)
        for data in ({"example": [snippet]}, {snippet: "example"}):
            with self.subTest(location="key" if snippet in data else "value"):
                self.assertEqual(secret_scan.count(self.pats, json.dumps(data)), 1)
        mixed = json.dumps({"sha256": digest, "unlabelled": "a1" * 32})
        self.assertEqual(secret_scan.count(self.pats, "+" + json.dumps({"example": mixed})), 1)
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


class HistoryScan(unittest.TestCase):
    """preserve_history (audit6): a secret committed earlier and removed from the worktree is still
    carried by the push, so the history the adapter reports is scanned at every preserve boundary.
    An unreadable history fails closed: it must never push what it could not scan."""

    @classmethod
    def setUpClass(cls):
        cls.rules = Rules(json.loads(RULES.read_text(encoding="utf-8")))
        cls.pats = secret_scan.patterns(cls.rules)

    def test_secret_in_committed_history_stops_handoff(self):
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        env.ports.git.record_history("commit:" + "d" * 40, "wip\n+token = '" + "AKIA" + "Z" * 16 + "'\n")
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual((env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"],
                          env.lease(sc.HANDOFF)["status"]), ("returned", "R-10", "revoked"))
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))
        self.assertEqual(secret_scan.count_in(self.pats, env.journal()), 0)

    def test_history_hit_is_also_caught_at_commit_and_push_boundaries(self):
        # History that appears after confirm_quiescent is still caught at preserve_commit, and history
        # that appears after the commit is still caught at preserve_push: nothing leaves unscanned.
        secret = "sk-ant-" + "api03-" + "z" * 40
        for clean_calls, commits, pushes in ((1, 0, 0), (2, 1, 0)):
            with self.subTest(clean_calls=clean_calls):
                env, path = sc.handoff_bench(str(RULES), str(TASKS))
                calls = []

                def history(worktree, base, tip):
                    calls.append(1)
                    return [] if len(calls) <= clean_calls else [("commit:" + "e" * 40, "+ " + secret)]

                env.ports.git.history_texts = history
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual((env.state(sc.HANDOFF), env.task(sc.HANDOFF)["task_state"]["return_code"]),
                                 ("returned", "R-10"))
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (commits, pushes))
                self.assertEqual(secret_scan.count_in(self.pats, env.journal()), 0)

    def test_clean_history_does_not_stop_handoff(self):
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        env.ports.git.record_history("commit:" + "d" * 40, "wip\n+ordinary docs\n")
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "leased")
        self.assertEqual(env.ports.git.push_count, 1)

    def test_unreadable_history_fails_closed(self):
        # quiescence_failed retries (max_attempts 3) then stops at handoff_blocked: never pushed.
        env, path = sc.handoff_bench(str(RULES), str(TASKS))
        env.ports.git.inject("history_texts", [QueryUnavailable("no log")] * 6)
        env.clock.advance(1)
        sc.switch(env)
        self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
        self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (0, 0))

    def test_unreadable_history_at_commit_or_push_boundary_fails_closed(self):
        for clean_calls, commits in ((1, 0), (2, 1)):
            with self.subTest(clean_calls=clean_calls):
                env, _path = sc.handoff_bench(str(RULES), str(TASKS))
                calls = []

                def history(worktree, base, tip):
                    calls.append(1)
                    if len(calls) > clean_calls:
                        raise QueryUnavailable("unreadable history fixture")
                    return []

                env.ports.git.history_texts = history
                env.clock.advance(1)
                sc.switch(env)
                self.assertEqual(env.state(sc.HANDOFF), "handoff_blocked")
                self.assertEqual((env.ports.git.commit_count, env.ports.git.push_count), (commits, 0))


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


class RealPreserveScan(unittest.TestCase):
    """Use real Git plumbing up to the push boundary, including the lease's base commit."""

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.layout = Layout(tmp).make()
        self.layout.clone.mkdir()
        self.env, _ = sc.handoff_bench(str(RULES), str(TASKS))
        self.path = str(self.layout.clone)
        self.git = RealGit(self.layout, "unused", self.env.core.rules.get("preserve_manifest.excludes"), None)
        self.git._git(["init", "-q"])
        self.base = self.local_commit("base", parents=[])
        self.git._git(["update-ref", "refs/remotes/origin/main", self.base])
        self.env.ports.store.tamper(lambda d: d["tasks"][sc.HANDOFF]["lease_record"].update(base_sha=self.base))
        self.enterContext(mock.patch.object(self.env.ports, "git", self.git))
        self.enterContext(mock.patch.object(self.env.ports.worktree, "path_for", return_value=self.path))
        self.commit = self.enterContext(mock.patch.object(self.git, "preserve_commit", wraps=self.git.preserve_commit))
        self.push = self.enterContext(mock.patch.object(self.git, "push", side_effect=lambda branch, sha: sha))
        self.enterContext(mock.patch.object(self.git, "remote_ref", return_value=None))

    def local_commit(self, message, *, parents=None, author=None):
        self.git._git(["add", "-A"])
        tree = self.git._git(["write-tree"]).stdout.strip()
        args = ["commit-tree", tree]
        if parents is None:
            parents = [self.git.head_sha(self.path)]
        for parent in parents:
            args.extend(["-p", parent])
        env = {"GIT_AUTHOR_NAME": author} if author else None
        sha = self.git._git(args + ["-m", message], env=env).stdout.strip()
        self.git._git(["update-ref", "--no-deref", "HEAD", sha])
        return sha

    def scan(self):
        return secret_files(self.env.core, self.path, self.git.git_write_tree_oid(self.path))

    def assert_returned_without_preserving(self):
        self.assertEqual(self.env.state(sc.HANDOFF), "returned")
        self.assertEqual(self.env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
        self.assertEqual(self.env.lease(sc.HANDOFF)["status"], "revoked")
        self.commit.assert_not_called()
        self.push.assert_not_called()

    def test_included_files_reads_whole_file_beyond_two_mebibytes(self):
        # Exercise the decoded manifest directly, including the long unbroken prefix.
        content = "z" * 2_500_000 + "\n" + corpus()["aws-long-lived"] + "\n"
        (self.layout.clone / "big.txt").write_text(content, encoding="utf-8")
        files = self.git.included_files(self.path)
        self.assertEqual(files["big.txt"], content)
        self.assertGreater(secret_scan.count(secret_scan.patterns(self.env.core.rules), files["big.txt"]), 0)

    def test_handoff_preserves_the_scanned_tree_when_a_file_changes_during_the_scan(self):
        target = self.layout.clone / "config.txt"
        target.write_text("ordinary text", encoding="utf-8")
        blob = self.git._git(["hash-object", str(target)]).stdout.strip()
        value = corpus()["json-token-with-space"]
        staged_oids, read_blobs = [], []
        run = self.git._git

        def change_during_scan(args, **kwargs):
            command, *params = args
            if command == "commit-tree":
                self.assertEqual(len(staged_oids), 2)
                self.assertEqual(params[:3], [staged_oids[-1], "-p", self.base])
                self.assertEqual(read_blobs, [blob, blob])  # quiescence and precommit
                self.assertEqual(target.read_text(encoding="utf-8"), value)
                index = run(["ls-files", "-s", "--", target.name])
                self.assertEqual(index.stdout.split()[1], blob)
            result = run(args, **kwargs)
            if command == "write-tree":
                staged_oids.append(result.stdout.decode("ascii").strip())
            if command == "ls-tree" and not self.commit.called:
                self.assertEqual(params[-1], staged_oids[-1])
            if command == "cat-file" and params[0] == "blob":
                read_blobs.append(params[-1])
                target.write_text(value, encoding="utf-8")
            return result

        with mock.patch.object(self.git, "_git", side_effect=change_during_scan):
            self.env.clock.advance(1)
            sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        record = self.env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["quiescent_tree_oid"], staged_oids[-1])
        self.assertEqual(self.git.commit_tree_oid(self.path, record["wip_commit_sha"]), staged_oids[-1])
        self.push.assert_called_once_with("task/T-MOCK-HANDOFF-a1", record["wip_commit_sha"])

    def test_history_texts_cover_message_and_patch_of_commits_the_push_carries(self):
        target = self.layout.clone / "creds.txt"
        key = corpus()["aws-long-lived"]
        target.write_text(key + "\n", encoding="utf-8")
        self.local_commit("add credentials")
        target.unlink()
        tip = self.local_commit("remove credentials")
        self.assertEqual(self.scan(), ([], 0))
        history = list(self.git.history_texts(self.path, self.base, tip))
        self.assertEqual([data.strip() for label, data in history if label.endswith("<commit-message>")],
                         [b"remove credentials", b"add credentials"])
        patches = [data for label, data in history if label.endswith("<patch>")]
        self.assertEqual(len(patches), 2)
        self.assertIn(b"-" + key.encode(), patches[0])
        self.assertIn(b"+" + key.encode(), patches[1])
        self.assertEqual(list(self.git.history_texts(self.path, tip, tip)), [])

    def test_history_scans_binary_and_diff_disabled_files_after_deletion(self):
        key = corpus()["github-oauth"]
        (self.layout.clone / ".gitattributes").write_text("*.dat -diff\n", encoding="utf-8")
        target = self.layout.clone / "settings.dat"
        target.write_bytes(b"\x00\xff" + key.encode())
        self.local_commit("add settings")
        target.unlink()
        tip = self.local_commit("remove settings")
        patches = [data for name, data in self.git.history_texts(self.path, self.base, tip)
                   if name.endswith("<patch>")]
        self.assertEqual(len(patches), 2)
        self.assertTrue(all(key.encode() in data for data in patches))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()

    def test_history_scans_secret_in_commit_message(self):
        key = corpus()["anthropic"]
        self.local_commit("message fixture " + key)
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_history_scans_secret_in_author_header(self):
        key = corpus()["github-refresh"]
        self.local_commit("clean message", author=key)
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_unpushed_merge_parent_scanned_despite_replace_and_tracking_ref_changes(self):
        key = corpus()["github-user-to-server"]
        target = self.layout.clone / ".env"
        target.write_bytes(key.encode("utf-16"))
        side = self.local_commit("side branch")
        target.unlink()
        tip = self.local_commit("merge", parents=[self.base, side])
        self.git._git(["replace", side, self.base])
        self.git._git(["update-ref", "refs/remotes/origin/main", tip])
        self.assertEqual(self.scan(), ([], 0))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_unreadable_history_raises_query_unavailable(self):
        # The real preserve adapter reports an unavailable range as CommitFailed on iteration.
        with self.assertRaises(CommitFailed) as error:
            list(self.git.history_texts(self.path, self.base, "0" * 40))
        self.assertEqual(error.exception.reason, "preserve_scan_incomplete")

    def test_unreadable_history_range_fails_closed(self):
        self.env.ports.store.tamper(lambda d: d["tasks"][sc.HANDOFF]["lease_record"].update(base_sha="0" * 40))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        self.commit.assert_not_called()
        self.push.assert_not_called()

    def test_git_add_stderr_warning_on_zero_exit_blocks_after_quiescence_retries(self):
        key = corpus()["github-oauth"]
        run = subprocess.run

        def warn_on_add(args, **kwargs):
            result = run(args, **kwargs)
            if args[1] == "add":
                self.assertEqual(result.returncode, 0)
                result.stderr = f"warning: could not open directory '{key}/': Permission denied".encode()
            return result

        self.env.clock.advance(1)
        with mock.patch("subprocess.run", side_effect=warn_on_add):
            sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        self.assertEqual(self.env.task(sc.HANDOFF)["handoff_record"]["attempts"]["quiescence_failed"], 4)
        self.commit.assert_not_called()
        self.push.assert_not_called()
        self.assertNotIn(key, json.dumps(self.env.journal()))
        self.assertEqual(list(self.layout.tmp.iterdir()), [])

    def test_blob_timeout_on_precommit_rescan_blocks_after_commit_retries(self):
        (self.layout.clone / "link").symlink_to("absent")
        run = subprocess.run

        def fail_precommit(args, **kwargs):
            if args[1:3] == ["cat-file", "blob"] and self.env.ports.credentials.is_active(
                    "preserve_credential", sc.HANDOFF):
                raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch("subprocess.run", side_effect=fail_precommit):
            sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        attempts = self.env.task(sc.HANDOFF)["handoff_record"]["attempts"]
        retries = self.env.core.rules.number("handoff_failure_policy.max_attempts.preserve_commit_failed")
        self.assertEqual(attempts["preserve_commit_failed"], retries + 1)
        self.commit.assert_not_called()
        self.push.assert_not_called()
        self.assertNotIn("private details", json.dumps(self.env.journal()))

    def test_restart_rescans_pinned_history_with_new_rules_before_pushing(self):
        key = corpus()["github-oauth"]
        target = self.layout.clone / "settings.txt"
        target.write_text(key, encoding="utf-8")
        ancestor = self.local_commit("add settings")
        target.unlink()
        self.local_commit("remove settings")
        point = "handoff:preserve:after_local_commit_recorded"
        self.env.ports.faults.arm(point)
        self.env.clock.advance(1)
        # Simulate a previous rule set that missed this credential.
        patterns = secret_scan.patterns(self.env.core.rules)
        with mock.patch.object(secret_scan, "patterns", return_value=[p for p in patterns if not p.search(key)]):
            self.assertEqual(self.env.crash(lambda: sc.switch(self.env)), point)
        self.commit.assert_called_once()
        self.push.assert_not_called()
        tip = self.env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]
        self.git._git(["replace", ancestor, self.base])
        self.git._git(["update-ref", "--no-deref", "HEAD", self.base])
        self.git._git(["update-ref", "refs/remotes/origin/main", tip])
        self.env.restart()
        self.assertEqual(self.env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
        hit, = [r for r in self.env.journal() if r.get("action") == "preserve_push"
                and r.get("outcome") == "secret_detected"]
        self.assertEqual(hit["args"]["scan_id"], "preserve_history")
        self.assertIn(f"{ancestor[:12]}:settings.txt", hit["args"]["files"])
        self.commit.assert_called_once()
        self.push.assert_not_called()
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_timeout_after_refs_advance_reconciles_without_duplicate_wip_commits(self):
        branch = self.env.lease(sc.HANDOFF)["branch"]
        (self.layout.clone / "work.txt").write_text("ordinary work\n", encoding="utf-8")
        run = subprocess.run
        pending = {f"refs/heads/{branch}", "HEAD"}
        written = []

        def lose_reply(args, **kwargs):
            result = run(args, **kwargs)
            # Lose the branch reply first, then the HEAD reply on retry.
            if args[1] == "update-ref" and args[-2] in pending:
                pending.remove(args[-2])
                written.append(args[-1])
                # Force a different SHA if Git creates a second commit with the same parent.
                self.git.env["GIT_COMMITTER_DATE"] = "2001-01-01T00:00:00Z"
                raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
            return result

        self.env.clock.advance(1)
        with mock.patch("subprocess.run", side_effect=lose_reply):
            sc.switch(self.env)
        first, second = written
        self.assertEqual(second, first)
        record = self.env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["attempts"]["preserve_commit_failed"], 2)
        self.assertEqual(record["wip_commit_sha"], first)
        self.assertEqual(self.git.head_sha(self.path), first)
        self.assertEqual(self.git._git(["rev-parse", f"refs/heads/{branch}"]).stdout.strip(), first)
        self.push.assert_called_once_with(branch, first)
        self.assertNotIn("private details", json.dumps(self.env.journal()))

    def test_preserve_commit_reconciliation_distinguishes_new_lease_on_identical_tree(self):
        branch = self.env.lease(sc.HANDOFF)["branch"]
        tree = self.git.git_write_tree_oid(self.path)

        self.git.env["GIT_AUTHOR_NAME"] = "온전 시험"

        def preserve(generation):
            message = f"WIP lease_id=L{generation} lease_generation={generation} tree={tree}"
            return self.git.preserve_commit(self.path, branch, message, tree_oid=tree,
                                            parent_sha=self.git.head_sha(self.path))["wip_commit_sha"]

        first = preserve(1)
        self.assertEqual(preserve(1), first)
        second = preserve(2)
        self.assertNotEqual(second, first)
        self.assertEqual(preserve(2), second)
        self.assertEqual(self.git._git(["rev-list", second, "--not", self.base]).stdout.splitlines(),
                         [second, first])

    def assert_scan_blocked(self, event, *, wip=None):
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        record = self.env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["attempts"][event],
                         self.env.core.rules.number(f"handoff_failure_policy.max_attempts.{event}") + 1)
        self.assertEqual(record["wip_commit_sha"], wip)
        if event == "quiescence_failed":
            self.assertIsNone(record["quiescent_tree_oid"])
            self.commit.assert_not_called()
        self.push.assert_not_called()
        self.assertNotIn("private details", json.dumps(self.env.journal()))
        self.assertEqual(list(self.layout.tmp.iterdir()), [])

    def test_git_spawn_error_blocks_after_quiescence_retries(self):
        self.env.clock.advance(1)
        with mock.patch("subprocess.run", side_effect=PermissionError("private details")):
            sc.switch(self.env)
        self.assert_scan_blocked("quiescence_failed")

    def test_git_decode_error_blocks_after_quiescence_retries(self):
        run = subprocess.run

        def invalid_oid(args, **kwargs):
            if args[1] == "write-tree":
                return subprocess.CompletedProcess(args, 0, b"\xffprivate details", b"")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch("subprocess.run", side_effect=invalid_oid):
            sc.switch(self.env)
        self.assert_scan_blocked("quiescence_failed")

    def test_unreadable_blob_blocks_after_quiescence_retries(self):
        key = corpus()["github-oauth"]
        (self.layout.clone / "config.txt").write_text("ordinary text", encoding="utf-8")
        run = subprocess.run

        def missing_blob(args, **kwargs):
            if args[1:3] == ["cat-file", "blob"]:
                return subprocess.CompletedProcess(args, 1, key.encode(), b"private details")
            return run(args, **kwargs)

        self.env.clock.advance(1)
        with mock.patch("subprocess.run", side_effect=missing_blob):
            sc.switch(self.env)
        self.assert_scan_blocked("quiescence_failed")
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_git_listing_timeout_retries_and_preserves_after_clean_reads(self):
        (self.layout.clone / "config.txt").write_text("ordinary text", encoding="utf-8")
        self.env.clock.advance(1)
        with self.git_timeout(["ls-tree"], once=True):
            sc.switch(self.env)
        record = self.env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["attempts"]["quiescence_failed"], 1)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.commit.assert_called_once()
        self.push.assert_called_once()
        self.assertNotIn("private details", json.dumps(self.env.journal()))

    def git_timeout(self, command, *, once=False):
        run = subprocess.run
        failed = False

        def time_out(args, **kwargs):
            nonlocal failed
            if args[1:1 + len(command)] == command and not (once and failed):
                failed = True
                raise subprocess.TimeoutExpired(args, kwargs["timeout"], stderr=b"private details")
            return run(args, **kwargs)

        return mock.patch("subprocess.run", side_effect=time_out)

    def test_git_timeout_starting_commit_blocks_after_commit_retries(self):
        self.env.clock.advance(1)
        with self.git_timeout(["commit-tree"]):
            sc.switch(self.env)
        self.assert_scan_blocked("preserve_commit_failed")
        self.assertEqual(self.git.head_sha(self.path), self.base)

    def test_index_lock_before_scan_requires_quiescence_before_commit(self):
        stage = self.git.git_write_tree_oid

        def locked_once(path):
            if staging.call_count == 1:
                raise IndexLockError(owner_pid_alive=False)
            return stage(path)

        self.env.clock.advance(1)
        with mock.patch.object(self.git, "git_write_tree_oid", side_effect=locked_once) as staging:
            sc.switch(self.env)
        record = self.env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["attempts"]["index_lock"], 1)
        self.assertEqual(record["attempts"]["quiescence_failed"], 1)
        self.assertIsNotNone(record["quiescent_tree_oid"])
        self.commit.assert_called_once()
        self.assertEqual(self.commit.call_args.kwargs["tree_oid"], record["quiescent_tree_oid"])
        self.push.assert_called_once()

    @unittest.skipIf(os.geteuid() == 0, "root bypasses POSIX directory permissions")
    def test_unreadable_excluded_directory_does_not_stop_clean_handoff(self):
        (self.layout.clone / "ok.txt").write_text("ordinary text\n", encoding="utf-8")
        excluded = self.layout.clone / "node_modules"
        excluded.mkdir()
        (excluded / "pkg.js").write_text("module.exports = 1;\n", encoding="utf-8")
        self.addCleanup(excluded.chmod, 0o700)
        excluded.chmod(0)
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.push.assert_called_once()
        tree = self.env.task(sc.HANDOFF)["handoff_record"]["quiescent_tree_oid"]
        self.assertEqual(dict(self.git.iter_tree_files(self.path, tree)), {"ok.txt": b"ordinary text\n"})

    @unittest.skipIf(os.geteuid() == 0, "root bypasses POSIX directory permissions")
    def test_unreadable_tracked_directory_blocks_handoff_without_partial_tree(self):
        private = self.layout.clone / "private"
        private.mkdir()
        (private / "work.txt").write_text("tracked work\n", encoding="utf-8")
        self.local_commit("track work")
        self.addCleanup(private.chmod, 0o700)
        private.chmod(0o111)
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_scan_blocked("quiescence_failed")

    def test_public_files_pass_the_git_blob_scan_and_other_values_still_block(self):
        for rel in PUBLIC_FILES:
            target = self.layout.clone / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / rel).read_bytes())
        self.assertEqual(self.scan(), ([], 0))

        key = corpus()["bare-aws-secret-key-path-shaped"]
        target = self.layout.clone / PUBLIC_FILES[0]
        with target.open("a", encoding="utf-8") as csv_file:
            csv_file.write("\n" + key + "\n")
        self.assertEqual(self.scan(), ([PUBLIC_FILES[0]], 1))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_clean_local_commits_preserve_and_push_normally_real_git(self):
        branch = self.env.lease(sc.HANDOFF)["branch"]
        (self.layout.clone / "first.txt").write_text("first\n", encoding="utf-8")
        first = self.local_commit("first clean commit")
        (self.layout.clone / "second.txt").write_text("second\n", encoding="utf-8")
        second = self.local_commit("second clean commit")
        (self.layout.clone / "work.txt").write_text("pending work\n", encoding="utf-8")
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        wip = self.env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]
        self.push.assert_called_once_with(branch, wip)
        self.assertEqual(self.git._git(["rev-list", wip, "--not", self.base]).stdout.splitlines(),
                         [wip, second, first])
        self.assertEqual(self.git._git(["show", f"{wip}:work.txt"]).stdout, "pending work\n")

    def test_non_utf8_path_does_not_stop_a_clean_handoff(self):
        name = os.fsdecode(b"config-\xff\t\n.txt")
        (self.layout.clone / name).write_text("ordinary text\n", encoding="utf-8")
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.push.assert_called_once()
        wip = self.env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]
        tree = self.git.commit_tree_oid(self.path, wip)
        self.assertEqual(dict(self.git.iter_tree_files(self.path, tree)), {name: b"ordinary text\n"})

    def test_unpushed_orphan_history_scans_deleted_large_blob(self):
        key = corpus()["github-oauth"]
        target = self.layout.clone / ".env"
        target.write_bytes(b"\xff\x00" + b" " * 2_000_256 + key.encode())
        orphan = self.local_commit("unrelated root", parents=[])
        target.unlink()
        self.local_commit("remove settings")
        self.assertEqual(self.scan(), ([], 0))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        hit, = [r for r in self.env.journal() if r.get("outcome") == "secret_detected"]
        self.assertIn(f"{orphan[:12]}:.env", hit["args"]["files"])
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_restart_recovery_scans_real_git_commit_tree_ignoring_worktree_and_replace(self):
        key = corpus()["github-oauth"]
        target = self.layout.clone / "settings.txt"
        target.write_text(key, encoding="utf-8")
        point = "handoff:preserve:after_local_commit_unrecorded"
        self.env.ports.faults.arm(point)
        self.env.clock.advance(1)
        patterns = secret_scan.patterns(self.env.core.rules)
        with mock.patch.object(secret_scan, "patterns", return_value=[p for p in patterns if not p.search(key)]):
            self.assertEqual(self.env.crash(lambda: sc.switch(self.env)), point)
        wip = self.git.head_sha(self.path)
        target.write_text("clean", encoding="utf-8")
        self.git._git(["replace", wip, self.base])
        self.env.restart()
        self.assertEqual(self.env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
        hit, = [r for r in self.env.journal() if r.get("action") == "preserve_push"
                and r.get("outcome") == "secret_detected"]
        self.assertEqual(hit["args"]["scan_id"], "preserve_files")
        self.assertEqual(hit["args"]["files"], [target.name])
        self.commit.assert_called_once()
        self.push.assert_not_called()
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def test_retry_scans_unpushed_ancestor_despite_replace_and_tracking_ref_changes(self):
        key = corpus()["github-oauth"]
        target = self.layout.clone / "settings.txt"
        target.write_text(key, encoding="utf-8")
        ancestor = self.local_commit("add settings")
        target.unlink()
        tip = self.local_commit("remove settings")
        self.push.side_effect = PushFailed("permission_denied")
        self.env.clock.advance(1)
        patterns = secret_scan.patterns(self.env.core.rules)
        with mock.patch.object(secret_scan, "patterns", return_value=[p for p in patterns if not p.search(key)]):
            sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        self.push.assert_called_once()
        self.push.reset_mock(side_effect=True)
        self.git._git(["replace", ancestor, self.base])
        self.git._git(["update-ref", "refs/remotes/origin/main", tip])
        self.env.event("recovery_decision", sc.HANDOFF, recovery_ref="REC-ANCESTOR", action="retry")
        self.assertEqual(self.env.task(sc.HANDOFF)["task_state"]["return_code"], "R-10")
        self.commit.assert_called_once()
        self.push.assert_not_called()
        self.assertNotIn(key, json.dumps(self.env.core.snapshot()))

    def crash_before_push(self):
        point = "handoff:preserve:after_local_commit_recorded"
        self.env.ports.faults.arm(point)
        self.env.clock.advance(1)
        self.assertEqual(self.env.crash(lambda: sc.switch(self.env)), point)
        self.push.assert_not_called()
        return self.env.task(sc.HANDOFF)["handoff_record"]["wip_commit_sha"]

    def test_prepush_commit_scan_timeout_retries_without_recommitting(self):
        branch = self.env.lease(sc.HANDOFF)["branch"]
        wip = self.crash_before_push()
        with self.git_timeout(["cat-file", "commit", wip], once=True):
            self.env.restart()
        record = self.env.task(sc.HANDOFF)["handoff_record"]
        self.assertEqual(record["attempts"]["preserve_push_failed"], 1)
        self.commit.assert_called_once()
        self.push.assert_called_once_with(branch, wip)
        self.assertNotIn("private details", json.dumps(self.env.journal()))

    def test_unpushed_ancestor_scan_timeout_blocks_push_after_restart(self):
        self.local_commit("clean local commit")
        wip = self.crash_before_push()
        with self.git_timeout(["rev-list", wip]):
            self.env.restart()
        self.assert_scan_blocked("preserve_push_failed", wip=wip)
        self.commit.assert_called_once()

    def test_handoff_scans_utf8_blob_created_from_utf16le_worktree_file(self):
        key = corpus()["github-oauth"]
        (self.layout.clone / ".gitattributes").write_text("config.txt working-tree-encoding=UTF-16LE\n")
        data = (key + "\n").encode("utf-16le")
        (self.layout.clone / "config.txt").write_bytes(data)
        pats = secret_scan.patterns(self.env.core.rules)
        self.assertEqual(secret_scan.count(pats, data.decode("utf-8")), 0)
        self.assertEqual(self.scan(), (["config.txt"], 1))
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
        self.assertEqual(self.scan(), (files, len(files)))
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
        self.assertEqual(self.scan(), (files, len(files)))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        self.assertNotIn(key, json.dumps(self.env.journal()))

    def test_handoff_detects_credentials_inside_serialized_json_strings(self):
        snippet = corpus()["json-api-key"]
        for name, details in (("value.json", {"items": [snippet]}), ("key.json", {snippet: "example"})):
            (self.layout.clone / name).write_text(json.dumps(details), encoding="utf-8")
        self.assertEqual(self.scan(), (["key.json", "value.json"], 2))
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
        self.assertEqual(self.scan(), ([], 0))
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "leased")
        self.commit.assert_called_once()
        self.push.assert_called_once()

    def test_malformed_utf16_blob_blocks_after_quiescence_retries(self):
        (self.layout.clone / "config.txt").write_bytes(b"\xfe\xff\x00")
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assertEqual(self.env.state(sc.HANDOFF), "handoff_blocked")
        self.assertEqual(self.env.task(sc.HANDOFF)["handoff_record"]["attempts"]["quiescence_failed"], 4)
        self.commit.assert_not_called()
        self.push.assert_not_called()

    def test_scan_reads_symlink_blob_from_snapshot_without_following_target(self):
        target = self.layout.clone / "target"
        target.mkdir()
        (target / "file.txt").write_text(corpus()["github-oauth"], encoding="utf-8")
        link = self.layout.clone / "link"
        link.symlink_to("target/file.txt")
        oid = self.git.git_write_tree_oid(self.layout.clone)
        link.unlink()
        link.symlink_to("absent")
        self.assertEqual(dict(self.git.iter_tree_files(self.path, oid)), {"link": b"target/file.txt"})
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

    def test_non_utf8_path_with_secret_is_excluded_and_logged_safely(self):
        name = os.fsdecode(b"config-\xff.txt")
        (self.layout.clone / name).write_text(corpus()["github-oauth"], encoding="utf-8")
        self.env.clock.advance(1)
        sc.switch(self.env)
        self.assert_returned_without_preserving()
        journal = json.dumps(self.env.journal(), ensure_ascii=False).encode("utf-8")
        self.assertIn(b"config-\\\\udcff.txt", journal)


class PreserveRestart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new_raw = json.loads(RULES.read_text(encoding="utf-8"))
        cls.new_rules = Rules(cls.new_raw)
        cls.new_pats = secret_scan.patterns(cls.new_rules)

    def _old_rules_missing_gho(self):
        raw = copy.deepcopy(self.new_raw)
        patterns = raw["preserve_manifest"]["secret_patterns"]["patterns"]
        replaced = [p.replace("|gho|", "|") for p in patterns]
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
