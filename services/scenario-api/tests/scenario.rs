use onjeon_api_types::{EvaluationRequest, ScenarioRequest};
use onjeon_contracts::{
    checks::check_public_scenario_result, checks::check_scenario_result, CalculationIssueCode,
    DisplayStatus, PublicScenarioResult, ResultState, ScenarioResult, Tri, MAX_KRW,
};
use onjeon_ontology::{freeze, Abox, Release};
use onjeon_rules_engine::EvalError;
use onjeon_scenario_api::{create_scenario, evaluate_coverage, ScenarioContext, ScenarioError};
use onjeon_twin_runtime::{evaluate_request, Request, Snapshot};
use serde_json::{json, Value};
use std::{collections::BTreeMap, path::Path};

const ORIGINAL_COVERAGE: &str = "cov:hana_2_1";
const COVERAGE: &str = "cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/art7";
const CONFIG: &str = "sc:hana_2601_3d_v20260701";

fn golden_abox() -> Abox {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../packages/ontology/tests/golden");
    Abox::from_dir(&path).unwrap()
}

fn snapshot(inputs: Value, amount: Value) -> Snapshot {
    rule_snapshot(inputs, json!(true), amount)
}

fn rule_snapshot(inputs: Value, eligibility: Value, amount: Value) -> Snapshot {
    rule_snapshot_with_outside(inputs, eligibility, amount, json!([]))
}

fn rule_snapshot_with_outside(
    inputs: Value,
    eligibility: Value,
    amount: Value,
    outside: Value,
) -> Snapshot {
    pin_rule(golden_abox(), inputs, eligibility, amount, outside)
}

fn pin_rule(
    abox: Abox,
    inputs: Value,
    eligibility: Value,
    amount: Value,
    outside: Value,
) -> Snapshot {
    pin_with_trace(abox, inputs, eligibility, amount, outside, None)
}

fn pin_with_trace(
    mut abox: Abox,
    inputs: Value,
    eligibility: Value,
    amount: Value,
    outside: Value,
    evidence: Option<&str>,
) -> Snapshot {
    // Use the wire contract's identifier format without changing the shared A-box.
    for record in abox.sections.values_mut().flatten() {
        for key in ["id", "subject", "object"] {
            if record[key].as_str() == Some(ORIGINAL_COVERAGE) {
                record[key] = json!(COVERAGE);
            }
        }
    }
    // Reuse the fixture's existing approved link and freeze the synthetic rule bytes into it.
    let mut rule = json!({
        "example_kind": "ontology_case_validation",
        "rule_id": "hana-2601-3d-cancer-dx", "rule_version": "audit-7", "schema_version": "rule-0.2",
        "inputs": inputs, "eligibility": eligibility, "amount": amount,
        "inputs_from_outside_dsl": outside,
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "evidence_refs": [], "publication_state": "fixture_only"
    });
    if let Some(reference) = evidence {
        rule["evidence_refs"] = json!([reference]);
        rule["trace_evidence_refs"] = json!({"amount": reference});
    }
    abox.rule_files.insert(
        "규칙/hana-2601-3d-cancer-dx.json".to_owned(),
        serde_json::to_vec(&rule).unwrap(),
    );
    let original = abox
        .releases
        .iter()
        .find(|r| r.id == "rel:case-r26")
        .unwrap();
    let mut members = original.freeze.members.clone();
    for id in members.values_mut().flatten() {
        if id == ORIGINAL_COVERAGE {
            *id = COVERAGE.to_owned();
        }
    }
    let frozen = freeze(&abox, &members, "case-0.2").unwrap();
    let id = "rel:20261118-1";
    abox.releases.push(Release {
        id: id.to_owned(),
        frozen_at: original.frozen_at.clone(),
        note: None,
        freeze: frozen,
    });
    Snapshot::release(&abox, id).unwrap()
}

#[test]
fn api_preserves_formal_trace_evidence_and_rejects_fixture_local_annotations() {
    let canonical = "assertion:01ARZ3NDEKTSV4RRFFQ69G5FAV";
    let request = serde_json::from_value(json!({
        "cov_id": COVERAGE, "facts": {}, "assumptions": {}, "idempotency_key": "trace-evidence"
    }))
    .unwrap();
    let verified = BTreeMap::new();
    let snapshot = trace_snapshot(json!({}), json!({"krw": 300}), Some(canonical));
    let evaluation = create_scenario(&context(&snapshot, &verified), &request)
        .unwrap()
        .evaluation
        .unwrap();
    assert_eq!(evaluation.trace[1].evidence_ref.as_deref(), Some(canonical));

    let snapshot = trace_snapshot(json!({}), json!({"krw": 300}), Some("fixture-local"));
    let result = create_scenario(&context(&snapshot, &verified), &request);
    assert!(matches!(
        result,
        Err(ScenarioError::Http { status: 500, .. })
    ));
}

fn trace_snapshot(inputs: Value, amount: Value, evidence: Option<&str>) -> Snapshot {
    pin_with_trace(
        golden_abox(),
        inputs,
        json!(true),
        amount,
        json!([]),
        evidence,
    )
}

