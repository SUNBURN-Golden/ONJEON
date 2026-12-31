//! The ledger survives account deletion. Restore always consults the live ledger.
use crate::{id, Backup, Error, Personal, Result, Session};
use onjeon_api_types::{DeletionJobResponse, DeletionStep};

const STEPS: [&str; 6] = [
    "source_files",
    "extracted_values",
    "index",
    "cache",
    "derived_results",
    "external_processing",
];
pub(crate) struct Job {
    pub(crate) rejected: u64,
    response: DeletionJobResponse,
}

impl Personal {
    pub fn backup(&self) -> Backup {
        Backup {
            records: self.records.clone(),
            ledger: self.ledger.clone(),
        }
    }
    pub fn restore(&mut self, mut backup: Backup) {
        // A different in-memory ledger cannot attest to deletions since backup.
        if !std::sync::Arc::ptr_eq(&self.ledger, &backup.ledger) {
            return;
        }
        backup
            .records
            .retain(|account, _| !self.deleted.contains_key(account));
        // Restoring stale data must not reactivate a withdrawn grant or its family data.
        for (account, records) in &mut backup.records {
            if let Some(current) = self.records.get(account) {
                records
                    .consents
                    .retain(|purpose, grant| current.consents.get(purpose) == Some(grant));
                records.withdrawals.clone_from(&current.withdrawals);
            } else {
                records.consents.clear();
            }
            if !records.consents.contains_key("family_history") {
                records.family.clear();
            }
        }
        self.records = backup.records;
    }
    pub fn start_deletion(&mut self, s: &Session) -> Result<DeletionJobResponse> {
        if let Some(job) = self.deleted.get(&s.0) {
            return Ok(job.response.clone());
        }
        self.read(s)?;
        let response = DeletionJobResponse {
            release_id: self.release.clone(),
            deletion_job_id: id("del")?,
            state: "running".into(),
            steps: STEPS
                .iter()
                .map(|step| DeletionStep {
                    step: step.to_string(),
                    state: "pending".into(),
                })
                .collect(),
        };
        self.deleted.insert(
            s.0.clone(),
            Job {
                rejected: 0,
                response: response.clone(),
            },
        );
        Ok(response)
    }
    pub fn deletion_job(&self, s: &Session, key: &str) -> Result<DeletionJobResponse> {
        self.deleted
            .get(&s.0)
            .filter(|j| j.response.deletion_job_id == key)
            .map(|j| j.response.clone())
            .ok_or(Error::Forbidden)
    }
    pub fn late_writes_rejected(&self, s: &Session) -> Result<u64> {
        self.deleted
            .get(&s.0)
            .map(|j| j.rejected)
            .ok_or(Error::Forbidden)
    }
    /// Idempotent worker, one ordered step per invocation. No retention-time assertion.
    pub fn delete_next(&mut self, s: &Session) -> Result<DeletionJobResponse> {
        let job = self.deleted.get_mut(&s.0).ok_or(Error::Forbidden)?;
        if let Some(step) = job
            .response
            .steps
            .iter_mut()
            .find(|step| step.state != "done")
        {
            if let Some(records) = self.records.get_mut(&s.0) {
                match step.step.as_str() {
                    // Uploaded bytes are dropped after extraction. There is no external processor,
                    // search index or shared cache in the isolated synthetic deployment.
                    "source_files" | "index" | "cache" | "external_processing" => {}
                    "extracted_values" => records.imports.clear(),
                    "derived_results" => {
                        self.records.remove(&s.0);
                    }
                    _ => return Err(Error::Unavailable),
                }
            }
            step.state = "done".into();
        }
        if job.response.steps.iter().all(|s| s.state == "done") {
            job.response.state = "local_steps_done".into()
        }
        Ok(job.response.clone())
    }
}
