// Run by build_check.sh against the compiled public entry point.
"use strict";

const assert = require("node:assert/strict");
const { readdirSync, readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const [, , entryPoint, fixtures, vocabulary] = process.argv;
const contracts = require(entryPoint);
const { parseAssertion, parsePlanView, parsePremiumObservation, parseScenarioResult } = contracts;

function readFixture(name) {
  return JSON.parse(readFileSync(join(fixtures, `${name}.fixture.json`), "utf8"));
}

function rejects(parse, input, message) {
  assert.throws(() => parse(input), { name: "TypeError", message });
}

for (const file of readdirSync(fixtures).filter((file) => file.endsWith(".fixture.json")).sort()) {
  test(`decode ${file}`, () => {
    const type = file.split(".")[0];
    const input = JSON.parse(readFileSync(join(fixtures, file), "utf8"));
    assert.deepStrictEqual(contracts[`parse${type}`](input), input);
  });
}

test("all vocabulary metadata matches the registry and cannot change wire decoding", () => {
  const { axes } = JSON.parse(readFileSync(vocabulary, "utf8"));
  for (const axis of axes) {
    const name = axis.id.split("_").map(word => word[0].toUpperCase() + word.slice(1)).join("");
    const metadata = contracts[`${name}Metadata`];
    const parse = contracts[`parse${name}`];
    assert.deepStrictEqual(Object.keys(metadata), axis.values.map(value => value.code), axis.id);
    const hasMapsTo = axis.values.some(value => "maps_to" in value);
    for (const value of axis.values) {
      const label = `${axis.id}.${value.code}`;
      const expected = { screenKo: value.screen_ko, deprecatedAliases: value.deprecated_aliases };
      if (hasMapsTo) expected.mapsTo = value.maps_to ?? null;
      if (axis.id === "diff_type") expected.group = value.group;
      assert.deepStrictEqual(metadata[value.code], expected, label);
      assert.equal(parse(value.code), value.code, label);
      for (const alias of value.deprecated_aliases) {
        assert.throws(() => parse(alias), /unknown /, `${label} accepted ${alias}`);
      }
    }
  }
});

test("snapshots accept only the private subset of sensitivity", () => {
  const snapshot = readFixture("ContractSnapshot");
  for (const sensitivity of ["private_policy", "private_health"]) {
    const input = { ...snapshot, sensitivity };
    assert.deepStrictEqual(contracts.parseContractSnapshot(input), input);
  }
  for (const sensitivity of ["public_product", "genetic_private"]) {
    assert.equal(contracts.parseSensitivity(sensitivity), sensitivity);
    rejects(contracts.parseContractSnapshot, { ...snapshot, sensitivity },
      "ContractSnapshot.sensitivity: unknown vocabulary value");
  }
});

test("two-plan comparison reads the screen text from the change group", () => {
  const { DiffGroupMetadata, DiffTypeMetadata } = contracts;
  const plan = parsePlanView(readFixture("PlanView"));
  const diffGroup = plan.diff.groups[0];
  const diff = DiffTypeMetadata[diffGroup.items[0].diff_type];
  assert.equal(diff.screenKo, null);
  assert.equal(diff.group, diffGroup.group);
  assert.equal(DiffGroupMetadata[diff.group].screenKo, "줄어드는 것");
});

test("plan decoder requires exact won, price status and two-plan comparison references", () => {
  const plan = readFixture("PlanView");
  const item = plan.diff.groups[0].items[0];
  for (const [object, key, path] of [
    [plan.budget, "value_krw", "budget.value_krw"],
    [plan.groups[0].price_line, "display_status", "groups[0].price_line.display_status"],
    [item, "coverage_refs", "diff.groups[0].items[0].coverage_refs"],
    [item, "refs", "diff.groups[0].items[0].refs"],
    [item.amounts[0], "display_status", "diff.groups[0].items[0].amounts[0].display_status"],
  ]) {
    const value = object[key];
    delete object[key];
    rejects(parsePlanView, plan, `PlanView.${path}: missing required field`);
    object[key] = value;
  }
  plan.groups[0].price_line.krw[0] = 21049.5;
  rejects(parsePlanView, plan, "PlanView.groups[0].price_line.krw[0]: expected an integer");
});

test("plan decoder preserves adjacent whole-won amounts through the safe-integer boundary", () => {
  const plan = readFixture("PlanView");
  const price = plan.groups[0].price_line;
  const maximum = Number.MAX_SAFE_INTEGER;
  plan.budget.value_krw = maximum;
  price.krw = JSON.parse("[9007199254740990,9007199254740991]");
  assert.deepStrictEqual(parsePlanView(plan), plan);
  assert.equal(parsePlanView(plan).groups[0].price_line.krw[1] - price.krw[0], 1);

  price.krw = JSON.parse("[9007199254740992,9007199254740993]");
  rejects(parsePlanView, plan, "PlanView.groups[0].price_line.krw[0]: integer outside the allowed range");
  price.krw = [maximum - 1, maximum];
  plan.budget.value_krw = maximum + 1;
  rejects(parsePlanView, plan, "PlanView.budget.value_krw: integer outside the allowed range");
});

test("amount and comparison evidence axes are required and summary stays unverified", () => {
  const amount = readFixture("CoverageDetail").layers[1].lines[0].amounts[0];
  const cell = readFixture("CompareView").axes[0].per_column[0];
  for (const [name, parse, valid] of [
    ["Amount", contracts.parseAmount, amount],
    ["CompareCell", contracts.parseCompareCell, cell],
  ]) {
    assert.deepStrictEqual(parse(valid), valid);
    for (const axis of ["evidence_kind", "applicability"]) {
      const missing = { ...valid };
      delete missing[axis];
      rejects(parse, missing, `${name}.${axis}: missing required field`);
      rejects(parse, { ...valid, [axis]: "invented" }, `${name}.${axis}: unknown vocabulary value`);
    }
    rejects(parse, { ...valid, evidence_kind: "summary" }, `${name}.applicability: invalid format`);
  }
});

test("decoders distinguish a confirmed zero from an unknown amount", () => {
  const { parseAmount, parseCompareView, parseCoverageDetail } = contracts;
  const zero = { display_status: "confirmed", krw: 0, source: "scenario:fixture",
    evidence_kind: "terms", applicability: "applies" };
  const unknown = { display_status: "data_missing", evidence_kind: "summary", applicability: "unverified" };
  assert.deepStrictEqual(parseAmount(zero), zero);
  assert.deepStrictEqual(parseAmount(unknown), unknown);
  rejects(parseAmount, { ...zero, ...unknown }, "Amount.krw: forbidden in this state");
  rejects(parseAmount, { ...unknown, display_status: "confirmed" }, "Amount.krw: missing required field");

  const coverage = readFixture("CoverageDetail");
  const comparison = readFixture("CompareView");
  const scenario = readFixture("ScenarioResult.evaluated");
  for (const [parse, doc, parent, owner, path] of [
    [parseCoverageDetail, coverage, coverage.layers[0].lines[0], coverage.layers[0].lines[0],
      "CoverageDetail.layers[0].lines[0].amounts[0]"],
    [parseCompareView, comparison, comparison.axes[0].per_column[0], comparison.axes[0].per_column[0],
      "CompareView.axes[0].per_column[0].amounts[0]"],
    [parseScenarioResult, scenario, scenario, scenario.explain, "ScenarioResult.explain.amounts[0]"],
  ]) {
    parent.display_status = "data_missing";
    owner.amounts = [zero];
    rejects(parse, doc, `${path}.krw: forbidden in this state`);
    owner.amounts = [unknown];
    assert.deepStrictEqual(parse(doc), doc);
  }
});

test("decoders reject empty evidence and incomplete price lines", () => {
  const coverage = readFixture("CoverageDetail");
  coverage.layers[0].lines[0].refs = [];
  rejects(contracts.parseCoverageDetail, coverage, "CoverageDetail.layers[0].lines[0].refs: invalid array length");
  const plan = readFixture("PlanView");
  const item = plan.diff.groups[0].items[1];
  for (const [key, malformed] of [["coverage_refs", "cov:latest"], ["refs", "unresolved"]]) {
    const value = item[key];
    item[key] = [];
    rejects(parsePlanView, plan, `PlanView.diff.groups[0].items[1].${key}: invalid array length`);
    item[key] = [malformed];
    rejects(parsePlanView, plan, `PlanView.diff.groups[0].items[1].${key}[0]: invalid format`);
    item[key] = value;
  }
  const confirmed = plan.groups[0].price_line;
  const unavailable = plan.groups[1].price_line;
  for (const [price, key, path] of [
    [confirmed, "krw", "groups[0].price_line.krw"],
    [confirmed, "as_of", "groups[0].price_line.as_of"],
    [confirmed, "basis", "groups[0].price_line.basis"],
    [unavailable, "price_unavailable_reason", "groups[1].price_line.price_unavailable_reason"],
  ]) {
    const value = price[key];
    delete price[key];
    rejects(parsePlanView, plan, `PlanView.${path}: missing required field`);
    price[key] = value;
  }
  unavailable.krw = [0];
  rejects(parsePlanView, plan, "PlanView.groups[1].price_line.krw: forbidden in this state");
});

test("confirmed prices derive their display bounds from whole won alone", () => {
  const plan = readFixture("PlanView");
  const price = plan.groups[0].price_line;
  for (const [krw, man] of [
    [[21049], [0]],
    [[21049, 21050], [2.1049, 2.1]],
    [[21049], null],
  ]) {
    Object.assign(price, { krw, man });
    rejects(parsePlanView, plan, "PlanView.groups[0].price_line.man: forbidden in this state");
  }
  delete price.man;
  for (const krw of [[21049, 21050], [21050, 21049]]) {
    price.krw = krw;
    const decoded = parsePlanView(plan).groups[0].price_line;
    assert.deepStrictEqual(decoded.krw, krw);
    assert.deepStrictEqual([Math.min(...decoded.krw), Math.max(...decoded.krw)], [21049, 21050]);
  }
  plan.groups[1].price_line.man = [0];
  rejects(parsePlanView, plan, "PlanView.groups[1].price_line.man: forbidden in this state");
});

test("budget and current payment reject duplicate display values", () => {
  const plan = readFixture("PlanView");
  const { budget } = plan;
  for (const key of ["value_man", "min_man", "max_man", "step_man"]) {
    budget[key] = 0;
    rejects(parsePlanView, plan, `PlanView.budget.${key}: forbidden in this state`);
    delete budget[key];
  }
  budget.current_paid.man = 0;
  rejects(parsePlanView, plan, "PlanView.budget.current_paid.man: forbidden in this state");
  delete budget.current_paid.man;
  const decoded = parsePlanView(plan).budget;
  assert.equal(decoded.value_krw / 10_000, 15);
  assert.equal(decoded.current_paid.krw / 10_000, 12);
});

test("confirmed zero prices require a positive count and premium observation evidence", () => {
  const plan = readFixture("PlanView");
  const price = plan.groups[0].price_line;
  const [ref] = price.premium_observation_ids;
  price.krw = [0];
  price.premium_observation_ids = [ref];
  delete price.candidates;
  rejects(parsePlanView, plan, "PlanView.groups[0].price_line.candidates: missing required field");
  price.candidates = 0;
  rejects(parsePlanView, plan, "PlanView.groups[0].price_line.candidates: below minimum");
  price.candidates = 1;
  price.premium_observation_ids = [];
  rejects(parsePlanView, plan, "PlanView.groups[0].price_line.premium_observation_ids: invalid array length");
  price.premium_observation_ids = ["premium:malformed"];
  rejects(parsePlanView, plan, "PlanView.groups[0].price_line.premium_observation_ids[0]: invalid format");
  price.premium_observation_ids = [ref];
  plan.groups[1].price_line.candidates = 0;
  assert.deepStrictEqual(parsePlanView(plan), plan);
});

test("each range endpoint has a distinct observation and candidate", () => {
  const { parsePriceLine } = contracts;
  const plan = readFixture("PlanView");
  const price = plan.groups[0].price_line;
  const [first, second] = price.premium_observation_ids;
  rejects(parsePriceLine, { ...price, candidates: 1 }, "PriceLine.candidates: below minimum");
  for (const [observations, error] of [
    [[first], ": invalid array length"],
    [[first, first], ": duplicate items"],
    [[first, "premium:malformed"], "[1]: invalid format"],
    [[first, second, "premium:01H8XGJWBWBAQ4Z4RN3XPQ3BDX"], ": invalid array length"],
  ]) {
    rejects(parsePriceLine, { ...price, premium_observation_ids: observations },
      `PriceLine.premium_observation_ids${error}`);
  }
  rejects(parsePriceLine, { ...price, krw: [0] }, "PriceLine.premium_observation_ids: invalid array length");
  const unavailable = plan.groups[1].price_line;
  rejects(parsePriceLine, { ...unavailable, premium_observation_ids: [first] },
    "PriceLine.premium_observation_ids: forbidden in this state");
  const reversed = { ...price, candidates: 2, krw: [...price.krw].reverse(), premium_observation_ids: [second, first] };
  assert.deepStrictEqual(parsePriceLine(reversed), reversed);
});

test("diff groups match every vocabulary classification", () => {
  const { DiffGroup, DiffTypeMetadata, parsePlanDiff } = contracts;
  const item = readFixture("PlanView").diff.groups[0].items[1];
  for (const [diff_type, { group: expected }] of Object.entries(DiffTypeMetadata)) {
    for (const group of DiffGroup) {
      const diff = { groups: [{ group, items: [{ ...item, diff_type }] }] };
      if (group === expected) {
        assert.deepStrictEqual(parsePlanDiff(diff), diff);
      } else {
        rejects(parsePlanDiff, diff, "PlanDiff.groups[0].items[0].diff_type: invalid format");
      }
    }
  }
});

test("unknown and incomparable differences allow placeholders and forbid confirmed money", () => {
  const plan = readFixture("PlanView");
  const group = plan.diff.groups[0];
  const item = group.items[0];
  group.group = "cost_and_unknown";
  group.items = [item];
  for (const diffType of ["unknown", "price_basis_diff"]) {
    item.diff_type = diffType;
    for (const krw of [0, 1_000_000]) {
      item.amounts = [{ display_status: "confirmed", krw, source: "scenario:fixture",
        evidence_kind: "terms", applicability: "applies" }];
      rejects(contracts.parsePlanDiff, plan.diff, "PlanDiff.groups[0].items[0].amounts[0].krw: forbidden in this state");
    }
    for (const amounts of [[], [{ display_status: "data_missing", evidence_kind: "summary", applicability: "unverified" }]]) {
      item.amounts = amounts;
      assert.deepStrictEqual(contracts.parsePlanDiff(plan.diff), plan.diff);
    }
  }
});

test("decode JSON from another realm and validate its nested enums", () => {
  const body = readFileSync(join(fixtures, "Assertion.relation.fixture.json"), "utf8");
  const input = runInNewContext("JSON.parse(body)", { body });
  assert.deepStrictEqual(parseAssertion(input), JSON.parse(body));

  input.evidence[0].role = "future_role";
  rejects(parseAssertion, input, "Assertion.evidence[0].role: unknown vocabulary value");
});

test("reject unknown enums at a document field and inside nested objects and arrays", () => {
  const assertion = readFixture("Assertion.relation");
  rejects(parseAssertion, { ...assertion, criticality: "c9" },
    "Assertion.criticality: unknown vocabulary value");
  assertion.evidence[0].role = "future_role";
  rejects(parseAssertion, assertion, "Assertion.evidence[0].role: unknown vocabulary value");
  const scenario = readFixture("ScenarioResult.evaluated");
  scenario.evaluation.eligibility = "future_eligibility";
  rejects(parseScenarioResult, scenario, "ScenarioResult.evaluation.eligibility: unknown vocabulary value");
});

test("check present optional enum fields", () => {
  const assertion = readFixture("Assertion.value");
  assertion.value.amount_form = "future_amount_form";
  rejects(parseAssertion, assertion, "Assertion.value.amount_form: unknown vocabulary value");
});

test("public coverage strips personal dependencies and personal results keep them", () => {
  const coverage = readFixture("CoverageDetail");
  const scenario = readFixture("ScenarioResult.blocked");
  assert.deepStrictEqual(parseScenarioResult(scenario), scenario);
  scenario.dependency.excluded_contracts = [readFixture("ContractSnapshot").id];
  const input = structuredClone(coverage);
  input.layers[1].lines[0].dependency.excluded_contracts = scenario.dependency.excluded_contracts;
  assert.deepStrictEqual(contracts.parseCoverageDetail(input), coverage);
  assert.deepStrictEqual(contracts.parsePublicScenarioResult(scenario), readFixture("PublicScenarioResult.blocked"));
  const need = readFixture("PublicNeedResult");
  const withExcludedContracts = structuredClone(need);
  withExcludedContracts.dependency.excluded_contracts = scenario.dependency.excluded_contracts;
  assert.deepStrictEqual(contracts.parsePublicNeedResult(withExcludedContracts), need);
});

test("parsed public coverage cannot serialize dependencies added through aliases", () => {
  const input = readFixture("CoverageDetail");
  const coverage = contracts.parseCoverageDetail(input);
  const personal = readFixture("ScenarioResult.blocked");
  const layers = coverage.layers;
  const layer = layers[0];
  const lines = layer.lines;
  const line = lines[0];
  const privateLine = { ...line, dependency: personal.dependency };
  assert.throws(() => lines.push(privateLine), TypeError);
  assert.throws(() => { lines[0] = privateLine; }, TypeError);
  assert.throws(() => { line.dependency = personal.dependency; }, TypeError);
  assert.throws(() => { layer.lines = [privateLine]; }, TypeError);
  assert.throws(() => { layers[0] = { ...layer, lines: [privateLine] }; }, TypeError);
  assert.throws(() => { coverage.layers = []; }, TypeError);
  input.layers[0].lines.push(privateLine);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(coverage)), readFixture("CoverageDetail"));
});

