"""Minimal validator for the JSON Schema subset used by packages/schemas/json (stdlib only).

Used by the tests: fixtures must validate, deliberately broken documents must not.
Supports type (including ["x","null"]), properties, required, additionalProperties,
items, minItems/maxItems, pattern, minLength, minimum/maximum, format date/date-time,
enum, $ref (same file, other file, file root), and the conditional subset
declared in schema_model.py.
"""
from __future__ import annotations

import re
from pathlib import Path

import schema_model as sm

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

LIFEPLANET_DOCUMENT_ROLES = {"terms", "summary", "business_method"}
LIFEPLANET_TAB_REQUESTS = {
    ("on_sale", "GET", "https://www.lifeplanet.co.kr/disclosure/good/HPDA11S0.dev"),
    ("discontinued", "GET", "https://www.lifeplanet.co.kr/disclosure/good/HPDA21S0.dev"),
}


def branch_errors(inst, schema, path: str, resolve=None):
    if schema is False:
        yield f"{path}: forbidden in this state"
        return
    if "$ref" in schema:
        schema = resolve(schema["$ref"])
    if type(inst) in (int, float) and "minimum" in schema and inst < schema["minimum"]:
        yield f"{path}: below minimum"
    if isinstance(inst, dict):
        for name in schema.get("required", []):
            if name not in inst:
                yield f"{path}: missing required {name!r}"
        for name, child in schema.get("properties", {}).items():
            if name in inst:
                yield from branch_errors(inst[name], child, f"{path}.{name}", resolve)
    if isinstance(inst, list):
        if len(inst) < schema.get("minItems", 0):
            yield f"{path}: fewer than minItems"
        if len(inst) > schema.get("maxItems", len(inst)):
            yield f"{path}: more than maxItems"
        if schema.get("uniqueItems") and any(item in inst[:index] for index, item in enumerate(inst)):
            yield f"{path}: duplicate items"
        if "items" in schema:
            for index, item in enumerate(inst):
                yield from branch_errors(item, schema["items"], f"{path}[{index}]", resolve)
    if isinstance(inst, str) and "pattern" in schema and not re.search(schema["pattern"], inst):
        yield f"{path}: does not match {schema['pattern']}"
    if "if" in schema:
        yield from branch_errors(inst, matching_branch(inst, schema, path, resolve), path, resolve)


def matching_branch(inst, conditional, path: str, resolve=None):
    branch = "else" if next(branch_errors(inst, conditional["if"], path, resolve), None) is not None else "then"
    return conditional.get(branch, {})


