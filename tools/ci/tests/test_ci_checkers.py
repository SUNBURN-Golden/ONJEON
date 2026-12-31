import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

CI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CI))
import check_bootstrap  # noqa: E402
import check_build_evidence  # noqa: E402
import check_ci_contract  # noqa: E402
import check_deps  # noqa: E402
import check_history_denominator  # noqa: E402
import check_leak  # noqa: E402
import check_release_copy  # noqa: E402
import check_row_task_links  # noqa: E402
import check_skeleton  # noqa: E402
import ci_common as C  # noqa: E402


def write(root, files):
    for rel, text in files.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class SelfTests(unittest.TestCase):
    def test_each_selftest_passes(self):
        for mod in (check_deps, check_leak, check_release_copy, check_skeleton, check_bootstrap,
                    check_build_evidence, check_history_denominator,
                    check_ci_contract, check_row_task_links):
            with self.subTest(mod.__name__):
                self.assertEqual(0, mod.selftest())


class RepoIsClean(unittest.TestCase):
    def test_real_repo_passes_every_checker(self):
        rules, flags = C.load_rules(), C.load_json(C.FLAGS_PATH)
        self.assertEqual([], check_deps.check(C.ROOT, rules))
        self.assertEqual([], check_leak.check(C.ROOT, rules))
        self.assertEqual([], check_release_copy.check(C.ROOT))
        self.assertEqual([], check_skeleton.check(C.ROOT, rules, flags))

    def test_bootstrap_clean_main(self):
        tasks = C.ROOT / check_bootstrap.DEFAULT_TASKS
        self.assertEqual([], check_bootstrap.check(C.ROOT, tasks, strict_paths=True))

    def test_build_evidence_is_required_by_the_task_contract(self):
        registry = C.load_json(C.ROOT / check_build_evidence.DEFAULT_TASKS)
        self.assertEqual([], check_build_evidence.check(registry))

    def test_history_and_denominator_checks_are_required_by_the_task_contract(self):
        registry = C.load_json(C.ROOT / check_history_denominator.DEFAULT_TASKS)
        docs = {
            "purpose": (C.ROOT / check_history_denominator.DEFAULT_PURPOSE).read_text(encoding="utf-8"),
            "contract": (C.ROOT / check_history_denominator.DEFAULT_CONTRACT).read_text(encoding="utf-8"),
            "system": (C.ROOT / check_history_denominator.DEFAULT_SYSTEM).read_text(encoding="utf-8"),
        }
        self.assertEqual([], check_history_denominator.check(registry, docs))

    def test_row_evidence_links_are_required_by_the_task_contract(self):
        self.assertEqual([], check_row_task_links.check(C.ROOT))

    def test_cli_exit_codes_under_isolated_mode(self):
        for script in ("check_deps.py", "check_leak.py", "check_release_copy.py", "check_skeleton.py",
                       "check_bootstrap.py", "check_build_evidence.py", "check_history_denominator.py",
                       "check_ci_contract.py", "check_row_task_links.py"):
            with self.subTest(script):
                r = subprocess.run([sys.executable, "-I", str(CI / script)], cwd=C.ROOT, capture_output=True, text=True)
                self.assertEqual(0, r.returncode, r.stdout + r.stderr)


class ReleaseCopy(unittest.TestCase):
    def test_cli_rejects_copy_in_mobile_and_web_resources(self):
        paths = {"apps/mobile/l10n/ko.arb": '{"tag":"전문가검수"}',
                 "apps/web/app/help/labels.ts": 'const label = "검수 완료";'}
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, paths)
            result = subprocess.run([sys.executable, "-I", str(CI / "check_release_copy.py"), "--root", tmp],
                                    capture_output=True, text=True)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        for path in paths:
            self.assertIn(f"[COPY-I15] {path}", result.stdout)

    def test_nested_evidence_directories_are_release_copy(self):
        paths = {
            "apps/mobile/lib/features/evidence/screen.dart": 'Text("전문가 검수");',
            "services/api/src/public/evidence/copy.rs": 'const COPY: &str = "검수 완료";',
        }
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, paths)
            write(tmp, {"apps/mobile/evidence/PR_NOTES.md": "전문가 검수"})
            result = subprocess.run([sys.executable, "-I", str(CI / "check_release_copy.py"), "--root", tmp],
                                    capture_output=True, text=True)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        for path in paths:
            self.assertIn(f"[COPY-I15] {path}", result.stdout)
        self.assertNotIn("apps/mobile/evidence/PR_NOTES.md", result.stdout)