test("public calculations reject private identifiers in nested response fields", () => {
  const privateId = "namespace:ConTract:01ARZ3NDEKTSV4RRFFQ69G5FAV";
  const blocked = readFixture("PublicScenarioResult.blocked");
  blocked.blocked_by[0].held_conclusions[0] = privateId;
  rejects(contracts.parsePublicScenarioResult, blocked,
    "PublicScenarioResult.blocked_by[0].held_conclusions[0]: invalid identifier");
  assert.equal(parseScenarioResult(blocked).blocked_by[0].held_conclusions[0], privateId);

  const evaluated = readFixture("PublicScenarioResult.evaluated");
  evaluated.judgements[0].input_name = privateId;
  rejects(contracts.parsePublicScenarioResult, evaluated,
    "PublicScenarioResult.judgements[0].input_name: invalid identifier");

  const need = readFixture("PublicNeedResult");
  assert.equal(contracts.parsePublicNeedResult(need).reasons[1].request_assumption_key, "monthly_budget");
  need.reasons[1].request_assumption_key = privateId;
  rejects(contracts.parsePublicNeedResult, need,
    "PublicNeedResult.reasons[1].request_assumption_key: invalid identifier");
  need.reasons[1].request_assumption_key = "monthly_budget";
  need.decisive_inputs[0].input = privateId;
  rejects(contracts.parsePublicNeedResult, need,
    "PublicNeedResult.decisive_inputs[0].input: invalid identifier");
});

