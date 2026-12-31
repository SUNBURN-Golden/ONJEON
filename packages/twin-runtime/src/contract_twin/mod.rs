//! A private overlay on a frozen public release. Never embed private nodes in the public graph.
use onjeon_contracts::{
    checks::check_contract_snapshot,
    evidence_ref::{is_rfc3339, validate, ParsedRef},
    AppliedEdition, ConfirmParty, ContractSnapshot, ContractVersionMatch, FactSource,
    SnapshotComponent,
};

/// A link resolved by the caller from the requested release, never a "latest" lookup.
#[derive(Clone)]
pub struct PinnedCoverage {
    pub release_id: String,
    pub sc_id: String,
    pub cov_id: String,
    pub edition: AppliedEdition,
}

fn typed_id(id: &str, prefix: &str) -> bool {
    id.strip_prefix(prefix).is_some_and(|s| {
        s.len() == 26
            && s.as_bytes()[0] <= b'7'
            && s.bytes()
                .all(|c| b"0123456789ABCDEFGHJKMNPQRSTVWXYZ".contains(&c))
    })
}

pub fn release_id_valid(id: &str) -> bool {
    id.strip_prefix("rel:")
        .and_then(|s| s.split_once('-'))
        .is_some_and(|(date, serial)| {
            date.len() == 8
                && date.bytes().all(|b| b.is_ascii_digit())
                && !serial.is_empty()
                && serial.bytes().all(|b| b.is_ascii_digit())
        })
}

pub fn date_valid(day: &str) -> bool {
    day.len() == 10 && is_rfc3339(&format!("{day}T00:00:00Z"))
}

impl PinnedCoverage {
    pub fn valid_on(&self, date: &str) -> bool {
        let e = &self.edition;
        let Ok(ParsedRef::Clause(clause)) = validate(&e.basis_evidence) else {
            return false;
        };
        typed_id(&self.sc_id, "sc:")
            && release_id_valid(&self.release_id)
            && typed_id(&e.ted_id, "ted:")
            && clause.segment.doc_role == "terms"
            && self.cov_id == format!("cov:{}/{}", e.ted_id, clause.path_slug)
            && date_valid(date)
            && date_valid(&e.from)
            && e.from.as_str() <= date
            && e.to
                .as_deref()
                .is_none_or(|to| date_valid(to) && date <= to)
    }
}

/// Returns only facts with a confirmed, evidence-backed mapping to that release.
/// A hold is local to the caller's dependency, never a reason to drop public comparisons.
pub fn contract_twin<'a>(
    snapshot: &'a ContractSnapshot,
    release_id: &str,
    catalog: &[PinnedCoverage],
) -> Option<&'a [SnapshotComponent]> {
    let sc = &snapshot.sales_config_ref;
    if sc.match_ != ContractVersionMatch::Matched
        || sc.release_id != release_id
        || !typed_id(&snapshot.person_id, "person:")
        || !typed_id(&snapshot.id, "contract:")
        || !snapshot
            .user_confirmed_at
            .as_deref()
            .is_some_and(is_rfc3339)
        || snapshot.components.is_empty()
        || !check_contract_snapshot(snapshot).is_empty()
    {
        return None;
    }
    let pinned = |pin: &PinnedCoverage| pin.release_id == release_id && pin.sc_id == sc.sc_id;
    if snapshot
        .applied_editions
        .iter()
        .any(|edition| !catalog.iter().any(|p| pinned(p) && &p.edition == edition))
    {
        return None;
    }
    snapshot
        .components
        .iter()
        .all(|component| {
            component.fact_source == FactSource::UserConfirmedExtract
                && component.confirm_party == ConfirmParty::User
                && catalog.iter().any(|p| {
                    pinned(p)
                        && p.cov_id == component.cov_ref
                        && snapshot.applied_editions.contains(&p.edition)
                        && p.valid_on(&component.as_of)
                })
        })
        .then_some(snapshot.components.as_slice())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn contract_twin_requires_matched_confirmed_evidence_at_pinned_release() {
        let mut c: ContractSnapshot = serde_json::from_str(include_str!(
            "../../../schemas/codegen/tests/fixtures/ContractSnapshot.fixture.json"
        ))
        .unwrap();
        let pin = PinnedCoverage {
            release_id: c.sales_config_ref.release_id.clone(),
            sc_id: c.sales_config_ref.sc_id.clone(),
            cov_id: c.components[0].cov_ref.clone(),
            edition: c.applied_editions[0].clone(),
        };
        let pins = [pin.clone()];
        let run = |c: &ContractSnapshot| contract_twin(c, &pin.release_id, &pins).is_some();
        for state in [
            ContractVersionMatch::Ambiguous,
            ContractVersionMatch::Unmatched,
        ] {
            c.sales_config_ref.match_ = state;
            assert!(!run(&c));
        }
        c.sales_config_ref.match_ = ContractVersionMatch::Matched;
        assert!(run(&c));
        assert!(contract_twin(&c, "rel:20301001-1", &pins).is_none());
        for change in 0..5 {
            let mut altered = c.clone();
            match change {
                0 => altered.user_confirmed_at = None,
                1 => altered.applied_editions.clear(),
                2 => altered.components[0].as_of = "1970-01-01".into(),
                3 => altered.components[0].fact_source = FactSource::PdfExtracted,
                _ => altered.components[0].cov_ref.push('x'),
            }
            assert!(!run(&altered));
        }
    }
}
