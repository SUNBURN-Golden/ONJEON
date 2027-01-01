//! Real private-process tests. No personal crate is linked into the API binary.
use onjeon_api::{personal::PrivateApi, Api};
use onjeon_contracts::frozen::Frozen;
use serde_json::{json, Value};
use std::{
    path::{Path, PathBuf},
    process::Command,
    sync::OnceLock,
};

fn frozen() -> Frozen {
    serde_json::from_str(include_str!("../../../../docs/gates/s1/mock/release.json")).unwrap()
}
fn private_binary() -> &'static Path {
    static BIN: OnceLock<PathBuf> = OnceLock::new();
    BIN.get_or_init(|| {
        let built = Command::new("cargo")
            .args([
                "build",
                "--quiet",
                "--locked",
                "--offline",
                "-p",
                "onjeon-personal",
                "--bin",
                "onjeon-personal",
            ])
            .status()
            .unwrap();
        assert!(built.success());
        std::env::current_exe()
            .unwrap()
            .parent()
            .unwrap()
            .parent()
            .unwrap()
            .join("onjeon-personal")
    })
}
fn call(api: &mut PrivateApi, method: &str, path: &str, body: Value) -> Value {
    let response = api.handle(method, path, body, None);
    assert_eq!(response.cache_control, "private, no-store");
    assert_eq!(response.status, 200, "{method} {path}");
    response.body
}
fn setup() -> (PrivateApi, String, String) {
    let mut api = PrivateApi::synthetic(frozen(), private_binary()).unwrap();
    let mut doc = String::new();
    for purpose in ["service_required", "document_processing"] {
        let grant = call(
            &mut api,
            "POST",
            "/v1/consents",
            json!({"purpose":purpose,"version":"v1"}),
        );
        doc = grant["consent_id"].as_str().unwrap().to_owned();
    }
    let profile = call(
        &mut api,
        "POST",
        "/v1/profiles",
        json!({"relation_label":"self"}),
    );
    (api, profile["profile_id"].as_str().unwrap().into(), doc)
}
fn policy(api: &mut PrivateApi, profile: &str, code: &str) -> String {
    // Reuse the isolated CLI test's synthetic PDF generator. The fixture is never stored.
    let output=Command::new("python3").args(["-I","-c","import runpy; print(runpy.run_path('../personal/tests/isolated_cli.py')['document']())"]).output().unwrap();
    assert!(output.status.success());
    let file = String::from_utf8(output.stdout).unwrap();
    let receipt = api.handle(
        "POST",
        "/v1/policy-imports",
        json!({"profile_id":profile,"idempotency_key":code}),
        Some(&file),
    );
    assert_eq!(receipt.status, 200);
    let path = format!(
        "/v1/policy-imports/{}",
        receipt.body["upload_id"].as_str().unwrap()
    );
    let detail = call(api, "GET", &path, Value::Null);
    let fields:Vec<_>=detail["extracted"].as_array().unwrap().iter().map(|item|{
        let value=if item["field"]=="code"{json!(code)}else{item["read_value"].clone()};
        json!({"field":item["field"],"confirmed_value":value,"edited":value!=item["read_value"]})
    }).collect();
    let result = call(
        api,
        "POST",
        &format!("{path}/confirm"),
        json!({"fields":fields}),
    );
    result["contract_id"].as_str().unwrap().to_owned()
}

#[test]
fn blocked_scenario_holds_private_dependencies() {
    use sha2::Digest;
    let mut snapshot = frozen();
    snapshot.capabilities.insert("scenario".into(), false);
    snapshot.manifest.content_sha256 =
        format!("{:x}", sha2::Sha256::digest(snapshot.canonical_bytes()));
    let cov = snapshot.evidence.coverage.clone();
    let mut api = PrivateApi::synthetic(snapshot, private_binary()).unwrap();
    call(
        &mut api,
        "POST",
        "/v1/consents",
        json!({"purpose":"service_required","version":"v1"}),
    );
    let result = call(
        &mut api,
        "POST",
        "/v1/evaluations",
        json!({"cov_ids":[cov],
        "scenario":{"facts":{"accident":true,"excluded":false}},"idempotency_key":"disabled"}),
    );
    let item = &result["results"][0]["result"];
    assert_eq!(item["blocked_by"][0]["reason"], "no_rule");
    for dep in [&item["dependency"], &result["dependency"]] {
        assert_eq!(dep["dependency_state"], "held");
        assert_eq!(dep["unknown_overlap"][0]["state"], "hold");
    }
}

