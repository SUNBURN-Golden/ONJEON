use onjeon_contracts::evidence_chain::{BrokenEvidence, EvidenceChain};
use onjeon_contracts::evidence_ref::{
    assertion_id_from_ref, assertion_ref_from_id, registry_observation_ref, validate, ParsedRef,
};
use onjeon_contracts::*;
use onjeon_rules_engine::Rule as EngineRule;
use serde_json::json;

macro_rules! fixture {
    ($name:literal) => {
        serde_json::from_str(include_str!(concat!(
            "../codegen/tests/fixtures/",
            $name,
            ".fixture.json"
        )))
        .unwrap()
    };
}

const ASSERTION: &str = "assertion:01ARZ3NDEKTSV4RRFFQ69G5FAV";
const CLAIM: &str = "a:01ARZ3NDEKTSV4RRFFQ69G5FAV";
const REALIZES: &str = "a:01H8XGJWBWBAQ4Z4RN3XPQ3BDY";
const RULE_PATH: &str = "rules/fixture-rule-001.json";

struct Records {
    manifest: ReleaseManifest,
    coverage: String,
    assertions: Vec<Assertion>,
    clauses: Vec<ClauseOccurrence>,
    segments: Vec<DocumentSegment>,
    editions: Vec<TermsEdition>,
    assets: Vec<RawAsset>,
    observations: Vec<SourceObservation>,
    source_ids: Vec<String>,
    rule: Rule,
}

impl Records {
    // Simulate approval and a pinned release for synthetic input in memory.
    fn new() -> Self {
        let mut manifest: ReleaseManifest = fixture!("ReleaseManifest");
        let mut claim: Assertion = fixture!("Assertion.relation");
        let mut clause: ClauseOccurrence = fixture!("ClauseOccurrence");
        let mut segment: DocumentSegment = fixture!("DocumentSegment");
        let mut edition: TermsEdition = fixture!("TermsEdition");
        let asset: RawAsset = fixture!("RawAsset");
        let observation: SourceObservation = fixture!("SourceObservation");
        let mut rule: Rule = fixture!("Rule");

        claim.origin = AssertionOrigin::Pipeline;
        claim.review_status = ReviewStatus::Accepted;
        claim.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAV".into());
        let mut realizes = claim.clone();
        realizes.id = REALIZES.into();
        realizes.subject = segment.id.clone();
        realizes.predicate = "realizes".into();
        realizes.object = Some(edition.id.clone());
        realizes.evidence = vec![EvidenceLink {
            ref_: segment.id.clone(),
            role: EvidenceRole::Observation,
        }];
        manifest
            .members
            .assertions
            .push(realizes.id.clone().try_into().unwrap());
        manifest.engine_version = onjeon_rules_engine::ENGINE_VERSION.into();
        clause.origin = AssertionOrigin::Pipeline;
        clause.review_status = ReviewStatus::Accepted;
        clause.hold_reason = None;
        segment.origin = AssertionOrigin::Pipeline;
        edition.edition_status = "confirmed".into();
        // A rule may cite the clause directly or through the assertion record.
        rule.release_id = Some(manifest.release_id.clone());
        rule.publication_state = PublicationState::Released;
        rule.example_kind = None;
        let mut records = Self {
            manifest,
            coverage: claim.subject.clone(),
            assertions: vec![claim, realizes],
            clauses: vec![clause],
            segments: vec![segment],
            editions: vec![edition],
            assets: vec![asset],
            source_ids: vec![observation.source_id.clone()],
            observations: vec![observation],
            rule,
        };
        records.pin_rule();
        records
    }

    fn rule_file(&self) -> String {
        serde_json::to_string_pretty(&self.rule).unwrap() + "\n"
    }

    fn pin_rule(&mut self) {
        let (sha256, _) = EngineRule::file_hashes(self.rule_file().as_bytes()).unwrap();
        self.manifest.rule_files.insert(RULE_PATH.into(), sha256);
    }

