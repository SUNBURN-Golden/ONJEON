//! Internal price queries over the observations of one knowledge release (I7).
use std::collections::{BTreeMap, BTreeSet};

use onjeon_contracts::{
    checks::{check_assertion, check_premium_observation},
    evidence_ref::{is_rfc3339, kind_of, validate, RefKind},
    Assertion, EvidenceRole, PremiumObservation, PriceBasis, ReviewStatus, ValueState,
};

/// A public price and its source observation, in the original payment cycle.
#[derive(Debug, PartialEq, Eq)]
pub struct Price<'a> {
    pub id: &'a str,
    pub krw: i64,
}

#[derive(Default)]
pub struct ComparisonPrices<'a> {
    sorted: Vec<Price<'a>>,
    standalone_items: BTreeMap<&'a str, &'a PremiumObservation>,
}

fn eligible_amount(row: &PremiumObservation) -> Option<i64> {
    if !row.comparison_eligible
        || !matches!(
            row.price_basis,
            PriceBasis::Illustrative | PriceBasis::TableDerived
        )
        || !matches!(
            row.package_binding.as_deref(),
            Some("none" | "source_bundle" | "requires_main" | "requires_base_contract")
        )
        || !is_rfc3339(&row.observed_at)
        || row.evidence.iter().any(|e| validate(&e.ref_).is_err())
        || !check_premium_observation(row).is_empty()
    {
        return None;
    }
    row.raw_amount.filter(|amount| *amount >= 0)
}

// Coverage occurrence -> (applicable sales configuration, common coverage concept).
type CoverageKinds<'a> = BTreeMap<&'a str, Vec<(Option<&'a str>, &'a str)>>;

fn reviewed_coverage_kinds<'a>(assertions: &'a [Assertion], as_of: &str) -> CoverageKinds<'a> {
    let mut mappings = BTreeMap::<_, Vec<_>>::new();
    for a in assertions {
        if a.predicate != "maps_to_concept"
            || a.review_status != ReviewStatus::Accepted
            || !matches!(a.value_state, ValueState::Observed | ValueState::Derived)
            || !check_assertion(a).is_empty()
            || !a
                .evidence
                .iter()
                .any(|e| e.role == EvidenceRole::Basis && kind_of(&e.ref_) == Some(RefKind::Clause))
            || a.scope.document.is_some()
            || a.scope.contract_kind.is_some()
            || a.scope.component_conditions.is_some()
            || a.scope.insured_conditions.is_some()
            || a.time
                .effective_from
                .as_deref()
                .is_some_and(|start| start > as_of)
            || a.time
                .effective_to
                .as_deref()
                .is_some_and(|end| end < as_of)
        {
            continue;
        }
        if let Some(kind) = a.object.as_deref().filter(|id| {
            id.strip_prefix("concept:")
                .is_some_and(|s| !s.is_empty() && !s.contains(char::is_whitespace))
        }) {
            mappings
                .entry(a.subject.as_str())
                .or_default()
                .push((a.scope.sales_config.as_deref(), kind));
        }
    }
    mappings
}

// maps_to_concept identifies a shared coverage kind. The coverage occurrence itself
// remains the comparison key when no applicable mapping is available.
fn composition<'a>(
    row: &'a PremiumObservation,
    mappings: &CoverageKinds<'a>,
) -> Vec<(BTreeSet<&'a str>, Option<i64>)> {
    let mut components = Vec::new();
    for component in row.components.iter().flatten() {
        let mut kinds = BTreeSet::new();
        for &(sales_config, kind) in mappings
            .get(component.cov_ref.as_str())
            .into_iter()
            .flatten()
        {
            if sales_config.is_none() || sales_config == row.sales_config_ref.as_deref() {
                kinds.insert(kind);
            }
        }
        if kinds.is_empty() {
            kinds.insert(component.cov_ref.as_str());
        }
        components.push((kinds, component.insured_amount_krw));
    }
    components.sort_unstable();
    components
}

/// Compare observations with the active mapping assertions of the same release.
/// Supply an empty assertion slice for a release with no reviewed coverage mappings.
pub fn compare_price<'a>(
    reference_id: &str,
    observations: &'a [PremiumObservation],
    assertions: &[Assertion],
) -> ComparisonPrices<'a> {
    let Some(reference) = observations.iter().find(|row| row.id == reference_id) else {
        return ComparisonPrices::default();
    };
    if eligible_amount(reference).is_none() {
        return ComparisonPrices::default();
    }
    let Some(as_of) = reference.source_as_of.as_deref() else {
        return ComparisonPrices::default();
    };
    let mut sorted = Vec::new();
    let mappings = reviewed_coverage_kinds(assertions, as_of);
    let components = composition(reference, &mappings);
    let mut standalone_items = BTreeMap::new();
    for row in observations {
        let Some(krw) = eligible_amount(row) else {
            continue;
        };
        if row.comparison_basis_id == reference.comparison_basis_id
            && row.price_basis == reference.price_basis
            && row.conditions == reference.conditions
            && row.source_as_of == reference.source_as_of
            && row.payment_cycle == reference.payment_cycle
            && row.package_binding == reference.package_binding
            && composition(row, &mappings) == components
        {
            sorted.push(Price { id: &row.id, krw });
            if row.package_binding.as_deref() == Some("none") {
                standalone_items.insert(row.id.as_str(), row);
            }
        }
    }
    sorted.sort_unstable_by_key(|price| (price.krw, price.id));
    ComparisonPrices {
        sorted,
        standalone_items,
    }
}

impl<'a> ComparisonPrices<'a> {
    pub fn by_price(&self) -> &[Price<'a>] {
        &self.sorted
    }

    /// The budget is in KRW for the selected basis and payment cycle (inclusive).
    pub fn within_budget(&self, budget_krw: i64) -> &[Price<'a>] {
        &self.sorted[..self.sorted.partition_point(|price| price.krw <= budget_krw)]
    }

    /// Count each standalone sales configuration once. Different selected revisions,
    /// price scopes or amounts for that purchase leave it unpriced.
    pub fn selected_subtotal(&self, selected_ids: &[&str]) -> Subtotal {
        let mut items = BTreeMap::new();
        let mut unpriced_count = 0;
        for id in selected_ids.iter().copied().collect::<BTreeSet<_>>() {
            let Some(row) = self.standalone_items.get(id) else {
                unpriced_count += 1;
                continue;
            };
            let subject = (&row.product_ref, &row.sales_config_ref);
            // Comparable concepts can refer to different concrete coverages of this purchase.
            let components: BTreeSet<_> = row
                .components
                .iter()
                .flatten()
                .map(|component| (component.cov_ref.as_str(), component.insured_amount_krw))
                .collect();
            let quote = row
                .raw_amount
                .map(|krw| (&row.source_revision, &row.coverage_ref, components, krw));
            items
                .entry(subject)
                .and_modify(|consensus| {
                    if *consensus != quote {
                        *consensus = None;
                    }
                })
                .or_insert(quote);
        }
        let mut known_krw = None;
        for quote in items.into_values() {
            if let Some((_, _, _, krw)) = quote {
                *known_krw.get_or_insert(0) += i128::from(krw);
            } else {
                unpriced_count += 1;
            }
        }
        Subtotal {
            known_krw,
            unpriced_count,
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
pub struct Subtotal {
    pub known_krw: Option<i128>,
    pub unpriced_count: usize,
}