#[test]
fn assumptions_supersede_only_the_active_version() {
    let (mut api, _, _) = setup();
    let path = "/v1/me/assumptions";
    let first = call(
        &mut api,
        "POST",
        path,
        json!({"name":"accident","value":true}),
    );
    let id = first["assumption_ref"]
        .as_str()
        .unwrap()
        .strip_suffix("@1")
        .unwrap();
    assert!(id.starts_with("assume:") && id.len() == 33);
    let update = json!({"name":"accident","value":false,"supersedes":format!("{id}@1")});
    assert_eq!(
        call(&mut api, "POST", path, update.clone())["assumption_ref"],
        format!("{id}@2")
    );
    assert_eq!(api.handle("POST", path, update, None).status, 409);
}

#[test]
fn personal_evaluations_keep_independent_contracts_and_withdraw_old_results() {
    let (mut api, profile, _) = setup();
    let first = policy(&mut api, &profile, "alpha");
    let second = policy(&mut api, &profile, "other");
    let request = json!({"contract_ids":[first,second],"scenario":{"facts":{"accident":true,"excluded":false}},"idempotency_key":"evaluate"});
    let response = call(&mut api, "POST", "/v1/evaluations", request.clone());
    assert_eq!(
        response,
        call(&mut api, "POST", "/v1/evaluations", request.clone())
    );
    assert_eq!(response["dependency"]["dependency_state"], "partial");
    assert_eq!(
        response["dependency"]["excluded_contracts"],
        json!([second])
    );
    assert_eq!(
        response["results"][0]["result"]["evaluation"]["payout"]["kind"],
        "payable"
    );
    assert_eq!(
        response["results"][1]["result"]["dependency"]["dependency_state"],
        "held"
    );
    assert!(response["results"][1]["result"]["evaluation"].is_null());
    let mut changed = request;
    changed["scenario"]["facts"]["excluded"] = json!(true);
    let conflict = api.handle("POST", "/v1/evaluations", changed, None);
    assert_eq!(conflict.status, 409);
    assert_eq!(conflict.cache_control, "private, no-store");
    assert_eq!(conflict.body["error_class"], "state_conflict");
    let body: onjeon_contracts::ErrorResponse = serde_json::from_value(conflict.body).unwrap();
    assert_eq!(
        body,
        onjeon_contracts::errors::catalog()
            .error_response(&body.code, &body.trace_id)
            .unwrap()
    );
    let path = format!(
        "/v1/evaluations/{}",
        response["evaluation_id"].as_str().unwrap()
    );
    api.withdraw_release();
    let old = call(&mut api, "GET", &path, Value::Null);
    assert_eq!(old["result_state"]["knowledge_freshness"], "withdrawn");
    assert_eq!(old["result_state"]["usage_restriction"], "hold");
    assert!(!old.to_string().contains("krw"));
}

#[test]
fn personal_events_never_infer_a_code_or_accept_attachments() {
    let (mut api, profile, _) = setup();
    let contract = policy(&mut api, &profile, "alpha");
    let event = json!({"contract_ids":[contract],"scenario":{"facts":{}},"idempotency_key":"event",
        "confirmed_facts":{"diagnosis_site":"손목","heard_diagnosis":"손목 골절","reported_on":"2024-08-19"}});
    let reply = call(&mut api, "POST", "/v1/evaluations", event.clone());
    let result = &reply["results"][0]["result"];
    assert_eq!(result["evaluation"]["payout"]["kind"], "undetermined");
    assert_eq!(result["dependency"]["dependency_state"], "held");
    assert_eq!(result["explain"]["amounts"], json!([]));
    let unresolved = reply["unresolved"].as_array().unwrap();
    for label in ["질병 코드", "면책", "제외", "감액", "한도"] {
        assert!(
            unresolved
                .iter()
                .any(|e| e["what"].as_str().unwrap().contains(label)
                    && e["confirm_party"].is_string())
        );
    }
    for extra in [
        "disease_code",
        "diagnosis_document",
        "photo",
        "claim_channel",
    ] {
        let mut bad = event.clone();
        bad["idempotency_key"] = json!(extra);
        bad["confirmed_facts"][extra] = json!("untrusted");
        assert_eq!(api.handle("POST", "/v1/evaluations", bad, None).status, 400);
    }
    assert_eq!(
        api.handle("POST", "/v1/evaluations", event, Some("untrusted"))
            .status,
        400
    );
}

