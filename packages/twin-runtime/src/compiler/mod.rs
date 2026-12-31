//! C0 compiler. Only the fixed accident benefit with one explicit exclusion is supported.
use onjeon_contracts::{
    checks::check_assertion,
    evidence_ref::assertion_ref_from_id,
    frozen::{Candidate, EvidenceSet, Template},
    *,
};
use onjeon_rules_engine::{Rule as EngineRule, ENGINE_VERSION};
use serde_json::json;

pub const UNSUPPORTED: &str = "ONJ-TW-U-010";

pub fn compile(e: &EvidenceSet, release: &str) -> Result<Candidate, &'static str> {
    let mut current = e.assertions.iter().filter(|a| a.subject == e.coverage);
    let a = current.next().ok_or(UNSUPPORTED)?;
    if current.next().is_some()
        || a.origin != AssertionOrigin::Pipeline
        || a.criticality != Criticality::C0
        || a.review_status != ReviewStatus::Accepted
        || a.value_state != ValueState::Observed
        || a.predicate != "benefit_amount"
        || !check_assertion(a).is_empty()
        || a.review_decision_id.is_none()
        || !a
            .evidence
            .iter()
            .any(|l| l.ref_ == e.clause.id && l.role == EvidenceRole::Basis)
    {
        return Err(UNSUPPORTED);
    }
    let value = a.value.as_ref().ok_or(UNSUPPORTED)?;
    let krw = value
        .normalized
        .as_ref()
        .and_then(|v| v.as_i64())
        .ok_or(UNSUPPORTED)?;
    if value.unit.as_deref() != Some("KRW")
        || value.amount_form != Some(AmountForm::FixedKrw)
        || !(1..=MAX_KRW).contains(&krw)
        || value.raw.replace(',', "") != format!("{krw}원")
        || e.nodes.get(&e.coverage)
            != Some(&json!({"trigger":"accident","exclusion":"excluded","edition":e.edition.id}))
        || e.clause
            .quote
            .strip_prefix("시험 전용 조항. ")
            .unwrap_or(&e.clause.quote)
            != format!(
                "사고가 발생하고 제외 조건이 없으면 {}을 지급한다.",
                value.raw
            )
    {
        return Err(UNSUPPORTED);
    }
    let reference = assertion_ref_from_id(&a.id).map_err(|_| UNSUPPORTED)?;
    let rule = json!({
      "rule_id":"fixed-accident","rule_version":"1","schema_version":"rule-0.2",
      "release_id":release,"publication_state":"candidate",
      "inputs":{"accident":"bool","excluded":"bool"},
      "eligibility":{"all":["accident",{"eq":["excluded",false]}]},
      "amount":{"krw":krw},"unknown_policy":"use_three_valued_logic_never_default_to_zero",
      "evidence_refs":[reference,e.clause.id],
      "trace_evidence_refs":{"eligibility":reference,"amount":e.clause.id}
    });
    EngineRule::from_json(&rule).map_err(|_| UNSUPPORTED)?;
    Ok(Candidate {
        rule: serde_json::from_value(rule).map_err(|_| UNSUPPORTED)?,
        engine_version: ENGINE_VERSION.into(),
        inputs_from_outside_dsl: vec![],
        template: Template {
            trigger: "accident".into(),
            exclusion: "excluded".into(),
            amount_assertion: a.id.clone(),
            amount_krw: krw,
            source: e.clause.id.clone(),
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn compiler_rejects_fixtures_missing_basis_and_unknown_structures() {
        let mut e: EvidenceSet =
            serde_json::from_str(include_str!("../../../fixtures/s1/evidence.json")).unwrap();
        let id = "rel:20261001-1";
        assert_eq!(compile(&e, id), Err(UNSUPPORTED));
        let a = &mut e.assertions[0];
        a.review_status = ReviewStatus::Accepted;
        a.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAV".into());
        a.origin = AssertionOrigin::Pipeline;
        let candidate = compile(&e, id).unwrap();
        assert_eq!(candidate.rule.evidence_refs[1], e.clause.id);
        let mut altered = e.clone();
        altered.clause.quote =
            "교통사고가 발생하고 제외 조건이 없으면 5,000,000원을 지급한다.".into();
        assert_eq!(compile(&altered, id), Err(UNSUPPORTED));
        let mut altered = e.clone();
        altered.assertions[0].evidence.clear();
        assert_eq!(compile(&altered, id), Err(UNSUPPORTED));
        e.nodes.clear();
        assert_eq!(compile(&e, id), Err(UNSUPPORTED));
    }
}