test("public evaluation rejects private references and trace text, while personal evaluation round-trips", () => {
  const privateId = "context:CoNtRaCt:01ARZ3NDEKTSV4RRFFQ69G5FAV";
  const privateText = `amount check\nresult: ${privateId}`;
  const scenario = readFixture("PublicScenarioResult.evaluated");
  scenario.evaluation.missing_inputs = ["payment_count"];
  scenario.evaluation.amount_issues = [{ code: "zero_denominator", path: "amount.then" }];
  for (const [path, update, message] of [
    ["evidence_refs[0]", e => { e.evidence_refs[0] = privateId; }, "invalid identifier"],
    ["missing_inputs[0]", e => { e.missing_inputs[0] = privateId; }, "invalid identifier"],
    ["amount_issues[0].path", e => { e.amount_issues[0].path = privateId; }, "invalid identifier"],
    ["trace[0].path", e => { e.trace[0].path = privateId; }, "invalid identifier"],
    ["trace[0].op", e => { e.trace[0].op = privateId; }, "invalid identifier"],
    ["trace[0].result", e => { e.trace[0].result = privateText; }, "private identifier in public text"],
  ]) {
    const input = structuredClone(scenario);
    update(input.evaluation);
    rejects(contracts.parsePublicScenarioResult, input, `PublicScenarioResult.evaluation.${path}: ${message}`);
    assert.deepStrictEqual(parseScenarioResult(input), input);
  }
  const parsed = contracts.parsePublicScenarioResult(scenario);
  assert.throws(() => parsed.evaluation.evidence_refs.push(privateId), TypeError);
  assert.throws(() => { parsed.evaluation.trace[0].result = privateText; }, TypeError);
  assert.throws(() => { parsed.evaluation = { ...parsed.evaluation, evidence_refs: [privateId] }; }, TypeError);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(parsed)), scenario);
});

