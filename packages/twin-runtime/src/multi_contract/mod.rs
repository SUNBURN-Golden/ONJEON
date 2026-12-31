//! T-TW-05 offline overlays. These produce trial calculations only. They never
//! grant simulate capability, publish a rule, or mark a value as reviewed.
use crate::contract_twin::{date_valid, release_id_valid};
use onjeon_contracts::{
    checks::check_parameter_table,
    evidence_ref::{assertion_id_from_ref, validate, ParsedRef, RefKind},
    ConclusionDependency, ConclusionDeps, DurationUnit, ParameterTable, Rounding, TraceEntry,
    MAX_KRW,
};
use onjeon_rules_engine::{AmountOut, Payout, Rule};
use serde_json::{json, Value};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Support {
    Fixed,
    Indemnity(Rounding),
    Forbidden,
    Unknown,
}

/// One private evaluation joined to its public coverage on a pinned release.
/// The evaluation points to the input snapshot. The assertion records the condition.
#[derive(Clone, Debug)]
pub struct Evidence {
    pub release_id: String,
    pub contract_id: String,
    pub event_id: String,
    pub coverage_id: String,
    pub input_ref: String,
    pub condition_ref: String,
    pub rule_ref: String,
    pub clause_ref: String,
    pub support: Support,
}

pub struct Catalog<'a> {
    pub release_id: &'a str,
    pub records: &'a [Evidence],
}

impl Catalog<'_> {
    pub(crate) fn get(&self, input: &str) -> Option<&Evidence> {
        let mut matching = self.records.iter().filter(|e| e.input_ref == input);
        let e = matching.next()?;
        let (edition, path) = e.coverage_id.strip_prefix("cov:ted:")?.split_once('/')?;
        let contract = e.contract_id.strip_prefix("contract:")?;
        let ulid = |s: &str| {
            s.len() == 26
                && s.as_bytes()[0] <= b'7'
                && s.bytes()
                    .all(|b| b"0123456789ABCDEFGHJKMNPQRSTVWXYZ".contains(&b))
        };
        let ParsedRef::Clause(clause) = validate(&e.clause_ref).ok()? else {
            return None;
        };
        (matching.next().is_none()
            && release_id_valid(self.release_id)
            && e.release_id == self.release_id
            && !e.event_id.trim().is_empty()
            && ulid(edition)
            && ulid(contract)
            && clause.segment.doc_role == "terms"
            && clause.path_slug == path
            && [
                (&e.input_ref, RefKind::Evaluation),
                (&e.condition_ref, RefKind::Assertion),
                (&e.rule_ref, RefKind::Rule),
            ]
            .into_iter()
            .all(|(id, kind)| validate(id).is_ok_and(|r| r.kind() == kind)))
        .then_some(e)
    }
}

impl Evidence {
    pub(crate) fn trace(&self, operation: &str) -> Vec<TraceEntry> {
        [
            ("input", &self.input_ref),
            ("condition", &self.condition_ref),
            ("rule", &self.rule_ref),
            ("clause", &self.clause_ref),
        ]
        .into_iter()
        .map(|(node, reference)| TraceEntry {
            path: format!("{}/{}/{}", self.contract_id, self.coverage_id, node),
            op: operation.into(),
            result: node.into(),
            evidence_ref: Some(reference.clone()),
        })
        .collect()
    }
}

/// Build the dependency from the records actually read by the operation.
/// In particular, a pro-rata numerator also depends on every denominator input.
pub(crate) fn dependencies<'a>(
    conclusion_id: String,
    producer: &str,
    records: impl IntoIterator<Item = &'a Evidence>,
) -> Option<ConclusionDependency> {
    let mut facts = BTreeSet::new();
    let mut assertions = BTreeSet::new();
    let mut rules = BTreeSet::new();
    for row in records {
        facts.insert(crate::dependency::edition_key(&row.contract_id));
        facts.insert(format!("fact:{}", row.input_ref));
        facts.insert(format!("fact:event/{}", row.event_id));
        assertions.insert(assertion_id_from_ref(&row.condition_ref).ok()?);
        rules.insert(row.rule_ref.clone());
    }
    Some(ConclusionDependency {
        conclusion_id,
        produced_by: producer.into(),
        unknown_overlap: vec![],
        deps: ConclusionDeps {
            facts: facts.into_iter().collect(),
            assertions: assertions.into_iter().collect(),
            rules: rules.into_iter().collect(),
            criteria: vec![],
        },
    })
}

