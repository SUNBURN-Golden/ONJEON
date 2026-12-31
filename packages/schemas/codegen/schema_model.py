"""Language-neutral model of packages/schemas/json/*.schema.json (stdlib only).

Single place that reads the schemas. The code generators, the compatibility
check and the lint all work on this model, so they cannot disagree about what
a schema means.

Supported JSON Schema subset (anything else is a lint error, never ignored):
  type string|integer|number|boolean|array|object (or a list with "null"),
  properties/required/additionalProperties (false for structs, a schema for
  maps), items, pattern, format, minimum, maximum (integers), minLength,
  minItems/maxItems, $ref, {} (any).
  `enum` exists only in vocabulary.schema.json, which is generated from
  packages/schemas/vocabulary.json. Named objects may use nested if/then/else
  with properties, required, items, pattern, minimum, array bounds,
  uniqueItems (string lists) and false subschemas. TypeScript and Dart
  decoders apply these branches. Rust uses typed checks.
  Objects are named: inline objects must live in $defs.
"""
from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

SCHEMAS_DIR = Path(__file__).resolve().parent.parent
JSON_DIR = SCHEMAS_DIR / "json"
VOCAB_PATH = SCHEMAS_DIR / "vocabulary.json"
VOCAB_FILE = "vocabulary.schema.json"
PENDING_KEY = "x-onjeon-pending-axis"
PUBLIC_ID_FORMAT = "onjeon-public-identifier"
CRITERIA_RELEASE_ID_FORMAT = "onjeon-criteria-release-identifier"
IDENTIFIER_TYPES = {
    PUBLIC_ID_FORMAT: "PublicIdentifier",
    "onjeon-public-text": "PublicText",
    CRITERIA_RELEASE_ID_FORMAT: "CriteriaReleaseId",
}

STRUCT_NAME_RE = re.compile(r"^[A-Z][A-Za-z0-9]*$")
SNAKE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ALLOWED_KEYS = {
    "$schema", "$id", "$ref", "$defs", "title", "description", "type", "properties",
    "required", "additionalProperties", "items", "pattern", "format", "minimum", "maximum",
    "minLength", "minItems", "maxItems", PENDING_KEY, "x-onjeon-vocabulary-version",
    "x-onjeon-invariants", "enum",
}
CONSTRAINT_KEYS = ("pattern", "format", "minimum", "maximum", "minLength", "minItems", "maxItems")
CONDITIONAL_KEYS = ("if", "then", "else")
STRUCT_KEYS = ALLOWED_KEYS | set(CONDITIONAL_KEYS)
BRANCH_KEYS = {
    "properties", "required", "items", "pattern", "minimum", "minItems",
    "maxItems", "uniqueItems", *CONDITIONAL_KEYS,
}


class SchemaError(Exception):
    pass


@dataclass(frozen=True)
class Type:
    kind: str  # string integer number boolean any array map ref enum
    name: str | None = None  # ref -> struct name, enum -> axis id
    item: "Type | None" = None  # element type of array / map
    nullable: bool = False
    constraints: tuple = ()  # sorted (key, value) pairs
    pending_axis: str | None = None

    @property
    def identifier_type(self) -> str | None:
        return IDENTIFIER_TYPES.get(dict(self.constraints).get("format"))

    def signature(self) -> str:
        """Stable description used by the compatibility check. Excludes docs."""
        parts = [self.kind]
        if self.name:
            parts.append(self.name)
        if self.item is not None:
            parts.append(f"<{self.item.signature()}>")
        if self.nullable:
            parts.append("nullable")
        for k, v in self.constraints:
            parts.append(f"{k}={v}")
        return " ".join(parts)


@dataclass
class Field:
    name: str
    type: Type
    required: bool
    description: str = ""


@dataclass
class Struct:
    name: str
    file: str
    fields: list = field(default_factory=list)
    description: str = ""
    root: bool = False  # the file's top-level schema (a wire document)
    conditional: dict = field(default_factory=dict)


@dataclass
class Axis:
    id: str
    values: list  # Value records from vocabulary.json, including display and mapping metadata.
    concept_ko: str = ""
    name_ko: str = ""
    source: str | None = None  # parent axis for a named enum subset

    @property
    def has_maps_to(self) -> bool:
        return any("maps_to" in value for value in self.values)


@dataclass
class Model:
    structs: dict = field(default_factory=dict)  # name -> Struct, definition order
    axes: dict = field(default_factory=dict)  # id -> Axis, vocabulary order
    vocabulary_version: str = ""
    errors: list = field(default_factory=list)
    enum_subsets: dict = field(default_factory=dict)  # type name in snake_case -> Axis projection
    identifier_patterns: dict = field(default_factory=dict)

    def enums(self):
        return self.axes | self.enum_subsets

    def struct_names(self):
        return list(self.structs)


