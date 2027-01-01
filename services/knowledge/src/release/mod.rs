//! Offline release construction. A mock review can only produce a test snapshot.
use super::ReviewDecision;
use onjeon_contracts::{
    checks::{
        check_assertion, check_clause_occurrence, check_raw_asset, check_release_manifest,
        check_source_observation,
    },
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

/// Freeze each distinct model and prompt in first-use order across all accepted reviews.
fn audit_models(records: &[serde_json::Value]) -> Result<Vec<ModelVersion>, &'static str> {
    let mut models = Vec::new();
    for record in records {
        for call in record["calls"].as_array().ok_or(INVALID)? {
            let model: ModelVersion =
                serde_json::from_value(call["model"].clone()).map_err(|_| INVALID)?;
            if !models.contains(&model) {
                models.push(model);
            }
        }
    }
    Ok(models)
}

pub fn build_release(
    target: Target,
    e: EvidenceSet,
    mut c: Candidate,
    decisions: &[ReviewDecision],
    records: &[serde_json::Value],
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
        || !e.explain_matches(&c.template, &c.rule)
        || !c.inputs_from_outside_dsl.is_empty()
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
    let models = audit_models(records)?;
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
        review_decisions: decisions.iter().map(|d| json!(d)).collect(),
        review_records: records.to_vec(),
    };
    result.manifest.content_sha256 = digest(&result.canonical_bytes());
    view(&result)?;
    verify_contents(&result, Target::Test)?;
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
fn record_hash(value: &serde_json::Value) -> String {
    digest(&serde_json::to_vec(value).expect("JSON record"))
}

fn verify_contents(f: &Frozen, target: Target) -> Result<(), &'static str> {
    let e = &f.evidence;
    let m = &f.manifest;
    let rule: Rule = serde_json::from_str(&f.rule_file).map_err(|_| INVALID)?;
    let ids: BTreeSet<_> = e.assertions.iter().map(|a| a.id.as_str()).collect();
    let expected_members = json!({"raw_assets":[e.raw.id],"segments":[e.segment.id],
        "terms_editions":[e.edition.id],"terms_lineages":[],"clauses":[e.clause.id],
        "nodes":e.nodes.keys().collect::<Vec<_>>(),"assertions":ids,"conflicts":[],"gaps":[],"premium_observations":[]});
    if ids.len() != e.assertions.len()
        || json!(m.members) != expected_members
        || (target == Target::Test && m.model_versions != audit_models(&f.review_records)?)
        || rule.publication_state != PublicationState::Released
        || rule.example_kind.is_some()
        || rule.release_id.as_deref() != Some(&m.release_id)
        || m.rule_files.len() != 1
        || m.rule_schema_versions != [rule.schema_version.clone()]
        || m.capability_table_hash != digest(&serde_json::to_vec(&f.capabilities).unwrap())
        || m.explain_template_hash != digest(&serde_json::to_vec(&f.template).unwrap())
        || !e.explain_matches(&f.template, &rule)
        || e.segment.origin != AssertionOrigin::Pipeline
        || e.clause.origin != AssertionOrigin::Pipeline
        || !check_raw_asset(&e.raw).is_empty()
        || !check_clause_occurrence(&e.clause).is_empty()
        || !check_source_observation(&e.observation).is_empty()
        || e.observation.raw_asset_id != e.raw.id
        || !e.raw.observation_refs.contains(&e.observation.id)
    {
        return Err(INVALID);
    }
    f.chain().verify_basis(&rule).map_err(|_| INVALID)?;
    let decisions: Vec<ReviewDecision> = f
        .review_decisions
        .iter()
        .cloned()
        .map(serde_json::from_value)
        .collect::<Result<_, _>>()
        .map_err(|_| INVALID)?;
    eligible_decisions(target, &decisions)?;
    let records: BTreeMap<_, _> = f
        .review_records
        .iter()
        .map(|r| (record_hash(r), r))
        .collect();
    if [
        records.len(),
        f.review_records.len(),
        decisions.len(),
        f.decision_hashes.len(),
    ]
    .iter()
    .any(|n| *n != ids.len())
    {
        return Err(INVALID);
    }
    let mut used = BTreeSet::new();
    for a in &e.assertions {
        let id = a.review_decision_id.as_ref().ok_or(INVALID)?;
        let d = decisions.iter().find(|d| d.id == *id).ok_or(INVALID)?;
        let r = records.get(&d.audit_log_sha256).ok_or(INVALID)?;
        let calls = r["calls"].as_array().ok_or(INVALID)?;
        let labels: BTreeSet<_> = calls
            .iter()
            .map(|c| {
                c["model"]["provider_family_label"]
                    .as_str()
                    .filter(|label| {
                        !label.is_empty()
                            && label.bytes().all(|b| {
                                b.is_ascii_lowercase() || b.is_ascii_digit() || b"_-".contains(&b)
                            })
                    })
            })
            .collect::<Option<_>>()
            .ok_or(INVALID)?;
        if !used.insert(id)
            || f.decision_hashes.get(id) != Some(&d.audit_log_sha256)
            || a.review_status != ReviewStatus::Accepted
            || a.origin != AssertionOrigin::Pipeline
            || !check_assertion(a).is_empty()
            || a.supersedes.as_deref().is_some_and(|x| ids.contains(x))
            || r["assertion_sha256"] != record_hash(&json!(a))
            || r["clause_sha256"] != record_hash(&json!(e.clause))
            || a.hold_reason.is_some()
            || !r["source_sha256"].as_str().is_some_and(super::is_sha256)
            || r["code_checks_passed"] != true
            || r["counterexamples"] != 0
            || r["cross_doc_conflict"] != false
            || !r["proposal_sha256"].as_str().is_some_and(super::is_sha256)
            || r["proposal_sha256"] != r["approval_sha256"]
            || labels
                != d.provider_family_labels
                    .iter()
                    .map(String::as_str)
                    .collect()
            || r["degraded"] != (labels.len() < 3)
            || calls.len() != 3
            || calls[1..].iter().any(|c| {
                c["model"]["provider_family_label"] == calls[0]["model"]["provider_family_label"]
            })
            || calls
                .iter()
                .zip(["extract", "approve", "red-team"])
                .any(|(c, role)| {
                    c["run_id"] != a.created_by_run
                        || !c["model"]["model_ref_hash"]
                            .as_str()
                            .is_some_and(super::is_sha256)
                        || c["status"] != "ok"
                        || c["model"]["prompt_version"] != role
                        || c["schema_version"] != d.prompt_version
                })
            || (target == Target::Service && labels.iter().any(|l| l.starts_with("mock-")))
            || (target == Target::Service
                && calls.iter().any(|c| {
                    !m.model_versions.iter().any(|model| {
                        c["model"]["provider_family_label"].as_str()
                            == Some(model.provider_family_label.as_str())
                            && c["model"]["model_ref_hash"].as_str()
                                == Some(model.model_ref_hash.as_str())
                    })
                }))
        {
            return Err(INVALID);
        }
    }
    Ok(())
}

