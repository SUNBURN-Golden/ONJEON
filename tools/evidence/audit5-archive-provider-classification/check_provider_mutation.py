#!/usr/bin/env python3
"""Reintroduce the permissive emulator fallback in memory; regressions must catch it."""
import ast
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/tests"))
import test_store_provider as tests


def main():
    tree = ast.parse(inspect.getsource(tests.sa._s3_endpoint))
    function = tree.body[0]
    assert isinstance(function.body[-1], ast.Raise)
    function.body[-1] = ast.parse('return "emulator", endpoint_url').body[0]
    namespace = dict(tests.sa.__dict__)
    exec(compile(ast.fix_missing_locations(tree), "<permissive-emulator-mutation>", "exec"), namespace)
    suite = unittest.TestSuite([
        tests.Provider("test_explicit_aws_and_other_remote_endpoints_are_refused"),
        tests.Provider("test_lookalike_host_is_not_r2"),
        tests.EndpointGate("test_remote_endpoint_is_refused_before_client_creation"),
        tests.EndpointGate("test_archive_cli_refuses_custom_endpoint_with_or_without_job"),
    ])
    with mock.patch.object(tests.sa, "_s3_endpoint", namespace["_s3_endpoint"]):
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    detected = {getattr(test, "test_case", test).id() for test, _ in result.failures + result.errors}
    if result.testsRun != 4 or result.skipped or len(detected) != 4:
        raise SystemExit("mutation escaped or required regressions did not run")
    print("MUTATION REJECTED: all four regression tests detected the permissive fallback")


if __name__ == "__main__":
    main()