class RollbackDrill(unittest.TestCase):
    script = C.ROOT / "tools/drills/rollback.sh"

    def test_drill_rejects_direct_write_and_requires_local_fixture_mode(self):
        valid = subprocess.run(["bash", str(self.script)], capture_output=True, text=True)
        self.assertEqual(0, valid.returncode, valid.stdout + valid.stderr)
        self.assertIn("fixture_only", valid.stdout)
        invalid = subprocess.run(["bash", str(self.script), "--apply"], capture_output=True, text=True)
        self.assertEqual(2, invalid.returncode)
        original = self.script.read_text()
        mutated = original.replace('staged.replace(root / "active")',
                                   '(root / "active").write_bytes(staged.read_bytes())\n    staged.unlink()')
        self.assertNotEqual(original, mutated)
        result = subprocess.run(["bash"], input=mutated, capture_output=True, text=True)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn("active manifest was updated in place", result.stderr)


class BootstrapTaskPaths(unittest.TestCase):
    def setUp(self):
        registry = C.load_json(C.ROOT / check_bootstrap.DEFAULT_TASKS)
        self.tasks = {task["id"]: task for task in registry["tasks"]}

    def test_api_contract_harness_is_owned_by_the_prerequisite(self):
        path = "services/api/contract_test.sh"
        owner = self.tasks["T-AP-01"]
        self.assertTrue(C.match(path, owner["allowed_paths"]))
        self.assertIn(path, owner["conflict_paths"])
        self.assertIn("path:" + path, owner["produces"])
        for tid, mode in (("T-AP-03", "scenarios"), ("T-AP-05", "personal")):
            with self.subTest(tid=tid):
                task = self.tasks[tid]
                self.assertIn("T-AP-01", task["prereq_tasks"])
                self.assertIn("path:" + path, task["consumes"])
                self.assertIn(f"bash {path} {mode}", task["tests"])
                self.assertFalse(C.match(path, task["allowed_paths"]))

    def test_release_copy_consumers_depend_on_its_owner(self):
        path = "tools/ci/check_release_copy.py"
        self.assertIn("path:tools/ci/**", self.tasks["T-CT-06"]["produces"])
        for tid in ("T-WB-01", "T-MB-03"):
            task = self.tasks[tid]
            with self.subTest(tid=tid):
                self.assertIn("path:" + path, task["consumes"])
                self.assertIn("T-CT-06", task["prereq_tasks"])

    def test_operations_drills_have_individual_write_grants(self):
        task = self.tasks["T-OP-05"]
        for script in ("circuit_breaker.sh", "rollback.sh"):
            path = f"tools/drills/{script}"
            with self.subTest(path=path):
                self.assertIn(path, task["allowed_paths"])
                self.assertIn(path, task["conflict_paths"])
                self.assertIn("path:" + path, task["produces"])
                self.assertIn(f"bash {path}", task["tests"])
        self.assertFalse(C.match("tools/drills/unrelated.sh", task["allowed_paths"]))

    def test_strict_cli_fails_when_a_future_script_loses_its_write_grant(self):
        path = "tools/drills/rollback.sh"
        task = self.tasks["T-OP-05"]
        task["allowed_paths"].remove(path)
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {check_bootstrap.DEFAULT_TASKS: json.dumps({"tasks": list(self.tasks.values())})})
            result = subprocess.run(
                [sys.executable, "-I", str(CI / "check_bootstrap.py"),
                 "--root", tmp, "--strict-paths"], capture_output=True, text=True,
            )
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn(f"[BOOT-PATH] tasks.json: T-OP-05: test command names {path}", result.stdout)