#[test]
fn personal_plans_pin_basis_assumptions_and_report_lost_coverage() {
    let (mut api, _, _) = setup();
    let plan = |key: &str, action: &str, basis: &str| {
        json!({"edits":[{"target":frozen().evidence.coverage,"action":action}],
        "comparison_basis_id":basis,"idempotency_key":key,"budget_krw":50000})
    };
    assert_eq!(
        api.handle("POST", "/v1/plans", plan("bad", "keep", "other"), None)
            .status,
        400
    );
    let one = call(
        &mut api,
        "POST",
        "/v1/plans",
        plan("a", "keep", "test-fixed"),
    );
    let two = call(
        &mut api,
        "POST",
        "/v1/plans",
        plan("b", "remove", "test-fixed"),
    );
    assert_eq!(one["unpriced_count"], 1);
    let path = format!("/v1/plans/{}/diff", two["plan_id"].as_str().unwrap());
    let diff = call(
        &mut api,
        "POST",
        &path,
        json!({"against_plan_id":one["plan_id"]}),
    );
    assert_eq!(diff["diff"]["groups"][0]["group"], "reduced");
    assert_eq!(
        diff["diff"]["groups"][0]["items"][0]["diff_type"],
        "lose_coverage"
    );
    call(
        &mut api,
        "POST",
        "/v1/me/assumptions",
        json!({"name":"accident","value":true}),
    );
    let changed = call(
        &mut api,
        "POST",
        "/v1/plans",
        plan("c", "keep", "test-fixed"),
    );
    assert_ne!(one["input_hash"], changed["input_hash"]);
    assert_eq!(
        api.handle(
            "POST",
            &path,
            json!({"against_plan_id":changed["plan_id"]}),
            None
        )
        .status,
        409
    );
    assert_eq!(
        call(
            &mut api,
            "POST",
            "/v1/plans",
            plan("a", "keep", "test-fixed")
        ),
        one
    );
}

#[test]
fn personal_leak_no_shared_cache_cross_session_or_replay_after_consent_withdrawal() {
    let (mut api, p, consent) = setup();
    let key = policy(&mut api, &p, "alpha");
    let req = json!({"contract_ids":[key],"scenario":{"facts":{"accident":true,"excluded":false}},"idempotency_key":"k"});
    let resp = call(&mut api, "POST", "/v1/evaluations", req.clone());
    let path = format!(
        "/v1/evaluations/{}",
        resp["evaluation_id"].as_str().unwrap()
    );
    let (mut other, _, _) = setup();
    let forbidden = other.handle("GET", &path, Value::Null, None);
    assert_eq!(forbidden.status, 403);
    assert_eq!(forbidden.cache_control, "private, no-store");
    let absent = other.handle("GET", "/v1/evaluations/absent", Value::Null, None);
    assert_eq!(forbidden.body, absent.body);
    assert_eq!(
        other
            .handle("POST", "/v1/evaluations", req.clone(), None)
            .status,
        403
    );
    let mut public = Api::test(frozen()).unwrap();
    assert_eq!(public.handle("GET", &path, Value::Null).0, 404);
    assert_eq!(public.engine_calls, 0);
    let before = call(&mut api, "GET", "/v1/me/export", Value::Null);
    assert_eq!(before["results"].as_array().unwrap().len(), 1);
    call(
        &mut api,
        "DELETE",
        &format!("/v1/consents/{consent}"),
        Value::Null,
    );
    assert_eq!(api.handle("GET", &path, Value::Null, None).status, 403);
    assert_eq!(
        api.handle("POST", "/v1/evaluations", req.clone(), None)
            .status,
        403
    );
    let revoked = call(&mut api, "GET", "/v1/me/export", Value::Null);
    assert_eq!(revoked["results"], json!([]));
    call(&mut api, "DELETE", "/v1/me/data", Value::Null);
    let deleted = api.handle("POST", "/v1/evaluations", req, None);
    assert_eq!(deleted.status, 409);
    assert_eq!(deleted.body["code"], "ONJ-PS-S-031");
}

#[test]
fn personal_error_reports_hold_requires_matching_review_and_masks_prior_amounts() {
    let (mut api, _, _) = setup();
    let fixture = frozen();
    let evidence = fixture.evidence.clause.id.clone();
    let request = json!({"cov_ids":[fixture.evidence.coverage],"scenario":{"facts":{"accident":true,"excluded":false}},"idempotency_key":"affected"});
    let old = call(&mut api, "POST", "/v1/evaluations", request);
    let path = format!("/v1/evaluations/{}", old["evaluation_id"].as_str().unwrap());
    let mut public = Api::test(fixture).unwrap();
    assert_eq!(
        public
            .handle(
                "POST",
                "/v1/error-reports",
                json!({"evidence_ref":evidence,"category":"amount","free_text":"synthetic"})
            )
            .0,
        200
    );
    let reference = public.next_report_evidence().unwrap();
    assert!(api.apply_hold(&reference, &json!({})).is_err());
    assert_eq!(old, call(&mut api, "GET", &path, Value::Null));
    let audit: Value =
        serde_json::from_str(include_str!("../../../../docs/gates/s1/mock/audit.json")).unwrap();
    assert!(api.apply_hold("unrelated", &audit).is_err());
    api.apply_hold(&reference, &audit).unwrap();
    let held = call(&mut api, "GET", &path, Value::Null);
    assert_eq!(held["result_state"]["usage_restriction"], "hold");
    assert!(!held.to_string().contains("krw"));
}
