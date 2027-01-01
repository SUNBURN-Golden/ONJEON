//! The in-process calculation handler for scenario API callers. The caller supplies the
//! resolved scenario context and the release metadata. The adapter prepares inputs
//! against the rule linked by the twin runtime in that release.

use onjeon_api_types::{EvaluationRequest, ScenarioRequest};
use onjeon_contracts::{
    checks::{check_scenario_result, Violation},
    errors::{catalog, DATE_OUT_OF_RANGE, ENGINE_EVALUATION_FAILED, INVALID_EVALUATION_INPUT},
    BlockedBy, DisplayStatus, ErrorResponse, EvaluationResult, Explain, InputJudgement, Payout,
    PublicBlockedBy, PublicCalculationIssue, PublicEvaluationResult, PublicExplain,
    PublicInputJudgement, PublicScenarioResult, PublicTraceEntry, ResultState, ScenarioResult,
};
use onjeon_rules_engine::{
    confirmed_empty_class_money_list, date::parse_date, rule::InputType, EvalError,
};
use onjeon_twin_runtime::in_range;
use onjeon_twin_runtime::{
    fill, load_rule_artifact, resolve_request, Chain, FillRequest, JudgedBy, OutsideInput, Snapshot,
};
use serde_json::{Map, Value};
use std::collections::BTreeMap;

type Facts = BTreeMap<String, Value>;

pub struct ScenarioContext<'a> {
    /// Request trace identifier supplied by the calling API.
    pub trace_id: &'a str,
    pub snapshot: &'a Snapshot,
    pub candidates: &'a [&'a str],
    pub contract_date: &'a str,
    pub result_state: ResultState,
    /// Facts verified by the caller for this coverage, event window and scenario.
    /// An empty list here requires an explicit user confirmation or complete evidence.
    pub verified_facts: &'a Facts,
    /// Status supplied by the caller for results with all required inputs.
    pub display_status: DisplayStatus,
}

#[derive(Debug)]
pub enum ScenarioError {
    ReleaseRequired,
    Integrity,
    InputStage(String),
    ContractValidation(Vec<Violation>),
    PublicIdentifier(&'static str),
    Http { status: u16, body: ErrorResponse },
}

fn http_error(code: &str, trace_id: &str) -> ScenarioError {
    let catalog = catalog();
    let body = catalog
        .error_response(code, trace_id)
        .expect("registered HTTP error");
    let status = catalog
        .get(code)
        .and_then(|entry| entry.http_status)
        .expect("registered HTTP status");
    ScenarioError::Http { status, body }
}

/// Calculation for `POST /v1/scenarios` after release and scenario selection.
pub fn create_scenario(
    ctx: &ScenarioContext<'_>,
    req: &ScenarioRequest,
) -> Result<PublicScenarioResult, ScenarioError> {
    let result = evaluate(ctx, &req.cov_id, &req.facts, req.assumptions.as_ref(), None)?;
    Ok(PublicScenarioResult {
        release_id: result.release_id,
        cov_id: result.cov_id,
        result_code: result.result_code,
        evaluation: result
            .evaluation
            .map(public_evaluation)
            .transpose()
            .map_err(ScenarioError::PublicIdentifier)?,
        judgements: result
            .judgements
            .into_iter()
            .map(|judgement| {
                Ok(PublicInputJudgement {
                    input_name: judgement.input_name.try_into()?,
                    value: judgement.value,
                    judged_by: judgement.judged_by,
                    evidence_assertion_ids: judgement.evidence_assertion_ids,
                })
            })
            .collect::<Result<_, _>>()
            .map_err(ScenarioError::PublicIdentifier)?,
        blocked_by: result
            .blocked_by
            .into_iter()
            .map(|blocker| {
                Ok(PublicBlockedBy {
                    reason: blocker.reason,
                    held_conclusions: blocker
                        .held_conclusions
                        .into_iter()
                        .map(TryInto::try_into)
                        .collect::<Result<_, _>>()?,
                })
            })
            .collect::<Result<_, _>>()
            .map_err(ScenarioError::PublicIdentifier)?,
        remaining_gaps: result.remaining_gaps,
        explain: result
            .explain
            .map(|explain| {
                Ok(PublicExplain {
                    template_id: explain.template_id.try_into()?,
                    text: explain.text,
                    amounts: explain.amounts,
                })
            })
            .transpose()
            .map_err(ScenarioError::PublicIdentifier)?,
        display_status: result.display_status,
        result_state: result.result_state,
    })
}

fn public_evaluation(evaluation: EvaluationResult) -> Result<PublicEvaluationResult, &'static str> {
    Ok(PublicEvaluationResult {
        rule_id: evaluation.rule_id,
        rule_version: evaluation.rule_version,
        publication_state: evaluation.publication_state,
        release_id: evaluation.release_id,
        rule_content_hash: evaluation.rule_content_hash,
        evidence_refs: evaluation
            .evidence_refs
            .into_iter()
            .map(TryInto::try_into)
            .collect::<Result<_, _>>()?,
        schema_version: evaluation.schema_version,
        engine_version: evaluation.engine_version,
        eligibility: evaluation.eligibility,
        payout: evaluation.payout,
        contract_effect: evaluation.contract_effect,
        missing_inputs: evaluation
            .missing_inputs
            .into_iter()
            .map(TryInto::try_into)
            .collect::<Result<_, _>>()?,
        amount_issues: evaluation
            .amount_issues
            .map(|issues| {
                issues
                    .into_iter()
                    .map(|issue| {
                        Ok(PublicCalculationIssue {
                            code: issue.code,
                            path: issue.path.try_into()?,
                        })
                    })
                    .collect::<Result<_, _>>()
            })
            .transpose()?,
        trace: evaluation
            .trace
            .into_iter()
            .map(|entry| {
                Ok(PublicTraceEntry {
                    path: entry.path.try_into()?,
                    evidence_ref: entry.evidence_ref.map(TryInto::try_into).transpose()?,
                    op: entry.op.try_into()?,
                    result: entry.result.try_into()?,
                })
            })
            .collect::<Result<_, _>>()?,
        input_snapshot_hash: evaluation.input_snapshot_hash,
    })
}

