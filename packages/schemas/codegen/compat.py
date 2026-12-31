#!/usr/bin/env python3
"""Compatibility check between two versions of packages/schemas (02_구현계약 §5).

  python3 -I compat.py --prev DIR --new DIR       # DIR = a packages/schemas directory
  python3 -I compat.py --probe DIR_OUT --prev DIR --new DIR

Breaking (needs a new major; 0.x counts the minor as major):
  type removed, field removed, field type/constraint changed, field becomes required,
  required field becomes optional, conditional constraints changed, enum value removed, enum axis removed, enum value
  added to an axis the previous model's fields already decode (the generated Rust,
  Dart and TypeScript clients reject unknown enum values). "Fields" includes the v1
  OpenAPI component and query types, which are generated into those same clients.
Compatible (needs a version bump, minor is enough):
  new type, new optional field, enum value added to an axis the previous model does not
  decode, new enum axis.

`--probe` writes a Rust crate containing the baseline's generated types and minimal
documents derived from the new schemas. `--all-clients` also prepares TypeScript
and Dart probes against the baseline's generated packages.

Exit: 0 compatible, 1 incompatible, 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import openapi_model as om  # noqa: E402
import schema_model as sm  # noqa: E402
from ts_fixtures import ts_value  # noqa: E402
from validate import matching_branch  # noqa: E402


PROBE_VERSION = "0.0.0"
PROBE_DEPENDENCIES = {
    "serde": '{ version = "1", features = ["derive"] }',
    "serde_json": '"1"',
}


def model_of(schemas_dir: Path) -> sm.Model:
    """Model of a packages/schemas directory, using ITS vocabulary, schemas and OpenAPI documents.

    The v1 API component and query types are generated into the same tagged Rust, Dart and
    TypeScript clients as the contract types, and those clients reject unknown enum values too.
    They are therefore loaded into the same model as the contract structs, so `referenced_axes`
    sees an axis that only an API field decodes (for example `host_access`, read by
    `SourceSummary` in `openapi/console.v1.yaml`). Directories without an `openapi/` directory
    (releases from before the API draft) are read from `json/` alone. The self-test mutant keeps
    the source tree's `openapi/` (see `make_mutant`), so it is read the same way as the source.
    """
    json_dir = schemas_dir / "json"
    vocab_path = schemas_dir / "vocabulary.json"
    openapi_dir = schemas_dir / "openapi"
    if openapi_dir.is_dir():
        try:
            api = om.build(om.load_docs(openapi_dir), json_dir=json_dir, vocab_path=vocab_path)
        except (KeyError, TypeError) as e:
            raise sm.SchemaError(f"openapi model: {e}") from e
        if api.model.errors:
            raise sm.SchemaError("schema lint failed:\n  " + "\n  ".join(api.model.errors))
        return api.model
    return sm.build_model(json_dir, vocab_path, strict=True)


def referenced_axes(model: sm.Model) -> set[str]:
    """Axis ids that some field of `model` reads into a generated enum.

    `model` must include the OpenAPI structs when the directory has an `openapi/` document (see
    `model_of`). Only these axes can break a previous client when a value is added: the client has
    no field for any other axis, so it never decodes (and never rejects) the new value.
    """
    found: set[str] = set()
    seen: set[str] = set()

    def walk(t: sm.Type) -> None:
        if t.kind == "enum":
            if t.name:
                found.add(t.name)
        elif t.kind in ("array", "map"):
            if t.item is not None:
                walk(t.item)
        elif t.kind == "ref":
            if t.name in seen:
                return
            seen.add(t.name)
            struct = model.structs.get(t.name)
            if struct is not None:
                for f in struct.fields:
                    walk(f.type)

    for struct in model.structs.values():
        for f in struct.fields:
            walk(f.type)
    return found


def diff(prev: sm.Model, new: sm.Model) -> tuple[list, list]:
    breaking, compatible = [], []
    prev_referenced = referenced_axes(prev)
    prev_enums = prev.enums()
    new_enums = new.enums()
    for axis_id, pa in prev_enums.items():
        na = new_enums.get(axis_id)
        if na is None:
            breaking.append(f"vocabulary axis removed: {axis_id}")
            continue
        old_codes = [v["code"] for v in pa.values]
        new_codes = [v["code"] for v in na.values]
        for code in old_codes:
            if code not in new_codes:
                breaking.append(f"enum value removed: {axis_id}.{code}")
        for code in new_codes:
            if code not in old_codes:
                if axis_id in prev_referenced:
                    breaking.append(f"enum value added to a referenced axis: {axis_id}.{code}")
                else:
                    compatible.append(f"enum value added: {axis_id}.{code}")
    for axis_id in new_enums:
        if axis_id not in prev_enums:
            compatible.append(f"vocabulary axis added: {axis_id}")
    for name, ps in prev.structs.items():
        ns = new.structs.get(name)
        if ns is None:
            breaking.append(f"type removed: {name}")
            continue
        if ps.conditional != ns.conditional:
            breaking.append(f"conditional constraints changed: {name}")
        pf = {f.name: f for f in ps.fields}
        nf = {f.name: f for f in ns.fields}
        for fname, f in pf.items():
            g = nf.get(fname)
            if g is None:
                breaking.append(f"field removed: {name}.{fname}")
                continue
            if f.type.signature() != g.type.signature():
                breaking.append(f"field type changed: {name}.{fname}: {f.type.signature()} -> {g.type.signature()}")
            if f.required and not g.required:
                breaking.append(f"field no longer required: {name}.{fname}")
            if not f.required and g.required:
                breaking.append(f"field became required: {name}.{fname}")
        for fname, g in nf.items():
            if fname not in pf:
                (breaking if g.required else compatible).append(
                    f"{'required ' if g.required else 'optional '}field added: {name}.{fname}"
                )
    for name in new.structs:
        if name not in prev.structs:
            compatible.append(f"type added: {name}")
    return breaking, compatible


def parse_version(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def required_bump_ok(prev_v: str, new_v: str, breaking: bool, changed: bool) -> str | None:
    """None if the version change is allowed, else the reason it is not."""
    p, n = parse_version(prev_v), parse_version(new_v)
    if n < p:
        return f"version went backwards: {prev_v} -> {new_v}"
    if breaking:
        ok = n[0] > p[0] if p[0] > 0 else n[:2] > p[:2]
        if not ok:
            need = "major" if p[0] > 0 else "minor (0.x: the minor is the major)"
            return f"breaking change needs a new {need}: {prev_v} -> {new_v}"
    elif changed and n == p:
        return f"schemas changed but the version is still {prev_v}"
    return None


# ---- probe crate -------------------------------------------------------------

def omit_forbidden(value, branch):
    if branch is False:
        raise RuntimeError("probe sampled a state that forbids the whole object")
    if isinstance(value, dict):
        for key, child in branch.get("properties", {}).items():
            if child is False:
                value.pop(key, None)
            elif key in value:
                omit_forbidden(value[key], child)
    if isinstance(value, list) and "items" in branch:
        if branch["items"] is False:
            value.clear()
        else:
            for item in value:
                omit_forbidden(item, branch["items"])
    if "if" in branch:
        omit_forbidden(value, matching_branch(value, branch, "probe"))


def minimal_value(model: sm.Model, t: sm.Type, depth: int = 0, prev: sm.Model | None = None):
    """Sample a type, filling optional fields allowed in the sampled state.
    `prev` is the model the probe documents will be READ with (the previous client). Enum values are
    then chosen from the codes both versions share (see `enum_sample`) so a new value on a field the
    previous client ignores cannot make the probe fail for the wrong reason; without `prev` the first
    code of `model` is used."""
    if t.kind == "string":
        pattern = dict(t.constraints).get("pattern")
        return sample_string(pattern, dict(t.constraints).get("format"))
    if t.kind == "integer":
        return max(int(dict(t.constraints).get("minimum", 0)), 0) + 1
    if t.kind == "number":
        return 1.5
    if t.kind == "boolean":
        return False
    if t.kind == "any":
        return {"probe": 1}
    if t.kind == "enum":
        return enum_sample(model, prev, t.name)
    if t.kind == "array":
        bounds = dict(t.constraints)
        count = max(1, bounds.get("minItems", 0))
        count = min(count, bounds.get("maxItems", count))
        return [minimal_value(model, t.item, depth + 1, prev) for _ in range(count)]
    if t.kind == "map":
        return {"k": minimal_value(model, t.item, depth + 1, prev)}
    if t.kind == "ref":
        if depth > 12:
            raise RuntimeError(f"recursive type {t.name}")
        st = model.structs[t.name]
        value = {f.name: minimal_value(model, f.type, depth + 1, prev) for f in st.fields}
        if st.conditional:
            branch = matching_branch(value, st.conditional, st.name)
            omit_forbidden(value, branch)
        return value
    raise AssertionError(t.kind)


def enum_sample(new: sm.Model, prev: sm.Model | None, axis_id: str) -> str:
    """A code of `axis_id` the previous client's generated enum knows, for probe construction.

    This is NOT evidence that a new enum value is compatible: the generated Rust, Dart and
    TypeScript clients reject unknown values. `diff` reports a value added to an axis the previous
    model decodes as breaking, and `check_compat.sh` skips the probe for that change. This helper
    therefore only builds documents for changes where the previous client either ignores the field
    (a new axis or new optional field) or the change is otherwise compatible; picking a shared code
    keeps the probe from failing for a reason the structural diff already reports.

    The first code in new-vocabulary order that also exists in `prev` is used (a new value inserted
    at the front is skipped). Fallbacks: no `prev`, or an axis the previous version did not have
    (only reachable through a field the previous client ignores), uses the first code of the new
    axis; an axis whose every previous value was removed also falls back to the first new code,
    because that removal is a breaking change the structural diff reports before any probe runs."""
    new_codes = [v["code"] for v in new.enums()[axis_id].values]
    if prev is not None and axis_id in prev.enums():
        old_codes = {v["code"] for v in prev.enums()[axis_id].values}
        for code in new_codes:
            if code in old_codes:
                return code
    return new_codes[0]


def sample_string(pattern: str | None, fmt: str | None) -> str:
    """A string that satisfies the pattern. Patterns are matched by trying generated candidates."""
    import re

    ulid = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
    if fmt == sm.PUBLIC_ID_FORMAT:
        # Valid also where the public identifier must be a canonical evidence ref.
        return f"assertion:{ulid}"
    cands = [
        "x", "0" * 64, "rel:20260101-1", "crel:20260101-1", "2026-01-01", "2026-01-01T00:00:00Z", "0.1.0",
        f"a:{ulid}", f"rd:{ulid}", f"premium:{ulid}", f"plan:{ulid}", f"contract:{ulid}", f"person:{ulid}",
        f"upload:{ulid}", f"sc:{ulid}", f"ted:{ulid}", f"gap:{ulid}", f"cov:ted:{ulid}/art1",
        f"assume:{ulid}@1", f"assertion:{ulid}", f"eval:{ulid}", "crit:slug@1", "raw:sha256:" + "0" * 64,
        "seg:0123456789ab:p1-2:terms:v1", "clause:seg:0123456789ab:p1-2:terms:v1/art1#p1:docproc@1.0",
        f"rule:r1@1#{'0' * 12}", "obs:src:org/web/1/2026-01-01T00:00:00Z/" + "0" * 16, "fact:f1",
        "scenario:s1", "ONJ-AP-V-001", "ONJ-TW-U-011", "V", "my_design", "snake_case", "0",
        "https://example.invalid/disclosure", "GET",
        "objects/sha256/00/00/" + "0" * 64, "src:org/web/1", "https://example.test/terms.pdf",
        "enrollment_date",
        "confirmed", "printed", "pdf-points-top-left-xmin-ymin-xmax-ymax", "docproc@1.0", "본문",
        "rule-0.2", "Asia/Seoul", "use_three_valued_logic_never_default_to_zero",
        "synthetic_not_a_real_product", "none",
    ]
    if pattern is None:
        return "x"
    for c in cands:
        if re.search(pattern, c):
            return c
    raise RuntimeError(f"probe has no sample for pattern {pattern!r}; add one to the candidates in compat.sample_string")


def probe_crate_name(out: Path) -> str:
    """One crate name per probe directory. Probes share CARGO_TARGET_DIR (the dependency build is
    cached), and cargo uplifts every bin to <target>/debug/<crate name>: two concurrent probes with
    the same name would run each other's binary."""
    import hashlib

    return "compat_probe_" + hashlib.sha256(str(out.resolve()).encode("utf-8")).hexdigest()[:12]