fn context<'a>(
    snapshot: &'a Snapshot,
    verified: &'a BTreeMap<String, Value>,
) -> ScenarioContext<'a> {
    ScenarioContext {
        trace_id: "trace-scenario-test",
        snapshot,
        candidates: &[CONFIG],
        contract_date: "2026-08-20",
        result_state: serde_json::from_value::<ResultState>(json!({
            "input_freshness": "fresh", "knowledge_freshness": "fresh",
            "usage_restriction": "none", "reproducible": true
        }))
        .unwrap(),
        verified_facts: verified,
        display_status: DisplayStatus::Confirmed,
    }
}

fn public(ctx: &ScenarioContext<'_>, facts: Value, assumptions: Value) -> PublicScenarioResult {
    let request: ScenarioRequest = serde_json::from_value(json!({
        "cov_id": COVERAGE, "facts": facts, "assumptions": assumptions, "idempotency_key": "audit7"
    }))
    .unwrap();
    let result = create_scenario(ctx, &request).unwrap();
    assert!(check_public_scenario_result(&result).is_empty());
    assert!(serde_json::to_value(&result)
        .unwrap()
        .get("dependency")
        .is_none());
    assert_eq!(result.release_id, "rel:20261118-1");
    result
}

fn exact_payout_responses(krw: i64) -> [Result<ScenarioResult, ScenarioError>; 2] {
    let snap = snapshot(json!({}), json!({"krw": krw}));
    let verified = BTreeMap::new();
    let ctx = context(&snap, &verified);
    calculate_both(ctx, json!({})).map(|(response, _)| response)
}

#[test]
fn determined_nonpayment_is_not_applicable_without_overriding_a_hold() {
    let rule = rule_snapshot(json!({}), json!(false), json!({"krw": 100}));
    let verified = BTreeMap::new();
    for (initial, expected) in [
        (DisplayStatus::Confirmed, DisplayStatus::NotApplicable),
        (DisplayStatus::Hold, DisplayStatus::Hold),
        (DisplayStatus::InputMissing, DisplayStatus::InputMissing),
    ] {
        let mut ctx = context(&rule, &verified);
        ctx.display_status = initial;
        for (response, _) in calculate_both(ctx, json!({})) {
            let result = response.unwrap();
            assert_eq!(result.display_status, expected);
            assert_eq!(json!(result)["evaluation"]["payout"]["kind"], "not_payable");
        }
    }
}

#[test]
fn exact_payout_at_the_wire_limit_is_returned_without_rounding() {
    for response in exact_payout_responses(MAX_KRW) {
        let result = response.unwrap();
        assert!(check_scenario_result(&result).is_empty());
        let wire = serde_json::to_value(result).unwrap();
        assert_eq!(wire["display_status"], "confirmed");
        assert_eq!(
            wire["evaluation"]["payout"],
            json!({"kind": "payable", "amount": {"kind": "exact", "krw": MAX_KRW}})
        );
    }
}

#[test]
fn exact_payout_one_won_above_the_wire_limit_returns_a_contract_error() {
    for response in exact_payout_responses(MAX_KRW + 1) {
        let Err(ScenarioError::ContractValidation(violations)) = response else {
            panic!("expected a contract error, got {response:?}");
        };
        assert_eq!(violations.len(), 1, "{violations:?}");
        assert_eq!(violations[0].rule, "amount_out_krw_range");
    }
}

#[test]
fn eligibility_division_by_zero_holds_conditional_payout() {
    let snap = rule_snapshot(
        json!({}),
        json!({"gt":[{"divide_count":[{"krw":90},0,{"rounding":"floor","unit":1}]},{"krw":0}]}),
        json!({"krw":100}),
    );
    let held = public(&context(&snap, &BTreeMap::new()), json!({}), Value::Null);
    assert_eq!(held.display_status, DisplayStatus::Hold);
    let evaluation = json!(held)["evaluation"].clone();
    assert_eq!(
        evaluation["amount_issues"],
        json!([{"code":"zero_denominator","path":"eligibility.gt[0]"}])
    );
    assert_eq!(
        evaluation["payout"]["conditional_amount"]["kind"],
        "unknown"
    );
}

#[test]
fn restricted_or_withdrawn_release_blocks_new_calculations() {
    let snap = snapshot(json!({}), json!({"krw":100}));
    let verified = BTreeMap::new();
    for (knowledge, restriction) in [
        ("withdrawn", "none"),
        ("fresh", "hold"),
        ("fresh", "circuit_breaker"),
        ("withdrawn", "circuit_breaker"),
    ] {
        let mut ctx = context(&snap, &verified);
        ctx.result_state=serde_json::from_value(json!({"input_freshness":"fresh","knowledge_freshness":knowledge,"usage_restriction":restriction,"reproducible":true})).unwrap();
        let held = public(&ctx, json!({}), Value::Null);
        assert!(held.evaluation.is_none());
        assert_eq!(held.display_status, DisplayStatus::Hold);
        assert_eq!(held.blocked_by[0].reason.as_str(), "simulate_blocked");
    }
}