pub fn service_conformance(release: &Frozen) -> Result<(), &'static str> {
    if release.environment != "production"
        || release.manifest.withdrawn_at.is_some()
        || release.manifest.label_dictionary_version == "test-only"
        || release.evidence.clause.quote_basis.as_deref() == Some("synthetic")
        || release
            .manifest
            .model_versions
            .iter()
            .any(|m| m.provider_family_label.starts_with("mock-"))
    {
        return Err(FORBIDDEN);
    }
    view(release)?;
    verify_contents(release, Target::Service)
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
            &f.review_records,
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
            build_release(
                Target::Test,
                changed,
                candidate.clone(),
                &decisions,
                &f.review_records,
                0
            ),
            Err(FORBIDDEN)
        );
        assert_eq!(
            build_release(
                Target::Service,
                f.evidence,
                candidate,
                &decisions,
                &f.review_records,
                0
            ),
            Err(FORBIDDEN)
        );
    }
    #[test]
    fn mock_manifest_pins_each_distinct_audited_model_and_prompt() {
        let (f, _, _) = sample();
        let models = &f.manifest.model_versions;
        assert_eq!(models.len(), 3);
        for record in &f.review_records {
            for call in record["calls"].as_array().unwrap() {
                assert!(models.iter().any(|model| json!(model) == call["model"]));
            }
        }
        for field in ["model_ref_hash", "prompt_version"] {
            let mut changed = f.clone();
            let model = &mut changed.manifest.model_versions[0];
            if field == "model_ref_hash" {
                model.model_ref_hash = digest(model.provider_family_label.as_bytes());
            } else {
                model.prompt_version = "ai-review-1".into();
            }
            changed.manifest.content_sha256 = digest(&changed.canonical_bytes());
            assert_eq!(verify_contents(&changed, Target::Test), Err(INVALID));
        }
    }

    #[test]
    fn release_rejects_exchanged_decisions_and_edited_audits() {
        let (f, c, d) = sample();
        let mut changed = f.evidence.clone();
        let (left, right) = changed.assertions.split_at_mut(1);
        std::mem::swap(
            &mut left[0].review_decision_id,
            &mut right[0].review_decision_id,
        );
        assert_eq!(
            build_release(Target::Test, changed, c.clone(), &d, &f.review_records, 0),
            Err(INVALID)
        );
        let mut malformed = f.clone();
        malformed.review_records[0]["calls"][1]["model"]["provider_family_label"] =
            serde_json::Value::Null;
        let hash = record_hash(&malformed.review_records[0]);
        malformed.review_decisions[0]["audit_log_sha256"] = json!(hash);
        malformed.decision_hashes.insert(d[0].id.clone(), hash);
        assert_eq!(verify_contents(&malformed, Target::Test), Err(INVALID));
        let mut records = f.review_records.clone();
        records[0]["counterexamples"] = json!(1);
        assert_eq!(
            build_release(Target::Test, f.evidence, c, &d, &records, 0),
            Err(INVALID)
        );
    }

    #[test]
    fn conformance_rechecks_rehashed_release_contents() {
        let (mut f, _, _) = sample();
        f.environment = "production".into();
        f.manifest.label_dictionary_version = "synthetic-check".into();
        for (n, m) in f.manifest.model_versions.iter_mut().enumerate() {
            m.provider_family_label = format!("family-{n}");
        }
        for case in 0..4 {
            let mut changed = f.clone();
            match case {
                0 => changed.evidence.assertions[0].review_status = ReviewStatus::Hold,
                1 => changed.evidence.assertions[0].origin = AssertionOrigin::Fixture,
                2 => changed.evidence.segment.raw_asset_id.clear(),
                _ => changed.review_records.clear(),
            }
            changed.manifest.content_sha256 = digest(&changed.canonical_bytes());
            assert!(view(&changed).is_ok());
            assert_eq!(verify_contents(&changed, Target::Test), Err(INVALID));
            assert!(service_conformance(&changed).is_err());
        }
    }

    #[test]
    fn service_conformance_requires_matching_model_hashes() {
        let (mut f, _, _) = sample();
        f.environment = "production".into();
        f.manifest.label_dictionary_version = "synthetic-check".into();
        f.evidence.clause.quote_basis = None;
        let template = f.manifest.model_versions[0].clone();
        f.manifest.model_versions = ["a", "b"]
            .iter()
            .map(|family| {
                let mut model = template.clone();
                model.provider_family_label = format!("family-{family}");
                model.model_ref_hash = digest(format!("model-{family}").as_bytes());
                model
            })
            .collect();
        for record in &mut f.review_records {
            record["clause_sha256"] = json!(record_hash(&json!(f.evidence.clause)));
            for call in record["calls"].as_array_mut().unwrap() {
                let family = if call["model"]["provider_family_label"] == "mock-a" {
                    "a"
                } else {
                    "b"
                };
                call["model"]["provider_family_label"] = json!(format!("family-{family}"));
                call["model"]["model_ref_hash"] =
                    json!(digest(format!("model-{family}").as_bytes()));
            }
        }
        for decision in &mut f.review_decisions {
            decision["environment"] = json!("production");
            decision["provider_family_labels"] = json!(["family-a", "family-b"]);
        }
        fn rebind(f: &mut Frozen) {
            for decision in &mut f.review_decisions {
                let decision_id = decision["id"].as_str().unwrap().to_owned();
                let assertion = f
                    .evidence
                    .assertions
                    .iter()
                    .find(|a| a.review_decision_id.as_deref() == Some(decision_id.as_str()))
                    .unwrap();
                let assertion_hash = record_hash(&json!(assertion));
                let record = f
                    .review_records
                    .iter()
                    .find(|r| r["assertion_sha256"] == assertion_hash)
                    .unwrap();
                let hash = record_hash(record);
                decision["audit_log_sha256"] = json!(hash);
                f.decision_hashes.insert(decision_id, hash);
            }
            f.manifest.content_sha256 = digest(&f.canonical_bytes());
        }
        rebind(&mut f);
        assert_eq!(service_conformance(&f), Ok(()));

        for call_index in 0..3 {
            let mut changed = f.clone();
            changed.review_records[0]["calls"][call_index]["model"]["model_ref_hash"] =
                json!(digest(b"unrelated model"));
            rebind(&mut changed);
            assert!(view(&changed).is_ok());
            assert_eq!(verify_contents(&changed, Target::Service), Err(INVALID));
            assert_eq!(service_conformance(&changed), Err(INVALID));
        }

        // A hash listed for a different provider family does not match.
        let mut crossed = f.clone();
        crossed.review_records[0]["calls"][0]["model"]["model_ref_hash"] =
            json!(digest(b"model-b"));
        rebind(&mut crossed);
        assert_eq!(service_conformance(&crossed), Err(INVALID));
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
            build_release(
                Target::Test,
                f.evidence.clone(),
                c.clone(),
                &decisions,
                &f.review_records,
                0
            ),
            Err(INVALID)
        );
        c.template = f.template;
        c.template.exclusion = "unrelated".into();
        assert_eq!(
            build_release(
                Target::Test,
                f.evidence,
                c,
                &decisions,
                &f.review_records,
                0
            ),
            Err(INVALID)
        );
    }
}