class ProviderSdkRule(unittest.TestCase):
    """deps.json rule: direct AI provider SDK dependency only in services/ai-gateway."""

    MANIFEST = '[package]\nname = "onjeon-{n}"\nversion = "0.1.0"\n\n[dependencies]\n{sdk} = "1"\n'

    def run_for(self, crate_dir, crate, sdk="anthropic"):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {f"{crate_dir}/Cargo.toml": self.MANIFEST.format(n=crate, sdk=sdk)})
            return check_deps.check(Path(tmp), C.load_rules())

    def test_rule_text_is_in_the_rules_file(self):
        rule = C.load_rules()["provider_sdk"]
        self.assertEqual(["services/ai-gateway/**"], rule["only_in"])
        self.assertIn("services/ai-gateway", rule["rule"])

    def test_synthetic_cargo_toml_outside_the_gateway_fails(self):
        for d, n in (("services/knowledge", "knowledge"), ("services/api", "api"), ("services/ai-review", "ai-review"), ("packages/twin-runtime", "twin-runtime")):
            with self.subTest(d):
                self.assertIn("DEP-PROVIDER-SDK", {f.rule for f in self.run_for(d, n)})

    def test_every_listed_sdk_fails_outside_the_gateway(self):
        for sdk in C.load_rules()["provider_sdk"]["packages"]:
            if sdk.startswith("@"):
                continue  # npm-scoped names are covered through package.json below
            with self.subTest(sdk):
                self.assertIn("DEP-PROVIDER-SDK", {f.rule for f in self.run_for("services/knowledge", "knowledge", sdk)})

    def test_gateway_is_allowed(self):
        self.assertEqual([], self.run_for("services/ai-gateway", "ai-gateway"))

    def test_dev_and_target_tables_are_covered(self):
        text = '[package]\nname = "onjeon-knowledge"\n\n[dev-dependencies]\nanthropic = "1"\n\n[target.\'cfg(unix)\'.dependencies]\nopenai = "1"\n'
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {"services/knowledge/Cargo.toml": text})
            found = [f for f in check_deps.check(Path(tmp), C.load_rules()) if f.rule == "DEP-PROVIDER-SDK"]
        self.assertEqual(2, len(found))

    def test_renamed_dependency_is_still_caught(self):
        text = '[package]\nname = "onjeon-knowledge"\n\n[dependencies]\nllm_client = { package = "async-openai", version = "1" }\n'
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {"services/knowledge/Cargo.toml": text})
            self.assertIn("DEP-PROVIDER-SDK", {f.rule for f in check_deps.check(Path(tmp), C.load_rules())})