#[test]
fn zero_and_missing_denominators_have_distinct_api_responses() {
    let rounding = json!({"rounding": "floor", "unit": 1});
    for amount in [
        json!({"pro_rata": [{"krw": 100}, 1, "denominator", rounding]}),
        json!({"divide_count": [{"krw": 100}, "denominator", rounding]}),
    ] {
        let snapshot = snapshot(
            json!({"denominator": "int", "use_share": "bool"}),
            json!({"if": "use_share", "then": amount, "else": {"krw": 100}}),
        );
        let verified = BTreeMap::new();
        let ctx = context(&snapshot, &verified);

        let held = public(
            &ctx,
            json!({"denominator": 0, "use_share": true}),
            Value::Null,
        );
        assert_eq!(held.display_status, DisplayStatus::Hold);
        assert!(held.blocked_by.is_empty());
        let wire = serde_json::to_value(&held).unwrap();
        println!("scenario_wire={wire}");
        assert_eq!(wire["display_status"], "hold");
        assert_eq!(wire["evaluation"]["publication_state"], "fixture_only");
        assert_eq!(wire["evaluation"].get("release_id"), Some(&Value::Null));
        assert_eq!(
            wire["evaluation"]["payout"],
            json!({"kind": "payable", "amount": {"kind": "unknown"}})
        );
        assert_eq!(
            wire["evaluation"]["amount_issues"],
            json!([{"code":"zero_denominator", "path":"amount.then"}])
        );
        let personal: EvaluationRequest = serde_json::from_value(json!({
            "cov_ids": [COVERAGE],
            "scenario": {"facts": {"denominator": 0, "use_share": true}},
            "idempotency_key": "audit7"
        }))
        .unwrap();
        let personal_result = evaluate_coverage(&ctx, COVERAGE, &personal).unwrap();
        assert_eq!(serde_json::to_value(personal_result).unwrap(), wire);

        let explanation = held.explain.unwrap();
        let vocabulary: Value =
            serde_json::from_str(include_str!("../../../packages/schemas/vocabulary.json"))
                .unwrap();
        let issue_code = CalculationIssueCode::ZeroDenominator.as_str();
        let issue_axis = vocabulary["axes"]
            .as_array()
            .unwrap()
            .iter()
            .find(|axis| axis["id"] == CalculationIssueCode::AXIS)
            .unwrap();
        let vocabulary_value = issue_axis["values"]
            .as_array()
            .unwrap()
            .iter()
            .find(|value| value["code"] == issue_code)
            .unwrap();
        assert_eq!(explanation.template_id.as_str(), issue_code);
        assert_eq!(
            explanation.text,
            vocabulary_value["screen_ko"].as_str().unwrap()
        );
        assert!(explanation.amounts.is_empty());
        let evaluated = held.evaluation.unwrap();
        assert_eq!(evaluated.eligibility, Tri::True);
        assert!(evaluated.missing_inputs.is_empty());

        for facts in [
            json!({"use_share": true}),
            json!({"denominator": null, "use_share": true}),
            json!({"denominator": 0}),
        ] {
            let missing = public(&ctx, facts.clone(), Value::Null);
            assert_eq!(missing.display_status, DisplayStatus::InputMissing);
            assert!(missing.explain.is_none());
            let evaluation = missing.evaluation.unwrap();
            let wanted = if facts.get("use_share").is_some() {
                "denominator"
            } else {
                "use_share"
            };
            assert_eq!(evaluation.missing_inputs.len(), 1);
            assert_eq!(evaluation.missing_inputs[0].as_str(), wanted);
            assert!(evaluation.amount_issues.is_none());
        }

        let unselected = public(
            &ctx,
            json!({"denominator": 0, "use_share": false}),
            Value::Null,
        );
        assert_eq!(unselected.display_status, DisplayStatus::Confirmed);
        let evaluation = unselected.evaluation.unwrap();
        assert_eq!(evaluation.payout.amount.unwrap().krw, Some(100));
        assert!(evaluation.amount_issues.is_none());
    }
}