/// Calculation for one selected coverage in `POST /v1/evaluations`.
pub fn evaluate_coverage(
    ctx: &ScenarioContext<'_>,
    coverage: &str,
    req: &EvaluationRequest,
) -> Result<ScenarioResult, ScenarioError> {
    evaluate(
        ctx,
        coverage,
        &req.scenario.facts,
        req.scenario.assumptions.as_ref(),
        req.confirmed_facts.as_ref(),
    )
}

fn prepare_facts(
    input_types: &BTreeMap<String, InputType>,
    facts: &Facts,
    assumptions: Option<&Facts>,
    confirmed: Option<&Facts>,
    verified: &Facts,
) -> Map<String, Value> {
    let empty_list = confirmed_empty_class_money_list();
    let from_source = |(key, value): (&String, &Value), explicit| {
        if input_types.get(key) != Some(&InputType::ClassMoneyList) {
            return (key.clone(), value.clone());
        }
        let empty_array = value.as_array().is_some_and(Vec::is_empty);
        let value = match (empty_array, explicit) {
            (true, true) => empty_list.clone(),
            (true, false) => Value::Null,
            // The engine's marker is minted here from a recognized source.
            (false, _) if value == &empty_list => Value::Null,
            (false, _) => value.clone(),
        };
        (key.clone(), value)
    };
    assumptions
        .into_iter()
        .flatten()
        .map(|fact| from_source(fact, true))
        .chain(facts.iter().map(|fact| from_source(fact, false)))
        .chain(
            confirmed
                .into_iter()
                .flatten()
                .map(|fact| from_source(fact, true)),
        )
        .chain(verified.iter().map(|fact| from_source(fact, true)))
        .collect()
}

