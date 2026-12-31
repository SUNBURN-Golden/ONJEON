use onjeon_contracts::{AssertionOrigin, EvidenceRole, ReviewStatus};
use onjeon_knowledge::structures::fixture_cases;
use serde_json::{json, Value};
use std::collections::BTreeSet;

const BUNDLE: &[u8] = include_bytes!("../../../packages/fixtures/structures/candidates.json");
fn dictionary() -> Value {
    serde_json::from_str(include_str!(
        "../../../data/label-dictionary/candidate-v1.json"
    ))
    .unwrap()
}

#[test]
fn structures_all_cases_are_unpublished_and_blocked() {
    let cases = fixture_cases(BUNDLE, &dictionary()).unwrap();
    assert_eq!(cases.len(), 9);
    let mut kinds = BTreeSet::new();
    for case in cases.values() {
        assert_eq!(case.capability(), Err("ONJ-TW-U-010"));
        assert!(!case.unsupported.trim().is_empty());
        for (label, assertion) in &case.assertions {
            kinds.insert(label);
            assert_eq!(assertion.origin, AssertionOrigin::Fixture);
            assert!(matches!(
                assertion.review_status,
                ReviewStatus::Pending | ReviewStatus::Hold
            ));
            assert_eq!(
                assertion.review_status == ReviewStatus::Hold,
                assertion.hold_reason.is_some()
            );
            assert!(assertion.review_decision_id.is_none());
            assert_eq!(assertion.evidence[0].role, EvidenceRole::Basis);
            if label == "가입 제약" {
                assert_eq!(assertion.evidence[1].role, EvidenceRole::CrossCheck);
                assert!(assertion.evidence[1].ref_.contains(":summary:"));
            }
        }
    }
    assert_eq!(kinds.len(), 10);
    let caregiver = &cases["caregiver"].assertions[0].1;
    assert_eq!(caregiver.predicate, "parameter_from");
    assert_eq!(caregiver.review_status, ReviewStatus::Hold);
    assert_eq!(cases["surgery"].assertions[0].1.predicate, "defined_by");
    assert_eq!(
        cases["rider_dependency"].assertions[0].1.predicate,
        "terminates_with"
    );
    assert_eq!(
        cases["death"].assertions[0]
            .1
            .value
            .as_ref()
            .unwrap()
            .normalized
            .as_ref()
            .unwrap()["denominator"],
        2
    );
}

#[test]
fn structures_reject_missing_kind_duplicate_assertion_and_publication_attempts() {
    let original: Value = serde_json::from_slice(BUNDLE).unwrap();
    for (path, change) in [
        ("/origin", json!("pipeline")),
        ("/publication_state", json!("released")),
        (
            "/cases/0/claims/1/id",
            original["cases"][0]["claims"][0]["id"].clone(),
        ),
        ("/cases/0/claims/0/label", json!("제외")),
        ("/cases/1/claims/0/predicate", json!("invented_relation")),
        ("/cases/1/unsupported", json!("")),
        ("/cases/2/structure", json!("caregiver")),
    ] {
        let mut changed = original.clone();
        *changed.pointer_mut(path).unwrap() = change;
        assert!(
            fixture_cases(&serde_json::to_vec(&changed).unwrap(), &dictionary()).is_err(),
            "{path}"
        );
    }
    let mut injected = original.clone();
    injected["cases"][0]["claims"][0]["review_status"] = json!("accepted");
    assert!(fixture_cases(&serde_json::to_vec(&injected).unwrap(), &dictionary()).is_err());
    let mut missing = original;
    missing["cases"].as_array_mut().unwrap().pop();
    assert!(fixture_cases(&serde_json::to_vec(&missing).unwrap(), &dictionary()).is_err());
}

#[test]
fn structures_external_tables_have_fixture_keys_but_remain_unresolved() {
    let cases = fixture_cases(BUNDLE, &dictionary()).unwrap();
    let codes: Value = serde_json::from_str(include_str!(
        "../../../packages/schemas/codegen/tests/fixtures/CodeSet.fixture.json"
    ))
    .unwrap();
    let costs: Value = serde_json::from_str(include_str!(
        "../../../packages/schemas/codegen/tests/fixtures/ParameterTable.fixture.json"
    ))
    .unwrap();
    for (case, source) in [("surgery", codes), ("caregiver", costs)] {
        let assertion = &cases[case].assertions[0].1;
        assert_eq!(source["origin"], "fixture");
        assert_eq!(assertion.object.as_deref(), source["id"].as_str());
        assert_eq!(assertion.review_status, ReviewStatus::Hold);
    }
    let mut changed: Value = serde_json::from_slice(BUNDLE).unwrap();
    changed["cases"][1]["claims"][0]
        .as_object_mut()
        .unwrap()
        .remove("hold_reason");
    assert!(fixture_cases(&serde_json::to_vec(&changed).unwrap(), &dictionary()).is_err());
}
