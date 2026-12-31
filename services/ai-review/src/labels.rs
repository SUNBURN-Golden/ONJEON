//! O03 label promotion, independent of the D-02 review process.
use onjeon_contracts::evidence_ref::{validate, ParsedRef};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;

pub const CANDIDATE: &[u8] = include_bytes!("../../../data/label-dictionary/candidate-v1.json");
pub const KINDS: [&str; 10] = [
    "보장 대상",
    "지급 사유",
    "제외",
    "면책",
    "감액",
    "한도",
    "갱신",
    "가입 제약",
    "담보 간 관계",
    "특약 종속",
];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Dictionary {
    version: String,
    status: String,
    change: String,
    kinds: Vec<Definition>,
    editions: Vec<Edition>,
    mappings: Vec<Mapping>,
    gaps: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Definition {
    kind: String,
    definition: String,
    include: String,
    exclude: String,
    basis: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Edition {
    system: String,
    revision: u32,
    effective_from: String,
    official_notice: String,
    raw_asset: Option<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Mapping {
    system: String,
    from_revision: u32,
    to_revision: u32,
    from_code: String,
    to_code: String,
    evidence: String,
}

/// The orchestrator supplies the data-policy owner's registered O03 record.
/// Candidate dictionaries and model output have no approval fields.
pub struct Approval<'a> {
    pub registered_decisions: &'a [String],
    pub version: &'a str,
    pub dictionary_sha256: &'a str,
    pub reviewer: &'a str,
    pub review_evidence: &'a str,
    pub approved: bool,
}

pub struct Code<'a> {
    pub system: &'a str,
    pub revision: u32,
    pub code: &'a str,
    pub target_revision: u32,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Block {
    Unregistered,
    Unapproved,
    Incomplete,
    UnknownMapping,
}

fn complete(d: &Dictionary) -> bool {
    !d.version.trim().is_empty()
        && !d.change.trim().is_empty()
        && !d.gaps.iter().any(|gap| gap.trim().is_empty())
        && d.kinds.len() == KINDS.len()
        && d.kinds
            .iter()
            .map(|k| k.kind.as_str())
            .collect::<BTreeSet<_>>()
            == BTreeSet::from(KINDS)
        && d.kinds.iter().all(|k| {
            [&k.definition, &k.include, &k.exclude, &k.basis]
                .iter()
                .all(|s| !s.trim().is_empty())
                && k.include != k.exclude
        })
}

pub fn candidate_complete(bytes: &[u8]) -> bool {
    serde_json::from_slice::<Dictionary>(bytes).is_ok_and(|d| complete(&d))
}

/// Check eligibility for the requested label and return the exact mapped code
/// if applicable. This never changes assertion review status or writes data.
pub fn promote(
    bytes: &[u8],
    approval: &Approval<'_>,
    kind: &str,
    code: Option<Code<'_>>,
) -> Result<Option<String>, Block> {
    if !approval.registered_decisions.iter().any(|d| d == "O03") {
        return Err(Block::Unregistered);
    }
    let d: Dictionary = serde_json::from_slice(bytes).map_err(|_| Block::Incomplete)?;
    if !approval.approved
        || approval.reviewer.trim().is_empty()
        || approval.review_evidence.trim().is_empty()
        || d.status != "approved"
        || d.version != approval.version
        || approval.dictionary_sha256 != format!("{:x}", Sha256::digest(bytes))
    {
        return Err(Block::Unapproved);
    }
    if !complete(&d) || !KINDS.contains(&kind) {
        return Err(Block::Incomplete);
    }
    let Some(code) = code else { return Ok(None) };
    if code.code.trim().is_empty() || code.system.trim().is_empty() {
        return Err(Block::UnknownMapping);
    }
    let raw = |s: &str| matches!(validate(s), Ok(ParsedRef::Raw(_)));
    for revision in [code.revision, code.target_revision] {
        let mut rows = d
            .editions
            .iter()
            .filter(|e| e.system == code.system && e.revision == revision);
        let edition = rows.next().ok_or(Block::UnknownMapping)?;
        if revision == 0
            || rows.next().is_some()
            || edition.official_notice.trim().is_empty()
            || !onjeon_contracts::evidence_ref::is_rfc3339(&format!(
                "{}T00:00:00Z",
                edition.effective_from
            ))
            || !edition.raw_asset.as_deref().is_some_and(raw)
        {
            return Err(Block::UnknownMapping);
        }
    }
    let mut matches = d.mappings.iter().filter(|m| {
        m.system == code.system
            && m.from_revision == code.revision
            && m.to_revision == code.target_revision
            && m.from_code == code.code
    });
    let mapping = matches.next().ok_or(Block::UnknownMapping)?;
    if matches.next().is_some() || mapping.to_code.trim().is_empty() || !raw(&mapping.evidence) {
        return Err(Block::UnknownMapping);
    }
    Ok(Some(mapping.to_code.clone()))
}
