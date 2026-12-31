//! Join the executed rule to its source in one pinned release. The caller supplies
//! the original rule file, the DSL loader's hashing function, and records from the
//! verified release and archive indexes. This check does not read storage.

use std::{collections::BTreeSet, fmt};

use crate::checks::{check_assertion, check_evaluation_evidence};
use crate::evidence_ref::{
    assertion_id_from_ref, is_hex, is_ulid, validate, ClauseParts, ParsedRef,
};
use crate::{
    Assertion, AssertionOrigin, ClauseOccurrence, Criticality, DocRole, DocumentSegment,
    EvaluationResult, EvidenceRole, PublicationState, RawAsset, ReleaseManifest, ReviewStatus,
    Rule, SourceObservation, TermsEdition, ValueState,
};

pub struct EvidenceChain<'a> {
    pub manifest: &'a ReleaseManifest,
    pub coverage_id: &'a str,
    pub assertions: &'a [Assertion],
    pub clauses: &'a [ClauseOccurrence],
    pub segments: &'a [DocumentSegment],
    pub editions: &'a [TermsEdition],
    pub assets: &'a [RawAsset],
    pub observations: &'a [SourceObservation],
    pub source_ids: &'a [String],
}

#[derive(Debug, Eq, PartialEq)]
pub struct BrokenEvidence {
    pub step: &'static str,
    pub reference: String,
}

impl fmt::Display for BrokenEvidence {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.step, self.reference)
    }
}

impl std::error::Error for BrokenEvidence {}

fn broken(step: &'static str, reference: &str) -> BrokenEvidence {
    BrokenEvidence {
        step,
        reference: reference.to_owned(),
    }
}

// A duplicated key must not silently select the first record.
fn unique<T>(rows: impl Iterator<Item = T>) -> Option<T> {
    let mut rows = rows;
    let first = rows.next()?;
    rows.next().is_none().then_some(first)
}

fn allowed_assertion(a: &Assertion) -> bool {
    a.id.strip_prefix("a:").is_some_and(is_ulid)
        && a.review_status == ReviewStatus::Accepted
        && matches!(a.value_state, ValueState::Observed | ValueState::Derived)
        && a.review_decision_id
            .as_deref()
            .and_then(|id| id.strip_prefix("rd:"))
            .is_some_and(is_ulid)
        && check_assertion(a).is_empty()
}

fn coordinates_match(clause: &ClauseOccurrence, parts: &ClauseParts) -> bool {
    let &[x, y, right, bottom] = clause.bbox.as_slice() else {
        return false;
    };
    if clause.coordinate_system != "pdf-points-top-left-xmin-ymin-xmax-ymax"
        || !clause.bbox.iter().all(|v| v.is_finite() && *v >= 0.0)
        || x >= right
        || y >= bottom
    {
        return false;
    }
    parts.bbox.as_ref().is_none_or(|bbox| {
        let [Ok(left), Ok(top), Ok(width), Ok(height)] = bbox.each_ref().map(|s| s.parse::<f64>())
        else {
            return false;
        };
        left == x
            && top == y
            && (left + width - right).abs() <= f64::EPSILON * right.max(1.0)
            && (top + height - bottom).abs() <= f64::EPSILON * bottom.max(1.0)
    })
}

