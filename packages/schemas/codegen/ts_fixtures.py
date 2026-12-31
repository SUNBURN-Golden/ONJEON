#!/usr/bin/env python3
"""Write fixtures_check.ts into a scratch copy of generated/ts: every fixture as a typed constant.

  python3 -I ts_fixtures.py <scratch ts dir>

`tsc` then proves the generated interfaces accept real documents (excess-property and
enum-literal checks apply), and that an unknown vocabulary value is a type error
(`@ts-expect-error` fails the build if it is not).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import schema_model as sm  # noqa: E402
from emit_ts import IMMUTABLE_STRUCTS  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "tests" / "fixtures"


def ts_value(value, t, model, parsers):
    """Render literals while constructing checked IDs through the target client's parsers."""
    if value is None:
        return "null"
    if t.identifier_type in parsers:
        return f"{parsers[t.identifier_type]}({json.dumps(value, ensure_ascii=False)})"
    if t.kind == "ref":
        fields = {f.name: f.type for f in model.structs[t.name].fields}
        obj = "{" + ", ".join(
            f"{json.dumps(key)}: {ts_value(item, fields.get(key, sm.Type('any')), model, parsers)}"
            for key, item in value.items()
        ) + "}"
        return f"{parsers[t.name]}({obj})" if t.name in parsers else obj
    if t.kind == "array":
        return "[" + ", ".join(ts_value(item, t.item, model, parsers) for item in value) + "]"
    if t.kind == "map":
        return "{" + ", ".join(
            f"{json.dumps(key)}: {ts_value(item, t.item, model, parsers)}"
            for key, item in value.items()
        ) + "}"
    return json.dumps(value, ensure_ascii=False)


