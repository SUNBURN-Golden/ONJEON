//! Offline release construction. A mock review can only produce a test snapshot.
use super::ReviewDecision;
use onjeon_contracts::{
    checks::{
        check_assertion, check_clause_occurrence, check_raw_asset, check_release_manifest,
        check_source_observation,
    },
    evidence_ref::assertion_ref_from_id,
    frozen::{Candidate, EvidenceSet, Frozen, RULE_PATH},
    *,
};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};

pub const INVALID: &str = "ONJ-KN-S-051";
pub const FORBIDDEN: &str = "ONJ-KN-S-050";
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Target {
    Test,
    Service,
}

pub fn eligible_decisions(
    target: Target,
    decisions: &[ReviewDecision],
) -> Result<(), &'static str> {
    let expected = match target {
        Target::Test => "test",
        Target::Service => "production",
    };
    if decisions.is_empty() || decisions.iter().any(|d| d.environment != expected) {
        return Err(FORBIDDEN);
    }
    if !decisions.iter().all(ReviewDecision::valid_for_acceptance) {
        return Err(INVALID);
    }
    Ok(())
}

fn explain_matches(e: &EvidenceSet, c: &Candidate) -> bool {
    let t = &c.template;
    let Some(a) = e.assertions.iter().find(|a| {
        a.id == t.amount_assertion
            && a.subject == e.coverage
            && a.predicate == "benefit_amount"
            && a.criticality == Criticality::C0
    }) else {
        return false;
    };
    let Some(value) = &a.value else { return false };
    let Ok(reference) = assertion_ref_from_id(&a.id) else {
        return false;
    };
    let rule = &c.rule;
    value.normalized.as_ref().and_then(|v| v.as_i64()) == Some(t.amount_krw)
        && value.amount_form == Some(AmountForm::FixedKrw)
        && value.unit.as_deref() == Some("KRW")
        && (1..=MAX_KRW).contains(&t.amount_krw)
        && t.trigger == "accident"
        && t.exclusion == "excluded"
        && t.source == e.clause.id
        && e.nodes.get(&e.coverage)
            == Some(&json!({"trigger":t.trigger,"exclusion":t.exclusion,"edition":e.edition.id}))
        && a.evidence
            .iter()
            .any(|l| l.role == EvidenceRole::Basis && l.ref_ == t.source)
        && rule.evidence_refs == [reference.clone(), t.source.clone()]
        && rule.trace_evidence_refs
            == Some(BTreeMap::from([
                ("amount".into(), t.source.clone()),
                ("eligibility".into(), reference),
            ]))
        && rule.amount == json!({"krw":t.amount_krw})
        && rule.eligibility == json!({"all":[t.trigger,{"eq":[t.exclusion,false]}]})
        && rule.contract_effect.is_none()
        && c.inputs_from_outside_dsl.is_empty()
}

