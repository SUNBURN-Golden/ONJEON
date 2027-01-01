use crate::*;
use onjeon_api_types::ScenarioRequest;
use onjeon_twin_runtime::input_stage::load_rule_artifact;

fn explain_render(e: &EvaluationResult) -> Value {
    let (text, amounts) = match e.payout.kind {
        Payout::Payable => (
            "지급 조건에 해당합니다.",
            e.payout
                .amount
                .as_ref()
                .and_then(|a| a.krw)
                .map(|amount| super::amount(amount, "scenario:01ARZ3NDEKTSV4RRFFQ69G5FAV"))
                .into_iter()
                .collect::<Vec<_>>(),
        ),
        Payout::NotPayable => ("지급 조건에 해당하지 않습니다.", vec![]),
        Payout::Undetermined => ("사고 발생 여부와 제외 사유를 확인해 주세요.", vec![]),
    };
    json!({"template_id":"fixed-accident","text":text,"amounts":amounts})
}

impl Api {
    pub(crate) fn scenarios(&mut self, body: Value) -> Reply {
        if !body.as_object().is_some_and(|o| {
            o.keys().all(|k| {
                matches!(
                    k.as_str(),
                    "cov_id" | "facts" | "assumptions" | "idempotency_key"
                )
            })
        }) {
            return error(400);
        }
        let Ok(request) = serde_json::from_value::<ScenarioRequest>(body.clone()) else {
            return error(400);
        };
        let key = &request.idempotency_key;
        if key.trim().is_empty()
            || key.len() > 128
            || request.cov_id != self.frozen.evidence.coverage
            || request.assumptions.as_ref().is_some_and(|m| !m.is_empty())
            || request.facts.iter().any(|(k, v)| {
                !matches!(k.as_str(), "accident" | "excluded") || !(v.is_boolean() || v.is_null())
            })
        {
            return error(400);
        }
        if let Some((original, response)) = self.responses.get(key) {
            return if *original == body {
                response.clone()
            } else {
                error(409)
            };
        }
        // Never evict a previously acknowledged key during this mock session.
        if self.responses.len() >= 512 {
            return error(429);
        }
        let f = &self.frozen;
        let mut doc = json!({"release_id":f.manifest.release_id,"cov_id":request.cov_id,
           "judgements":[],"blocked_by":[],"remaining_gaps":[],"result_state":self.result_state()});
        if self.held || !self.verified() || f.capabilities.get("scenario") != Some(&true) {
            doc["display_status"] = json!(if self.held { "hold" } else { "data_missing" });
            doc["blocked_by"] = json!([{"reason":if self.held{"link_unapproved"}else{"no_rule"},"held_conclusions":["accident"]}]);
            doc["remaining_gaps"] = json!([GAP]);
        } else {
            let Ok((rule, outside)) = load_rule_artifact(f.rule_file.as_bytes()) else {
                return error(500);
            };
            if !outside.is_empty() {
                return error(500);
            }
            self.engine_calls += 1;
            let Ok(output) = rule.evaluate(&json!(request.facts)) else {
                return error(400);
            };
            let Ok(e) = serde_json::from_value::<EvaluationResult>(json!(output)) else {
                return error(500);
            };
            if f.chain()
                .verify_evaluation(&e, RULE_PATH, f.rule_file.as_bytes(), Engine::file_hashes)
                .is_err()
            {
                return error(500);
            }
            let status = match e.payout.kind {
                Payout::Payable => Availability::Ready,
                Payout::NotPayable => Availability::Excluded,
                Payout::Undetermined => Availability::InputMissing,
            };
            doc["display_status"] = json!(status.display());
            doc["explain"] = explain_render(&e);
            doc["evaluation"] = json!(e);
        }
        if !serde_json::from_value::<PublicScenarioResult>(doc.clone())
            .is_ok_and(|s| check_public_scenario_result(&s).is_empty())
        {
            return error(500);
        }
        let reply = (200, doc);
        self.responses.insert(key.clone(), (body, reply.clone()));
        reply
    }
}
