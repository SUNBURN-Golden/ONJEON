//! Internal interchange between knowledge, compiler and API processes. No provider content is sent to clients.
use crate::{
    Assertion, ClauseOccurrence, DocumentSegment, RawAsset, ReleaseManifest, Rule,
    SourceObservation, TermsEdition,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::BTreeMap;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct EvidenceSet {
    pub coverage: String,
    pub assertions: Vec<Assertion>,
    pub clause: ClauseOccurrence,
    pub segment: DocumentSegment,
    pub edition: TermsEdition,
    pub raw: RawAsset,
    pub observation: SourceObservation,
    pub nodes: BTreeMap<String, Value>,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Candidate {
    pub rule: Rule,
    pub inputs_from_outside_dsl: Vec<Value>,
    pub template: Template,
    pub engine_version: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Template {
    pub trigger: String,
    pub exclusion: String,
    pub amount_assertion: String,
    pub amount_krw: i64,
    pub source: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Frozen {
    pub environment: String,
    pub manifest: ReleaseManifest,
    pub evidence: EvidenceSet,
    pub rule_file: String,
    pub template: Template,
    pub capabilities: BTreeMap<String, bool>,
    pub decision_hashes: BTreeMap<String, String>,
    // Internal audit material stays off the public wire. Older snapshots may
    // still be read for replay but cannot pass service conformance.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub review_decisions: Vec<Value>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub review_records: Vec<Value>,
}

pub const RULE_PATH: &str = "rules/fixed-accident.json";

impl Frozen {
    // Notices and withdrawal govern serving. They never change the calculation snapshot.
    pub fn canonical_bytes(&self) -> Vec<u8> {
        let mut content = json!(self);
        for field in [
            "content_sha256",
            "withdrawn_at",
            "withdrawal_reason",
            "superseded_by",
        ] {
            content["manifest"].as_object_mut().unwrap().remove(field);
        }
        serde_json::to_vec(&content).expect("JSON-compatible release members")
    }

    pub fn chain(&self) -> crate::evidence_chain::EvidenceChain<'_> {
        use std::slice::from_ref;
        let e = &self.evidence;
        crate::evidence_chain::EvidenceChain {
            manifest: &self.manifest,
            coverage_id: &e.coverage,
            assertions: &e.assertions,
            clauses: from_ref(&e.clause),
            segments: from_ref(&e.segment),
            editions: from_ref(&e.edition),
            assets: from_ref(&e.raw),
            observations: from_ref(&e.observation),
            source_ids: from_ref(&e.observation.source_id),
        }
    }
}
impl EvidenceSet {
    /// The template must cite the very assertion used by the verified rule.
    pub fn explain_matches(&self, t: &Template, rule: &Rule) -> bool {
        use crate::{
            evidence_ref::assertion_ref_from_id, AmountForm, Criticality, EvidenceRole, MAX_KRW,
        };
        let e = self;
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

        value.normalized.as_ref().and_then(|v| v.as_i64()) == Some(t.amount_krw)
            && value.amount_form == Some(AmountForm::FixedKrw)
            && value.unit.as_deref() == Some("KRW")
            && (1..=MAX_KRW).contains(&t.amount_krw)
            && t.trigger == "accident"
            && t.exclusion == "excluded"
            && t.source == e.clause.id
            && e.nodes.get(&e.coverage)
                == Some(
                    &json!({"trigger":t.trigger,"exclusion":t.exclusion,"edition":e.edition.id}),
                )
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
    }
}