impl EvidenceChain<'_> {
    fn current_approvals(&self) -> Vec<&Assertion> {
        let members: BTreeSet<_> = self
            .manifest
            .members
            .assertions
            .iter()
            .map(|value| value.as_str())
            .collect();
        let mut seen = BTreeSet::new();
        let mut duplicates = BTreeSet::new();
        let mut superseded = BTreeSet::new();
        for a in self
            .assertions
            .iter()
            .filter(|a| members.contains(a.id.as_str()))
        {
            if !seen.insert(a.id.as_str()) {
                duplicates.insert(a.id.as_str());
            }
            superseded.extend(a.supersedes.as_deref());
        }
        self.assertions
            .iter()
            .filter(|a| {
                members.contains(a.id.as_str())
                    && !superseded.contains(a.id.as_str())
                    && allowed_assertion(a)
                    && !duplicates.contains(a.id.as_str())
            })
            .collect()
    }

    /// Verify the exact file selected for this coverage and every rule ref. The
    /// DSL loader computes (file SHA-256, canonical content SHA-256) from the same
    /// input bytes. The Rust DSL exposes this as `Rule::file_hashes`.
    pub fn verify_evaluation<E: fmt::Display>(
        &self,
        result: &EvaluationResult,
        rule_path: &str,
        rule_bytes: &[u8],
        file_hashes: impl FnOnce(&[u8]) -> Result<(String, String), E>,
    ) -> Result<(), BrokenEvidence> {
        let pinned_hash = self
            .manifest
            .rule_files
            .get(rule_path)
            .ok_or_else(|| broken("release → rule file", rule_path))?;
        let (file_hash, content_hash) =
            file_hashes(rule_bytes).map_err(|err| broken("rule file → rule", &err.to_string()))?;
        if file_hash != *pinned_hash || !is_hex(&file_hash, 64, 64) {
            return Err(broken("release → rule file", rule_path));
        }
        let rule: Rule = serde_json::from_slice(rule_bytes)
            .map_err(|err| broken("rule file → rule", &err.to_string()))?;
        let release = Some(self.manifest.release_id.as_str());
        if result.release_id.as_deref() != release
            || rule.release_id.as_deref() != release
            || rule.publication_state != PublicationState::Released
            || result.publication_state != Some(PublicationState::Released)
            || result.engine_version.as_str() != self.manifest.engine_version
            || !self
                .manifest
                .rule_schema_versions
                .contains(&rule.schema_version)
            || result.schema_version.as_str() != rule.schema_version
            || result.rule_id.as_str() != rule.rule_id
            || result.rule_version.as_str() != rule.rule_version
            || result.rule_content_hash != content_hash
            || !is_hex(&content_hash, 64, 64)
            || result.evidence_refs != rule.evidence_refs
        {
            return Err(broken("evaluation → rule", &result.rule_id));
        }
        if let Some(violation) = check_evaluation_evidence(result).first() {
            return Err(broken("evaluation evidence", &violation.message));
        }
        for entry in &result.trace {
            let expected = rule
                .trace_evidence_refs
                .as_ref()
                .and_then(|refs| refs.get(&entry.path));
            if entry.evidence_ref.as_ref() != expected {
                return Err(broken("trace → rule", &entry.path));
            }
        }

        self.verify_basis(&rule)
    }

    /// Check the same release joins before displaying a coverage fact without an evaluation.
    pub fn verify_basis(&self, rule: &Rule) -> Result<(), BrokenEvidence> {
        if rule.evidence_refs.is_empty() {
            return Err(broken("rule → basis", &rule.rule_id));
        }
        let approvals = self.current_approvals();
        let claims = || {
            approvals
                .iter()
                .filter(|a| a.subject == self.coverage_id && a.criticality == Criticality::C0)
        };
        for reference in &rule.evidence_refs {
            match validate(reference) {
                Ok(ParsedRef::Assertion(_)) => {
                    let id = assertion_id_from_ref(reference).expect("validated assertion ref");
                    let claim = claims()
                        .find(|a| a.id == id)
                        .ok_or_else(|| broken("rule → assertion", reference))?;
                    let mut basis = claim
                        .evidence
                        .iter()
                        .filter(|link| link.role == EvidenceRole::Basis)
                        .peekable();
                    if basis.peek().is_none() {
                        return Err(broken("assertion → basis", &id));
                    }
                    for link in basis {
                        self.verify_clause(&link.ref_, &approvals)?;
                    }
                }
                Ok(ParsedRef::Clause(_)) => {
                    if !claims().any(|a| {
                        a.evidence
                            .iter()
                            .any(|link| link.role == EvidenceRole::Basis && link.ref_ == *reference)
                    }) {
                        return Err(broken("rule → assertion basis", reference));
                    }
                    self.verify_clause(reference, &approvals)?;
                }
                _ => return Err(broken("rule evidence kind", reference)),
            }
        }
        Ok(())
    }

    fn verify_clause(
        &self,
        reference: &str,
        approvals: &[&Assertion],
    ) -> Result<(), BrokenEvidence> {
        let Ok(ParsedRef::Clause(parts)) = validate(reference) else {
            return Err(broken("assertion → clause", reference));
        };
        let mut key = parts.clone();
        key.bbox = None;
        let id = ParsedRef::Clause(key).to_string();
        let members = &self.manifest.members;
        let clause = unique(self.clauses.iter().filter(|c| c.id == id))
            .filter(|c| {
                members.clauses.iter().any(|member| member.as_str() == id)
                    && c.origin == AssertionOrigin::Pipeline
                    && c.review_status == ReviewStatus::Accepted
                    && !c.quote.trim().is_empty()
                    && !c.clause_path.trim().is_empty()
                    && c.page == i64::from(parts.page)
                    && c.extraction_edition
                        == format!("{}@{}", parts.extractor, parts.extractor_ver)
                    && coordinates_match(c, &parts)
            })
            .ok_or_else(|| broken("assertion → clause", reference))?;

        let segment_id = parts.segment.to_string();
        let segment = unique(self.segments.iter().filter(|s| s.id == segment_id))
            .filter(|s| {
                members
                    .segments
                    .iter()
                    .any(|member| member.as_str() == s.id)
                    && clause.segment_id == s.id
                    && clause.raw_asset_id == s.raw_asset_id
                    && s.origin == AssertionOrigin::Pipeline
                    && s.boundary == "confirmed"
                    && s.doc_role.as_str() == parts.segment.doc_role
                    && s.seg_rule_ver == parts.segment.seg_rule_ver
                    && s.page_from == i64::from(parts.segment.page_from)
                    && s.page_to == i64::from(parts.segment.page_to)
            })
            .ok_or_else(|| broken("clause → segment", &segment_id))?;

        self.verify_edition(segment, approvals)?;

        let raw_id = &segment.raw_asset_id;
        let Ok(ParsedRef::Raw(sha)) = validate(raw_id) else {
            return Err(broken("segment → raw asset", raw_id));
        };
        let raw = unique(self.assets.iter().filter(|a| a.id == *raw_id))
            .filter(|a| {
                members
                    .raw_assets
                    .iter()
                    .any(|member| member.as_str() == raw_id)
                    && sha == a.sha256
                    && sha.starts_with(&parts.segment.raw_sha)
                    && a.bytes > 0
                    && a.object_key
                        == format!("objects/sha256/{}/{}/{}", &sha[..2], &sha[2..4], sha)
                    && !a.observation_refs.is_empty()
            })
            .ok_or_else(|| broken("segment → raw asset", raw_id))?;
        for id in &raw.observation_refs {
            self.verify_observation(raw, id)?;
        }
        Ok(())
    }

    fn verify_edition(
        &self,
        segment: &DocumentSegment,
        approvals: &[&Assertion],
    ) -> Result<(), BrokenEvidence> {
        let fail = || broken("segment → terms edition", &segment.id);
        segment
            .fingerprint
            .as_ref()
            .filter(|f| !f.rule.trim().is_empty() && is_hex(&f.sha256, 64, 64))
            .ok_or_else(fail)?;
        let is_realization = |a: &&Assertion| {
            a.subject == segment.id
                && a.predicate == "realizes"
                && a.evidence
                    .iter()
                    .any(|link| link.role == EvidenceRole::Observation && link.ref_ == segment.id)
        };
        // The release pins the confirmed status from the edition checker, including
        // reviewer decisions that can establish identity across different fingerprints.
        if !matches!(
            segment.doc_role,
            DocRole::Terms | DocRole::RiderTerms | DocRole::Annex
        ) || !approvals
            .iter()
            .copied()
            .filter(is_realization)
            .filter_map(|a| a.object.as_deref())
            .any(|id| {
                matches!(validate(id), Ok(ParsedRef::Edition(_)))
                    && self
                        .coverage_id
                        .strip_prefix("cov:")
                        .and_then(|s| s.split_once('/'))
                        .is_some_and(|(edition, key)| edition == id && !key.is_empty())
                    && self
                        .manifest
                        .members
                        .terms_editions
                        .iter()
                        .any(|member| member.as_str() == id)
                    && unique(self.editions.iter().filter(|e| e.id == id))
                        .is_some_and(|e| e.edition_status == "confirmed" && !e.parts.is_empty())
            })
        {
            return Err(fail());
        }
        Ok(())
    }

    fn verify_observation(&self, raw: &RawAsset, id: &str) -> Result<(), BrokenEvidence> {
        let Ok(ParsedRef::Observation(parts)) = validate(id) else {
            return Err(broken("raw asset → observation", id));
        };
        let observation = unique(self.observations.iter().filter(|o| o.id == id))
            .filter(|o| {
                o.raw_asset_id == raw.id
                    && o.sha256 == raw.sha256
                    && o.bytes == raw.bytes
                    && o.observed_at == parts.observed_at
                    && raw.sha256.starts_with(&parts.sha16)
                    && !o.content_type.trim().is_empty()
            })
            .ok_or_else(|| broken("raw asset → observation", id))?;
        if parts.registry_source_id() != Some(observation.source_id.as_str())
            || !self.source_ids.contains(&observation.source_id)
            || !observation
                .url
                .strip_prefix("https://")
                .or_else(|| observation.url.strip_prefix("http://"))
                .is_some_and(|url| {
                    !url.starts_with('/') && !url.is_empty() && !url.contains(char::is_whitespace)
                })
        {
            return Err(broken("observation → source", &observation.source_id));
        }
        Ok(())
    }
}