/// Keep the declared fact key while validating facts read by a judgement. Stage-only
/// facts may have no DSL input type.
fn validate_stage_facts<'a>(
    outside: &'a [OutsideInput],
    facts: &Map<String, Value>,
) -> Result<(), &'a str> {
    let validate = |key: &'a str, required: bool| match facts.get(key) {
        None | Some(Value::Null) if !required => Ok(()),
        Some(value) if value.as_str().and_then(parse_date).is_some() => Ok(()),
        _ => Err(key),
    };
    for input in outside {
        match input.judged_by {
            JudgedBy::Ontology => {
                let Some(key) = input.code_fact.as_deref() else {
                    continue;
                };
                // Without a code the runtime returns unknown before reading the as-of date.
                let Some(code) = facts.get(key).filter(|v| !v.is_null()) else {
                    continue;
                };
                // Comparing the code with itself uses the ontology's own KCD parser.
                if !code
                    .as_str()
                    .is_some_and(|code| in_range(code, code).is_ok())
                {
                    return Err(key);
                }
                if let Some(key) = &input.as_of_fact {
                    validate(key, false)?;
                }
            }
            JudgedBy::TimeStage => {
                for key in input.anchor_fact.iter().chain(&input.dates_facts) {
                    validate(key, true)?;
                }
            }
            _ => {}
        }
    }
    Ok(())
}

