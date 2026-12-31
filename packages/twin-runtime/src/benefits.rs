//! Offline W2–W4 cases. Claim history is a private overlay, never embedded in a Rule.
//! The engine owns all amount arithmetic and missing-input semantics.
use crate::compiler::UNSUPPORTED;
use onjeon_rules_engine::{EvaluationResult, Rule};
use serde_json::{json, Value};
use std::collections::BTreeSet;

#[derive(Clone, Copy)]
pub enum Benefit {
    HospitalDaily,
    ExpenseAfterDeductible,
    CareDaily,
}
pub struct PaidClaim<'a> {
    pub event: &'a str,
    pub coverage: &'a str,
    pub period: &'a str,
    pub paid_krw: i64,
}
pub struct History<'a> {
    pub coverage: &'a str,
    pub period: &'a str,
    /// None means the ledger was not confirmed. Only an explicit empty list means zero.
    pub records: Option<&'a [PaidClaim<'a>]>,
}

impl History<'_> {
    fn prior(&self) -> Result<Option<i64>, &'static str> {
        if self.coverage.is_empty() || self.period.is_empty() {
            return Err(UNSUPPORTED);
        }
        let mut events = BTreeSet::new();
        let Some(records) = self.records else {
            return Ok(None);
        };
        let mut total = 0i64;
        for item in records {
            if item.coverage != self.coverage
                || item.period != self.period
                || item.event.is_empty()
                || !events.insert(item.event)
                || item.paid_krw < 0
            {
                return Err(UNSUPPORTED);
            }
            total = total.checked_add(item.paid_krw).ok_or(UNSUPPORTED)?;
        }
        Ok(Some(total))
    }
}
/// This path cannot create a candidate or a service release. Only explicitly supported
/// definitions are accepted. In particular, care eligibility must be supplied independently.
pub fn trial(
    benefit: Benefit,
    mut input: Value,
    history: &History<'_>,
) -> Result<EvaluationResult, &'static str> {
    let (mut inputs, eligible, gross) = match benefit {
        Benefit::HospitalDaily => (
            json!({"admitted":"bool","daily":"money_krw","days":"int"}),
            "admitted",
            json!({"multiply_count":["daily","days"]}),
        ),
        Benefit::CareDaily => (
            json!({"qualifying_care":"bool","daily":"money_krw","days":"int"}),
            "qualifying_care",
            json!({"multiply_count":["daily","days"]}),
        ),
        Benefit::ExpenseAfterDeductible => (
            json!({"covered_loss":"bool","expense":"money_krw","deductible":"money_krw"}),
            "covered_loss",
            json!({"subtract_floor0":["expense","deductible"]}),
        ),
    };
    inputs["limit"] = json!("money_krw");
    for (key, value) in input.as_object().ok_or(UNSUPPORTED)? {
        match inputs[key].as_str() {
            Some("bool") if value.is_boolean() || value.is_null() => {}
            Some("money_krw" | "int")
                if value.is_null() || value.as_i64().is_some_and(|v| v >= 0) => {}
            _ => return Err(UNSUPPORTED),
        }
    }
    inputs["prior"] = json!("money_krw");
    if let Some(prior) = history.prior()? {
        input["prior"] = json!(prior);
    }
    let doc = json!({"rule_id":"test-capped-benefit","rule_version":"1","schema_version":"rule-0.2",
        "publication_state":"fixture_only","inputs":inputs,"eligibility":eligible,
        "amount":{"min":[gross,{"subtract_floor0":["limit","prior"]}]},"evidence_refs":[],
        "unknown_policy":"use_three_valued_logic_never_default_to_zero"});
    Rule::from_json(&doc)
        .map_err(|_| UNSUPPORTED)?
        .evaluate(&input)
        .map_err(|_| UNSUPPORTED)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn benefits_preserve_unknown_history_and_apply_period_cap() {
        let mut ledger = History {
            coverage: "a",
            period: "2026",
            records: None,
        };
        let paid = [PaidClaim {
            event: "one",
            coverage: "a",
            period: "2026",
            paid_krw: 80,
        }];
        for (benefit, mut input) in [
            (
                Benefit::HospitalDaily,
                json!({"admitted":true,"days":3,"daily":10,"limit":100}),
            ),
            (
                Benefit::CareDaily,
                json!({"qualifying_care":true,"days":3,"daily":10,"limit":100}),
            ),
            (
                Benefit::ExpenseAfterDeductible,
                json!({"covered_loss":true,"expense":43,"deductible":13,"limit":100}),
            ),
        ] {
            ledger.records = None;
            let pending = trial(benefit, input.clone(), &ledger).unwrap();
            assert!(!pending.missing_inputs.is_empty());
            assert!(json!(pending.payout)["amount"].get("krw").is_none());
            ledger.records = Some(&[]);
            assert_eq!(
                json!(trial(benefit, input.clone(), &ledger).unwrap().payout)["amount"]["krw"],
                30
            );
            ledger.records = Some(&paid);
            assert_eq!(
                json!(trial(benefit, input.clone(), &ledger).unwrap().payout)["amount"]["krw"],
                20
            );
            input["prior"] = json!(0);
            assert_eq!(trial(benefit, input, &ledger).unwrap_err(), UNSUPPORTED);
        }
    }
    #[test]
    fn benefits_reject_foreign_duplicate_and_invented_units() {
        let claim = |id| PaidClaim {
            event: id,
            coverage: "a",
            period: "2026",
            paid_krw: 4,
        };
        let claims = [claim("duplicate"), claim("duplicate")];
        let mut history = History {
            coverage: "a",
            period: "2026",
            records: Some(&claims),
        };
        assert!(history.prior().is_err());
        history.period = "2025";
        assert!(history.prior().is_err());
        history.records = Some(&[]);
        for input in [
            json!({"months":1}),
            json!({"days":-1}),
            json!({"daily":1.5}),
        ] {
            assert_eq!(
                trial(Benefit::HospitalDaily, input, &history).unwrap_err(),
                UNSUPPORTED
            );
        }
    }
}
