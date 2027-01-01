use super::*;
const PATH: &str = "/v1/need-assessments";
fn server() -> Api {
    Api::test(
        serde_json::from_str(include_str!(
            "../../../../../docs/gates/s1/mock/release.json"
        ))
        .unwrap(),
    )
    .unwrap()
}
fn request(status: &str, assumptions: Value, key: &str) -> Value {
    json!({"concerns":["accident"], "holdings_status":status,
       "explicit_assumptions":assumptions, "idempotency_key":key})
}
fn assess(api: &mut Api, req: Value) -> Value {
    let (code, body) = api.handle("POST", PATH, req.clone());
    assert_eq!(code, 200);
    let decoded: PublicNeedResult = serde_json::from_value(body.clone()).unwrap();
    let input: NeedAssessmentRequest = serde_json::from_value(req).unwrap();
    assert!(check_public_need_result(&decoded, &input.explicit_assumptions).is_empty());
    assert!(decoded.criteria_release_id.is_none());
    for reason in &decoded.reasons {
        match reason.statement_kind.as_str() {
            "user_assumption" => assert!(input.explicit_assumptions
                [reason.request_assumption_key.as_ref().unwrap().as_str()]
            .is_boolean()),
            "fact" => {
                assert_eq!(
                    reason.evidence,
                    std::slice::from_ref(&api.frozen.evidence.clause.id)
                );
                assert_eq!(
                    reason.assertion_refs,
                    std::slice::from_ref(&api.frozen.template.amount_assertion)
                );
            }
            "unknown" => assert!(!reason.unknown_overlap.as_ref().unwrap().is_empty()),
            _ => panic!("unauthorized reason kind"),
        }
    }
    for key in [
        "score",
        "rank",
        "recommendation",
        "amount_krw",
        "defaults",
        "criterion_version_ref",
        "user_assumption_ref",
    ] {
        assert!(!body.to_string().contains(key));
    }
    body
}

#[test]
fn need_four_verdicts_and_single_decisive_question() {
    let mut api = server();
    let mut ids = std::collections::BTreeSet::new();
    for (status, assumptions, verdict, question) in [
        ("confirmed", json!({"covered":true}), "keep", None),
        (
            "none_declared",
            json!({"can_self_fund":true}),
            "no_add",
            None,
        ),
        (
            "none_declared",
            json!({"can_self_fund":false}),
            "review_add",
            None,
        ),
        (
            "confirmed",
            json!({"covered":false,"can_self_fund":false}),
            "review_add",
            None,
        ),
        (
            "confirmed",
            json!({"covered":false}),
            "hold",
            Some("can_self_fund"),
        ),
        (
            "confirmed",
            json!({"can_self_fund":false}),
            "hold",
            Some("covered"),
        ),
        (
            "none_declared",
            json!({"can_self_fund":null}),
            "hold",
            Some("can_self_fund"),
        ),
        (
            "unknown",
            json!({"can_self_fund":false}),
            "hold",
            Some("holdings_status"),
        ),
        ("skipped", json!({}), "hold", Some("holdings_status")),
        (
            "pending_confirmation",
            json!({"covered":true}),
            "hold",
            Some("holdings_status"),
        ),
    ] {
        let result = assess(
            &mut api,
            request(status, assumptions, &format!("case-{}", ids.len())),
        );
        assert_eq!(result["verdict"], verdict);
        assert!(ids.insert(result["id"].to_string()));
        let inputs = result["decisive_inputs"].as_array().unwrap();
        assert_eq!(inputs.len(), usize::from(question.is_some()));
        if let Some(q) = question {
            // Missing user input leaves the source available for a follow-up calculation.
            assert_eq!(result["result_state"]["usage_restriction"], "none");
            assert_eq!(inputs[0]["input"], q);
            assert_eq!(result["dependency"]["unknown_overlap"][0]["ref"], q);
        }
    }
}

#[test]
fn need_unavailable_basis_cannot_support_a_conclusion() {
    for damage in 0..3 {
        let mut api = server();
        match damage {
            0 => api.frozen.evidence.assertions[0].review_status = ReviewStatus::Hold,
            1 => api.frozen.manifest.members.assertions.clear(),
            _ => api.held = true,
        }
        let result = assess(
            &mut api,
            request("confirmed", json!({"covered":true}), "held"),
        );
        assert_eq!(result["verdict"], "hold");
        assert_eq!(result["result_state"]["usage_restriction"], "hold");
        assert_eq!(result["reasons"][0]["statement_kind"], "unknown");
        assert_eq!(result["reasons"].as_array().unwrap().len(), 1);
        assert_eq!(result["decisive_inputs"], json!([]));
    }
}

#[test]
fn need_rejects_unsourced_defaults_incentives_and_unknown_private_fields() {
    let mut api = server();
    for forbidden in [
        "score",
        "rank",
        "family_history",
        "defaults",
        "criteria_release_id",
        "user_assumption_ref",
        "contract_id",
    ] {
        for nested in [true, false] {
            let mut body = request("none_declared", json!({"can_self_fund":false}), "rejected");
            if nested {
                body["explicit_assumptions"][forbidden] = json!(true);
            } else {
                body[forbidden] = json!(true);
            }
            assert_eq!(api.handle("POST", PATH, body).0, 400);
        }
    }
    for bad in [
        json!({"covered":true}),
        json!({"can_self_fund":"yes"}),
        json!({"can_self_fund":0}),
    ] {
        assert_eq!(
            api.handle("POST", PATH, request("none_declared", bad, "bad"))
                .0,
            400
        );
    }
    assert!(api.responses.is_empty());
}

