use super::{events, Api, Outcome, PrivateApi};
use onjeon_api_types::{EvaluationRequest, EvaluationResponse, ExportResponse};
use onjeon_contracts::checks::check_scenario_result;
use onjeon_twin_runtime::contract_twin::{contract_twin, PinnedCoverage};
use serde_json::{json, Value};
use std::collections::BTreeSet;

impl PrivateApi {
    fn check_access(&mut self, contract: &str) -> Outcome {
        let upload = self.imports.get(contract).ok_or(403u16)?;
        self.worker.call(
            "GET",
            &format!("/v1/policy-imports/{upload}"),
            Value::Null,
            None,
        )
    }
    fn confirmed(&mut self, export: &ExportResponse, id: &str) -> Result<bool, u16> {
        let detail = self.check_access(id)?;
        if detail["contract_version_match"] != "matched" {
            return Ok(false);
        }
        let snapshot = export.contracts.iter().find(|s| s.id == id).ok_or(403u16)?;
        let evidence = &self.frozen.evidence;
        let Some(edition) = snapshot.applied_editions.first() else {
            return Ok(false);
        };
        let Some(scope) = evidence
            .assertions
            .iter()
            .find(|a| a.id == self.frozen.template.amount_assertion)
            .and_then(|a| a.scope.sales_config.clone())
        else {
            return Ok(false);
        };
        if edition.basis_evidence != evidence.clause.id
            || edition.ted_id != evidence.edition.id
            || snapshot.upload_id.as_ref() != self.imports.get(id)
            || !snapshot.special_conditions.is_empty()
            || !snapshot.usage_counters.is_empty()
        {
            return Ok(false);
        }
        let link = PinnedCoverage {
            release_id: self.release().into(),
            sc_id: scope,
            cov_id: evidence.coverage.clone(),
            edition: edition.clone(),
        };
        Ok(contract_twin(snapshot, self.release(), &[link]).is_some())
    }

