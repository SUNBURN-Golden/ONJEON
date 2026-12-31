"""Schema lint, vocabulary-only enums, generated files, fixtures.

  python3 -I -m unittest discover -s packages/schemas/codegen/tests
"""
import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import gen  # noqa: E402
import schema_model as sm  # noqa: E402
import validate  # noqa: E402

FIXTURES = HERE / "fixtures"
PREMIUM_DIMENSION_NAMES = (
    "payment_cycle", "conditions.payment_cycle", "conditions.conditions.payment_cycle",
    "source_as_of", "as_of", "conditions.as_of", "channel",
    "\u001c", "\ufeff", "conditions.\ufeff", "conditions.\u0085channel",
)
PREMIUM_BLANK_DIMENSION_NAMES = (
    "", " ", "\t\n\u2003", "\u0085", "conditions.", "conditions. \t", "conditions.\u0085",
)
REQUIRED_TYPES = [
    "Assertion", "ReleaseManifest", "EvaluationResult", "ScenarioResult", "CoverageDetail", "CompareView",
    "PlanView", "EvidenceView", "NeedResult", "PremiumObservation", "ContractSnapshot", "ErrorResponse",
    "DiscoveryManifest", "ExpectedDocument",
    "CodeSet", "ParameterTable",
    "RawAsset", "SourceObservation", "DocumentSegment", "ClauseOccurrence", "TermsEdition", "Rule",
    "PublicScenarioResult", "PublicNeedResult",
]


def copy_schemas(dst: Path) -> Path:
    """A scratch copy of the pieces the loader and the compatibility check read."""
    shutil.copytree(sm.JSON_DIR, dst / "json")
    shutil.copy(sm.VOCAB_PATH, dst / "vocabulary.json")
    shutil.copy(sm.SCHEMAS_DIR / "Cargo.toml", dst / "Cargo.toml")
    if (sm.SCHEMAS_DIR / "openapi").is_dir():
        shutil.copytree(sm.SCHEMAS_DIR / "openapi", dst / "openapi")
    return dst


