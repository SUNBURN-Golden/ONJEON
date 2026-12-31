"""Audit 6: task completion cannot silently skip required IDs described in prose."""
import ast
import contextlib
import copy
import importlib.util
import io
import json
import os
import py_compile
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import task_test_coverage as coverage  # noqa: E402

SPEC = importlib.util.spec_from_file_location("product_coverage_spec", ROOT / coverage.REGISTRY.parent / "검증/spec_check.py")
sc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sc)
TASKS = json.loads((ROOT / coverage.REGISTRY).read_text(encoding="utf-8"))
PRODUCTS = [t for t in TASKS["tasks"] if t["id"] not in ("T-OP-00", "T-OP-09")]


class ProductCoverageContract(unittest.TestCase):
    def problems(self, tasks):
        return sc.product_test_contract_problems({t["id"]: t for t in tasks})

    def test_every_product_task_has_completion_command_and_writable_suite(self):
        task_ids = {t["id"] for t in PRODUCTS}
        self.assertEqual(len(task_ids), len(PRODUCTS))
        self.assertLessEqual({"T-DT-07", "T-DT-08"}, task_ids)
        self.assertEqual(self.problems(PRODUCTS), [])

    def test_removing_command_completion_or_scope_for_each_product_fails(self):
        for t in PRODUCTS:
            tid = t['id']
            for field, value in (
                ('tests', f'python3 -I tools/task_test_coverage.py --task {tid}'),
                ('done_criteria', f'python3 -I tools/task_test_coverage.py --task {tid}'),
                ('allowed_paths', f'tools/task_tests/{tid}/**'),
                ('conflict_paths', f'tools/task_tests/{tid}/**'),
            ):
                with self.subTest(task=tid, field=field):
                    changed = copy.deepcopy(t)
                    changed[field].remove(value)
                    self.assertTrue(self.problems([changed]))

    def test_command_cannot_be_redirected_to_another_task_or_masked(self):
        for suffix in (' --task T-XX-99', ' || true', '; true', ' --help'):
            t = copy.deepcopy(PRODUCTS[0])
            t['tests'][-1] += suffix
            self.assertTrue(self.problems([t]))
        t['tests'] = [t['done_criteria'][-1]] * 2
        self.assertTrue(self.problems([t]))

    def test_every_prose_id_is_required_even_if_registered_on_another_task(self):
        for task in PRODUCTS:
            for tid in task['required_test_ids']:
                with self.subTest(task=task['id'], required_id=tid):
                    changed = copy.deepcopy(PRODUCTS)
                    next(t for t in changed if t['id'] == task['id'])['required_test_ids'].remove(tid)
                    self.assertTrue(self.problems(changed))

    def test_existing_prose_obligations_are_registered_on_their_own_tasks(self):
        expected = {
            "T-KN-03": {"provider_sdk_only_here"},
            "T-KN-06": {"review-provider-run-evidence"},
            "T-OP-03": {"review-pilot-measurement-evidence"},
            "T-OP-06": {"security-inspection-evidence"},
            "T-UX-01": {"user-comprehension-evidence", "ux-confirmation-round-passed"},
            "T-OP-07": {"rehearsal-operation-evidence"},
            "T-CT-08": {"amount-evidence-axes-required"},
            "T-DT-02": {"clause-id-reextract-new"},
            "T-KN-05": {"O03-label-promotion"},
            "T-OP-08": {"evidence-provenance-recorded", "ux-confirmation-round-passed"},
        }
        tasks = {t["id"]: t for t in PRODUCTS}
        for tid, ids in expected.items():
            with self.subTest(task=tid):
                self.assertLessEqual(ids, set(tasks[tid]["required_test_ids"]))
                self.assertEqual(self.problems([tasks[tid]]), [])

    def test_named_completion_test_cannot_disappear_with_its_prose_entry(self):
        task = copy.deepcopy(next(t for t in PRODUCTS if t["id"] == "T-DT-02"))
        test_id = "clause-id-reextract-new"
        self.assertTrue(any(f"(시험 {test_id})" in c for c in task["done_criteria"]))
        task["required_test_ids"] = []
        task["tests"] = [t for t in task["tests"] if not t.startswith("시험 ")]
        self.assertIn(test_id, " ".join(self.problems([task])))
        # No coverage.py to catch the omission. The criterion alone must block
        # the runner's empty-list fast path.
        with tempfile.TemporaryDirectory() as root, self.assertRaisesRegex(ValueError, test_id):
            coverage.run_task(Path(root), task, io.StringIO())

    def test_underscored_completion_test_cannot_disappear_with_its_prose_entry(self):
        task = copy.deepcopy(next(t for t in PRODUCTS if t["id"] == "T-KN-03"))
        test_id = "provider_sdk_only_here"
        self.assertTrue(any(f"시험 {test_id}가" in c for c in task["done_criteria"]))
        task["required_test_ids"] = []
        task["tests"] = [t for t in task["tests"] if not t.startswith("시험 ")]
        self.assertIn(test_id, " ".join(self.problems([task])))
        with tempfile.TemporaryDirectory() as root, self.assertRaisesRegex(ValueError, test_id):
            coverage.run_task(Path(root), task, io.StringIO())

    def test_gateway_adapter_requires_one_exact_native_pass(self):
        task = next(t for t in PRODUCTS if t["id"] == "T-KN-03")
        passed = ("running 1 test\ntest provider_sdk_only_here ... ok\n\n"
                  "test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 2 filtered out; finished in 0.01s\n")
        empty = ("running 0 tests\n\n"
                 "test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.01s\n")
        ignored = ("running 1 test\ntest provider_sdk_only_here ... ignored\n\n"
                   "test result: ok. 0 passed; 0 failed; 1 ignored; 0 measured; 2 filtered out; finished in 0.01s\n")
        for code, output, expected in (
            (0, passed, 0),
            (0, empty, 1),
            (0, ignored, 1),
            (0, passed.replace("provider_sdk_only_here", "provider_sdk_only_here_other"), 1),
            (0, passed.split("test result:")[0], 1),
            (0, passed.replace("1 passed", "2 passed"), 1),
            (1, passed, 1),
        ):
            result = subprocess.CompletedProcess([], code, output, "")
            with self.subTest(code=code, output=output), mock.patch("subprocess.run", return_value=result) as run:
                stream = io.StringIO()
                self.assertEqual(coverage.run_task(ROOT, task, stream), expected, stream.getvalue())
                run.assert_called_once()
                self.assertIn("--exact", run.call_args.args[0])

    def test_work_spec_lists_each_suite_command_and_required_ids(self):
        spec = (ROOT / coverage.REGISTRY.parent / "03_작업명세.md").read_text(encoding="utf-8")
        rows = [line.strip("|").strip().split(" | ") for line in spec.splitlines()
                if line.startswith("| T-")]
        for task in PRODUCTS:
            tid = task["id"]
            command = f"python3 -I tools/task_test_coverage.py --task {tid}"
            with self.subTest(task=tid):
                summary, criteria = [row for row in rows if row[0] == tid]
                self.assertIn(f"tools/task_tests/{tid}/**", summary[8].split(", "))
                self.assertIn(command, summary[9].split(" / "))
                self.assertIn(command, criteria[3].split("; "))
                self.assertEqual(", ".join(task["required_test_ids"]) or "—", criteria[4])

    def test_empty_malformed_duplicate_and_unmapped_prose_fail(self):
        self.assertTrue(self.problems([]))
        for ids in (None, 'some-id', [''], ['some-id', 'some-id'], [{}]):
            t = copy.deepcopy(PRODUCTS[0])
            t['required_test_ids'] = ids
            self.assertTrue(self.problems([t]))
        t = copy.deepcopy(PRODUCTS[0])
        t['tests'].append('시험 수동 확인')
        self.assertTrue(self.problems([t]))

    def test_g12d_is_an_executable_spec_gate(self):
        tasks = copy.deepcopy(TASKS)
        next(t for t in tasks['tasks'] if t['id'] == 'T-AP-02')['tests'].pop()
        # Other spec gates are exercised by their own regression suites.
        sc.RESULTS.clear()
        self.addCleanup(sc.RESULTS.clear)
        with warnings.catch_warnings(), mock.patch.object(sc, 'load', side_effect=lambda name: tasks if name == 'tasks.json' else
                               json.loads((ROOT / coverage.REGISTRY.parent / name).read_text())), \
                mock.patch('sys.argv', ['spec_check.py', '--repo', str(ROOT)]), \
                contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore", ResourceWarning)
            with self.assertRaises(SystemExit) as result:
                sc.main()
        self.assertEqual(result.exception.code, 1)
        self.assertFalse(next(r for r in sc.RESULTS if r['check'].startswith('G12d '))['ok'])


