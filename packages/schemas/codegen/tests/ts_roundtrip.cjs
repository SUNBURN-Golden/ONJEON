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

test("two-plan comparison reads the screen text from the change group", () => {
  const { DiffGroupMetadata, DiffTypeMetadata } = contracts;
  const plan = parsePlanView(readFixture("PlanView"));
  const diffGroup = plan.diff.groups[0];
  const diff = DiffTypeMetadata[diffGroup.items[0].diff_type];
  assert.equal(diff.screenKo, null);
  assert.equal(diff.group, diffGroup.group);
  assert.equal(DiffGroupMetadata[diff.group].screenKo, "줄어드는 것");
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
  assert.ok(parseScenarioResult(scenario).dependency.excluded_contracts.length);
  const input = structuredClone(coverage);
  input.layers[0].lines[0].dependency = scenario.dependency;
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

  const plan = readFixture("PlanView");
  plan.budget.value_man = Infinity;
  rejects(parsePlanView, plan, "PlanView.budget.value_man: expected a finite number");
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
