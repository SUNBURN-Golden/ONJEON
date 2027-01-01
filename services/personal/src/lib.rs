//! Local private service. Account capabilities come from the trusted transport,
//! never from a request body. The store and its deletion ledger are separate.
use onjeon_api_types::{
    ConsentResponse, FamilyHistoryItem, MeResponse, ProfileCreateRequest, ProfileResponse,
};
use onjeon_contracts::{ContractSnapshot, PolicyHoldingsStatus};
use onjeon_twin_runtime::contract_twin::{contract_twin, release_id_valid};
use std::collections::BTreeMap;

pub mod boundary;
mod consent;
mod deletion;
mod export;
mod family_history;
mod import;
pub mod mapping;
pub mod transport;

pub use import::{DocumentReader, LocalReader, PdfPart};

pub const CACHE_CONTROL: &str = "private, no-store";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Error {
    Forbidden,
    Invalid,
    Conflict,
    Deleting,
    Unavailable,
}
pub type Result<T> = std::result::Result<T, Error>;

/// No payload, resource identifiers, or provider errors cross the error boundary.
impl Error {
    pub fn public_error(self) -> (u16, &'static str) {
        match self {
            Self::Forbidden => (403, "ONJ-PS-A-030"),
            Self::Deleting | Self::Conflict => (409, "ONJ-PS-S-031"),
            Self::Invalid => (400, "ONJ-AP-V-001"),
            Self::Unavailable => (503, onjeon_contracts::errors::ENGINE_EVALUATION_FAILED),
        }
    }
}

fn id(kind: &str) -> Result<String> {
    let mut bytes = [0u8; 16];
    getrandom::fill(&mut bytes).map_err(|_| Error::Unavailable)?;
    let mut bits = u128::from_be_bytes(bytes);
    let mut out = [0u8; 26];
    for c in out.iter_mut().rev() {
        *c = b"0123456789ABCDEFGHJKMNPQRSTVWXYZ"[bits as usize & 31];
        bits >>= 5;
    }
    Ok(format!("{kind}:{}", std::str::from_utf8(&out).unwrap()))
}

/// The host associates this capability with one authenticated account.
pub struct Session(String);
#[derive(Default, Clone)]
struct Records {
    profiles: BTreeMap<String, ProfileResponse>,
    consents: BTreeMap<String, ConsentResponse>,
    withdrawals: Vec<(ConsentResponse, String)>,
    family: BTreeMap<String, Vec<FamilyHistoryItem>>,
    imports: BTreeMap<String, import::Import>,
    snapshots: BTreeMap<String, ContractSnapshot>,
}
pub struct Backup {
    records: BTreeMap<String, Records>,
    ledger: std::sync::Arc<()>,
}

pub struct Personal {
    release: String,
    catalog: Vec<mapping::Candidate>,
    records: BTreeMap<String, Records>,
    ledger: std::sync::Arc<()>,
    deleted: BTreeMap<String, deletion::Job>,
}

impl Personal {
    pub fn new(release: &str, catalog: Vec<mapping::Candidate>) -> Result<Self> {
        if !release_id_valid(release)
            || catalog
                .iter()
                .any(|c| c.link.release_id != release || !c.link.valid_on(&c.link.edition.from))
        {
            return Err(Error::Invalid);
        }
        Ok(Self {
            release: release.into(),
            catalog,
            records: BTreeMap::new(),
            ledger: Default::default(),
            deleted: BTreeMap::new(),
        })
    }

    pub fn create_account(&mut self) -> Result<Session> {
        let account = id("account")?;
        self.records.insert(account.clone(), Records::default());
        Ok(Session(account))
    }
    fn read(&self, session: &Session) -> Result<&Records> {
        if self.deleted.contains_key(&session.0) {
            return Err(Error::Forbidden);
        }
        self.records.get(&session.0).ok_or(Error::Forbidden)
    }
    fn write(&mut self, session: &Session) -> Result<&mut Records> {
        if let Some(job) = self.deleted.get_mut(&session.0) {
            job.rejected += 1;
            return Err(Error::Deleting);
        }
        self.records.get_mut(&session.0).ok_or(Error::Forbidden)
    }
    pub fn me(&self, session: &Session) -> Result<MeResponse> {
        let deletion_pending = self.deleted.contains_key(&session.0);
        if !deletion_pending {
            self.read(session)?;
        }
        Ok(MeResponse {
            release_id: self.release.clone(),
            account_id: session.0.clone(),
            deletion_pending,
        })
    }
    pub fn create_profile(
        &mut self,
        s: &Session,
        request: ProfileCreateRequest,
    ) -> Result<ProfileResponse> {
        let release_id = self.release.clone();
        let release_year = release_id[4..8]
            .parse::<i64>()
            .map_err(|_| Error::Invalid)?;
        let records = self.write(s)?;
        records.require("service_required")?;
        if !matches!(
            request.relation_label.as_str(),
            "self" | "parent" | "child" | "partner"
        ) || request
            .birth_year
            .is_some_and(|n| !(1900..=release_year).contains(&n))
            || (request.relation_label == "self"
                && records
                    .profiles
                    .values()
                    .any(|p| p.relation_label == "self"))
        {
            return Err(Error::Invalid);
        }
        let profile = ProfileResponse {
            release_id,
            profile_id: id("person")?,
            relation_label: request.relation_label,
            birth_year: request.birth_year,
            policy_holdings_status: PolicyHoldingsStatus::Unknown,
        };
        records
            .profiles
            .insert(profile.profile_id.clone(), profile.clone());
        Ok(profile)
    }
    pub fn profile(&self, s: &Session, profile: &str) -> Result<ProfileResponse> {
        let records = self.read(s)?;
        records.require("service_required")?;
        records
            .profiles
            .get(profile)
            .cloned()
            .ok_or(Error::Forbidden)
    }
    pub fn declare_holdings(
        &mut self,
        s: &Session,
        profile: &str,
        status: PolicyHoldingsStatus,
    ) -> Result<ProfileResponse> {
        let records = self.write(s)?;
        records.require("service_required")?;
        let p = records.profiles.get_mut(profile).ok_or(Error::Forbidden)?;
        if matches!(
            status,
            PolicyHoldingsStatus::Confirmed | PolicyHoldingsStatus::PendingConfirmation
        ) || records.imports.values().any(|i| i.profile == profile)
        {
            return Err(Error::Conflict);
        }
        p.policy_holdings_status = status;
        Ok(p.clone())
    }
    /// Absent dependency metadata holds the conclusion. An explicit empty set
    /// represents a public comparison and remains independent of private holds.
    pub fn dependencies_ready(
        &self,
        s: &Session,
        profile: &str,
        contracts: Option<&[String]>,
    ) -> Result<bool> {
        let Some(deps) = contracts else {
            return Ok(false);
        };
        if deps.is_empty() {
            return Ok(true);
        }
        let records = self.read(s)?;
        records.require("document_processing")?;
        if !records.profiles.contains_key(profile) {
            return Err(Error::Forbidden);
        }
        let pins: Vec<_> = self.catalog.iter().map(|c| c.link.clone()).collect();
        for key in deps {
            if !records
                .imports
                .values()
                .any(|i| i.profile == profile && i.contract.as_deref() == Some(key))
            {
                return Err(Error::Forbidden);
            }
            let Some(snapshot) = records.snapshots.get(key) else {
                return Ok(false);
            };
            if snapshot.person_id != profile
                || contract_twin(snapshot, &self.release, &pins).is_none()
            {
                return Ok(false);
            }
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests;
