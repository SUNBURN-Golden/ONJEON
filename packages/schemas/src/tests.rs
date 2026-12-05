use crate::checks::*;
use crate::*;
use serde::{de::DeserializeOwned, Serialize};
use serde_json::{json, Value};
use std::path::PathBuf;

macro_rules! fixture {
    ($name:literal) => {
        include_str!(concat!(
            "../codegen/tests/fixtures/",
            $name,
            ".fixture.json"
        ))
    };
}

#[path = "view_model_tests.rs"]
mod view_model_tests;

#[path = "../../rules-engine/tests/common/mod.rs"]
mod engine_fixtures;

fn schemas_dir() -> PathBuf {
    // Cargo runs unit tests from the package directory. A binary reused from a
    // shared target must read the checkout under test, even if built elsewhere.
    std::env::current_dir().expect("schema package directory")
}

/// JSON has one number type: `12` and `12.0` are the same value (display-only 만원 fields are f64).
fn canon(v: Value) -> Value {
    match v {
        Value::Number(n) => json!(n.as_f64().unwrap()),
        Value::Array(a) => Value::Array(a.into_iter().map(canon).collect()),
        Value::Object(o) => Value::Object(o.into_iter().map(|(k, v)| (k, canon(v))).collect()),
        other => other,
    }
}

/// Parse into the typed contract and back; nothing may be lost, renamed or added.
fn round_trip<T: DeserializeOwned + Serialize>(src: &str) -> T {
    let original: Value = serde_json::from_str(src).unwrap();
    let typed: T = serde_json::from_value(original.clone())
        .unwrap_or_else(|e| panic!("fixture does not deserialize: {e}"));
    assert_eq!(
        canon(serde_json::to_value(&typed).unwrap()),
        canon(original),
        "round trip changed the document"
    );
    typed
}

#[test]
fn every_fixture_round_trips_through_its_type() {
    round_trip::<Assertion>(fixture!("Assertion.relation"));
    round_trip::<Assertion>(fixture!("Assertion.value"));
    round_trip::<ReleaseManifest>(fixture!("ReleaseManifest"));
    round_trip::<EvaluationResult>(fixture!("EvaluationResult.payable"));
    round_trip::<EvaluationResult>(fixture!("EvaluationResult.undetermined"));
    round_trip::<ScenarioResult>(fixture!("ScenarioResult.evaluated"));
    round_trip::<ScenarioResult>(fixture!("ScenarioResult.blocked"));
    round_trip::<CoverageDetail>(fixture!("CoverageDetail"));
    round_trip::<CompareView>(fixture!("CompareView"));
    round_trip::<PlanView>(fixture!("PlanView"));
    round_trip::<EvidenceView>(fixture!("EvidenceView"));
    round_trip::<NeedResult>(fixture!("NeedResult"));
    round_trip::<PremiumObservation>(fixture!("PremiumObservation.raw"));
    round_trip::<PremiumObservation>(fixture!("PremiumObservation.full"));
    round_trip::<PremiumObservation>(fixture!("PremiumObservation.unavailable"));
    round_trip::<ContractSnapshot>(fixture!("ContractSnapshot"));
    round_trip::<ErrorResponse>(fixture!("ErrorResponse"));
}

#[test]
fn unknown_enum_values_are_errors_not_defaults() {
    let mut a: Value = serde_json::from_str(fixture!("Assertion.relation")).unwrap();
    a["criticality"] = json!("c9");
    assert!(serde_json::from_value::<Assertion>(a).is_err());

    let mut p: Value = serde_json::from_str(fixture!("PlanView")).unwrap();
    p["groups"][0]["plan_action"] = json!("estimated");
    assert!(serde_json::from_value::<PlanView>(p).is_err());

    // a retired price basis stays rejected
    let mut o: Value = serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    o["price_basis"] = json!("estimated_range");
    assert!(serde_json::from_value::<PremiumObservation>(o).is_err());
}

#[test]
fn public_coverage_cannot_round_trip_a_personal_dependency() {
    let scenario: ScenarioResult = round_trip(fixture!("ScenarioResult.blocked"));
    let dependency = scenario.dependency.unwrap();
    assert!(!dependency.excluded_contracts.is_empty());
    let fixture: Value = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    let mut input = fixture.clone();
    input["layers"][0]["lines"][0]["dependency"] = json!(dependency);
    let decoded: CoverageDetail = serde_json::from_value(input).unwrap();
    assert_eq!(serde_json::to_value(decoded).unwrap(), fixture);
}

#[test]
fn release_members_reject_private_namespaces_when_decoded_or_constructed() {
    let manifest: Value = serde_json::from_str(fixture!("ReleaseManifest")).unwrap();
    let members = manifest["members"].as_object().unwrap();
    assert_eq!(members.values().filter(|v| v.is_array()).count(), 10);
    for (field, _) in members.iter().filter(|(_, v)| v.is_array()) {
        let mut input = manifest.clone();
        for namespace in ["contract", "person", "upload", "del", "consent", "assume"] {
            for id in [
                format!("{namespace}:01ARZ3NDEKTSV4RRFFQ69G5FAV"),
                format!("ref/{}:malformed", namespace.to_ascii_uppercase()),
            ] {
                input["members"][field] = json!([id]);
                assert!(
                    serde_json::from_value::<ReleaseManifest>(input.clone()).is_err(),
                    "{field}: {id}"
                );
                assert!(PublicIdentifier::try_from(id).is_err());
            }
        }
    }
    for id in [
        "",
        "node:two words",
        "node:x\n",
        "node:x\u{85}",
        "node:x\u{feff}",
    ] {
        assert!(PublicIdentifier::try_from(id.to_owned()).is_err(), "{id:?}");
    }
    let public_id = PublicIdentifier::try_from("model:v1".to_owned()).unwrap();
    assert_eq!(public_id.as_str(), "model:v1");
}

