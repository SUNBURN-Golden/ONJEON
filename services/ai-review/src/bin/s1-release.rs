//! Local synthetic gate. Only the test builder is reachable.
use onjeon_ai_review::fixture_only::{input, mock_review, review_realization};
use onjeon_contracts::{
    frozen::{Candidate, EvidenceSet},
    ReviewStatus,
};
use onjeon_knowledge::release::{
    build_release, eligible_decisions, service_conformance, Target, FORBIDDEN, INVALID,
};
use std::{
    error::Error,
    process::{Command, Stdio},
};

fn main() -> Result<(), Box<dyn Error>> {
    let held = mock_review(true)?;
    if !held.verify()
        || held.assertion.review_status != ReviewStatus::Hold
        || held.decision.outcome != "hold"
    {
        return Err("unverified disagreement".into());
    }
    let amount = mock_review(false)?;
    let edition = review_realization(&amount)?;
    if !amount.verify() || !edition.verify() {
        return Err("unverified review".into());
    }
    let decisions = [amount.decision, edition.decision];
    let records = [
        serde_json::json!(amount.audit),
        serde_json::json!(edition.audit),
    ];
    if eligible_decisions(Target::Service, &decisions) != Err(FORBIDDEN) {
        return Err("test decision accepted".into());
    }
    let mut evidence: EvidenceSet = serde_json::from_str(include_str!(
        "../../../../packages/fixtures/s1/evidence.json"
    ))?;
    evidence.assertions = vec![amount.assertion, edition.assertion];
    evidence.clause = amount.clause;
    evidence.segment = input().segment;
    evidence.edition.edition_status = "confirmed".into();
    let mut compiler = Command::new(std::env::current_exe()?.with_file_name("compile-coverage"))
        .arg("rel:20261001-1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    serde_json::to_writer(compiler.stdin.take().unwrap(), &evidence)?;
    let output = compiler.wait_with_output()?;
    if !output.status.success() {
        return Err("unsupported or unapproved rule".into());
    }
    let candidate: Candidate = serde_json::from_slice(&output.stdout)?;
    if build_release(
        Target::Test,
        evidence.clone(),
        candidate.clone(),
        &decisions,
        &records,
        1,
    ) != Err(INVALID)
    {
        return Err("unexplained shadow difference accepted".into());
    }
    let mut serialized = candidate.rule.clone();
    serialized.publication_state = onjeon_contracts::PublicationState::Released;
    let mut shadow = Command::new(std::env::current_exe()?.with_file_name("shadow-compare"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    serde_json::to_writer(
        shadow.stdin.take().unwrap(),
        &[&candidate.rule, &serialized],
    )?;
    let result = shadow.wait_with_output()?;
    if !result.status.success() {
        return Err("comparison failed".into());
    }
    let report: serde_json::Value = serde_json::from_slice(&result.stdout)?;
    let count = report["unexplained_count"]
        .as_u64()
        .ok_or("missing comparison")?;
    let release = build_release(
        Target::Test,
        evidence,
        candidate,
        &decisions,
        &records,
        count.try_into()?,
    )?;
    if release.rule_file != serde_json::to_string(&serialized)? {
        return Err("comparison and released rule differ".into());
    }
    let e = &release.evidence;
    use onjeon_contracts::checks::*;
    for violations in [
        check_raw_asset(&e.raw),
        check_source_observation(&e.observation),
        check_clause_occurrence(&e.clause),
    ] {
        if !violations.is_empty() {
            return Err(format!("invalid synthetic evidence: {violations:?}").into());
        }
    }
    release
        .chain()
        .verify_basis(&serialized)
        .map_err(|reason| format!("invalid basis: {reason:?}"))?;
    if service_conformance(&release) != Err(FORBIDDEN) {
        return Err("test release promoted".into());
    }
    let audit = serde_json::json!({"environment":"test","decisions":decisions,"held_decision":held.decision,
       "held_assertion":held.assertion,"service_rejected":true,
       "review_records":[amount.audit,edition.audit,held.audit]});
    let dir = std::env::args()
        .nth(1)
        .ok_or("provide temporary directory")?;
    std::fs::write(
        format!("{dir}/shadow.json"),
        serde_json::to_vec_pretty(&report)?,
    )?;
    std::fs::write(
        format!("{dir}/audit.json"),
        serde_json::to_vec_pretty(&audit)?,
    )?;
    std::fs::write(
        format!("{dir}/release.json"),
        serde_json::to_vec_pretty(&release)?,
    )?;
    Ok(())
}
