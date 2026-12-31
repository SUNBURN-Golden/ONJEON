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

/// JSON has one number type: `12` and `12.0` are the same value.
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
    round_trip::<DiscoveryManifest>(fixture!("DiscoveryManifest"));
    round_trip::<ExpectedDocument>(fixture!("ExpectedDocument"));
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
fn discovery_manifest_completion_requires_termination_evidence() {
    let mut manifest: DiscoveryManifest =
        serde_json::from_str(fixture!("DiscoveryManifest")).unwrap();
    assert!(check_discovery_manifest(&manifest).is_empty());
    manifest.complete = true;
    let gap = manifest.listings[1].gap.take();
    let violations = check_discovery_manifest(&manifest);
    assert_eq!(violations.len(), 2);
    assert_eq!(violations[0].rule, "discovery_listing_evidence");
    assert_eq!(violations[1].rule, "discovery_manifest_completion");

    manifest.listings[1].gap = gap;
    assert_eq!(
        check_discovery_manifest(&manifest)[0].rule,
        "discovery_manifest_completion"
    );
    manifest.complete = false;
    assert!(check_discovery_manifest(&manifest).is_empty());

    let mut termination = manifest.listings[0].termination.clone().unwrap();
    termination.row_count = 0;
    manifest.listings[1].termination = Some(termination);
    manifest.complete = true;
    assert_eq!(
        check_discovery_manifest(&manifest)[0].rule,
        "discovery_listing_evidence"
    );
}

#[test]
fn lifeplanet_manifest_requires_both_requested_tabs_exactly_once() {
    let mut manifest: DiscoveryManifest =
        serde_json::from_str(fixture!("DiscoveryManifest")).unwrap();
    let on_sale = manifest.listings[0].clone();
    let mut discontinued = manifest.listings[1].clone();
    let mut termination = on_sale.termination.clone().unwrap();
    termination.row_count = 0;
    discontinued.gap = None;
    discontinued.termination = Some(termination);
    manifest.complete = true;
    manifest.listings = vec![discontinued.clone(), on_sale.clone()];
    assert!(check_discovery_manifest(&manifest).is_empty());

    let mut wrong_url = discontinued.clone();
    wrong_url.request.url = on_sale.request.url.clone();
    let mut wrong_method = discontinued.clone();
    wrong_method.request.method = "POST".into();
    for listings in [
        vec![on_sale.clone()],
        vec![discontinued.clone()],
        vec![on_sale.clone(), on_sale.clone()],
        vec![on_sale.clone(), discontinued.clone(), discontinued],
        vec![on_sale.clone(), wrong_url],
        vec![on_sale.clone(), wrong_method],
    ] {
        manifest.listings = listings;
        let violations = check_discovery_manifest(&manifest);
        assert_eq!(violations.len(), 1);
        assert_eq!(violations[0].rule, "discovery_lifeplanet_listing_scope");
    }

    manifest.source_id = "example_association".into();
    manifest.channel = "association".into();
    manifest.listings = vec![on_sale];
    assert!(check_discovery_manifest(&manifest).is_empty());
}

#[test]
fn lifeplanet_manifest_requires_all_three_document_roles() {
    let mut manifest: DiscoveryManifest =
        serde_json::from_str(fixture!("DiscoveryManifest")).unwrap();
    manifest.listings[1].gap = None;
    manifest.listings[1].rows = manifest.listings[0].rows.clone();
    manifest.listings[1].termination = manifest.listings[0].termination.clone();
    manifest.complete = true;
    manifest.queried_doc_roles.reverse();
    assert!(check_discovery_manifest(&manifest).is_empty());

    for missing_role in [DocRole::Terms, DocRole::Summary, DocRole::BusinessMethod] {
        let mut reduced = manifest.clone();
        reduced
            .queried_doc_roles
            .retain(|role| *role != missing_role);
        for row in reduced.listings.iter_mut().flat_map(|tab| &mut tab.rows) {
            row.expected_documents
                .retain(|doc| doc.doc_role != missing_role);
        }
        let violations = check_discovery_manifest(&reduced);
        assert_eq!(violations.len(), 1, "{missing_role:?}");
        assert_eq!(violations[0].rule, "discovery_lifeplanet_document_roles");
        reduced.source_id = "example_association".into();
        assert!(check_discovery_manifest(&reduced).is_empty());
    }
}

#[test]
fn discovery_manifest_validates_the_row_and_document_denominator() {
    let mut manifest: DiscoveryManifest =
        serde_json::from_str(fixture!("DiscoveryManifest")).unwrap();
    let mut termination = manifest.listings[0].termination.clone().unwrap();
    termination.row_count = 0;
    manifest.listings[1].gap = None;
    manifest.listings[1].termination = Some(termination);
    manifest.complete = true;
    manifest.listings[0].rows[0].expected_documents.reverse();
    assert!(check_discovery_manifest(&manifest).is_empty());

    let mut missing_row = manifest.clone();
    missing_row.listings[0].rows.clear();
    let violations = check_discovery_manifest(&missing_row);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "discovery_listing_row_count");

    let mut missing_roles = manifest.clone();
    missing_roles.listings[0].rows[0]
        .expected_documents
        .truncate(1);
    let violations = check_discovery_manifest(&missing_roles);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "discovery_row_document_roles");

    let mut duplicate_role = manifest.clone();
    let docs = &mut duplicate_role.listings[0].rows[0].expected_documents;
    docs.push(docs[0].clone());
    let violations = check_discovery_manifest(&duplicate_role);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "discovery_row_document_roles");

    let mut unexpected_role = manifest.clone();
    unexpected_role.listings[0].rows[0].expected_documents[0].doc_role = DocRole::RiderTerms;
    let violations = check_discovery_manifest(&unexpected_role);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "discovery_row_document_roles");

    let mut wrong_row = manifest.clone();
    wrong_row.listings[0].rows[0].expected_documents[0].listing_row_id = "a".repeat(64);
    let violations = check_discovery_manifest(&wrong_row);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "discovery_document_row_id");

    let mut duplicate_queried_role = manifest;
    duplicate_queried_role
        .queried_doc_roles
        .push(DocRole::Terms);
    let violations = check_discovery_manifest(&duplicate_queried_role);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "discovery_queried_document_roles");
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
    let response: Value = serde_json::from_str(include_str!(
        "../codegen/tests/api_fixtures/EvaluationResponse.fixture.json"
    ))
    .unwrap();
    let dependency: DependencyInfo =
        serde_json::from_value(response["dependency"].clone()).unwrap();
    assert!(!dependency.excluded_contracts.is_empty());
    let fixture: Value = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    let mut input = fixture.clone();
    input["layers"][1]["lines"][0]["dependency"]["excluded_contracts"] =
        json!(dependency.excluded_contracts);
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
    need["dependency"]["excluded_contracts"] = json!(["contract:01H8XGJWBWBAQ4Z4RN3XPQ3BDY"]);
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
        ("/evaluation/trace/1/evidence_ref", private_id),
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
        serde_json::to_string(&PublicPriceBasis::TableDerived).unwrap(),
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
        "import sys\nimport unittest\n"
        "class RuntimeCheckout(unittest.TestCase):\n"
        f"    def test_checkout(self): print({marker!r}, file=sys.stderr)\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.argv[1], "--exact", "tests::python_codegen_suite_passes", "--nocapture"],
        cwd=directory, capture_output=True, text=True,
    )
    if result.returncode != 0 or marker not in result.stderr.splitlines():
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
    let ts: serde_json::Value = serde_json::from_str(&ts).unwrap();
    assert_eq!(ts["version"], CONTRACTS_VERSION);
    let dart =
        std::fs::read_to_string(schemas_dir().join("codegen/generated/dart/pubspec.yaml")).unwrap();
    let dart_version = format!("version: {CONTRACTS_VERSION}");
    assert!(dart.lines().any(|line| line == dart_version));
}

