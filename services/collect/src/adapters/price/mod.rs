//! Decode a saved, fixture-only illustrative grid. The adapter cannot query
//! a provider, interpolate missing cells or approve comparison eligibility.
use crate::{adapters::split_url, digest::sha256_hex};
use onjeon_contracts::{
    checks::{check_premium_observation_for_basis, PremiumComparisonBasis},
    evidence_ref::{is_registry_source_id, is_rfc3339, kind_of, RefKind},
    PremiumComponent, PremiumObservation, PublicIdentifier,
};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Grid {
    source_id: String,
    source_url: String,
    product_ref: PublicIdentifier,
    sales_config_ref: String,
    source_as_of: Option<String>,
    payment_cycle: Option<String>,
    package_binding: Option<String>,
    components: Option<Vec<PremiumComponent>>,
    kind: String,
    unit: String,
    columns: Vec<String>,
    rows: Vec<Row>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    observation_id: String,
    dimensions: Vec<Option<String>>,
    amount: i64,
}

#[derive(Debug, Serialize)]
pub struct CapturedCell {
    pub source_id: String,
    pub source_url: String,
    pub row: usize,
    pub amount_column: usize,
    pub observation: PremiumObservation,
}

/// The caller supplies the comparison definition and expected column order
/// independently of the received table. Only whole won amounts are supported.
pub fn fixture_grid(
    bytes: &[u8],
    observed_at: &str,
    basis: &PremiumComparisonBasis<'_>,
) -> Result<Vec<CapturedCell>, &'static str> {
    let grid: Grid = serde_json::from_slice(bytes).map_err(|_| "invalid saved grid")?;
    let (scheme, host, _, _) = split_url(&grid.source_url).map_err(|_| "bad source URL")?;
    let dimensions = basis.required_condition_dimensions;
    if scheme != "https"
        || !host.ends_with(".test")
        || !is_registry_source_id(&grid.source_id)
        || !is_rfc3339(observed_at)
        || grid.kind != "illustrative"
        || grid.unit != "KRW"
        || grid.rows.is_empty()
        || dimensions.is_empty()
        || dimensions.iter().any(|d| d.trim().is_empty())
        || dimensions.iter().collect::<BTreeSet<_>>().len() != dimensions.len()
        || grid.columns != dimensions
        || grid
            .payment_cycle
            .as_deref()
            .is_some_and(|cycle| !matches!(cycle, "monthly" | "annual"))
        || grid.package_binding.as_deref().is_some_and(|value| {
            !matches!(
                value,
                "none" | "source_bundle" | "requires_main" | "requires_base_contract"
            )
        })
        || grid
            .source_as_of
            .as_deref()
            .is_some_and(|day| !is_rfc3339(&format!("{day}T00:00:00Z")))
    {
        return Err("source, header, condition or unit mismatch");
    }
    let revision = format!("raw:sha256:{}", sha256_hex(bytes));
    let mut ids = BTreeSet::new();
    let mut keys = BTreeSet::new();
    let mut result = Vec::new();
    for (index, row) in grid.rows.iter().enumerate() {
        if kind_of(&row.observation_id) != Some(RefKind::Premium)
            || !ids.insert(&row.observation_id)
            || row.dimensions.len() != dimensions.len()
            || !keys.insert(&row.dimensions)
        {
            return Err("invalid or duplicate grid coordinate");
        }
        let mut conditions = BTreeMap::new();
        let mut sources = BTreeMap::new();
        let mut gaps = vec![];
        for (name, value) in dimensions.iter().zip(&row.dimensions) {
            if let Some(text) = value {
                conditions.insert(*name, text);
                sources.insert(*name, &revision);
            } else {
                gaps.push(format!("conditions.{name}"));
            }
        }
        if conditions.is_empty() {
            gaps.push("conditions".into());
        }
        if grid.source_as_of.is_none() {
            gaps.push("source_as_of".into());
        }
        if grid.payment_cycle.is_none() {
            gaps.push("payment_cycle".into());
        }
        if grid.package_binding.is_none() {
            gaps.push("package_binding".into());
        }
        if grid.components.as_ref().is_none_or(|cs| {
            (grid.package_binding.as_deref() == Some("source_bundle") && cs.len() < 2)
                || cs.iter().any(|c| c.insured_amount_krw.is_none())
        }) {
            gaps.push("components".into());
        }
        let observation:PremiumObservation=serde_json::from_value(json!({
            "id":row.observation_id,"product_ref":grid.product_ref,"sales_config_ref":grid.sales_config_ref,
            "source_revision":revision,"evidence":[{"ref":revision,"role":"observation"}],
            "price_basis":grid.kind,"raw_amount":row.amount,"observed_at":observed_at,
            "source_as_of":grid.source_as_of,"payment_cycle":grid.payment_cycle,
            "conditions":conditions,"condition_sources":sources,"components":grid.components,
            "package_binding":grid.package_binding,"missing_dimensions":gaps,
            "comparison_basis_id":basis.id,"comparison_eligible":false,"value_state":"observed",
            "review_status":"pending","origin":"fixture"
        })).map_err(|_|"invalid observation")?;
        if !check_premium_observation_for_basis(&observation, basis).is_empty() {
            return Err("grid violates observed price contract");
        }
        result.push(CapturedCell {
            source_id: grid.source_id.clone(),
            source_url: grid.source_url.clone(),
            row: index + 1,
            amount_column: dimensions.len() + 1,
            observation,
        });
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;
    const BASIS: PremiumComparisonBasis<'_> = PremiumComparisonBasis {
        id: "cb-fixture",
        required_condition_dimensions: &["age", "sex", "term"],
    };
    fn fixture() -> Value {
        json!({
            "source_id":"example_grid","source_url":"https://price.test/table",
            "product_ref":"product:fixture-insurer/example","sales_config_ref":"sc:01ARZ3NDEKTSV4RRFFQ69G5FAV",
            "kind":"illustrative","unit":"KRW","payment_cycle":"annual","source_as_of":"2026-01-01",
            "package_binding":"source_bundle","components":[
                {"cov_ref":"cov:ted:01ARZ3NDEKTSV4RRFFQ69G5FAV/main","insured_amount_krw":50000000},
                {"cov_ref":"cov:ted:01ARZ3NDEKTSV4RRFFQ69G5FAW/rider","insured_amount_krw":10000000}],
            "columns":["age","sex","term"],
            "rows":[{"observation_id":"premium:01J0000000000000000000000A","dimensions":["40","male","20"],"amount":120000},
                    {"observation_id":"premium:01J0000000000000000000000B","dimensions":[null,"male","20"],"amount":140000}]
        })
    }
    fn read(data: &Value) -> Result<Vec<CapturedCell>, &'static str> {
        fixture_grid(
            &serde_json::to_vec(data).unwrap(),
            "2026-01-02T00:00:00Z",
            &BASIS,
        )
    }
    #[test]
    fn price_grid_keeps_headers_bundle_gaps_and_original_payment_cycle() {
        let mut table = fixture();
        let rows = read(&table).unwrap();
        let complete = &rows[0].observation;
        assert_eq!(complete.payment_cycle.as_deref(), Some("annual"));
        assert_eq!(complete.raw_amount, Some(120000));
        assert_eq!(complete.components.as_ref().unwrap().len(), 2);
        assert_eq!(
            &*complete.condition_sources.as_ref().unwrap()["age"],
            complete.source_revision.as_deref().unwrap()
        );
        assert!(rows.iter().all(|r| !r.observation.comparison_eligible));
        assert_eq!(rows[1].observation.missing_dimensions, ["conditions.age"]);
        table["rows"][0]["amount"] = json!(120001);
        let changed = read(&table).unwrap();
        assert_ne!(
            complete.source_revision,
            changed[0].observation.source_revision
        );
        table["components"].as_array_mut().unwrap().pop();
        let partial = &read(&table).unwrap()[0].observation;
        assert_eq!(partial.missing_dimensions, ["components"]);
        assert_eq!(partial.raw_amount, Some(120001));
        assert!(!partial.comparison_eligible);
        table.as_object_mut().unwrap().remove("components");
        table.as_object_mut().unwrap().remove("source_as_of");
        assert_eq!(
            read(&table).unwrap()[0].observation.missing_dimensions,
            ["source_as_of", "components"]
        );
    }
    #[test]
    fn price_rejects_mislabeled_units_swapped_headers_and_ambiguous_cells() {
        for (path, value) in [
            ("/kind", json!("price_index")),
            ("/unit", json!("thousand_krw")),
            ("/columns", json!(["sex", "age", "term"])),
            ("/payment_cycle", json!("annual_over_12")),
            ("/rows/1/dimensions", json!(["40", "male", "20"])),
            ("/rows/0/amount", json!(-1)),
            ("/rows/0/amount", json!(0.5)),
            ("/source_url", json!("https://example.org/private")),
        ] {
            let mut table = fixture();
            *table.pointer_mut(path).unwrap() = value;
            assert!(read(&table).is_err(), "{path}");
        }
    }
}