def pascal(snake: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in snake.split("_") if p)


def camel(snake: str) -> str:
    p = pascal(snake)
    return p[:1].lower() + p[1:]


def vocabulary_enums(vocab: dict) -> dict[str, Axis]:
    """Canonical axes and named restrictions that reuse their value definitions."""
    enums = {
        a["id"]: Axis(a["id"], a["values"], a.get("concept_ko", ""), a.get("name_ko", ""))
        for a in vocab["axes"]
    }
    for axis in vocab["axes"]:
        base = enums[axis["id"]]
        values = {value["code"]: value for value in base.values}
        for name, codes in axis.get("subsets", {}).items():
            if not SNAKE_RE.fullmatch(name) or name in enums:
                raise SchemaError(f"{base.id}: invalid or duplicate enum subset name {name!r}")
            if (not isinstance(codes, list) or not codes
                    or any(not isinstance(code, str) or code not in values for code in codes)
                    or len(set(codes)) != len(codes)):
                raise SchemaError(f"{base.id}.{name}: enum subset needs unique codes from {base.id}")
            enums[name] = Axis(name, [values[code] for code in codes], base.concept_ko, base.name_ko, source=base.id)
    return enums


def vocabulary_schema(vocab: dict) -> dict:
    """The only place where enum arrays are produced."""
    defs = {
        name: {
            "type": "string",
            "description": f"{axis.name_ko}: {axis.concept_ko}",
            "enum": [v["code"] for v in axis.values],
        }
        for name, axis in vocabulary_enums(vocab).items()
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": VOCAB_FILE,
        "title": "Vocabulary",
        "description": "GENERATED from packages/schemas/vocabulary.json by codegen/gen.py. Do not edit.",
        "x-onjeon-vocabulary-version": vocab["version"],
        "$defs": defs,
    }


