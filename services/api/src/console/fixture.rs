//! T-WB-02. Serve only the verified S1 test snapshot in an isolated process.
//! No request can provide an identity, a pathname, or a user document.
use crate::{error, Api, Reply};
use onjeon_api_types::{self as wire, CacheClass, Surface};
use serde_json::{json, Value};

const RELEASE: &str = include_str!("../../../../docs/gates/s1/mock/release.json");
const AUDIT: &str = include_str!("../../../../docs/gates/s1/mock/audit.json");

struct Fixture {
    replies: Value,
}

impl Fixture {
    fn new() -> Self {
        let mut api = Api::test(serde_json::from_str(RELEASE).unwrap()).unwrap();
        assert!(api.verified());
        let audit: Value = serde_json::from_str(AUDIT).unwrap();
        api.apply_hold(&audit).expect("S1 hold must be independent");
        let f = &api.frozen;
        let e = &f.evidence;
        let id = &f.manifest.release_id;
        let c = &e.clause;
        let [x0, y0, x1, y1] = c.bbox[..] else {
            panic!("invalid region")
        };
        let records = audit["review_records"].as_array().unwrap();
        let mut calls = 0;
        let mut items = vec![];
        let mut assertions = serde_json::to_value(&e.assertions)
            .unwrap()
            .as_array()
            .unwrap()
            .clone();
        assertions.push(audit["held_assertion"].clone());
        let mut decisions = audit["decisions"].as_array().unwrap().clone();
        decisions.push(audit["held_decision"].clone());
        assert_eq!(records.len(), assertions.len());
        assert_eq!(decisions.len(), assertions.len());
        for ((a, d), r) in assertions.iter().zip(&decisions).zip(records) {
            assert_eq!(a["review_decision_id"], d["id"]);
            assert_eq!(a["review_status"], d["outcome"]);
            let basis = &a["evidence"][0]["ref"];
            assert!(basis == &c.id || basis == &e.segment.id);
            assert_eq!(d["environment"], "test");
            assert_eq!(d["code_checks_passed"], r["code_checks_passed"]);
            assert_eq!(d["redteam_counterexamples"], r["counterexamples"]);
            if d["outcome"] == "accepted" {
                assert_eq!(
                    f.decision_hashes[d["id"].as_str().unwrap()],
                    d["audit_log_sha256"]
                );
            }
            let agents = r["calls"].as_array().unwrap();
            assert!(agents
                .iter()
                .all(|call| call["cost_micro_units"] == 0 && call["status"] == "ok"));
            calls += agents.len();
            let agreed = r["proposal_sha256"] == r["approval_sha256"];
            let counterexample = r["counterexamples"] != 0;
            let mut review = json!({
                "assertion_id":a["id"], "review_status":d["outcome"], "criticality":a["criticality"],
                "verdicts":[
                    {"agent_role":"approval", "verdict":if agreed {"accepted"} else {"hold"}, "evidence_refs":[basis]},
                    {"agent_role":"red_team", "verdict":if counterexample {"hold"} else {"accepted"}, "evidence_refs":[basis]}
                ],
                "code_checks_passed":r["code_checks_passed"],
                "red_team_found_counterexample":counterexample,
                "source_region":{"page":c.page, "x0":x0, "y0":y0, "x1":x1, "y1":y1}
            });
            if basis != &c.id {
                review.as_object_mut().unwrap().remove("source_region");
            }
            if let Some(reason) = a.get("hold_reason") {
                review["hold_reason"] = reason.clone();
            }
            items.push(review);
        }
        // No untyped response fields survive this projection.
        let mut replies = json!({});
        macro_rules! response {
            ($op:literal, $name:ident, $row:tt) => {{
                let mut body = json!($row);
                body["release_id"] = json!(id);
                let typed: wire::$name = serde_json::from_value(body).unwrap();
                assert_eq!(wire::operation($op).unwrap().response, stringify!($name));
                replies[$op] = json!(typed);
            }};
        }
        let release = json!({"release_id":id, "publication_state":"released",
                            "created_at":f.manifest.created_at,"withdrawn":false});
        let count = f.manifest.members.raw_assets.len();
        response!("get_console_denominator", DenominatorResponse, {
            "denominator_version":"s1-members-only",
            "layers":[{"layer":"source_document","acquired_count":count,"denominator_count":count}]
        });
        response!("list_console_sources", SourceListResponse, {
            "items":[{"source_id":e.observation.source_id, "host_access":"not_checked",
                      "last_observed_at":e.observation.observed_at}]
        });
        response!("list_console_changes", ChangeListResponse, {"items":[]});
        response!("list_console_review_queue", ReviewQueueResponse, {"items":items});
        response!("list_console_impact", ImpactResponse, {"items":[]});
        response!("list_console_releases", ReleaseListResponse, {"items":[release]});
        response!("get_console_release", ReleaseDetailResponse, {"release":release,"manifest":f.manifest});
        response!("list_console_quality", QualityResponse, {
            "items":[{"metric":"accepted","numerator":e.assertions.len(),"denominator":assertions.len()}]
        });
        response!("list_console_audit_log", AuditLogResponse, {"items":[]});
        response!("list_console_gaps", GapListConsoleResponse, {"items":[]});
        response!("list_console_acquisition_tasks", AcquisitionTaskListResponse, {"items":[]});
        response!("list_console_deletion_jobs", DeletionJobListResponse, {"items":[]});
        response!("get_console_cost", CostResponse, {
            "lines":[{"category":"mock_review","calls":calls,"amount_krw":0}]
        });
        response!("get_console_policy", PolicyState, {
            "thresholds":[{"name":"fixture_failures","value":3}], "circuit_breaker_open":false
        });
        Self { replies }
    }