#[derive(Debug)]
pub struct Share {
    pub dependency: ConclusionDependency,
    pub contract_id: String,
    pub krw: i64,
    pub trace: Vec<TraceEntry>,
}

#[derive(Debug)]
pub enum Outcome {
    Trial {
        total_krw: i64,
        shares: Vec<Share>,
    },
    Held {
        reason: &'static str,
        trace: Vec<TraceEntry>,
    },
}

#[derive(Clone, Copy)]
pub enum Relation {
    Fixed,
    Indemnity { loss_krw: i64 },
}

fn money(value: i64) -> bool {
    (0..=MAX_KRW).contains(&value)
}

fn sum(mut values: impl Iterator<Item = i64>) -> Option<i64> {
    values.try_fold(0i64, |total, v| total.checked_add(v).filter(|&n| money(n)))
}

/// Only the rule engine determines how a fractional allocation rounds.
fn trial(inputs: Value, expression: Value, values: Value) -> Option<i64> {
    let doc = json!({
        "rule_id":"overlay-trial", "rule_version":"1","schema_version":"rule-0.2",
        "publication_state":"fixture_only","inputs":inputs,"eligibility":true,
        "amount":expression,"evidence_refs":[],
        "unknown_policy":"use_three_valued_logic_never_default_to_zero"
    });
    match Rule::from_json(&doc).ok()?.evaluate(&values).ok()?.payout {
        Payout::Payable {
            amount: AmountOut::Exact { krw },
        } if money(krw) => Some(krw),
        _ => None,
    }
}

fn ratio(amount: i64, part: i64, whole: i64, rounding: Rounding) -> Option<i64> {
    trial(
        json!({"base":"money_krw","part":"int","whole":"int"}),
        json!({"pro_rata":["base","part","whole",{"rounding":rounding.as_str(),"unit":1}]}),
        json!({"base":amount,"part":part,"whole":whole}),
    )
}

/// Each input is an evaluation reference and the payable amount *if insured
/// alone*, for the same loss event. A missing payable is never converted to zero.
pub fn combine(
    catalog: &Catalog<'_>,
    relation: Relation,
    inputs: &[(&str, Option<i64>)],
) -> Outcome {
    let mut rows = Vec::new();
    let mut contracts = BTreeSet::new();
    let mut event = None;
    let hold = |reason, trace| Outcome::Held { reason, trace };
    if inputs.len() < 2 {
        return hold("둘 이상의 계약 필요", vec![]);
    }
    for &(input, krw) in inputs {
        let Some(e) = catalog.get(input) else {
            return hold("근거 미확인", vec![]);
        };
        if event
            .replace(&e.event_id)
            .is_some_and(|previous| previous != &e.event_id)
        {
            return hold("사건 불일치", e.trace("different_event"));
        }
        if !contracts.insert(&e.contract_id) {
            return hold("계약 중복", e.trace("duplicate"));
        }
        match (relation, e.support) {
            (_, Support::Forbidden) => return hold("약관상 합산 금지", e.trace("forbidden")),
            (Relation::Fixed, Support::Fixed)
            | (Relation::Indemnity { .. }, Support::Indemnity(_)) => {}
            _ => return hold("합산 지원 미확인", e.trace("unsupported")),
        }
        let Some(v) = krw.filter(|&n| money(n)) else {
            return hold("금액 미확인", e.trace("unknown"));
        };
        rows.push((e, v));
    }
    let Some(gross) = sum(rows.iter().map(|r| r.1)) else {
        return hold("합계 범위 초과", vec![]);
    };
    let mut shares = Vec::new();
    for &(e, amount) in &rows {
        let (krw, op) = match (relation, e.support) {
            (Relation::Fixed, Support::Fixed) => (amount, "fixed"),
            (Relation::Indemnity { loss_krw }, Support::Indemnity(rounding)) if money(loss_krw) => {
                let Some(share) = ratio(loss_krw.min(gross), amount, gross, rounding) else {
                    return hold("비례분담 미확인", e.trace("pro_rata"));
                };
                (share, "pro_rata")
            }
            _ => return hold("합산 지원 미확인", e.trace("unsupported")),
        };
        let sources = rows.iter().map(|r| r.0).filter(|record| {
            matches!(relation, Relation::Indemnity { .. }) || record.input_ref == e.input_ref
        });
        let Some(dependency) = dependencies(format!("share:{}", e.input_ref), "compose", sources)
        else {
            return hold("의존 미확인", e.trace(op));
        };
        shares.push(Share {
            dependency,
            contract_id: e.contract_id.clone(),
            krw,
            trace: e.trace(op),
        });
    }
    let Some(total_krw) = sum(shares.iter().map(|s| s.krw)) else {
        return hold("합계 범위 초과", vec![]);
    };
    if matches!(relation, Relation::Indemnity{loss_krw} if total_krw>loss_krw) {
        return hold(
            "분담액 손해 초과",
            shares.into_iter().flat_map(|s| s.trace).collect(),
        );
    }
    Outcome::Trial { total_krw, shares }
}

