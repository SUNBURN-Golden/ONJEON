//! Match a contract by dated, corroborated product code. A name alone is insufficient.
use crate::{Error, Result};
use onjeon_contracts::{
    checks::check_contract_snapshot, AppliedEdition, ConfirmParty, ContractSnapshot,
    ContractSnapshotSensitivity, ContractVersionMatch, FactSource, SalesConfigRef,
    SnapshotComponent, ValueState, MAX_KRW,
};
use onjeon_twin_runtime::contract_twin::{date_valid, PinnedCoverage};
use std::collections::{BTreeMap, BTreeSet};

pub struct Candidate {
    pub product: String,
    pub code: String,
    pub link: PinnedCoverage,
}
pub(crate) type Fields = BTreeMap<String, String>;
pub(crate) const NAMES: [&str; 4] = ["product", "code", "date", "insured_amount_krw"];

pub(crate) struct Mapping<'a> {
    pub state: ContractVersionMatch,
    pub candidates: Vec<String>,
    link: Option<&'a PinnedCoverage>,
}
pub(crate) fn identify<'a>(catalog: &'a [Candidate], fields: &Fields) -> Result<Mapping<'a>> {
    if fields.len() != NAMES.len()
        || !NAMES.iter().all(|key| {
            fields.get(*key).is_some_and(|s| {
                !s.is_empty()
                    && s.len() <= 64
                    && s.bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
            })
        })
        || !date_valid(&fields["date"])
    {
        return Err(Error::Invalid);
    }
    let amount = &fields["insured_amount_krw"];
    if amount != "unknown"
        && !(amount.bytes().all(|b| b.is_ascii_digit())
            && amount
                .parse::<i64>()
                .is_ok_and(|n| (0..=MAX_KRW).contains(&n)))
    {
        return Err(Error::Invalid);
    }
    let matches: Vec<_> = catalog
        .iter()
        .filter(|c| {
            fields["code"] != "unknown"
                && c.code == fields["code"]
                && c.product == fields["product"]
                && c.link.valid_on(&fields["date"])
        })
        .collect();
    let candidates = matches
        .iter()
        .map(|c| c.link.edition.ted_id.clone())
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let (state, link) = match matches.as_slice() {
        [] => (ContractVersionMatch::Unmatched, None),
        [single] => (ContractVersionMatch::Matched, Some(&single.link)),
        _ => (ContractVersionMatch::Ambiguous, None),
    };
    Ok(Mapping {
        state,
        candidates,
        link,
    })
}

impl Mapping<'_> {
    pub(crate) fn confirmed(
        &self,
        fields: &Fields,
        profile: &str,
        upload: &str,
        contract: &str,
        now: &str,
    ) -> Result<Option<ContractSnapshot>> {
        // Never fabricate a public sales-config ID for an unmatched policy.
        let Some(link) = self.link else {
            return Ok(None);
        };
        let amount = fields["insured_amount_krw"].parse::<i64>().ok();
        let component = SnapshotComponent {
            cov_ref: link.cov_id.clone(),
            insured_amount_krw: amount,
            value_state: if amount.is_some() {
                ValueState::Observed
            } else {
                ValueState::Unreadable
            },
            unknown_reason: amount.is_none().then(|| "unreadable".to_owned()),
            fact_source: FactSource::UserConfirmedExtract,
            confirm_party: ConfirmParty::User,
            as_of: fields["date"].clone(),
        };
        let edition: AppliedEdition = link.edition.clone();
        let snapshot = ContractSnapshot {
            id: contract.into(),
            person_id: profile.into(),
            upload_id: Some(upload.into()),
            sales_config_ref: SalesConfigRef {
                release_id: link.release_id.clone(),
                sc_id: link.sc_id.clone(),
                match_: self.state,
            },
            applied_editions: vec![edition],
            components: vec![component],
            special_conditions: vec![],
            usage_counters: vec![],
            sensitivity: ContractSnapshotSensitivity::PrivatePolicy,
            user_confirmed_at: Some(now.into()),
        };
        if !check_contract_snapshot(&snapshot).is_empty() {
            return Err(Error::Invalid);
        }
        Ok(Some(snapshot))
    }
}
