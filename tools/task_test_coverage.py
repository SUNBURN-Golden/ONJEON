#!/usr/bin/env python3
"""Run a product task's required-ID tests. Missing implementations fail closed.

Registration: tools/task_tests/<task>/coverage.py, with a literal TEST_IDS list
of (required_id, "TestCaseClass.test_method") pairs. Each target must resolve to
one unittest in that module, and each required ID needs its own implementation:
aliases resolving to the same method are rejected. Native Rust/Flutter/web tests
use unittest adapters that verify the native test count, exit status and
evidence (see task_tests/README.md).
This is a task completion check, not a claim of product/release readiness.
"""
import argparse
import ast
from collections import Counter
import functools
import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest
from types import MethodType

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path("docs/blueprint/proposals/설계검토_결과/tasks.json")
TASK_ID = re.compile(r"T-[A-Z]{2}-\d{2}")
# Preserve the case of named checks such as O03-label-promotion.
TEST_ID = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][a-z0-9]+)+")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def required_ids(task):
    ids = task.get("required_test_ids")
    require(isinstance(ids, list) and all(isinstance(i, str) and TEST_ID.fullmatch(i) for i in ids),
            "required_test_ids must be a list of test IDs")
    require(len(ids) == len(set(ids)), "duplicate required_test_ids")
    return ids


def inventory(tree, required):
    assignments = [n.value for n in tree.body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "TEST_IDS" for t in n.targets)]
    require(len(assignments) == 1, "exactly one literal TEST_IDS assignment required")
    entries = ast.literal_eval(assignments[0])
    require(isinstance(entries, list) and bool(entries), "TEST_IDS must be a nonempty list")
    require(all(isinstance(e, (list, tuple)) and len(e) == 2
                and all(isinstance(s, str) and s for s in e) for e in entries),
            "TEST_IDS entries must be (required_id, Class.test_method) pairs")
    ids, targets = zip(*entries)
    missing, unlisted = sorted(set(required) - set(ids)), sorted(set(ids) - set(required))
    repeated = sorted(k for k, v in Counter(ids).items() if v > 1)
    reused = sorted(k for k, v in Counter(targets).items() if v > 1)
    require(not (missing or unlisted or repeated or reused),
            f"missing={missing}, unlisted={unlisted}, repeated={repeated}, reused_tests={reused}")
    require(all(re.fullmatch(r"[A-Za-z_]\w*\.test_\w+", target) for target in targets),
            "each target must be Class.test_method in coverage.py")
    return entries


# Capture the originals before loading any task module. Class and instance
# overrides (including no-op replacements) must never earn assertion credit.
ASSERTIONS = {name: method for name, method in vars(unittest.TestCase).items()
              if name.startswith("assert") and callable(method)}


class RequiredResult(unittest.TextTestResult):
    """An empty method is not a passing counterpart to a required ID.

    Only assertions run inside the registered test method count. Assertions
    in setUp/tearDown/cleanup fixtures cannot satisfy an empty method.
    """
    def __init__(self, *args, registered, **kwargs):
        super().__init__(*args, **kwargs)
        self.pending = registered.copy()

    @staticmethod
    def track_method(test, name, method):
        # Wrap the registered method before a custom run() can redirect it.
        @functools.wraps(method)
        def counted_method(*args, **kwargs):
            test._required_counting = True
            try:
                value = method(*args, **kwargs)
                test._required_method = name
                return value
            finally:
                test._required_counting = False

        setattr(test, name, counted_method)

    def startTest(self, test):
        super().startTest(test)
        test._required_assertions = 0
        test._required_counting = False
        test._required_method = None
        for name, original in ASSERTIONS.items():
            method = getattr(test, name, None)
            if not (isinstance(method, MethodType) and method.__self__ is test
                    and method.__func__ is original):
                continue

            @functools.wraps(method)
            def counted(*args, _method=method, **kwargs):
                value = _method(*args, **kwargs)
                if test._required_counting:
                    test._required_assertions += 1
                return value
            setattr(test, name, counted)

    def addSuccess(self, test):
        method = getattr(test, "_required_method", None)
        if not method or not test._required_assertions:
            error = AssertionError("required-ID test ran no unittest assertions")
        elif self.pending.pop((id(test), method), None) is None:
            error = AssertionError("duplicate or unregistered required-ID test success")
        else:
            super().addSuccess(test)
            return
        self.addFailure(test, (AssertionError, error, None))

    def stopTestRun(self):
        # A custom run() can increment testsRun and omit stopTest entirely.
        # Report missing successes before unittest prints an otherwise clean run.
        if self.wasSuccessful() and not self.skipped and not self.expectedFailures:
            for test_id, case in self.pending.values():
                error = AssertionError(f"{test_id}: did not record a validated success")
                self.addFailure(case, (AssertionError, error, None))
        super().stopTestRun()