    fn handle(&mut self, operation: &str, role: &str, second_factor: bool, input: Value) -> Reply {
        let Some(op) = wire::operation(operation).filter(|o| {
            o.surface == Surface::Console && o.cache == CacheClass::PrivateNoStore && !o.skeleton
        }) else {
            return error(404);
        };
        if !second_factor || !op.roles.contains(&role) {
            return error(403);
        }
        if op.method == "GET" && input.is_null() && self.replies.get(operation).is_some() {
            return (200, self.replies[operation].clone());
        }
        if op.id != "update_console_policy" || op.method != "PUT" || role != "policy_owner" {
            return error(404);
        }
        let Ok(update) = serde_json::from_value::<wire::PolicyUpdateRequest>(input.clone()) else {
            return error(400);
        };
        if input != json!(update)
            || update.reason != "fixture_drill"
            || (update.thresholds.is_none() && update.circuit_breaker_open.is_none())
        {
            return error(400);
        }
        let state = &mut self.replies["get_console_policy"];
        if let Some(rows) = update.thresholds {
            if rows.len() != 1
                || rows[0].name != "fixture_failures"
                || !(1..=10).contains(&rows[0].value)
            {
                return error(400);
            }
            state["thresholds"] = json!(rows);
        }
        if let Some(open) = update.circuit_breaker_open {
            state["circuit_breaker_open"] = json!(open);
        }
        let body = state.clone();
        let recorded = &mut self.replies["list_console_audit_log"]["items"];
        let entries = recorded.as_array_mut().unwrap();
        entries.push(
            json!({"entry_id":format!("drill-{}",entries.len()+1), "actor_role":role,
            "at":"2026-10-01T09:00:00Z", "action":"fixture_policy_update"}),
        );
        (200, body)
    }
}

#[test]
fn console_role_matrix_and_listener_boundary() {
    let mut f = Fixture::new();
    let mut api = Api::test(serde_json::from_str(RELEASE).unwrap()).unwrap();
    for op in wire::operations_of(Surface::Console) {
        assert_eq!(api.handle(op.method, op.path, Value::Null).0, 404);
        assert_eq!(f.handle(op.id, "policy_owner", false, Value::Null).0, 403);
        assert_eq!(f.handle(op.id, "untrusted", true, Value::Null).0, 403);
        if op.method == "GET" {
            for role in ["reader", "operator", "policy_owner"] {
                assert_eq!(f.handle(op.id, role, true, Value::Null).0, 200);
            }
        }
    }
    assert_eq!(
        f.handle("send_inquiry", "policy_owner", true, Value::Null)
            .0,
        404
    );
}

#[test]
fn console_updates_are_checked_before_mutation_and_isolated() {
    let mut f = Fixture::new();
    let op = "update_console_policy";
    let change = json!({"reason":"fixture_drill","circuit_breaker_open":true});
    let before = f.replies.clone();
    for role in ["reader", "operator"] {
        assert_eq!(f.handle(op, role, true, change.clone()).0, 403);
    }
    for invalid in [
        json!({"reason":"private value","circuit_breaker_open":true}),
        json!({"reason":"fixture_drill","extra":"private value","circuit_breaker_open":true}),
        json!({"reason":"fixture_drill","thresholds":[{"name":"fixture_failures","value":-1}]}),
    ] {
        assert_eq!(f.handle(op, "policy_owner", true, invalid).0, 400);
    }
    assert_eq!(f.replies, before);
    let (code, state) = f.handle(op, "policy_owner", true, change);
    assert_eq!(code, 200);
    assert_eq!(state["circuit_breaker_open"], true);
    assert_eq!(
        f.replies["list_console_audit_log"]["items"][0]["actor_role"],
        "policy_owner"
    );
    assert_eq!(Fixture::new().replies, before);
}

#[test]
fn console_fixture_contract() {
    let f = Fixture::new();
    let bytes = serde_json::to_vec_pretty(&f.replies).unwrap();
    let text = std::str::from_utf8(&bytes).unwrap();
    for field in [
        "quote",
        "url",
        "source_url",
        "raw",
        "free_text",
        "draft_inquiry_text",
        "rule_file",
    ] {
        assert!(!text.contains(&format!("\"{field}\":")), "{field}");
    }
    let queue = &f.replies["list_console_review_queue"]["items"];
    assert_eq!(queue[2]["review_status"], "hold");
    assert_eq!(queue[0]["source_region"]["page"], 12);
    if std::env::var("ONJEON_EXPORT_CONSOLE_FIXTURE").as_deref() == Ok("1") {
        let out = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target");
        std::fs::create_dir_all(&out).unwrap();
        std::fs::write(out.join("console-fixture.json"), bytes).unwrap();
    }
}