// ---- wire compatibility with the real rule engine -----------------------

// Exercise the original shared snapshots as raw JSON, including rules superseded
// by engine-owned revisions in the full case matrix below.
#[test]
fn shared_rule_json_round_trips_through_the_engine_and_contract() {
    use onjeon_rules_engine::Rule;

    let dir = schemas_dir().join("../fixtures/rules");
    let mut checked = 0;
    for (rule_file, minimum_cases) in [
        ("fixture-rule-001", 14),
        ("real/kyobo-cancer-main-dx", 15),
        ("real/kb-driver-fine", 5),
    ] {
        let rule_src = std::fs::read_to_string(dir.join(format!("{rule_file}.json"))).unwrap();
        let rule = Rule::from_json_str(&rule_src).unwrap();
        let cases: Value = serde_json::from_str(
            &std::fs::read_to_string(dir.join(format!("{rule_file}.cases.json"))).unwrap(),
        )
        .unwrap();
        let rows = cases["cases"].as_array().unwrap();
        assert!(rows.len() >= minimum_cases, "{rule_file} lost cases");
        for case in rows {
            let inputs = case
                .get("inputs")
                .cloned()
                .unwrap_or_else(|| engine_fixtures::merged(&cases["base"], case.get("set")));
            let result = rule.evaluate(&inputs).unwrap();
            let wire = serde_json::to_string(&result).unwrap();
            let typed = round_trip::<EvaluationResult>(&wire);
            assert_eq!(
                check_evaluation_result(&typed),
                vec![],
                "engine result breaks a contract invariant: {wire}"
            );
            let effect = typed.contract_effect.expect("rule-0.1 fixture effect");
            assert_eq!(effect.kind.as_str(), CONTRACT_EFFECT_NONE, "{wire}");
            checked += 1;
        }
    }
    assert!(checked >= 34, "expected all shared results, got {checked}");
}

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
        assert_eq!(typed.publication_state, Some(PublicationState::FixtureOnly));
        assert_eq!(typed.release_id, None);
        assert_eq!(
            check_evaluation_result(&typed),
            vec![],
            "engine result breaks a contract invariant: {wire}"
        );
        let effect = typed
            .contract_effect
            .expect("the current engine reports contract_effect for rule-0.1 fixtures");
        assert_eq!(effect.kind.as_str(), CONTRACT_EFFECT_NONE, "{wire}");
    }
}

#[test]
fn rule_02_contract_effects_round_trip() {
    use onjeon_rules_engine::Rule;
    let mut rule = json!({
        "rule_id": "contract-effect-probe", "rule_version": "1", "schema_version": "rule-0.2",
        "inputs": {"hit": "bool", "insured_amount_krw": "money_krw"},
        "eligibility": "hit", "amount": "insured_amount_krw",
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "evidence_refs": [], "publication_state": "fixture_only"
    });
    for &effect in ContractEffect::ALL {
        rule["contract_effect"] = json!(effect);
        let loaded = Rule::from_json(&rule).unwrap();
        for (hit, eligibility) in [
            (json!(true), Tri::True),
            (json!(false), Tri::False),
            (Value::Null, Tri::Unknown),
        ] {
            let expected = match (eligibility, effect) {
                (_, ContractEffect::None) | (Tri::False, _) => ContractEffectResult {
                    kind: ContractEffectKind::None,
                    effect: None,
                    conditional_effect: None,
                },
                (Tri::True, effect) => ContractEffectResult {
                    kind: ContractEffectKind::Applies,
                    effect: Some(effect),
                    conditional_effect: None,
                },
                (Tri::Unknown, effect) => ContractEffectResult {
                    kind: ContractEffectKind::Undetermined,
                    effect: None,
                    conditional_effect: Some(effect),
                },
            };
            let inputs = json!({"hit": hit, "insured_amount_krw": 100});
            let wire = serde_json::to_string(&loaded.evaluate(&inputs).unwrap()).unwrap();
            let typed = round_trip::<EvaluationResult>(&wire);
            assert_eq!(typed.eligibility, eligibility, "{wire}");
            assert_eq!(typed.contract_effect, Some(expected), "{wire}");
            assert_eq!(check_evaluation_result(&typed), vec![], "{wire}");
        }
    }
}

