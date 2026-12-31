"""Local S1 HTTP and public/private contract checks for T-AP-09."""

from functools import cache
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
TEST_IDS = [
    ("need-result-reasons", "NeedChecks.test_result_reasons"),
    ("need-flow-keep-addnone-hold-reviewadd", "NeedChecks.test_loopback_flow"),
    ("reason-evidence-by-kind", "NeedChecks.test_basis"),
    ("no-composite-score", "NeedChecks.test_no_score"),
    ("need-independent-of-paid-fields", "NeedChecks.test_paid_fields"),
]


def run(*args):
    done = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, check=False)
    if done.returncode:
        raise AssertionError(done.stdout + done.stderr)
    return done.stdout


@cache
def native(package="onjeon-api", path="public::need::tests::"):
    output = run("cargo", "test", "--locked", "-p", package, "--lib", path)
    if not re.search(r"test result: ok\. [1-9]\d* passed; 0 failed; 0 ignored;", output):
        raise AssertionError(output)
    return {name.removeprefix(path) for name in re.findall(r"^test (\S+) \.\.\. ok$", output, re.M)}


def property_names(value):
    if isinstance(value, dict):
        yield from value.get("properties", {})
        for child in value.values():
            yield from property_names(child)
    elif isinstance(value, list):
        for child in value:
            yield from property_names(child)


class NeedChecks(unittest.TestCase):
    def test_result_reasons(self):
        self.assertIn("need_four_verdicts_and_single_decisive_question", native())
        self.assertIn("need_replay_preserves_meaning_and_detects_reused_keys", native())
        self.assertIn("need_unavailable_basis_cannot_support_a_conclusion", native())
        self.assertIn("application_correction_needs_a_new_release_reference",
                      native("onjeon-criteria", "application::tests::"))

    def test_loopback_flow(self):
        run("cargo", "build", "--locked", "-p", "onjeon-api", "--bin", "onjeon-api")
        output = run(sys.executable, "-I", str(Path(__file__).with_name("public_smoke.py")))
        cases = re.findall(r"^public need PASS (\w+) (\w+) fact, user_assumption", output, re.M)
        self.assertCountEqual(cases, [
            ("covered", "keep"), ("funded", "no_add"), ("incomplete", "hold"),
            ("review", "review_add"),
        ])
        self.assertIn("hold fact, user_assumption, unknown", output)

    def test_basis(self):
        self.assertIn("need_reason_basis_by_kind_rejects_missing_or_foreign_refs", native())
        self.assertIn("application_missing_is_closed_and_no_default_is_exposed",
                      native("onjeon-criteria", "application::tests::"))

    def test_no_score(self):
        self.assertIn("need_no_composite_score_or_empty_reasons_in_either_contract", native())
        for name in ("need_result", "public_need_result"):
            schema = json.loads((ROOT / "packages/schemas/json" / f"{name}.schema.json").read_text())
            self.assertFalse(schema["additionalProperties"])
            self.assertIn("reasons", schema["required"])
            self.assertFalse(set(property_names(schema)) & {
                "rank", "ranking", "score", "composite_score", "recommendation",
            })

        public = json.loads((ROOT / "packages/schemas/openapi/public.v1.yaml").read_text())
        request = public["components"]["schemas"]["NeedAssessmentRequest"]
        self.assertFalse(set(property_names(request)) & {"rank", "score"})

    def test_paid_fields(self):
        self.assertIn("need_independent_of_paid_fields", native())
        self.assertIn("need_rejects_unsourced_defaults_incentives_and_unknown_private_fields", native())
        public = json.loads((ROOT / "packages/schemas/openapi/public.v1.yaml").read_text())
        request = public["components"]["schemas"]["NeedAssessmentRequest"]
        policy = json.loads((ROOT / "infra/ci/deps.json").read_text())
        forbidden = set(policy["leak"]["i10"]["money_fields"])
        self.assertTrue(forbidden)
        self.assertFalse(set(property_names(request)) & forbidden)