#[test]
fn release_criteria_member_is_checked_on_decode_and_construction() {
    let mut input: Value = serde_json::from_str(fixture!("ReleaseManifest")).unwrap();
    let reference = CriteriaReleaseId::try_from("crel:20261001-1".to_owned()).unwrap();
    assert_eq!(reference.as_str(), input["members"]["criteria_release_ref"]);
    for bad in [
        "person:01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "crel:20261001-",
        "crel:20261001-1\n",
    ] {
        input["members"]["criteria_release_ref"] = json!(bad);
        assert!(serde_json::from_value::<ReleaseManifest>(input.clone()).is_err());
        assert!(CriteriaReleaseId::try_from(bad.to_owned()).is_err());
    }
    input["members"]
        .as_object_mut()
        .unwrap()
        .remove("criteria_release_ref");
    let mut manifest: ReleaseManifest = serde_json::from_value(input.clone()).unwrap();
    assert_eq!(serde_json::to_value(&manifest).unwrap(), input);
    manifest.members.criteria_release_ref = Some(reference);
    assert_eq!(
        serde_json::to_value(&manifest).unwrap()["members"]["criteria_release_ref"],
        "crel:20261001-1"
    );
}

#[test]
fn public_calculations_serialize_without_personal_dependencies() {
    let scenario = round_trip::<PublicScenarioResult>(fixture!("PublicScenarioResult.blocked"));
    assert!(check_public_scenario_result(&scenario).is_empty());
    let personal: Value = serde_json::from_str(fixture!("ScenarioResult.blocked")).unwrap();
    let converted: PublicScenarioResult = serde_json::from_value(personal.clone()).unwrap();
    assert_eq!(scenario, converted);
    let scenario_with_evaluation =
        round_trip::<PublicScenarioResult>(fixture!("PublicScenarioResult.evaluated"));
    assert!(check_public_scenario_result(&scenario_with_evaluation).is_empty());

    let mut need: Value = serde_json::from_str(fixture!("PublicNeedResult")).unwrap();
    let public_need = round_trip::<PublicNeedResult>(fixture!("PublicNeedResult"));
    need["dependency"]["excluded_contracts"] = personal["dependency"]["excluded_contracts"].clone();
    let decoded: PublicNeedResult = serde_json::from_value(need).unwrap();
    assert_eq!(public_need, decoded);
}

#[test]
fn nested_calculation_identifiers_reject_private_ids_in_public_results() {
    let private_id = json!("raw:PERSON:01ARZ3NDEKTSV4RRFFQ69G5FAV");
    let mut blocked: Value = serde_json::from_str(fixture!("ScenarioResult.blocked")).unwrap();
    blocked["blocked_by"][0]["held_conclusions"][0] = private_id.clone();
    assert!(serde_json::from_value::<PublicScenarioResult>(blocked.clone()).is_err());
    let personal: ScenarioResult = serde_json::from_value(blocked.clone()).unwrap();
    assert_eq!(serde_json::to_value(personal).unwrap(), blocked);

    let mut need: Value = serde_json::from_str(fixture!("PublicNeedResult")).unwrap();
    need["decisive_inputs"][0]["input"] = private_id.clone();
    assert!(serde_json::from_value::<PublicNeedResult>(need).is_err());

    let mut evaluated: Value =
        serde_json::from_str(fixture!("PublicScenarioResult.evaluated")).unwrap();
    evaluated["evaluation"]["rule_id"] = private_id;
    assert!(serde_json::from_value::<PublicScenarioResult>(evaluated).is_err());
}

#[test]
fn public_evaluation_checks_evidence_inputs_and_trace_without_changing_personal_results() {
    let mut evaluated: Value =
        serde_json::from_str(fixture!("PublicScenarioResult.evaluated")).unwrap();
    evaluated["evaluation"]["missing_inputs"] = json!(["payment_count"]);
    evaluated["evaluation"]["amount_issues"] =
        json!([{"code": "zero_denominator", "path": "amount.then"}]);
    let valid: PublicScenarioResult = serde_json::from_value(evaluated.clone()).unwrap();
    assert_eq!(serde_json::to_value(valid).unwrap(), evaluated);

    let private_id = "context:CoNtRaCt:01ARZ3NDEKTSV4RRFFQ69G5FAV";
    let private_text = format!("amount check\nresult: {private_id}");
    for (pointer, value) in [
        ("/evaluation/evidence_refs/0", private_id),
        ("/evaluation/missing_inputs/0", private_id),
        ("/evaluation/amount_issues/0/path", private_id),
        ("/evaluation/trace/0/path", private_id),
        ("/evaluation/trace/0/op", private_id),
        ("/evaluation/trace/0/result", private_text.as_str()),
    ] {
        let mut input = evaluated.clone();
        *input.pointer_mut(pointer).unwrap() = json!(value);
        assert!(
            serde_json::from_value::<PublicScenarioResult>(input.clone()).is_err(),
            "{pointer}"
        );
        let personal: ScenarioResult = serde_json::from_value(input.clone()).unwrap();
        assert_eq!(serde_json::to_value(personal).unwrap(), input);
    }
}

#[test]
fn private_snapshot_sensitivity_and_public_price_basis_are_distinct_types() {
    let mut snapshot: Value = serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    for sensitivity in ContractSnapshotSensitivity::ALL {
        snapshot["sensitivity"] = json!(sensitivity);
        let decoded: ContractSnapshot = serde_json::from_value(snapshot.clone()).unwrap();
        assert_eq!(&decoded.sensitivity, sensitivity);
    }
    for sensitivity in [Sensitivity::PublicProduct, Sensitivity::GeneticPrivate] {
        snapshot["sensitivity"] = json!(sensitivity);
        assert!(serde_json::from_value::<ContractSnapshot>(snapshot.clone()).is_err());
    }
    let mut premium: Value = serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    for basis in PublicPriceBasis::ALL {
        premium["price_basis"] = json!(basis);
        let decoded: PremiumObservation = serde_json::from_value(premium.clone()).unwrap();
        assert_eq!(&decoded.price_basis, basis);
    }
    for basis in [PriceBasis::ContractObserved, PriceBasis::Quoted] {
        premium["price_basis"] = json!(basis);
        assert!(serde_json::from_value::<PremiumObservation>(premium.clone()).is_err());
    }
}