    pub(super) fn evaluate(&mut self, id: &str, body: Value) -> Outcome {
        let request: EvaluationRequest =
            serde_json::from_value(body.clone()).map_err(|_| 400u16)?;
        if body != json!(request)
            || request
                .scenario
                .assumptions
                .as_ref()
                .is_some_and(|a| !a.is_empty())
        {
            return Err(400);
        }
        let cov = self.frozen.evidence.coverage.clone();
        let targets: Vec<Option<String>> = match (&request.contract_ids, &request.cov_ids) {
            (Some(ids), None)
                if !ids.is_empty()
                    && ids.len() <= 16
                    && ids.iter().collect::<BTreeSet<_>>().len() == ids.len() =>
            {
                ids.iter().cloned().map(Some).collect()
            }
            (None, Some(ids)) if ids == std::slice::from_ref(&cov) => vec![None],
            _ => return Err(400),
        };
        let event = request.confirmed_facts.is_some();
        let facts = json!(request.scenario.facts);
        if request.scenario.facts.iter().any(|(k, v)| {
            !matches!(k.as_str(), "accident" | "excluded") || !(v.is_boolean() || v.is_null())
        }) {
            return Err(400);
        }
        let mut unresolved = if event {
            if request.contract_ids.is_none() || !request.scenario.facts.is_empty() {
                return Err(400);
            }
            events::unresolved(&json!(request.confirmed_facts)).ok_or(400u16)?
        } else {
            [("accident", "사고 발생 여부"), ("excluded", "제외 사유")]
                .into_iter()
                .filter(|(k, _)| facts[*k].is_null())
                .map(|(_, what)| json!({"what":what,"confirm_party":"user"}))
                .collect()
        };
        let export: ExportResponse =
            serde_json::from_value(self.authorized()?).map_err(|_| 503u16)?;
        let mut excluded = vec![];
        let mut unknown = vec![];
        let mut results = vec![];
        for contract in targets {
            let matched = if let Some(key) = &contract {
                self.confirmed(&export, key)?
            } else {
                true
            };
            let mut item = json!({});
            if let Some(key) = &contract {
                item["contract_id"] = json!(key);
            }
            let mut scenario = if matched {
                // Each evaluation uses a fresh isolated interpreter. No private
                // facts or idempotency keys are written into the public Api.
                let mut engine = Api::test(self.frozen.clone()).map_err(|_| 503u16)?;
                let (status, result) = engine.scenarios(
                    json!({"cov_id":cov,"facts":facts,"idempotency_key":"private-evaluation"}),
                );
                if status != 200 {
                    return Err(status);
                }
                result
            } else {
                unresolved
                    .push(json!({"what":"가입 당시 적용된 약관 판","confirm_party":"insurer"}));
                json!({"release_id":self.release(),"cov_id":cov,"judgements":[],"remaining_gaps":[],
                    "display_status":"hold","result_state":self.result_state(true),
                    "blocked_by":[{"reason":"edition_identity_unconfirmed","held_conclusions":["accident"]}]})
            };
            let missing = scenario["display_status"] == "input_missing";
            let hold = !matched
                || missing
                || scenario["evaluation"].is_null()
                || scenario["blocked_by"]
                    .as_array()
                    .is_none_or(|v| !v.is_empty())
                || scenario["remaining_gaps"]
                    .as_array()
                    .is_none_or(|v| !v.is_empty())
                || scenario["result_state"]["usage_restriction"] != "none";
            let mut overlap = vec![];
            if hold {
                if let Some(key) = &contract {
                    excluded.push(key.clone());
                }
                let reference = if event && missing {
                    "disease_code"
                } else {
                    contract.as_deref().unwrap_or(&cov)
                };
                overlap.push(
                    json!({"ref":reference,"state":if !matched {"ambiguous"} else if missing {"input_missing"} else {"hold"}}),
                );
                unknown.extend(overlap.iter().cloned());
                scenario["result_state"] = self.result_state(true);
            }
            scenario["dependency"] =
                json!({"dependency_state":if hold {"held"}else{"kept"},"unknown_overlap":overlap});
            item["result"] = scenario;
            results.push(item);
        }
        let overall = if unknown.is_empty() {
            "kept"
        } else if unknown.len() == results.len() {
            "held"
        } else {
            "partial"
        };
        let doc = json!({"release_id":self.release(),"evaluation_id":id,"results":results,
            "unresolved":unresolved,"dependency":{"dependency_state":overall,"excluded_contracts":excluded,"unknown_overlap":unknown},
            "result_state":self.result_state(overall!="kept")});
        let checked: EvaluationResponse =
            serde_json::from_value(doc.clone()).map_err(|_| 503u16)?;
        if checked
            .results
            .iter()
            .any(|r| !check_scenario_result(&r.result).is_empty())
        {
            return Err(503);
        }
        self.evaluations.insert(id.to_owned(), doc.clone());
        Ok(doc)
    }
    pub(super) fn evaluation(&mut self, id: &str) -> Outcome {
        let mut doc = self.evaluations.get(id).cloned().ok_or(403u16)?;
        let hold = self.withdrawn || !self.held.is_empty();
        let mut excluded = vec![];
        for item in doc["results"].as_array_mut().ok_or(503u16)? {
            if let Some(key) = item["contract_id"].as_str() {
                self.check_access(key)?;
                excluded.push(key.to_owned());
            }
            if hold {
                let result = &mut item["result"];
                result
                    .as_object_mut()
                    .ok_or(503u16)?
                    .retain(|k, _| !matches!(k.as_str(), "evaluation" | "explain"));
                result["display_status"] = json!("hold");
                result["result_state"] = self.result_state(true);
                result["dependency"] = json!({"dependency_state":"held","unknown_overlap":[{"ref":self.frozen.evidence.clause.id,"state":"hold"}]});
                result["blocked_by"] =
                    json!([{"reason":"link_unapproved","held_conclusions":["accident"]}]);
            }
        }
        if hold {
            doc["dependency"] = json!({"dependency_state":"held","excluded_contracts":excluded,
                "unknown_overlap":[{"ref":self.frozen.evidence.clause.id,"state":"hold"}]});
            doc["result_state"] = self.result_state(true);
        }
        Ok(doc)
    }
}