def write_probe_lock(path: Path, workspace_lock: Path, crate_name: str) -> None:
    """Keep the workspace's exact pins for the probe's dependency graph."""
    lock = tomllib.loads(workspace_lock.read_text(encoding="utf-8"))
    version = lock.get("version")
    if not isinstance(version, int):
        raise ValueError(f"{workspace_lock}: missing or invalid lockfile format version")
    packages = lock.get("package", [])
    selected = []

    def resolve(reference: str) -> dict:
        # Cargo qualifies a dependency with version and source when its name is ambiguous.
        name, *qualifiers = reference.split(maxsplit=2)
        matches = [
            pkg for pkg in packages if pkg["name"] == name
            and (not qualifiers or pkg["version"] == qualifiers[0])
            and (len(qualifiers) < 2 or f"({pkg.get('source')})" == qualifiers[1])
        ]
        if len(matches) != 1:
            raise ValueError(f"{workspace_lock}: expected one locked package for {reference!r}")
        return matches[0]

    def include(reference: str) -> None:
        pkg = resolve(reference)
        if pkg not in selected:
            selected.append(pkg)
            for dependency in pkg.get("dependencies", []):
                include(dependency)

    refs = [
        ref for ref in resolve("onjeon-contracts").get("dependencies", [])
        if ref.split()[0] in PROBE_DEPENDENCIES
    ]
    if {ref.split()[0] for ref in refs} != PROBE_DEPENDENCIES.keys():
        raise ValueError(f"{workspace_lock}: missing probe dependencies in the onjeon-contracts entry")
    for reference in refs:
        include(reference)

    root = {"name": crate_name, "version": PROBE_VERSION, "dependencies": refs}
    lines = ["# Generated from the workspace Cargo.lock for this probe.", f"version = {version}"]
    for pkg in [root, *selected]:
        lines.extend(["", "[[package]]"])
        lines.extend(f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in pkg.items())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_probe(out: Path, prev_dir: Path, new_dir: Path, lock: Path | None = None,
                *, all_clients: bool = False) -> list:
    prev = model_of(prev_dir)
    new = model_of(new_dir)
    (out / "src").mkdir(parents=True, exist_ok=True)
    (out / "docs").mkdir(parents=True, exist_ok=True)
    crate_name = probe_crate_name(out)
    dependencies = "".join(f"{name} = {spec}\n" for name, spec in PROBE_DEPENDENCIES.items())
    (out / "Cargo.toml").write_text(
        f'[package]\nname = "{crate_name}"\nversion = "{PROBE_VERSION}"\nedition = "2021"\npublish = false\n\n'
        f'[workspace]\n\n[dependencies]\n{dependencies}',
        encoding="utf-8",
    )
    if lock is not None:
        write_probe_lock(out / "Cargo.lock", lock, crate_name)
    shutil.copytree(prev_dir / "src" / "generated", out / "src" / "generated")
    modules = ""
    tagged_checks = [prev_dir / "src" / f"{name}.rs" for name in ("checks", "evidence_ref", "errors")]
    if all(path.is_file() for path in tagged_checks):
        for path in tagged_checks:
            shutil.copyfile(path, out / "src" / path.name)
        shutil.copyfile(prev_dir / "errors.json", out / "errors.json")
        modules = ("mod checks;\nmod evidence_ref;\nmod errors;\n"
                   "pub use generated::{types::*, vocabulary::*, CONTRACTS_VERSION};\n")
    roots = [s for s in new.structs.values() if s.root]
    arms = []
    for st in roots:
        if st.name not in prev.structs:
            continue  # new in this version: no previous client exists
        doc = minimal_value(new, sm.Type("ref", name=st.name), prev=prev)
        (out / "docs" / f"{st.name}.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        arms.append(st.name)
    body = "\n".join(
        f'    check::<types::{n}>("{n}", include_str!("../docs/{n}.json"), &mut failed);' for n in arms
    )
    (out / "src" / "main.rs").write_text(
        "#![allow(dead_code)]\nmod generated;\nuse generated::types;\n"
        f"{modules}\n"
        "fn check<T: serde::de::DeserializeOwned>(name: &str, src: &str, failed: &mut Vec<String>) {\n"
        "    match serde_json::from_str::<T>(src) {\n"
        '        Ok(_) => println!("ok   {name}"),\n'
        '        Err(e) => {\n            println!("FAIL {name}: {e}");\n            failed.push(name.to_string());\n        }\n    }\n}\n\n'
        "fn main() {\n    let mut failed = Vec::new();\n"
        f"{body}\n"
        "    if !failed.is_empty() {\n        std::process::exit(1);\n    }\n}\n",
        encoding="utf-8",
    )
    if all_clients:
        write_ts_probe(out, prev_dir, prev, arms)
        write_dart_probe(out, prev_dir, arms)
    return arms


def write_ts_probe(out: Path, prev_dir: Path, prev: sm.Model, names: list[str]) -> None:
    dest = out / "ts"
    shutil.copytree(prev_dir / "codegen" / "generated" / "ts", dest)
    lines = [
        'import * as client from "./index";',
        # Use inferred variables to permit new optional properties. Preserve string
        # literals for enum checks while allowing assignment to the client's arrays.
        "type Mutable<T> = T extends string ? T : T extends object ? { -readonly [K in keyof T]: Mutable<T[K]> } : T;",
    ]
    parser_source = dest / "parsers.ts"
    exports = parser_source.read_text(encoding="utf-8") if parser_source.exists() else ""
    parsers = {name: f"client.parse{name}" for name in prev.identifier_patterns
               if f"export function parse{name}(" in exports}
    types = (dest / "types.ts").read_text(encoding="utf-8")
    # A public type can contain a branded child without being branded itself.
    # Construct those children with the tagged parser and preserve their private
    # marker when removing readonly from the surrounding literal arrays.
    branded = [name for name in prev.structs
               if f"export interface {name} extends Parsed{name}" in types
               and f"export function parse{name}(" in exports]
    parsers.update({name: f"client.parse{name}" for name in branded})
    if branded:
        keep = " | ".join("client." + name for name in sorted(branded))
        lines[-1] = lines[-1].replace("extends string ?", f"extends string | {keep} ?")
    for name in names:
        value = json.loads((out / "docs" / f"{name}.json").read_text(encoding="utf-8"))
        doc = ts_value(value, sm.Type("ref", name=name), prev, parsers)
        if name in branded:
            # Parser-only branded documents must use the tagged client's constructor.
            lines.append(f"export const check{name}: client.{name} = {doc};")
            continue
        lines.extend([
            f"const sample{name} = {doc} as const;",
            f"declare const doc{name}: Mutable<typeof sample{name}>;",
            f"export const check{name}: client.{name} = doc{name};",
        ])
    (dest / "compat.ts").write_text("\n".join(lines) + "\n", encoding="utf-8")
    config = dest / "tsconfig.json"
    settings = json.loads(config.read_text(encoding="utf-8"))
    settings.setdefault("files", []).append("compat.ts")
    config.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def write_dart_probe(out: Path, prev_dir: Path, names: list[str]) -> None:
    dest = out / "dart"
    shutil.copytree(prev_dir / "codegen" / "generated" / "dart", dest)
    (dest / "bin").mkdir()
    calls = "\n".join(f"  check('{name}', {name}.fromJson, args.single);" for name in names)
    (dest / "bin" / "compat.dart").write_text(
        "import 'dart:convert';\n"
        "import 'dart:io';\n\n"
        "import 'package:onjeon_contracts/onjeon_contracts.dart';\n\n"
        "void check(String name, void Function(Map<String, dynamic>) read, String dir) {\n"
        "  final doc = jsonDecode(File('$dir/$name.json').readAsStringSync());\n"
        "  try {\n"
        "    read(doc as Map<String, dynamic>);\n"
        "    print('ok   $name');\n"
        "  } catch (error) {\n"
        "    stderr.writeln('FAIL $name: $error');\n"
        "    exitCode = 1;\n"
        "  }\n"
        "}\n\n"
        "void main(List<String> args) {\n"
        f"{calls}\n"
        "}\n",
        encoding="utf-8",
    )


def make_mutant(src: Path, dst: Path, drop: str):
    """Copy a packages/schemas directory and delete one field (`Type.field`). Used by the self-test."""
    type_name, field = drop.split(".")
    shutil.copytree(src / "json", dst / "json")
    shutil.copy(src / "vocabulary.json", dst / "vocabulary.json")
    shutil.copy(src / "Cargo.toml", dst / "Cargo.toml")
    if (src / "openapi").is_dir():
        shutil.copytree(src / "openapi", dst / "openapi")
    for path in (dst / "json").glob("*.schema.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        targets = [doc] if doc.get("title") == type_name else []
        targets += [d for n, d in doc.get("$defs", {}).items() if n == type_name]
        for t in targets:
            if field in t.get("properties", {}):
                del t["properties"][field]
                t["required"] = [r for r in t.get("required", []) if r != field]
                path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                return
    raise ValueError(f"{drop}: no such field")


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prev", type=Path, required=True)
    ap.add_argument("--new", type=Path, default=sm.SCHEMAS_DIR)
    ap.add_argument("--probe", type=Path, help="write the probe crate here instead of diffing")
    ap.add_argument("--all-clients", action="store_true", help="also prepare tagged TypeScript and Dart probes")
    ap.add_argument("--lock", type=Path, help="workspace Cargo.lock to use for the probe's dependency pins")
    ap.add_argument("--make-mutant", type=Path, metavar="OUT", help="copy --prev to OUT with one field deleted (self-test)")
    ap.add_argument("--drop", metavar="TYPE.FIELD", help="field to delete for --make-mutant")
    args = ap.parse_args(argv[1:])
    try:
        if args.make_mutant:
            make_mutant(args.prev, args.make_mutant, args.drop)
            return 0
        if args.probe:
            if args.lock is not None and not args.lock.is_file():
                raise OSError(f"--lock {args.lock}: no such file")
            names = write_probe(args.probe, args.prev, args.new, args.lock, all_clients=args.all_clients)
            print(f"probe written: {len(names)} documents, crate {probe_crate_name(args.probe)}")
            return 0
        prev, new = model_of(args.prev), model_of(args.new)
        breaking, compatible = diff(prev, new)
        pv = sm.contracts_version(args.prev / "Cargo.toml")
        nv = sm.contracts_version(args.new / "Cargo.toml")
    except (sm.SchemaError, OSError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for line in breaking:
        print(f"BREAKING   {line}")
    for line in compatible:
        print(f"compatible {line}")
    problem = required_bump_ok(pv, nv, bool(breaking), bool(breaking or compatible))
    print(f"version {pv} -> {nv}: {len(breaking)} breaking, {len(compatible)} compatible change(s)")
    if problem:
        print(f"INCOMPATIBLE: {problem}", file=sys.stderr)
        return 1
    print("compatible")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