    fn evaluate(&self) -> EvaluationResult {
        let loaded = EngineRule::from_json_str(&self.rule_file()).unwrap();
        let engine_result = loaded.evaluate(&json!({"pay": true})).unwrap();
        serde_json::from_value(serde_json::to_value(engine_result).unwrap()).unwrap()
    }

    fn verify(&self, result: &EvaluationResult) -> Result<(), BrokenEvidence> {
        self.verify_file(result, RULE_PATH, &self.rule_file())
    }

    fn verify_file(
        &self,
        result: &EvaluationResult,
        path: &str,
        file: &str,
    ) -> Result<(), BrokenEvidence> {
        EvidenceChain {
            manifest: &self.manifest,
            coverage_id: &self.coverage,
            assertions: &self.assertions,
            clauses: &self.clauses,
            segments: &self.segments,
            editions: &self.editions,
            assets: &self.assets,
            observations: &self.observations,
            source_ids: &self.source_ids,
        }
        .verify_evaluation(result, path, file.as_bytes(), EngineRule::file_hashes)
    }
}

#[test]
fn assertion_namespaces_join_by_exact_ulid() {
    assert_eq!(assertion_id_from_ref(ASSERTION).unwrap(), CLAIM);
    assert_eq!(assertion_ref_from_id(CLAIM).unwrap(), ASSERTION);
    for bad in [
        CLAIM,
        "assertion:01arz3ndektsv4rrffq69g5fav",
        "assertion:01ARZ3NDEKTSV4RRFFQ69G5FAI",
        "assertion:",
        "assertion:a:01ARZ3NDEKTSV4RRFFQ69G5FAV",
    ] {
        assert!(assertion_id_from_ref(bad).is_err(), "{bad}");
    }
    for bad in [ASSERTION, "a:", "a:01ARZ3NDEKTSV4RRFFQ69G5FAV "] {
        assert!(assertion_ref_from_id(bad).is_err(), "{bad}");
    }
}

#[test]
fn evaluation_joins_both_reference_forms_to_a_pinned_source() {
    let mut records = Records::new();
    let result = records.evaluate();
    assert_eq!(result.trace[0].evidence_ref.as_deref(), Some(ASSERTION));
    assert_eq!(
        result.trace[1].evidence_ref.as_deref(),
        Some(records.clauses[0].id.as_str())
    );
    assert!(checks::check_evaluation_result(&result).is_empty());
    records.verify(&result).unwrap();

    // A view may carry the optional coordinates in a clause ref. They must
    // match the immutable clause's stored coordinates.
    records.assertions[0].evidence[0]
        .ref_
        .push_str("@12.5,24,38,11");
    let cited = records.assertions[0].evidence[0].ref_.clone();
    records.rule.evidence_refs[1] = cited.clone();
    records
        .rule
        .trace_evidence_refs
        .as_mut()
        .unwrap()
        .insert("amount".into(), cited);
    records.pin_rule();
    records.verify(&records.evaluate()).unwrap();
    records.clauses[0].bbox[2] += 1.0;
    assert_eq!(
        records.verify(&records.evaluate()).unwrap_err().step,
        "assertion → clause"
    );
}

#[test]
fn evaluation_requires_an_accepted_clause_even_for_an_approved_assertion() {
    let mut records = Records::new();
    let evaluation = records.evaluate();
    records.verify(&evaluation).unwrap();
    for status in [
        ReviewStatus::Hold,
        ReviewStatus::Rejected,
        ReviewStatus::Pending,
    ] {
        records.clauses[0].review_status = status;
        assert_eq!(
            records.verify(&evaluation).unwrap_err().step,
            "assertion → clause"
        );
    }
}

