//! Local public API over an immutable test release. Private services are disabled by default.
pub mod console;
pub mod ops;
pub mod personal;
pub mod public;
use onjeon_contracts::{
    checks::*,
    frozen::{Frozen, RULE_PATH},
    *,
};
use onjeon_rules_engine::Rule as Engine;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, sync::OnceLock};

const GAP: &str = "gap:01J0000000000000000000000A";
pub type Reply = (u16, Value);
pub const INVALID: &str = "ONJ-AP-V-001";
pub fn error(status: u16) -> Reply {
    static CATALOG: OnceLock<errors::Catalog> = OnceLock::new();
    let code = match status {
        400 => INVALID,
        403 => "ONJ-PS-A-030",
        404 => "ONJ-AP-N-002",
        // 0.2.0 has no idempotency code. Use its sole HTTP state_conflict entry.
        409 => "ONJ-PS-S-031",
        413 | 429 => "ONJ-AP-L-020",
        504 => "ONJ-AP-T-090",
        _ => errors::ENGINE_EVALUATION_FAILED,
    };
    let body = CATALOG
        .get_or_init(errors::catalog)
        .error_response(code, "local-request")
        .expect("registered HTTP error");
    (status, json!(body))
}

pub struct Api {
    frozen: Frozen,
    pub show_quote: bool,
    pub engine_calls: usize,
    held: bool,
    responses: BTreeMap<String, (Value, Reply)>,
    reports: public::error_reports::Inbox,
}

impl Api {
    pub fn test(frozen: Frozen) -> Result<Self, &'static str> {
        if frozen.environment != "test" {
            return Err("test server requires a test snapshot");
        }
        Ok(Self {
            frozen,
            show_quote: true,
            engine_calls: 0,
            held: false,
            responses: BTreeMap::new(),
            reports: public::error_reports::Inbox::default(),
        })
    }
    pub fn apply_hold(&mut self, audit: &Value) -> Result<(), &'static str> {
        let a = &audit["held_assertion"];
        let d = &audit["held_decision"];
        if audit["environment"] != "test"
            || d["environment"] != "test"
            || d["outcome"] != "hold"
            || a["review_status"] != "hold"
            || a["subject"] != self.frozen.evidence.coverage
            || a["review_decision_id"] != d["id"]
            || !d["id"].is_string()
            || self
                .frozen
                .decision_hashes
                .contains_key(d["id"].as_str().unwrap_or_default())
        {
            return Err("missing, conflicting or unrelated hold decision");
        }
        self.held = true;
        self.responses.clear();
        Ok(())
    }
    pub fn cache_key(&self, path: &str, basis: &str) -> String {
        format!(
            "{}|{basis}|{path}|quote={}",
            self.frozen.manifest.release_id, self.show_quote
        )
    }
    fn result_state(&self) -> Value {
        state(self.held, self.frozen.manifest.withdrawn_at.is_some())
    }
    fn verified(&self) -> bool {
        let f = &self.frozen;
        let e = &f.evidence;
        if f.manifest.content_sha256 != format!("{:x}", Sha256::digest(f.canonical_bytes()))
            || f.manifest.withdrawn_at.is_some()
            || !check_release_manifest(&f.manifest).is_empty()
            || !check_raw_asset(&e.raw).is_empty()
            || !check_source_observation(&e.observation).is_empty()
            || !check_clause_occurrence(&e.clause).is_empty()
        {
            return false;
        }
        let Ok(rule) = serde_json::from_str::<Rule>(&f.rule_file) else {
            return false;
        };
        let Ok((hash, _)) = Engine::file_hashes(f.rule_file.as_bytes()) else {
            return false;
        };
        rule.release_id.as_ref() == Some(&f.manifest.release_id)
            && rule.publication_state == PublicationState::Released
            && f.manifest.rule_files.get(RULE_PATH) == Some(&hash)
            && f.chain().verify_basis(&rule).is_ok()
            && f.manifest.engine_version == onjeon_rules_engine::ENGINE_VERSION
            && e.explain_matches(&f.template, &rule)
    }
    pub fn handle(&mut self, method: &str, path: &str, body: Value) -> Reply {
        if let Some(id) = path
            .strip_prefix("/v1/coverages/")
            .filter(|_| method == "GET")
        {
            return self.coverage(id);
        }
        if let Some(id) = path
            .strip_prefix("/v1/evidence/")
            .filter(|_| method == "GET")
        {
            return self.evidence(id);
        }
        match (method, path) {
            ("GET", "/v1/coverage-status" | "/v1/releases/current") => self.coverage_status(path),
            ("GET", "/v1/gaps") => {
                let items = if self.held || !self.verified() {
                    vec![
                        json!({"gap_id":GAP,"about":self.frozen.evidence.coverage,"task_state":"pending_review"}),
                    ]
                } else {
                    vec![]
                };
                (
                    200,
                    json!({"release_id":self.frozen.manifest.release_id,"items":items}),
                )
            }
            ("POST", "/v1/error-reports") => self.report(body),
            ("POST", "/v1/need-assessments") => self.need(body),
            ("POST", "/v1/comparisons") => self.comparisons(body),
            ("POST", "/v1/scenarios") => self.scenarios(body),
            ("GET", "/health") => (
                200,
                json!({"environment":"test","engine_calls":self.engine_calls}),
            ),
            (_, p) if p.starts_with("/personal/") => personal::disabled(),
            (_, p) if p.starts_with("/console/") => console::disabled(),
            _ => error(404),
        }
    }
}

