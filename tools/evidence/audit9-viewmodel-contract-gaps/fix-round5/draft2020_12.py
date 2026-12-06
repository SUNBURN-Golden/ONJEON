"""Validate the audit fixtures with the standalone jsonschema Draft 2020-12 validator."""
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


schema_dir = Path("packages/schemas")
base = "https://fixtures.invalid"
schemas = {path.name: read(path) for path in (schema_dir / "json").glob("*.schema.json")}
registry = Registry().with_resources(
    (f"{base}/json/{name}", Resource.from_contents(schema))
    for name, schema in schemas.items()
)
for schema in schemas.values():
    Draft202012Validator.check_schema(schema)

personal = read(schema_dir / "openapi/personal.v1.yaml")
api_url = f"{base}/openapi/personal.v1.yaml"
api = {"$id": api_url, "components": personal["components"]}
registry = registry.with_resource(
    api_url, Resource.from_contents(api, default_specification=DRAFT202012)
)


def validator(ref):
    return Draft202012Validator({"$ref": ref}, registry=registry)


def reject(check, doc):
    assert not check.is_valid(doc), doc


fixture_dir = schema_dir / "codegen/tests"
schema_files = {schema.get("title"): name for name, schema in schemas.items()}
fixtures = {path.name: read(path) for path in (fixture_dir / "fixtures").glob("*.fixture.json")}
for name, doc in fixtures.items():
    validator(f"{base}/json/{schema_files[name.split('.')[0]]}").validate(doc)

plan = fixtures["PlanView.fixture.json"]
plan_schema = validator(f"{base}/json/plan_view.schema.json")
response = read(fixture_dir / "api_fixtures/PlanDiffResponse.fixture.json")
operation = personal["paths"]["/v1/plans/{id}/diff"]["post"]
response_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
response_schema = validator(api_url + response_ref)
response_schema.validate(response)
print(f"Draft 2020-12: {len(schemas)} schemas, {len(fixtures)} shared fixtures, and the standalone diff response validated")

axes = {axis["id"]: axis["values"] for axis in read(schema_dir / "vocabulary.json")["axes"]}
for check, fixture in ((plan_schema, plan), (response_schema, response)):
    doc = copy.deepcopy(fixture)
    group = doc["diff"]["groups"][0]
    item = group["items"][0]
    group["items"] = [item]
    item["amounts"] = []
    for entry in axes["diff_type"]:
        item["diff_type"] = entry["code"]
        for candidate in axes["diff_group"]:
            group["group"] = candidate["code"]
            assert check.is_valid(doc) == (entry["group"] == candidate["code"]), (entry, candidate)
    group["group"] = "reduced"
    item["diff_type"] = "new_exclusion"
    for key, malformed in (("coverage_refs", "cov:latest"), ("refs", "unresolved")):
        valid = item[key]
        for invalid in ([], [malformed]):
            item[key] = invalid
            reject(check, doc)
        item[key] = valid
    check.validate(doc)
print("Embedded and standalone diff: all 60 type/group combinations checked in each form; empty and malformed references rejected")

price_schema = validator(f"{base}/json/plan_view.schema.json#/$defs/PriceLine")
price = plan["groups"][0]["price_line"]
first, second = price["premium_observation_ids"]
for mutation in (
    {"candidates": 1},
    {"premium_observation_ids": [first]},
    {"premium_observation_ids": [first, first]},
    {"premium_observation_ids": [first, "premium:malformed"]},
    {"premium_observation_ids": [first, second, "premium:01H8XGJWBWBAQ4Z4RN3XPQ3BDX"]},
    {"krw": [0]},
):
    reject(price_schema, {**price, **mutation})
    doc = copy.deepcopy(plan)
    doc["groups"][0]["price_line"].update(mutation)
    reject(plan_schema, doc)
price_schema.validate({**price, "krw": [0], "candidates": 1, "premium_observation_ids": [first]})
print("Price lines: insufficient candidates, missing, duplicate, malformed and extra observations rejected; evidenced zero accepted")