#[test]
fn evaluation_rejects_tampered_rule_and_trace_identity() {
    let records = Records::new();
    let evaluation = records.evaluate();
    let mut different_rule = Records::new();
    different_rule.rule.amount = json!({"krw": 123});
    let replacement_eval = different_rule.evaluate();
    assert_eq!(
        different_rule.verify(&replacement_eval).unwrap_err().step,
        "release → rule file"
    );
    different_rule.pin_rule();
    different_rule.verify(&replacement_eval).unwrap();
    assert_eq!(
        different_rule.verify(&evaluation).unwrap_err().step,
        "evaluation → rule"
    );
    let mut another_release = Records::new();
    another_release.manifest.release_id = "rel:20261002-1".into();
    assert_eq!(
        another_release.verify(&evaluation).unwrap_err().step,
        "evaluation → rule"
    );

    let mut wrong_trace = evaluation.clone();
    wrong_trace.trace[0].evidence_ref = None;
    assert_eq!(
        records.verify(&wrong_trace).unwrap_err().step,
        "trace → rule"
    );
    wrong_trace.trace[0].evidence_ref = Some(records.clauses[0].id.clone());
    assert_eq!(
        records.verify(&wrong_trace).unwrap_err().step,
        "trace → rule"
    );
    wrong_trace.trace[0].evidence_ref = Some("local-id".into());
    assert_eq!(
        records.verify(&wrong_trace).unwrap_err().step,
        "evaluation evidence"
    );
    wrong_trace.trace[0].evidence_ref = Some("assertion:01BX5ZZKBKACTAV9WEVGEMMVRY".into());
    assert_eq!(
        records.verify(&wrong_trace).unwrap_err().step,
        "evaluation evidence"
    );
}

#[test]
fn release_pins_original_bytes_at_the_selected_rule_path() {
    let records = Records::new();
    let result = records.evaluate();
    let path_hash = &records.manifest.rule_files[RULE_PATH];
    assert_ne!(path_hash, &result.rule_content_hash);
    let file = records.rule_file();
    assert_eq!(
        records
            .verify_file(&result, "rules/missing.json", &file)
            .unwrap_err()
            .step,
        "release → rule file"
    );
    assert_eq!(
        records
            .verify_file(&result, RULE_PATH, file.trim_end())
            .unwrap_err()
            .step,
        "release → rule file"
    );
    let duplicate = file.replacen('{', "{\"rule_id\":\"fixture-rule-001\",", 1);
    assert_eq!(
        records
            .verify_file(&result, RULE_PATH, &duplicate)
            .unwrap_err()
            .step,
        "rule file → rule"
    );
}

#[test]
fn unrelated_confirmed_edition_cannot_support_coverage() {
    let mut r = Records::new();
    let other = "ted:01ARZ3NDEKTSV4RRFFQ69G5FAV";
    assert_ne!(r.editions[0].id, other);
    r.editions[0].id = other.into();
    r.assertions[1].object = Some(other.into());
    r.manifest.members.terms_editions[0] = other.to_string().try_into().unwrap();
    assert_eq!(
        r.verify(&r.evaluate()).unwrap_err().step,
        "segment → terms edition"
    );
}

#[test]
fn only_realizations_current_in_the_frozen_release_support_a_segment() {
    let mut records = Records::new();
    let evaluation = records.evaluate();
    let mut other_segment = records.segments[0].clone();
    other_segment.id = "seg:0123456789ab:p15-17:terms:seg-1.0".into();
    other_segment.page_from = 15;
    other_segment.page_to = 17;
    let mut other_realizes = records.assertions[1].clone();
    other_realizes.id = "a:01ARZ3NDEKTSV4RRFFQ69G5FAW".into();
    other_realizes.subject = other_segment.id.clone();
    other_realizes.evidence[0].ref_ = other_segment.id.clone();
    records
        .manifest
        .members
        .segments
        .push(other_segment.id.clone().try_into().unwrap());
    records.segments.push(other_segment);
    records
        .manifest
        .members
        .assertions
        .push(other_realizes.id.clone().try_into().unwrap());
    records.assertions.push(other_realizes);

    let mut correction = records.assertions[1].clone();
    correction.id = "a:01ARZ3NDEKTSV4RRFFQ69G5FAX".into();
    correction.supersedes = Some(REALIZES.into());
    correction.correction_reason = Some(CorrectionReason::ErrorCorrection);
    correction.review_status = ReviewStatus::Rejected;
    correction.review_decision_id = None;
    records.assertions.push(correction.clone());

    // Historical replay only sees the approvals and corrections frozen in that release.
    records.verify(&evaluation).unwrap();
    records
        .manifest
        .members
        .assertions
        .push(correction.id.try_into().unwrap());
    assert_eq!(
        records.verify(&evaluation).unwrap_err().step,
        "segment → terms edition"
    );

    let replacement = records.assertions.last_mut().unwrap();
    replacement.review_status = ReviewStatus::Accepted;
    replacement.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAX".into());
    records.verify(&evaluation).unwrap();
}

