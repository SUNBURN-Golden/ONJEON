// Exercise the generated API and shared contract entry points with untyped JSON.
const assert = require("node:assert/strict");
const { readdirSync, readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");

const [, , runtimeDir, fixtures] = process.argv;
const api = require(join(runtimeDir, "ts-api", "index.js"));
const contracts = require(join(runtimeDir, "ts", "index.js"));
const skeleton = require(join(runtimeDir, "ts-api", "skeleton.js"));
const { parseEvaluationResponse, parseListProductsQuery, parseProductListResponse, parseReleaseListResponse } = api;

function readFixture(file) {
  return JSON.parse(readFileSync(join(fixtures, file), "utf8"));
}

function rejects(parse, input, message) {
  assert.throws(() => parse(input), { name: "TypeError", message });
}

for (const file of readdirSync(fixtures).filter((file) => file.endsWith(".fixture.json")).sort()) {
  test(`decode API fixture ${file}`, () => {
    const type = file.split(".")[0];
    const input = readFixture(file);
    assert.deepStrictEqual(api[`parse${type}`](input), input);
  });
}

test("reject unknown vocabulary values in API query fields and nested response items", () => {
  const query = readFixture("ListProductsQuery.fixture.json");
  query.sale_status = "on_sale_maybe";
  rejects(parseListProductsQuery, query, "ListProductsQuery.sale_status: unknown vocabulary value");

  const products = readFixture("ProductListResponse.fixture.json");
  products.items[0].sale_status = "on_sale_maybe";
  rejects(parseProductListResponse, products, "ProductListResponse.items[0].sale_status: unknown vocabulary value");
});

test("reject unknown vocabulary values in shared contracts embedded in API responses", () => {
  const evaluation = readFixture("EvaluationResponse.fixture.json");
  evaluation.results[0].result.result_state.usage_restriction = "future_restriction";
  rejects(parseEvaluationResponse, evaluation,
    "EvaluationResponse.results[0].result.result_state.usage_restriction: unknown vocabulary value");
});

test("require nullable release_id keys and ignore additional response fields", () => {
  const releaseList = { ...readFixture("ReleaseListResponse.fixture.json"), release_id: null };
  assert.deepStrictEqual(parseReleaseListResponse({ ...releaseList, future_field: true }), releaseList);
  delete releaseList.release_id;
  rejects(parseReleaseListResponse, releaseList, "ReleaseListResponse.release_id: missing required field");
});

test("every default operation payload has a runtime parser", () => {
  assert.ok(api.operations.length > 0);
  for (const op of api.operations) {
    for (const name of [op.request, op.response, op.query].filter(Boolean)) {
      assert.equal(typeof (api[`parse${name}`] ?? contracts[`parse${name}`]), "function", `${op.id}: ${name}`);
    }
  }
  assert.equal(typeof contracts.parseErrorResponse, "function");
});

test("skeleton decoders are available through the opt-in entry point only", () => {
  assert.ok(skeleton.skeletonOperations.length > 0);
  assert.equal(api.skeletonOperations, undefined);
  for (const op of skeleton.skeletonOperations) {
    for (const name of [op.request, op.response]) {
      const parser = `parse${name}`;
      assert.equal(typeof skeleton[parser], "function");
      assert.equal(api[parser], undefined);
    }
  }
  const input = { profile_id: "fixture-profile", idempotency_key: "fixture-key" };
  assert.deepStrictEqual(skeleton.parseConsultationRequestCreate(input), input);
  rejects(skeleton.parseConsultationRequestCreate, { ...input, profile_id: 123 },
    "ConsultationRequestCreate.profile_id: expected a string");
});
