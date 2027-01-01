//! T-AP-09. The loopback test server evaluates one explicit accident concern.
//! Public requests have no access to personal contracts or the criteria store.
//! D-08 supplies neither applied criteria nor inferred amounts.
use crate::*;
use onjeon_api_types::NeedAssessmentRequest;
use PolicyHoldingsStatus::*;

const SELF_FUND: &str = "can_self_fund";
const COVERED: &str = "covered";

fn allowed(request: &NeedAssessmentRequest) -> bool {
    let key = &request.idempotency_key;
    let assumptions = &request.explicit_assumptions;
    request.concerns == ["accident"]
        && !key.is_empty()
        && key.len() <= 128
        && key
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._:-".contains(&c))
        && assumptions.iter().all(|(k, v)| {
            matches!(k.as_str(), SELF_FUND | COVERED) && (v.is_boolean() || v.is_null())
        })
        && !(request.holdings_status == NoneDeclared
            && assumptions.get(COVERED) == Some(&Value::Bool(true)))
}

fn assumption(key: &str, template: &str) -> Value {
    json!({"statement_kind":"user_assumption", "text_template_id":template,
           "request_assumption_key":key, "assertion_refs":[], "evidence":[]})
}

enum Outcome {
    Answer(NeedVerdict),
    Ask(&'static str, &'static str),
    MissingSource,
}

fn decide(request: &NeedAssessmentRequest, reasons: &mut Vec<Value>) -> Outcome {
    let flag = |key: &str| {
        request
            .explicit_assumptions
            .get(key)
            .and_then(Value::as_bool)
    };
    if request.holdings_status == Confirmed && flag(COVERED) == Some(true) {
        reasons.push(assumption(COVERED, "need-covered"));
        return Outcome::Answer(NeedVerdict::Keep);
    }
    if flag(SELF_FUND) == Some(true) {
        reasons.push(assumption(SELF_FUND, "need-can-self-fund"));
        return Outcome::Answer(NeedVerdict::NoAdd);
    }
    match request.holdings_status {
        Confirmed if flag(COVERED).is_none() => {
            return Outcome::Ask(COVERED, "기존 보장에 포함되면 유지할 수 있어요.");
        }
        Confirmed => reasons.push(assumption(COVERED, "need-not-covered")),
        NoneDeclared => {}
        Unknown | PendingConfirmation | Skipped => {
            return Outcome::Ask(
                "holdings_status",
                "기존 보장 여부를 확인해야 보장 공백을 구분할 수 있어요.",
            );
        }
    }
    if flag(SELF_FUND).is_none() {
        return Outcome::Ask(
            SELF_FUND,
            "직접 감당할 수 있으면 추가 보장을 검토할 필요가 없어요.",
        );
    }
    reasons.push(assumption(SELF_FUND, "need-cannot-self-fund"));
    Outcome::Answer(NeedVerdict::ReviewAdd)
}

impl Api {
    pub(crate) fn need(&mut self, body: Value) -> Reply {
        let Ok(request) = serde_json::from_value::<NeedAssessmentRequest>(body.clone()) else {
            return error(400);
        };
        if json!(request) != body || !allowed(&request) {
            return error(400);
        }
        // Scenario keys are bounded to 128 bytes. A disjoint key space keeps
        // reuse across operations independent without retaining more inputs.
        let key = format!("need:{:<128}", request.idempotency_key);
        if let Some((input, reply)) = self.responses.get(&key) {
            return if *input == body {
                reply.clone()
            } else {
                error(409)
            };
        }
        if self.responses.len() >= 512 {
            return error(429);
        }
        let f = &self.frozen;
        let e = &f.evidence;
        let mut reasons = vec![];
        let supported = !self.held
            && self.verified()
            && e.assertions.iter().any(|a| {
                a.id == f.template.amount_assertion
                    && a.predicate == "benefit_amount"
                    && a.review_status == ReviewStatus::Accepted
                    && f.manifest
                        .members
                        .assertions
                        .iter()
                        .any(|id| id.as_str() == a.id)
                    && a.evidence.iter().any(|link| link.ref_ == e.clause.id)
            });
        let outcome = if supported {
            reasons.push(
                json!({"statement_kind":"fact","text_template_id":"need-accident-terms",
                "assertion_refs":[f.template.amount_assertion], "evidence":[e.clause.id]}),
            );
            decide(&request, &mut reasons)
        } else {
            Outcome::MissingSource
        };
        let input = json!([
            request.concerns,
            request.holdings_status,
            request.explicit_assumptions
        ]);
        let input_hash = format!("{:x}", Sha256::digest(input.to_string()));
        let mut doc = json!({
            "release_id":f.manifest.release_id, "input_hash":input_hash,
            "result_state":self.result_state(), "decisive_inputs":[]
        });
        match outcome {
            Outcome::Answer(verdict) => doc["verdict"] = json!(verdict),
            unresolved => {
                let overlap = if let Outcome::Ask(field, why) = unresolved {
                    doc["decisive_inputs"] = json!([{"input":field,"why_it_changes_verdict":why}]);
                    json!([{"ref":field,"state":"input_missing"}])
                } else {
                    doc["result_state"]["usage_restriction"] = json!("hold");
                    json!([{"ref":GAP,"state":"hold"}])
                };
                doc["verdict"] = json!(NeedVerdict::Hold);
                doc["dependency"] = json!({"dependency_state":"held","unknown_overlap":overlap});
                reasons.push(
                    json!({"statement_kind":"unknown","text_template_id":"need-unconfirmed",
                    "assertion_refs":[],"evidence":[],"unknown_overlap":overlap}),
                );
            }
        }
        doc["reasons"] = json!(reasons);
        doc["id"] = json!(format!("need-{:x}", Sha256::digest(doc.to_string())));
        if !valid_response(&doc, &request, f, supported) {
            return error(500);
        }
        let reply = (200, doc);
        self.responses.insert(key, (body, reply.clone()));
        reply
    }
}

/// Keep evidence tied to this release and request, even when a substituted
/// reference is syntactically valid. This endpoint has no applied criteria.
fn valid_response(
    doc: &Value,
    request: &NeedAssessmentRequest,
    f: &Frozen,
    supported: bool,
) -> bool {
    let Ok(result) = serde_json::from_value::<PublicNeedResult>(doc.clone()) else {
        return false;
    };
    if json!(result) != *doc
        || result.release_id != f.manifest.release_id
        || result.criteria_release_id.is_some()
        || !check_public_need_result(&result, &request.explicit_assumptions).is_empty()
    {
        return false;
    }
    let mut fact = false;
    let mut assumption = false;
    let mut unknown = false;
    for reason in &result.reasons {
        match reason.statement_kind.as_str() {
            "fact"
                if supported
                    && reason.evidence == std::slice::from_ref(&f.evidence.clause.id)
                    && reason.assertion_refs
                        == std::slice::from_ref(&f.template.amount_assertion) =>
            {
                fact = true
            }
            "user_assumption"
                if reason
                    .request_assumption_key
                    .as_ref()
                    .and_then(|k| request.explicit_assumptions.get(k.as_str()))
                    .is_some_and(Value::is_boolean) =>
            {
                assumption = true
            }
            "unknown"
                if result.dependency.as_ref().is_some_and(|d| {
                    d.dependency_state == "held"
                        && Some(&d.unknown_overlap) == reason.unknown_overlap.as_ref()
                }) =>
            {
                unknown = true
            }
            _ => return false,
        }
    }
    fact == supported
        && if result.verdict == NeedVerdict::Hold {
            unknown
        } else {
            supported && assumption && !unknown
        }
}

#[cfg(test)]
mod tests;