def load_vocab(path: Path = VOCAB_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_schema_files(json_dir: Path) -> dict:
    files = {}
    for p in sorted(json_dir.glob("*.schema.json")):
        files[p.name] = json.loads(p.read_text(encoding="utf-8"))
    return files


class _Loader:
    def __init__(self, files: dict, vocab: dict):
        self.files = files
        self.vocab = vocab
        self.model = Model(vocabulary_version=vocab["version"])
        self.axis_ids = {a["id"] for a in vocab["axes"]}

    def err(self, where: str, msg: str):
        self.model.errors.append(f"{where}: {msg}")

    # ---- references -------------------------------------------------------
    def resolve(self, ref: str, cur_file: str, where: str):
        file, _, frag = ref.partition("#")
        file = file or cur_file
        if file in self.files and not frag and self.files[file].get("title"):
            return file, self.files[file]["title"], self.files[file]  # the file's root type
        m = re.fullmatch(r"/\$defs/([A-Za-z0-9_]+)", frag)
        if file not in self.files or not m:
            self.err(where, f"unresolvable $ref {ref!r}")
            return None, None, None
        defs = self.files[file].get("$defs", {})
        if m.group(1) not in defs:
            self.err(where, f"$ref {ref!r}: no such definition")
            return None, None, None
        return file, m.group(1), defs[m.group(1)]

    # ---- types ------------------------------------------------------------
    def parse_type(self, s: dict, file: str, where: str) -> Type:
        for k in s:
            if k not in ALLOWED_KEYS:
                self.err(where, f"unsupported keyword {k!r}")
        if "enum" in s and file != VOCAB_FILE:
            self.err(where, "enum outside vocabulary.schema.json (enums come only from the vocabulary)")
        if "$ref" in s:
            rfile, rname, target = self.resolve(s["$ref"], file, where)
            definition = where.removeprefix(f"{file}#")
            is_subset = (
                rfile == VOCAB_FILE and "pattern" in s
                and STRUCT_NAME_RE.fullmatch(definition)
                and self.files[file].get("$defs", {}).get(definition) is s
            )
            # The manifest criteria reference uses the existing criteria ID grammar
            # with a checked representation at the serialization boundary.
            criteria_id = (
                s.get("format") == CRITERIA_RELEASE_ID_FORMAT
                and rfile == "common.schema.json" and rname == "CriteriaReleaseId"
            )
            extra = set(s) - {"$ref", "description"}
            if is_subset:
                extra.discard("pattern")
            if criteria_id:
                extra.discard("format")
            if extra:
                self.err(where, f"$ref has unsupported sibling keywords {sorted(extra)}")
            if target is None:
                return Type("any")
            if is_subset:
                return self.parse_enum_subset(definition, rname, s["pattern"], where)
            if rfile == VOCAB_FILE:
                return Type("enum", name=rname)
            if target.get("type") == "object" and "properties" in target:
                return Type("ref", name=rname)
            if criteria_id:
                return self.parse_type(dict(target, format=CRITERIA_RELEASE_ID_FORMAT), rfile, f"{rfile}#{rname}")
            return self.parse_type(target, rfile, f"{rfile}#{rname}")
        pending = s.get(PENDING_KEY)
        if pending is not None:
            if pending in self.axis_ids:
                self.err(where, f"pending axis {pending!r} now exists in the vocabulary: use a $ref to it")
            if s.get("type") != "string" or "pattern" not in s:
                self.err(where, "a pending-axis value must be a string with a pattern")
        t = s.get("type")
        nullable = False
        if isinstance(t, list):
            if len(t) == 2 and "null" in t:
                nullable = True
                t = [x for x in t if x != "null"][0]
            else:
                self.err(where, f"unsupported type list {t!r}")
                t = None
        constraints = tuple(sorted((k, s[k]) for k in CONSTRAINT_KEYS if k in s))
        if "maximum" in s and (t != "integer" or type(s["maximum"]) is not int):
            self.err(where, "maximum requires an integer bound on an integer type")
        if "pattern" in s:
            try:
                re.compile(s["pattern"])
            except re.error as e:
                self.err(where, f"bad pattern: {e}")
        identifier_name = IDENTIFIER_TYPES.get(s.get("format"))
        if identifier_name:
            if t != "string" or nullable or where != f"common.schema.json#{identifier_name}" or "pattern" not in s:
                self.err(where, f"{s['format']} requires the non-null {identifier_name} definition with a pattern")
            else:
                self.model.identifier_patterns[identifier_name] = s["pattern"]
        if t is None and "type" not in s:
            return Type("any", nullable=True)
        if t in ("string", "integer", "number", "boolean"):
            return Type(t, nullable=nullable, constraints=constraints, pending_axis=pending)
        if t == "array":
            if "items" not in s:
                self.err(where, "array without items")
                return Type("any")
            return Type("array", item=self.parse_type(s["items"], file, where + "[]"), nullable=nullable, constraints=constraints)
        if t == "object":
            ap = s.get("additionalProperties")
            if "properties" not in s and isinstance(ap, dict):
                return Type("map", item=self.parse_type(ap, file, where + "{}"), nullable=nullable)
            self.err(where, "inline object: move it to $defs (objects must be named)")
            return Type("any")
        self.err(where, f"unsupported type {t!r}")
        return Type("any")

    def parse_enum_subset(self, name: str, axis_id: str, pattern: str, where: str) -> Type:
        subset_id = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
        axis = self.model.axes[axis_id]
        try:
            values = [v for v in axis.values if re.search(pattern, v["code"])]
        except re.error as error:
            self.err(where, f"bad pattern: {error}")
            return Type("any")
        if not values or len(values) == len(axis.values):
            self.err(where, "the pattern must select a non-empty proper subset of the vocabulary axis")
        if subset_id in self.model.axes:
            self.err(where, f"subset {name!r} collides with vocabulary axis {subset_id!r}")
        self.model.enum_subsets[subset_id] = Axis(subset_id, values, axis.concept_ko, axis.name_ko)
        return Type("enum", name=subset_id)

    # ---- structs ----------------------------------------------------------
    def parse_branch(self, branch, file: str, where: str):
        if branch is False:
            return False
        if not isinstance(branch, dict):
            self.err(where, "expected a conditional subschema or false")
            return {}
        if set(branch) == {"$ref"}:
            _, _, target = self.resolve(branch["$ref"], file, where)
            if target and target.get("type") == "string" and "pattern" in target:
                return {"pattern": target["pattern"]}
            self.err(where, "conditional $ref must resolve to a string pattern")
            return {}
        normalized = branch.copy()
        for key in branch.keys() - BRANCH_KEYS:
            self.err(where, f"unsupported conditional keyword {key!r}")
        for key in ("minimum", "minItems", "maxItems"):
            if key in branch and type(branch[key]) is not int:
                self.err(where, f"conditional {key} must be an integer")
        for key in ("minItems", "maxItems"):
            if type(branch.get(key)) is int and branch[key] < 0:
                self.err(where, f"conditional {key} must be nonnegative")
        if "uniqueItems" in branch and type(branch["uniqueItems"]) is not bool:
            self.err(where, "conditional uniqueItems must be a boolean")
        if "pattern" in branch:
            try:
                re.compile(branch["pattern"])
            except (TypeError, re.error) as e:
                self.err(where, f"bad conditional pattern: {e}")
        required = branch.get("required", [])
        if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
            self.err(where, "conditional required must be a list of field names")
        props = branch.get("properties", {})
        if not isinstance(props, dict):
            self.err(where, "conditional properties must be an object")
        elif "properties" in branch:
            normalized["properties"] = {
                name: self.parse_branch(child, file, f"{where}.{name}")
                for name, child in props.items()
            }
        if "items" in branch:
            normalized["items"] = self.parse_branch(branch["items"], file, f"{where}[]")
        conditional = self.parse_conditional(branch, file, where)
        normalized.update(conditional)
        return normalized

    def parse_conditional(self, schema: dict, file: str, where: str) -> dict:
        conditional = {
            key: self.parse_branch(schema[key], file, f"{where}.{key}")
            for key in CONDITIONAL_KEYS if key in schema
        }
        if conditional and ("if" not in conditional or "then" not in conditional):
            self.err(where, "conditional schemas need both if and then")
        return conditional

    def parse_struct(self, name: str, s: dict, file: str, root: bool):
        where = f"{file}#{name}"
        for k in s:
            if k not in STRUCT_KEYS:
                self.err(where, f"unsupported keyword {k!r}")
        if not STRUCT_NAME_RE.match(name):
            self.err(where, "struct names must be PascalCase")
        if name in self.model.structs:
            self.err(where, f"duplicate type name {name!r}")
            return
        if s.get("additionalProperties") is not False:
            self.err(where, "structs must set additionalProperties: false")
        props = s["properties"]
        required = s.get("required", [])
        for r in required:
            if r not in props:
                self.err(where, f"required field {r!r} is not a property")
        if len(set(required)) != len(required):
            self.err(where, "duplicate required entries")
        conditional = self.parse_conditional(s, file, where)
        st = Struct(name, file, description=s.get("description", ""), root=root, conditional=conditional)
        for fname, fs in props.items():
            if not SNAKE_RE.match(fname):
                self.err(where, f"field {fname!r} must be lower snake_case")
            st.fields.append(Field(fname, self.parse_type(fs, file, f"{where}.{fname}"), fname in required, fs.get("description", "")))
        self.model.structs[name] = st

    def run(self) -> Model:
        self.model.axes = vocabulary_enums(self.vocab)
        # the vocabulary schema must be exactly the generated one
        if VOCAB_FILE not in self.files:
            self.err(VOCAB_FILE, "missing (run codegen/gen.py --write)")
        elif self.files[VOCAB_FILE] != vocabulary_schema(self.vocab):
            self.err(VOCAB_FILE, "differs from packages/schemas/vocabulary.json (run codegen/gen.py --write)")
        for file, doc in self.files.items():
            if file == VOCAB_FILE:
                continue
            keys = STRUCT_KEYS if doc.get("type") == "object" and "properties" in doc else ALLOWED_KEYS
            for key in doc:
                if key not in keys:
                    self.err(file, f"unsupported top-level keyword {key!r}")
            for name, d in doc.get("$defs", {}).items():
                if d.get("type") == "object" and "properties" in d:
                    self.parse_struct(name, d, file, False)
                else:
                    self.parse_type(d, file, f"{file}#{name}")
            if doc.get("type") == "object" and "properties" in doc:
                title = doc.get("title")
                if not title:
                    self.err(file, "root schema needs a title (the type name)")
                else:
                    self.parse_struct(title, doc, file, True)
        names = set(self.model.structs)
        for axis_id in self.model.enums():
            if pascal(axis_id) in names:
                self.err("model", f"type name {pascal(axis_id)!r} collides with vocabulary axis {axis_id!r}")
        return self.model


def build_model(json_dir: Path = JSON_DIR, vocab_path: Path = VOCAB_PATH, strict: bool = True) -> Model:
    model = _Loader(read_schema_files(json_dir), load_vocab(vocab_path)).run()
    if strict and model.errors:
        raise SchemaError("schema lint failed:\n  " + "\n  ".join(model.errors))
    return model


def contracts_version(cargo_toml: Path) -> str:
    try:
        manifest = tomllib.loads(cargo_toml.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise SchemaError(f"{cargo_toml}: {e}") from e
    package = manifest.get("package", {})
    metadata = package.get("metadata", {})
    # Historical baselines recorded the wire version as the crate version.
    if "onjeon" in metadata:
        onjeon = metadata["onjeon"]
        version = onjeon.get("contracts-version") if isinstance(onjeon, dict) else None
    else:
        version = package.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SchemaError(f"no valid contract version in {cargo_toml}")
    return version
