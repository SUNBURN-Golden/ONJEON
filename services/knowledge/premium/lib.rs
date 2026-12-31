//! Internal price queries over the observations of one knowledge release (I7).
use std::collections::{BTreeMap, BTreeSet};

use onjeon_contracts::{
    checks::{check_assertion, check_premium_observation_for_basis, PremiumComparisonBasis},
    evidence_ref::{is_rfc3339, validate, ParsedRef},
    Assertion, EvidenceRole, PremiumObservation, PublicPriceBasis, ReviewStatus, ValueState,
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
    observations: BTreeMap<&'a str, &'a PremiumObservation>,
    standalone_prices: BTreeMap<&'a str, i64>,
}

fn eligible_amount(row: &PremiumObservation, basis: &PremiumComparisonBasis<'_>) -> Option<i64> {
    if !row.comparison_eligible
        || !matches!(
            row.price_basis,
            PublicPriceBasis::Illustrative | PublicPriceBasis::TableDerived
        )
        || !matches!(
            row.package_binding.as_deref(),
            Some("none" | "source_bundle" | "requires_main" | "requires_base_contract")
        )
        || !is_rfc3339(&row.observed_at)
        || row.evidence.iter().any(|e| validate(&e.ref_).is_err())
        || !check_premium_observation_for_basis(row, basis).is_empty()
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
            || !a.evidence.iter().any(|e| e.role == EvidenceRole::Basis)
            || a.evidence.iter().any(|e| {
                e.role == EvidenceRole::Basis
                    && !matches!(validate(&e.ref_), Ok(ParsedRef::Clause(_)))
            })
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

/// Compare observations with the independently selected basis and active mapping
/// assertions of the same release.
/// Supply an empty assertion slice for a release with no reviewed coverage mappings.
pub fn compare_price<'a>(
    reference_id: &str,
    basis: &PremiumComparisonBasis<'_>,
    observations: &'a [PremiumObservation],
    assertions: &[Assertion],
) -> ComparisonPrices<'a> {
    let mut prices = ComparisonPrices {
        observations: observations
            .iter()
            .map(|row| (row.id.as_str(), row))
            .collect(),
        ..ComparisonPrices::default()
    };
    // An observation ID is immutable. Ambiguous input must never leave one
    // revision in the index while sorting or summing a different revision.
    if prices.observations.len() != observations.len() {
        return ComparisonPrices::default();
    }
    let Some(&reference) = prices.observations.get(reference_id) else {
        return prices;
    };
    if eligible_amount(reference, basis).is_none() {
        return prices;
    }
    let Some(as_of) = reference.source_as_of.as_deref() else {
        return prices;
    };
    let mappings = reviewed_coverage_kinds(assertions, as_of);
    let components = composition(reference, &mappings);
    for row in observations {
        let Some(krw) = eligible_amount(row, basis) else {
            continue;
        };
        if row.price_basis == reference.price_basis
            && row.conditions == reference.conditions
            && row.source_as_of == reference.source_as_of
            && row.payment_cycle == reference.payment_cycle
            && row.package_binding == reference.package_binding
            && composition(row, &mappings) == components
        {
            prices.sorted.push(Price { id: &row.id, krw });
            if row.package_binding.as_deref() == Some("none") {
                prices.standalone_prices.insert(row.id.as_str(), krw);
            }
        }
    }
    prices
        .sorted
        .sort_unstable_by_key(|price| (price.krw, price.id));
    prices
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
            let Some(row) = self.observations.get(id) else {
                unpriced_count += 1;
                continue;
            };
            let Some(subject) = row
                .product_ref
                .as_deref()
                .zip(row.sales_config_ref.as_deref())
            else {
                unpriced_count += 1;
                continue;
            };
            // Group by the purchase even when an observation was filtered out of comparison.
            let quote = self.standalone_prices.get(id).map(|&krw| {
                // Comparable concepts can refer to distinct concrete coverages of this purchase.
                let components: BTreeSet<_> = row
                    .components
                    .iter()
                    .flatten()
                    .map(|component| (component.cov_ref.as_str(), component.insured_amount_krw))
                    .collect();
                (&row.source_revision, &row.coverage_ref, components, krw)
            });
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