fn state(held: bool, withdrawn: bool) -> Value {
    json!({
        "input_freshness": "fresh",
        "knowledge_freshness": if withdrawn { "withdrawn" } else { "fresh" },
        "usage_restriction": if held || withdrawn { "hold" } else { "none" },
        "reproducible": true
    })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Availability {
    Ready,
    InputMissing,
    DataMissing,
    Pending,
    Held,
    Excluded,
    Withdrawn,
    Partial,
}
impl Availability {
    pub fn display(self) -> DisplayStatus {
        use Availability::*;
        match self {
            Ready => DisplayStatus::Confirmed,
            InputMissing => DisplayStatus::InputMissing,
            DataMissing => DisplayStatus::DataMissing,
            Pending => DisplayStatus::UnderReview,
            Held | Withdrawn | Partial => DisplayStatus::Hold,
            Excluded => DisplayStatus::NotApplicable,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture() -> Frozen {
        serde_json::from_str(include_str!("../../../docs/gates/s1/mock/release.json")).unwrap()
    }
    #[test]
    fn errors_use_catalogued_http_envelopes() {
        let catalog = errors::catalog();
        for (status, class) in [
            (400, "validation"),
            (403, "auth"),
            (404, "not_found"),
            (409, "state_conflict"),
            (413, "limit"),
            (429, "limit"),
            (500, "internal"),
            (503, "internal"),
            (504, "timeout"),
        ] {
            let (actual, doc) = error(status);
            assert_eq!(actual, status);
            assert_eq!(doc["error_class"], class);
            let body: ErrorResponse = serde_json::from_value(doc.clone()).unwrap();
            assert!(check_error_response(&body).is_empty());
            assert!(!body.trace_id.is_empty());
            assert_eq!(
                doc,
                json!(catalog.error_response(&body.code, &body.trace_id).unwrap())
            );
        }
    }

    #[test]
    fn capability_status_mapping_and_cache() {
        use Availability::*;
        for (availability, expected) in [
            (Ready, "confirmed"),
            (InputMissing, "input_missing"),
            (DataMissing, "data_missing"),
            (Pending, "under_review"),
            (Held, "hold"),
            (Excluded, "not_applicable"),
            (Withdrawn, "hold"),
            (Partial, "hold"),
        ] {
            assert_eq!(json!(availability.display()), expected);
        }
        let api = Api::test(fixture()).unwrap();
        assert_ne!(api.cache_key("same", "a"), api.cache_key("same", "b"));
        assert!(api
            .cache_key("same", "a")
            .contains(&api.frozen.manifest.release_id));
        assert_eq!(error(400).1["code"], INVALID);
    }
    #[test]
    fn held_nonmember_cannot_supply_display_amount() {
        let mut f = fixture();
        let mut extra = f.evidence.assertions[0].clone();
        extra.id = "a:01ARZ3NDEKTSV4RRFFQ69G5FAW".into();
        extra.review_status = ReviewStatus::Hold;
        extra.value.as_mut().unwrap().normalized = Some(json!(1));
        f.template.amount_assertion = extra.id.clone();
        f.template.amount_krw = 1;
        f.evidence.assertions.push(extra);
        f.manifest.explain_template_hash = format!(
            "{:x}",
            Sha256::digest(serde_json::to_vec(&f.template).unwrap())
        );
        f.manifest.content_sha256 = format!("{:x}", Sha256::digest(f.canonical_bytes()));
        let id = f.evidence.coverage.clone();
        let reply = Api::test(f).unwrap().coverage(&id);
        assert_eq!(reply.1["display_status"], "data_missing");
        assert!(!reply.1.to_string().contains("krw"));
    }

    #[test]
    fn coverage_evidence_chain_contract() {
        let f = fixture();
        let id = &f.evidence.coverage;
        let clause = &f.evidence.clause;
        let mut api = Api::test(f.clone()).unwrap();
        assert_eq!(api.coverage(id).1["display_status"], "confirmed");
        assert!(api
            .evidence(&clause.id)
            .1
            .to_string()
            .contains(&clause.quote));
        api.show_quote = false;
        assert!(!api
            .evidence(&clause.id)
            .1
            .to_string()
            .contains(&clause.quote));
        for n in 0..4 {
            let mut changed = f.clone();
            match n {
                0 => changed.evidence.assertions[0].evidence.clear(),
                1 => changed.evidence.edition.id = "ted:01ARZ3NDEKTSV4RRFFQ69G5FAV".into(),
                2 => changed.evidence.clause.bbox.clear(),
                _ => changed.evidence.observation.raw_asset_id.clear(),
            }
            // Keep the outer hash valid so the join checks actually run.
            changed.manifest.content_sha256 =
                format!("{:x}", Sha256::digest(changed.canonical_bytes()));
            let api = Api::test(changed).unwrap();
            let reply = api.coverage(id);
            assert_eq!(reply.1["display_status"], "data_missing");
            assert!(!reply.1.to_string().contains("krw"));
            assert_eq!(api.evidence(&clause.id).0, 404);
        }
    }
    #[test]
    fn holds_and_withdrawals_restrict_public_result_state() {
        let audit =
            serde_json::from_str(include_str!("../../../docs/gates/s1/mock/audit.json")).unwrap();
        for withdrawn in [false, true] {
            let mut f = fixture();
            let id = f.evidence.coverage.clone();
            let request = json!({"cov_id":id,"facts":{"accident":true,"excluded":false},"idempotency_key":"before-hold"});
            if withdrawn {
                f.manifest.withdrawn_at = Some("2026-11-01T00:00:00Z".into());
            }
            let mut api = Api::test(f).unwrap();
            if !withdrawn {
                let ready = api.scenarios(request.clone()).1;
                assert_eq!(ready["result_state"]["usage_restriction"], "none");
                api.apply_hold(&audit).unwrap();
            }
            for (status, result) in [
                api.coverage(&id),
                api.scenarios(request),
                api.comparisons(json!({"concept_id":"fixed-accident","scenario":{"facts":{}}})),
                api.need(
                    json!({"concerns":["accident"],"holdings_status":"confirmed",
                    "explicit_assumptions":{"covered":true},"idempotency_key":"need"}),
                ),
            ] {
                assert_eq!(status, 200);
                let state = &result["result_state"];
                assert_eq!(
                    state["knowledge_freshness"],
                    if withdrawn { "withdrawn" } else { "fresh" }
                );
                assert_eq!(state["usage_restriction"], "hold");
                assert_eq!(state["reproducible"], true);
                assert!(!result.to_string().contains("krw"));
            }
        }
    }

    #[test]
    fn scenarios_idempotency_and_held() {
        let mut api = Api::test(fixture()).unwrap();
        let mut body = json!({"cov_id":api.frozen.evidence.coverage,"facts":{"accident":true,"excluded":false},"idempotency_key":"a"});
        let one = api.scenarios(body.clone());
        assert_eq!(one.1["explain"]["amounts"][0]["krw"], 5000000);
        assert_eq!(one, api.scenarios(body.clone()));
        assert_eq!(api.engine_calls, 1);
        body["facts"] = json!({});
        let (status, conflict) = api.scenarios(body.clone());
        assert_eq!(status, 409);
        assert_eq!(conflict["error_class"], "state_conflict");
        assert_ne!(conflict["message_key"], "err.unknown_enum_value");
        let mut api = Api::test(fixture()).unwrap();
        api.held = true;
        assert_eq!(api.scenarios(body).1["display_status"], "hold");
        assert_eq!(api.engine_calls, 0);
    }
}