#[test]
fn engine_payout_kinds_are_the_contract_payout_axis() {
    use onjeon_rules_engine::Rule;
    let dir = schemas_dir().join("../fixtures/rules");
    let rule_src = std::fs::read_to_string(dir.join("fixture-rule-001.json")).unwrap();
    let rule = Rule::from_json_str(&rule_src).unwrap();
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
        if value_state == ValueState::Derived {
            observation.derivation_kind = Some(DerivationKind::PeriodTotalOverCount);
            observation.derivation = Some(PremiumDerivation {
                kind: DerivationKind::PeriodTotalOverCount,
                result_krw: 0,
                inputs: vec![PremiumDerivationInput {
                    amount_krw: 0,
                    evidence_ref: "raw:sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef".into(),
                }],
                count: Some(2),
                rounding: None,
                rate_artifact_ref: None,
                reproduction_record_ref: None,
            });
        }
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

fn eligible_premium() -> PremiumObservation {
    let mut p: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.full")).unwrap();
    p.comparison_eligible = true;
    p.review_status = ReviewStatus::Accepted;
    p.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAV".into());
    p.origin = AssertionOrigin::Pipeline;
    p
}

#[test]
fn premium_missing_dimensions_match_comparison_fields() {
    let full = serde_json::to_value(eligible_premium()).unwrap();
    for (field, empty_value) in [
        ("conditions", json!({})),
        ("package_binding", json!("")),
        ("source_as_of", json!("   ")),
        ("payment_cycle", json!("")),
        ("comparison_basis_id", json!(" \t")),
    ] {
        for missing_value in [None, Some(Value::Null), Some(empty_value)] {
            let mut row = full.clone();
            match missing_value {
                None => {
                    row.as_object_mut().unwrap().remove(field);
                }
                Some(value) => row[field] = value,
            }
            if field == "comparison_basis_id" && row[field].is_string() {
                // Blank identifiers fail at the typed boundary. An absent basis can
                // still be preserved as an explicit gap in a raw observation.
                assert!(serde_json::from_value::<PremiumObservation>(row.clone()).is_err());
                row.as_object_mut().unwrap().remove(field);
            }
            let mut p: PremiumObservation = serde_json::from_value(row).unwrap();
            let violations = check_premium_observation(&p);
            assert_eq!(violations.len(), 2, "{field}: {violations:?}");
            assert!(violations
                .iter()
                .any(|v| v.rule == "chk_premium_raw_vs_eligible"));

            p.comparison_eligible = false;
            let violations = check_premium_observation(&p);
            assert_eq!(violations.len(), 1, "{field}: {violations:?}");
            assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
            assert!(violations[0].message.contains(field));

            p.missing_dimensions.push(field.to_owned());
            assert_eq!(check_premium_observation(&p), vec![], "{field}");
            p.comparison_eligible = true;
            let violations = check_premium_observation(&p);
            assert_eq!(violations.len(), 1, "{field}: {violations:?}");
            assert_eq!(violations[0].rule, "chk_premium_raw_vs_eligible");
        }

        let mut p = eligible_premium();
        p.comparison_eligible = false;
        p.missing_dimensions.push(field.to_owned());
        let violations = check_premium_observation(&p);
        assert_eq!(violations.len(), 1, "{field}: {violations:?}");
        assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
        assert!(violations[0].message.contains(field));
    }
}

#[test]
fn premium_missing_dimensions_match_open_condition_keys() {
    let mut p = eligible_premium();
    p.comparison_eligible = false;
    p.missing_dimensions.push("refund_type".into());
    assert_eq!(check_premium_observation(&p), vec![]);

    p.conditions
        .as_mut()
        .unwrap()
        .insert("refund_type".into(), "no_refund".into());
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0].message.contains("refund_type"));

    p.missing_dimensions.clear();
    p.comparison_eligible = true;
    assert_eq!(check_premium_observation(&p), vec![]);

    p.conditions
        .as_mut()
        .unwrap()
        .insert("refund_type".into(), " \t".into());
    assert!(check_premium_observation(&p)
        .iter()
        .any(|v| v.rule == "chk_premium_raw_vs_eligible"));

    p.comparison_eligible = false;
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0].message.contains("refund_type"));
    p.missing_dimensions.push("refund_type".into());
    assert_eq!(check_premium_observation(&p), vec![]);

    p.conditions.as_mut().unwrap().remove("refund_type");
    p.comparison_eligible = true;
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1);
    assert_eq!(violations[0].rule, "chk_premium_raw_vs_eligible");
}

#[test]
fn premium_missing_dimensions_distinguish_top_level_fields_from_conditions() {
    let mut p = eligible_premium();
    p.conditions
        .as_mut()
        .unwrap()
        .insert("payment_cycle".into(), "monthly".into());
    assert_eq!(check_premium_observation(&p), vec![]);

    p.comparison_eligible = false;
    p.payment_cycle = None;
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0].message.starts_with("payment_cycle "));

    p.missing_dimensions = vec!["payment_cycle".into()];
    assert_eq!(check_premium_observation(&p), vec![]);
    p.comparison_eligible = true;
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_raw_vs_eligible");
    p.comparison_eligible = false;

    p.missing_dimensions.push("conditions.payment_cycle".into());
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0]
        .message
        .starts_with("conditions.payment_cycle "));

    p.conditions
        .as_mut()
        .unwrap()
        .insert("payment_cycle".into(), " \t".into());
    assert_eq!(check_premium_observation(&p), vec![]);

    p.payment_cycle = Some("monthly".into());
    p.missing_dimensions.remove(0);
    assert_eq!(check_premium_observation(&p), vec![]);
    p.conditions.as_mut().unwrap().remove("payment_cycle");
    assert_eq!(check_premium_observation(&p), vec![]);

    p.missing_dimensions = vec!["payment_cycle".into()];
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0].message.starts_with("payment_cycle "));
}

#[test]
fn premium_missing_dimensions_accept_legacy_as_of_as_a_top_level_marker() {
    let mut p = eligible_premium();
    p.comparison_eligible = false;
    let source_as_of = p.source_as_of.take();
    p.conditions
        .as_mut()
        .unwrap()
        .insert("as_of".into(), "2026-10-01".into());

    for markers in [
        &["as_of"][..],
        &["source_as_of"],
        &["source_as_of", "as_of"],
    ] {
        p.missing_dimensions = markers.iter().map(|marker| (*marker).into()).collect();
        assert_eq!(check_premium_observation(&p), vec![], "{markers:?}");
    }

    p.missing_dimensions = vec!["as_of".into()];
    p.comparison_eligible = true;
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_raw_vs_eligible");
    p.comparison_eligible = false;

    p.conditions
        .as_mut()
        .unwrap()
        .insert("as_of".into(), " \t".into());
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0].message.starts_with("conditions.as_of "));

    p.missing_dimensions.push("conditions.as_of".into());
    assert_eq!(check_premium_observation(&p), vec![]);

    p.source_as_of = source_as_of;
    let violations = check_premium_observation(&p);
    assert_eq!(violations.len(), 1, "{violations:?}");
    assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
    assert!(violations[0].message.starts_with("source_as_of "));

    p.missing_dimensions.remove(0);
    assert_eq!(check_premium_observation(&p), vec![]);
}

#[test]
fn premium_missing_dimensions_strip_the_condition_prefix_once() {
    let mut p = eligible_premium();
    p.comparison_eligible = false;
    p.conditions
        .as_mut()
        .unwrap()
        .insert("conditions.payment_cycle".into(), String::new());
    p.missing_dimensions = vec!["conditions.conditions.payment_cycle".into()];
    assert_eq!(check_premium_observation(&p), vec![]);
}

#[test]
fn premium_missing_dimensions_reject_blank_names() {
    let mut p = eligible_premium();
    p.comparison_eligible = false;
    for name in ["", " ", "\t\n\u{2003}", "\u{0085}"] {
        for marker in [name.to_owned(), format!("conditions.{name}")] {
            p.missing_dimensions = vec![marker.clone()];
            let violations = check_premium_observation(&p);
            assert_eq!(violations.len(), 1, "{marker:?}: {violations:?}");
            assert_eq!(violations[0].rule, "chk_premium_missing_dimensions");
        }
    }
    for name in [
        "\u{001c}",
        "\u{feff}",
        "conditions.\u{feff}",
        "conditions.\u{0085}channel",
    ] {
        p.missing_dimensions = vec![name.into()];
        assert_eq!(check_premium_observation(&p), vec![], "{name:?}");
    }
}

