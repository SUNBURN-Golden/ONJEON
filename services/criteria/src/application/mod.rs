//! T-KN-14, D-08. Design approval does not authorize a criterion for service.
//! This offline preflight returns only the version identifiers that match an
//! externally supplied test record. It cannot authorize service, evaluate text,
//! provide a default amount, activate a release or authenticate an approver.
use crate::{
    defaults::DefaultsStore, is_release_id, verify, CriteriaRelease, CriterionKind, CriterionStore,
};
use onjeon_contracts::{evidence_ref::is_rfc3339, AssertionOrigin, CriterionSourceKind};
use serde::Deserialize;
use std::collections::BTreeSet;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Application {
    id: String,
    criteria_release_id: String,
    applied_criterion_versions: Vec<String>,
    defaults_enabled: bool,
    // DEC-D-08 forbids even an otherwise valid defaults_basis_ref.
    approval_ref: Approval,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Approval {
    decision_id: String,
    approved_by: String,
    recorded_at: String,
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Preview {
    release: Option<String>,
    versions: BTreeSet<String>,
}

impl Preview {
    pub fn release_id(&self) -> Option<&str> {
        self.release.as_deref()
    }

    pub fn contains(&self, release_id: &str, version_id: &str) -> bool {
        self.release_id() == Some(release_id) && self.versions.contains(version_id)
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Rejected {
    Malformed,
    Approval,
    Defaults,
    Release,
    Member,
    Editorial,
}

/// Compare RFC 3339 timestamps with differing offsets, preserving fractional
/// precision. Dates and clock fields are validated by the contracts crate.
fn instant(text: &str) -> Option<(i64, &str)> {
    if !is_rfc3339(text) {
        return None;
    }
    let year: i64 = text[..4].parse().ok()?;
    let month: usize = text[5..7].parse().ok()?;
    let day: i64 = text[8..10].parse().ok()?;
    let hour: i64 = text[11..13].parse().ok()?;
    let min: i64 = text[14..16].parse().ok()?;
    let sec: i64 = text[17..19].parse().ok()?;
    let (fraction, offset) = match text.strip_suffix('Z') {
        Some(t) => (&t[19..], 0),
        None => {
            let (time, zone) = text.split_at(text.len() - 6);
            let h: i64 = zone[1..3].parse().ok()?;
            let m: i64 = zone[4..].parse().ok()?;
            (
                &time[19..],
                (h * 60 + m) * if zone.starts_with('-') { -1 } else { 1 },
            )
        }
    };
    let prev = year - 1;
    let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let days = prev * 365 + prev / 4 - prev / 100
        + prev / 400
        + [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334][month - 1]
        + day
        + i64::from(leap && month > 2);
    Some((
        ((days * 24 + hour) * 60 + min - offset) * 60 + sec,
        fraction.trim_start_matches('.').trim_end_matches('0'),
    ))
}

/// Validate a single application against its pinned frozen release. The
/// caller must retain that release across corrections, never use current tips.
/// Only structural eligibility is inspected. Service access stays closed.
pub fn preflight(
    record: Option<&str>,
    release: &CriteriaRelease,
    store: &CriterionStore,
    defaults: &DefaultsStore,
) -> Result<Preview, Rejected> {
    if defaults.for_service().next().is_some() {
        return Err(Rejected::Defaults);
    }
    let Some(record) = record else {
        return Ok(Preview::default());
    };
    let app: Application = serde_json::from_str(record).map_err(|_| Rejected::Malformed)?;
    if app.id.trim().is_empty() || app.applied_criterion_versions.is_empty() {
        return Err(Rejected::Malformed);
    }
    if app.defaults_enabled {
        return Err(Rejected::Defaults);
    }
    if app.criteria_release_id != release.id
        || !is_release_id(&release.id)
        || verify(store, release).is_err()
    {
        return Err(Rejected::Release);
    }
    let proof = &app.approval_ref;
    if proof.decision_id != "DEC-D-08"
        || proof.approved_by.trim().is_empty()
        || instant(&proof.recorded_at).ok_or(Rejected::Approval)?
            < instant(&release.frozen_at).ok_or(Rejected::Release)?
    {
        return Err(Rejected::Approval);
    }
    let mut versions = BTreeSet::new();
    for version_id in app.applied_criterion_versions {
        let entry = store.resolve(&version_id).ok_or(Rejected::Member)?;
        if !release.members.criterion_versions.contains(&version_id)
            || entry.version.origin != AssertionOrigin::Pipeline
            || entry.criterion.scope.situations.is_empty()
            || entry.criterion.scope.subjects.is_empty()
            || !versions.insert(version_id)
        {
            return Err(Rejected::Member);
        }
        if entry.criterion.kind == CriterionKind::PriorityRule
            || !entry.version.sources.iter().any(|s| {
                matches!(
                    s.evidence_kind,
                    CriterionSourceKind::PublicStatistic
                        | CriterionSourceKind::RegulatorNotice
                        | CriterionSourceKind::Statute
                        | CriterionSourceKind::TermsFact
                )
            })
        {
            return Err(Rejected::Editorial);
        }
    }
    Ok(Preview {
        release: Some(release.id.clone()),
        versions,
    })
}

#[cfg(test)]
mod tests;