class DependencyExceptions(unittest.TestCase):
    def test_exception_is_exact_not_a_zone_wide_allow(self):
        files = {
            "packages/rules-engine/Cargo.toml": '[package]\nname = "onjeon-rules-engine"\n',
            "packages/schemas/Cargo.toml": '[package]\nname = "onjeon-contracts"\n\n[dependencies]\nonjeon-rules-engine = { path = "../rules-engine" }\n',
            "packages/schemas/src/tests.rs": "use onjeon_rules_engine::Rule;\n",
            "packages/schemas/src/lib.rs": "use onjeon_rules_engine::Rule;\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, files)
            self.assertCountEqual(
                [(f.rule, f.path) for f in check_deps.check(Path(tmp))],
                [("DEP-ZONE", "packages/schemas/Cargo.toml"),
                 ("IMP-ZONE", "packages/schemas/src/lib.rs")],
            )

    def test_unused_exception_is_reported(self):
        warn = []
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {"packages/schemas/Cargo.toml": '[package]\nname = "onjeon-contracts"\n'})
            check_deps.check(Path(tmp), C.load_rules(), warn)
        self.assertTrue(any("unused" in w for w in warn))

    def test_ontology_engine_and_scenario_ontology_edges_are_test_only(self):
        engine = '[package]\nname = "onjeon-rules-engine"\n'
        ontology = ('[package]\nname = "onjeon-ontology"\n\n[dev-dependencies]\n'
                    'onjeon-rules-engine = { path = "../rules-engine" }\n')
        scenario = ('[package]\nname = "onjeon-scenario-api"\n\n[dependencies]\n'
                    'onjeon-rules-engine = { path = "../../packages/rules-engine" }\n\n'
                    '[dev-dependencies]\nonjeon-ontology = { path = "../../packages/ontology" }\n')
        files = {
            "packages/rules-engine/Cargo.toml": engine,
            "packages/ontology/Cargo.toml": ontology,
            "packages/ontology/tests/fixture.rs": "use onjeon_rules_engine::Rule;\n",
            "services/scenario-api/Cargo.toml": scenario,
            "services/scenario-api/src/lib.rs": "use onjeon_rules_engine::Rule;\n",
            "services/scenario-api/tests/scenario.rs": "use onjeon_ontology::Release;\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, files)
            self.assertEqual([], check_deps.check(root))
            write(root, {
                "packages/ontology/Cargo.toml": ontology.replace("dev-dependencies", "dependencies"),
                "packages/ontology/src/lib.rs": "use onjeon_rules_engine::Rule;\n",
                "services/scenario-api/Cargo.toml": scenario.replace("\n[dev-dependencies]\n", ""),
                "services/scenario-api/src/lib.rs": "use onjeon_ontology::Release;\n",
            })
            self.assertCountEqual(
                [(f.rule, f.path) for f in check_deps.check(root)],
                [("DEP-ZONE", "packages/ontology/Cargo.toml"),
                 ("IMP-ZONE", "packages/ontology/src/lib.rs"),
                 ("DEP-ZONE", "services/scenario-api/Cargo.toml"),
                 ("IMP-ZONE", "services/scenario-api/src/lib.rs")],
            )


class LeakRules(unittest.TestCase):
    def test_vocabulary_sensitivity_labels_are_all_known(self):
        vocab = C.load_json(C.ROOT / "packages/schemas/vocabulary.json")
        axis = next(a for a in vocab["axes"] if a["id"] == "sensitivity")
        known = set(C.load_rules()["leak"]["i11"]["sensitive_labels"])
        self.assertTrue({v["code"] for v in axis["values"] if v["code"] != "public_product"} <= known)

    def test_allow_entry_with_reason_suppresses_only_its_rule_and_path(self):
        rules = C.load_rules()
        rules["leak"]["i11"]["allow"] = [{"rule": "LEAK-I11-AGENT", "path": "services/api/src/agent/ok.rs", "reason": "test"}]
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {"services/api/src/agent/ok.rs": "use GeneticPrivate;\n", "services/api/src/agent/bad.rs": "use GeneticPrivate;\n"})
            found = check_leak.check(Path(tmp), rules)
        self.assertEqual({"services/api/src/agent/bad.rs"}, {f.path for f in found})

    def test_skipped_files_are_the_declared_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, {"docs/x.rs": "p.sort_by(|a| a.ad_cost);\n", "services/api/src/x.rs": "p.sort_by(|a| a.ad_cost);\n"})
            found = check_leak.check(Path(tmp), C.load_rules())
        self.assertEqual({"services/api/src/x.rs"}, {f.path for f in found})