#[test]
fn premium_derivation_is_structured_and_reproducible() {
    let raw = "raw:sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    let mut p: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    p.value_state = ValueState::Derived;
    p.raw_amount = Some(51_290);
    p.derivation_kind = Some(DerivationKind::PeriodTotalOverCount);
    p.derivation = Some(PremiumDerivation {
        kind: DerivationKind::PeriodTotalOverCount,
        result_krw: 51_290,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 153_870,
            evidence_ref: raw.into(),
        }],
        count: Some(3),
        rounding: None,
        rate_artifact_ref: None,
        reproduction_record_ref: None,
    });
    assert!(check_premium_observation(&p).is_empty());

    // The stored amount and the derivation result are one fact.
    p.raw_amount = Some(51_291);
    assert_eq!(
        check_premium_observation(&p)[0].rule,
        "chk_premium_derivation_matches_value_state"
    );
    p.raw_amount = Some(51_290);

    // Free text cannot be expressed by the typed contract; a missing structure is rejected.
    p.derivation = None;
    assert_eq!(
        check_premium_observation(&p)[0].rule,
        "chk_premium_derivation_matches_value_state"
    );
    p.derivation = Some(PremiumDerivation {
        kind: DerivationKind::PeriodTotalOverCount,
        result_krw: 51_290,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 153_870,
            evidence_ref: raw.into(),
        }],
        count: Some(3),
        rounding: None,
        rate_artifact_ref: None,
        reproduction_record_ref: None,
    });

    // Count and rounding are recomputed exactly, without floats.
    p.derivation.as_mut().unwrap().count = None;
    assert_eq!(
        check_premium_observation(&p)[0].rule,
        "chk_premium_derivation_requirements"
    );
    p.derivation.as_mut().unwrap().count = Some(4);
    assert_eq!(
        check_premium_observation(&p)[0].rule,
        "chk_premium_derivation_requirements"
    );
    p.derivation.as_mut().unwrap().inputs[0].amount_krw = 100;
    p.derivation.as_mut().unwrap().count = Some(3);
    p.derivation.as_mut().unwrap().result_krw = 33;
    p.raw_amount = Some(33);
    assert_eq!(
        check_premium_observation(&p)[0].rule,
        "chk_premium_derivation_requirements",
        "an inexact division needs a declared rounding"
    );
    p.derivation.as_mut().unwrap().rounding = Some(PremiumDerivationRounding {
        mode: Rounding::Floor,
        unit_krw: 1,
    });
    assert!(check_premium_observation(&p).is_empty());
    p.derivation.as_mut().unwrap().result_krw = 34;
    p.raw_amount = Some(34);
    assert_eq!(
        check_premium_observation(&p)[0].rule,
        "chk_premium_derivation_requirements"
    );

    // annual_over_12 is a monthly average of an annual amount, never a monthly-comparable price.
    let mut annual = p.clone();
    annual.raw_amount = Some(51_290);
    annual.payment_cycle = Some("annual".into());
    annual
        .missing_dimensions
        .retain(|name| name != "payment_cycle");
    annual.derivation_kind = Some(DerivationKind::AnnualOver12);
    annual.derivation = Some(PremiumDerivation {
        kind: DerivationKind::AnnualOver12,
        result_krw: 51_290,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 615_480,
            evidence_ref: raw.into(),
        }],
        count: Some(12),
        rounding: None,
        rate_artifact_ref: None,
        reproduction_record_ref: None,
    });
    assert!(check_premium_observation(&annual).is_empty());
    // The source observation must be annual: a 월납 (or unknown) cycle cannot be shown as 연납÷12.
    annual.payment_cycle = Some("monthly".into());
    assert_eq!(
        check_premium_observation(&annual)[0].rule,
        "chk_premium_derivation_requirements"
    );
    annual.payment_cycle = None;
    annual.missing_dimensions.push("payment_cycle".into());
    assert_eq!(
        check_premium_observation(&annual)[0].rule,
        "chk_premium_derivation_requirements"
    );
    annual.payment_cycle = Some("annual".into());
    assert_eq!(
        annual.missing_dimensions.pop().as_deref(),
        Some("payment_cycle")
    );
    annual.comparison_eligible = true;
    assert_eq!(
        check_premium_observation(&annual)[0].rule,
        "chk_premium_derivation_requirements"
    );

    // table_derived reproductions need the rate artifact and the reproduction record.
    let mut table = annual.clone();
    table.comparison_eligible = false;
    table.price_basis = PublicPriceBasis::TableDerived;
    table.derivation_kind = Some(DerivationKind::RateTableReproduction);
    table.derivation = Some(PremiumDerivation {
        kind: DerivationKind::RateTableReproduction,
        result_krw: 51_290,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 51_290,
            evidence_ref: raw.into(),
        }],
        count: None,
        rounding: None,
        rate_artifact_ref: None,
        reproduction_record_ref: None,
    });
    assert_eq!(
        check_premium_observation(&table)[0].rule,
        "chk_premium_derivation_requirements"
    );
    table.derivation.as_mut().unwrap().rate_artifact_ref = Some(raw.into());
    table.derivation.as_mut().unwrap().reproduction_record_ref = Some(raw.into());
    assert!(check_premium_observation(&table).is_empty());

    // An annual amount that is itself a full rate-table reproduction may keep
    // price_basis=table_derived while its monthly display divides by 12, as long as the
    // reproduction artifacts are present.
    let mut table_annual = table.clone();
    table_annual.payment_cycle = Some("annual".into());
    table_annual.derivation_kind = Some(DerivationKind::AnnualOver12);
    table_annual.derivation = Some(PremiumDerivation {
        kind: DerivationKind::AnnualOver12,
        result_krw: 51_290,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 615_480,
            evidence_ref: raw.into(),
        }],
        count: Some(12),
        rounding: None,
        rate_artifact_ref: Some(raw.into()),
        reproduction_record_ref: Some(raw.into()),
    });
    assert!(check_premium_observation(&table_annual).is_empty());
    table_annual.derivation.as_mut().unwrap().rate_artifact_ref = None;
    assert_eq!(
        check_premium_observation(&table_annual)[0].rule,
        "chk_premium_derivation_requirements",
        "table_derived annual_over_12 still needs the annual amount's reproduction artifacts"
    );
    table_annual.derivation.as_mut().unwrap().rate_artifact_ref = Some(raw.into());

    // A period total is not a rate-table reproduction, so table_derived cannot label one.
    let mut table_period = table.clone();
    table_period.derivation_kind = Some(DerivationKind::PeriodTotalOverCount);
    table_period.derivation = Some(PremiumDerivation {
        kind: DerivationKind::PeriodTotalOverCount,
        result_krw: 51_290,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 153_870,
            evidence_ref: raw.into(),
        }],
        count: Some(3),
        rounding: None,
        rate_artifact_ref: Some(raw.into()),
        reproduction_record_ref: Some(raw.into()),
    });
    assert_eq!(
        check_premium_observation(&table_period)[0].rule,
        "chk_premium_derivation_requirements"
    );

    // A directly observed amount cannot claim a derivation.
    let mut observed = table.clone();
    observed.value_state = ValueState::Observed;
    assert_eq!(
        check_premium_observation(&observed)[0].rule,
        "chk_premium_derivation_matches_value_state"
    );

    // ...and an observed amount can never carry the table_derived evidence type, even
    // without a derivation (the DB constraint has the same name).
    let mut observed_table: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    assert_ne!(observed_table.price_basis, PublicPriceBasis::TableDerived);
    observed_table.price_basis = PublicPriceBasis::TableDerived;
    assert_eq!(
        check_premium_observation(&observed_table)[0].rule,
        "chk_premium_table_derived_requires_derivation"
    );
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

    // the eligible case exists only here, in memory: accepted pipeline data with every condition
    let eligible = eligible_premium();
    assert!(check_premium_observation(&eligible).is_empty());

    let mut derived = eligible.clone();
    derived.value_state = ValueState::Derived;
    derived.raw_amount = Some(0);
    derived.derivation_kind = Some(DerivationKind::PeriodTotalOverCount);
    derived.derivation = Some(PremiumDerivation {
        kind: DerivationKind::PeriodTotalOverCount,
        result_krw: 0,
        inputs: vec![PremiumDerivationInput {
            amount_krw: 0,
            evidence_ref:
                "raw:sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef".into(),
        }],
        count: Some(2),
        rounding: None,
        rate_artifact_ref: None,
        reproduction_record_ref: None,
    });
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
    assert_eq!(check_premium_observation(&no_as_of).len(), 2);

    for (name, value) in [
        ("age", " \t"),
        (" ", "40"),
        ("sex", "not_disclosed"),
        ("sex", "\tNOT_DISCLOSED "),
        ("sex", "unknown"),
        ("sex", "not_found"),
        ("sex", "unreadable"),
        ("sex", "conflicting"),
    ] {
        let mut incomplete = eligible.clone();
        incomplete
            .conditions
            .as_mut()
            .unwrap()
            .insert(name.into(), value.into());
        assert!(check_premium_observation(&incomplete)
            .iter()
            .any(|v| v.rule == "chk_premium_raw_vs_eligible"));
    }
}

