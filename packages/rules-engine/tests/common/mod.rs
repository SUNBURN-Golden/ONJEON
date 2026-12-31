#![allow(dead_code)]
use onjeon_rules_engine::Rule;
use serde_json::{json, Map, Value as J};
use std::collections::{btree_map::Entry, BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

// Deliberate inventory: losing a rule file must not shrink invariant coverage silently.
pub const REAL_RULE_IDS: [&str; 7] = [
    "kb-driver-fine",
    "kb-driver-lawyer-fee",
    "kyobo-1995-cancer-waiting",
    "kyobo-cancer-main-dx",
    "kyobo-small-cancer-skin",
    "kyobo-wholelife-accident-death",
    "kyobo-wholelife-disease-death",
];
// Deliberate inventory of the shared design-validation and engine boundary cases.
pub const REAL_CASE_COUNT: usize = 47 + 86;

pub fn fixtures_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../fixtures/rules")
}

pub fn engine_fixtures_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../rules-engine/tests/fixtures")
}

pub fn rule_json() -> J {
    let s = std::fs::read_to_string(fixtures_dir().join("fixture-rule-001.json"))
        .expect("rule fixture");
    let j: J = serde_json::from_str(&s).expect("valid json");
    assert_eq!(
        j["publication_state"], "fixture_only",
        "fixture-rule-001.json is synthetic and must never be publishable"
    );
    assert_eq!(
        j["example_kind"], "synthetic_not_a_real_product",
        "fixture-rule-001.json must keep its synthetic marker"
    );
    j
}

pub fn cases() -> Vec<J> {
    let v = case_file(std::path::Path::new("fixture-rule-001.cases.json"));
    v["cases"].as_array().expect("cases array").clone()
}

/// Extend a shared case table with engine-owned boundary cases. Supplements inherit the
/// shared file's base inputs and rule ID; their expectations remain hand-authored.
pub fn case_file(relative: &std::path::Path) -> J {
    let file = case_file_in(
        &fixtures_dir(),
        &engine_fixtures_dir().join("cases"),
        relative,
    );
    with_current_harm_inputs(file, relative)
}

/// Load the shared cases alone for comparison against the same current rules.
pub fn shared_case_file(relative: &Path) -> J {
    let file = load_json(&fixtures_dir().join(relative));
    with_current_harm_inputs(file, relative)
}

fn with_current_harm_inputs(mut file: J, relative: &Path) -> J {
    if let Some(base) = file.get_mut("base").and_then(J::as_object_mut) {
        if let Some(legacy) = base.remove("harmed_by_beneficiary_or_contractor") {
            // These two historical base rows explicitly prescribe no intentional harm.
            // The revised rules themselves require separate facts at the input boundary.
            assert_eq!(
                legacy,
                false,
                "{}: historical no-harm base",
                relative.display()
            );
            base.insert("intentional_contractor_harm".into(), json!(false));
            base.insert("beneficiary_harm_excludes_payout".into(), json!(false));
        }
    }
    file
}

/// The same loader with isolated fixture roots for harness regression tests.
pub fn case_file_in(shared: &Path, supplements: &Path, relative: &Path) -> J {
    let shared_path = shared.join(relative);
    let mut file = load_json(&shared_path);
    let uses_base = file.get("base").is_some();
    validate_case_keys(&file, uses_base, &shared_path);
    validate_rule_ids(&file, &shared_path, file["rule_id"].as_str());
    let supplement = supplements.join(relative);
    if supplement.exists() {
        let extra = load_json(&supplement);
        validate_case_keys(&extra, uses_base, &supplement);
        validate_rule_ids(&extra, &supplement, file["rule_id"].as_str());
        extend_case_file(&mut file, &extra, relative);
        // Supplements inherit the shared declaration, including its allowed rule IDs.
        validate_rule_ids(&file, &supplement, file["rule_id"].as_str());
    }
    file
}

