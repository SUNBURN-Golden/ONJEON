//! Synthetic providers only. Test decisions cannot be converted to production.
use super::*;
use onjeon_ai_gateway::{fixture_only::ScriptedProvider, Limits};

pub fn policy() -> ReviewPolicy {
    serde_json::from_str(include_str!("../review_policy.json")).unwrap()
}

pub fn input() -> Input {
    let source: onjeon_contracts::frozen::EvidenceSet =
        serde_json::from_str(include_str!("../../../packages/fixtures/s1/evidence.json"))
            .expect("synthetic chain");
    let segment = source.segment;
    let clause = source.clause;
    Input {
        id: "a:01ARZ3NDEKTSV4RRFFQ69G5FAV".into(),
        coverage_id: "cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/art7".into(),
        sales_config: "sc:01BX5ZZKBKACTAV9WEVGEMMVRY".into(),
        observed_at: "2026-10-01T09:00:00Z".into(),
        run_id: "mock-extract-amount".into(),
        target: Target::BenefitAmount,
        clause,
        segment,
    }
}

pub fn scripted(author: Value, approval: Value, challenge: Value) -> Worker {
    let response = |v: Value| ScriptedProvider::reply(&v.to_string(), 0);
    Worker::new(Gateway::new(
        vec![
            Box::new(ScriptedProvider::new("mock-a", vec![response(author)])),
            Box::new(ScriptedProvider::new(
                "mock-b",
                vec![response(approval), response(challenge)],
            )),
        ],
        Limits {
            monthly_cap_micro_units: 1,
            user_daily_cap_micro_units: 1,
            max_retries: 0,
        },
    ))
}

fn run(input: Input, author: Value, approval: Value) -> Result<Reviewed, Error> {
    let mut worker = scripted(
        author,
        approval,
        json!({"counterexamples":0,"cross_doc_conflict":false}),
    );
    let config = policy();
    let pending = worker.extract(input, &config.author)?;
    worker
        .review(&pending, &config, Environment::Test)?
        .ok_or(Error::MissingDecision)
}

pub fn mock_review(disagreement: bool) -> Result<Reviewed, Error> {
    review_clause(input().clause, 5_000_000, disagreement)
}

pub fn review_clause(
    clause: ClauseOccurrence,
    amount_krw: i64,
    disagreement: bool,
) -> Result<Reviewed, Error> {
    let mut input = input();
    input.clause = clause;
    if disagreement {
        input.id = "a:01ARZ3NDEKTSV4RRFFQ69G5FAZ".into();
        input.run_id = "mock-extract-disagreement".into();
    }
    let mut formatted = amount_krw.to_string();
    for i in (1..formatted.len()).rev().skip(2).step_by(3) {
        formatted.insert(i, ',');
    }
    let plain = format!("{amount_krw}원");
    let raw = if input.clause.quote.contains(&plain) {
        plain
    } else {
        format!("{formatted}원")
    };
    let proposal = json!({"clause_id":input.clause.id,"quote":input.clause.quote,"raw":raw,"normalized":amount_krw,"unit":"KRW"});
    let mut other = proposal.clone();
    if disagreement {
        // Intentionally re-extract a different amount. A second model cannot
        // overrule an evidence mismatch even when the red team has no objections.
        other["normalized"] = json!(amount_krw.saturating_sub(1));
    }
    run(input, proposal, other)
}

pub fn review_realization(reviewed: &Reviewed) -> Result<Reviewed, Error> {
    if !reviewed.verify() || reviewed.assertion.review_status != ReviewStatus::Accepted {
        return Err(Error::InvalidAudit);
    }
    let mut input = input();
    input.clause = reviewed.clause.clone();
    input.id = "a:01H8XGJWBWBAQ4Z4RN3XPQ3BDY".into();
    input.run_id = "mock-extract-realization".into();
    let edition = serde_json::from_str::<onjeon_contracts::frozen::EvidenceSet>(include_str!(
        "../../../packages/fixtures/s1/evidence.json"
    ))
    .expect("test edition")
    .edition;
    let proposal = json!({"segment":input.segment.id,"edition":edition.id,"fingerprint":edition.parts[0].fingerprint.sha256});
    input.target = Target::Realizes(edition);
    run(input, proposal.clone(), proposal)
}

pub fn mock_realizes(reviewed: &Reviewed) -> Result<(Assertion, ReviewDecision), Error> {
    let result = review_realization(reviewed)?;
    Ok((result.assertion, result.decision))
}