#[test]
fn need_replay_preserves_meaning_and_detects_reused_keys() {
    let mut api = server();
    let body = request("none_declared", json!({"can_self_fund":false}), "same");
    let first = assess(&mut api, body.clone());
    assert_eq!(first, assess(&mut api, body.clone()));
    let mut new_key = body.clone();
    new_key["idempotency_key"] = json!("fresh");
    assert_eq!(first, assess(&mut api, new_key));
    let conflict = request("none_declared", json!({"can_self_fund":true}), "same");
    assert_eq!(api.handle("POST", PATH, conflict).0, 409);
    api.apply_hold(
        &serde_json::from_str(include_str!("../../../../../docs/gates/s1/mock/audit.json"))
            .unwrap(),
    )
    .unwrap();
    assert_eq!(assess(&mut api, body)["verdict"], "hold");
}

fn private_contract() -> Value {
    serde_json::from_str(include_str!(
        "../../../../../packages/schemas/codegen/tests/fixtures/NeedResult.fixture.json"
    ))
    .unwrap()
}

fn valid_private(doc: &Value) -> bool {
    serde_json::from_value::<NeedResult>(doc.clone())
        .is_ok_and(|result| json!(result) == *doc && check_need_result(&result).is_empty())
}

#[test]
fn need_reason_basis_by_kind_rejects_missing_or_foreign_refs() {
    let mut api = server();
    let body = request("confirmed", json!({"covered":false}), "basis");
    let input: NeedAssessmentRequest = serde_json::from_value(body.clone()).unwrap();
    let result = assess(&mut api, body);
    for (i, field, value) in [
        (0, "assertion_refs", json!(["a:01H8XGJWBWBAQ4Z4RN3XPQ3BDY"])),
        (0, "evidence", json!([])),
        (1, "request_assumption_key", json!("can_self_fund")),
        (2, "unknown_overlap", json!([])),
    ] {
        let mut broken = result.clone();
        broken["reasons"][i][field] = value;
        assert!(!valid_response(&broken, &input, &api.frozen, true));
    }
    let mut injected = result.clone();
    injected["criteria_release_id"] = json!("crel:20261020-1");
    injected["reasons"][0] = json!({"statement_kind":"criteria_eval","text_template_id":"invalid",
        "criterion_version_ref":"crit:notice@1","assertion_refs":[],"evidence":[]});
    assert!(!valid_response(&injected, &input, &api.frozen, true));

    // Private-contract shape checks have no authority to apply criteria,
    // create assumptions, or establish the existence of a private ledger.
    for (kind, field, value) in [
        (
            "fact",
            "assertion_refs",
            json!(["a:01ARZ3NDEKTSV4RRFFQ69G5FAV"]),
        ),
        (
            "criteria_eval",
            "criterion_version_ref",
            json!("crit:notice@1"),
        ),
        (
            "calc_result",
            "eval_ref",
            json!("eval:01ARZ3NDEKTSV4RRFFQ69G5FAV"),
        ),
        (
            "user_assumption",
            "user_assumption_ref",
            json!("assume:01ARZ3NDEKTSV4RRFFQ69G5FAV@1"),
        ),
        (
            "unknown",
            "unknown_overlap",
            json!([{"ref":GAP,"state":"input_missing"}]),
        ),
    ] {
        let mut private = private_contract();
        private["reasons"] = json!([{"statement_kind":kind,"text_template_id":"basis",
            "assertion_refs":[],"evidence":[]}]);
        private["reasons"][0][field] = value;
        if kind == "criteria_eval" {
            assert!(!valid_private(&private));
            private["criteria_release_id"] = json!("crel:20261020-1");
        }
        assert!(valid_private(&private), "{kind}");
        private["reasons"][0].as_object_mut().unwrap().remove(field);
        assert!(!valid_private(&private), "{kind}");
    }
}

#[test]
fn need_no_composite_score_or_empty_reasons_in_either_contract() {
    let mut api = server();
    let body = request("confirmed", json!({"covered":true}), "score-guard");
    let input = serde_json::from_value::<NeedAssessmentRequest>(body.clone()).unwrap();
    let public = assess(&mut api, body);
    let private = private_contract();
    assert!(valid_private(&private));
    for (key, value) in [
        ("score", json!(72)),
        ("rank", json!(1)),
        ("recommendation", json!("add")),
        ("reasons", json!([])),
    ] {
        let mut a = public.clone();
        let mut b = private.clone();
        a[key] = value.clone();
        b[key] = value;
        assert!(!valid_response(&a, &input, &api.frozen, true));
        assert!(!valid_private(&b));
    }
}

#[test]
fn need_independent_of_paid_fields() {
    let mut api = server();
    let clean = request("confirmed", json!({"covered":true}), "paid");
    let before = assess(&mut api, clean.clone());
    let rules: Value =
        serde_json::from_str(include_str!("../../../../../infra/ci/deps.json")).unwrap();
    let forbidden = rules["leak"]["i10"]["money_fields"].as_array().unwrap();
    assert!(!forbidden.is_empty());
    for (index, field) in forbidden.iter().enumerate() {
        let name = field.as_str().unwrap();
        for value in [0, 1, 99999] {
            let mut polluted = clean.clone();
            polluted[name] = json!(value);
            assert_eq!(api.handle("POST", PATH, polluted).0, 400);
            let mut nested = clean.clone();
            nested["explicit_assumptions"][name] = json!(value);
            assert_eq!(api.handle("POST", PATH, nested).0, 400);
            let mut retry = clean.clone();
            retry["idempotency_key"] = json!(format!("fresh-{index}-{value}"));
            assert_eq!(assess(&mut api, retry), before);
        }
    }
}