/// An optional multi-rule inventory must name exactly the rules exercised by the
/// table. Check before merging too, so supplements cannot hide lost shared coverage.
fn validate_rule_ids(file: &J, path: &Path, default_rule_id: Option<&str>) {
    let Some(ids) = file.get("rule_ids") else {
        return;
    };
    let ids = ids
        .as_array()
        .filter(|ids| !ids.is_empty())
        .unwrap_or_else(|| panic!("{}: rule_ids must be a nonempty array", path.display()));
    let mut declared = BTreeSet::new();
    for (index, id) in ids.iter().enumerate() {
        let id = id
            .as_str()
            .filter(|id| !id.trim().is_empty())
            .unwrap_or_else(|| {
                panic!(
                    "{}: rule_ids[{index}] must be a nonblank string",
                    path.display()
                )
            });
        assert!(
            declared.insert(id),
            "{}: duplicate rule_ids entry `{id}`",
            path.display()
        );
    }
    let mut exercised = BTreeSet::new();
    for (index, case) in file["cases"]
        .as_array()
        .expect("validated cases")
        .iter()
        .enumerate()
    {
        let id = case["rule"]
            .as_str()
            .or(default_rule_id)
            .unwrap_or_else(|| panic!("{}: cases[{index}] names no rule", path.display()));
        assert!(
            declared.contains(id),
            "{}: cases[{index}] rule `{id}` is not declared in rule_ids",
            path.display()
        );
        exercised.insert(id);
    }
    assert_eq!(
        declared,
        exercised,
        "{}: rule_ids must equal the rules exercised by cases",
        path.display()
    );
}

/// Case fields are format-specific: accepting an unused field can hide a misspelled
/// override or make a real-clause case run against the base inputs accidentally.
pub fn validate_case_keys(file: &J, uses_base: bool, path: &Path) {
    let cases = file["cases"]
        .as_array()
        .unwrap_or_else(|| panic!("{}: cases must be an array", path.display()));
    for (index, case) in cases.iter().enumerate() {
        let context = format!("{}: cases[{index}] ({})", path.display(), case["id"]);
        let fields = case
            .as_object()
            .unwrap_or_else(|| panic!("{context}: case must be an object"));
        for key in fields.keys() {
            let allowed = matches!(key.as_str(), "id" | "note" | "expect")
                || if uses_base {
                    matches!(key.as_str(), "rule" | "set")
                } else {
                    key == "inputs"
                };
            assert!(allowed, "{context}: unknown case key `{key}`");
        }
        if uses_base {
            if let Some(set) = fields.get("set") {
                assert!(set.is_object(), "{context}: set must be an object");
            }
        }
    }
}

pub fn extend_case_file(file: &mut J, extra: &J, relative: &std::path::Path) {
    let cases = file["cases"].as_array_mut().expect("cases array");
    let mut ids: std::collections::BTreeSet<String> = cases
        .iter()
        .map(|c| c["id"].as_str().expect("case ID").to_string())
        .collect();
    for case in extra["cases"].as_array().expect("supplement cases array") {
        let id = case["id"].as_str().expect("supplement case ID");
        assert!(
            ids.insert(id.to_string()),
            "{}: duplicate case ID {id}",
            relative.display()
        );
        cases.push(case.clone());
    }
}

/// Observed result in the same shape as the `expect` block of a case.
pub fn observe(rule: &Rule, inputs: &J) -> J {
    let r = rule
        .evaluate(inputs)
        .expect("evaluation must not error on fixture inputs");
    json!({
        "eligibility": serde_json::to_value(r.eligibility).unwrap().as_str().unwrap().to_string(),
        "payout": serde_json::to_value(&r.payout).unwrap(),
        "missing_inputs": r.missing_inputs,
    })
}

/// `observe` plus the audit fields a regression could silently change: the evaluation
/// `trace`, `rule_content_hash` and `input_snapshot_hash`.
pub fn observe_full(rule: &Rule, inputs: &J) -> J {
    let r = rule
        .evaluate(inputs)
        .expect("evaluation must not error on fixture inputs");
    let mut out = observe(rule, inputs);
    out["trace"] = serde_json::to_value(&r.trace).unwrap();
    out["rule_content_hash"] = json!(r.rule_content_hash);
    out["input_snapshot_hash"] = json!(r.input_snapshot_hash);
    out
}

pub fn case_passes(rule: &Rule, case: &J) -> bool {
    observe(rule, &case["inputs"]) == case["expect"]
}

pub fn real_dir() -> PathBuf {
    fixtures_dir().join("real")
}

pub fn load_json(path: &PathBuf) -> J {
    serde_json::from_str(&std::fs::read_to_string(path).expect("readable")).expect("valid json")
}

pub fn rule_replacements() -> J {
    serde_json::from_str(include_str!("../../fixtures/rules/replacements.json")).unwrap()
}