def run_task(root, task, stream):
    tid = task.get("id")
    require(isinstance(tid, str) and TASK_ID.fullmatch(tid), "invalid task ID")
    require(tid not in ("T-OP-00", "T-OP-09"), "daemon tasks use their own coverage runners")
    required = required_ids(task)
    # Removing an ID while leaving its prose description cannot create a passing empty denominator.
    tests = task.get("tests")
    require(isinstance(tests, list) and all(isinstance(t, str) for t in tests), "invalid tests")
    described = []
    for description in tests:
        if description.lstrip().startswith("시험 "):
            match = re.match(rf"시험 ({TEST_ID.pattern})(?=[:(\s])", description)
            require(match and match[1] in required, f"unregistered prose test: {description}")
            described.append(match[1])
    require(set(described) == set(required) and len(described) == len(set(described)),
            "required IDs and prose descriptions must match exactly once")
    # Completion criteria can refer to a test inline, e.g. "(시험 some-id)".
    # These references must be registered even if the tests entry is removed.
    criteria = task.get("done_criteria", [])
    require(isinstance(criteria, list) and all(isinstance(c, str) for c in criteria), "invalid done_criteria")
    for criterion in criteria:
        for ref in re.findall(rf"\b시험\s+({TEST_ID.pattern})(?![A-Za-z0-9_-])", criterion):
            require(ref in required, f"unregistered prose test in done_criteria: {ref}")
    path = root / "tools/task_tests" / tid / "coverage.py"
    if not required and not path.exists():
        print(f"{tid}: required_test_ids=[] (no required-ID tests declared)", file=stream)
        return 0
    # Inspect and execute the same snapshot. A timestamp-based .pyc can be
    # valid for a different same-size source file written in the same second.
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    entries = inventory(tree, required)
    spec = importlib.util.spec_from_file_location("task_coverage_" + tid.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(spec.name)
    sys.modules[spec.name] = module
    try:
        exec(compile(tree, str(path), "exec", dont_inherit=True), module.__dict__)
        require(module.TEST_IDS == entries, "TEST_IDS changed during module execution")
        suite = unittest.TestSuite()
        registered = {}
        implementations = []
        for test_id, target in entries:
            cls_name, method = target.split(".")
            cls = getattr(module, cls_name, None)
            declared = getattr(cls, method, None) if isinstance(cls, type) else None
            require(isinstance(cls, type) and issubclass(cls, unittest.TestCase)
                    and cls.__module__ == module.__name__ and callable(declared),
                    f"{test_id}: missing local unittest {target}")
            case = cls(method)
            require(type(case) is cls and case._testMethodName == method,
                    f"{test_id}: test target changed during construction")
            # __init__ can alias methods on the instance. Compare the underlying
            # functions across cases and wrap the exact callable we inspected.
            bound = getattr(case, method, None)
            function = getattr(bound, "__func__", bound)
            alias = next((prev for fn, prev in implementations if fn is function), None)
            require(alias is None,
                    f"{test_id}: {target} reuses the test implementation of {alias}")
            require(callable(bound) and function is getattr(declared, "__func__", declared),
                    f"{test_id}: {target} implementation changed during construction")
            implementations.append((function, target))
            print(f"{test_id} -> {target}", file=stream)
            RequiredResult.track_method(case, method, bound)
            registered[id(case), method] = (test_id, case)
            suite.addTest(case)
        result_class = functools.partial(RequiredResult, registered=registered)
        result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=result_class).run(suite)
        ok = (not result.pending and result.wasSuccessful() and result.testsRun == len(required)
              and not result.skipped and not result.expectedFailures)
        print(f"{tid}: required={len(required)}, ran={result.testsRun}, "
              f"skipped={len(result.skipped)}, expected_failures={len(result.expectedFailures)}, "
              f"coverage={'PASS' if ok else 'FAIL'}", file=stream)
        return 0 if ok else 1
    except SystemExit as exc:
        raise ValueError(f"premature SystemExit({exc.code!r}) in {path}") from exc
    finally:
        if previous is None:
            sys.modules.pop(spec.name, None)
        else:
            sys.modules[spec.name] = previous


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        data = json.loads((root / args.registry).read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        tasks = data["tasks"]
        require(isinstance(tasks, list) and all(isinstance(t, dict) for t in tasks), "tasks must be a list")
        tids = [t.get("id") for t in tasks]
        require(all(isinstance(tid, str) and TASK_ID.fullmatch(tid) for tid in tids)
                and len(set(tids)) == len(tids), "invalid/duplicate task IDs")
        matches = [t for t in tasks if t["id"] == args.task]
        require(len(matches) == 1, f"unknown task: {args.task}")
        sys.path.insert(0, str(root))
        return run_task(root, matches[0], sys.stdout)
    except (OSError, ValueError, SyntaxError, TypeError, KeyError, ImportError, AttributeError) as exc:
        print(f"{args.task}: coverage FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