class TaskCoverageExecution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'tools/task_tests/T-AA-01/coverage.py'
        self.path.parent.mkdir(parents=True)
        self.task = {'id': 'T-AA-01', 'required_test_ids': ['first-id', 'second-id'],
                     'tests': ['시험 first-id: first', '시험 second-id: second']}
        self.source = '''import unittest
TEST_IDS = [("first-id", "Contract.test_first"), ("second-id", "Contract.test_second")]
class Contract(unittest.TestCase):
    def test_first(self):
        self.assertEqual(2 + 2, 4)
    def test_second(self):
        self.assertRaises(ValueError, int, "x")
'''
        self.path.write_text(self.source)

    def run_task(self):
        self.output = io.StringIO()
        return coverage.run_task(self.root, self.task, self.output)

    def cli(self):
        registry = self.root / 'tasks.json'
        registry.write_text(json.dumps({'tasks': [self.task]}))
        return subprocess.run([sys.executable, '-I', str(ROOT / 'tools/task_test_coverage.py'),
                               '--root', str(self.root), '--registry', str(registry), '--task', self.task['id']],
                              capture_output=True, text=True, cwd=self.root)

    def test_runs_every_registered_method_and_reports_exact_counts(self):
        self.assertEqual(self.cli().returncode, 0)
        self.assertEqual(self.run_task(), 0)
        self.assertIn('required=2, ran=2', self.output.getvalue())

    def test_same_size_source_edit_ignores_valid_timestamp_bytecode(self):
        # Prime a real timestamp-based .pyc even with hash-based defaults or -B.
        stat = self.path.stat()
        py_compile.compile(str(self.path), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        changed = self.source.replace("2 + 2, 4", "2 + 2, 5")
        self.path.write_text(changed)
        os.utime(self.path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.path.stat().st_size, stat.st_size)
        result = self.cli()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("4 != 5", result.stdout)
        self.assertEqual(self.run_task(), 1)

    def test_noop_assertion_overrides_do_not_count(self):
        source = self.source.replace("self.assertEqual(2 + 2, 4)", "self.assertTrue(False)")
        for replacement in (
            "    def assertTrue(self, value):\n        pass\n",
            "    def __init__(self, methodName):\n"
            "        super().__init__(methodName)\n"
            "        self.assertTrue = lambda value: None\n",
        ):
            with self.subTest(replacement=replacement):
                self.path.write_text(source + replacement)
                result = self.cli()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("required-ID test ran no unittest assertions", result.stdout)

    def test_registration_import_cannot_exit_successfully(self):
        for statement in ("raise SystemExit(0)", "raise SystemExit"):
            with self.subTest(statement=statement):
                self.path.write_text(self.source + statement + "\n")
                result = self.cli()
                self.assertEqual(result.returncode, 1)
                self.assertIn("coverage FAIL", result.stderr)
                self.assertIn("SystemExit", result.stderr)
                self.assertNotIn("coverage=PASS", result.stdout)

    def test_removing_each_registration_or_method_fails(self):
        for test_id, target in coverage.inventory(ast.parse(self.path.read_text()), self.task['required_test_ids']):
            with self.subTest(test_id=test_id):
                self.path.write_text(self.source.replace(f'("{test_id}", "{target}")', '("unknown-id", "Contract.test_first")'))
                self.assertNotEqual(self.cli().returncode, 0)
                self.path.write_text(self.source.replace('def '+target.split('.')[1]+'(', 'def removed('))
                self.assertNotEqual(self.cli().returncode, 0)

    def test_missing_malformed_empty_dynamic_duplicate_and_reused_registries_fail(self):
        for source in ('', '{', 'TEST_IDS = []', 'TEST_IDS = make_tests()',
                       self.source.replace('second-id', 'first-id'),
                       self.source.replace('Contract.test_second', 'Contract.test_first'),
                       self.source.replace('Contract.test_second', 'Contract'),
                       self.source + '\nTEST_IDS = []\n',
                       self.source + '\nTEST_IDS.pop()\n'):
            with self.subTest(source=source):
                self.path.write_text(source)
                self.assertNotEqual(self.cli().returncode, 0)
        self.path.unlink()
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn('coverage FAIL', result.stderr)

    def test_failure_error_skips_expected_failure_and_zero_run_fail(self):
        for edit in (
            ('self.assertEqual(2 + 2, 4)', 'self.assertEqual(2 + 2, 5)'),
            ('self.assertEqual(2 + 2, 4)', 'raise RuntimeError("failure")'),
            ('self.assertEqual(2 + 2, 4)', 'pass'),
            ('self.assertEqual(2 + 2, 4)', 'self.skipTest("not implemented")'),
            ('    def test_first', '    @unittest.skip("missing evidence")\n    def test_first'),
            ('    def test_first', '    @unittest.expectedFailure\n    def test_first'),
            ('class Contract(unittest.TestCase):', 'class Contract(unittest.TestCase):\n    def run(self, result):\n        return result'),
            ('class Contract(unittest.TestCase):', 'class Contract(unittest.TestCase):\n    def run(self, result):\n        result.startTest(self)\n        result.stopTest(self)'),
        ):
            with self.subTest(edit=edit):
                source = self.source.replace(*edit)
                if 'expectedFailure' in source:
                    source = source.replace('self.assertEqual(2 + 2, 4)', 'self.fail("expected")')
                self.path.write_text(source)
                self.assertEqual(self.cli().returncode, 1)

    def test_start_without_stop_or_result_cannot_pass(self):
        self.path.write_text(self.source + '''
    def run(self, result):
        result.startTest(self)
        return result
''')
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn('did not record a validated success', result.stdout)
        self.assertIn('required=2, ran=2', result.stdout)
        self.assertIn('coverage=FAIL', result.stdout)

    def test_custom_run_cannot_redirect_both_ids_to_one_method(self):
        for redirect in ('self._testMethodName = "test_first"', 'self.test_second = self.test_first'):
            with self.subTest(redirect=redirect):
                self.path.write_text(self.source + f'''
    def run(self, result):
        {redirect}
        return super().run(result)
''')
                self.assertEqual(self.cli().returncode, 1)

    def test_constructor_cannot_alias_two_registered_methods(self):
        self.path.write_text(self.source + '''
    def __init__(self, methodName):
        super().__init__(methodName)
        self.test_second = self.test_first
''')
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("second-id", result.stderr)
        self.assertIn("reuses the test implementation of Contract.test_first", result.stderr)
        self.assertNotIn("coverage=PASS", result.stdout)
        with self.assertRaisesRegex(ValueError, "reuses the test implementation"):
            self.run_task()

    def test_duplicate_success_cannot_cover_another_registered_method(self):
        self.path.write_text(self.source + '''
    def run(self, result):
        result.startTest(self)
        getattr(self, self._testMethodName)()
        if self._testMethodName == "test_first":
            result.addSuccess(self)
            result.addSuccess(self)
        return result
''')
        self.assertEqual(self.cli().returncode, 1)

    def test_required_list_empty_drift_duplicate_unknown_and_prose_cannot_pass(self):
        for ids in ([], ['new-id'], ['first-id'], ['first-id', 'first-id'], None, 'first-id'):
            self.task['required_test_ids'] = ids
            self.assertEqual(self.cli().returncode, 1)
        self.task['required_test_ids'] = []
        self.task['tests'] = []
        # A leftover registration must not pass when its IDs were removed.
        self.assertEqual(self.cli().returncode, 1)
        self.path.unlink()
        result = self.cli()
        self.assertEqual(result.returncode, 0)
        self.assertIn('required_test_ids=[]', result.stdout)
        self.task['tests'] = ['시험 (수동 측정)']
        self.assertEqual(self.cli().returncode, 1)

    def test_all_current_product_ids_fail_if_task_implementation_is_missing(self):
        for t in PRODUCTS:
            if not t['required_test_ids']:
                continue
            with self.subTest(task=t['id']), self.assertRaises(OSError):
                coverage.run_task(self.root, t, io.StringIO())

    def test_module_and_class_fixture_skips_or_errors_fail(self):
        for fixture in (
            '\ndef setUpModule():\n    raise unittest.SkipTest("missing environment")\n',
            '\ndef setUpModule():\n    raise RuntimeError("missing fixture")\n',
        ):
            with self.subTest(fixture=fixture):
                self.path.write_text(self.source + fixture)
                self.assertEqual(self.cli().returncode, 1)
        self.path.write_text(self.source.replace('class Contract(unittest.TestCase):',
            'class Contract(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n        raise unittest.SkipTest("missing evidence")'))
        self.assertEqual(self.cli().returncode, 1)

    def test_empty_helper_named_like_an_assertion_is_not_a_check(self):
        source = self.source.replace("self.assertEqual(2 + 2, 4)", "self.assertContract()")
        self.path.write_text(source + "    def assertContract(self):\n        pass\n")
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn("required-ID test ran no unittest assertions", result.stdout)

    def test_fixture_assertions_cannot_pass_empty_required_methods(self):
        empty = self.source.replace('self.assertEqual(2 + 2, 4)', 'pass') \
                           .replace('self.assertRaises(ValueError, int, "x")', 'pass')
        for fixture in (
            '    def setUp(self):\n        self.assertTrue(True)\n',
            '    def tearDown(self):\n        self.assertTrue(True)\n',
            '    def setUp(self):\n        self.assertTrue(True)\n'
            '    def tearDown(self):\n        self.assertTrue(True)\n',
            '    def setUp(self):\n        self.addCleanup(self.assertTrue, True)\n',
        ):
            with self.subTest(fixture=fixture):
                self.path.write_text(empty.replace('class Contract(unittest.TestCase):\n',
                                                   'class Contract(unittest.TestCase):\n' + fixture))
                result = self.cli()
                self.assertEqual(result.returncode, 1)
                self.assertIn('required-ID test ran no unittest assertions', result.stdout)
        # Reviewer reproduction: one required ID, shared setUp assertion, pass body.
        self.task['required_test_ids'] = ['first-id']
        self.task['tests'] = ['시험 first-id: first']
        self.path.write_text('import unittest\n'
                             'TEST_IDS = [("first-id", "EmptyRequiredTest.test_missing_product_behavior")]\n'
                             'class EmptyRequiredTest(unittest.TestCase):\n'
                             '    def setUp(self):\n        self.assertTrue(True)\n'
                             '    def test_missing_product_behavior(self):\n        pass\n')
        self.assertEqual(self.cli().returncode, 1)

    def test_fixture_assertions_cannot_mask_one_empty_method_of_two(self):
        source = self.source.replace('self.assertRaises(ValueError, int, "x")', 'pass')
        source = source.replace('class Contract(unittest.TestCase):\n',
                                'class Contract(unittest.TestCase):\n'
                                '    def setUp(self):\n        self.assertTrue(True)\n')
        self.path.write_text(source)
        self.assertEqual(self.cli().returncode, 1)

    def test_real_method_assertions_pass_alongside_fixture_assertions(self):
        for fixture in (
            '    def setUp(self):\n        self.assertTrue(True)\n',
            '    def setUp(self):\n        self.assertTrue(True)\n'
            '    def tearDown(self):\n        self.assertTrue(True)\n',
            '    def helper(self):\n        self.assertEqual(1, 1)\n',
        ):
            with self.subTest(fixture=fixture):
                source = self.source.replace('class Contract(unittest.TestCase):\n',
                                             'class Contract(unittest.TestCase):\n' + fixture)
                if 'helper' in fixture:
                    source = source.replace('self.assertEqual(2 + 2, 4)',
                                            'self.helper()\n        with self.subTest(x=1):\n'
                                            '            self.assertTrue(True)')
                self.path.write_text(source)
                self.assertEqual(self.cli().returncode, 0)

    def test_method_aliases_cannot_share_one_implementation(self):
        # Reviewer reproduction: distinct target strings, one resolved method.
        head = ('import unittest\n'
                'TEST_IDS = [("first-id", "Contract.test_first"), ("second-id", "{second}")]\n'
                'class Contract(unittest.TestCase):\n'
                '    def test_first(self):\n        self.assertEqual(2 + 2, 4)\n')
        for source in (
            head.format(second='Contract.test_second') + '    test_second = test_first\n',
            head.format(second='Contract.test_second') + '\nContract.test_second = Contract.test_first\n',
            head.format(second='Second.test_second') + '\nclass Second(unittest.TestCase):\n    test_second = Contract.test_first\n',
            head.format(second='Derived.test_first') + '\nclass Derived(Contract):\n    pass\n',
        ):
            with self.subTest(source=source):
                self.path.write_text(source)
                result = self.cli()
                self.assertEqual(result.returncode, 1)
                self.assertIn('reuses the test implementation', result.stderr)
                with self.assertRaises(ValueError):
                    self.run_task()

    def test_distinct_implementations_with_same_method_name_pass(self):
        self.path.write_text('import unittest\n'
                             'TEST_IDS = [("first-id", "Contract.test_check"), ("second-id", "Other.test_check")]\n'
                             'class Contract(unittest.TestCase):\n'
                             '    def test_check(self):\n        self.assertEqual(2 + 2, 4)\n'
                             'class Other(unittest.TestCase):\n'
                             '    def test_check(self):\n        self.assertRaises(ValueError, int, "x")\n')
        self.assertEqual(self.cli().returncode, 0)
        self.assertEqual(self.run_task(), 0)
        self.assertIn('required=2, ran=2', self.output.getvalue())

    def test_task_isolation_does_not_borrow_another_task_registration(self):
        self.task['id'] = 'T-AA-02'
        with self.assertRaises(OSError):
            self.run_task()


if __name__ == '__main__':
    unittest.main()