#[test]
fn premium_validates_required_dimensions_against_the_selected_basis() {
    let basis = PremiumComparisonBasis {
        id: "cb-fixture",
        required_condition_dimensions: &["age", "sex", "risk_class"],
    };
    let mut row = eligible_premium();
    assert_eq!(
        check_premium_observation_for_basis(&row, &basis)[0].rule,
        "chk_premium_basis_conditions"
    );
    row.comparison_eligible = false;
    assert_eq!(
        check_premium_observation_for_basis(&row, &basis)[0].rule,
        "chk_premium_basis_conditions"
    );
    row.missing_dimensions
        .extend(["conditions".into(), "risk_class".into()]);
    assert!(check_premium_observation_for_basis(&row, &basis).is_empty());

    row.comparison_eligible = true;
    row.missing_dimensions.clear();
    row.conditions
        .as_mut()
        .unwrap()
        .insert("risk_class".into(), "not_applicable".into());
    assert!(check_premium_observation_for_basis(&row, &basis).is_empty());
    for wrong_basis in [
        PremiumComparisonBasis {
            id: "other-basis",
            ..basis
        },
        PremiumComparisonBasis {
            required_condition_dimensions: &[],
            ..basis
        },
        PremiumComparisonBasis {
            required_condition_dimensions: &["age", "age"],
            ..basis
        },
    ] {
        assert_eq!(
            check_premium_observation_for_basis(&row, &wrong_basis)[0].rule,
            "chk_premium_basis_conditions"
        );
    }
}

#[test]
fn premium_partial_condition_fixture_preserves_unknown_as_a_declared_gap() {
    let basis = PremiumComparisonBasis {
        id: "cb-fixture",
        required_condition_dimensions: &["age", "sex"],
    };
    let mut row: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.raw")).unwrap();
    assert_eq!(row.conditions.as_ref().unwrap()["age"], "not_disclosed");
    assert_eq!(row.conditions.as_ref().unwrap()["sex"], "male");
    assert_eq!(row.value_state, ValueState::Observed);
    assert_eq!(row.raw_amount, Some(51_290));
    assert!(!row.comparison_eligible);
    assert!(check_premium_observation_for_basis(&row, &basis).is_empty());
    row.missing_dimensions.retain(|name| name != "conditions");
    assert!(check_premium_observation_for_basis(&row, &basis).is_empty());
    row.missing_dimensions.retain(|name| name != "age");
    assert_eq!(
        check_premium_observation(&row)[0].rule,
        "chk_premium_missing_dimensions"
    );
}

#[test]
fn premium_comparison_eligibility_needs_a_known_state_a_cycle_and_a_basis() {
    let eligible = eligible_premium();
    assert!(check_premium_observation(&eligible).is_empty());

    // A conflicting observation has no amount to compare, even if all other dimensions exist.
    let mut conflicting = eligible.clone();
    conflicting.value_state = ValueState::Conflicting;
    conflicting.raw_amount = None;
    conflicting.unknown_reason = Some("two source rows disagree on the amount".into());
    let found = check_premium_observation(&conflicting);
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].rule, "chk_premium_raw_vs_eligible");
    assert!(found[0].message.contains("value_state"));
    conflicting.comparison_eligible = false;
    assert!(check_premium_observation(&conflicting).is_empty());

    // A cycle-less observation cannot be compared: monthly and annual amounts are not the same metric.
    for cycle in [None, Some(""), Some("  ")] {
        let mut observation = eligible.clone();
        observation.payment_cycle = cycle.map(str::to_string);
        let found = check_premium_observation(&observation);
        assert!(
            found
                .iter()
                .any(|v| v.rule == "chk_premium_raw_vs_eligible"),
            "{cycle:?}"
        );
        observation
            .missing_dimensions
            .push("payment_cycle".to_owned());
        observation.comparison_eligible = false;
        assert!(
            check_premium_observation(&observation).is_empty(),
            "not eligible, so a blank cycle is a preserved raw observation: {cycle:?}"
        );
    }

    // Without a comparison basis, prices from different bases/versions/bundles could be summed (I8).
    for basis in [None, Some(""), Some("\t ")] {
        let mut observation = eligible.clone();
        // Blank strings are invalid public identifiers. Preserve their raw absence.
        observation.comparison_basis_id =
            basis.and_then(|id| PublicIdentifier::try_from(id.to_owned()).ok());
        let found = check_premium_observation(&observation);
        assert!(
            found
                .iter()
                .any(|v| v.rule == "chk_premium_raw_vs_eligible"),
            "{basis:?}"
        );
        observation
            .missing_dimensions
            .push("comparison_basis_id".to_owned());
        observation.comparison_eligible = false;
        assert!(
            check_premium_observation(&observation).is_empty(),
            "not eligible, so a missing basis is a preserved raw observation: {basis:?}"
        );
    }
}