test("public premium references reject private namespaces", () => {
  const premium = readFixture("PremiumObservation.full");
  const privateId = "source:PeRsOn:01ARZ3NDEKTSV4RRFFQ69G5FAV";
  for (const field of ["product_ref", "comparison_basis_id"]) {
    rejects(parsePremiumObservation, { ...premium, [field]: privateId },
      `PremiumObservation.${field}: invalid identifier`);
  }
  rejects(parsePremiumObservation, { ...premium, condition_sources: { age: privateId } },
    'PremiumObservation.condition_sources["age"]: invalid identifier');
  const parsed = parsePremiumObservation(premium);
  const sources = parsed.condition_sources;
  assert.throws(() => { parsed.product_ref = privateId; }, TypeError);
  assert.throws(() => { parsed.comparison_basis_id = privateId; }, TypeError);
  assert.throws(() => { parsed.condition_sources = { age: privateId }; }, TypeError);
  assert.throws(() => { sources.age = privateId; }, TypeError);
  premium.condition_sources.age = privateId;
  assert.deepStrictEqual(JSON.parse(JSON.stringify(parsed)), readFixture("PremiumObservation.full"));
});

test("release member IDs exclude private namespaces", () => {
  const doc = readFixture("ReleaseManifest");
  for (const field of Object.keys(doc.members).filter(key => Array.isArray(doc.members[key]))) {
    for (const namespace of ["contract", "person", "upload", "del", "consent", "assume"]) {
      const input = structuredClone(doc);
      input.members[field] = [`raw:${namespace.toUpperCase()}:01ARZ3NDEKTSV4RRFFQ69G5FAV`];
      rejects(contracts.parseReleaseManifest, input, `ReleaseManifest.members.${field}[0]: invalid identifier`);
    }
  }
  doc.members.nodes = ["model:v1"];
  assert.deepStrictEqual(contracts.parseReleaseManifest(doc), doc);
});