#[test]
fn event_list_confirmation_is_scoped_and_preserves_unknown_amounts() {
    let snapshot = snapshot(
        json!({"events": "class_money_list"}),
        json!({"max_over": "events"}),
    );
    let empty = BTreeMap::new();
    let ctx = context(&snapshot, &empty);
    for facts in [
        json!({}),
        json!({"events": []}),
        json!({"events": null}),
        json!({"events": {"confirmed_empty": true}}),
        json!({"events": [{"class": "surgery", "krw": null}]}),
    ] {
        let unknown = public(&ctx, facts, Value::Null);
        assert_eq!(unknown.display_status, DisplayStatus::InputMissing);
        let evaluation = unknown.evaluation.unwrap();
        assert_eq!(evaluation.missing_inputs.len(), 1);
        assert_eq!(evaluation.missing_inputs[0].as_str(), "events");
        assert!(evaluation.payout.amount.unwrap().krw.is_none());
    }
    let assumed = public(&ctx, json!({}), json!({"events": []}));
    assert_eq!(assumed.display_status, DisplayStatus::Confirmed);
    assert_eq!(
        assumed.evaluation.unwrap().payout.amount.unwrap().krw,
        Some(0)
    );

    let contradicted = public(&ctx, json!({"events": null}), json!({"events": []}));
    assert_eq!(contradicted.display_status, DisplayStatus::InputMissing);

    let verified = BTreeMap::from([("events".to_owned(), json!([]))]);
    let verified_ctx = context(&snapshot, &verified);
    let verified = public(&verified_ctx, json!({"events": []}), Value::Null);
    assert_eq!(verified.display_status, DisplayStatus::Confirmed);
    assert_eq!(
        verified.evaluation.unwrap().payout.amount.unwrap().krw,
        Some(0)
    );

    let personal: EvaluationRequest = serde_json::from_value(json!({
        "cov_ids": [COVERAGE], "scenario": {"facts": {"events": []}},
        "confirmed_facts": {"events": []}, "idempotency_key": "audit7"
    }))
    .unwrap();
    let confirmed = evaluate_coverage(&ctx, COVERAGE, &personal).unwrap();
    assert_eq!(confirmed.display_status, DisplayStatus::Confirmed);
    assert_eq!(
        confirmed.evaluation.unwrap().payout.amount.unwrap().krw,
        Some(0)
    );

    // The runtime entry point is safe even when used without the scenario adapter.
    let runtime = evaluate_request(
        &snapshot,
        &Request {
            candidates: &[CONFIG],
            contract_date: ctx.contract_date,
            coverage: COVERAGE,
            facts: json!({"events": []}).as_object().unwrap(),
        },
    );
    assert_eq!(runtime.engine_calls, 1);
    assert_eq!(runtime.eval.unwrap().unwrap().missing_inputs, ["events"]);
}

#[test]
fn public_scenario_rejects_private_ids_in_engine_trace() {
    let snap = snapshot(
        json!({"event": "string"}),
        json!({
            "if": {"eq": ["event", {"str": "example event"}]},
            "then": {"krw": 100},
            "else": {"krw": 200},
        }),
    );
    let verified = BTreeMap::new();
    let ctx = context(&snap, &verified);
    let accepted = public(&ctx, json!({"event": "example event"}), Value::Null);
    assert!(accepted
        .evaluation
        .unwrap()
        .trace
        .iter()
        .any(|entry| { entry.result.as_str().contains("example event") }));

    let private_id = "contract:01ARZ3NDEKTSV4RRFFQ69G5FAV";
    let request: ScenarioRequest = serde_json::from_value(json!({
        "cov_id": COVERAGE,
        "facts": {"event": format!("event reference {private_id}")},
        "idempotency_key": "audit9"
    }))
    .unwrap();
    assert!(matches!(
        create_scenario(&ctx, &request),
        Err(ScenarioError::PublicIdentifier(
            "private identifier in public text"
        ))
    ));
    let personal: EvaluationRequest = serde_json::from_value(json!({
        "cov_ids": [COVERAGE],
        "scenario": {"facts": request.facts},
        "idempotency_key": "audit9"
    }))
    .unwrap();
    let response = evaluate_coverage(&ctx, COVERAGE, &personal).unwrap();
    assert!(response
        .evaluation
        .unwrap()
        .trace
        .iter()
        .any(|entry| { entry.result.contains(private_id) }));
}

#[test]
fn pre_engine_link_block_retains_its_distinct_wire_shape() {
    let snap = snapshot(json!({}), json!({"krw": 100}));
    let verified = BTreeMap::new();
    let mut ctx = context(&snap, &verified);
    ctx.candidates = &[];
    let result = public(&ctx, json!({}), Value::Null);
    assert_eq!(result.display_status, DisplayStatus::Hold);
    assert_eq!(result.blocked_by.len(), 1);
    assert!(result.evaluation.is_none());
    assert!(result.explain.is_none());
}

#[test]
fn release_integrity_is_checked_before_request_facts() {
    let mut abox = golden_abox();
    abox.rule_files
        .insert("규칙/hana-2601-3d-cancer-dx.json".into(), b"{}".to_vec());
    let snap = Snapshot::release(&abox, "rel:case-r26").unwrap();
    assert!(!snap.integrity_findings().is_empty());
    let facts = BTreeMap::new();
    let mut ctx = context(&snap, &facts);
    ctx.contract_date = "invalid";
    let request = serde_json::from_value(json!({
        "cov_id": COVERAGE, "facts": {}, "idempotency_key": "audit9"
    }))
    .unwrap();
    assert!(matches!(
        create_scenario(&ctx, &request),
        Err(ScenarioError::Integrity)
    ));
}

const INVALID_INPUT: &str = include_str!(
    "../../../packages/schemas/codegen/tests/fixtures/ErrorResponse.engine_validation.fixture.json"
);
const INTERNAL: &str = include_str!(
    "../../../packages/schemas/codegen/tests/fixtures/ErrorResponse.engine_internal.fixture.json"
);
const DATE_RANGE: &str = include_str!("../../../packages/schemas/codegen/tests/fixtures/ScenarioResult.date_out_of_range.fixture.json");

