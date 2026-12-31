use crate::{
    id,
    mapping::{identify, Fields},
    Error, Personal, Result, Session,
};
use onjeon_api_types::{
    ExtractedField, PolicyImportAccepted, PolicyImportConfirmRequest, PolicyImportConfirmed,
    PolicyImportDetail,
};
use onjeon_contracts::{evidence_ref::is_rfc3339, PolicyHoldingsStatus};
use sha2::{Digest, Sha256};

/// Password material remains in the request owner's buffer. No Debug or Serialize.
pub struct PdfPart<'a> {
    pub file: &'a [u8],
    pub password: &'a mut [u8],
}
impl Drop for PdfPart<'_> {
    fn drop(&mut self) {
        self.password.fill(0);
        std::hint::black_box(&self.password);
    }
}

pub trait DocumentReader {
    fn extract(&self, file: &[u8], password: &[u8]) -> Result<Vec<ExtractedField>>;
}
pub struct LocalReader;
impl DocumentReader for LocalReader {
    fn extract(&self, file: &[u8], password: &[u8]) -> Result<Vec<ExtractedField>> {
        use std::{
            io::Write,
            process::{Command, Stdio},
        };
        // Poppler's CLI accepts passwords only via argv. Fail closed instead.
        if !password.is_empty() {
            return Err(Error::Unavailable);
        }
        let mut worker = Command::new("python3")
            .args(["-I", "-B", "-c", include_str!("../docproc.py")])
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| Error::Unavailable)?;
        let sent = worker
            .stdin
            .take()
            .ok_or(Error::Unavailable)?
            .write_all(file);
        let output = worker.wait_with_output().map_err(|_| Error::Unavailable)?;
        if sent.is_err() || !output.status.success() {
            return Err(Error::Invalid);
        }
        serde_json::from_slice(&output.stdout).map_err(|_| Error::Invalid)
    }
}

#[derive(Clone)]
pub(crate) struct Import {
    pub profile: String,
    key: String,
    digest: [u8; 32],
    detail: PolicyImportDetail,
    pub contract: Option<String>,
    confirmed: Option<Fields>,
}

impl Personal {
    pub fn upload(
        &mut self,
        s: &Session,
        profile: &str,
        key: &str,
        part: PdfPart<'_>,
        reader: &dyn DocumentReader,
    ) -> Result<PolicyImportAccepted> {
        let release_id = self.release.clone();
        let records = self.write(s)?;
        records.require("document_processing")?;
        if !records.profiles.contains_key(profile) {
            return Err(Error::Forbidden);
        }
        if !part.file.starts_with(b"%PDF-")
            || part.file.len() > 4 * 1024 * 1024
            || key.is_empty()
            || key.len() > 128
            || !key
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
        {
            return Err(Error::Invalid);
        }
        let digest = Sha256::digest(part.file).into();
        if let Some(old) = records.imports.values().find(|i| i.key == key) {
            if old.digest != digest || old.profile != profile {
                return Err(Error::Conflict);
            }
            return Ok(PolicyImportAccepted {
                release_id,
                upload_id: old.detail.upload_id.clone(),
                state: old.detail.state.clone(),
            });
        }
        let extracted = reader.extract(part.file, part.password)?;
        drop(part);
        let fields: Fields = extracted
            .iter()
            .map(|f| (f.field.clone(), f.read_value.clone()))
            .collect();
        if fields.len() != extracted.len()
            || extracted.iter().any(|f| {
                !f.source_region.as_ref().is_some_and(|b| {
                    b.page >= 1
                        && [b.x0, b.y0, b.x1, b.y1]
                            .iter()
                            .all(|v| v.is_finite() && *v >= 0.0)
                        && b.x0 < b.x1
                        && b.y0 < b.y1
                })
            })
        {
            return Err(Error::Invalid);
        }
        let mapping = identify(&self.catalog, &fields)?;
        let upload_id = id("upload")?;
        let state = "awaiting_confirmation".to_owned();
        let detail = PolicyImportDetail {
            release_id: release_id.clone(),
            upload_id: upload_id.clone(),
            state: state.clone(),
            extracted,
            contract_version_match: Some(mapping.state),
            version_candidates: Some(mapping.candidates),
        };
        let records = self.write(s)?;
        records.require("document_processing")?;
        records
            .profiles
            .get_mut(profile)
            .ok_or(Error::Forbidden)?
            .policy_holdings_status = PolicyHoldingsStatus::PendingConfirmation;
        records.imports.insert(
            upload_id.clone(),
            Import {
                profile: profile.into(),
                key: key.into(),
                digest,
                detail,
                contract: None,
                confirmed: None,
            },
        );
        Ok(PolicyImportAccepted {
            release_id,
            upload_id,
            state,
        })
    }
    pub fn import_detail(&self, s: &Session, upload: &str) -> Result<PolicyImportDetail> {
        let records = self.read(s)?;
        records.require("document_processing")?;
        Ok(records
            .imports
            .get(upload)
            .ok_or(Error::Forbidden)?
            .detail
            .clone())
    }

    pub fn confirm(
        &mut self,
        s: &Session,
        upload: &str,
        request: PolicyImportConfirmRequest,
        now: &str,
    ) -> Result<PolicyImportConfirmed> {
        let release_id = self.release.clone();
        let records = self.write(s)?;
        records.require("document_processing")?;
        let original = records.imports.get(upload).ok_or(Error::Forbidden)?;
        let mut fields = Fields::new();
        for item in request.fields {
            let read = original
                .detail
                .extracted
                .iter()
                .find(|f| f.field == item.field)
                .ok_or(Error::Invalid)?;
            if item.edited != (item.confirmed_value != read.read_value)
                || fields.insert(item.field, item.confirmed_value).is_some()
            {
                return Err(Error::Invalid);
            }
        }
        if !is_rfc3339(now) || fields.len() != original.detail.extracted.len() {
            return Err(Error::Invalid);
        }
        if let Some(contract_id) = &original.contract {
            if original.confirmed.as_ref() != Some(&fields) {
                return Err(Error::Conflict);
            }
            return Ok(PolicyImportConfirmed {
                release_id,
                contract_id: contract_id.clone(),
            });
        }
        let profile = original.profile.clone();
        let mapping = identify(&self.catalog, &fields)?;
        let contract_id = id("contract")?;
        let snapshot = mapping.confirmed(&fields, &profile, upload, &contract_id, now)?;
        let (state, candidates) = (mapping.state, mapping.candidates);
        let records = self.write(s)?;
        records.require("document_processing")?;
        if let Some(snapshot) = snapshot {
            records.snapshots.insert(contract_id.clone(), snapshot);
        }
        let record = records.imports.get_mut(upload).ok_or(Error::Forbidden)?;
        record.contract = Some(contract_id.clone());
        record.confirmed = Some(fields);
        record.detail.state = "confirmed".into();
        record.detail.contract_version_match = Some(state);
        record.detail.version_candidates = Some(candidates);
        let pending = records
            .imports
            .values()
            .any(|i| i.profile == profile && i.contract.is_none());
        if !pending {
            records
                .profiles
                .get_mut(&profile)
                .ok_or(Error::Forbidden)?
                .policy_holdings_status = PolicyHoldingsStatus::Confirmed;
        }
        Ok(PolicyImportConfirmed {
            release_id,
            contract_id,
        })
    }
}