pub fn build_release(
    target: Target,
    e: EvidenceSet,
    mut c: Candidate,
    decisions: &[ReviewDecision],
    unexplained_count: usize,
) -> Result<Frozen, &'static str> {
    eligible_decisions(target, decisions)?;
    if c.rule.publication_state == PublicationState::FixtureOnly
        || c.rule.example_kind.is_some()
        || e.clause.origin != AssertionOrigin::Pipeline
        || e.segment.origin != AssertionOrigin::Pipeline
        || e.assertions
            .iter()
            .any(|a| a.origin != AssertionOrigin::Pipeline)
    {
        return Err(FORBIDDEN);
    }
    // Production admission requires the separate real archive and audit verification path.
    if target == Target::Service {
        return Err(FORBIDDEN);
    }
    let ids: BTreeSet<_> = e.assertions.iter().map(|a| a.id.clone()).collect();
    let hashes: BTreeMap<_, _> = decisions
        .iter()
        .map(|d| (d.id.clone(), d.audit_log_sha256.clone()))
        .collect();
    let bound: BTreeSet<_> = e
        .assertions
        .iter()
        .filter_map(|a| a.review_decision_id.clone())
        .collect();
    if unexplained_count != 0
        || !explain_matches(&e, &c)
        || c.rule.publication_state != PublicationState::Candidate
        || c.engine_version.is_empty()
        || ids.len() != e.assertions.len()
        || hashes.len() != decisions.len()
        || bound.len() != ids.len()
        || !bound.iter().eq(hashes.keys())
        || e.assertions.iter().any(|a| {
            a.review_status != ReviewStatus::Accepted
                || !check_assertion(a).is_empty()
                || a.supersedes.as_ref().is_some_and(|id| ids.contains(id))
        })
        || !e.assertions.iter().any(|a| {
            a.subject == e.segment.id
                && a.predicate == "realizes"
                && a.object.as_ref() == Some(&e.edition.id)
        })
        || e.edition.edition_status != "confirmed"
        || e.clause.segment_id != e.segment.id
        || e.segment.raw_asset_id != e.raw.id
        || e.observation.raw_asset_id != e.raw.id
        || !e.raw.observation_refs.contains(&e.observation.id)
    {
        return Err(INVALID);
    }
    if !check_clause_occurrence(&e.clause).is_empty()
        || !check_source_observation(&e.observation).is_empty()
        || !check_raw_asset(&e.raw).is_empty()
    {
        return Err(INVALID);
    }
    c.rule.publication_state = PublicationState::Released;
    let rule_file = serde_json::to_string(&c.rule).map_err(|_| INVALID)?;
    let capabilities = BTreeMap::from([
        ("explain".to_owned(), true),
        ("scenario".to_owned(), true),
        ("compare_price".to_owned(), false),
    ]);
    let models:Vec<_>=decisions[0].provider_family_labels.iter().map(|family|json!({
        "provider_family_label":family,"model_ref_hash":digest(family.as_bytes()),"prompt_version":decisions[0].prompt_version
    })).collect();
    let stamp = decisions
        .iter()
        .map(|d| d.decided_at.as_str())
        .max()
        .ok_or(INVALID)?;
    let manifest:ReleaseManifest=serde_json::from_value(json!({
        "release_id":c.rule.release_id,"created_at":stamp,"frozen_at":stamp,
        "members":{"raw_assets":[e.raw.id],"segments":[e.segment.id],"terms_editions":[e.edition.id],
            "terms_lineages":[],"clauses":[e.clause.id],"nodes":e.nodes.keys().collect::<Vec<_>>(),
            "assertions":ids,"conflicts":[],"gaps":[],"premium_observations":[]},
        "rule_files":{(RULE_PATH):digest(rule_file.as_bytes())},"input_stage_edition":"fixed-1",
        "content_sha256":"", "onto_version":e.assertions[0].onto_version,
        "vocabulary_version":VOCABULARY_VERSION,"schema_version":CONTRACTS_VERSION,
        "label_dictionary_version":"test-only", "extractor_versions":[e.clause.extraction_edition],
        "model_versions":models,"engine_version":c.engine_version,"rule_schema_versions":[c.rule.schema_version],
        "capability_table_hash":digest(&serde_json::to_vec(&capabilities).unwrap()),
        "explain_template_hash":digest(&serde_json::to_vec(&c.template).unwrap()),
        "constraint_report_id":"test-fixed-benefit-1"
    })).map_err(|_|INVALID)?;
    let mut result = Frozen {
        environment: "test".into(),
        manifest,
        evidence: e,
        rule_file,
        template: c.template,
        capabilities,
        decision_hashes: hashes,
    };
    result.manifest.content_sha256 = digest(&result.canonical_bytes());
    view(&result)?;
    result.chain().verify_basis(&c.rule).map_err(|_| INVALID)?;
    Ok(result)
}

pub fn view(release: &Frozen) -> Result<&EvidenceSet, &'static str> {
    if !check_release_manifest(&release.manifest).is_empty()
        || release.manifest.content_sha256 != digest(&release.canonical_bytes())
        || release.manifest.rule_files.get(RULE_PATH) != Some(&digest(release.rule_file.as_bytes()))
    {
        return Err(INVALID);
    }
    Ok(&release.evidence)
}
pub fn service_conformance(release: &Frozen) -> Result<(), &'static str> {
    if release.environment != "production"
        || release.manifest.withdrawn_at.is_some()
        || release.manifest.label_dictionary_version == "test-only"
        || release
            .manifest
            .model_versions
            .iter()
            .any(|m| m.provider_family_label.starts_with("mock-"))
    {
        return Err(FORBIDDEN);
    }
    view(release)?;
    Ok(())
}

