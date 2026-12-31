//! §1.6 D1–D7. The producer records the keys it read. Composition only intersects
//! those keys with uncertainty, including uncertainty reported by the producer.
use onjeon_contracts::{
    ConclusionDependency, ContractVersionMatch, DependencyInfo, UnknownOverlap, MAX_KRW,
};
use std::collections::BTreeSet;

#[derive(Debug)]
pub struct Contribution<'a> {
    pub contract_id: &'a str,
    pub krw: Option<i64>,
    pub dependency: Option<&'a ConclusionDependency>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Relation {
    Independent,
    /// A switch comparison or a pro-rata share can change when any input changes.
    Coupled,
}

#[derive(Debug)]
pub struct Decision {
    pub info: DependencyInfo,
    pub krw: Option<i64>,
    pub reason: Option<&'static str>,
}

pub fn edition_key(contract_id: &str) -> String {
    format!("fact:{contract_id}/uses_edition")
}

pub fn edition_unknown(id: &str, status: ContractVersionMatch) -> Option<UnknownOverlap> {
    let state = match status {
        ContractVersionMatch::Matched => return None,
        ContractVersionMatch::Ambiguous => "ambiguous",
        ContractVersionMatch::Unmatched => "not_found",
    };
    Some(UnknownOverlap {
        ref_: edition_key(id),
        state: state.into(),
    })
}

fn keys(record: &ConclusionDependency) -> impl Iterator<Item = &String> {
    let d = &record.deps;
    d.assertions
        .iter()
        .chain(&d.facts)
        .chain(&d.rules)
        .chain(&d.criteria)
}

/// Retain unrelated stored results. Missing dependency information requires review.
pub fn needs_review(record: Option<&ConclusionDependency>, changed: &[String]) -> bool {
    let Some(record) = record else { return true };
    keys(record).next().is_none()
        || keys(record).any(|key| key.trim().is_empty() || changed.contains(key))
}

fn held(reason: &'static str, unknown_overlap: Vec<UnknownOverlap>) -> Decision {
    Decision {
        info: DependencyInfo {
            dependency_state: "held".into(),
            excluded_contracts: vec![],
            unknown_overlap,
        },
        krw: None,
        reason: Some(reason),
    }
}

fn scoped(item: &UnknownOverlap) -> bool {
    !item.ref_.trim().is_empty()
        && matches!(
            item.state.as_str(),
            "ambiguous" | "not_found" | "hold" | "conflicting" | "input_missing"
        )
}

/// `unknowns=None` means the scope itself is unknown. Each private component
/// must record its own edition dependency, even if that edition is confirmed.
pub fn compose(
    contributions: &[Contribution<'_>],
    relation: Relation,
    unknowns: Option<&[UnknownOverlap]>,
) -> Decision {
    let missing = || held("의존 미확인", vec![]);
    let Some(unknowns) = unknowns else {
        return missing();
    };
    if contributions.is_empty() || !unknowns.iter().all(scoped) {
        return missing();
    }
    let producer_unknowns = contributions
        .iter()
        .filter_map(|c| c.dependency)
        .flat_map(|record| &record.unknown_overlap);
    let all_unknowns = unknowns.iter().chain(producer_unknowns);
    let mut seen = BTreeSet::new();
    let mut excluded = Vec::new();
    let mut overlaps = Vec::new();
    let mut total = Some(0i64);
    for part in contributions {
        let Some(record) = part.dependency else {
            return missing();
        };
        if part.contract_id.trim().is_empty()
            || !seen.insert(part.contract_id)
            || record.conclusion_id.trim().is_empty()
            || !matches!(
                record.produced_by.as_str(),
                "engine_trace" | "compose" | "compare" | "need_assessment"
            )
            || keys(record).any(|k| k.trim().is_empty())
            || !record.deps.facts.contains(&edition_key(part.contract_id))
            || record
                .unknown_overlap
                .iter()
                .any(|u| !scoped(u) || !keys(record).any(|k| k == &u.ref_))
        {
            return missing();
        }
        let mut blocked = false;
        for item in all_unknowns.clone() {
            if keys(record).any(|k| k == &item.ref_) {
                blocked = true;
                if !overlaps.contains(item) {
                    overlaps.push(item.clone());
                }
            }
        }
        if blocked {
            excluded.push(part.contract_id.to_owned());
            continue;
        }
        total = total
            .and_then(|n| n.checked_add(part.krw.filter(|v| *v >= 0)?))
            .filter(|v| *v <= MAX_KRW);
    }
    if !excluded.is_empty()
        && (relation == Relation::Coupled || excluded.len() == contributions.len())
    {
        return held("의존 항목 미확인", overlaps);
    }
    if total.is_none() {
        return held("금액 미확인", overlaps);
    }
    Decision {
        info: DependencyInfo {
            dependency_state: if excluded.is_empty() {
                "kept"
            } else {
                "partial"
            }
            .into(),
            excluded_contracts: excluded,
            unknown_overlap: overlaps,
        },
        krw: total,
        reason: None,
    }
}

/// Equal candidate results are explanatory only. They cannot resolve an edition.
pub fn ambiguous_candidates(contract_id: &str, candidates: &[Option<i64>]) -> Decision {
    let equal = candidates.len() >= 2
        && candidates[0].is_some_and(|v| (0..=MAX_KRW).contains(&v))
        && candidates.windows(2).all(|w| w[0] == w[1]);
    held(
        if equal {
            "후보가 같은 결과를 내지만 판은 미확인"
        } else {
            "판 미확인"
        },
        edition_unknown(contract_id, ContractVersionMatch::Ambiguous)
            .into_iter()
            .collect(),
    )
}