test("release manifest validates the optional criteria reference on parse", () => {
  const doc = readFixture("ReleaseManifest");
  const valid = doc.members.criteria_release_ref;
  for (const invalid of ["person:01ARZ3NDEKTSV4RRFFQ69G5FAV", "crel:20261001-", valid + "\n"]) {
    doc.members.criteria_release_ref = invalid;
    rejects(contracts.parseReleaseManifest, doc, "ReleaseManifest.members.criteria_release_ref: invalid identifier");
  }
  doc.members.criteria_release_ref = valid;
  assert.equal(contracts.parseReleaseManifest(doc).members.criteria_release_ref, valid);
  delete doc.members.criteria_release_ref;
  assert.deepStrictEqual(contracts.parseReleaseManifest(doc), doc);
});

test("constructing a release manifest copies and validates aliased member arrays", () => {
  const input = readFixture("ReleaseManifest");
  const nodes = [contracts.parsePublicIdentifier("node:valid")];
  const alias = nodes;
  const manifest = contracts.parseReleaseManifest({ ...input, members: { ...input.members, nodes } });
  const invalid = "person:01ARZ3NDEKTSV4RRFFQ69G5FAV";
  assert.throws(() => { manifest.members.nodes[0] = invalid; }, TypeError);
  assert.throws(() => { manifest.members.nodes = [invalid]; }, TypeError);
  assert.throws(() => { manifest.members.criteria_release_ref = invalid; }, TypeError);
  assert.throws(() => { manifest.members = { ...manifest.members, nodes: [invalid] }; }, TypeError);
  alias.push(invalid);
  const expected = readFixture("ReleaseManifest");
  expected.members.nodes = ["node:valid"];
  assert.deepStrictEqual(JSON.parse(JSON.stringify(manifest)), expected);
  rejects(contracts.parseReleaseManifest, { ...input, members: { ...input.members, nodes } },
    "ReleaseManifest.members.nodes[1]: invalid identifier");
});