#[derive(Default)]
pub struct Notices(BTreeMap<(String, String), String>);
impl Notices {
    pub fn restrict(
        &mut self,
        release: &Frozen,
        affected: &[String],
        reason: &str,
    ) -> Result<(), &'static str> {
        if reason.trim().is_empty() || affected.is_empty() {
            return Err(INVALID);
        }
        for key in affected {
            self.0.insert(
                (release.manifest.release_id.clone(), key.clone()),
                reason.to_string(),
            );
        }
        Ok(())
    }
    pub fn allows(&self, release: &Frozen, coverage: &str, config: &str) -> bool {
        release.manifest.withdrawn_at.is_none()
            && [coverage, config].iter().all(|key| {
                !self
                    .0
                    .contains_key(&(release.manifest.release_id.clone(), key.to_string()))
            })
    }
}
pub fn withdraw(release: &mut Frozen, at: &str, reason: &str) -> Result<(), &'static str> {
    if reason.trim().is_empty()
        || !evidence_ref::is_rfc3339(at)
        || release.manifest.withdrawn_at.is_some()
    {
        return Err(INVALID);
    }
    release.manifest.withdrawn_at = Some(at.into());
    release.manifest.withdrawal_reason = Some(reason.into());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> (Frozen, Candidate, Vec<ReviewDecision>) {
        let release: Frozen =
            serde_json::from_str(include_str!("../../../../docs/gates/s1/mock/release.json"))
                .unwrap();
        let audit: serde_json::Value =
            serde_json::from_str(include_str!("../../../../docs/gates/s1/mock/audit.json"))
                .unwrap();
        let mut rule: Rule = serde_json::from_str(&release.rule_file).unwrap();
        rule.publication_state = PublicationState::Candidate;
        let candidate = Candidate {
            rule,
            engine_version: release.manifest.engine_version.clone(),
            template: release.template.clone(),
            inputs_from_outside_dsl: vec![],
        };
        (
            release,
            candidate,
            serde_json::from_value(audit["decisions"].clone()).unwrap(),
        )
    }

    #[test]
    fn release_frozen_members() {
        let (f, candidate, decisions) = sample();
        let mut upstream = f.evidence.clone();
        let rebuilt = build_release(
            Target::Test,
            upstream.clone(),
            candidate.clone(),
            &decisions,
            0,
        )
        .unwrap();
        assert_eq!(f, rebuilt);
        upstream.assertions.clear();
        assert_eq!(view(&rebuilt).unwrap().assertions.len(), 2);
        assert_eq!(rebuilt.rule_file, f.rule_file);
        let mut tampered = rebuilt.clone();
        tampered.evidence.assertions.clear();
        assert_eq!(view(&tampered), Err(INVALID));
        let mut changed = f.evidence.clone();
        changed.assertions[0].origin = AssertionOrigin::Fixture;
        assert_eq!(
            build_release(Target::Test, changed, candidate.clone(), &decisions, 0),
            Err(FORBIDDEN)
        );
        assert_eq!(
            build_release(Target::Service, f.evidence, candidate, &decisions, 0),
            Err(FORBIDDEN)
        );
    }
    #[test]
    fn release_referenced_nodes_frozen() {
        let (mut f, _, _) = sample();
        let mut graph = f.evidence.nodes.clone();
        graph.clear();
        assert!(view(&f).unwrap().nodes.contains_key(&f.evidence.coverage));
        f.evidence.nodes = graph;
        assert_eq!(view(&f), Err(INVALID));
    }
    #[test]
    fn release_usage_restriction_separate() {
        let (mut f, _, _) = sample();
        let mut notices = Notices::default();
        let hash = f.manifest.content_sha256.clone();
        notices
            .restrict(&f, std::slice::from_ref(&f.evidence.coverage), "recheck")
            .unwrap();
        assert!(!notices.allows(&f, &f.evidence.coverage, "x"));
        assert!(notices.allows(&f, "other", "x"));
        withdraw(&mut f, "2026-12-01T12:00:00Z", "correction").unwrap();
        assert!(!notices.allows(&f, "other", "x"));
        assert!(view(&f).is_ok());
        assert_eq!(hash, f.manifest.content_sha256);
    }
    #[test]
    fn release_future_supersedes_frozen() {
        let (f, _, _) = sample();
        let before = view(&f).unwrap().assertions.clone();
        let mut newer = before[0].clone();
        newer.id = "a:01ARZ3NDEKTSV4RRFFQ69G5FAW".into();
        newer.supersedes = Some(before[0].id.clone());
        let mut current = before.clone();
        current.push(newer);
        assert_ne!(view(&f).unwrap().assertions, current);
        assert_eq!(view(&f).unwrap().assertions, before);
        f.chain()
            .verify_basis(&serde_json::from_str(&f.rule_file).unwrap())
            .unwrap();
    }
    #[test]
    fn release_explain_must_match_amount_and_exclusion() {
        let (f, mut c, decisions) = sample();
        c.template.amount_krw += 1;
        assert_eq!(
            build_release(Target::Test, f.evidence.clone(), c.clone(), &decisions, 0),
            Err(INVALID)
        );
        c.template = f.template;
        c.template.exclusion = "unrelated".into();
        assert_eq!(
            build_release(Target::Test, f.evidence, c, &decisions, 0),
            Err(INVALID)
        );
    }
}