fn evaluate(
    ctx: &ScenarioContext<'_>,
    coverage: &str,
    facts: &Facts,
    assumptions: Option<&Facts>,
    confirmed: Option<&Facts>,
) -> Result<ScenarioResult, ScenarioError> {
    let release_id = ctx
        .snapshot
        .release_id
        .clone()
        .ok_or(ScenarioError::ReleaseRequired)?;
    if !ctx.snapshot.integrity_findings().is_empty() {
        return Err(ScenarioError::Integrity);
    }
    if parse_date(ctx.contract_date).is_none() {
        return Err(http_error(INVALID_EVALUATION_INPUT, ctx.trace_id));
    }

    let mut result = ScenarioResult {
        release_id,
        cov_id: coverage.to_owned(),
        evaluation: None,
        result_code: None,
        judgements: Vec::new(),
        blocked_by: Vec::new(),
        remaining_gaps: Vec::new(),
        explain: None,
        display_status: ctx.display_status,
        result_state: ctx.result_state.clone(),
        dependency: None,
    };
    // Reproduction of a stored result is independent of permission to calculate anew.
    if ctx.result_state.knowledge_freshness == onjeon_contracts::KnowledgeFreshness::Withdrawn
        || ctx.result_state.usage_restriction != onjeon_contracts::UsageRestriction::None
    {
        result.display_status = DisplayStatus::Hold;
        result.blocked_by.push(BlockedBy {
            reason: "simulate_blocked".into(),
            held_conclusions: vec![coverage.into()],
        });
        return Ok(result);
    }
    let linked = match resolve_request(ctx.snapshot, ctx.candidates, ctx.contract_date, coverage) {
        Chain::Blocked(blocked) => {
            result.display_status = DisplayStatus::Hold;
            result.blocked_by.push(BlockedBy {
                reason: blocked.reason.as_str().to_owned(),
                held_conclusions: Vec::new(),
            });
            return Ok(result);
        }
        Chain::Linked(linked) => linked,
    };
    let internal_error = || http_error(ENGINE_EVALUATION_FAILED, ctx.trace_id);
    let bytes = ctx
        .snapshot
        .rule_bytes(&linked.rule_path)
        .ok_or_else(internal_error)?;
    let (rule, outside) = load_rule_artifact(bytes).map_err(|_| internal_error())?;
    // A defective pinned duration takes precedence over errors in the dates it uses.
    if outside.iter().any(|input| {
        input.judged_by == JudgedBy::TimeStage
            && input.duration.is_none_or(|duration| duration.value <= 0)
    }) {
        return Err(internal_error());
    }
    let mut facts = prepare_facts(
        rule.input_types(),
        facts,
        assumptions,
        confirmed,
        ctx.verified_facts,
    );
    facts.insert("contract_date".into(), Value::from(ctx.contract_date));
    let request_source =
        |name: &str| name != "contract_date" && !ctx.verified_facts.contains_key(name);
    let calculation_error = |from_request| {
        let code = if from_request {
            INVALID_EVALUATION_INPUT
        } else {
            ENGINE_EVALUATION_FAILED
        };
        http_error(code, ctx.trace_id)
    };
    validate_stage_facts(&outside, &facts).map_err(|key| calculation_error(request_source(key)))?;
    let filled = fill(
        &outside,
        &FillRequest {
            snapshot: ctx.snapshot,
            linked: &linked,
            rule: &rule,
            facts: &facts,
        },
    )
    .map_err(|_| internal_error())?;
    // judge_time leaves the boundary absent when its date arithmetic exceeds
    // the supported range. Preserve that cause before projecting the judgements.
    let date_range_errors = filled
        .judgements
        .iter()
        .filter(|j| j.judged_by == JudgedBy::TimeStage && j.boundary.is_none())
        .map(|j| j.input_name.as_str());
    let evaluated =
        rule.evaluate_with_date_range_errors(&Value::Object(filled.inputs), date_range_errors);
    result.judgements = filled
        .judgements
        .into_iter()
        .map(|j| InputJudgement {
            input_name: j.input_name,
            value: j.value,
            judged_by: j.judged_by.as_str().to_owned(),
            evidence_assertion_ids: j.evidence_assertion_ids,
        })
        .collect();
    let request_input = |name: &str| {
        facts.contains_key(name)
            && request_source(name)
            && !result.judgements.iter().any(|j| j.input_name == name)
    };
    let evaluation = match evaluated {
        Ok(evaluated) => evaluated,
        Err(EvalError::DateOutOfRange { .. }) => {
            result.display_status = DisplayStatus::Hold;
            result.result_code = Some(DATE_OUT_OF_RANGE.to_owned());
            return Ok(result);
        }
        Err(error) => {
            let invalid_input = match error {
                EvalError::BadInput { name, .. } => request_input(&name),
                EvalError::Type { input_names, .. } => input_names.iter().any(|n| request_input(n)),
                _ => false,
            };
            return Err(calculation_error(invalid_input));
        }
    };
    let projection_error = |_| internal_error();
    let wire = serde_json::to_value(evaluation).map_err(projection_error)?;
    let evaluation: onjeon_contracts::EvaluationResult =
        serde_json::from_value(wire).map_err(projection_error)?;
    if !onjeon_contracts::checks::check_evaluation_evidence(&evaluation).is_empty() {
        return Err(internal_error());
    }
    if let Some(issue) = evaluation
        .amount_issues
        .as_ref()
        .and_then(|issues| issues.first())
    {
        result.display_status = DisplayStatus::Hold;
        result.explain = issue.code.screen_ko().map(|text| Explain {
            template_id: issue.code.as_str().to_owned(),
            text: text.to_owned(),
            amounts: Vec::new(),
        });
    } else if !evaluation.missing_inputs.is_empty() {
        result.display_status = DisplayStatus::InputMissing;
    } else if result.display_status == DisplayStatus::Confirmed
        && evaluation.payout.kind == Payout::NotPayable
    {
        result.display_status = DisplayStatus::NotApplicable;
    }
    result.evaluation = Some(evaluation);
    let violations = check_scenario_result(&result);
    if !violations.is_empty() {
        return Err(ScenarioError::ContractValidation(violations));
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn facts_are_normalized_before_runtime_fill() {
        let assumptions = Facts::from([("assumed".into(), json!([]))]);
        let confirmed = Facts::from([("confirmed".into(), json!([]))]);
        let verified = Facts::from([("verified".into(), json!([]))]);
        let facts = Facts::from([
            ("unconfirmed".into(), json!([])),
            ("forged".into(), confirmed_empty_class_money_list()),
            ("partial".into(), json!([{"class": "surgery", "krw": null}])),
        ]);
        let types = [
            "assumed",
            "confirmed",
            "verified",
            "unconfirmed",
            "forged",
            "partial",
        ]
        .into_iter()
        .map(|key| (key.to_owned(), InputType::ClassMoneyList))
        .collect();
        let prepared = prepare_facts(
            &types,
            &facts,
            Some(&assumptions),
            Some(&confirmed),
            &verified,
        );
        assert_eq!(prepared["unconfirmed"], Value::Null);
        assert_eq!(prepared["forged"], Value::Null);
        assert_eq!(prepared["partial"], facts["partial"]);
        for key in ["assumed", "confirmed", "verified"] {
            assert_eq!(prepared[key], confirmed_empty_class_money_list());
        }
    }
}