#[test]
fn snapshot_lists_decode_only_structured_conditions_and_counters() {
    let fixture: Value = serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    for (field, invalid) in [
        (
            "special_conditions",
            vec![json!("memo"), json!({"kind": ["exclusion"]}), json!({})],
        ),
        (
            "usage_counters",
            vec![
                json!(null),
                json!({"kind": "claims"}),
                json!({"kind": "claims", "count": 1.5}),
            ],
        ),
    ] {
        for item in invalid {
            let mut input = fixture.clone();
            input[field] = json!([item]);
            assert!(
                serde_json::from_value::<ContractSnapshot>(input).is_err(),
                "{field}: {item:?}"
            );
        }
    }
}

#[test]
fn missing_required_field_is_an_error() {
    let mut a: Value = serde_json::from_str(fixture!("Assertion.relation")).unwrap();
    a.as_object_mut().unwrap().remove("evidence");
    assert!(serde_json::from_value::<Assertion>(a).is_err());

    // release_id is required even though it may be null on an evaluation result
    let mut e: Value = serde_json::from_str(fixture!("EvaluationResult.payable")).unwrap();
    assert!(e["release_id"].is_null());
    e["release_id"] = json!(5);
    assert!(serde_json::from_value::<EvaluationResult>(e.clone()).is_err());
    // null is a value; an absent key is not
    e.as_object_mut().unwrap().remove("release_id");
    assert!(serde_json::from_value::<EvaluationResult>(e).is_err());
}

#[test]
fn unknown_fields_are_ignored_so_minor_additions_do_not_break_old_clients() {
    let mut a: Value = serde_json::from_str(fixture!("Assertion.relation")).unwrap();
    a["added_in_a_later_minor"] = json!(true);
    let typed: Assertion = serde_json::from_value(a).unwrap();
    assert_eq!(typed.criticality, Criticality::C0);
}

#[test]
fn generated_enums_equal_the_vocabulary_exactly() {
    let path = schemas_dir().join("vocabulary.json");
    let vocab: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    assert_eq!(VOCABULARY_VERSION, vocab["version"].as_str().unwrap());
    let from_json: Vec<(String, Vec<String>)> = vocab["axes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|a| {
            (
                a["id"].as_str().unwrap().to_string(),
                a["values"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|v| v["code"].as_str().unwrap().to_string())
                    .collect(),
            )
        })
        .collect();
    let generated: Vec<(String, Vec<String>)> = axes()
        .into_iter()
        .map(|(id, codes)| {
            (
                id.to_string(),
                codes.into_iter().map(str::to_string).collect(),
            )
        })
        .collect();
    assert_eq!(generated, from_json, "generated code is stale: run gen.sh");
}

#[test]
fn enum_serialization_uses_the_vocabulary_code() {
    assert_eq!(serde_json::to_string(&Tri::True).unwrap(), "\"true\"");
    assert_eq!(
        serde_json::to_string(&PriceBasis::TableDerived).unwrap(),
        "\"table_derived\""
    );
    assert_eq!(DiffType::NewWaiting.as_str(), "new_waiting");
}

#[test]
fn vocabulary_metadata_preserves_labels_and_rejects_aliases_on_the_wire() {
    assert_eq!(DisplayStatus::InputMissing.screen_ko(), Some("입력 필요"));
    assert_eq!(Tri::True.screen_ko(), None);
    assert!(DisplayStatus::Confirmed.deprecated_aliases().is_empty());
    assert_eq!(
        HostAccess::TlsError.deprecated_aliases(),
        &["ssl_legacy_renegotiation", "tls_handshake_fail"]
    );
    assert_eq!(
        DisplayStatus::InputMissing.deprecated_aliases(),
        &["confirm_input"]
    );
    for alias in DisplayStatus::InputMissing.deprecated_aliases() {
        assert!(serde_json::from_value::<DisplayStatus>(json!(alias)).is_err());
    }
    assert_eq!(json!(DisplayStatus::InputMissing), "input_missing");
    assert_eq!(
        DiffType::NewWaiting.group().screen_ko(),
        Some("줄어드는 것")
    );
}

#[test]
fn vocabulary_mappings_match_the_registry() {
    let vocab: Value = serde_json::from_str(include_str!("../vocabulary.json")).unwrap();
    let values = |axis_id: &str| {
        vocab["axes"]
            .as_array()
            .unwrap()
            .iter()
            .find(|axis| axis["id"] == axis_id)
            .unwrap()["values"]
            .as_array()
            .unwrap()
    };
    for value in values(HostAccess::AXIS) {
        let access: HostAccess = serde_json::from_value(value["code"].clone()).unwrap();
        assert_eq!(json!(access.maps_to()), value["maps_to"], "{access:?}");
        assert_eq!(
            access.screen_ko(),
            value["screen_ko"].as_str(),
            "{access:?}"
        );
        assert_eq!(
            json!(access.deprecated_aliases()),
            value["deprecated_aliases"],
            "{access:?}"
        );
        for alias in access.deprecated_aliases() {
            assert!(serde_json::from_value::<HostAccess>(json!(alias)).is_err());
        }
    }
    for value in values(DiffType::AXIS) {
        let diff: DiffType = serde_json::from_value(value["code"].clone()).unwrap();
        assert_eq!(json!(diff.group()), value["group"], "{diff:?}");
        assert_eq!(diff.screen_ko(), value["screen_ko"].as_str(), "{diff:?}");
    }
}

#[test]
fn generated_files_are_up_to_date() {
    let status = std::process::Command::new("python3")
        .arg("-I")
        .arg(schemas_dir().join("codegen/gen.py"))
        .arg("--check")
        .status()
        .expect("python3 is required to check generated files");
    assert!(
        status.success(),
        "generated files are stale: run `bash packages/schemas/codegen/gen.sh`"
    );
}