class Validator:
    def __init__(self, json_dir: Path = sm.JSON_DIR):
        self.files = sm.read_schema_files(json_dir)

    def root_file(self, type_name: str) -> str:
        for name, doc in self.files.items():
            if doc.get("title") == type_name:
                return name
        raise KeyError(type_name)

    def validate(self, instance, type_name: str) -> list:
        return self.validate_reference(instance, self.root_file(type_name))

    def validate_reference(self, instance, ref: str) -> list:
        schema, file = self._resolve(ref, "")
        errors: list = []
        self._check(instance, schema, file, "$", errors)
        if not errors and schema.get("title") == "DiscoveryManifest":
            self._check_discovery_manifest(instance, errors)
        return errors

    @staticmethod
    def _check_discovery_manifest(manifest, errors):
        queried_roles = set(manifest["queried_doc_roles"])
        if len(queried_roles) != len(manifest["queried_doc_roles"]):
            errors.append("$.queried_doc_roles: must not contain duplicate roles")

        listings = manifest["listings"]
        if manifest["source_id"] == "disclosure_life-kyobo-lifeplanet":
            if queried_roles != LIFEPLANET_DOCUMENT_ROLES:
                errors.append("$.queried_doc_roles: LifePlanet requires terms, summary and business_method")
            requests = {
                (listing["sale_status"], listing["request"]["method"], listing["request"]["url"])
                for listing in listings
            }
            if len(listings) != len(LIFEPLANET_TAB_REQUESTS) or requests != LIFEPLANET_TAB_REQUESTS:
                errors.append("$.listings: requires exactly one GET for each LifePlanet tab (on_sale and discontinued)")

        for index, listing in enumerate(listings):
            path = f"$.listings[{index}]"
            if ("termination" in listing) == ("gap" in listing):
                errors.append(f"{path}: exactly one of termination and gap is required")
            rows = listing["rows"]
            if "termination" in listing and listing["termination"]["row_count"] != len(rows):
                errors.append(f"{path}.termination.row_count: must equal the number of rows")
            for row_index, row in enumerate(rows):
                documents = row["expected_documents"]
                doc_path = f"{path}.rows[{row_index}].expected_documents"
                if len(documents) != len(queried_roles) or {doc["doc_role"] for doc in documents} != queried_roles:
                    errors.append(f"{doc_path}: requires one document per queried role")
                for doc_index, document in enumerate(documents):
                    if document["listing_row_id"] != row["listing_row_id"]:
                        errors.append(f"{doc_path}[{doc_index}].listing_row_id: must match its containing row")
        if manifest["complete"] != all("termination" in listing for listing in listings):
            errors.append("$.complete: must agree with termination evidence for all listings")

    def _resolve(self, ref: str, cur: str):
        file, _, frag = ref.partition("#")
        file = file or cur
        doc = self.files[file]
        if not frag:
            return doc, file
        name = frag.rsplit("/", 1)[-1]
        return doc["$defs"][name], file

    def _check(self, inst, schema: dict, file: str, path: str, errors: list):
        if "$ref" in schema:
            target, tfile = self._resolve(schema["$ref"], file)
            self._check(inst, target, tfile, path, errors)
            if "pattern" in schema and isinstance(inst, str) and not re.search(schema["pattern"], inst):
                errors.append(f"{path}: value is outside the allowed vocabulary subset")
            return
        if "enum" in schema and inst not in schema["enum"]:
            errors.append(f"{path}: {inst!r} is not one of the vocabulary values")
            return
        t = schema.get("type")
        if t is None:
            return  # any
        types = t if isinstance(t, list) else [t]
        if inst is None:
            if "null" not in types:
                errors.append(f"{path}: null not allowed")
            return
        kind = [x for x in types if x != "null"][0]
        if kind == "string":
            if not isinstance(inst, str):
                errors.append(f"{path}: expected string")
                return
            if "pattern" in schema and not re.search(schema["pattern"], inst):
                errors.append(f"{path}: {inst!r} does not match {schema['pattern']}")
            if len(inst) < schema.get("minLength", 0):
                errors.append(f"{path}: shorter than minLength")
            if schema.get("format") == "date" and not DATE_RE.match(inst):
                errors.append(f"{path}: not a date")
        elif kind == "integer":
            if isinstance(inst, bool) or not isinstance(inst, int):
                errors.append(f"{path}: expected integer")
            elif inst < schema.get("minimum", inst):
                errors.append(f"{path}: below minimum")
            elif inst > schema.get("maximum", inst):
                errors.append(f"{path}: above maximum")
        elif kind == "number":
            if isinstance(inst, bool) or not isinstance(inst, (int, float)):
                errors.append(f"{path}: expected number")
        elif kind == "boolean":
            if not isinstance(inst, bool):
                errors.append(f"{path}: expected boolean")
        elif kind == "array":
            if not isinstance(inst, list):
                errors.append(f"{path}: expected array")
                return
            if len(inst) < schema.get("minItems", 0):
                errors.append(f"{path}: fewer than minItems")
            if len(inst) > schema.get("maxItems", len(inst)):
                errors.append(f"{path}: more than maxItems")
            for n, item in enumerate(inst):
                self._check(item, schema["items"], file, f"{path}[{n}]", errors)
        elif kind == "object":
            if not isinstance(inst, dict):
                errors.append(f"{path}: expected object")
                return
            props = schema.get("properties")
            if props is None:  # map
                for k, v in inst.items():
                    self._check(v, schema["additionalProperties"], file, f"{path}.{k}", errors)
                return
            required = schema.get("required", [])
            for r in required:
                if r not in inst:
                    errors.append(f"{path}: missing required {r!r}")
            for k, v in inst.items():
                if k not in props:
                    errors.append(f"{path}: unknown field {k!r}")
                else:
                    self._check(v, props[k], file, f"{path}.{k}", errors)
            if "if" in schema:
                def resolve(ref):
                    return self._resolve(ref, file)[0]
                branch = matching_branch(inst, schema, path, resolve)
                errors.extend(branch_errors(inst, branch, path, resolve))