test("public price basis and snapshot sensitivity are scoped", () => {
  const premium = readFixture("PremiumObservation.raw");
  for (const basis of ["contract_observed", "quoted"]) {
    rejects(parsePremiumObservation, { ...premium, price_basis: basis },
      "PremiumObservation.price_basis: unknown vocabulary value");
    assert.equal(contracts.parsePriceBasis(basis), basis);
  }
  const snapshot = readFixture("ContractSnapshot");
  const { parseContractSnapshot } = contracts;
  for (const sensitivity of ["public_product", "genetic_private"]) {
    rejects(parseContractSnapshot, { ...snapshot, sensitivity },
      "ContractSnapshot.sensitivity: unknown vocabulary value");
    assert.equal(contracts.parseSensitivity(sensitivity), sensitivity);
  }
  assert.equal(parseContractSnapshot({ ...snapshot, sensitivity: "private_health" }).sensitivity, "private_health");
  rejects(parseContractSnapshot, { ...snapshot, special_conditions: ["memo"] },
    "ContractSnapshot.special_conditions[0]: expected an object");
  rejects(parseContractSnapshot, { ...snapshot, usage_counters: [{ kind: "claim" }] },
    "ContractSnapshot.usage_counters[0].count: missing required field");
});

test("require keys even for nullable fields and preserve explicit null where allowed", () => {
  const scenario = readFixture("ScenarioResult.evaluated");
  assert.equal(parseScenarioResult(scenario).evaluation.release_id, null);
  delete scenario.evaluation.release_id;
  rejects(parseScenarioResult, scenario, "ScenarioResult.evaluation.release_id: missing required field");
  const assertion = readFixture("Assertion.relation");
  assertion.object = null;
  rejects(parseAssertion, assertion, "Assertion.object: expected a string");
});