#[test]
fn superseded_coverage_claims_cannot_supply_rule_basis() {
    let mut records = Records::new();
    let mut replacement = records.assertions[0].clone();
    replacement.id = "a:01ARZ3NDEKTSV4RRFFQ69G5FAX".into();
    replacement.supersedes = Some(CLAIM.into());
    replacement.correction_reason = Some(CorrectionReason::ErrorCorrection);
    records
        .manifest
        .members
        .assertions
        .push(replacement.id.clone().try_into().unwrap());
    records.assertions.push(replacement);
    assert_eq!(
        records.verify(&records.evaluate()).unwrap_err().step,
        "rule → assertion"
    );
}

#[test]
fn observations_join_flat_collector_keys_to_the_checked_in_registry() {
    let ids: Vec<_> = include_str!("../../../data/registry/sources.csv")
        .lines()
        .skip(1)
        .map(|line| line.split_once(',').unwrap().0.to_owned())
        .collect();
    let mut records = Records::new();
    for id in &ids {
        let obs = &records.observations[0];
        let reference = registry_observation_ref(id, &obs.observed_at, &obs.sha256).unwrap();
        let ParsedRef::Observation(parts) = validate(&reference).unwrap() else {
            panic!("expected observation ref: {reference}");
        };
        assert_eq!(parts.registry_source_id(), Some(id.as_str()));
    }
    assert!(ids.iter().any(|id| id == "klia_member"));
    records.source_ids = ids;
    let obs = &mut records.observations[0];
    obs.source_id = "klia_member".into();
    obs.id = registry_observation_ref(&obs.source_id, &obs.observed_at, &obs.sha256).unwrap();
    records.assets[0].observation_refs[0] = obs.id.clone();
    let result = records.evaluate();
    records.verify(&result).unwrap();

    // A different existing source and namespace lookalikes cannot claim this observation.
    records.observations[0].source_id = "klia_home".into();
    assert_eq!(
        records.verify(&result).unwrap_err().step,
        "observation → source"
    );
    records.observations[0].source_id = "klia_member".into();
    let valid_id = records.observations[0].id.clone();
    for id in [
        valid_id.replace("/1/", "/2/"),
        valid_id.replace("src:registry/", "src:other/"),
    ] {
        records.observations[0].id = id.clone();
        records.assets[0].observation_refs[0] = id;
        assert_eq!(
            records.verify(&result).unwrap_err().step,
            "observation → source"
        );
    }

    for bad in [
        "",
        "KLIA_member",
        "src:registry/klia_member/1",
        "klia/member",
    ] {
        let obs = &records.observations[0];
        assert!(registry_observation_ref(bad, &obs.observed_at, &obs.sha256).is_err());
    }
}

type BreakLink = fn(&mut Records);

