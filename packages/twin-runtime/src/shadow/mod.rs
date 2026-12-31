//! Compare matched cases with the engine, including missing inputs and contract effects.
use onjeon_rules_engine::Rule;
use serde::Serialize;
use serde_json::{json, Value};
#[derive(Debug, Serialize)]
pub struct Report {
    pub cases: usize,
    pub differences: Vec<Value>,
    pub unexplained_count: usize,
}

pub fn shadow_compare(
    old: &Rule,
    new: &Rule,
    inputs: &[Value],
) -> Result<Report, onjeon_rules_engine::EvalError> {
    let mut differences = vec![];
    for (i, input) in inputs.iter().enumerate() {
        let run = |r: &Rule| {
            let e = r.evaluate(input)?;
            Ok::<_, onjeon_rules_engine::EvalError>(json!([
                e.eligibility,
                e.payout,
                e.missing_inputs,
                e.contract_effect
            ]))
        };
        let (before, after) = (run(old)?, run(new)?);
        if before != after {
            differences.push(json!({"index":i,"before":before,"after":after}));
        }
    }
    Ok(Report {
        cases: inputs.len(),
        unexplained_count: differences.len(),
        differences,
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shadow_detects_amount_changes() {
        let mut value = json!({"rule_id":"x","schema_version":"rule-0.2","rule_version":"1","inputs":{},"publication_state":"fixture_only","eligibility":true,"amount":{"krw":1},"evidence_refs":[],"unknown_policy":"use_three_valued_logic_never_default_to_zero"});
        let old = Rule::from_json(&value).unwrap();
        value["amount"]["krw"] = json!(2);
        let new = Rule::from_json(&value).unwrap();
        assert_eq!(
            shadow_compare(&old, &new, &[json!({})])
                .unwrap()
                .unexplained_count,
            1
        );
    }
}