class LeakCommentScan(unittest.TestCase):
    """Audit 13: a /* inside a line comment or string must not hide following lines,
    and code sharing a line with a block comment must still be scanned."""

    def test_line_comment_containing_block_open(self):
        lines = ['let x = 1; // /*', 'eprintln!("{}", family_history);']
        self.assertEqual([False, False], check_leak.comment_lines(lines, ".rs"))

    def test_multiline_string_containing_block_open(self):
        lines = ['let s = "text', 'more /* text', '";', 'eprintln!("{}", family_history);']
        self.assertEqual([False, False, False, False], check_leak.comment_lines(lines, ".rs"))

    def test_code_after_block_close_on_comment_leading_line(self):
        self.assertEqual([False], check_leak.comment_lines(['/* c */ eprintln!("{}", family_history);'], ".rs"))

    def test_second_unclosed_block_on_a_code_line(self):
        lines = ['/* a */ let x = 1; /* b', 'eprintln!("{}", family_history);']
        self.assertEqual([False, True], check_leak.comment_lines(lines, ".rs"))

    def test_quote_before_real_block_keeps_body_skipped(self):
        lines = ['let s = "ok"; /* comment', 'private_health', '*/', 'fn f() {}']
        self.assertEqual([False, True, True, False], check_leak.comment_lines(lines, ".rs"))

    def test_nested_rust_blocks(self):
        lines = ['/* a /* b */ private_health */', 'fn f() {}']
        self.assertEqual([True, False], check_leak.comment_lines(lines, ".rs"))

    def test_python_has_no_block_comments(self):
        self.assertEqual([False, False], check_leak.comment_lines(['x = 1  # /*', 'print(pdf_password)'], ".py"))
        self.assertEqual([False, False], check_leak.comment_lines(['s = "/*"', 'print(pdf_password)'], ".py"))

    def test_lifetime_is_not_a_string(self):
        lines = ["fn f<'a>(x: &'a str) {", '    eprintln!("{}", family_history);', '}']
        self.assertEqual([False, False, False], check_leak.comment_lines(lines, ".rs"))

    def test_rust_lifetimes_and_hashes_preserve_leak_lines(self):
        leak = 'let label = "private_health";'
        cases = [
            (["fn f<'a>(x: &str) { // don't /*", leak, "}"], [2]),
            (['const MSG: &\'static str = "don\'t";', '// private_health', 'let pat = "/*";', leak], [4]),
            (['let x = r#type; let s = "foo', '/*', '";', leak], [4]),
            (['let s = cr#"', '/*', '"#;', leak], [4]),
            (['let s = cr#"embedded " quote', '/*', '"#;', leak], [4]),
            (['let x = r#type; /* comment', 'private_health', '*/'], []),
            (['quote! { #ident /* comment', 'private_health', '*/ }'], []),
        ]
        for lines, expected in cases:
            with self.subTest(lines=lines), tempfile.TemporaryDirectory() as tmp:
                write(tmp, {"services/api/src/public/a.rs": "\n".join(lines)})
                found = check_leak.check(Path(tmp), C.load_rules())
                self.assertEqual([("LEAK-I11-PUBLIC", n) for n in expected], [(f.rule, f.line) for f in found])

    def test_rust_character_literals_preserve_comments(self):
        for char in ['"', '한', r"\'", r'\"', r"\\", r"\n", r"\r", r"\t", r"\0", r"\x41", r"\u{1_F600}"]:
            with self.subTest(char=char):
                self.assertEqual(len(char) + 2, check_leak.rust_char_end(f"'{char}'", 0))
                lines = [f"let c = '{char}'; /* comment", 'private_health', '*/']
                self.assertEqual([False, True, True], check_leak.comment_lines(lines, ".rs"))

    def test_rust_non_characters_consume_only_the_apostrophe(self):
        for char in ["", "ab", r"\q", r"\x80", r"\u{D800}", r"\u{110000}", r"\u{1234567}"]:
            with self.subTest(char=char):
                self.assertEqual(1, check_leak.rust_char_end(f"'{char}'", 0))

    def test_comment_only_and_blank_lines_skip(self):
        self.assertEqual([True, True, True], check_leak.comment_lines(['// note', '', '   /* c */'], ".rs"))


