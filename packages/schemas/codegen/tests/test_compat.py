"""Compatibility check: diff rules, version rule, and the real check_compat.sh against a throwaway git repo.

  python3 -I -m unittest discover -s packages/schemas/codegen/tests
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
REPO_LOCK = HERE.parents[3] / "Cargo.lock"

import compat  # noqa: E402
import schema_model as sm  # noqa: E402
import validate  # noqa: E402
from test_schemas import copy_schemas, edit  # noqa: E402
from validate import Validator  # noqa: E402


def models(mutate_json=None, mutate_vocab=None):
    """(prev, new) models where `new` is the current schemas after the mutation."""
    prev = compat.model_of(sm.SCHEMAS_DIR)
    with tempfile.TemporaryDirectory() as t:
        d = copy_schemas(Path(t))
        if mutate_vocab:
            edit(d / "vocabulary.json", mutate_vocab)
            (d / "json" / sm.VOCAB_FILE).write_text(
                json.dumps(sm.vocabulary_schema(sm.load_vocab(d / "vocabulary.json")), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
        if mutate_json:
            mutate_json(d / "json")
        return prev, compat.model_of(d)


def mutated_copy(root, mutate_vocab):
    """A copy of the current schemas under `root` with the vocabulary mutated and its schema regenerated."""
    d = copy_schemas(Path(root))
    edit(d / "vocabulary.json", mutate_vocab)
    (d / "json" / sm.VOCAB_FILE).write_text(
        json.dumps(sm.vocabulary_schema(sm.load_vocab(d / "vocabulary.json")), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return d


def z_new_axis(axis_id):
    """A vocabulary record for a brand-new axis with one value `only`."""
    return {"id": axis_id, "name_ko": "x", "applies_to": "x", "layer": "x", "concept_ko": "x",
            "values": [{"code": "only", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []}]}


def insert_first(axis_id, code):
    """Vocabulary mutator: a new value at the FRONT of an axis (the position minimal_value used to pick blindly)."""
    def go(v):
        axis = next(a for a in v["axes"] if a["id"] == axis_id)
        axis["values"].insert(0, {"code": code, "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []})
    return go


def append_value(axis_id, code):
    """Vocabulary mutator: a new value at the END of an axis."""
    def go(v):
        axis = next(a for a in v["axes"] if a["id"] == axis_id)
        axis["values"].append({"code": code, "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []})
    return go


def remove_value(axis_id, code):
    def go(v):
        axis = next(a for a in v["axes"] if a["id"] == axis_id)
        axis["values"] = [x for x in axis["values"] if x["code"] != code]
    return go


def prop(file, type_name=None):
    """Return a mutator editing properties of `type_name` (a $defs entry, or the root when None)."""
    def wrap(fn):
        def run(jd):
            def go(doc):
                target = doc if type_name is None else doc["$defs"][type_name]
                fn(target)
            edit(jd / file, go)
        return run
    return wrap


class Diff(unittest.TestCase):
    def test_identical_schemas_have_no_changes(self):
        self.assertEqual(compat.diff(*models()), ([], []))

    def test_conditional_constraint_changes_are_breaking(self):
        mutate = prop("plan_view.schema.json", "PriceLine")(lambda t: t["then"]["required"].remove("as_of"))
        self.assertEqual(compat.diff(*models(mutate)), (["conditional constraints changed: PriceLine"], []))

    def test_krw_bound_changes_are_breaking_for_scalars_and_range_items(self):
        def remove_bound(jd):
            edit(jd / "common.schema.json", lambda doc: doc["$defs"]["Krw"].pop("maximum"))

        breaking, compatible = compat.diff(*models(remove_bound))
        for field in ("Amount.krw", "Budget.value_krw", "PriceLine.krw"):
            self.assertTrue(any(change.startswith(f"field type changed: {field}:") for change in breaking))
        self.assertEqual(compatible, [])

    def test_field_deletion_is_breaking(self):
        def drop(t):
            del t["properties"]["created_by_run"]
            t["required"].remove("created_by_run")
        breaking, compatible = compat.diff(*models(prop("assertion.schema.json")(drop)))
        self.assertEqual(breaking, ["field removed: Assertion.created_by_run"])
        self.assertEqual(compatible, [])

    def test_deleting_an_optional_field_is_breaking_too(self):
        breaking, _ = compat.diff(*models(prop("assertion.schema.json")(lambda t: t["properties"].pop("supersedes"))))
        self.assertEqual(breaking, ["field removed: Assertion.supersedes"])

    def test_nested_definition_field_deletion_is_breaking(self):
        breaking, _ = compat.diff(*models(prop("plan_view.schema.json", "Budget")(lambda t: (t["properties"].pop("step_krw"), t["required"].remove("step_krw")))))
        self.assertEqual(breaking, ["field removed: Budget.step_krw"])

    def test_optional_field_addition_is_compatible(self):
        breaking, compatible = compat.diff(*models(prop("assertion.schema.json")(lambda t: t["properties"].update(note={"type": "string"}))))
        self.assertEqual(breaking, [])
        self.assertEqual(compatible, ["optional field added: Assertion.note"])

    def test_required_field_addition_is_breaking(self):
        def add(t):
            t["properties"]["note"] = {"type": "string"}
            t["required"].append("note")
        breaking, _ = compat.diff(*models(prop("assertion.schema.json")(add)))
        self.assertEqual(breaking, ["required field added: Assertion.note"])

    def test_making_a_field_required_or_optional_is_breaking(self):
        breaking, _ = compat.diff(*models(prop("assertion.schema.json")(lambda t: t["required"].append("supersedes"))))
        self.assertEqual(breaking, ["field became required: Assertion.supersedes"])
        breaking, _ = compat.diff(*models(prop("assertion.schema.json")(lambda t: t["required"].remove("scope"))))
        self.assertEqual(breaking, ["field no longer required: Assertion.scope"])

    def test_type_pattern_and_nullability_changes_are_breaking(self):
        breaking, _ = compat.diff(*models(prop("coverage_detail.schema.json")(lambda t: t["properties"]["title"].update(type="integer"))))
        self.assertTrue(breaking[0].startswith("field type changed: CoverageDetail.title"))
        breaking, _ = compat.diff(*models(prop("error_response.schema.json")(lambda t: t["properties"]["code"].update(pattern="^ONJ-.*$"))))
        self.assertTrue(breaking[0].startswith("field type changed: ErrorResponse.code"))
        breaking, _ = compat.diff(*models(prop("evaluation_result.schema.json")(lambda t: t["properties"]["release_id"].update(type="string"))))
        self.assertTrue(breaking[0].startswith("field type changed: EvaluationResult.release_id"))

    def test_type_removal_and_addition(self):
        def remove(jd):
            def go(doc):
                del doc["$defs"]["PriceCaption"]
                del doc["properties"]["price_caption"]
                doc["required"].remove("price_caption")
            edit(jd / "plan_view.schema.json", go)
        breaking, _ = compat.diff(*models(remove))
        self.assertIn("type removed: PriceCaption", breaking)
        self.assertIn("field removed: PlanView.price_caption", breaking)

        def add(jd):
            edit(jd / "plan_view.schema.json", lambda doc: doc["$defs"].__setitem__(
                "Banner", {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}))
        breaking, compatible = compat.diff(*models(add))
        self.assertEqual((breaking, compatible), ([], ["type added: Banner"]))

    def test_enum_value_removal_is_breaking(self):
        def drop(v):
            axis = next(a for a in v["axes"] if a["id"] == "plan_action")
            axis["values"] = [x for x in axis["values"] if x["code"] != "modify"]
        breaking, compatible = compat.diff(*models(mutate_vocab=drop))
        self.assertEqual(breaking, ["enum value removed: plan_action.modify"])
        self.assertEqual(compatible, [])

    def test_enum_value_addition_to_a_referenced_axis_is_breaking(self):
        """The previous client decodes this axis, and its generated enum rejects unknown values."""
        def add(v):
            axis = next(a for a in v["axes"] if a["id"] == "plan_action")
            axis["values"].append({"code": "swap", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []})
        breaking, compatible = compat.diff(*models(mutate_vocab=add))
        self.assertEqual(breaking, ["enum value added to a referenced axis: plan_action.swap"])
        self.assertEqual(compatible, [])

    def test_the_previous_model_includes_openapi_only_axes(self):
        """API types are generated into the same clients, so their axes count as decoded."""
        referenced = compat.referenced_axes(compat.model_of(sm.SCHEMAS_DIR))
        # Neither axis appears in packages/schemas/json; both are fields of SourceSummary.
        self.assertIn("host_access", referenced)
        self.assertIn("source_change", referenced)

    def test_a_directory_without_openapi_falls_back_to_the_json_types(self):
        """Older tags predate openapi/; the check must still read them, without the API axes."""
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            shutil.copytree(sm.JSON_DIR, d / "json")
            shutil.copy(sm.VOCAB_PATH, d / "vocabulary.json")
            shutil.copy(sm.SCHEMAS_DIR / "Cargo.toml", d / "Cargo.toml")
            self.assertNotIn("host_access", compat.referenced_axes(compat.model_of(d)))

    def test_enum_value_addition_to_an_openapi_only_axis_is_breaking(self):
        """`host_access` is read by SourceSummary in console.v1.yaml, not by a JSON contract type.

        The tagged ts-api/dart-api clients parse that required field, so a new value breaks them
        even though no `json/*.schema.json` field decodes the axis."""
        self.assertIn("host_access", compat.referenced_axes(compat.model_of(sm.SCHEMAS_DIR)))

        def add(v):
            axis = next(a for a in v["axes"] if a["id"] == "host_access")
            axis["values"].append({"code": "zz_openapi", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []})
        breaking, compatible = compat.diff(*models(mutate_vocab=add))
        self.assertEqual(breaking, ["enum value added to a referenced axis: host_access.zz_openapi"])
        self.assertEqual(compatible, [])

    def test_enum_value_addition_to_an_unreferenced_axis_is_compatible(self):
        """No JSON or OpenAPI field of the previous model decodes this axis."""
        self.assertNotIn("archive_reproduction", compat.referenced_axes(compat.model_of(sm.SCHEMAS_DIR)))

        def add(v):
            axis = next(a for a in v["axes"] if a["id"] == "archive_reproduction")
            axis["values"].append({"code": "zz_new", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []})
        breaking, compatible = compat.diff(*models(mutate_vocab=add))
        self.assertEqual(breaking, [])
        self.assertEqual(compatible, ["enum value added: archive_reproduction.zz_new"])

    def test_values_on_a_new_axis_are_compatible(self):
        """A new axis has no field in the previous client, so its values cannot be decoded there."""
        def add_axis(v):
            v["axes"].append({"id": "zz_axis", "name_ko": "x", "applies_to": "x", "layer": "x", "concept_ko": "x",
                              "values": [{"code": "only", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []}]})
        breaking, compatible = compat.diff(*models(mutate_vocab=add_axis))
        self.assertEqual(breaking, [])
        self.assertEqual(compatible, ["vocabulary axis added: zz_axis"])

    def test_enum_axis_removal_is_breaking(self):
        # An axis no schema references: removing a referenced one would also leave dangling
        # $refs, which the OpenAPI/JSON lint reports as an invalid schema rather than a diff.
        def drop(v):
            v["axes"] = [a for a in v["axes"] if a["id"] != "archive_reproduction"]
        breaking, _ = compat.diff(*models(mutate_vocab=drop))
        self.assertEqual(breaking, ["vocabulary axis removed: archive_reproduction"])


class Versions(unittest.TestCase):
    def test_invalid_wire_version_does_not_fall_back_to_the_crate_version(self):
        with tempfile.TemporaryDirectory() as t:
            manifest = Path(t) / "Cargo.toml"
            manifest.write_text(
                '[package]\nversion = "0.1.0"\n\n[package.metadata.onjeon]\ncontracts-version = "invalid"\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(sm.SchemaError, "no valid contract version"):
                sm.contracts_version(manifest)

    def test_contract_effect_enum_promotion_requires_a_minor_bump(self):
        axes = {
            "kind": "contract_effect_kind",
            "effect": "contract_effect",
            "conditional_effect": "contract_effect",
        }

        def restore_string_fields(result):
            for field, axis in axes.items():
                result["properties"][field] = {
                    "type": "string",
                    "pattern": "^[a-z][a-z0-9_]*$",
                    "x-onjeon-pending-axis": axis,
                }

        def remove_new_axes(vocab):
            vocab["axes"] = [axis for axis in vocab["axes"] if axis["id"] not in axes.values()]

        old_rule_pattern = "^(none|void_refund_premium|terminated_pay_reserve)$"

        def restore_contract_effect(jd):
            prop("evaluation_result.schema.json", "ContractEffectResult")(restore_string_fields)(jd)
            prop("rule.schema.json")(lambda rule: rule["properties"].update(
                contract_effect={"type": "string", "pattern": old_rule_pattern}))(jd)

        current, legacy = models(
            restore_contract_effect,
            mutate_vocab=remove_new_axes,
        )
        breaking, _ = compat.diff(legacy, current)
        self.assertCountEqual(
            breaking,
            [
                f"field type changed: ContractEffectResult.{field}: string pattern=^[a-z][a-z0-9_]*$ -> enum {axis}"
                for field, axis in axes.items()
            ] + [f"field type changed: Rule.contract_effect: string pattern={old_rule_pattern} -> enum contract_effect"],
        )
        version = sm.contracts_version(sm.SCHEMAS_DIR / "Cargo.toml")
        self.assertIsNone(compat.required_bump_ok("0.1.0", version, breaking=True, changed=True))

    def test_version_rule(self):
        ok = compat.required_bump_ok
        self.assertIsNone(ok("0.1.0", "0.1.0", False, False))
        self.assertIn("still", ok("0.1.0", "0.1.0", False, True))
        self.assertIsNone(ok("0.1.0", "0.1.1", False, True))
        self.assertIsNone(ok("0.1.0", "0.2.0", True, True))
        self.assertIn("breaking", ok("0.1.0", "0.1.5", True, True))
        self.assertIn("breaking", ok("1.2.0", "1.3.0", True, True))
        self.assertIsNone(ok("1.2.0", "2.0.0", True, True))
        self.assertIn("backwards", ok("1.2.0", "1.1.0", False, False))

    def test_an_enum_addition_to_a_referenced_axis_needs_the_0x_minor_bump(self):
        """The breaking classification for a referenced-axis value addition uses the 0.x rule."""
        self.assertIn("breaking", compat.required_bump_ok("0.1.0", "0.1.1", True, True))
        self.assertIsNone(compat.required_bump_ok("0.1.0", "0.2.0", True, True))


class Probe(unittest.TestCase):
    def test_each_probe_directory_gets_its_own_crate_name(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t) / "a", Path(t) / "b"
            compat.write_probe(a, sm.SCHEMAS_DIR, sm.SCHEMAS_DIR)
            compat.write_probe(b, sm.SCHEMAS_DIR, sm.SCHEMAS_DIR, lock=REPO_LOCK)
            names = {d: compat.probe_crate_name(d) for d in (a, b)}
            self.assertNotEqual(names[a], names[b])
            for d, name in names.items():
                self.assertRegex(name, r"^compat_probe_[0-9a-f]{12}$")
                self.assertIn(f'name = "{name}"', (d / "Cargo.toml").read_text(encoding="utf-8"))
            self.assertFalse((a / "Cargo.lock").exists())
            self.assertEqual(compat.probe_crate_name(a), names[a])  # stable for the same directory

    def test_probe_lockfile_matches_its_manifest_and_preserves_the_workspace_pins(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t)
            compat.write_probe(out, sm.SCHEMAS_DIR, sm.SCHEMAS_DIR, lock=REPO_LOCK)
            manifest = tomllib.loads((out / "Cargo.toml").read_text(encoding="utf-8"))
            probe = tomllib.loads((out / "Cargo.lock").read_text(encoding="utf-8"))
            workspace = tomllib.loads(REPO_LOCK.read_text(encoding="utf-8"))
            packages = {p["name"]: p for p in probe["package"]}
            root = packages.pop(manifest["package"]["name"])
            self.assertEqual(root["version"], manifest["package"]["version"])
            self.assertCountEqual(root["dependencies"], manifest["dependencies"])
            self.assertIn("serde_derive", packages)
            self.assertNotIn("onjeon-rules-engine", packages)
            for package in packages.values():
                self.assertIn("checksum", package)
                self.assertIn(package, workspace["package"])

    def test_probe_fills_every_root_document_and_only_known_previous_types(self):
        with tempfile.TemporaryDirectory() as t:
            names = compat.write_probe(Path(t), sm.SCHEMAS_DIR, sm.SCHEMAS_DIR)
            roots = {s.name for s in sm.build_model().structs.values() if s.root}
            self.assertEqual(set(names), roots)
            doc = json.loads((Path(t) / "docs" / "EvaluationResult.json").read_text(encoding="utf-8"))
            self.assertIn("contract_effect", doc)  # optional fields are filled so the old client reads them too
            validator = validate.Validator()
            for name in ("RawAsset", "SourceObservation", "DocumentSegment", "ClauseOccurrence", "TermsEdition", "Rule"):
                doc = json.loads((Path(t) / "docs" / f"{name}.json").read_text(encoding="utf-8"))
                self.assertEqual(validator.validate(doc, name), [], name)
            for path in (sm.SCHEMAS_DIR / "src" / "generated").glob("*.rs"):
                self.assertEqual((Path(t) / "src" / "generated" / path.name).read_bytes(), path.read_bytes())

    def test_plan_probe_always_lifts_only_fields_allowed_in_the_sampled_state(self):
        def choose_missing_first(vocab):
            axis = next(axis for axis in vocab["axes"] if axis["id"] == "display_status")
            axis["values"].sort(key=lambda value: value["code"] != "data_missing")

        with tempfile.TemporaryDirectory() as t:
            baseline = compat.model_of(sm.SCHEMAS_DIR)
            reordered = compat.model_of(mutated_copy(Path(t) / "reordered", choose_missing_first))
            for model, expected in ((baseline, "confirmed"), (reordered, "data_missing")):
                plan = compat.minimal_value(model, sm.Type("ref", name="PlanView"), prev=baseline)
                with self.subTest(state=expected):
                    self.assertEqual(plan["groups"][0]["price_line"]["display_status"], expected)
                    self.assertEqual(Validator().validate(plan, "PlanView"), [])

    def test_enum_sample_prefers_a_shared_code_but_does_not_prove_compatibility(self):
        """The shared code only keeps direct probe callers from feeding an old client a value it
        rejects; `diff` still reports the addition on a referenced axis as breaking."""
        with tempfile.TemporaryDirectory() as t:
            new_dir = mutated_copy(Path(t) / "new", insert_first("criticality", "zz_new_first"))
            prev, new = compat.model_of(sm.SCHEMAS_DIR), compat.model_of(new_dir)
            self.assertEqual(compat.diff(prev, new), (
                ["enum value added to a referenced axis: criticality.zz_new_first"], []))
            self.assertEqual([v["code"] for v in new.axes["criticality"].values][0], "zz_new_first")
            self.assertEqual(compat.enum_sample(new, prev, "criticality"), "c0")
            out = Path(t) / "probe"
            compat.write_probe(out, sm.SCHEMAS_DIR, new_dir)
            doc = json.loads((out / "docs" / "Assertion.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["criticality"], "c0")
            self.assertNotIn("zz_new_first", (out / "docs" / "Assertion.json").read_text(encoding="utf-8"))
            # the previous client's types do not know the new value at all
            self.assertNotIn("ZzNewFirst", (out / "src" / "generated" / "vocabulary.rs").read_text(encoding="utf-8"))

    def test_probe_document_carries_a_new_value_in_a_new_optional_field(self):
        """A compatible enum addition is exercised by the probe, not just classified.

        The new axis is used only by a new optional field, so the previous clients ignore it; the
        probe document still contains the new value (proving the all-clients run is not vacuous)."""
        with tempfile.TemporaryDirectory() as t:
            new_dir = mutated_copy(Path(t) / "new", lambda v: v["axes"].append(z_new_axis("zz_axis")))
            edit(new_dir / "json" / "assertion.schema.json",
                 lambda d: d["properties"].update(zz_axis_value={"$ref": "vocabulary.schema.json#/$defs/zz_axis"}))
            out = Path(t) / "probe"
            compat.write_probe(out, sm.SCHEMAS_DIR, new_dir)
            doc = json.loads((out / "docs" / "Assertion.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["zz_axis_value"], "only")
            self.assertNotIn("zz_axis", compat.referenced_axes(compat.model_of(sm.SCHEMAS_DIR)))

    def test_a_previous_client_rejects_a_document_with_the_new_enum_value(self):
        """The compatibility claim is about generated clients, so prove the old client throws.

        `enum_sample` normally avoids the new value. This test writes it into the probe document
        directly; with it present the previous Rust client must fail rather than fall back."""
        with tempfile.TemporaryDirectory() as t:
            new_dir = mutated_copy(Path(t) / "new", insert_first("criticality", "zz_new_first"))
            out = Path(t) / "probe"
            compat.write_probe(out, sm.SCHEMAS_DIR, new_dir, lock=REPO_LOCK)
            path = out / "docs" / "Assertion.json"
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["criticality"] = "zz_new_first"
            path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
            p = subprocess.run(["cargo", "run", "--quiet", "--locked"], cwd=out, capture_output=True,
                               text=True, env={**os.environ, "CARGO_NET_OFFLINE": "true"})
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("FAIL Assertion:", p.stdout + p.stderr)
            self.assertIn("unknown variant `zz_new_first`", p.stdout + p.stderr)

    def test_enum_sample_fallbacks(self):
        model = compat.model_of(sm.SCHEMAS_DIR)
        first = model.axes["criticality"].values[0]["code"]
        self.assertEqual(compat.enum_sample(model, None, "criticality"), first)  # no previous model
        with tempfile.TemporaryDirectory() as t:
            # an axis the previous version did not have: first new code
            def add_axis(v):
                v["axes"].append({"id": "zz_axis", "name_ko": "x", "applies_to": "x", "layer": "x", "concept_ko": "x",
                                  "values": [{"code": "only", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []}]})
            new = compat.model_of(mutated_copy(Path(t) / "a", add_axis))
            self.assertEqual(compat.enum_sample(new, model, "zz_axis"), "only")
            # every previous value removed (breaking, reported by diff): still a well-formed value
            def replace_all(v):
                axis = next(a for a in v["axes"] if a["id"] == "criticality")
                axis["values"] = [{"code": "zz_only", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []}]
            new = compat.model_of(mutated_copy(Path(t) / "b", replace_all))
            self.assertEqual(compat.enum_sample(new, model, "criticality"), "zz_only")
            self.assertTrue(any(b.startswith("enum value removed: criticality.") for b in compat.diff(model, new)[0]))


class CheckCompatScript(unittest.TestCase):
    """Runs the shipped script in a throwaway repo with a real tag, so tag lookup and `git archive` are exercised."""

    @classmethod
    def setUpClass(cls):
        cls.target = tempfile.mkdtemp()
        cls.env = {
            **os.environ,
            "CARGO_TARGET_DIR": os.environ.get("CARGO_TARGET_DIR", str(sm.SCHEMAS_DIR.parent.parent / "target" / "compat-probe")),
            "ONJ_COMPAT_ALL_CLIENTS": "0",
            "ONJ_REQUIRE_BASELINE": "0",
        }

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.target, ignore_errors=True)

    @staticmethod
    def git(root, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(root), *args],
            text=True,
        ).strip()

    def repo(self, tagged=True, lockfile=True, generated=True, client_change=None, version="0.1.0"):
        root = Path(tempfile.mkdtemp(dir=self.target))
        dst = root / "packages" / "schemas"
        (dst).mkdir(parents=True)
        shutil.copytree(sm.JSON_DIR, dst / "json")
        shutil.copytree(sm.SCHEMAS_DIR / "openapi", dst / "openapi")
        shutil.copytree(sm.SCHEMAS_DIR / "codegen", dst / "codegen", ignore=shutil.ignore_patterns("tests", "generated", "evidence", "__pycache__"))
        shutil.copy(sm.VOCAB_PATH, dst / "vocabulary.json")
        shutil.copy(sm.SCHEMAS_DIR / "Cargo.toml", dst / "Cargo.toml")
        self.bump(dst, version)
        if generated:
            shutil.copytree(sm.SCHEMAS_DIR / "src" / "generated", dst / "src" / "generated")
            shutil.copyfile(sm.SCHEMAS_DIR / "errors.json", dst / "errors.json")
            for name in ("checks.rs", "evidence_ref.rs", "errors.rs"):
                shutil.copyfile(sm.SCHEMAS_DIR / "src" / name, dst / "src" / name)
            for lang in ("ts", "dart"):
                path = Path("codegen/generated") / lang
                shutil.copytree(sm.SCHEMAS_DIR / path, dst / path)
        if client_change:
            path, before, after = client_change
            client = dst / path
            source = client.read_text(encoding="utf-8")
            self.assertIn(before, source)
            client.write_text(source.replace(before, after, 1), encoding="utf-8")
        if lockfile:
            shutil.copy(REPO_LOCK, root / "Cargo.lock")  # the script pins the probe with the repository lockfile
            lock = root / "Cargo.lock"
            lines = lock.read_text(encoding="utf-8").splitlines(True)
            for i, line in enumerate(lines):
                if line.strip() == 'name = "onjeon-contracts"' and lines[i + 1].strip() == 'version = "0.2.0"':
                    lines[i + 1] = lines[i + 1].replace("0.2.0", "0.1.0")
            lock.write_text("".join(lines), encoding="utf-8")
        self.git(root, "init", "-q")
        self.git(root, "add", "-A")
        self.git(root, "commit", "-q", "-m", "baseline")
        if tagged:
            self.git(root, "tag", f"contracts-{version}")
        if client_change:
            shutil.copyfile(sm.SCHEMAS_DIR / path, client)
        return root, dst

    def run_check(self, root, dst, *args, **env):
        p = subprocess.run(["bash", str(dst / "codegen" / "check_compat.sh"), *args],
                           capture_output=True, text=True, env={**self.env, **env}, cwd=root)
        return p.returncode, p.stdout + p.stderr

    @staticmethod
    def bump(dst, version):
        p = dst / "Cargo.toml"
        previous = sm.contracts_version(p)
        manifest = p.read_text(encoding="utf-8")
        p.write_text(manifest.replace(f'version = "{previous}"', f'version = "{version}"', 1), encoding="utf-8")

    def test_unchanged_schemas_pass_against_the_tag_including_the_compile_probe(self):
        root, dst = self.repo()
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("compile probe", out)
        self.assertIn("compatible with contracts-0.1.0", out)

    def test_tagged_rust_client_rejects_a_document_the_current_client_reads(self):
        root, dst = self.repo(client_change=(
            "src/generated/types.rs", "pub created_by_run: String",
            '#[serde(rename = "old_created_by_run")]\n    pub created_by_run: String',
        ))
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("0 breaking, 0 compatible change(s)", out)
        self.assertIn("FAIL Assertion: missing field `old_created_by_run`", out)

    def test_latest_uses_highest_version_in_prior_history(self):
        root, dst = self.repo(tagged=False)
        self.git(root, "tag", "contracts-0.1.9")
        self.git(root, "tag", "-a", "contracts-0.1.10", "-m", "release")
        self.git(root, "commit", "-q", "--allow-empty", "-m", "candidate")
        self.git(root, "tag", "contracts-0.2.0")
        unrelated = self.git(root, "commit-tree", "HEAD^{tree}", "-m", "unrelated")
        self.git(root, "tag", "contracts-9.0.0", unrelated)
        self.bump(dst, "0.1.11")
        rc, out = self.run_check(root, dst, "--latest")
        self.assertEqual(rc, 0, out)
        self.assertIn("compatible with contracts-0.1.10", out)
        self.assertIn("ok   Assertion", out)

    def test_latest_rejects_a_shallow_checkout_instead_of_running_the_selftest(self):
        root, _ = self.repo()
        self.git(root, "commit", "-q", "--allow-empty", "-m", "candidate")
        shallow = root.parent / f"{root.name}-shallow"
        self.git(root, "clone", "-q", "--depth=1", "--no-tags", root.as_uri(), str(shallow))
        rc, out = self.run_check(shallow, shallow / "packages/schemas", "--latest")
        self.assertEqual(rc, 2, out)
        self.assertIn("requires a full checkout with tags", out)
        self.assertNotIn("self-test", out)

    def test_missing_tagged_client_files_are_a_setup_error(self):
        root, dst = self.repo(generated=False)
        shutil.copytree(sm.SCHEMAS_DIR / "src" / "generated", dst / "src" / "generated")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 2, out)
        self.assertIn("missing required schema or generated client files", out)
        self.assertNotIn("compatible with", out)

    def test_all_client_mode_requires_the_language_toolchains(self):
        root, dst = self.repo()
        rc, out = self.run_check(root, dst, "contracts-0.1.0", ONJ_COMPAT_ALL_CLIENTS="1",
                                 TSC=str(root / "missing-tsc"))
        self.assertEqual(rc, 2, out)
        self.assertIn("the full tagged probe requires tsc and dart", out)
        self.assertNotIn("compatible with", out)

    @unittest.skipUnless(os.environ.get("ONJ_COMPAT_ALL_CLIENTS") == "1", "needs tsc and dart")
    def test_all_clients_read_the_current_release_with_a_required_baseline(self):
        version = sm.contracts_version(sm.SCHEMAS_DIR / "Cargo.toml")
        root, dst = self.repo(version=version)
        self.git(root, "commit", "-q", "--allow-empty", "-m", "successor")
        rc, out = self.run_check(root, dst, "--latest", ONJ_REQUIRE_BASELINE="1", ONJ_COMPAT_ALL_CLIENTS="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("0 breaking, 0 compatible change(s)", out)
        self.assertIn("ok   Assertion", out)
        self.assertIn("== TypeScript: type-check documents against the tagged client", out)
        self.assertIn("== Dart: read documents with the tagged client", out)
        self.assertIn(f"compatible with contracts-{version}", out)

    @unittest.skipUnless(os.environ.get("ONJ_COMPAT_ALL_CLIENTS") == "1", "needs tsc and dart")
    def test_all_clients_read_compatible_documents_from_a_tagged_baseline(self):
        root, dst = self.repo()
        self.git(root, "commit", "-q", "--allow-empty", "-m", "candidate")
        edit(dst / "json" / "assertion.schema.json", lambda d: d["properties"].update(note={"type": "string"}))
        # A new axis used only by a new optional field is the compatible case: no tagged client
        # decodes that field or axis, and the probe documents carry the new value there, so this
        # exercises a document that actually contains an unknown vocabulary value.
        self.mutate_vocab(dst, lambda v: v["axes"].append(z_new_axis("zz_axis")))
        edit(dst / "json" / "assertion.schema.json",
             lambda d: d["properties"].update(zz_axis_value={"$ref": "vocabulary.schema.json#/$defs/zz_axis"}))
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "--latest", ONJ_COMPAT_ALL_CLIENTS="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("== TypeScript: type-check documents against the tagged client", out)
        self.assertIn("== Dart: read documents with the tagged client", out)
        self.assertIn("compatible with contracts-0.1.0", out)

    @unittest.skipUnless(os.environ.get("ONJ_COMPAT_ALL_CLIENTS") == "1", "needs tsc and dart")
    def test_all_clients_surface_tagged_typescript_and_dart_rejections(self):
        for path, before, after, expected in (
            ("codegen/generated/ts/types.ts", "created_by_run: string", "created_by_run: number", "error TS2322"),
            ("codegen/generated/dart/lib/src/types.dart", "json['created_by_run']", "json['old_created_by_run']", "FAIL Assertion:"),
        ):
            with self.subTest(path=path):
                root, dst = self.repo(client_change=(path, before, after))
                rc, out = self.run_check(root, dst, "contracts-0.1.0", ONJ_COMPAT_ALL_CLIENTS="1")
                self.assertEqual(rc, 1, out)
                self.assertIn("0 breaking, 0 compatible change(s)", out)
                self.assertIn(expected, out)

    def test_first_release_requires_the_repository_lockfile(self):
        root, dst = self.repo(tagged=False, lockfile=False)
        rc, out = self.run_check(root, dst, "--latest")
        self.assertEqual(rc, 2, out)
        self.assertRegex(out, r"--lock .*Cargo\.lock: no such file")
        self.assertNotIn("self-test ok", out)

    def test_stale_probe_lockfile_is_rejected_by_cargo_in_both_paths(self):
        for tagged, arg in ((True, "contracts-0.1.0"), (False, "--latest")):
            with self.subTest(arg=arg):
                root, dst = self.repo(tagged=tagged)
                lock = root / "Cargo.lock"
                source = lock.read_text(encoding="utf-8")
                # Leave a parseable lock, but drop serde_json's dependency on itoa.
                edge = 'dependencies = [\n "itoa",\n'
                self.assertIn(edge, source)
                lock.write_text(source.replace(edge, 'dependencies = [\n', 1), encoding="utf-8")
                rc, out = self.run_check(root, dst, arg)
                self.assertEqual(rc, 2, out)
                self.assertIn("cannot update the lock file", out)
                self.assertIn("--locked was passed", out)
                self.assertNotIn("INCOMPATIBLE", out)

    def test_a_deleted_field_fails_without_a_major_bump(self):
        root, dst = self.repo()
        sch = dst / "json" / "assertion.schema.json"
        edit(sch, lambda d: (d["properties"].pop("created_by_run"), d["required"].remove("created_by_run")))
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("BREAKING   field removed: Assertion.created_by_run", out)
        self.assertIn("breaking change needs a new minor (0.x", out)

    def test_a_deleted_field_with_a_major_bump_is_accepted_as_declared(self):
        root, dst = self.repo()
        edit(dst / "json" / "assertion.schema.json", lambda d: (d["properties"].pop("created_by_run"), d["required"].remove("created_by_run")))
        self.bump(dst, "0.2.0")
        package = tomllib.loads((dst / "Cargo.toml").read_text(encoding="utf-8"))["package"]
        self.assertEqual(package["version"], "0.2.0")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("version 0.1.0 -> 0.2.0", out)
        self.assertIn("breaking, major bumped", out)

    def test_an_added_optional_field_needs_a_version_bump(self):
        root, dst = self.repo()
        edit(dst / "json" / "error_response.schema.json", lambda d: d["properties"].update(hint={"type": "string"}))
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("schemas changed but the version is still 0.1.0", out)
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("compile probe", out)

    def mutate_vocab(self, dst, fn):
        edit(dst / "vocabulary.json", fn)
        (dst / "json" / sm.VOCAB_FILE).write_text(
            json.dumps(sm.vocabulary_schema(sm.load_vocab(dst / "vocabulary.json")), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")

    def test_a_new_value_on_a_referenced_axis_without_a_major_bump_fails(self):
        """Regression: the structural diff used to call this compatible while the probe silently
        avoided the new value, so neither check exercised the old client's rejection."""
        root, dst = self.repo()
        self.mutate_vocab(dst, append_value("criticality", "zz_new"))
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("BREAKING   enum value added to a referenced axis: criticality.zz_new", out)
        self.assertIn("breaking change needs a new minor (0.x", out)
        self.assertNotIn("compile probe", out)

    def test_a_new_value_on_a_referenced_axis_needs_0_2_0_not_0_1_1(self):
        root, dst = self.repo()
        self.mutate_vocab(dst, append_value("criticality", "zz_new"))
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("breaking change needs a new minor (0.x", out)

    def test_a_new_value_on_a_referenced_axis_with_a_major_bump_skips_the_probe(self):
        root, dst = self.repo()
        self.mutate_vocab(dst, append_value("criticality", "zz_new"))
        self.bump(dst, "0.2.0")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("== structural diff against contracts-0.1.0", out)
        self.assertIn("compatible with contracts-0.1.0 (breaking, major bumped)", out)
        self.assertNotIn("== compile probe", out)

    def test_a_new_value_on_an_openapi_only_axis_fails_without_a_major_bump(self):
        """Regression: `host_access` appears in no json schema, but SourceSummary reads it.

        The tag contains openapi/, so the structural diff must see the API type and report the
        addition as breaking instead of classifying it as a compatible save."""
        root, dst = self.repo()
        self.mutate_vocab(dst, append_value("host_access", "zz_new"))
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("BREAKING   enum value added to a referenced axis: host_access.zz_new", out)
        self.assertIn("breaking change needs a new minor (0.x", out)
        self.assertNotIn("compile probe", out)

    def test_a_new_value_on_an_openapi_only_axis_with_a_major_bump_skips_the_probe(self):
        root, dst = self.repo()
        self.mutate_vocab(dst, append_value("host_access", "zz_new"))
        self.bump(dst, "0.2.0")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("BREAKING   enum value added to a referenced axis: host_access.zz_new", out)
        self.assertIn("compatible with contracts-0.1.0 (breaking, major bumped)", out)
        self.assertNotIn("== compile probe", out)

    def test_a_new_value_on_an_unreferenced_axis_is_compatible_and_runs_the_probe(self):
        root, dst = self.repo()
        self.mutate_vocab(dst, append_value("archive_reproduction", "zz_new"))
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("compatible enum value added: archive_reproduction.zz_new", out)
        self.assertIn("== compile probe", out)
        self.assertNotIn("INCOMPATIBLE", out)

    def test_a_value_on_a_brand_new_axis_is_compatible_and_runs_the_probe(self):
        def add_axis(v):
            v["axes"].append({"id": "zz_axis", "name_ko": "x", "applies_to": "x", "layer": "x", "concept_ko": "x",
                              "values": [{"code": "only", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []}]})
        root, dst = self.repo()
        self.mutate_vocab(dst, add_axis)
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("compatible vocabulary axis added: zz_axis", out)
        self.assertIn("== compile probe", out)

    def test_required_baseline_rejects_removing_a_released_error_class(self):
        root, dst = self.repo()
        self.git(root, "commit", "-q", "--allow-empty", "-m", "candidate")
        self.mutate_vocab(dst, remove_value("error_class", "validation"))
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "--latest", ONJ_REQUIRE_BASELINE="1")
        self.assertEqual(rc, 1, out)
        self.assertIn("structural diff against contracts-0.1.0", out)
        self.assertIn("BREAKING   enum value removed: error_class.validation", out)
        self.assertIn("breaking change needs a new minor (0.x", out)

    def test_a_probe_that_cannot_be_prepared_is_a_setup_error_not_a_verdict(self):
        root, dst = self.repo()
        # an optional field whose pattern no probe sample satisfies: the probe cannot be generated
        edit(dst / "json" / "error_response.schema.json",
             lambda d: d["properties"].update(hint={"type": "string", "pattern": "^zzz[0-9]{5}$"}))
        self.bump(dst, "0.1.1")
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 2, out)
        self.assertIn("could not be prepared or built", out)
        self.assertNotIn("INCOMPATIBLE", out)

    def test_unknown_tag_is_an_error_once_a_contracts_tag_exists(self):
        root, dst = self.repo()
        rc, out = self.run_check(root, dst, "contracts-9.9.9")
        self.assertEqual(rc, 2, out)
        self.assertIn("does not exist", out)

    def test_without_any_tag_the_check_says_so_and_runs_the_self_test(self):
        root, dst = self.repo(tagged=False)
        rc, out = self.run_check(root, dst, "contracts-0.1.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("BASELINE: no contracts-* tag exists", out)
        self.assertIn("self-test ok", out)

    def test_latest_without_a_predecessor_reports_first_release_and_honors_strict_mode(self):
        root, dst = self.repo(tagged=False)
        rc, out = self.run_check(root, dst, "--latest")
        self.assertEqual(rc, 0, out)
        self.assertIn("BASELINE: no previous contracts-* tag in HEAD history", out)
        self.assertIn("self-test ok", out)
        for tag_at_head in (False, True):
            with self.subTest(tag_at_head=tag_at_head):
                if tag_at_head:
                    self.git(root, "tag", "contracts-0.1.0")
                rc, out = self.run_check(root, dst, "--latest", ONJ_REQUIRE_BASELINE="1")
                self.assertEqual(rc, 2, out)
                self.assertIn("ONJ_REQUIRE_BASELINE=1 requires a previous release", out)
                self.assertNotIn("self-test", out)

    def test_missing_argument_is_a_usage_error(self):
        root, dst = self.repo()
        rc, out = self.run_check(root, dst)
        self.assertEqual(rc, 2, out)


if __name__ == "__main__":
    unittest.main()
