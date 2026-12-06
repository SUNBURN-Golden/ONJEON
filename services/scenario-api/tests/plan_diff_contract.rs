use onjeon_api_types::PlanDiffResponse;
use onjeon_contracts::{checks::check_plan_diff, DiffGroup, DiffType, DisplayStatus};
use serde_json::{json, Value};

const FIXTURE: &str = include_str!(
    "../../../packages/schemas/codegen/tests/api_fixtures/PlanDiffResponse.fixture.json"
);

#[test]
fn standalone_plan_diff_requires_evidence_when_reading_and_writing() {
    let wire: Value = serde_json::from_str(FIXTURE).unwrap();
    let response: PlanDiffResponse = serde_json::from_value(wire.clone()).unwrap();
    assert!(check_plan_diff(&response.diff).is_empty());
    assert_eq!(serde_json::to_value(&response).unwrap(), wire);

    for (key, refs) in [
        ("coverage_refs", vec![]),
        ("coverage_refs", vec!["cov:latest"]),
        ("refs", vec![]),
        ("refs", vec!["unresolved"]),
        (
            "refs",
            vec!["clause:seg:0123456789ab:p12-14:terms:seg-1.0/art7#p15:docproc-text@1.0"],
        ),
    ] {
        let mut invalid_wire = wire.clone();
        invalid_wire["diff"]["groups"][0]["items"][0][key] = json!(refs);
        let mut invalid_response = response.clone();
        let item = &mut invalid_response.diff.groups[0].items[0];
        let refs = refs.into_iter().map(str::to_owned).collect();
        match key {
            "coverage_refs" => item.coverage_refs = refs,
            "refs" => item.refs = refs,
            _ => unreachable!(),
        }
        let rule = "plan_diff_item_has_coverage_and_evidence";
        let incoming = serde_json::from_value::<PlanDiffResponse>(invalid_wire).unwrap_err();
        assert!(incoming.to_string().contains(rule), "{incoming}");
        let outgoing = serde_json::to_value(&invalid_response).unwrap_err();
        assert!(outgoing.to_string().contains(rule), "{outgoing}");
    }
}

#[test]
fn standalone_plan_diff_rejects_confirmed_amounts_for_unknown_differences() {
    let mut response: PlanDiffResponse = serde_json::from_str(FIXTURE).unwrap();
    for diff_type in [DiffType::Unknown, DiffType::PriceBasisDiff] {
        let item = &mut response.diff.groups[0].items[0];
        item.diff_type = diff_type;
        item.amounts[0].display_status = DisplayStatus::Confirmed;
        item.amounts[0].krw = Some(0);
        item.amounts[0].source = Some("scenario:fixture".to_owned());
        let error = serde_json::to_value(&response).unwrap_err();
        assert!(error.to_string().contains("plan_diff_amount_unavailable"));
    }
}

#[test]
fn standalone_plan_diff_rejects_misclassified_items_when_reading_and_writing() {
    let mut wire: Value = serde_json::from_str(FIXTURE).unwrap();
    let mut response: PlanDiffResponse = serde_json::from_value(wire.clone()).unwrap();
    let rule = "plan_diff_type_matches_group";
    for diff_type in [DiffType::LoseAmount, DiffType::NewExclusion] {
        let group = &mut response.diff.groups[0];
        group.group = DiffGroup::Added;
        group.items[0].diff_type = diff_type;
        wire["diff"]["groups"][0]["group"] = json!("added");
        wire["diff"]["groups"][0]["items"][0]["diff_type"] = json!(diff_type);
        let incoming = serde_json::from_value::<PlanDiffResponse>(wire.clone()).unwrap_err();
        assert!(incoming.to_string().contains(rule), "{incoming}");
        let outgoing = serde_json::to_value(&response).unwrap_err();
        assert!(outgoing.to_string().contains(rule), "{outgoing}");
    }
}