def edit(path: Path, fn):
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class Lint(unittest.TestCase):
    def test_current_schemas_pass_the_lint(self):
        model = sm.build_model()
        self.assertEqual(model.errors, [])
        roots = {s.name for s in model.structs.values() if s.root}
        self.assertEqual(roots, set(REQUIRED_TYPES))

    def test_terminated_pay_reserve_describes_g23_contract_expiry_on_death(self):
        # G23 and kyobo_cancer_terms.md, main policy Appendix 1, note 2.
        expected = "보험기간 중 피보험자가 사망하면 보험회사가 사망 당시의 계약자적립액을 지급하고 계약은 소멸함"
        axis = sm.build_model().axes["contract_effect"]
        effect = next(value for value in axis.values if value["code"] == "terminated_pay_reserve")
        self.assertEqual(effect["concept_ko"], expected)
        repo_root = sm.SCHEMAS_DIR.parents[1]
        for path in (
            repo_root / "docs/blueprint/VOCABULARY.md",
            sm.SCHEMAS_DIR / "src/generated/vocabulary.rs",
            gen.DART_DIR / "lib/src/vocabulary.dart",
        ):
            text = path.read_text(encoding="utf-8")
            self.assertIn(expected, text, path)
            self.assertNotIn("계약 해지 및 책임준비금 지급", text, path)

    def lint_errors(self, mutate, vocab_mutate=None):
        with tempfile.TemporaryDirectory() as t:
            d = copy_schemas(Path(t))
            mutate(d / "json")
            if vocab_mutate:
                edit(d / "vocabulary.json", vocab_mutate)
            return sm.build_model(d / "json", d / "vocabulary.json", strict=False).errors

    def test_every_enum_comes_only_from_the_vocabulary(self):
        vocab = sm.load_vocab()
        for path in sm.JSON_DIR.glob("*.schema.json"):
            text = path.read_text(encoding="utf-8")
            doc = json.loads(text)
            if path.name == sm.VOCAB_FILE:
                self.assertEqual(doc, sm.vocabulary_schema(vocab))
                continue
            self.assertNotIn('"enum"', text, f"{path.name} has its own enum")
            self.assertNotIn('"const"', text, f"{path.name} has a const")
            self.assertNotIn('"oneOf"', text)
            self.assertNotIn('"anyOf"', text)
        axes = {a["id"]: [v["code"] for v in a["values"]] for a in vocab["axes"]}
        defs = json.loads((sm.JSON_DIR / sm.VOCAB_FILE).read_text(encoding="utf-8"))["$defs"]
        subsets = {}
        for axis in vocab["axes"]:
            for name, codes in axis.get("subsets", {}).items():
                self.assertLessEqual(set(codes), set(axes[axis["id"]]))
                subsets[name] = codes
        self.assertEqual({k: v["enum"] for k, v in defs.items()}, axes | subsets)

    def test_every_vocabulary_reference_points_at_a_live_enum(self):
        vocab_ids = set(sm.vocabulary_enums(sm.load_vocab()))
        used = set()
        for path in sm.JSON_DIR.glob("*.schema.json"):
            used |= set(re.findall(r'vocabulary\.schema\.json#/\$defs/([a-z_]+)', path.read_text(encoding="utf-8")))
        self.assertTrue(used)
        self.assertLessEqual(used, vocab_ids)

    def test_enum_subsets_require_unique_existing_codes_and_names(self):
        for name, codes in (
            ("for_snapshot", ["invented"]),
            ("for_snapshot", ["private_policy", "private_policy"]),
            ("for_snapshot", []),
            ("sensitivity", ["private_policy"]),
        ):
            with self.subTest(name=name, codes=codes):
                vocab = sm.load_vocab()
                sensitivity = next(a for a in vocab["axes"] if a["id"] == "sensitivity")
                sensitivity["subsets"] = {name: codes}
                with self.assertRaisesRegex(sm.SchemaError, "enum subset"):
                    sm.vocabulary_schema(vocab)

    def test_an_enum_in_a_schema_is_a_lint_error(self):
        def add_enum(d):
            edit(d / "plan_view.schema.json", lambda doc: doc["properties"]["tab"].update({"enum": ["current", "proposal"]}))
        errors = self.lint_errors(add_enum)
        self.assertTrue(any("enum outside vocabulary.schema.json" in e for e in errors), errors)

    def test_conditionals_do_not_allow_inline_enums_or_orphan_branches(self):
        def mutate(d):
            def change(doc):
                doc["$defs"]["PriceLine"]["if"]["properties"]["display_status"] = {"enum": ["confirmed"]}
                del doc["$defs"]["PriceLine"]["then"]
            edit(d / "plan_view.schema.json", change)
        errors = self.lint_errors(mutate)
        self.assertTrue(any("unsupported conditional keyword 'enum'" in e for e in errors), errors)
        self.assertTrue(any("need both if and then" in e for e in errors), errors)

    def test_a_hand_edited_vocabulary_schema_is_a_lint_error(self):
        def tamper(d):
            edit(d / sm.VOCAB_FILE, lambda doc: doc["$defs"]["tri"]["enum"].append("maybe"))
        errors = self.lint_errors(tamper)
        self.assertTrue(any("differs from packages/schemas/vocabulary.json" in e for e in errors), errors)

    def test_a_vocabulary_change_without_regeneration_is_a_lint_error(self):
        def add_value(v):
            next(a for a in v["axes"] if a["id"] == "tri")["values"].append({"code": "maybe", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []})
        errors = self.lint_errors(lambda d: None, add_value)
        self.assertTrue(any("differs from packages/schemas/vocabulary.json" in e for e in errors), errors)

    def test_pending_axes_must_move_to_the_vocabulary_once_it_has_them(self):
        pending = {
            m for p in sm.JSON_DIR.glob("*.schema.json")
            for m in re.findall(r'"x-onjeon-pending-axis": "([a-z_]+)"', p.read_text(encoding="utf-8"))
        }
        self.assertIn("judged_by", pending)
        self.assertNotIn("need_verdict", pending, "need_verdict entered the vocabulary in 1.6.0 and must be a $ref")
        self.assertFalse(pending & {a["id"] for a in sm.load_vocab()["axes"]})

        def add_axis(v):
            v["axes"].append({"id": "judged_by", "name_ko": "x", "applies_to": "x", "layer": "x", "concept_ko": "x",
                              "values": [{"code": "engine", "concept_ko": "x", "screen_ko": "x", "deprecated_aliases": []}]})
        def regen(d):
            pass
        with tempfile.TemporaryDirectory() as t:
            d = copy_schemas(Path(t))
            edit(d / "vocabulary.json", add_axis)
            (d / "json" / sm.VOCAB_FILE).write_text(json.dumps(sm.vocabulary_schema(sm.load_vocab(d / "vocabulary.json")), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            errors = sm.build_model(d / "json", d / "vocabulary.json", strict=False).errors
        self.assertTrue(any("pending axis 'judged_by' now exists" in e for e in errors), errors)

    def test_inline_objects_unknown_keywords_and_open_structs_are_rejected(self):
        def inline(d):
            edit(d / "plan_view.schema.json", lambda doc: doc["properties"].update(
                {"extra": {"type": "object", "properties": {"a": {"type": "string"}}, "additionalProperties": False}}))
        self.assertTrue(any("inline object" in e for e in self.lint_errors(inline)))

        def keyword(d):
            edit(d / "plan_view.schema.json", lambda doc: doc["properties"]["synthetic"].update({"oneOf": []}))
        self.assertTrue(any("unsupported keyword 'oneOf'" in e for e in self.lint_errors(keyword)))

        def open_struct(d):
            edit(d / "plan_view.schema.json", lambda doc: doc.pop("additionalProperties"))
        self.assertTrue(any("additionalProperties: false" in e for e in self.lint_errors(open_struct)))

    def test_deprecated_names_are_not_used_as_field_names(self):
        vocab = sm.load_vocab()
        deprecated = {al for t in vocab["timestamps"] for al in t["deprecated_aliases"]}
        deprecated |= {al for a in vocab["axes"] for al in a.get("field_aliases", [])}
        fields = {f.name for s in sm.build_model().structs.values() for f in s.fields}
        self.assertEqual(fields & deprecated, set())
        # and the canonical names are used instead
        self.assertIn("effective_from", fields)
        self.assertIn("review_status", fields)

    def test_money_is_integer_krw(self):
        for st in sm.build_model().structs.values():
            for f in st.fields:
                if "krw" in f.name or f.name in ("raw_amount",):
                    label = f"{st.name}.{f.name}"
                    if label == "PriceLine.krw":
                        self.assertEqual(f.type.kind, "array", label)
                        self.assertEqual(f.type.item.kind, "integer", label)
                    else:
                        self.assertEqual(f.type.kind, "integer", label)
        self.assertNotIn("float", json.dumps([p.read_text(encoding="utf-8") for p in sm.JSON_DIR.glob("*.json")]).lower())


class Readme(unittest.TestCase):
    def test_pending_axis_table_matches_the_schemas(self):
        model = sm.build_model()
        rows = {}
        for st in model.structs.values():
            for f in st.fields:
                t = f.type
                while t.item is not None:
                    t = t.item
                if t.pending_axis:
                    rows.setdefault(t.pending_axis, []).append(f"`{st.name}.{f.name}`")
        text = (sm.SCHEMAS_DIR / "README.md").read_text(encoding="utf-8")
        section = text.split("### 어휘 승격 대기 축", 1)[1].split("\n### ", 1)[0]
        entries = re.findall(r"^\| `([a-z_]+)` \| ([^|\n]+) \| (T-[A-Z]{2}-\d{2}) \|$", section, re.M)
        table = {axis: (fields, owner) for axis, fields, owner in entries}
        self.assertEqual(len(entries), len(table), "README repeats a pending axis")
        self.assertEqual(set(table), set(rows), "README table and schemas disagree on pending axes")

        bundle = sm.SCHEMAS_DIR.parents[1] / "docs/blueprint/proposals/설계검토_결과/tasks.json"
        owners = {}
        for task in json.loads(bundle.read_text(encoding="utf-8"))["tasks"]:
            for axis in task.get("vocabulary_axes", []):
                if axis not in rows:
                    continue
                self.assertNotIn(axis, owners, f"multiple assignments for {axis}")
                owners[axis] = task["id"]

        for axis, fields in rows.items():
            self.assertIn(axis, owners, f"no task owns pending axis {axis}")
            self.assertEqual(table[axis], (", ".join(sorted(fields)), owners[axis]), axis)


class DartPathDependency(unittest.TestCase):
    def test_mobile_lockfile_matches_the_generated_contract_package(self):
        mobile = sm.SCHEMAS_DIR.parents[1] / "apps/mobile"
        lock = (mobile / "pubspec.lock").read_text(encoding="utf-8")
        package = re.search(r"^  onjeon_contracts:\n((?:^ {4}.*\n)+)", lock, re.M)
        self.assertIsNotNone(package)
        path = re.search(r'^ +path: "([^"]+)"$', package[1], re.M)
        version = re.search(r'^    version: "([^"]+)"$', package[1], re.M)
        self.assertIsNotNone(path)
        self.assertIsNotNone(version)
        pubspec = (mobile / path[1] / "pubspec.yaml").read_text(encoding="utf-8")
        self.assertIn(f"\nversion: {version[1]}\n", pubspec)


class Generated(unittest.TestCase):
    def test_generated_files_are_up_to_date(self):
        self.assertEqual(gen.stale(gen.expected_outputs()), [])

    def test_metadata_changes_update_every_client_without_changing_wire_schemas(self):
        original = gen.expected_outputs()
        vocabulary_outputs = {
            gen.RUST_DIR / "vocabulary.rs",
            gen.TS_DIR / "vocabulary.ts",
            gen.DART_DIR / "lib/src/vocabulary.dart",
        }
        changes = (
            ("display_status", "input_missing", "screen_ko", "입력을 확인해 주세요"),
            ("display_status", "input_missing", "deprecated_aliases", ["legacy_input"]),
            ("host_access", "not_checked", "maps_to", "failed"),
            ("host_access", "not_checked", "maps_to", None),
            ("diff_type", "gain_coverage", "group", "reduced"),
        )
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "vocabulary.json"
            for axis_id, code, field, replacement in changes:
                with self.subTest(axis=axis_id, code=code, field=field, replacement=replacement):
                    vocabulary = sm.load_vocab()
                    axis = next(axis for axis in vocabulary["axes"] if axis["id"] == axis_id)
                    value = next(value for value in axis["values"] if value["code"] == code)
                    if replacement is None:
                        del value[field]
                    else:
                        value[field] = replacement
                    path.write_text(json.dumps(vocabulary, ensure_ascii=False), encoding="utf-8")

                    updated = gen.expected_outputs(vocab_path=path)
                    self.assertEqual(updated.keys(), original.keys())
                    self.assertEqual(
                        {output for output in updated if updated[output] != original[output]},
                        vocabulary_outputs,
                    )

    def test_all_three_languages_carry_every_axis_and_type(self):
        model = sm.build_model()
        rust = (sm.SCHEMAS_DIR / "src/generated/vocabulary.rs").read_text(encoding="utf-8")
        rust_t = (sm.SCHEMAS_DIR / "src/generated/types.rs").read_text(encoding="utf-8")
        ts = (gen.TS_DIR / "vocabulary.ts").read_text(encoding="utf-8")
        ts_t = (gen.TS_DIR / "types.ts").read_text(encoding="utf-8")
        dart = (gen.DART_DIR / "lib/src/vocabulary.dart").read_text(encoding="utf-8")
        dart_t = (gen.DART_DIR / "lib/src/types.dart").read_text(encoding="utf-8")
        for axis in model.axes:
            n = sm.pascal(axis)
            self.assertIn(f"pub enum {n} ", rust)
            self.assertIn(f"export const {n} = [", ts)
            self.assertIn(f"enum {n} {{", dart)
        for name in model.structs:
            self.assertIn(f"pub struct {name} {{", rust_t)
            self.assertRegex(ts_t, rf"export interface {name}(?: extends \w+)? \{{")
            self.assertIn(f"class {name} {{", dart_t)

    def test_dart_reserved_words_and_unknown_values(self):
        dart = (gen.DART_DIR / "lib/src/vocabulary.dart").read_text(encoding="utf-8")
        self.assertIn("trueValue('true',", dart)
        self.assertIn("falseValue('false',", dart)
        self.assertIn("throw FormatException('unknown tri: $code')", dart)
        ts = (gen.TS_DIR / "vocabulary.ts").read_text(encoding="utf-8")
        self.assertIn("throw new Error(`unknown tri:", ts)

    def test_generation_is_deterministic(self):
        a = gen.expected_outputs()
        b = gen.expected_outputs()
        self.assertEqual(a, b)

    def test_generated_files_say_they_are_generated(self):
        for path in gen.expected_outputs():
            if path.suffix in (".rs", ".ts", ".dart"):
                self.assertIn("@generated", path.read_text(encoding="utf-8").splitlines()[0], path)

    def test_mobile_pubspec_lock_matches_generated_dart_contracts_version(self):
        lock_path = sm.SCHEMAS_DIR.parents[1] / "apps/mobile/pubspec.lock"
        if not lock_path.is_file():
            self.skipTest("apps/mobile/pubspec.lock not present in pruned checkout")
        in_entry = False
        version = None
        for line in lock_path.read_text(encoding="utf-8").splitlines():
            if line == "  onjeon_contracts:":
                in_entry = True
                continue
            if in_entry:
                if not line.startswith("    "):
                    break
                m = re.fullmatch(r'    version: "([0-9]+\.[0-9]+\.[0-9]+)"', line)
                if m:
                    version = m.group(1)
                    break
        self.assertEqual(version, sm.contracts_version(sm.SCHEMAS_DIR / "Cargo.toml"))


class EvidenceRefs(unittest.TestCase):
    def setUp(self):
        self.defs = json.loads((sm.JSON_DIR / "common.schema.json").read_text(encoding="utf-8"))["$defs"]
        self.forms = {k: v["pattern"] for k, v in self.defs.items() if k.endswith("Ref") and k not in ("EvidenceRef", "AssumptionRef", "AmountSource")}

    def test_evidence_ref_is_exactly_the_union_of_the_forms(self):
        inner = [p[1:-1] for p in self.forms.values()]
        self.assertEqual(self.defs["EvidenceRef"]["pattern"], "^(?:" + "|".join(inner) + ")$")
        self.assertEqual(len(self.forms), 10)

    SAMPLES = {
        "SegmentRef": "seg:0123456789ab:p12-14:terms:seg-1.0",
        "ClauseRef": "clause:seg:0123456789ab:p12-14:terms:seg-1.0/art7#p12:docproc-text@1.0@10,20,30,40",
        "EditionRef": "ted:01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "PremiumRef": "premium:01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "AssertionRef": "assertion:01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "RuleEvidenceRef": "rule:fixture-rule-001@1#0123456789ab",
        "ObservationRef": "obs:src:org:life-x/web/1/2026-10-01T09:00:00Z/0123456789abcdef",
        "RawRef": "raw:sha256:" + "0123456789abcdef" * 4,
        "EvaluationRef": "eval:01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "CriterionRef": "crit:public-stat@2",
    }

    def test_each_form_accepts_its_sample_and_only_its_sample(self):
        full = re.compile(self.defs["EvidenceRef"]["pattern"])
        for name, sample in self.SAMPLES.items():
            self.assertTrue(re.search(self.forms[name], sample), name)
            self.assertTrue(full.search(sample), name)
            for other, pat in self.forms.items():
                if other != name:
                    self.assertFalse(re.search(pat, sample), f"{name} sample matched {other}")

    def test_malformed_refs_are_rejected(self):
        full = re.compile(self.defs["EvidenceRef"]["pattern"])
        for bad in [
            "", "raw:sha256:abc", "ted:not-a-ulid", "ted:01ARZ3NDEKTSV4RRFFQ69G5FAI",  # I is not a ULID letter
            "clause:seg:0123456789ab:p1-2:terms:v1/art1", "premium:", "a:01ARZ3NDEKTSV4RRFFQ69G5FAV",
            "fixture", "hana_2601_3d#c_2_1_art1_1", "seg:xyz:p1-2:terms:v1", "rule:r@1#abc", "crit:slug",
        ]:
            self.assertFalse(full.search(bad), bad)

    def test_the_grammar_doc_lists_every_form(self):
        text = (sm.SCHEMAS_DIR / "evidence_ref.md").read_text(encoding="utf-8")
        for name in self.forms:
            self.assertIn(name, text)


class Fixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = validate.Validator()
        cls.docs = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("*.fixture.json"))}

    def test_every_required_type_has_a_fixture(self):
        have = {n.split(".")[0] for n in self.docs}
        self.assertEqual(have, set(REQUIRED_TYPES))

    def test_all_fixtures_validate(self):
        for name, doc in self.docs.items():
            self.assertEqual(self.v.validate(doc, name.split(".")[0]), [], name)

    def test_coverage_rejects_private_overlap_ids(self):
        errors = self.broken("CoverageDetail.fixture.json", lambda d: (
            d["layers"][1]["lines"][0]["dependency"].update(unknown_overlap=[
                {"ref": self.docs["ContractSnapshot.fixture.json"]["id"], "state": "hold"}
            ])
        ))
        self.assertTrue(any("unknown_overlap[0].ref" in e for e in errors), errors)

    def test_every_release_member_array_excludes_private_ids(self):
        name = "ReleaseManifest.fixture.json"
        arrays = [field for field, value in self.docs[name]["members"].items() if isinstance(value, list)]
        self.assertEqual(len(arrays), 10)
        for field in arrays:
            for namespace in ("contract", "person", "upload", "del", "consent", "assume"):
                for bad in (f"{namespace}:01ARZ3NDEKTSV4RRFFQ69G5FAV", f"ref/{namespace.upper()}:malformed"):
                    with self.subTest(field=field, bad=bad):
                        errors = self.broken(name, lambda d: d["members"].update({field: [bad]}))
                        self.assertTrue(any(f"$.members.{field}[0]" in error for error in errors), errors)
        for bad in ("", "node:x\n", "node:one two", "node:x\u0085", "node:x\ufeff"):
            self.assertTrue(self.broken(name, lambda d: d["members"].update(nodes=[bad])), bad)
        self.assertFalse(self.broken(name, lambda d: d["members"].update(nodes=["model:v1"])))

    def test_premium_references_exclude_private_ids(self):
        name = "PremiumObservation.full.fixture.json"
        for private_id in ("contract:01ARZ3NDEKTSV4RRFFQ69G5FAV", "source/PeRsOn:synthetic"):
            for field, value in (
                ("product_ref", private_id),
                ("comparison_basis_id", private_id),
                ("condition_sources", {"age": private_id}),
            ):
                with self.subTest(field=field, private_id=private_id):
                    errors = self.broken(name, lambda d: d.update({field: value}))
                    self.assertEqual(len(errors), 1, errors)
                    self.assertTrue(errors[0].startswith(f"$.{field}"), errors)

    def test_release_member_criteria_reference_is_optional_and_uses_criteria_ids(self):
        name = "ReleaseManifest.fixture.json"
        for bad in ("person:01ARZ3NDEKTSV4RRFFQ69G5FAV", "crel:20261001-", "crel:20261001-1\n"):
            with self.subTest(bad=bad):
                errors = self.broken(name, lambda d: d["members"].update(criteria_release_ref=bad))
                self.assertTrue(any("$.members.criteria_release_ref" in error for error in errors), errors)
        self.assertEqual(self.broken(name, lambda d: d["members"].pop("criteria_release_ref")), [])

    def test_wire_types_use_only_their_vocabulary_subset(self):
        cases = [
            ("ContractSnapshot.fixture.json", "sensitivity",
             ("private_policy", "private_health"), ("public_product", "genetic_private")),
            ("PremiumObservation.raw.fixture.json", "price_basis",
             ("illustrative", "table_derived"), ("contract_observed", "quoted")),
        ]
        for name, field, allowed, blocked in cases:
            for value in allowed:
                self.assertFalse(self.broken(name, lambda d: d.update({field: value})), value)
            for value in blocked:
                errors = self.broken(name, lambda d: d.update({field: value}))
                self.assertEqual(len(errors), 1)
                self.assertTrue(errors[0].startswith(f"$.{field}: ") and "vocabulary" in errors[0])

    def test_snapshot_condition_and_usage_rows_are_closed(self):
        name = "ContractSnapshot.fixture.json"
        bad_rows = {
            "special_conditions": [
                "memo", {}, {"kind": "contains spaces"}, {"kind": "exclusion", "memo": "text"},
                {"kind": "exclusion", "cov_ref": "cov:invalid"}, {"kind": "exclusion", "basis_evidence": "invalid"},
            ],
            "usage_counters": [
                None, {}, {"kind": "claim"}, {"kind": "claim", "count": -1},
                {"kind": "claim", "count": 1.5}, {"kind": "claim", "count": 0, "memo": "text"},
                {"kind": "claim", "count": 1, "as_of": "invalid"},
                {"kind": "claim", "count": 1, "period_basis": " "},
                {"kind": "claim", "count": 1, "basis_evidence": "invalid"},
            ],
        }
        for field, rows in bad_rows.items():
            self.assertFalse(self.broken(name, lambda d: d.update({field: []})))
            for bad in rows:
                with self.subTest(field=field, bad=bad):
                    errors = self.broken(name, lambda d: d.update({field: [bad]}))
                    self.assertTrue(any(f"$.{field}[0]" in error for error in errors), errors)
        self.assertFalse(self.broken(name, lambda d: d["usage_counters"][0].update(
            as_of="2026-01-01", period_basis="policy_year",
            basis_evidence=d["special_conditions"][0]["basis_evidence"],
        )))

    def test_results_for_the_manifest_release_use_its_engine(self):
        manifest = self.docs["ReleaseManifest.fixture.json"]
        for name, doc in self.docs.items():
            if doc.get("release_id") != manifest["release_id"]:
                continue
            if name.startswith("EvaluationResult."):
                result = doc
            elif name.startswith("ScenarioResult.") and "evaluation" in doc:
                result = doc["evaluation"]
            else:
                continue
            with self.subTest(fixture=name):
                self.assertEqual(result["engine_version"], manifest["engine_version"])
                self.assertIn(result["schema_version"], manifest["rule_schema_versions"])

    def test_fixtures_are_marked_test_only(self):
        # Every fixture that carries an origin is origin=fixture and none is accepted, without
        # exception. An accepted (comparison-eligible) observation cannot be origin=fixture
        # (chk_fixture_never_accepted), so that case is built in memory by the Rust tests from the
        # fully populated fixture; it is never stored as a file that looks like real data.
        with_origin = {name: doc for name, doc in self.docs.items() if "origin" in doc}
        self.assertEqual(set(with_origin), {
            "Assertion.relation.fixture.json", "Assertion.value.fixture.json",
            "ClauseOccurrence.fixture.json", "DocumentSegment.fixture.json",
            "CodeSet.fixture.json", "ParameterTable.fixture.json",
            "PremiumObservation.full.fixture.json", "PremiumObservation.raw.fixture.json",
            "PremiumObservation.plan_low.fixture.json", "PremiumObservation.plan_high.fixture.json",
            "PremiumObservation.unavailable.fixture.json",
        })
        for name, doc in with_origin.items():
            self.assertEqual(doc["origin"], "fixture", name)
            self.assertNotEqual(doc.get("review_status"), "accepted", name)
        for name, doc in self.docs.items():
            self.assertFalse(doc.get("comparison_eligible", False), name)
        self.assertIs(self.docs["DiscoveryManifest.fixture.json"]["fixture_only"], True)
        self.assertEqual(self.docs["Rule.fixture.json"]["publication_state"], "fixture_only")
        full = self.docs["PremiumObservation.full.fixture.json"]
        self.assertTrue(full["comparison_basis_id"].startswith("cb-fixture"))
        for key in (
            "conditions", "package_binding", "source_as_of", "payment_cycle", "product_ref",
            "sales_config_ref", "components", "effective_from", "effective_to", "source_revision",
        ):
            self.assertIn(key, full)  # the fully populated shape is what the Dart/TS builds exercise

    def test_contract_effect_fields_reject_codes_outside_the_vocabulary(self):
        for shape, field in (
            ("payable", "kind"),
            ("payable", "effect"),
            ("undetermined", "conditional_effect"),
        ):
            with self.subTest(field=field):
                errors = self.broken(
                    f"EvaluationResult.{shape}.fixture.json",
                    lambda doc: doc["contract_effect"].update({field: "cancelled"}),
                )
                self.assertTrue(
                    any(f"$.contract_effect.{field}" in error and "vocabulary" in error for error in errors),
                    errors,
                )

    def test_legacy_evaluation_result_may_omit_contract_effect(self):
        self.assertEqual(
            self.broken("EvaluationResult.payable.fixture.json", lambda doc: doc.pop("contract_effect")),
            [],
        )

    def broken(self, name, fn):
        doc = copy.deepcopy(self.docs[name])
        fn(doc)
        return self.v.validate(doc, name.split(".")[0])

    def test_m1_source_edition_and_table_constraints(self):
        for name, field, invalid in (
            ("SourceObservation", "source_change", "assume_unchanged"),
            ("ClauseOccurrence", "path_slug", "art#7"),
            ("CodeSet", "ranges", []),
            ("CodeSet", "notice_date", "2026-02"),
            ("CodeSet", "judged_as_of", ""),
            ("ParameterTable", "date_key", "today"),
            ("ParameterTable", "elapsed_unit", "billing_period"),
            ("ParameterTable", "raw_asset_id", "raw:sha256:bad"),
            ("ParameterTable", "rows", []),
        ):
            with self.subTest(name=name, field=field):
                self.assertTrue(self.broken(f"{name}.fixture.json", lambda doc: doc.update({field: invalid})))
        for field in ("date_from_inclusive", "elapsed_to_inclusive", "value"):
            with self.subTest(field=field):
                self.assertTrue(self.broken("ParameterTable.fixture.json", lambda doc: doc["rows"][0].pop(field)))

    def test_discovery_manifest_completion_requires_termination_evidence(self):
        manifest = copy.deepcopy(self.docs["DiscoveryManifest.fixture.json"])
        finished, listing = manifest["listings"]
        gap = listing.pop("gap")
        manifest["complete"] = True
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [
            "$.listings[1]: exactly one of termination and gap is required",
            "$.complete: must agree with termination evidence for all listings",
        ])

        listing["gap"] = gap
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [
            "$.complete: must agree with termination evidence for all listings",
        ])
        manifest["complete"] = False
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [])

        listing["termination"] = {**finished["termination"], "row_count": 0}
        manifest["complete"] = True
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [
            "$.listings[1]: exactly one of termination and gap is required",
        ])
        del listing["gap"]
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [])
        manifest["complete"] = False
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [
            "$.complete: must agree with termination evidence for all listings",
        ])

    def test_lifeplanet_manifest_requires_both_requested_tabs_exactly_once(self):
        manifest = copy.deepcopy(self.docs["DiscoveryManifest.fixture.json"])
        on_sale, discontinued = manifest["listings"]
        del discontinued["gap"]
        discontinued["termination"] = {**on_sale["termination"], "row_count": 0}
        manifest["complete"] = True
        manifest["listings"] = [discontinued, on_sale]
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [])

        for listings in (
            [on_sale],
            [discontinued],
            [on_sale, on_sale],
            [on_sale, discontinued, discontinued],
            [on_sale, {**discontinued, "request": on_sale["request"]}],
            [on_sale, {**discontinued, "request": {**discontinued["request"], "method": "POST"}}],
        ):
            with self.subTest(tabs=[(tab["sale_status"], tab["request"]) for tab in listings]):
                manifest["listings"] = listings
                self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [
                    "$.listings: requires exactly one GET for each LifePlanet tab (on_sale and discontinued)",
                ])

        manifest.update(source_id="example_association", channel="association", listings=[on_sale])
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [])

    def test_lifeplanet_manifest_requires_all_three_document_roles(self):
        manifest = copy.deepcopy(self.docs["DiscoveryManifest.fixture.json"])
        on_sale, discontinued = manifest["listings"]
        del discontinued["gap"]
        discontinued["rows"] = copy.deepcopy(on_sale["rows"])
        discontinued["termination"] = dict(on_sale["termination"])
        manifest["complete"] = True
        manifest["queried_doc_roles"].reverse()
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [])

        for missing_role in ("terms", "summary", "business_method"):
            with self.subTest(missing_role=missing_role):
                reduced = copy.deepcopy(manifest)
                reduced["queried_doc_roles"].remove(missing_role)
                for listing in reduced["listings"]:
                    for row in listing["rows"]:
                        row["expected_documents"] = [
                            doc for doc in row["expected_documents"] if doc["doc_role"] != missing_role
                        ]
                self.assertEqual(self.v.validate(reduced, "DiscoveryManifest"), [
                    "$.queried_doc_roles: LifePlanet requires terms, summary and business_method",
                ])
                reduced["source_id"] = "example_association"
                self.assertEqual(self.v.validate(reduced, "DiscoveryManifest"), [])

    def test_discovery_manifest_validates_the_row_and_document_denominator(self):
        manifest = copy.deepcopy(self.docs["DiscoveryManifest.fixture.json"])
        finished, listing = manifest["listings"]
        del listing["gap"]
        listing["termination"] = {**finished["termination"], "row_count": 0}
        manifest["complete"] = True
        finished["rows"][0]["expected_documents"].reverse()
        self.assertEqual(self.v.validate(manifest, "DiscoveryManifest"), [])

        row_path = "$.listings[0].rows[0]"
        for change, error in (
            ("missing_row", "$.listings[0].termination.row_count: must equal the number of rows"),
            ("missing_roles", f"{row_path}.expected_documents: requires one document per queried role"),
            ("duplicate_role", f"{row_path}.expected_documents: requires one document per queried role"),
            ("unexpected_role", f"{row_path}.expected_documents: requires one document per queried role"),
            ("wrong_row_id", f"{row_path}.expected_documents[0].listing_row_id: must match its containing row"),
            ("duplicate_queried_role", "$.queried_doc_roles: must not contain duplicate roles"),
        ):
            with self.subTest(change=change):
                broken = copy.deepcopy(manifest)
                rows = broken["listings"][0]["rows"]
                docs = rows[0]["expected_documents"]
                if change == "missing_row":
                    rows.pop()
                elif change == "missing_roles":
                    del docs[1:]
                elif change == "duplicate_role":
                    docs.append(copy.deepcopy(docs[0]))
                elif change == "unexpected_role":
                    docs[0]["doc_role"] = "rider_terms"
                elif change == "wrong_row_id":
                    docs[0]["listing_row_id"] = "a" * 64
                else:
                    broken["queried_doc_roles"].append(broken["queried_doc_roles"][0])
                self.assertEqual(self.v.validate(broken, "DiscoveryManifest"), [error])

    def test_contract_snapshot_accepts_only_policy_and_health_sensitivity(self):
        name = "ContractSnapshot.fixture.json"
        for value in ("private_policy", "private_health"):
            with self.subTest(value=value):
                self.assertEqual(self.broken(name, lambda doc: doc.update(sensitivity=value)), [])
        for value in ("public_product", "genetic_private", "unknown", None):
            with self.subTest(value=value):
                errors = self.broken(name, lambda doc: doc.update(sensitivity=value))
                self.assertTrue(any(error.startswith("$.sensitivity:") for error in errors), errors)
        self.assertEqual(self.broken(name, lambda doc: doc.pop("sensitivity")), [
            "$: missing required 'sensitivity'",
        ])

    def test_public_view_dependencies_reject_excluded_contracts(self):
        for name in ("CoverageDetail.fixture.json", "ScenarioResult.blocked.fixture.json",
                     "NeedResult.fixture.json"):
            with self.subTest(fixture=name):
                doc = copy.deepcopy(self.docs[name])
                container = doc["layers"][0]["lines"][0] if name.startswith("CoverageDetail") else doc
                container["dependency"] = {"dependency_state": "held", "unknown_overlap": []}
                root = name.split(".")[0]
                self.assertEqual(self.v.validate(doc, root), [])
                container["dependency"]["excluded_contracts"] = [self.docs["ContractSnapshot.fixture.json"]["id"]]
                errors = self.v.validate(doc, root)
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].endswith(".dependency: unknown field 'excluded_contracts'"), errors)
    def test_chain_schema_requires_typed_join_fields(self):
        clause = self.docs["ClauseOccurrence.fixture.json"]["id"]
        cases = [
            ("ClauseOccurrence", "id", clause + "@12.5,24,38,11"),
            ("RawAsset", "observation_refs", ["latest"]),
            ("RawAsset", "object_key", "terms/latest.pdf"),
            ("SourceObservation", "id", "source"),
            ("SourceObservation", "source_id", "src:registry/klia_member/1"),
            ("SourceObservation", "source_id", "KLIA_member"),
            ("SourceObservation", "raw_asset_id", "raw:latest"),
            ("DocumentSegment", "id", "seg:latest"),
            ("ClauseOccurrence", "segment_id", "seg:latest"),
            ("ClauseOccurrence", "bbox", [0, 0, 1]),
            ("ClauseOccurrence", "bbox", [0, 0, 1, 1, 2]),
            ("ClauseOccurrence", "quote", ""),
            ("TermsEdition", "id", "ted:latest"),
            ("TermsEdition", "parts", []),
            ("Rule", "evidence_refs", ["a:01ARZ3NDEKTSV4RRFFQ69G5FAV"]),
            ("Rule", "trace_evidence_refs", {"eligibility": "local-id"}),
        ]
        for name, field, value in cases:
            with self.subTest(name=name, field=field, value=value):
                self.assertTrue(self.broken(f"{name}.fixture.json", lambda d: d.update({field: value})))

    def test_evaluation_and_trace_use_evidence_ref_grammar(self):
        fixture = "EvaluationResult.payable.fixture.json"
        self.assertTrue(self.broken(fixture, lambda d: d["evidence_refs"].append("local-id")))
        self.assertTrue(self.broken(fixture, lambda d: d["trace"][0].update(evidence_ref="local-id")))
        self.assertFalse(self.broken(fixture, lambda d: d["trace"][0].pop("evidence_ref")))

    def test_view_lines_require_nonempty_evidence_refs(self):
        name = "CoverageDetail.fixture.json"
        line = lambda doc: doc["layers"][0]["lines"][0]
        self.assertEqual(line(self.docs[name])["display_status"], "confirmed")
        self.assertEqual(
            self.broken(name, lambda doc: line(doc).pop("refs")),
            ["$.layers[0].lines[0]: missing required 'refs'"],
        )
        self.assertEqual(
            self.broken(name, lambda doc: line(doc).update(refs=[])),
            ["$.layers[0].lines[0].refs: fewer than minItems"],
        )

    def test_compare_cell_refs_are_nonempty_evidence_refs_when_present(self):
        name = "CompareView.fixture.json"
        cell = lambda doc: doc["axes"][0]["per_column"][0]
        self.assertEqual(
            self.broken(name, lambda doc: cell(doc).update(refs=[])),
            ["$.axes[0].per_column[0].refs: fewer than minItems"],
        )
        errors = self.broken(name, lambda doc: cell(doc).update(refs=["unresolved"]))
        self.assertTrue(any("$.axes[0].per_column[0].refs[0]" in error for error in errors), errors)

    def test_missing_required_unknown_field_bad_enum_bad_pattern_are_rejected(self):
        n = "Assertion.relation.fixture.json"
        self.assertTrue(any("missing required 'evidence'" in e for e in self.broken(n, lambda d: d.pop("evidence"))))
        self.assertTrue(any("unknown field" in e for e in self.broken(n, lambda d: d.update(extra=1))))
        self.assertTrue(any("vocabulary" in e for e in self.broken(n, lambda d: d.update(criticality="c9"))))
        self.assertTrue(any("does not match" in e for e in self.broken(n, lambda d: d.update(id="a:lowercase"))))
        self.assertTrue(any("fewer than minItems" in e for e in self.broken(n, lambda d: d.update(evidence=[]))))
        self.assertTrue(any("does not match" in e for e in self.broken(n, lambda d: d["evidence"][0].update(ref="fixture#local"))))
        # a deprecated field name from before the vocabulary rename is an unknown field
        self.assertTrue(any("unknown field" in e for e in self.broken(n, lambda d: d["time"].update(valid_from="2026-01-01"))))

    def test_raw_price_preserves_declared_gaps_and_requires_evidence_and_time(self):
        name = "PremiumObservation.raw.fixture.json"
        raw = self.docs[name]
        self.assertFalse(raw["comparison_eligible"])
        self.assertEqual(raw["value_state"], "observed")
        self.assertEqual(raw["raw_amount"], 51290)
        self.assertEqual(raw["conditions"], {"age": "not_disclosed", "sex": "male"})
        self.assertTrue({"age", "conditions", "package_binding", "as_of"} <= set(raw["missing_dimensions"]))
        self.assertEqual(self.v.validate(raw, "PremiumObservation"), [])
        self.assertEqual(
            self.broken(name, lambda doc: doc["conditions"].update(age=None)),
            ["$.conditions.age: null not allowed"],
        )
        for field in ("evidence", "observed_at"):
            with self.subTest(field=field):
                self.assertEqual(self.broken(name, lambda doc: doc.pop(field)),
                                 [f"$: missing required '{field}'"])
        self.assertEqual(self.broken(name, lambda doc: doc.update(evidence=[])),
                         ["$.evidence: fewer than minItems"])

    def test_retired_and_estimated_prices_are_rejected(self):
        n = "PremiumObservation.raw.fixture.json"
        for bad in ("estimated", "estimated_range"):
            self.assertTrue(self.broken(n, lambda d: d.update(price_basis=bad)), bad)
        self.assertTrue(self.broken(n, lambda d: d.update(raw_amount=51290.5)))
        self.assertTrue(self.broken(n, lambda d: d.update(raw_amount=-1)))

    def test_premium_derivation_is_structured_and_uses_the_vocabulary(self):
        n = "PremiumObservation.full.fixture.json"
        raw = "raw:sha256:" + "a" * 64
        derivation = {
            "kind": "period_total_over_count", "result_krw": 51290,
            "inputs": [{"amount_krw": 153870, "evidence_ref": raw}], "count": 3,
        }
        self.assertFalse(self.broken(
            n, lambda d: d.update(value_state="derived", derivation_kind="period_total_over_count", derivation=derivation),
        ))
        self.assertTrue(self.broken(
            n, lambda d: d.update(value_state="derived", derivation_kind="trust_me", derivation=derivation),
        ))
        self.assertTrue(self.broken(
            n, lambda d: d.update(value_state="derived", derivation_kind="period_total_over_count", derivation="trust me"),
        ))
        self.assertTrue(self.broken(
            n, lambda d: d.update(
                value_state="derived", derivation_kind="period_total_over_count",
                derivation={**derivation, "result_krw": "51290"},
            ),
        ))
        self.assertTrue(self.broken(
            n, lambda d: d.update(
                value_state="derived", derivation_kind="period_total_over_count",
                derivation={**derivation, "inputs": []},
            ),
        ))

    def test_premium_amount_may_be_omitted_and_unknown_reason_must_be_non_blank_text(self):
        n = "PremiumObservation.unavailable.fixture.json"
        self.assertNotIn("raw_amount", self.docs[n])
        self.assertFalse(self.broken(
            "PremiumObservation.raw.fixture.json", lambda d: d.update(raw_amount=0),
        ))
        for bad in ("", " \t\n", 0, None):
            with self.subTest(reason=bad):
                errors = self.broken(n, lambda d: d.update(unknown_reason=bad))
                self.assertTrue(any("unknown_reason" in e for e in errors), errors)

    def test_premium_amount_fields_are_nullable(self):
        # An unavailable amount is absent or null, never a number (I1). A present amount is
        # still an integer KRW, so 0/negative/float checks in the other tests keep applying.
        unavailable = "PremiumObservation.unavailable.fixture.json"
        self.assertEqual(self.broken(unavailable, lambda d: d.update(raw_amount=None)), [])
        full = "PremiumObservation.full.fixture.json"
        self.assertEqual(
            self.broken(full, lambda d: d["components"][0].update(insured_amount_krw=None)), [],
        )
        self.assertEqual(
            self.broken(full, lambda d: d["components"][0].pop("insured_amount_krw")), [],
        )
        self.assertTrue(self.broken(full, lambda d: d["components"][0].update(insured_amount_krw=-1)))
        self.assertTrue(self.broken(full, lambda d: d["components"][0].update(insured_amount_krw=1.5)))

    def test_contract_component_amount_is_nullable_and_declares_value_state(self):
        n = "ContractSnapshot.fixture.json"
        component = lambda d: d["components"][0]
        self.assertEqual(self.broken(n, lambda d: component(d).update(insured_amount_krw=None)), [])
        self.assertEqual(self.broken(n, lambda d: component(d).pop("insured_amount_krw")), [])
        self.assertEqual(self.broken(n, lambda d: component(d).update(
            value_state="unreadable", insured_amount_krw=None,
            unknown_reason="스캔 판독 불가",
        )), [])
        self.assertTrue(any(
            "value_state" in e for e in self.broken(n, lambda d: component(d).pop("value_state"))
        ))
        self.assertTrue(any(
            "vocabulary" in e
            for e in self.broken(n, lambda d: component(d).update(value_state="maybe"))
        ))
        for bad in ("", " \t\n"):
            with self.subTest(reason=bad):
                errors = self.broken(n, lambda d: component(d).update(unknown_reason=bad))
                self.assertTrue(any("unknown_reason" in e for e in errors), errors)
        for bad in (-1, 1.5, "30000000"):
            with self.subTest(amount=bad):
                errors = self.broken(n, lambda d: component(d).update(insured_amount_krw=bad))
                self.assertTrue(any("insured_amount_krw" in e for e in errors), errors)

    def test_premium_missing_dimensions_accept_scoped_names_and_reject_blank_names(self):
        n = "PremiumObservation.full.fixture.json"
        self.assertEqual(self.broken(
            n, lambda d: d.update(missing_dimensions=list(PREMIUM_DIMENSION_NAMES)),
        ), [])
        for name in PREMIUM_BLANK_DIMENSION_NAMES:
            with self.subTest(name=name):
                errors = self.broken(n, lambda d: d.update(missing_dimensions=[name]))
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("$.missing_dimensions[0]", errors[0])

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the ECMAScript regex check")
    def test_premium_missing_dimensions_pattern_in_ecmascript(self):
        schema = json.loads((sm.JSON_DIR / "premium_observation.schema.json").read_text(encoding="utf-8"))
        pattern = schema["properties"]["missing_dimensions"]["items"]["pattern"]
        names = PREMIUM_DIMENSION_NAMES + PREMIUM_BLANK_DIMENSION_NAMES
        result = subprocess.run(
            ["node", "-e", """
                const {pattern, names} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
                const regex = new RegExp(pattern, 'u');
                process.stdout.write(JSON.stringify(names.map(name => regex.test(name))));
            """],
            input=json.dumps({"pattern": pattern, "names": names}),
            capture_output=True, text=True, check=True,
        )
        matches = json.loads(result.stdout)
        self.assertEqual(len(matches), len(names))
        for name, matched in zip(names, matches):
            with self.subTest(name=name):
                self.assertEqual(matched, name in PREMIUM_DIMENSION_NAMES)

    def test_premium_subject_and_period_field_shapes(self):
        n = "PremiumObservation.full.fixture.json"
        for key, bad in (
            ("product_ref", ""), ("product_ref", "display name"),
            ("sales_config_ref", "product:other"), ("coverage_ref", "rider label"),
            ("effective_from", "2026-6-29"), ("effective_to", "2026-09-30T00:00:00Z"),
            ("effective_open_ended", "true"), ("source_revision", "https://example.invalid/price"),
            ("components", []), ("components", [{}]),
        ):
            with self.subTest(field=key, value=bad):
                self.assertTrue(any(key in e for e in self.broken(n, lambda d: d.update({key: bad}))))
        for key, bad in (("cov_ref", "rider label"), ("insured_amount_krw", -1), ("insured_amount_krw", 1.5)):
            with self.subTest(component_field=key, value=bad):
                errors = self.broken(n, lambda d: d["components"][0].update({key: bad}))
                self.assertTrue(any(key in e for e in errors), errors)

    def test_money_must_be_integer_krw(self):
        n = "ScenarioResult.evaluated.fixture.json"
        self.assertTrue(self.broken(n, lambda d: d["explain"]["amounts"][0].update(krw=5000000.5)))
        self.assertTrue(self.broken(n, lambda d: d["explain"]["amounts"][0].update(source="free text")))

    def test_amount_evidence_axes_required(self):
        for schema, name, fixture, values in (
            ("common", "Amount", "CoverageDetail.fixture.json",
             lambda d: d["layers"][1]["lines"][0]["amounts"]),
            ("compare_view", "CompareCell", "CompareView.fixture.json",
             lambda d: d["axes"][0]["per_column"]),
        ):
            definition = self.v.files[f"{schema}.schema.json"]["$defs"][name]
            examples = values(self.docs[fixture])
            self.assertGreaterEqual(len(examples), 2)
            for axis in ("evidence_kind", "applicability"):
                self.assertIn(axis, definition["required"])
                prop = definition["properties"][axis]
                self.assertNotIn("x-onjeon-pending-axis", prop)
                self.assertEqual(prop["$ref"], f"vocabulary.schema.json#/$defs/{axis}")
                for index in range(len(examples)):
                    with self.subTest(name=name, axis=axis, index=index):
                        errors = self.broken(fixture, lambda d: values(d)[index].pop(axis))
                        self.assertTrue(any(f"missing required {axis!r}" in err for err in errors), errors)
                        errors = self.broken(fixture, lambda d: values(d)[index].update({axis: "invented"}))
                        self.assertTrue(any(f".{axis}:" in err and "vocabulary" in err for err in errors), errors)
            for index in range(len(examples)):
                for status in ("applies", "not_applies", "unverified"):
                    errors = self.broken(fixture, lambda d: values(d)[index].update(
                        evidence_kind="summary", applicability=status,
                    ))
                    self.assertEqual(bool(errors), status != "unverified", (name, status, errors))

    def test_amount_state_rejects_fake_zero_and_distinguishes_confirmed_zero(self):
        name = "ScenarioResult.evaluated.fixture.json"
        source = "scenario:fixture"
        axes = {"evidence_kind": "terms", "applicability": "applies"}
        confirmed = {**axes, "display_status": "confirmed", "krw": 0, "source": source}
        states = next(a["values"] for a in sm.load_vocab()["axes"] if a["id"] == "display_status")
        for entry in states:
            status = entry["code"]
            self.assertEqual(bool(self.broken(name, lambda d: d["explain"].update(amounts=[{
                **confirmed, "display_status": status,
            }]))), status != "confirmed", status)
            self.assertEqual(bool(self.broken(name, lambda d: d["explain"].update(amounts=[{
                **axes, "display_status": status,
            }]))), status == "confirmed", status)
        for amount in ({"krw": 0}, {"display_status": "confirmed", "krw": 0},
                       {"display_status": "confirmed", "source": source},
                       {"display_status": "data_missing", "source": source},
                       {"display_status": "data_missing", "krw": None}):
            with self.subTest(amount=amount):
                self.assertTrue(self.broken(name, lambda d: d["explain"].update(amounts=[{**axes, **amount}])))

    def test_data_missing_parent_rejects_a_numeric_amount_even_if_marked_confirmed(self):
        for name, parent, owner in (
            ("CoverageDetail.fixture.json", lambda d: d["layers"][0]["lines"][0], lambda d: d["layers"][0]["lines"][0]),
            ("CompareView.fixture.json", lambda d: d["axes"][0]["per_column"][0], lambda d: d["axes"][0]["per_column"][0]),
            ("ScenarioResult.evaluated.fixture.json", lambda d: d, lambda d: d["explain"]),
        ):
            def with_amount(d, amount):
                parent(d)["display_status"] = "data_missing"
                owner(d)["amounts"] = [{"evidence_kind": "terms", "applicability": "applies", **amount}]
            with self.subTest(name=name):
                self.assertTrue(any("krw: forbidden" in error for error in self.broken(name, lambda d: with_amount(d, {
                    "display_status": "confirmed", "krw": 0, "source": "scenario:fixture",
                }))))
                self.assertFalse(self.broken(name, lambda d: with_amount(d, {"display_status": "data_missing"})))

    def test_plan_diff_requires_typed_nonempty_coverage_and_evidence_refs(self):
        name = "PlanView.fixture.json"
        item = lambda d: d["diff"]["groups"][0]["items"][1]  # Exclusions need evidence without a monetary amount.
        for key, bad in (("coverage_refs", "cov:latest"), ("refs", "unresolved")):
            self.assertTrue(self.broken(name, lambda d: item(d).pop(key)))
            self.assertTrue(self.broken(name, lambda d: item(d).update({key: []})))
            self.assertTrue(self.broken(name, lambda d: item(d).update({key: [bad]})))

    def test_plan_diff_grouping_matches_all_vocabulary_types(self):
        name = "PlanView.fixture.json"
        axes = {axis["id"]: axis["values"] for axis in sm.load_vocab()["axes"]}
        for entry in axes["diff_type"]:
            for group in axes["diff_group"]:
                with self.subTest(diff_type=entry["code"], group=group["code"]):
                    def classify(doc):
                        result = doc["diff"]["groups"][0]
                        result["group"] = group["code"]
                        item = result["items"][1]
                        item["diff_type"] = entry["code"]
                        result["items"] = [item]

                    self.assertEqual(bool(self.broken(name, classify)), entry["group"] != group["code"])

    def test_unknown_and_incomparable_diffs_reject_known_amounts(self):
        name = "PlanView.fixture.json"
        for diff_type in ("unknown", "price_basis_diff"):
            def set_amounts(doc, amounts):
                group = doc["diff"]["groups"][0]
                group["group"] = "cost_and_unknown"
                group["items"] = [group["items"][0]]
                group["items"][0].update(diff_type=diff_type, amounts=[
                    {"evidence_kind": "terms", "applicability": "applies", **amount} for amount in amounts
                ])

            with self.subTest(diff_type=diff_type):
                for krw in (0, 1_000_000):
                    self.assertIn("$.diff.groups[0].items[0].amounts[0].krw: forbidden in this state",
                                  self.broken(name, lambda d: set_amounts(d, [{
                                      "display_status": "confirmed", "krw": krw, "source": "scenario:fixture",
                                  }])))
                for amounts in ([], [{"display_status": "data_missing"}]):
                    self.assertFalse(self.broken(name, lambda d: set_amounts(d, amounts)))

    def test_plan_budget_and_current_payment_require_integer_krw(self):
        name = "PlanView.fixture.json"
        for key in ("value_krw", "min_krw", "max_krw", "step_krw"):
            self.assertTrue(self.broken(name, lambda d: d["budget"].pop(key)))
            self.assertTrue(self.broken(name, lambda d: d["budget"].update({key: 5.5})))
        self.assertTrue(self.broken(name, lambda d: d["budget"]["current_paid"].pop("krw")))
        self.assertTrue(self.broken(name, lambda d: d["budget"]["current_paid"].update(krw=5.5)))

    def test_budget_and_current_payment_reject_display_fields(self):
        name = "PlanView.fixture.json"
        for key in ("value_man", "min_man", "max_man", "step_man"):
            self.assertIn(f"$.budget.{key}: forbidden in this state",
                          self.broken(name, lambda d: d["budget"].update({key: 0})))
        self.assertIn("$.budget.current_paid.man: forbidden in this state",
                      self.broken(name, lambda d: d["budget"]["current_paid"].update(man=0)))

    def test_plan_price_line_requires_priced_or_unavailable_shape(self):
        name = "PlanView.fixture.json"
        self.assertTrue(self.broken(name, lambda d: d["groups"][0].update(price_line={})))
        for key in ("basis", "as_of", "krw", "premium_observation_ids"):
            self.assertTrue(self.broken(name, lambda d: d["groups"][0]["price_line"].pop(key)))
        for bad in ([], [1, 2, 3], [20.5], [-1]):
            self.assertTrue(self.broken(name, lambda d: d["groups"][0]["price_line"].update(krw=bad)))
        self.assertTrue(self.broken(name, lambda d: d["groups"][0]["price_line"].update(price_unavailable_reason="unqueried")))
        self.assertTrue(self.broken(name, lambda d: d["groups"][1]["price_line"].pop("price_unavailable_reason")))
        for key in ("krw", "man", "premium_observation_ids"):
            self.assertTrue(self.broken(name, lambda d: d["groups"][1]["price_line"].update({key: [0]})))

    def test_confirmed_zero_price_requires_candidates_and_observations(self):
        name = "PlanView.fixture.json"

        def zero_price(doc):
            price = doc["groups"][0]["price_line"]
            price["krw"] = [0]
            price["premium_observation_ids"] = price["premium_observation_ids"][:1]
            return price

        self.assertTrue(self.broken(name, lambda d: zero_price(d).pop("candidates")))
        for count in (0, -1):
            self.assertIn("$.groups[0].price_line.candidates: below minimum",
                          self.broken(name, lambda d: zero_price(d).update(candidates=count)))
        for refs in ([], ["premium:malformed"], ["a:01ARZ3NDEKTSV4RRFFQ69G5FAV"]):
            self.assertTrue(any("premium_observation_ids" in error for error in
                                self.broken(name, lambda d: zero_price(d).update(premium_observation_ids=refs))))
        self.assertFalse(self.broken(name, lambda d: zero_price(d).update(candidates=1)))
        self.assertFalse(self.broken(name, lambda d: d["groups"][1]["price_line"].update(candidates=0)))

    def test_price_range_requires_distinct_observations_and_enough_candidates(self):
        name = "PlanView.fixture.json"
        first, second = self.docs[name]["groups"][0]["price_line"]["premium_observation_ids"]
        for changes, invalid_field in (
            ({"candidates": 1}, "candidates"),
            ({"premium_observation_ids": [first]}, "premium_observation_ids"),
            ({"premium_observation_ids": [first, first]}, "premium_observation_ids"),
            ({"premium_observation_ids": [first, "premium:malformed"]}, "premium_observation_ids"),
            ({"premium_observation_ids": [first, second, "premium:01H8XGJWBWBAQ4Z4RN3XPQ3BDX"]}, "premium_observation_ids"),
            ({"krw": [0]}, "premium_observation_ids"),
        ):
            with self.subTest(changes=changes):
                errors = self.broken(name, lambda d: d["groups"][0]["price_line"].update(changes))
                self.assertTrue(any(invalid_field in error for error in errors), errors)

        self.assertFalse(self.broken(name, lambda d: d["groups"][0]["price_line"].update(
            candidates=2, krw=[30_000, 21_049], premium_observation_ids=[second, first],
        )))

    def test_price_fixture_links_each_amount_to_its_own_candidate_observation(self):
        plan = self.docs["PlanView.fixture.json"]
        price = plan["groups"][0]["price_line"]
        observations = {doc["id"]: doc for name, doc in self.docs.items()
                        if name.startswith("PremiumObservation.plan_")}
        endpoints = [observations[ref] for ref in price["premium_observation_ids"]]
        self.assertEqual([obs["raw_amount"] for obs in endpoints], price["krw"])
        self.assertEqual(len({obs["product_ref"] for obs in endpoints}), 2)
        self.assertTrue(all(obs["price_basis"] == price["basis"] for obs in endpoints))
        self.assertTrue(all(obs["source_as_of"] == price["as_of"] for obs in endpoints))
        self.assertTrue(all(obs["comparison_basis_id"] == plan["comparison_basis_id"] for obs in endpoints))

    def test_plan_price_has_a_single_source_for_display_and_sorting(self):
        name = "PlanView.fixture.json"

        def set_price(doc, **fields):
            doc["groups"][0]["price_line"].update(fields)

        for fields in (
            {"krw": [21_049], "man": [0]},
            {"krw": [21_049, 21_050], "man": [2.1049, 2.1]},
            {"krw": [21_049], "man": None},
        ):
            with self.subTest(fields=fields):
                errors = self.broken(name, lambda d: set_price(d, **fields))
                self.assertIn("$.groups[0].price_line.man: forbidden in this state", errors)

        for values in ([21_049, 21_050], [21_050, 21_049]):
            self.assertFalse(self.broken(name, lambda d: set_price(d, krw=values)))

    def test_plan_krw_limit_preserves_adjacent_whole_won(self):
        name = "PlanView.fixture.json"
        maximum = 9_007_199_254_740_991
        self.assertFalse(self.broken(name, lambda d: d["budget"].update(value_krw=maximum)))
        self.assertIn("$.budget.value_krw: above maximum",
                      self.broken(name, lambda d: d["budget"].update(value_krw=maximum + 1)))
        self.assertFalse(self.broken(
            name, lambda d: d["groups"][0]["price_line"].update(krw=[maximum - 1, maximum])))
        self.assertEqual(self.broken(
            name, lambda d: d["groups"][0]["price_line"].update(krw=[maximum + 1, maximum + 2])),
            ["$.groups[0].price_line.krw[0]: above maximum", "$.groups[0].price_line.krw[1]: above maximum"])

    def test_unknown_states_are_not_silently_accepted(self):
        n = "PlanView.fixture.json"
        self.assertTrue(self.broken(n, lambda d: d["groups"][0].update(plan_action="maybe")))
        self.assertTrue(self.broken(n, lambda d: d["groups"][0]["price_line"].update(price_unavailable_reason="because")))

    def test_pending_axes_are_closed_by_pattern_not_open_text(self):
        n = "NeedResult.fixture.json"
        self.assertTrue(self.broken(n, lambda d: d.update(verdict="Has Spaces")))
        n = "ErrorResponse.fixture.json"
        self.assertTrue(self.broken(n, lambda d: d.update(code="ONJ-XX-V-001")))
        self.assertTrue(self.broken(n, lambda d: d.update(error_class="v")))


if __name__ == "__main__":
    unittest.main()