#[test]
fn premium_comparison_requires_a_complete_priced_subject_and_source_revision() {
    let eligible = eligible_premium();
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
        let rules: Vec<_> = check_premium_observation(&observation)
            .iter()
            .map(|v| v.rule)
            .collect();
        let fixed_dimension = matches!(field, "payment_cycle" | "comparison_basis_id");
        let mut expected = vec!["chk_premium_raw_vs_eligible"];
        if fixed_dimension {
            expected.insert(0, "chk_premium_missing_dimensions");
        } else if field == "components" {
            expected.push("chk_premium_missing_components");
        }
        assert_eq!(rules, expected, "{field}");
        observation.comparison_eligible = false;
        if fixed_dimension || field == "components" {
            expected.retain(|rule| *rule != "chk_premium_raw_vs_eligible");
            let rules: Vec<_> = check_premium_observation(&observation)
                .iter()
                .map(|v| v.rule)
                .collect();
            assert_eq!(rules, expected, "{field}");
            observation.missing_dimensions.push(field.to_owned());
        }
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
    assert_eq!(
        check_premium_observation(&partial_amount)[0].rule,
        "chk_premium_missing_components"
    );
    partial_amount.missing_dimensions.push("components".into());
    assert!(check_premium_observation(&partial_amount).is_empty());
    assert_eq!(partial_amount.value_state, ValueState::Observed);
    assert_eq!(partial_amount.raw_amount, eligible.raw_amount);

    let mut partially_identified_bundle = eligible.clone();
    let components = partially_identified_bundle.components.as_mut().unwrap();
    let rider = components.pop().unwrap();
    assert_eq!(
        check_premium_observation(&partially_identified_bundle)[0].rule,
        "chk_premium_raw_vs_eligible"
    );

    let mut raw = partially_identified_bundle.clone();
    raw.comparison_eligible = false;
    raw.missing_dimensions.push("conditions.components".into());
    assert_eq!(
        check_premium_observation(&raw)[0].rule,
        "chk_premium_missing_components"
    );
    raw.missing_dimensions.push("components".into());
    assert!(check_premium_observation(&raw).is_empty());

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
    let observation = eligible_premium();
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
    let eligible = eligible_premium();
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
fn date_range_result_carries_a_hold_without_a_payout_or_pre_engine_blockers() {
    let fixture = fixture!("ScenarioResult.date_out_of_range");
    round_trip::<ScenarioResult>(fixture);
    let held: ScenarioResult = serde_json::from_str(fixture).unwrap();
    assert!(check_scenario_result(&held).is_empty());
    let blocked: ScenarioResult = serde_json::from_str(fixture!("ScenarioResult.blocked")).unwrap();
    let evaluated: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    for invalid in [
        ScenarioResult {
            result_code: Some("ONJ-TW-X-012".into()),
            ..held.clone()
        },
        ScenarioResult {
            display_status: DisplayStatus::Confirmed,
            ..held.clone()
        },
        ScenarioResult {
            evaluation: evaluated.evaluation,
            ..held.clone()
        },
        ScenarioResult {
            blocked_by: blocked.blocked_by,
            ..held
        },
    ] {
        assert_eq!(
            check_scenario_result(&invalid)[0].rule,
            "date_range_result_means_hold"
        );
    }
}

#[test]
fn explain_needs_an_engine_result_and_amounts_need_sources() {
    let evaluated: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    let rules = |s: &ScenarioResult| {
        check_scenario_result(s)
            .iter()
            .map(|v| v.rule)
            .collect::<Vec<_>>()
    };

    // A circuit-breaker hold may carry no engine call and no link block (02 §2.5).
    let mut missing_engine = evaluated.clone();
    missing_engine.evaluation = None;
    missing_engine.explain = None;
    missing_engine.display_status = DisplayStatus::Hold;
    assert!(check_scenario_result(&missing_engine).is_empty());

    // An explanation claims an engine result to explain.
    missing_engine.explain = evaluated.explain.clone();
    assert_eq!(rules(&missing_engine), vec!["explain_requires_evaluation"]);

    let mut bad_source = evaluated.clone();
    bad_source.explain.as_mut().unwrap().amounts[0].source = Some("unknown:1".into());
    assert_eq!(
        rules(&bad_source),
        vec![
            "explain_amount_has_source",
            "scenario_explain_amount_matches_state"
        ]
    );
}

#[test]
fn scenario_display_status_matches_the_payout() {
    let evaluated: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    let rules = |s: &ScenarioResult| {
        check_scenario_result(s)
            .iter()
            .map(|v| v.rule)
            .collect::<Vec<_>>()
    };

    let mut confirmed = evaluated.clone();
    confirmed.display_status = DisplayStatus::Confirmed;
    assert!(check_scenario_result(&confirmed).is_empty());

    let zero: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.zero_denominator")).unwrap();
    let mut unknown = zero.clone();
    unknown.display_status = DisplayStatus::Confirmed;
    assert_eq!(
        rules(&unknown),
        vec![
            "calculation_issue_means_hold",
            "confirmed_requires_determined_payout"
        ]
    );
    unknown.evaluation.as_mut().unwrap().amount_issues = None;
    assert_eq!(
        rules(&unknown),
        vec!["confirmed_requires_determined_payout"]
    );

    let undetermined: EvaluationResult =
        serde_json::from_str(fixture!("EvaluationResult.undetermined")).unwrap();
    let mut unknown_eligibility = evaluated.clone();
    unknown_eligibility.evaluation = Some(undetermined);
    unknown_eligibility.display_status = DisplayStatus::Confirmed;
    assert_eq!(
        rules(&unknown_eligibility),
        vec!["confirmed_requires_determined_payout"]
    );

    let mut no_engine = evaluated.clone();
    no_engine.evaluation = None;
    no_engine.explain = None;
    no_engine.display_status = DisplayStatus::Confirmed;
    assert_eq!(
        rules(&no_engine),
        vec!["confirmed_requires_determined_payout"]
    );

    let mut not_applicable = evaluated.clone();
    not_applicable.display_status = DisplayStatus::NotApplicable;
    assert_eq!(
        rules(&not_applicable),
        vec!["not_applicable_requires_not_payable"]
    );

    not_applicable.evaluation = None;
    not_applicable.explain = None;
    assert_eq!(
        rules(&not_applicable),
        vec!["not_applicable_requires_not_payable"]
    );

    let mut not_payable = evaluated.clone();
    not_payable.display_status = DisplayStatus::NotApplicable;
    let engine = not_payable.evaluation.as_mut().unwrap();
    engine.eligibility = Tri::False;
    engine.payout = PayoutResult {
        kind: Payout::NotPayable,
        amount: None,
        conditional_amount: None,
    };
    engine.contract_effect = Some(ContractEffectResult {
        kind: ContractEffectKind::None,
        effect: None,
        conditional_effect: None,
    });
    assert!(check_scenario_result(&not_payable).is_empty());
}

#[test]
fn scenario_evaluation_release_matches_the_echoed_release() {
    let evaluated: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    let rules = |s: &ScenarioResult| {
        check_scenario_result(s)
            .iter()
            .map(|v| v.rule)
            .collect::<Vec<_>>()
    };

    // The legacy shape (no publication_state) is still checked for the release tie.
    let mut current = evaluated.clone();
    let release = current.release_id.clone();
    let engine = current.evaluation.as_mut().unwrap();
    engine.publication_state = None;
    engine.release_id = Some(release);
    assert!(check_scenario_result(&current).is_empty());

    let mut other = evaluated.clone();
    let engine = other.evaluation.as_mut().unwrap();
    engine.publication_state = None;
    engine.release_id = Some("rel:20261001-9".into());
    assert_eq!(rules(&other), vec!["evaluation_release_matches_result"]);
}

#[test]
fn publishable_evaluation_needs_evidence_refs() {
    let payable: EvaluationResult =
        serde_json::from_str(fixture!("EvaluationResult.payable")).unwrap();
    let rules = |e: &EvaluationResult| {
        check_evaluation_result(e)
            .iter()
            .map(|v| v.rule)
            .collect::<Vec<_>>()
    };
    assert_eq!(
        payable.publication_state,
        Some(PublicationState::FixtureOnly)
    );

    // fixture_only rules may cite no clause (the engine loader allows an empty list).
    let mut fixture = payable.clone();
    for step in &mut fixture.trace {
        step.evidence_ref = None;
    }
    fixture.evidence_refs.clear();
    assert!(check_evaluation_result(&fixture).is_empty());

    let mut candidate = fixture.clone();
    candidate.publication_state = Some(PublicationState::Candidate);
    candidate.release_id = Some("rel:20261001-1".into());
    candidate.evidence_refs.clear();
    assert_eq!(
        rules(&candidate),
        vec!["evidence_refs_required_for_publishable_rule"]
    );

    candidate.evidence_refs = vec!["clause-1".into()];
    assert_eq!(rules(&candidate), vec!["evaluation_evidence_ref"]);
    candidate.evidence_refs = payable.evidence_refs;
    assert!(check_evaluation_result(&candidate).is_empty());

    // A legacy result without publication_state cannot bypass the check when it names a release.
    let mut legacy_publishable = fixture.clone();
    legacy_publishable.publication_state = None;
    legacy_publishable.release_id = Some("rel:20261001-1".into());
    legacy_publishable.evidence_refs.clear();
    assert_eq!(
        rules(&legacy_publishable),
        vec!["evidence_refs_required_for_publishable_rule"]
    );

    // A legacy fixture result (no release) still round-trips with an empty list.
    legacy_publishable.release_id = None;
    assert!(check_evaluation_result(&legacy_publishable).is_empty());
}

#[test]
fn contract_effect_requires_known_string_codes() {
    for (src, field) in [
        (fixture!("EvaluationResult.payable"), "kind"),
        (fixture!("EvaluationResult.payable"), "effect"),
        (
            fixture!("EvaluationResult.undetermined"),
            "conditional_effect",
        ),
    ] {
        let mut wire: Value = serde_json::from_str(src).unwrap();
        let valid_code = wire["contract_effect"][field].as_str().unwrap().to_owned();
        for invalid in [json!("cancelled"), json!({valid_code: null}), json!(0)] {
            wire["contract_effect"][field] = invalid;
            assert!(
                serde_json::from_value::<EvaluationResult>(wire.clone()).is_err(),
                "{wire}"
            );
        }
    }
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
    ce.conditional_effect = ce.effect;
    assert_eq!(rules(&e), vec!["contract_effect_fields_match_kind"]);

    let mut e = undetermined.clone();
    e.contract_effect.as_mut().unwrap().kind = ContractEffectKind::Applies;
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
fn evaluation_publication_state_round_trips_and_matches_the_release() {
    let mut wire: Value = serde_json::from_str(fixture!("EvaluationResult.payable")).unwrap();
    for state in PublicationState::ALL {
        for release_id in [Value::Null, json!("rel:20261001-1")] {
            wire["publication_state"] = json!(state);
            wire["release_id"] = release_id.clone();
            let result = round_trip::<EvaluationResult>(&wire.to_string());
            assert_eq!(result.publication_state, Some(*state));
            let errors = check_evaluation_result(&result);
            if (*state == PublicationState::FixtureOnly) == release_id.is_null() {
                assert!(errors.is_empty());
            } else {
                assert_eq!(errors.len(), 1);
                assert_eq!(errors[0].rule, "release_matches_publication_state");
            }
        }
    }

    wire["publication_state"] = json!("published");
    assert!(serde_json::from_value::<EvaluationResult>(wire.clone()).is_err());

    wire.as_object_mut().unwrap().remove("publication_state");
    for release_id in [Value::Null, json!("rel:20261001-1")] {
        wire["release_id"] = release_id;
        let legacy = round_trip::<EvaluationResult>(&wire.to_string());
        assert_eq!(legacy.publication_state, None);
        assert!(check_evaluation_result(&legacy).is_empty());
    }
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
        fixture!("ScenarioResult.zero_denominator"),
        fixture!("ScenarioResult.blocked"),
    ] {
        let s: ScenarioResult = serde_json::from_str(src).unwrap();
        assert_eq!(check_scenario_result(&s), vec![]);
        if let Some(e) = s.evaluation {
            assert_eq!(e.publication_state, Some(PublicationState::FixtureOnly));
            assert_eq!(e.release_id, None);
        }
    }
    let manifest: ReleaseManifest = serde_json::from_str(fixture!("ReleaseManifest")).unwrap();
    for src in [
        fixture!("EvaluationResult.payable"),
        fixture!("EvaluationResult.undetermined"),
    ] {
        let e: EvaluationResult = serde_json::from_str(src).unwrap();
        assert_eq!(check_evaluation_result(&e), vec![]);
        assert_eq!(e.publication_state, Some(PublicationState::FixtureOnly));
        assert_eq!(e.release_id, None);
        assert!(!manifest
            .rule_files
            .contains_key(&format!("rules/{}.json", e.rule_id.as_str())));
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
    // Money is integer KRW. Only PDF coordinates can use fractional numbers.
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
    assert_eq!(floats, vec!["ClauseOccurrence.bbox", "ClauseWord.bbox"]);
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

#[test]
fn m1_raw_asset_content_addressed() {
    let raw = round_trip::<RawAsset>(fixture!("RawAsset"));
    assert!(check_raw_asset(&raw).is_empty());
    for id in [
        "raw:sha256:abc".to_owned(),
        format!("raw:sha256:{}", "e".repeat(64)),
    ] {
        let mut broken = raw.clone();
        broken.id = id;
        assert_eq!(
            check_raw_asset(&broken)[0].rule,
            "raw_asset_content_address"
        );
    }
    let mut misplaced = raw.clone();
    misplaced.object_key = misplaced.object_key.replace("/01/", "/02/");
    assert!(!check_raw_asset(&misplaced).is_empty());
    let mut malformed = raw.clone();
    malformed.sha256 = "한글".to_owned();
    assert!(!check_raw_asset(&malformed).is_empty());
    let mut wrong_ref = raw;
    wrong_ref.observation_refs[0].pop();
    assert_eq!(
        check_raw_asset(&wrong_ref)[0].rule,
        "raw_asset_observations"
    );
}

#[test]
fn m1_source_observation_preserves_history() {
    let first = round_trip::<SourceObservation>(fixture!("SourceObservation"));
    assert!(check_source_observation(&first).is_empty());
    let mut next = first.clone();
    next.observed_at = "2026-10-02T09:00:00Z".to_owned();
    assert_eq!(
        check_source_observation(&next)[0].rule,
        "source_observation_identity"
    );
    next.id =
        evidence_ref::registry_observation_ref(&next.source_id, &next.observed_at, &next.sha256)
            .unwrap();
    assert_ne!(first.id, next.id);
    assert_eq!(first.raw_asset_id, next.raw_asset_id);
    assert_eq!(next.source_change, Some(SourceChange::UnchangedBytes));
    assert!(check_source_observation(&next).is_empty());
    let mut raw = round_trip::<RawAsset>(fixture!("RawAsset"));
    raw.observation_refs.push(next.id.clone());
    assert!(check_raw_asset(&raw).is_empty());
    let history = [first, next.clone()];
    let restored: Vec<SourceObservation> = serde_json::from_value(json!(history)).unwrap();
    assert_eq!(restored, history);
    next.sha256 = "0".repeat(64);
    next.raw_asset_id = format!("raw:sha256:{}", next.sha256);
    assert_eq!(
        check_source_observation(&next)[0].rule,
        "source_observation_identity"
    );
}

#[test]
fn m1_clause_occurrence_provenance() {
    let clause = round_trip::<ClauseOccurrence>(fixture!("ClauseOccurrence"));
    assert!(check_clause_occurrence(&clause).is_empty());
    assert_eq!(clause.table_cell.as_ref().unwrap()["column"], 2);
    assert_eq!(clause.quote, "시험 전용 조항");
    for (key, value) in [
        (
            "segment_id",
            json!(clause.segment_id.replace("12-14", "12-15")),
        ),
        ("clause_path", json!("art8")),
        ("page", json!(13)),
        ("extraction_edition", json!("docproc-text@2.0")),
        (
            "raw_asset_id",
            json!(format!("raw:sha256:{}", "f".repeat(64))),
        ),
        ("bbox", json!([10, 20, 9, 25])),
    ] {
        let mut record = json!(&clause);
        record[key] = value;
        let bad: ClauseOccurrence = serde_json::from_value(record).unwrap();
        assert!(!check_clause_occurrence(&bad).is_empty(), "{key}");
    }
    let mut next = clause.clone();
    next.extraction_edition = "docproc-text@2.0".into();
    next.id = clause
        .id
        .replace(&clause.extraction_edition, &next.extraction_edition);
    assert_ne!(next.id, clause.id);
    assert!(check_clause_occurrence(&next).is_empty());
    next.clause_path_basis = "printed".into();
    next.path_slug = Some(next.clause_path.clone());
    next.clause_path = "제7조".into();
    assert!(check_clause_occurrence(&next).is_empty());
    next.path_slug = Some("art8".into());
    assert!(!check_clause_occurrence(&next).is_empty());
}

#[test]
fn m1_code_set_edition_as_of() {
    let code_set = round_trip::<CodeSet>(fixture!("CodeSet"));
    assert!(check_code_set(&code_set).is_empty());
    let mut earlier = code_set.clone();
    earlier.id = "codes:fixture_8".into();
    earlier.edition = "8".into();
    earlier.notice_date = "2020-07-01".into();
    earlier.effective = "2021-01-01".into();
    assert!(check_code_set(&earlier).is_empty());
    let keys: std::collections::HashSet<_> = [&earlier, &code_set]
        .into_iter()
        .map(|s| (&s.code_system, &s.edition, &s.ranges[0]))
        .collect();
    assert_eq!(keys.len(), 2);
    for field in [
        "judged_as_of",
        "reassess_after_revision",
        "include_future_additions",
        "notice_date",
        "effective",
        "raw_asset_id",
    ] {
        let mut bad = json!(&code_set);
        bad.as_object_mut().unwrap().remove(field);
        assert!(serde_json::from_value::<CodeSet>(bad).is_err(), "{field}");
    }
    earlier.notice_date = "2026-02-30".into();
    assert_eq!(check_code_set(&earlier)[0].rule, "code_set_source");
    earlier.notice_date = "2020-07-01".into();
    earlier.judged_as_of = " ".into();
    assert!(!check_code_set(&earlier).is_empty());
}

#[test]
fn m1_parameter_table_observed_open_range() {
    let mut table = round_trip::<ParameterTable>(fixture!("ParameterTable"));
    assert!(check_parameter_table(&table).is_empty());
    let mut relation = round_trip::<Assertion>(fixture!("Assertion.relation"));
    relation.predicate = RelationType::ParameterFrom.as_str().into();
    relation.object = Some(table.id.clone());
    assert!(check_assertion(&relation).is_empty());
    table.date_key = "renewal_date".into();
    assert!(check_parameter_table(&table).is_empty());
    table.observed_at = None;
    assert_eq!(
        check_parameter_table(&table)[0].rule,
        "parameter_table_observed"
    );
    table.rows.pop();
    assert!(check_parameter_table(&table).is_empty());
    table.rows[0].date_to = Some("2024-12-31".into());
    assert_eq!(check_parameter_table(&table)[0].rule, "parameter_table_row");
    table.rows[0].date_to = Some(table.rows[0].date_from.clone());
    assert!(!check_parameter_table(&table).is_empty());
    table.rows[0].date_to_inclusive = true;
    assert!(check_parameter_table(&table).is_empty());
    table.rows[0].value = MAX_KRW + 1;
    assert!(!check_parameter_table(&table).is_empty());
    table.rows[0].value = 0;
    table.rows[0].elapsed_from = 13;
    assert_eq!(check_parameter_table(&table)[0].rule, "parameter_table_row");
}