def main(out_dir: str) -> int:
    out = Path(out_dir)
    names = sorted(p for p in FIXTURES.glob("*.fixture.json"))
    types = sorted({p.name.split(".")[0] for p in names})
    model = sm.build_model()
    parsers = {name: f"parse{name}" for name in sorted(model.identifier_patterns.keys() | IMMUTABLE_STRUCTS)}
    types += ["ReleaseMembers", "ViewLine"]
    lines = [f'import type {{ {", ".join(types)} }} from "./types";',
             f'import {{ {", ".join(parsers.values())} }} from "./parsers";', ""]
    for n, p in enumerate(names):
        t = p.name.split(".")[0]
        value = ts_value(json.loads(p.read_text(encoding="utf-8")), sm.Type("ref", name=t), model, parsers)
        lines.append(f"export const f{n}: {t} = {value};")
    base = json.loads((FIXTURES / "Assertion.relation.fixture.json").read_text(encoding="utf-8"))
    bad = dict(base, criticality="c9")
    lines += ["", "// @ts-expect-error unknown vocabulary value must not type-check",
              f"export const badEnum: Assertion = {json.dumps(bad, ensure_ascii=False)};"]
    missing = {k: v for k, v in base.items() if k != "evidence"}
    lines += ["", "// @ts-expect-error missing required field must not type-check",
              f"export const badMissing: Assertion = {json.dumps(missing, ensure_ascii=False)};", ""]
    for shape, field in (
        ("payable", "kind"),
        ("payable", "effect"),
        ("undetermined", "conditional_effect"),
    ):
        evaluation = json.loads((FIXTURES / f"EvaluationResult.{shape}.fixture.json").read_text(encoding="utf-8"))
        evaluation["contract_effect"][field] = "cancelled"
        lines += [f"// @ts-expect-error unknown contract_effect.{field} must not type-check",
                  f"export const bad_{field}: EvaluationResult = {json.dumps(evaluation, ensure_ascii=False)};"]
    snapshot = json.loads((FIXTURES / "ContractSnapshot.fixture.json").read_text(encoding="utf-8"))
    lines += [f"export const health: ContractSnapshot = {json.dumps(dict(snapshot, sensitivity='private_health'))};"]
    for label in ("public_product", "genetic_private"):
        lines += ["// @ts-expect-error this vocabulary value is outside the snapshot sensitivity subset",
                  f"export const {label}: ContractSnapshot = {json.dumps(dict(snapshot, sensitivity=label))};"]
    detail = json.loads((FIXTURES / "CoverageDetail.fixture.json").read_text(encoding="utf-8"))
    detail["layers"][1]["lines"][0]["dependency"]["excluded_contracts"] = [snapshot["id"]]
    lines += ["// @ts-expect-error public coverage cannot carry excluded contracts",
              f"export const detailWithPrivateIds: CoverageDetail = {json.dumps(detail, ensure_ascii=False)};", ""]
    lines += [
        "export function checkMemberTypes(manifest: ReleaseManifest) {",
        "  // @ts-expect-error a parsed member array is readonly",
        '  manifest.members.nodes[0] = parsePublicIdentifier("node:other");',
        "  // @ts-expect-error a raw ID cannot be used to construct a member array",
        '  const badIds: ReleaseManifest["members"]["nodes"] = ["person:synthetic"];',
        "  // @ts-expect-error a raw ID cannot be used to construct a criteria reference",
        '  const badCriteria: ReleaseManifest["members"]["criteria_release_ref"] = "person:synthetic";',
        '  const nodes = [parsePublicIdentifier("node:valid")];',
        "  const alias: string[] = nodes;",
        '  alias.push("person:synthetic");',
        "  const mutableMembers = { ...manifest.members, nodes };",
        "  // @ts-expect-error mutable arrays cannot enter a typed manifest via an object literal",
        "  const badMembers: ReleaseMembers = mutableMembers;",
        "  // @ts-expect-error a spread of a manifest cannot substitute unchecked members",
        "  const constructed: ReleaseManifest = { ...manifest, members: mutableMembers };",
        "  // @ts-expect-error only a parsed manifest may be used at the public boundary",
        "  const mutableManifest: ReleaseManifest = { ...manifest };",
        "  return [badIds, badCriteria, badMembers, constructed, mutableManifest];",
        "}",
        "export function checkPublicTypes(personal: ScenarioResult, need: NeedResult, coverage: CoverageDetail) {",
        "  const personalLine = { ...coverage.layers[0].lines[0], dependency: personal.dependency };",
        '  // @ts-expect-error readonly lines cannot be aliased as an array with a wider element type',
        '  const lines: Omit<ViewLine, "dependency">[] = coverage.layers[0].lines;',
        "  lines.push(personalLine);",
        "  // @ts-expect-error an existing line with a personal dependency cannot become a public line",
        "  const publicLine: ViewLine = personalLine;",
        "  // @ts-expect-error a coverage detail cannot contain a line with a personal dependency",
        "  const publicCoverage: CoverageDetail = { ...coverage, layers: [{ ...coverage.layers[0], lines: [personalLine] }] };",
        "  // @ts-expect-error an existing personal scenario may carry a dependency",
        "  const publicScenario: PublicScenarioResult = personal;",
        "  // @ts-expect-error an existing personal need assessment may carry personal dependencies",
        "  const publicNeed: PublicNeedResult = { ...need, ...publicNeedFields(need) };",
        "  return [publicLine, publicCoverage, publicScenario, publicNeed];",
        "}",
        "export function checkPublicEvaluationTypes(scenario: PublicScenarioResult) {",
        '  const issue = parsePublicCalculationIssue({ code: "zero_denominator", path: "amount.then" });',
        "  if (!scenario.evaluation) return issue;",
        "  // @ts-expect-error a parsed trace array cannot be widened to a mutable array",
        '  const trace: { result: string }[] = scenario.evaluation.trace;',
        '  trace.push({ result: "contract:synthetic" });',
        "  return issue;",
        "}",
        "export function checkPremiumReferences() {",
        '  // @ts-expect-error a raw private identifier cannot become a product reference',
        '  const product: PremiumObservation["product_ref"] = "contract:synthetic";',
        '  // @ts-expect-error a raw private identifier cannot become a comparison basis',
        '  const basis: PremiumObservation["comparison_basis_id"] = "person:synthetic";',
        '  // @ts-expect-error a raw private identifier cannot become a condition source',
        '  const sources: PremiumObservation["condition_sources"] = { age: "upload:synthetic" };',
        "  return [product, basis, sources];",
        "}",
        "function publicNeedFields(need: NeedResult) {",
        '  return { id: parsePublicIdentifier(need.id), reasons: [], dependency: undefined };',
        "}",
    ]
    (out / "fixtures_check.ts").write_text("\n".join(lines), encoding="utf-8")
    cfg = json.loads((out / "tsconfig.json").read_text(encoding="utf-8"))
    cfg["files"].append("fixtures_check.ts")
    (out / "tsconfig.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