test("reject missing keys, wrong scalar types and wrong container shapes", () => {
  const assertion = readFixture("Assertion.relation");
  const { evidence, ...missingEvidence } = assertion;
  rejects(parseAssertion, missingEvidence, "Assertion.evidence: missing required field");
  rejects(parseAssertion, { ...assertion, evidence: evidence[0] }, "Assertion.evidence: expected an array");
  rejects(parseAssertion, [], "Assertion: expected an object");
  rejects(parseAssertion, Object.create(assertion), "Assertion: expected a plain object");
  const customPrototype = Object.assign(Object.create(null), { constructor: Object });
  rejects(parseAssertion, Object.assign(Object.create(customPrototype), assertion),
    "Assertion: expected a plain object");
  const foreignInstance = runInNewContext("Object.assign(new (class {})(), assertion)", { assertion });
  rejects(parseAssertion, foreignInstance, "Assertion: expected a plain object");

  const premium = readFixture("PremiumObservation.full");
  rejects(parsePremiumObservation, { ...premium, raw_amount: 1.5 },
    "PremiumObservation.raw_amount: expected an integer");
  rejects(parsePremiumObservation, { ...premium, comparison_eligible: "false" },
    "PremiumObservation.comparison_eligible: expected a boolean");
  rejects(parsePremiumObservation, { ...premium, conditions: [] },
    "PremiumObservation.conditions: expected an object");
  rejects(parsePremiumObservation, { ...premium, conditions: { age: 40 } },
    'PremiumObservation.conditions["age"]: expected a string');

});

test("ignore unknown struct fields and preserve open map keys", () => {
  const assertion = readFixture("Assertion.relation");
  const input = {
    ...assertion,
    future_field: "future_value",
    evidence: [{ ...assertion.evidence[0], future_field: "future_value" }],
  };
  assert.deepStrictEqual(parseAssertion(input), assertion);
  assert.equal(input.evidence[0].future_field, "future_value");
  assert.equal(Object.hasOwn(parseAssertion(input), "value"), false);

  const premium = readFixture("PremiumObservation.full");
  premium.conditions = JSON.parse('{"age":"40","__proto__":"dimension"}');
  assert.deepStrictEqual(parsePremiumObservation(premium), premium);
});
