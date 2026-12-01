//! Internal price queries over the observations of one knowledge release (I7).
use std::collections::BTreeSet;

use onjeon_contracts::{
    checks::check_premium_observation,
    evidence_ref::{is_rfc3339, validate},
    PremiumObservation, PriceBasis,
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
    independently_purchasable: bool,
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
        || row
            .conditions
            .iter()
            .flatten()
            .any(|(name, value)| name.trim().is_empty() || value.trim().is_empty())
        || !is_rfc3339(&row.observed_at)
        || row.evidence.iter().any(|e| validate(&e.ref_).is_err())
        || !check_premium_observation(row).is_empty()
    {
        return None;
    }
    row.raw_amount.filter(|amount| *amount >= 0)
}

/// Compare members of one release against a reviewed reference in that release.
/// Component references and insured amounts must match, independent of source order.
pub fn compare_price<'a>(
    reference_id: &str,
    observations: &'a [PremiumObservation],
) -> ComparisonPrices<'a> {
    let Some(reference) = observations.iter().find(|row| row.id == reference_id) else {
        return ComparisonPrices::default();
    };
    if eligible_amount(reference).is_none() {
        return ComparisonPrices::default();
    }
    let mut sorted = Vec::new();
    let components = reference.components.as_deref().unwrap_or_default();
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
            && row.components.as_ref().is_some_and(|items| {
                items.len() == components.len()
                    && items.iter().all(|item| components.contains(item))
            })
        {
            sorted.push(Price { id: &row.id, krw });
        }
    }
    sorted.sort_unstable_by_key(|price| (price.krw, price.id));
    ComparisonPrices {
        sorted,
        independently_purchasable: reference.package_binding.as_deref() == Some("none"),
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

    /// Price a selection with one observation per standalone item. Repeated IDs count once.
    /// Conditional combinations need separate verification. An entirely unpriced
    /// selection has no subtotal.
    pub fn selected_subtotal(&self, selected_ids: &[&str]) -> Subtotal {
        let mut unpriced: BTreeSet<_> = selected_ids.iter().copied().collect();
        let mut known_krw = None;
        if self.independently_purchasable {
            for price in &self.sorted {
                if unpriced.remove(price.id) {
                    *known_krw.get_or_insert(0) += i128::from(price.krw);
                }
            }
        }
        Subtotal {
            known_krw,
            unpriced_count: unpriced.len(),
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
pub struct Subtotal {
    pub known_krw: Option<i128>,
    pub unpriced_count: usize,
}
