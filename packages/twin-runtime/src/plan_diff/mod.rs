//! I9. Traverse both plans, including every old line. A missing counterpart
//! is not evidence of removal. A reviewed absence must be explicit.
use crate::{
    contract_twin::date_valid,
    multi_contract::{dependencies, Catalog},
};
use onjeon_contracts::{ConclusionDependency, DiffItem, DiffType, TraceEntry, MAX_KRW};
use std::collections::BTreeSet;

#[derive(Clone)]
pub struct Terms {
    pub krw: i64,
    pub waiting_days: u32,
    pub reduction_days: u32,
    pub reduction_bps: u16,
    pub exclusions: BTreeSet<String>,
    pub end: String,
    pub count_limit: u32,
    pub renewal: bool,
}

impl Terms {
    fn valid(&self) -> bool {
        (0..=MAX_KRW).contains(&self.krw)
            && date_valid(&self.end)
            && self.reduction_bps <= 10_000
            && self.exclusions.iter().all(|k| !k.trim().is_empty())
    }
}

#[derive(Clone)]
pub struct Line<'a> {
    /// Explicit correspondence from the comparison, independent of edition IDs.
    pub key: &'a str,
    pub input: &'a str,
    /// None means an explicit, evidence-backed absence.
    pub terms: Option<Terms>,
    /// Paid and surrender values if the old contract is terminated for this switch.
    pub surrender: Option<(i64, i64)>,
}

#[derive(Debug)]
pub struct Change {
    pub dependency: ConclusionDependency,
    pub key: String,
    pub item: DiffItem,
    /// Unpublished trial delta. No confirmed amount is constructed at this layer.
    pub delta_krw: Option<i64>,
    pub trace: Vec<TraceEntry>,
}

#[derive(Default, Debug)]
pub struct Comparison {
    pub changes: Vec<Change>,
    pub held_keys: Vec<String>,
}

fn unique<'a>(plan: &'a [Line<'_>], key: &str) -> Option<&'a Line<'a>> {
    let mut rows = plan.iter().filter(|r| r.key == key);
    let row = rows.next()?;
    (rows.next().is_none() && row.terms.as_ref().is_none_or(Terms::valid)).then_some(row)
}

fn compare_line(catalog: &Catalog<'_>, old: &Line<'_>, new: &Line<'_>) -> Option<Vec<Change>> {
    let a = catalog.get(old.input)?;
    let b = catalog.get(new.input)?;
    if a.event_id != b.event_id
        || old.input == new.input
        || new.surrender.is_some()
        || old.key.trim().is_empty()
    {
        return None;
    }
    let basis = dependencies(
        format!("diff:{}/{}", old.input, new.input),
        "compare",
        [a, b],
    )?;
    let mut changes = Vec::new();
    let mut push = |kind: DiffType, delta_krw: Option<i64>| {
        let mut trace = a.trace(kind.as_str());
        trace.extend(b.trace(kind.as_str()));
        let item = DiffItem {
            diff_type: kind,
            amounts: vec![],
            coverage_refs: vec![a.coverage_id.clone(), b.coverage_id.clone()],
            refs: trace
                .iter()
                .filter_map(|t| t.evidence_ref.clone())
                .collect(),
        };
        let mut dependency = basis.clone();
        dependency
            .conclusion_id
            .push_str(&format!("/{}", kind.as_str()));
        changes.push(Change {
            dependency,
            key: old.key.into(),
            item,
            delta_krw,
            trace,
        });
    };
    match (&old.terms, &new.terms) {
        (None, None) => return None,
        (Some(before), None) => push(DiffType::LoseCoverage, Some(before.krw)),
        (None, Some(after)) => push(DiffType::GainCoverage, Some(after.krw)),
        (Some(before), Some(after)) => {
            if after.krw < before.krw {
                push(DiffType::LoseAmount, Some(before.krw - after.krw));
            }
            if after.krw > before.krw {
                push(DiffType::GainAmount, Some(after.krw - before.krw));
            }
            if after.end < before.end {
                push(DiffType::TermChange, None);
            }
            if after.count_limit < before.count_limit {
                push(DiffType::LimitChange, None);
            }
            if after.renewal != before.renewal {
                push(DiffType::RenewalChange, None);
            }
        }
    }
    if let Some(after) = &new.terms {
        // These are periods restarted at the switch, including a fresh wait of
        // the same duration as the original policy's already-served wait.
        if after.waiting_days > 0 {
            push(DiffType::NewWaiting, None);
        }
        if after.reduction_days > 0 && after.reduction_bps > 0 {
            push(DiffType::NewReduction, None);
        }
        if after.exclusions.iter().any(|ex| {
            old.terms
                .as_ref()
                .is_none_or(|t| !t.exclusions.contains(ex))
        }) {
            push(DiffType::NewExclusion, None);
        }
    }
    if let Some((paid, refund)) = old.surrender {
        if old.terms.is_none()
            || ![paid, refund]
                .into_iter()
                .all(|n| (0..=MAX_KRW).contains(&n))
        {
            return None;
        }
        if refund < paid {
            push(DiffType::SurrenderLoss, Some(paid - refund));
        }
    }
    if old.terms.is_some() && new.terms.is_some() && old.surrender.is_none() {
        // Do not label an unmodelled change (e.g. a longer term) as unchanged.
        let (before, after) = (old.terms.as_ref()?, new.terms.as_ref()?);
        if before.krw == after.krw
            && before.end == after.end
            && before.count_limit == after.count_limit
            && before.exclusions == after.exclusions
            && before.waiting_days == 0
            && after.waiting_days == 0
            && before.reduction_days == 0
            && after.reduction_days == 0
            && before.renewal == after.renewal
        {
            push(DiffType::Unchanged, None);
        }
    }
    (!changes.is_empty()).then_some(changes)
}

/// Missing or ambiguous evidence holds the affected comparison, without
/// discarding losses established for other coverage.
pub fn compare(catalog: &Catalog<'_>, old: &[Line<'_>], new: &[Line<'_>]) -> Comparison {
    let mut result = Comparison::default();
    let keys: BTreeSet<_> = old.iter().chain(new).map(|line| line.key).collect();
    for key in keys {
        let paired = unique(old, key).zip(unique(new, key));
        match paired.and_then(|(a, b)| compare_line(catalog, a, b)) {
            Some(items) => result.changes.extend(items),
            None => result.held_keys.push(key.to_owned()),
        }
    }
    result
}
