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