fn calculate_both<'a>(
    mut ctx: ScenarioContext<'a>,
    facts: Value,
) -> [(Result<ScenarioResult, ScenarioError>, &'a str); 2] {
    let request: ScenarioRequest = serde_json::from_value(json!({
        "cov_id": COVERAGE, "facts": facts, "idempotency_key": "audit9"
    }))
    .unwrap();
    let personal: EvaluationRequest = serde_json::from_value(json!({
        "cov_ids": [COVERAGE], "scenario": {"facts": facts}, "idempotency_key": "audit9"
    }))
    .unwrap();
    let public = create_scenario(&ctx, &request).map(|response| {
        assert!(check_public_scenario_result(&response).is_empty());
        serde_json::from_value(serde_json::to_value(response).unwrap()).unwrap()
    });
    let public_trace = ctx.trace_id;
    ctx.trace_id = "trace-personal-test";
    let personal = evaluate_coverage(&ctx, COVERAGE, &personal);
    [(public, public_trace), (personal, ctx.trace_id)]
}

/// Both routes must emit the same contract fixture, with their own request trace on errors.
fn assert_contract(ctx: ScenarioContext<'_>, facts: Value, status: u16, fixture: &str) {
    for (response, trace_id) in calculate_both(ctx, facts) {
        let mut expected: Value = serde_json::from_str(fixture).unwrap();
        let body = match response {
            Ok(result) => {
                assert_eq!(status, 200);
                assert!(check_scenario_result(&result).is_empty());
                serde_json::to_value(result).unwrap()
            }
            Err(ScenarioError::Http {
                status: actual,
                body,
            }) => {
                assert_eq!(actual, status);
                expected["trace_id"] = json!(trace_id);
                serde_json::to_value(body).unwrap()
            }
            Err(other) => panic!("expected a wire response, got {other:?}"),
        };
        assert_eq!(body, expected);
    }
}

fn window_rule(duration: Value, counted: bool, eligibility: Value, amount: Value) -> Snapshot {
    rule_snapshot_with_outside(
        json!({"in_window":"bool", "eligible":"bool"}),
        eligibility,
        amount,
        json!([{
            "name":"in_window", "judged_by":"time_stage", "anchor_fact":"start",
            "duration":duration, "anchor_day_counted":counted, "dates_facts":["event"]
        }]),
    )
}

#[test]
fn required_time_stage_date_overflow_returns_a_held_result() {
    let mut held: Value = serde_json::from_str(DATE_RANGE).unwrap();
    held["judgements"] = json!([{
        "input_name":"in_window", "value":"unknown", "judged_by":"time_stage",
        "evidence_assertion_ids":[]
    }]);
    let verified = BTreeMap::new();
    for (eligibility, amount) in [
        (json!("in_window"), json!({"krw":1})),
        (
            json!(true),
            json!({"if":"in_window", "then":{"krw":1}, "else":{"krw":2}}),
        ),
    ] {
        let rule = window_rule(json!({"value":1,"unit":"day"}), false, eligibility, amount);
        let overflow = json!({"start":"2199-12-31", "event":"2199-12-31"});
        assert_contract(
            context(&rule, &verified),
            overflow.clone(),
            200,
            &held.to_string(),
        );
        for (response, _) in calculate_both(
            context(&rule, &verified),
            json!({"start":"2199-12-30", "event":"2199-12-31"}),
        ) {
            let result = response.unwrap();
            assert_eq!(result.display_status, DisplayStatus::Confirmed);
            let evaluation = result.evaluation.unwrap();
            assert_eq!(evaluation.eligibility, Tri::True);
            assert_eq!(evaluation.payout.amount.unwrap().krw, Some(1));
        }
        let runtime = evaluate_request(
            &rule,
            &Request {
                candidates: &[CONFIG],
                contract_date: "2026-08-20",
                coverage: COVERAGE,
                facts: overflow.as_object().unwrap(),
            },
        );
        assert_eq!(runtime.engine_calls, 1);
        assert_eq!(runtime.judgements[0].value, Tri::Unknown);
        let evaluation = runtime.eval.unwrap();
        assert!(
            matches!(evaluation, Err(EvalError::DateOutOfRange { .. })),
            "{evaluation:?}"
        );
    }
}

#[test]
fn inclusive_windows_can_end_on_the_last_supported_day() {
    let verified = BTreeMap::new();
    for (unit, start) in [
        ("day", "2199-12-31"),
        ("calendar_month", "2199-12-01"),
        ("calendar_year", "2199-01-01"),
    ] {
        let rule = window_rule(
            json!({"value":1,"unit":unit}),
            true,
            json!("in_window"),
            json!({"krw":1}),
        );
        let dates = json!({"start":start, "event":"2199-12-31"});
        for (response, _) in calculate_both(context(&rule, &verified), dates) {
            let result = response.unwrap();
            assert_eq!(result.display_status, DisplayStatus::Confirmed, "{unit}");
            assert!(result.result_code.is_none());
            assert_eq!(result.judgements[0].value, Tri::True);
            let evaluation = result.evaluation.unwrap();
            assert_eq!(evaluation.eligibility, Tri::True);
            assert_eq!(evaluation.payout.amount.unwrap().krw, Some(1));
        }
    }
}

#[test]
fn invalid_pinned_time_stage_duration_returns_the_internal_error() {
    let dates = [
        json!({"start":"2026-12-01", "event":"2026-12-02"}),
        json!({"start":"2026-12-01"}),
        json!({"event":"2026-12-02"}),
        json!({"start":"2026-12-01", "event":"not-a-date"}),
    ];
    for duration in [
        json!({"value":0,"unit":"day"}),
        json!({"value":-1,"unit":"day"}),
        Value::Null,
        json!({"value":1,"unit":"bad_unit"}),
    ] {
        let rule = window_rule(duration, false, json!("in_window"), json!({"krw":1}));
        for facts in &dates {
            assert_contract(
                context(&rule, &BTreeMap::new()),
                facts.clone(),
                500,
                INTERNAL,
            );
        }
    }
}

#[test]
fn decisive_boolean_or_conditional_payout_absorbs_a_time_stage_overflow() {
    let dates = json!({"start":"2199-12-31", "event":"2199-12-31"});
    let day = json!({"value":1,"unit":"day"});
    let verified = BTreeMap::new();
    for (eligibility, expected, status) in [
        (
            json!({"all":["in_window", false]}),
            Tri::False,
            DisplayStatus::NotApplicable,
        ),
        (
            json!({"any":[true, "in_window"]}),
            Tri::True,
            DisplayStatus::Confirmed,
        ),
    ] {
        let rule = window_rule(day.clone(), false, eligibility, json!({"krw":1}));
        let runtime = evaluate_request(
            &rule,
            &Request {
                candidates: &[CONFIG],
                contract_date: "2026-08-20",
                coverage: COVERAGE,
                facts: dates.as_object().unwrap(),
            },
        );
        assert_eq!(runtime.engine_calls, 1);
        assert_eq!(runtime.judgements[0].value, Tri::Unknown);
        let runner_evaluation = runtime.eval.unwrap().unwrap();
        for (response, _) in calculate_both(context(&rule, &verified), dates.clone()) {
            let result = response.unwrap();
            assert_eq!(result.display_status, status);
            assert!(result.result_code.is_none());
            let evaluation = result.evaluation.unwrap();
            assert_eq!(evaluation.eligibility, expected);
            assert!(evaluation.missing_inputs.is_empty());
            assert!(evaluation
                .trace
                .iter()
                .any(|t| t.result.starts_with("error:")));
            assert_eq!(
                (
                    &evaluation.input_snapshot_hash,
                    serde_json::to_value(&evaluation.trace).unwrap(),
                ),
                (
                    &runner_evaluation.input_snapshot_hash,
                    serde_json::to_value(&runner_evaluation.trace).unwrap(),
                ),
            );
        }
    }

    let amount = json!({"if":"in_window", "then":{"krw":1}, "else":{"krw":2}});
    let rule = window_rule(day, false, json!("eligible"), amount);
    for (response, _) in calculate_both(context(&rule, &verified), dates) {
        let result = response.unwrap();
        assert_eq!(result.display_status, DisplayStatus::InputMissing);
        assert!(result.result_code.is_none());
        let evaluation = result.evaluation.unwrap();
        assert_eq!(evaluation.missing_inputs, ["eligible"]);
        assert_eq!(
            serde_json::to_value(evaluation.payout).unwrap(),
            json!({
                "kind":"undetermined", "conditional_amount":{"kind":"unknown"}
            })
        );
    }
}

#[test]
fn time_stage_requires_both_dates_from_the_effective_fact_source() {
    let rule = window_rule(
        json!({"value":1,"unit":"day"}),
        false,
        json!("in_window"),
        json!({"krw":1}),
    );
    for (given, missing) in [("start", "event"), ("event", "start")] {
        let facts = json!({given:"2199-12-31"});
        assert_contract(
            context(&rule, &BTreeMap::new()),
            facts.clone(),
            400,
            INVALID_INPUT,
        );
        let verified = BTreeMap::from([(missing.to_owned(), Value::Null)]);
        assert_contract(context(&rule, &verified), facts, 500, INTERNAL);
    }
}

#[test]
fn an_empty_array_or_list_marker_is_invalid_for_a_scalar_date() {
    let rule = rule_snapshot(
        json!({"event":"date"}),
        json!({"gte":["event", {"date":"2026-01-01"}]}),
        json!({"krw":1}),
    );
    for event in [json!([]), json!({"confirmed_empty":true})] {
        assert_contract(
            context(&rule, &BTreeMap::new()),
            json!({"event":event}),
            400,
            INVALID_INPUT,
        );
    }
}

#[test]
fn input_stage_dates_are_attributed_to_the_source_that_supplied_them() {
    let declarations = [
        json!({"judged_by":"ontology", "code_fact":"dx_code", "as_of_fact":"diagnosis_date"}),
        json!({"judged_by":"time_stage", "anchor_fact":"contract_date",
               "duration":{"value":1,"unit":"day"}, "dates_facts":["diagnosis_date"]}),
        json!({"judged_by":"time_stage", "anchor_fact":"diagnosis_date",
               "duration":{"value":1,"unit":"day"}, "dates_facts":["contract_date"]}),
    ];
    for mut declaration in declarations {
        declaration["name"] = json!("qualifies");
        // The date is consumed only by the judgement, not by the DSL.
        let rule = rule_snapshot_with_outside(
            json!({"qualifies":"bool"}),
            json!("qualifies"),
            json!({"krw":1}),
            json!([declaration]),
        );
        if declaration["judged_by"] == "ontology" {
            for facts in [
                json!({"dx_code":"C16"}),
                json!({"dx_code":"C16", "diagnosis_date":null}),
                json!({"diagnosis_date":"not-a-date"}),
            ] {
                let unknown = public(&context(&rule, &BTreeMap::new()), facts, Value::Null);
                assert_eq!(unknown.judgements[0].value, Tri::Unknown);
                assert_eq!(unknown.display_status, DisplayStatus::InputMissing);
            }
        }
        for bad_date in [json!("not-a-date"), json!(20261201), json!([])] {
            let request = json!({"dx_code":"C16", "diagnosis_date":bad_date});
            let verified_code = BTreeMap::from([("dx_code".into(), json!("C16"))]);
            assert_contract(context(&rule, &verified_code), request, 400, INVALID_INPUT);
        }
        let verified_date = BTreeMap::from([("diagnosis_date".into(), json!("not-a-date"))]);
        assert_contract(
            context(&rule, &verified_date),
            json!({"dx_code":"C16", "diagnosis_date":"2026-12-01"}),
            500,
            INTERNAL,
        );

        let verified_date = BTreeMap::from([("diagnosis_date".into(), json!("2026-08-20"))]);
        let corrected = public(
            &context(&rule, &verified_date),
            json!({"dx_code":"C16", "diagnosis_date":"not-a-date", "contract_date":[]}),
            Value::Null,
        );
        assert_eq!(corrected.judgements.len(), 1);
        assert_eq!(corrected.judgements[0].input_name.as_str(), "qualifies");
        assert!(corrected.evaluation.is_some());
    }
}

#[test]
fn malformed_ontology_codes_are_attributed_to_the_effective_fact_source() {
    let rule = rule_snapshot_with_outside(
        json!({"qualifies":"bool"}),
        json!("qualifies"),
        json!({"krw":1}),
        json!([{"name":"qualifies", "judged_by":"ontology",
                "code_fact":"dx_code", "as_of_fact":"diagnosis_date"}]),
    );
    let empty = BTreeMap::new();
    for bad_code in [json!(123), json!("not-a-code")] {
        assert_contract(
            context(&rule, &empty),
            json!({"dx_code":bad_code, "diagnosis_date":"2026-08-20"}),
            400,
            INVALID_INPUT,
        );
        assert_contract(
            context(&rule, &empty),
            json!({"dx_code":bad_code}),
            400,
            INVALID_INPUT,
        );
        let verified = BTreeMap::from([("dx_code".into(), bad_code)]);
        assert_contract(
            context(&rule, &verified),
            json!({"dx_code":"C16", "diagnosis_date":"2026-08-20"}),
            500,
            INTERNAL,
        );
    }
    for facts in [json!({}), json!({"dx_code":null})] {
        for (response, _) in calculate_both(context(&rule, &empty), facts) {
            let result = response.unwrap();
            assert_eq!(result.judgements[0].value, Tri::Unknown);
            assert_eq!(result.display_status, DisplayStatus::InputMissing);
        }
    }
    let verified = BTreeMap::from([("dx_code".into(), json!("C16.1"))]);
    for (response, _) in calculate_both(
        context(&rule, &verified),
        json!({"dx_code":"not-a-code", "diagnosis_date":"2026-08-20"}),
    ) {
        let result = response.unwrap();
        assert_eq!(result.judgements[0].value, Tri::True);
        assert_eq!(result.display_status, DisplayStatus::Confirmed);
    }
}

#[test]
fn malformed_pinned_ontology_range_returns_the_internal_error() {
    let mut abox = golden_abox();
    let codes = abox
        .sections
        .values_mut()
        .flatten()
        .find(|record| record["id"] == "codes:kcd9_malignant_21")
        .unwrap();
    codes["ranges"] = json!(["not-a-code-range"]);
    let rule = pin_rule(
        abox,
        json!({"qualifies":"bool"}),
        json!("qualifies"),
        json!({"krw":1}),
        json!([{"name":"qualifies", "judged_by":"ontology", "code_fact":"dx_code"}]),
    );
    assert_contract(
        context(&rule, &BTreeMap::new()),
        json!({"dx_code":"C16"}),
        500,
        INTERNAL,
    );
}

#[test]
fn invalid_input_date_range_and_required_overflow_have_distinct_wire_responses() {
    let eligible = json!({"gte":[{"date_add":["event", {"value":1, "unit":"day"}]}, "event"]});
    let rule = rule_snapshot(
        json!({"event":"date", "amount":"money_krw"}),
        eligible,
        json!({"add":["amount", {"krw":1}]}),
    );
    let verified = BTreeMap::new();
    for date in ["2026-02-30", "2200-01-01"] {
        assert_contract(
            context(&rule, &verified),
            json!({"event":date}),
            400,
            INVALID_INPUT,
        );
    }
    assert_contract(
        context(&rule, &verified),
        json!({"event":"2199-12-31"}),
        200,
        DATE_RANGE,
    );
    assert_contract(
        context(&rule, &verified),
        json!({"event":"2026-12-01","amount":i64::MAX}),
        500,
        INTERNAL,
    );
    let mut bad_date = context(&rule, &verified);
    bad_date.contract_date = "invalid";
    assert_contract(bad_date, json!({}), 400, INVALID_INPUT);

    let trusted = BTreeMap::from([("event".into(), json!("invalid"))]);
    assert_contract(
        context(&rule, &trusted),
        json!({"event":"2026-12-01"}),
        500,
        INTERNAL,
    );
}

#[test]
fn reversed_dates_are_attributed_to_the_operands_that_failed() {
    let request_dates = json!({"start":"2026-12-02", "end":"2026-12-01"});
    let start = json!({"date":"2026-12-02"});
    let end = json!({"date":"2026-12-01"});
    let verified = BTreeMap::new();
    for (a, b, status, expected) in [
        (json!("start"), json!("end"), 400, INVALID_INPUT),
        (json!("start"), end.clone(), 400, INVALID_INPUT),
        (start.clone(), end.clone(), 500, INTERNAL),
        (
            json!({"date_add":[end.clone(), {"value":1,"unit":"day"}]}),
            end.clone(),
            500,
            INTERNAL,
        ),
        (
            json!({"date_add":["start", {"value":1,"unit":"day"}]}),
            json!("end"),
            500,
            INTERNAL,
        ),
    ] {
        let condition = json!({"lt":[{"days_between":[a, b, {"inclusive_start":true, "inclusive_end":true}]}, 90]});
        let rule = rule_snapshot(
            json!({"start":"date","end":"date"}),
            condition,
            json!({"krw":1}),
        );
        // Even unrelated request facts cannot turn a constant rule defect into a 400.
        assert_contract(
            context(&rule, &verified),
            request_dates.clone(),
            status,
            expected,
        );
    }
    let constant_interval =
        json!({"days_between":[start,end,{"inclusive_start":true,"inclusive_end":true}]});
    let rule = rule_snapshot(
        json!({}),
        json!({"lt":[constant_interval,90]}),
        json!({"krw":1}),
    );
    assert_contract(context(&rule, &verified), json!({}), 500, INTERNAL);
    let cond = json!({"lt":[{"days_between":["start","end", {"inclusive_start":false, "inclusive_end":true}]}, 90]});
    let rule = rule_snapshot(json!({"start":"date","end":"date"}), cond, json!({"krw":1}));
    let verified_end = BTreeMap::from([("end".into(), json!("2026-12-01"))]);
    assert_contract(
        context(&rule, &verified_end),
        request_dates.clone(),
        400,
        INVALID_INPUT,
    );
    let trusted = serde_json::from_value(request_dates.clone()).unwrap();
    assert_contract(
        context(&rule, &trusted),
        request_dates.clone(),
        500,
        INTERNAL,
    );

    let band = json!({"anniversary_band":["start","end",[[0,"1"]],{"boundary":"lower_inclusive"}]});
    let rule = snapshot(
        json!({"start":"date","end":"date"}),
        json!({"multiply_rate":[{"krw":10},band,{"rounding":"floor","unit":1}]}),
    );
    assert_contract(context(&rule, &verified), request_dates, 400, INVALID_INPUT);
}

#[test]
fn numeric_operand_constraints_identify_only_correctable_request_facts() {
    let round = json!({"rounding":"floor","unit":1});
    let verified = BTreeMap::new();
    for (amount, n, status, expected) in [
        (
            json!({"multiply_count":[{"krw":10}, "n"]}),
            -1,
            400,
            INVALID_INPUT,
        ),
        (
            json!({"divide_count":[{"krw":10}, "n", round]}),
            -1,
            400,
            INVALID_INPUT,
        ),
        (
            json!({"pro_rata":[{"krw":10}, "n", 3, round]}),
            -1,
            400,
            INVALID_INPUT,
        ),
        (
            json!({"pro_rata":[{"krw":10}, 1, "n", round]}),
            -1,
            400,
            INVALID_INPUT,
        ),
        (
            json!({"pro_rata":[{"krw":10}, "n", 3, round]}),
            4,
            400,
            INVALID_INPUT,
        ),
        (
            json!({"pro_rata":[{"krw":10}, -1, "n", round]}),
            3,
            500,
            INTERNAL,
        ),
    ] {
        let rule = snapshot(json!({"n":"int"}), amount);
        assert_contract(context(&rule, &verified), json!({"n":n}), status, expected);
    }
}
