"""Audit 9: derived prices must be structured, recomputed and honestly labelled.

The finding was that `tools/validation_check.py` accepted any non-empty free-text
`derivation`, so changing a derived amount (or inventing one) passed as long as no
screen displayed it. This test pins the replacement rules and the sample/docs that
now use them:

- `derivation_kind` is a canonical vocabulary axis and a production schema field;
- `derivation` is an object whose `result_krw` equals the stored amount;
- every input amount is a whole token in its cited passage;
- the arithmetic is recomputed exactly, with explicit rounding only when needed;
- `table_derived` needs a rate artifact and a reproduction record;
- `annual_over_12` is non-comparable and labelled 월평균(연납÷12);
- derived prices cannot be displayed as direct disclosures.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "packages/schemas/codegen")]
import gen  # noqa: E402
import validation_check as vc  # noqa: E402


def prem(data, pid="p_sum_m_bundle", family="kyobo_cancer"):
    return next(p for p in data["families"][family]["premium_observations"] if p["observation_id"] == pid)


def price_line(data):
    return data["screens"]["coverage_detail.cancer.json"]["sections"]["why_this_price"]["price_line"]


class Sample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = vc.load()
        errors, _ = vc.check(cls.data)
        assert not errors, errors

    def test_bundle_is_a_recomputed_period_average_not_a_direct_disclosure(self):
        p = prem(self.data)
        self.assertEqual(p["value_state"], "derived")
        self.assertEqual(p["price_basis"], "illustrative")
        self.assertEqual(p["pay_cycle"], "monthly")
        self.assertEqual(p["package_binding"], "source_bundle")
        self.assertEqual(p["derivation_kind"], "period_total_over_count")
        self.assertIsInstance(p["derivation"], dict)
        self.assertEqual(p["derivation"]["kind"], "period_total_over_count")
        self.assertEqual(p["derivation"]["result_krw"], p["amount_krw"])
        self.assertEqual(p["derivation"]["count"], 3)
        self.assertEqual(p["derivation"]["inputs"], [
            {"amount_krw": 153870, "evidence_ref": "c_sum_price_bundle_3m"},
        ])
        self.assertEqual(3 * p["amount_krw"], p["derivation"]["inputs"][0]["amount_krw"])

    def test_every_screen_showing_the_derived_price_states_the_kind_and_label(self):
        label = "공시 예시에서 계산"
        for name, screen in self.data["screens"].items():
            refs = [s for s in _walk(screen)
                    if any("p_sum_m_bundle" in r for r in (s.get("refs") or [])) and "won" in s]
            for line in refs:
                with self.subTest(screen=name):
                    self.assertEqual(line["derivation_kind"], "period_total_over_count")
                    text = " ".join(str(line[k]) for k in ("chip", "label", "line", "note") if isinstance(line.get(k), str))
                    self.assertIn(label, text)


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk(value)


class CheckerRejectsFabrication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = vc.load()
        errors, _ = vc.check(cls.base)
        assert not errors, errors

    def check(self, mutate):
        data = copy.deepcopy(self.base)
        mutate(data)
        errors, _ = vc.check(data)
        self.assertTrue(errors, "the mutation must fail")
        return errors

    def test_a_fabricated_amount_fails_even_when_no_screen_displays_it(self):
        """The exact hole the audit reported: no screen display is involved."""
        def mutate(data):
            data["screens"] = {}
            p = prem(data)
            p["amount_krw"] = 999_999
            p["derivation"]["result_krw"] = 999_999
            p["derivation"] = "trust me"
        errors = self.check(mutate)
        self.assertTrue(any("structured derivation object" in e for e in errors), errors)

    def test_recomputing_from_the_inputs_rejects_a_plausible_amount(self):
        def mutate(data):
            data["screens"] = {}
            p = prem(data)
            p["amount_krw"] = 999_999
            p["derivation"]["result_krw"] = 999_999
        errors = self.check(mutate)
        self.assertTrue(any("recomputed 51,290" in e for e in errors), errors)

    def test_period_count_must_be_stated_in_the_source(self):
        """An exact divisor that the source never states is still a fabrication."""
        def mutate(data):
            data["screens"] = {}
            p = prem(data)
            p["amount_krw"] = 76_935
            p["derivation"]["result_krw"] = 76_935
            p["derivation"]["count"] = 2
        errors = self.check(mutate)
        self.assertTrue(any("count 2 with its period unit is not stated" in e for e in errors), errors)

    def test_observed_amount_cannot_be_table_derived(self):
        def mutate(data):
            p = prem(data)
            p["price_basis"] = "table_derived"
            p["value_state"] = "observed"
            p.pop("derivation_kind")
            p.pop("derivation")
        errors = self.check(mutate)
        self.assertTrue(any("price_basis=table_derived needs value_state=derived" in e for e in errors), errors)

    def table_annual(self, data, artifacts=True):
        """An annual amount that is itself a table reproduction, displayed as its ÷12 average."""
        p = prem(data)
        p.update(
            value_state="derived",
            price_basis="table_derived",
            derivation_kind="annual_over_12",
            pay_cycle="annual",
            comparison_eligible=False,
            evidence_refs=["c_sum_price_bundle_3m", "c_sum_surrender_1y"],
        )
        p["derivation"].update(
            kind="annual_over_12", result_krw=51_290, count=12,
            inputs=[{"amount_krw": 615_480, "evidence_ref": "c_sum_surrender_1y"}],
        )
        if artifacts:
            p["derivation"]["rate_artifact_ref"] = "raw:sha256:" + "a" * 64
            p["derivation"]["reproduction_record_ref"] = "raw:sha256:" + "b" * 64
        data["screens"] = {}
        return p

    def test_table_derived_annual_over_12_keeps_the_annual_reproduction_evidence(self):
        data = copy.deepcopy(self.base)
        self.table_annual(data)
        errors, _ = vc.check(data)
        self.assertEqual(errors, [])

    def test_table_derived_annual_over_12_still_needs_its_artifacts(self):
        def mutate(data):
            self.table_annual(data, artifacts=False)
        errors = self.check(mutate)
        self.assertTrue(any("table_derived needs derivation.rate_artifact_ref" in e for e in errors), errors)

    def test_table_derived_screen_cannot_be_labelled_공시_예시(self):
        def mutate(data):
            p = prem(data)
            p.update(price_basis="table_derived", derivation_kind="rate_table_reproduction")
            p["derivation"].update(
                kind="rate_table_reproduction", count=None,
                rate_artifact_ref="raw:sha256:" + "a" * 64,
                reproduction_record_ref="raw:sha256:" + "b" * 64,
            )
            price_line(data).update(
                derivation_kind="rate_table_reproduction",
                chip="요율표 재현 · 공시 예시 · 40세 남 · 기준일 06-29",
            )
        errors = self.check(mutate)
        self.assertTrue(any("must not be displayed as 공시 예시" in e for e in errors), errors)

    def test_free_text_cannot_replace_the_structure(self):
        def mutate(data):
            prem(data)["derivation"] = "원문이 직접 공시"
        errors = self.check(mutate)
        self.assertTrue(any("structured derivation object" in e for e in errors), errors)

    def test_input_amount_must_be_a_whole_token_in_its_cited_passage(self):
        def mutate(data):
            prem(data)["derivation"]["inputs"][0]["evidence_ref"] = "c_sum_price_male"
        errors = self.check(mutate)
        self.assertTrue(any("input 153,870 is not a whole token" in e for e in errors), errors)

    def test_result_must_equal_the_stored_amount(self):
        def mutate(data):
            prem(data)["amount_krw"] += 1
        errors = self.check(mutate)
        self.assertTrue(any("derivation.result_krw 51290 != amount_krw 51291" in e for e in errors), errors)

    def test_table_derived_needs_a_rate_artifact_and_reproduction_record(self):
        def mutate(data):
            p = prem(data)
            p["price_basis"] = "table_derived"
            p["derivation_kind"] = "rate_table_reproduction"
            p["derivation"]["kind"] = "rate_table_reproduction"
            p["derivation"]["count"] = None
        errors = self.check(mutate)
        self.assertTrue(any("rate_artifact_ref" in e for e in errors), errors)

    def annual(self, data, comparison_eligible):
        p = prem(data)
        p.update(
            derivation_kind="annual_over_12", pay_cycle="annual",
            comparison_eligible=comparison_eligible,
            evidence_refs=["c_sum_price_bundle_3m", "c_sum_surrender_1y"],
        )
        p["derivation"].update(
            kind="annual_over_12", result_krw=51290, count=12,
            inputs=[{"amount_krw": 615480, "evidence_ref": "c_sum_surrender_1y"}],
        )
        for screen in data["screens"].values():
            for line in _walk(screen):
                if any("p_sum_m_bundle" in r for r in (line.get("refs") or [])):
                    line["derivation_kind"] = "annual_over_12"
        return p

    def test_annual_over_12_must_not_be_comparison_eligible(self):
        errors = self.check(lambda data: self.annual(data, True))
        self.assertTrue(any("annual_over_12 must set comparison_eligible=false" in e for e in errors), errors)

    def test_annual_over_12_needs_its_monthly_average_label(self):
        errors = self.check(lambda data: self.annual(data, False))
        self.assertTrue(any("must show `월평균(연납÷12)`" in e for e in errors), errors)

    def test_annual_over_12_with_the_label_passes(self):
        def mutate(data):
            self.annual(data, False)
            for screen in data["screens"].values():
                for line in _walk(screen):
                    if not any("p_sum_m_bundle" in r for r in (line.get("refs") or [])):
                        continue
                    if "chip" in line:
                        line["chip"] = "월평균(연납÷12) · 40세 남 · 기준일 06-29"
                    if "label" in line:
                        line["label"] = "월평균(연납÷12)"
                    if "pay_cycle" in line:
                        line["pay_cycle"] = "annual"
        data = copy.deepcopy(self.base)
        mutate(data)
        errors, _ = vc.check(data)
        self.assertEqual(errors, [])

    def test_annual_over_12_displayed_as_a_monthly_cycle_is_rejected(self):
        """The screen must not keep pay_cycle=monthly while showing a 월평균(연납÷12) line."""
        def mutate(data):
            self.annual(data, False)
            for screen in data["screens"].values():
                for line in _walk(screen):
                    if not any("p_sum_m_bundle" in r for r in (line.get("refs") or [])):
                        continue
                    if "chip" in line:
                        line["chip"] = "월평균(연납÷12) · 40세 남 · 기준일 06-29"
                    if "label" in line:
                        line["label"] = "월평균(연납÷12)"
                    if "pay_cycle" in line:
                        line["pay_cycle"] = "monthly"
        errors = self.check(mutate)
        self.assertTrue(any("pay_cycle" in e for e in errors), errors)

    def test_derived_screen_cannot_claim_a_direct_disclosure(self):
        def mutate(data):
            price_line(data)["chip"] = "원문이 직접 공시 · 40세 남 · 기준일 06-29"
        errors = self.check(mutate)
        self.assertTrue(any("must not be displayed as a direct disclosure" in e for e in errors), errors)

    def test_selftest_contains_the_derived_mutations(self):
        names = set(vc.mutations())
        for name in (
            "derived amount changed without recomputing",
            "derived input points at a passage without its amount",
            "derived count is exact but not stated in the source",
            "observed amount claims table_derived",
            "table_derived annual_over_12 loses its artifacts",
            "table_derived screen chip claims 공시 예시",
            "annual_over_12 keeps a direct-disclosure label",
            "annual_over_12 is saved as comparison eligible",
        ):
            self.assertIn(name, names)


class CanonicalDefinition(unittest.TestCase):
    def test_vocabulary_axis_has_the_four_codes_and_labels(self):
        vocab = json.loads((ROOT / "packages/schemas/vocabulary.json").read_text(encoding="utf-8"))
        axis = next(a for a in vocab["axes"] if a["id"] == "derivation_kind")
        self.assertEqual(
            [(v["code"], v["screen_ko"]) for v in axis["values"]],
            [
                ("none", None),
                ("rate_table_reproduction", "요율표 재현"),
                ("period_total_over_count", "공시 예시에서 계산"),
                ("annual_over_12", "월평균(연납÷12)"),
            ],
        )
        doc = (ROOT / "docs/blueprint/VOCABULARY.md").read_text(encoding="utf-8")
        self.assertIn("## `derivation_kind`", doc)
        self.assertIn("월평균(연납÷12)", doc)

    def test_generated_clients_carry_the_axis(self):
        for path in (
            "packages/schemas/src/generated/vocabulary.rs",
            "packages/schemas/codegen/generated/ts/vocabulary.ts",
            "packages/schemas/codegen/generated/dart/lib/src/vocabulary.dart",
        ):
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding="utf-8")
                self.assertIn("erivation", text)
        self.assertEqual(gen.stale(gen.expected_outputs()), [])

    def test_production_schema_has_the_structured_fields(self):
        schema = json.loads((ROOT / "packages/schemas/json/premium_observation.schema.json").read_text(encoding="utf-8"))
        self.assertIn("derivation_kind", schema["properties"])
        self.assertIn("derivation", schema["properties"])
        derivation = schema["$defs"]["PremiumDerivation"]
        self.assertEqual(set(derivation["required"]), {"kind", "result_krw", "inputs"})
        self.assertEqual(set(derivation["properties"]), {
            "kind", "result_krw", "inputs", "count", "rounding",
            "rate_artifact_ref", "reproduction_record_ref",
        })

    def test_db_domain_and_constraints_match_the_schema(self):
        migration = (ROOT / "infra/db/public/04_premium_derivation.sql").read_text(encoding="utf-8")
        vocab = json.loads((ROOT / "packages/schemas/vocabulary.json").read_text(encoding="utf-8"))
        codes = next(a for a in vocab["axes"] if a["id"] == "derivation_kind")["values"]
        for value in codes:
            self.assertIn(f"'{value['code']}'", migration)
        for name in (
            "chk_premium_derivation_kind", "chk_premium_derivation",
            "chk_premium_table_derived_requires_derivation",
            "chk_premium_annual_not_monthly_comparable", "chk_premium_annual_requires_annual_cycle",
            "chk_premium_rate_table_artifacts",
        ):
            self.assertIn(name, migration)
        # 월납/미상 주기를 연납÷12로 저장하지 못하게 한다. payment_cycle은 NULL일 수 있으므로
        # `= 'annual'`(NULL에서 통과)이 아니라 IS NOT DISTINCT FROM이어야 한다.
        self.assertIn("payment_cycle IS NOT DISTINCT FROM 'annual'", migration)
        # 산출물 근거는 JSON null·빈 문자열로 우회할 수 없어야 한다(`?`는 둘 다 통과시킨다).
        self.assertIn("coalesce(jsonb_typeof(derivation -> 'rate_artifact_ref'), '')", migration)
        self.assertIn("coalesce(btrim(derivation ->> 'rate_artifact_ref'), '') <> ''", migration)
        # 기존의 구조 없는 파생 행은 업그레이드가 명확히 거부한다.
        self.assertIn("have no structured derivation_kind/derivation", migration)
        apply_sh = (ROOT / "infra/db/public/apply.sh").read_text(encoding="utf-8")
        self.assertIn("04_premium_derivation.sql", apply_sh)

    def test_docs_describe_the_derived_bundle_honestly(self):
        gap = (ROOT / "docs/blueprint/validation/GAP_REPORT.md").read_text(encoding="utf-8")
        self.assertIn("period_total_over_count", gap)
        self.assertIn("3개월 납입보험료 153,870", gap)
        self.assertNotIn('원문이 직접 공시한 "주계약 + 특약" 묶음 금액', gap)
        binding = (ROOT / "docs/blueprint/validation/SCREEN_BINDING.md").read_text(encoding="utf-8")
        self.assertIn("3개월 합계 153,870원 ÷ 3", binding)
        self.assertIn("공시 예시에서 계산", binding)

    def test_blueprint_records_the_narrow_exception(self):
        text = (ROOT / "docs/BLUEPRINT.md").read_text(encoding="utf-8")
        self.assertIn("derivation_kind", text)
        self.assertIn("audit9-premium-derived-prices", text)
        self.assertIn("annual_over_12", text)

    def test_decision_pins_the_canonical_names(self):
        text = (ROOT / "docs/decisions/audit9-premium-derived-prices.md").read_text(encoding="utf-8")
        for name in (
            "observation_id", "amount_krw", "pay_cycle", "evidence_refs",
            "raw_amount", "payment_cycle", "result_krw", "rate_artifact_ref",
            "reproduction_record_ref",
        ):
            self.assertIn(name, text)

    def test_decision_records_the_unverified_reproduction_residual(self):
        """The decision must not claim the rate-table reproduction is verified yet."""
        text = (ROOT / "docs/decisions/audit9-premium-derived-prices.md").read_text(encoding="utf-8")
        self.assertIn("chk_premium_table_derived_requires_derivation", text)
        self.assertIn("구조적으로", text)
        self.assertIn("T-KN-09", text)


if __name__ == "__main__":
    unittest.main()
