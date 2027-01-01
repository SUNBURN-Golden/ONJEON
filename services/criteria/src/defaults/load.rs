//! Admit a complete delivery atomically. Raw responses live outside git.

use super::{CandidateFile, CandidateVersion, DefaultsError, DefaultsStore, Result};
use crate::k8;
use onjeon_contracts::{evidence_ref, AssertionOrigin};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{collections::BTreeSet, fs, path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    assets: Vec<Receipt>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Receipt {
    #[serde(rename = "ref")]
    reference: String,
    origin: AssertionOrigin,
    url: String,
    retrieved_at: String,
    http_status: u16,
    content_type: String,
    byte_length: u64,
    agency: String,
    statistic_table: String,
    reference_year: u16,
}

fn invalid(detail: &str) -> DefaultsError {
    DefaultsError::Shape(detail.into())
}

fn require_directory(path: &Path, missing: &str) -> Result<()> {
    let metadata = fs::symlink_metadata(path).map_err(|error| {
        if error.kind() == std::io::ErrorKind::NotFound {
            invalid(missing)
        } else {
            DefaultsError::Io(error)
        }
    })?;
    if !metadata.is_dir() {
        return Err(invalid("expected a directory, no symlinks"));
    }
    Ok(())
}

fn read_regular(path: &Path) -> Result<Vec<u8>> {
    if !fs::symlink_metadata(path)?.is_file() {
        return Err(invalid("expected a regular file, no symlinks"));
    }
    Ok(fs::read(path)?)
}

impl Receipt {
    fn verify(&self, archive: &Path) -> Result<()> {
        let host = self
            .url
            .strip_prefix("https://")
            .and_then(|rest| rest.split(['/', '?', '#']).next())
            .unwrap_or_default();
        if self.origin != AssertionOrigin::Pipeline
            || self.http_status != 200
            || self
                .url
                .chars()
                .any(|c| c.is_whitespace() || c.is_control())
            || host.split('.').any(|part| {
                part.is_empty() || !part.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
            })
            || !evidence_ref::is_rfc3339(&self.retrieved_at)
            || !(1900..=9999).contains(&self.reference_year)
            || [&self.agency, &self.statistic_table, &self.content_type]
                .iter()
                .any(|s| s.trim().is_empty())
        {
            return Err(invalid(
                "incomplete or invalid public-statistic acquisition record",
            ));
        }
        // Only resolve receipts whose reference matched a validated candidate source.
        let hash = self
            .reference
            .strip_prefix("raw:sha256:")
            .filter(|hash| {
                hash.len() == 64 && hash.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
            })
            .ok_or_else(|| invalid("invalid RawAsset reference"))?;
        let body = read_regular(&archive.join(format!("{hash}.raw")))?;
        if body.is_empty()
            || body.len() as u64 != self.byte_length
            || hash != format!("{:x}", Sha256::digest(&body))
        {
            return Err(invalid("empty or mismatched RawAsset response"));
        }
        Ok(())
    }
}

// Kept private to prevent accepting hash-shaped strings without verifying bytes.
pub(super) fn load_str(text: &str, store: &mut DefaultsStore) -> Result<String> {
    k8::check_value(&serde_json::from_str(text)?)?;
    let file: CandidateFile = serde_json::from_str(text)?;
    if file.versions.is_empty() {
        return Err(invalid("a candidate file needs at least one version"));
    }
    let id = file.candidate.id.clone();
    let mut staged = DefaultsStore::new();
    staged.insert_candidate(file.candidate)?;
    for version in file.versions {
        staged.insert_version(CandidateVersion::from_file(&id, version))?;
    }
    store.append(staged)?;
    Ok(id)
}

/// Load `candidates/*.json` and verify each source against the independently
/// stored `archive/manifest.json` and `archive/<digest>.raw`. The manifest must
/// cover exactly this delivery. No partial or empty store is returned on error.
pub fn load_dir(candidates: &Path, archive: &Path) -> Result<DefaultsStore> {
    require_directory(
        candidates,
        "no public-statistic candidate directory was delivered",
    )?;
    let mut paths = fs::read_dir(candidates)?
        .map(|entry| entry.map(|e| e.path()))
        .collect::<std::io::Result<Vec<_>>>()?;
    paths.sort();
    let mut store = DefaultsStore::new();
    for path in paths {
        if !path.extension().is_some_and(|ext| ext == "json") {
            return Err(invalid("candidate directory must contain only *.json"));
        }
        let bytes = read_regular(&path)?;
        let text = std::str::from_utf8(&bytes).map_err(|_| invalid("candidate is not UTF-8"))?;
        let id = load_str(text, &mut store)?;
        if path.file_stem().and_then(|s| s.to_str()) != id.strip_prefix("def:") {
            return Err(invalid("candidate slug does not match file name"));
        }
    }
    let mut required = BTreeSet::new();
    for version in store.versions() {
        if version.origin != AssertionOrigin::Pipeline {
            return Err(invalid("only pipeline editions can be delivered"));
        }
        required.extend(version.sources.iter().map(|source| source.ref_.as_str()));
    }
    if required.is_empty() {
        return Err(invalid("delivery contains no sourced editions"));
    }
    require_directory(archive, "missing RawAsset archive")?;
    let bytes = read_regular(&archive.join("manifest.json"))?;
    k8::check_value(&serde_json::from_slice(&bytes)?)?;
    let manifest: Manifest = serde_json::from_slice(&bytes)?;
    for receipt in manifest.assets {
        if !required.remove(receipt.reference.as_str()) {
            return Err(invalid("duplicate or unexpected RawAsset receipt"));
        }
        receipt.verify(archive)?;
    }
    if !required.is_empty() {
        return Err(invalid("missing RawAsset receipt"));
    }
    Ok(store)
}