class LeakMissingRoot(unittest.TestCase):
    """Audit 13: --root /nonexistent must fail (exit 2), not scan nothing and exit 0."""

    def run_cli(self, root):
        return subprocess.run([sys.executable, "-I", str(CI / "check_leak.py"), "--root", str(root)],
                              capture_output=True, text=True)

    def test_missing_root_fails_with_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_cli(Path(tmp) / "nonexistent")
        self.assertEqual(2, r.returncode, r.stdout + r.stderr)
        self.assertIn("root", r.stderr)

    def test_file_root_fails_with_usage_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "file.txt"
            f.write_text("x", encoding="utf-8")
            r = self.run_cli(f)
        self.assertEqual(2, r.returncode, r.stdout + r.stderr)

    def test_empty_root_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_cli(tmp)
        self.assertEqual(0, r.returncode, r.stdout + r.stderr)


class _Handler(http.server.BaseHTTPRequestHandler):
    status = 404

    def do_ANY(self):
        self.send_response(self.status)
        self.end_headers()

    do_GET = do_POST = do_PUT = do_ANY

    def log_message(self, *a):
        pass


class SkeletonRuntime(unittest.TestCase):
    def serve(self, status):
        handler = type("H", (_Handler,), {"status": status})
        srv = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def test_real_http_inactive_route_passes_and_live_route_fails(self):
        flags = C.load_json(C.FLAGS_PATH)
        self.assertEqual([], check_skeleton.probe_routes(self.serve(404), flags))
        live = check_skeleton.probe_routes(self.serve(200), flags)
        self.assertEqual({"SKEL-ROUTE-LIVE"}, {f.rule for f in live})
        self.assertEqual(3, len(live))  # consultation, agent and quote routes

    def test_template_runs_green_and_red(self):
        tmpl = (CI / "templates/test_skeleton_unexposed.py.tmpl").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            test_file = Path(tmp) / "test_skeleton_unexposed.py"
            test_file.write_text(tmpl.replace('os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "ci")', repr(str(CI))), encoding="utf-8")
            routes = Path(tmp) / "routes.json"
            routes.write_text(json.dumps(["/", "/coverage", "/legal"]))

            def run(base, ui):
                env = dict(os.environ, ONJ_SKELETON_BASE_URL=base or "", ONJ_UI_ROUTES_JSON=str(ui))
                return subprocess.run([sys.executable, "-I", str(test_file)], cwd=tmp, env=env, capture_output=True, text=True)

            def fails_with(proc, marker, why):
                self.assertNotEqual(0, proc.returncode, why)
                self.assertIn(marker, proc.stdout + proc.stderr, why)

            self.assertEqual(0, run(self.serve(404), routes).returncode)
            fails_with(run(self.serve(200), routes), "SKEL-ROUTE-LIVE", "live skeleton route must fail the template")
            routes.write_text(json.dumps(["/", "/agent/home"]))
            fails_with(run(self.serve(404), routes), "SKEL-EXPOSED-UI", "exposed UI route must fail the template")
            fails_with(run("", routes), "ONJ_SKELETON_BASE_URL", "missing base URL must fail, not skip")
            fails_with(run(self.serve(404), Path(tmp) / "absent.json"), "ONJ_UI_ROUTES_JSON", "missing UI routes input must fail, not skip")

class FlagsFile(unittest.TestCase):
    def test_all_skeleton_flags_default_off_and_have_gates(self):
        flags = C.load_json(C.FLAGS_PATH)
        self.assertTrue(flags["flags"])
        for f in flags["flags"]:
            self.assertIs(False, f["default"], f["id"])
            self.assertIs(True, f["skeleton"], f["id"])
            self.assertTrue(f["enable_gate"].strip(), f["id"])

    def test_spec_58_routes_are_reserved(self):
        flags = C.load_json(C.FLAGS_PATH)
        routes = {(r["method"], r["path"]) for f in flags["flags"] for r in f["inactive_routes"]}
        self.assertIn(("POST", "/v1/consultation-requests"), routes)
        self.assertIn(("GET", "/agent"), routes)

    def test_no_model_identifiers_or_absolute_paths_in_rule_files(self):
        import re

        for p in (C.FLAGS_PATH, C.RULES_PATH):
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"claude-|gpt-\d|gemini-\d|/home/|/workspace/", text), p.name)


if __name__ == "__main__":
    unittest.main()