pub enum Expense {
    Driver,
    Liability,
    Property,
    Travel,
    Auto,
}

/// W5 simple covered expenses only. The caller establishes applicability first.
pub fn expense(
    kind: Expense,
    covered: Option<bool>,
    cost: i64,
    deductible: i64,
    limit: i64,
) -> Result<i64, &'static str> {
    if matches!(kind, Expense::Auto) {
        return Err("자동차보험 범위 밖 (ADR-0018)");
    }
    if covered != Some(true) || ![cost, deductible, limit].into_iter().all(money) {
        return Err("적용 또는 금액 미확인");
    }
    trial(
        json!({"cost":"money_krw","deductible":"money_krw","limit":"money_krw"}),
        json!({"min":[{"subtract_floor0":["cost","deductible"]},"limit"]}),
        json!({"cost":cost,"deductible":deductible,"limit":limit}),
    )
    .ok_or("금액 미확인")
}

pub struct ParameterKey<'a> {
    pub parameter_from: &'a str,
    pub date_key: &'a str,
    pub date: &'a str,
    pub elapsed_unit: DurationUnit,
    pub elapsed: i64,
}

/// W6 one-period simple interest. No free-form rate, interpolation, assumed
/// effective date, forecast or fallback to a more recent table.
pub fn interest(
    table: &ParameterTable,
    key: &ParameterKey<'_>,
    principal: i64,
    rounding: Rounding,
) -> Option<(i64, TraceEntry)> {
    if !money(principal)
        || !date_valid(key.date)
        || key.elapsed < 0
        || !check_parameter_table(table).is_empty()
        || table.id != key.parameter_from
        || table.value_unit != "bps"
        || table.date_key != key.date_key
        || table.elapsed_unit != key.elapsed_unit
    {
        return None;
    }
    let mut rows = table.rows.iter().enumerate().filter(|(_, r)| {
        (key.date > r.date_from.as_str() || (r.date_from_inclusive && key.date == r.date_from))
            && r.date_to
                .as_deref()
                .is_none_or(|end| key.date < end || (r.date_to_inclusive && key.date == end))
            && (key.elapsed > r.elapsed_from
                || (r.elapsed_from_inclusive && key.elapsed == r.elapsed_from))
            && r.elapsed_to.is_none_or(|end| {
                key.elapsed < end || (r.elapsed_to_inclusive && key.elapsed == end)
            })
    });
    let (index, row) = rows.next()?;
    if rows.next().is_some() {
        return None;
    }
    let amount = ratio(principal, row.value, 10_000, rounding)?;
    Some((
        amount,
        TraceEntry {
            path: format!("{}.rows[{index}]", table.id),
            op: "parameter_from".into(),
            result: format!("{} bps", row.value),
            evidence_ref: Some(table.raw_asset_id.clone()),
        },
    ))
}