/// Apply the pinned v1 correction to the current revision without reverting its harm inputs.
pub fn real_rules() -> BTreeMap<String, Rule> {
    let mut rules = real_rules_in(&real_dir());
    let mut revisions = real_rules_in(&engine_fixtures_dir().join("real"));
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    for (id, entry) in rule_replacements()["replacements"].as_object().unwrap() {
        let shared = &rules[id];
        let superseded = load_json(&root.join(entry["supersedes"].as_str().unwrap()));
        assert_eq!(&superseded, shared.source_json(), "{id}: wrong original");
        assert_eq!(shared.content_hash(), entry["previous_content_hash"]);

        let mut replacement = load_json(&root.join(entry["source"].as_str().unwrap()));
        let rule = Rule::from_json(&replacement).unwrap();
        assert_eq!(rule.rule_id(), id);
        assert_eq!(rule.publication_state(), "fixture_only");
        assert_eq!(rule.content_hash(), entry["content_hash"]);
        let guard = replacement["eligibility"]["all"]
            .as_array_mut()
            .unwrap()
            .remove(0);
        assert_eq!(guard, json!({"gte": ["death_date", "coverage_start_date"]}));
        assert_eq!(
            replacement, superseded,
            "{id}: unexpected replacement changes"
        );

        let revision = revisions
            .get_mut(id)
            .expect("replacement needs a current revision");
        let mut current = revision.source_json().clone();
        // Keep existing child indices stable for the logical mutation inventory.
        current["eligibility"]["all"]
            .as_array_mut()
            .unwrap()
            .push(guard);
        *revision = Rule::from_json(&current).unwrap();
    }
    for (id, revision) in revisions {
        let original = rules
            .get_mut(&id)
            .expect("revision must have a shared original");
        assert_ne!(original.rule_version(), revision.rule_version(), "{id}");
        *original = revision;
    }
    rules
}

pub fn real_rules_in(dir: &Path) -> BTreeMap<String, Rule> {
    let mut out = BTreeMap::new();
    let mut paths: Vec<_> = std::fs::read_dir(dir)
        .unwrap()
        .map(|e| e.unwrap().path())
        .collect();
    paths.sort();
    for p in paths {
        let name = p.file_name().unwrap().to_string_lossy().to_string();
        if name.ends_with(".json") && !name.ends_with(".cases.json") {
            let rule = Rule::from_json(&load_json(&p)).unwrap_or_else(|e| panic!("{name}: {e}"));
            let entry = match out.entry(rule.rule_id().to_string()) {
                Entry::Vacant(entry) => entry,
                Entry::Occupied(entry) => {
                    panic!("{}: duplicate rule_id `{}`", p.display(), entry.key())
                }
            };
            assert_eq!(
                p.file_stem().and_then(|s| s.to_str()),
                Some(rule.rule_id()),
                "{}: file name must equal rule_id `{}` plus .json",
                p.display(),
                rule.rule_id()
            );
            entry.insert(rule);
        }
    }
    out
}

/// A case's `base` inputs with its per-case `set` overrides applied.
pub fn merged(base: &J, set: Option<&J>) -> J {
    let mut m: Map<String, J> = base.as_object().cloned().unwrap_or_default();
    if let Some(J::Object(s)) = set {
        for (k, v) in s {
            m.insert(k.clone(), v.clone());
        }
    }
    J::Object(m)
}

/// Every case of every `real/*.cases.json` as `(case, rule_id, full inputs)`.
pub fn real_cases() -> Vec<(J, String, J)> {
    real_cases_from(case_file)
}

/// Read the same shared tables with a selectable loader for shared-only controls.
pub fn real_cases_from(load: impl Fn(&Path) -> J) -> Vec<(J, String, J)> {
    let mut paths: Vec<PathBuf> = std::fs::read_dir(real_dir())
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.to_string_lossy().ends_with(".cases.json"))
        .collect();
    paths.sort();
    let mut out = Vec::new();
    for p in paths {
        let file = load(p.strip_prefix(fixtures_dir()).unwrap());
        for case in file["cases"].as_array().unwrap() {
            let rule_id = case["rule"]
                .as_str()
                .or_else(|| file["rule_id"].as_str())
                .unwrap_or_else(|| panic!("{}: case {} names no rule", p.display(), case["id"]))
                .to_string();
            let inputs = merged(&file["base"], case.get("set"));
            out.push((case.clone(), rule_id, inputs));
        }
    }
    out
}