#[test]
fn python_codegen_suite_passes() {
    let status = std::process::Command::new("python3")
        .args(["-I", "-m", "unittest", "discover", "-s"])
        .arg(schemas_dir().join("codegen/tests"))
        .status()
        .expect("python3 is required to run the codegen suite");
    assert!(status.success(), "packages/schemas/codegen/tests failed");
}

#[test]
fn python_codegen_suite_uses_the_runtime_package_directory() {
    let output = std::process::Command::new("python3")
        .args([
            "-I",
            "-c",
            r#"
import pathlib
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as directory:
    suite = pathlib.Path(directory, "codegen", "tests")
    suite.mkdir(parents=True)
    marker = "runtime schema checkout probe executed"
    (suite / "test_checkout.py").write_text(
        "import unittest\n"
        "class RuntimeCheckout(unittest.TestCase):\n"
        f"    def test_checkout(self): print({marker!r})\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.argv[1], "--exact", "tests::python_codegen_suite_passes", "--nocapture"],
        cwd=directory, capture_output=True, text=True,
    )
    if result.returncode != 0 or marker not in result.stdout.splitlines():
        sys.exit(result.stdout + result.stderr)
"#,
        ])
        .arg(std::env::current_exe().expect("Rust test executable"))
        .output()
        .expect("python3 is required to probe the codegen suite");
    assert!(
        output.status.success(),
        "codegen suite did not run from the runtime package directory:\n{}{}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

/// A deleted field must fail the compatibility check (structural diff and compile probe).
#[test]
fn compat_check_selftest_detects_a_deleted_field() {
    let status = std::process::Command::new("bash")
        .arg(schemas_dir().join("codegen/check_compat.sh"))
        .arg("--selftest")
        .status()
        .expect("bash is required to run the compat self-test");
    assert!(status.success(), "check_compat.sh --selftest failed");
}

#[test]
fn contracts_version_matches_the_generated_clients() {
    let ts =
        std::fs::read_to_string(schemas_dir().join("codegen/generated/ts/package.json")).unwrap();
    assert!(ts.contains(&format!("\"version\": \"{CONTRACTS_VERSION}\"")));
}

// ---- wire compatibility with the real rule engine -----------------------

#[test]
fn rule_engine_output_deserializes_into_evaluation_result() {
    use engine_fixtures::{cases, real_cases, real_rules, rule_json, REAL_CASE_COUNT};
    use onjeon_rules_engine::Rule;

    let synthetic = Rule::from_json(&rule_json()).unwrap();
    let rules = real_rules();
    let synthetic_cases = cases();
    let real_cases = real_cases();
    assert_eq!(real_cases.len(), REAL_CASE_COUNT);
    let manifest: ReleaseManifest = serde_json::from_str(fixture!("ReleaseManifest")).unwrap();
    let synthetic_inputs = synthetic_cases
        .iter()
        .map(|case| (&synthetic, &case["inputs"]));
    let real_inputs = real_cases
        .iter()
        .map(|(_, id, inputs)| (&rules[id], inputs));
    for (rule, inputs) in synthetic_inputs.chain(real_inputs) {
        let result = rule.evaluate(inputs).unwrap();
        let wire = serde_json::to_string(&result).unwrap();
        let typed = round_trip::<EvaluationResult>(&wire);
        assert_eq!(typed.engine_version.as_str(), manifest.engine_version);
        assert_eq!(
            check_evaluation_result(&typed),
            vec![],
            "engine result breaks a contract invariant: {wire}"
        );
        let effect = typed
            .contract_effect
            .expect("the current engine reports contract_effect for rule-0.1 fixtures");
        assert_eq!(effect.kind, CONTRACT_EFFECT_NONE, "{wire}");
    }
}

#[test]
fn rule_02_contract_effects_round_trip() {
    use onjeon_rules_engine::Rule;
    let rule = json!({
        "rule_id": "contract-effect-probe", "rule_version": "1", "schema_version": "rule-0.2",
        "inputs": {"hit": "bool", "insured_amount_krw": "money_krw"},
        "eligibility": "hit", "amount": "insured_amount_krw",
        "contract_effect": "void_refund_premium",
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "evidence_refs": [], "publication_state": "fixture_only"
    });
    let rule = Rule::from_json(&rule).expect("the current engine must load the rule-0.2 fixture");
    let shapes = [
        (
            json!({"hit": true, "insured_amount_krw": 100}),
            Tri::True,
            CONTRACT_EFFECT_APPLIES,
            Some("void_refund_premium"),
            None,
        ),
        (
            json!({"hit": false}),
            Tri::False,
            CONTRACT_EFFECT_NONE,
            None,
            None,
        ),
        (
            json!({"insured_amount_krw": 100}),
            Tri::Unknown,
            CONTRACT_EFFECT_UNDETERMINED,
            None,
            Some("void_refund_premium"),
        ),
    ];
    for (inputs, eligibility, kind, effect, conditional) in shapes {
        let wire = serde_json::to_string(&rule.evaluate(&inputs).unwrap()).unwrap();
        let typed = round_trip::<EvaluationResult>(&wire);
        assert_eq!(typed.eligibility, eligibility, "{wire}");
        assert_eq!(check_evaluation_result(&typed), vec![], "{wire}");
        let ce = typed
            .contract_effect
            .expect("a rule-0.2 engine reports contract_effect");
        assert_eq!(ce.kind, kind);
        assert_eq!(ce.effect.as_deref(), effect);
        assert_eq!(ce.conditional_effect.as_deref(), conditional);
    }
}

#[test]
fn engine_payout_kinds_are_the_contract_payout_axis() {
    use onjeon_rules_engine::Rule;
    let dir = schemas_dir().join("../fixtures/rules");
    let rule_src = std::fs::read_to_string(dir.join("fixture-rule-001.json")).unwrap();
    let rule = Rule::from_json(&serde_json::from_str(&rule_src).unwrap()).unwrap();
    let cases: Value = serde_json::from_str(
        &std::fs::read_to_string(dir.join("fixture-rule-001.cases.json")).unwrap(),
    )
    .unwrap();
    let mut seen = std::collections::BTreeSet::new();
    for case in cases["cases"].as_array().unwrap() {
        let wire = serde_json::to_value(rule.evaluate(&case["inputs"]).unwrap()).unwrap();
        let typed: EvaluationResult = serde_json::from_value(wire).unwrap();
        seen.insert(typed.payout.kind.as_str());
    }
    let all: std::collections::BTreeSet<_> = Payout::ALL.iter().map(|p| p.as_str()).collect();
    assert_eq!(seen, all, "fixture cases should exercise every payout kind");
}

// ---- cross-field invariants ----------------------------------------------

fn assertion() -> Assertion {
    serde_json::from_str(fixture!("Assertion.relation")).unwrap()
}

#[test]
fn fixture_assertion_is_valid_but_never_accepted() {
    assert!(check_assertion(&assertion()).is_empty());
    let mut a = assertion();
    a.review_status = ReviewStatus::Accepted;
    a.review_decision_id = Some(format!("rd:{}", "01ARZ3NDEKTSV4RRFFQ69G5FAV"));
    let rules: Vec<_> = check_assertion(&a).iter().map(|v| v.rule).collect();
    assert_eq!(rules, vec!["chk_fixture_never_accepted"]);
}

#[test]
fn accepted_assertion_needs_a_review_decision() {
    let mut a = assertion();
    a.origin = AssertionOrigin::Pipeline;
    a.review_status = ReviewStatus::Accepted;
    let rules: Vec<_> = check_assertion(&a).iter().map(|v| v.rule).collect();
    assert_eq!(rules, vec!["chk_accepted_needs_decision"]);
    a.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAV".into());
    assert!(check_assertion(&a).is_empty());
}

#[test]
fn assertion_is_a_relation_or_a_value_never_both_or_neither() {
    let mut a = assertion();
    a.value = serde_json::from_str::<Assertion>(fixture!("Assertion.value"))
        .unwrap()
        .value;
    assert_eq!(check_assertion(&a)[0].rule, "assertion_object_xor_value");
    a.object = None;
    a.value = None;
    assert_eq!(check_assertion(&a)[0].rule, "assertion_object_xor_value");
}

#[test]
fn premium_amount_and_reason_follow_value_state() {
    let known: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    for value_state in [ValueState::Observed, ValueState::Derived] {
        let mut observation = known.clone();
        observation.value_state = value_state;
        observation.raw_amount = Some(0);
        assert!(
            check_premium_observation(&observation).is_empty(),
            "{value_state:?}"
        );

        observation.unknown_reason = Some("A reason would contradict a known amount".into());
        assert_eq!(
            check_premium_observation(&observation)[0].rule,
            "chk_premium_unknown_reason_matches_value_state",
            "{value_state:?}"
        );

        observation.unknown_reason = None;
        observation.raw_amount = None;
        assert_eq!(
            check_premium_observation(&observation)[0].rule,
            "chk_premium_amount_matches_value_state",
            "{value_state:?}"
        );
    }

    let unavailable: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.unavailable")).unwrap();
    for value_state in [
        ValueState::NotFound,
        ValueState::Unreadable,
        ValueState::Conflicting,
        ValueState::NotApplicable,
        ValueState::NotDisclosed,
    ] {
        let mut observation = unavailable.clone();
        observation.value_state = value_state;
        assert!(
            check_premium_observation(&observation).is_empty(),
            "{value_state:?}"
        );

        for raw_amount in [0, 51_290] {
            observation.raw_amount = Some(raw_amount);
            assert_eq!(
                check_premium_observation(&observation)[0].rule,
                "chk_premium_amount_matches_value_state",
                "{value_state:?} with amount {raw_amount}"
            );
        }

        observation.raw_amount = None;
        for unknown_reason in [None, Some(String::new()), Some(" \t\n".into())] {
            observation.unknown_reason = unknown_reason;
            assert_eq!(
                check_premium_observation(&observation)[0].rule,
                "chk_premium_unknown_reason_matches_value_state",
                "{value_state:?} with reason {:?}",
                observation.unknown_reason
            );
        }
    }
}

#[test]
fn premium_comparison_eligibility_needs_the_full_condition_set() {
    let raw: PremiumObservation = serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    assert!(
        check_premium_observation(&raw).is_empty(),
        "raw observation with gaps is preserved"
    );
    let full: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.full")).unwrap();
    assert!(check_premium_observation(&full).is_empty());
    assert!(
        !full.comparison_eligible,
        "no fixture file is comparison-eligible: that needs accepted, which origin=fixture never is"
    );

    let eligible = eligible_premium_bundle();
    assert!(check_premium_observation(&eligible).is_empty());

    let mut derived = eligible.clone();
    derived.value_state = ValueState::Derived;
    derived.raw_amount = Some(0);
    assert!(check_premium_observation(&derived).is_empty());
    derived.raw_amount = None;
    assert!(check_premium_observation(&derived)
        .iter()
        .any(|v| v.rule == "chk_premium_raw_vs_eligible"));

    let mut unavailable = eligible.clone();
    unavailable.value_state = ValueState::NotFound;
    unavailable.raw_amount = None;
    unavailable.unknown_reason = Some("No source amount for the selected configuration".into());
    let violations = check_premium_observation(&unavailable);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "chk_premium_raw_vs_eligible");
    unavailable.comparison_eligible = false;
    assert!(check_premium_observation(&unavailable).is_empty());

    let mut still_fixture = eligible.clone();
    still_fixture.origin = ORIGIN_FIXTURE;
    let rules: Vec<_> = check_premium_observation(&still_fixture)
        .iter()
        .map(|v| v.rule)
        .collect();
    assert_eq!(rules, vec!["chk_fixture_never_accepted"]);

    let mut bad = raw.clone();
    bad.comparison_eligible = true;
    let found = check_premium_observation(&bad);
    assert!(found
        .iter()
        .all(|v| v.rule == "chk_premium_raw_vs_eligible"));
    assert_eq!(found.len(), 2, "conditions/as_of gaps and not accepted");

    let mut no_as_of = eligible.clone();
    no_as_of.source_as_of = None;
    assert_eq!(check_premium_observation(&no_as_of).len(), 1);
}

fn eligible_premium_bundle() -> PremiumObservation {
    // Accepted pipeline prices are created in memory, so fixture files remain test-only.
    let mut observation: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.full")).unwrap();
    observation.comparison_eligible = true;
    observation.review_status = ReviewStatus::Accepted;
    observation.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAV".into());
    observation.origin = AssertionOrigin::Pipeline;
    observation
}

#[test]
fn premium_comparison_requires_a_complete_priced_subject_and_source_revision() {
    let eligible = eligible_premium_bundle();
    let json = serde_json::to_value(&eligible).unwrap();
    for field in [
        "product_ref",
        "sales_config_ref",
        "components",
        "source_revision",
        "effective_from",
        "effective_to",
        "payment_cycle",
        "comparison_basis_id",
    ] {
        let mut partial = json.clone();
        partial.as_object_mut().unwrap().remove(field);
        let mut observation = serde_json::from_value(partial).unwrap();
        assert_eq!(
            check_premium_observation(&observation)[0].rule,
            "chk_premium_raw_vs_eligible",
            "{field}"
        );
        observation.comparison_eligible = false;
        assert!(
            check_premium_observation(&observation).is_empty(),
            "{field}"
        );
    }

    let mut no_evidence = eligible.clone();
    no_evidence.evidence.clear();
    assert_eq!(
        check_premium_observation(&no_evidence)[0].rule,
        "chk_premium_raw_vs_eligible"
    );

    let mut partial_amount = eligible.clone();
    partial_amount.components.as_mut().unwrap()[0].insured_amount_krw = None;
    assert_eq!(
        check_premium_observation(&partial_amount)[0].rule,
        "chk_premium_raw_vs_eligible"
    );
    partial_amount.comparison_eligible = false;
    assert!(check_premium_observation(&partial_amount).is_empty());

    let mut partially_identified_bundle = eligible.clone();
    let components = partially_identified_bundle.components.as_mut().unwrap();
    let rider = components.pop().unwrap();
    assert_eq!(
        check_premium_observation(&partially_identified_bundle)[0].rule,
        "chk_premium_raw_vs_eligible"
    );

    let mut single_coverage = partially_identified_bundle;
    single_coverage.package_binding = Some("none".into());
    single_coverage.coverage_ref = Some(rider.cov_ref);
    assert_eq!(
        check_premium_observation(&single_coverage)[0].rule,
        "chk_premium_raw_vs_eligible"
    );
    single_coverage.coverage_ref = Some(
        single_coverage.components.as_ref().unwrap()[0]
            .cov_ref
            .clone(),
    );
    assert!(check_premium_observation(&single_coverage).is_empty());

    let mut scoped_bundle = eligible;
    scoped_bundle.coverage_ref = single_coverage.coverage_ref;
    assert_eq!(
        check_premium_observation(&scoped_bundle)[0].rule,
        "chk_premium_raw_vs_eligible"
    );
}

#[test]
fn premium_rejects_invalid_references_and_duplicate_components() {
    let observation = eligible_premium_bundle();
    let json = serde_json::to_value(observation).unwrap();
    for (field, value, expected) in [
        ("sales_config_ref", "sc:wrong", "chk_premium_priced_subject"),
        ("coverage_ref", "rider label", "chk_premium_priced_subject"),
        (
            "source_revision",
            "https://example.invalid/price",
            "chk_premium_source_revision",
        ),
    ] {
        let mut malformed = json.clone();
        malformed[field] = value.into();
        let observation = serde_json::from_value(malformed).unwrap();
        assert_eq!(
            check_premium_observation(&observation)[0].rule,
            expected,
            "{field}"
        );
    }

    let mut observation: PremiumObservation = serde_json::from_value(json).unwrap();
    let components = observation.components.as_mut().unwrap();
    components[1].cov_ref = components[0].cov_ref.clone();
    assert_eq!(
        check_premium_observation(&observation)[0].rule,
        "chk_premium_priced_subject"
    );
    observation.components.as_mut().unwrap().clear();
    assert_eq!(
        check_premium_observation(&observation)[0].rule,
        "chk_premium_priced_subject"
    );
}

#[test]
fn public_premium_rejects_private_product_comparison_and_condition_references() {
    let input: Value = serde_json::from_str(fixture!("PremiumObservation.full")).unwrap();
    for invalid in [
        "display name",
        "contract:01ARZ3NDEKTSV4RRFFQ69G5FAV",
        "source/PeRsOn:synthetic",
    ] {
        for (field, value) in [
            ("product_ref", json!(invalid)),
            ("comparison_basis_id", json!(invalid)),
            ("condition_sources", json!({"age": invalid})),
        ] {
            let mut malformed = input.clone();
            malformed[field] = value;
            assert!(
                serde_json::from_value::<PremiumObservation>(malformed).is_err(),
                "{field}"
            );
        }
    }
    let premium: PremiumObservation = serde_json::from_value(input.clone()).unwrap();
    assert_eq!(serde_json::to_value(premium).unwrap(), input);
}

#[test]
fn premium_round_trip_keeps_subjects_and_revisions_distinct() {
    let previous: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.full")).unwrap();
    let mut revised = previous.clone();
    revised.id = "premium:01J0000000000000000000000C".into();
    revised.sales_config_ref = Some("sc:01ARZ3NDEKTSV4RRFFQ69G5FAW".into());
    revised.components.as_mut().unwrap()[1].insured_amount_krw = Some(20_000_000);
    revised.effective_from = Some("2026-10-01".into());
    revised.effective_to = Some("2026-12-31".into());
    revised.source_as_of = revised.effective_from.clone();
    let revision = format!("raw:sha256:{}", "f".repeat(64));
    revised.evidence[0].ref_ = revision.clone();
    revised.source_revision = Some(revision);

    let wire = serde_json::to_string(&[&previous, &revised]).unwrap();
    let [old, new]: [PremiumObservation; 2] = serde_json::from_str(&wire).unwrap();
    assert_eq!(old, previous);
    assert_eq!(new, revised);
    assert_eq!(old.raw_amount, new.raw_amount);
    assert_eq!(old.comparison_basis_id, new.comparison_basis_id);
    assert_ne!(old.sales_config_ref, new.sales_config_ref);
    assert_ne!(old.components, new.components);
    assert_ne!(old.effective_from, new.effective_from);
    assert_ne!(old.source_revision, new.source_revision);
}

#[test]
fn premium_effective_period_covers_the_basis_date() {
    let eligible = eligible_premium_bundle();
    // Both bounds are inclusive. Observation and publication are outside the period in this fixture.
    for date in ["2026-06-29", "2026-09-30"] {
        let mut observation = eligible.clone();
        observation.source_as_of = Some(date.into());
        assert!(check_premium_observation(&observation).is_empty(), "{date}");
    }
    for date in ["2026-06-28", "2026-10-01", "2026-06-31"] {
        let mut observation = eligible.clone();
        observation.source_as_of = Some(date.into());
        assert_eq!(
            check_premium_observation(&observation)[0].rule,
            "chk_premium_raw_vs_eligible",
            "{date}"
        );
    }

    for (start, end) in [
        ("2026-07-01", "2026-06-30"),
        ("2026-02-29", "2026-06-30"),
        ("2026-06-29", "2026-09-31"),
    ] {
        let mut observation = eligible.clone();
        observation.comparison_eligible = false;
        observation.effective_from = Some(start.into());
        observation.effective_to = Some(end.into());
        assert_eq!(
            check_premium_observation(&observation)[0].rule,
            "chk_premium_effective_period"
        );
    }

    let mut open_ended = eligible;
    open_ended.effective_open_ended = Some(true);
    assert_eq!(
        check_premium_observation(&open_ended)[0].rule,
        "chk_premium_effective_period"
    );
    open_ended.effective_to = None;
    open_ended.source_as_of = Some("2026-10-01".into());
    assert!(check_premium_observation(&open_ended).is_empty());
    open_ended.effective_open_ended = Some(false);
    assert_eq!(
        check_premium_observation(&open_ended)[0].rule,
        "chk_premium_raw_vs_eligible"
    );
}

#[test]
fn blocked_scenario_carries_no_engine_result() {
    let blocked: ScenarioResult = serde_json::from_str(fixture!("ScenarioResult.blocked")).unwrap();
    assert!(check_scenario_result(&blocked).is_empty());
    let evaluated: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    assert!(check_scenario_result(&evaluated).is_empty());
    let mut bad = evaluated.clone();
    bad.blocked_by = blocked.blocked_by.clone();
    assert_eq!(
        check_scenario_result(&bad)[0].rule,
        "blocked_means_no_engine_call"
    );
}

#[test]
fn evaluation_result_invariants_catch_mismatched_kinds() {
    let payable: EvaluationResult =
        serde_json::from_str(fixture!("EvaluationResult.payable")).unwrap();
    let undetermined: EvaluationResult =
        serde_json::from_str(fixture!("EvaluationResult.undetermined")).unwrap();
    assert!(check_evaluation_result(&payable).is_empty());
    assert!(check_evaluation_result(&undetermined).is_empty());
    let rules = |e: &EvaluationResult| {
        check_evaluation_result(e)
            .iter()
            .map(|v| v.rule)
            .collect::<Vec<_>>()
    };

    let mut e = payable.clone();
    e.eligibility = Tri::False;
    assert_eq!(
        rules(&e),
        vec![
            "payout_matches_eligibility",
            "contract_effect_matches_eligibility"
        ]
    );

    let mut e = payable.clone();
    e.payout.conditional_amount = e.payout.amount.clone();
    assert_eq!(rules(&e), vec!["payout_fields_match_kind"]);

    let mut e = payable.clone();
    e.payout.amount.as_mut().unwrap().min_krw = Some(1);
    assert_eq!(rules(&e), vec!["amount_fields_match_kind"]);

    let mut e = undetermined.clone();
    let a = e.payout.conditional_amount.as_mut().unwrap();
    std::mem::swap(&mut a.min_krw, &mut a.max_krw); // min > max
    assert_eq!(rules(&e), vec!["amount_fields_match_kind"]);

    let mut e = payable.clone();
    let ce = e.contract_effect.as_mut().unwrap();
    ce.conditional_effect = ce.effect.clone();
    assert_eq!(rules(&e), vec!["contract_effect_fields_match_kind"]);

    let mut e = payable.clone();
    e.contract_effect.as_mut().unwrap().kind = "cancelled".into();
    assert_eq!(rules(&e), vec!["contract_effect_kind_known"]);

    let mut e = undetermined.clone();
    e.contract_effect.as_mut().unwrap().kind = "applies".into();
    assert_eq!(
        rules(&e),
        vec![
            "contract_effect_fields_match_kind",
            "contract_effect_matches_eligibility"
        ]
    );
}

#[test]
fn legacy_evaluation_result_without_contract_effect_round_trips() {
    let mut wire: Value = serde_json::from_str(fixture!("EvaluationResult.payable")).unwrap();
    assert!(wire
        .as_object_mut()
        .unwrap()
        .remove("contract_effect")
        .is_some());
    let result = round_trip::<EvaluationResult>(&wire.to_string());
    assert_eq!(result.contract_effect, None);
    assert!(check_evaluation_result(&result).is_empty());
}

#[test]
fn every_fixture_satisfies_the_cross_field_checks_and_is_test_only() {
    for src in [fixture!("Assertion.relation"), fixture!("Assertion.value")] {
        let a: Assertion = serde_json::from_str(src).unwrap();
        assert_eq!(check_assertion(&a), vec![]);
        assert_eq!(a.origin, ORIGIN_FIXTURE);
        assert_ne!(a.review_status, ReviewStatus::Accepted);
    }
    for src in [
        fixture!("PremiumObservation.raw"),
        fixture!("PremiumObservation.full"),
        fixture!("PremiumObservation.unavailable"),
    ] {
        let p: PremiumObservation = serde_json::from_str(src).unwrap();
        assert_eq!(check_premium_observation(&p), vec![]);
        assert_eq!(p.origin, ORIGIN_FIXTURE);
        assert_ne!(p.review_status, ReviewStatus::Accepted);
        assert!(!p.comparison_eligible);
    }
    for src in [
        fixture!("ScenarioResult.evaluated"),
        fixture!("ScenarioResult.blocked"),
    ] {
        let s: ScenarioResult = serde_json::from_str(src).unwrap();
        assert_eq!(check_scenario_result(&s), vec![]);
    }
    for src in [
        fixture!("EvaluationResult.payable"),
        fixture!("EvaluationResult.undetermined"),
    ] {
        let e: EvaluationResult = serde_json::from_str(src).unwrap();
        assert_eq!(check_evaluation_result(&e), vec![]);
        assert!(
            e.contract_effect.is_some(),
            "fixtures show the rule-0.2 shape"
        );
    }
    let e: ErrorResponse = serde_json::from_str(fixture!("ErrorResponse")).unwrap();
    assert_eq!(check_error_response(&e), vec![]);
}

#[test]
fn error_class_must_match_the_code() {
    let mut e: ErrorResponse = serde_json::from_str(fixture!("ErrorResponse")).unwrap();
    assert!(check_error_response(&e).is_empty());
    e.error_class = ErrorClass::NotFound;
    assert_eq!(check_error_response(&e)[0].rule, "error_class_matches_code");
}

#[test]
fn error_class_words_and_code_letters_correspond_one_to_one() {
    // the letter set of the `code` pattern (02 §4.2) and the vocabulary axis are the same closed set
    let letters: String = ErrorClass::ALL
        .iter()
        .map(|c| error_class_letter(*c))
        .collect();
    assert_eq!(letters, "VANSLUXT");
    for class in ErrorClass::ALL {
        let letter = error_class_letter(*class).to_string();
        assert_eq!(error_class_for_letter(&letter), Some(*class));
        let e = ErrorResponse {
            error_class: *class,
            code: format!("ONJ-AP-{letter}-001"),
            message_key: "error.any".into(),
            retryable: false,
            trace_id: "trace-fixture-1".into(),
        };
        assert_eq!(check_error_response(&e), vec![]);
    }
    assert_eq!(error_class_for_letter("Z"), None);
    assert_eq!(error_class_for_letter(""), None);
}

#[test]
fn a_class_letter_is_no_longer_a_valid_error_class_on_the_wire() {
    // 1.5.0 clients sent the letter; since vocabulary 1.6.0 the field is the enum word
    let doc = json!({"error_class": "V", "code": "ONJ-AP-V-001", "message_key": "k", "retryable": false, "trace_id": "t"});
    assert!(serde_json::from_value::<ErrorResponse>(doc).is_err());
}

#[test]
fn promoted_axes_reject_unknown_values_instead_of_keeping_a_string() {
    // the eleven fields that were pending-axis strings in 1.5.0 are closed vocabulary enums now
    let mut a: Value = serde_json::from_str(fixture!("Assertion.value")).unwrap();
    a["origin"] = json!("synthetic");
    assert!(serde_json::from_value::<Assertion>(a).is_err());
    let mut c: Value = serde_json::from_str(fixture!("CompareView")).unwrap();
    c["scope_relations"][0]["value"] = json!("superset");
    assert!(serde_json::from_value::<CompareView>(c).is_err());
    let mut n: Value = serde_json::from_str(fixture!("NeedResult")).unwrap();
    n["verdict"] = json!("buy");
    assert!(serde_json::from_value::<NeedResult>(n).is_err());
}

#[test]
fn no_wire_type_exposes_floating_point_money() {
    // money is integer KRW; the only f64 fields are the display-only 만원 values of the plan view
    let types = std::fs::read_to_string(schemas_dir().join("src/generated/types.rs")).unwrap();
    let mut owner = String::new();
    let mut floats = Vec::new();
    for line in types.lines() {
        if let Some(rest) = line.strip_prefix("pub struct ") {
            owner = rest.trim_end_matches(" {").to_string();
        }
        if line.contains("f64") {
            let name = line
                .trim()
                .trim_start_matches("pub ")
                .split(':')
                .next()
                .unwrap();
            floats.push(format!("{owner}.{name}"));
        }
    }
    floats.sort();
    assert_eq!(
        floats,
        vec![
            "Budget.max_man",
            "Budget.min_man",
            "Budget.step_man",
            "Budget.value_man",
            "CurrentPaid.man",
            "PriceLine.man",
        ]
    );
}

#[test]
fn amount_calculation_issues_require_an_unknown_amount_and_held_scenario() {
    let fixture = fixture!("ScenarioResult.zero_denominator");
    round_trip::<ScenarioResult>(fixture);
    let mut result: ScenarioResult = serde_json::from_str(fixture).unwrap();
    assert!(check_scenario_result(&result).is_empty());
    result.display_status = DisplayStatus::InputMissing;
    assert_eq!(
        check_scenario_result(&result)[0].rule,
        "calculation_issue_means_hold"
    );

    result.display_status = DisplayStatus::Hold;
    let engine = result.evaluation.as_mut().unwrap();
    let amount = engine.payout.amount.as_mut().unwrap();
    amount.kind = AmountKind::Exact;
    amount.krw = Some(0);
    assert_eq!(
        check_scenario_result(&result)[0].rule,
        "calculation_issue_means_unknown_amount"
    );

    assert!(serde_json::from_str::<ScenarioResult>(&fixture.replace(
        "\"code\": \"zero_denominator\"",
        "\"code\": \"unrecognized\"",
    ))
    .is_err());
}