#[test]
fn every_missing_or_inconsistent_hop_fails_closed() {
    let cuts: &[(&str, BreakLink)] = &[
        ("rule → assertion", |r| {
            r.assertions[0].id = REALIZES.into()
        }),
        ("rule → assertion", |r| {
            r.manifest
                .members
                .assertions
                .retain(|id| id.as_str() != CLAIM)
        }),
        ("rule → assertion", |r| {
            r.assertions[0].review_decision_id = None
        }),
        ("rule → assertion", |r| {
            r.assertions[0].origin = AssertionOrigin::Fixture
        }),
        ("rule → assertion", |r| r.coverage = "cov:other".into()),
        ("rule → assertion", |r| {
            r.assertions.push(r.assertions[0].clone())
        }),
        ("assertion → basis", |r| {
            r.assertions[0].evidence[0].role = EvidenceRole::CrossCheck
        }),
        ("assertion → clause", |r| r.clauses.clear()),
        ("assertion → clause", |r| {
            r.manifest.members.clauses.clear()
        }),
        ("assertion → clause", |r| r.clauses[0].page = 13),
        ("assertion → clause", |r| r.clauses[0].quote.clear()),
        ("assertion → clause", |r| r.clauses[0].bbox[2] = 0.0),
        ("assertion → clause", |r| {
            r.clauses[0].extraction_edition = "docproc-text@other".into()
        }),
        ("clause → segment", |r| {
            r.manifest.members.segments.clear()
        }),
        ("clause → segment", |r| {
            r.segments[0].boundary = "unconfirmed".into()
        }),
        ("clause → segment", |r| {
            r.clauses[0].segment_id = "seg:other".into()
        }),
        ("segment → terms edition", |r| {
            r.assertions[1].review_status = ReviewStatus::Pending
        }),
        ("segment → terms edition", |r| {
            r.manifest.members.terms_editions.clear()
        }),
        ("segment → terms edition", |r| r.editions[0].parts.clear()),
        ("segment → terms edition", |r| {
            r.editions[0].edition_status = "identity_unconfirmed".into()
        }),
        ("segment → raw asset", |r| {
            r.manifest.members.raw_assets.clear()
        }),
        ("segment → raw asset", |r| {
            r.assets[0].sha256 = "a".repeat(64)
        }),
        ("segment → raw asset", |r| {
            r.assets[0].object_key = "objects/pointer".into()
        }),
        ("segment → raw asset", |r| {
            r.assets[0].observation_refs.clear()
        }),
        ("raw asset → observation", |r| r.observations.clear()),
        ("raw asset → observation", |r| {
            r.observations[0].observed_at = "2026-10-01T08:00:00Z".into()
        }),
        ("raw asset → observation", |r| {
            r.observations[0].bytes += 1
        }),
        ("observation → source", |r| r.source_ids.clear()),
        ("observation → source", |r| {
            r.observations[0].url = "fixture".into()
        }),
    ];
    for (step, cut) in cuts {
        let mut records = Records::new();
        let evaluation = records.evaluate();
        cut(&mut records);
        assert_eq!(records.verify(&evaluation).unwrap_err().step, *step);
    }
}

#[test]
fn direct_clauses_require_in_scope_basis_and_legacy_ids_are_ineligible() {
    let mut records = Records::new();
    records.rule.evidence_refs.remove(0);
    records
        .rule
        .trace_evidence_refs
        .as_mut()
        .unwrap()
        .remove("eligibility");
    records.pin_rule();
    let evaluation = records.evaluate();
    records.verify(&evaluation).unwrap();
    records.assertions[0].evidence[0].role = EvidenceRole::CrossCheck;
    assert_eq!(
        records.verify(&evaluation).unwrap_err().step,
        "rule → assertion basis"
    );
    records.rule.trace_evidence_refs = None;
    records.rule.evidence_refs = vec!["legacy-fixture#local".into()];
    records.pin_rule();
    let evaluation = records.evaluate();
    assert_eq!(
        records.verify(&evaluation).unwrap_err().step,
        "evaluation evidence"
    );
    let mut legacy = evaluation;
    legacy.release_id = None;
    legacy.publication_state = None;
    assert!(checks::check_evaluation_result(&legacy).is_empty());
    assert_eq!(
        records.verify(&legacy).unwrap_err().step,
        "evaluation → rule"
    );
}
