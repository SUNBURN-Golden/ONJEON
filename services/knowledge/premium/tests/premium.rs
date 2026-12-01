use onjeon_contracts::{AssertionOrigin, PremiumObservation, PriceBasis, ReviewStatus};
use onjeon_knowledge_premium::{compare_price, Price, Subtotal};

fn standalone(id: usize, amount: i64) -> PremiumObservation {
    let mut row: PremiumObservation = serde_json::from_str(include_str!(
        "../../../../packages/schemas/codegen/tests/fixtures/PremiumObservation.full.fixture.json"
    ))
    .unwrap();
    row.id = format!("premium:{id:026}");
    row.product_ref = Some(format!("product:fixture-insurer/product-{id}"));
    row.sales_config_ref = Some(format!("sc:{id:026}"));
    row.origin = AssertionOrigin::Pipeline;
    row.review_status = ReviewStatus::Accepted;
    row.review_decision_id = Some("rd:01ARZ3NDEKTSV4RRFFQ69G5FAV".into());
    row.comparison_eligible = true;
    row.components.as_mut().unwrap().truncate(1);
    row.package_binding = Some("none".into());
    row.raw_amount = Some(amount);
    row
}

#[test]
fn premium_raw_is_excluded_from_comparison_sort_subtotal_and_budget() {
    let low = standalone(1, 100_000);
    let high = standalone(2, 200_000);
    let raw: PremiumObservation = serde_json::from_str(include_str!(
        "../../../../packages/schemas/codegen/tests/fixtures/PremiumObservation.raw.fixture.json"
    ))
    .unwrap();
    let mut held = standalone(3, 2);
    held.comparison_eligible = false; // Otherwise identical to an eligible row.
    let mut pending = standalone(4, 3);
    pending.review_status = ReviewStatus::Pending;
    let rows = [
        high.clone(),
        raw.clone(),
        pending.clone(),
        low.clone(),
        held.clone(),
    ];
    let prices = compare_price(&low.id, &rows);
    assert_eq!(
        prices.by_price(),
        [
            Price {
                id: &low.id,
                krw: 100_000
            },
            Price {
                id: &high.id,
                krw: 200_000
            }
        ]
    );
    assert_eq!(
        prices.within_budget(100_000),
        [Price {
            id: &low.id,
            krw: 100_000
        }]
    );
    assert!(prices.within_budget(99_999).is_empty());
    assert_eq!(
        prices.selected_subtotal(&[&raw.id, &high.id, &low.id, &held.id, &pending.id, &low.id]),
        Subtotal {
            known_krw: Some(300_000),
            unpriced_count: 3
        }
    );
    assert_eq!(
        prices.selected_subtotal(&[&raw.id]),
        Subtotal {
            known_krw: None,
            unpriced_count: 1
        }
    );
    assert!(compare_price("absent", &rows).by_price().is_empty());
    assert!(compare_price(&held.id, &rows).by_price().is_empty());
}

#[test]
fn premium_claimed_eligibility_needs_evidence_time_review_and_all_dimensions() {
    let reference = standalone(1, 100);
    let corruptions: &[fn(&mut PremiumObservation)] = &[
        |p| p.conditions = None,
        |p| p.conditions = Some(Default::default()),
        |p| {
            p.conditions
                .as_mut()
                .unwrap()
                .insert("age".into(), "  ".into());
        },
        |p| p.package_binding = None,
        |p| p.package_binding = Some("unknown".into()),
        |p| p.components = None,
        |p| p.source_as_of = None,
        |p| p.missing_dimensions.push("risk_class".into()),
        |p| p.evidence.clear(),
        |p| p.evidence[0].ref_ = "unknown".into(),
        |p| p.observed_at.clear(),
        |p| p.review_decision_id = None,
        |p| p.raw_amount = None,
        |p| p.raw_amount = Some(-1),
    ];
    for (index, corrupt) in corruptions.iter().enumerate() {
        let mut row = standalone(2, 1);
        corrupt(&mut row);
        let rows = [reference.clone(), row];
        assert_eq!(
            compare_price(&reference.id, &rows).by_price(),
            [Price {
                id: &reference.id,
                krw: 100
            }],
            "case {index}"
        );
    }
}

#[test]
fn premium_operations_require_the_selected_basis_date_cycle_and_composition() {
    let reference = standalone(1, 100);
    let changes: &[fn(&mut PremiumObservation)] = &[
        |p| p.comparison_basis_id = Some("other".into()),
        |p| p.price_basis = PriceBasis::TableDerived,
        |p| {
            p.conditions
                .as_mut()
                .unwrap()
                .insert("age".into(), "41".into());
        },
        |p| p.payment_cycle = Some("annual".into()),
        |p| p.source_as_of = Some("2026-07-01".into()),
        |p| p.components.as_mut().unwrap()[0].insured_amount_krw = Some(10),
        |p| p.package_binding = Some("requires_main".into()),
    ];
    for (index, change) in changes.iter().enumerate() {
        let mut row = standalone(2, 1);
        change(&mut row);
        let rows = [reference.clone(), row];
        assert_eq!(
            compare_price(&reference.id, &rows).by_price(),
            [Price {
                id: &reference.id,
                krw: 100
            }],
            "case {index}"
        );
    }
}

#[test]
fn premium_compares_a_whole_bundle_but_adds_only_standalone_prices() {
    let mut reference = standalone(1, 100);
    reference.package_binding = Some("source_bundle".into());
    let mut rider = reference.components.as_ref().unwrap()[0].clone();
    rider.cov_ref.push_str("-rider");
    reference.components.as_mut().unwrap().push(rider);
    let mut row = reference.clone();
    row.components.as_mut().unwrap().reverse();
    row.id = format!("premium:{:026}", 2);
    let rows = [reference.clone(), row];
    let prices = compare_price(&reference.id, &rows);
    assert_eq!(
        prices.by_price(),
        [
            Price {
                id: &reference.id,
                krw: 100
            },
            Price {
                id: &rows[1].id,
                krw: 100
            }
        ]
    );
    assert_eq!(
        prices.selected_subtotal(&[&reference.id]),
        Subtotal {
            known_krw: None,
            unpriced_count: 1
        }
    );
}

#[test]
fn premium_distinguishes_an_evidenced_zero_from_an_unpriced_selection() {
    let zero = standalone(1, 0);
    let mut incomplete = standalone(2, 0);
    incomplete.conditions = None;
    incomplete.missing_dimensions.push("conditions".into());
    incomplete.comparison_eligible = false;
    let rows = [zero.clone(), incomplete.clone()];
    let prices = compare_price(&zero.id, &rows);
    assert_eq!(
        prices.within_budget(0),
        [Price {
            id: &zero.id,
            krw: 0
        }]
    );
    assert_eq!(
        prices.selected_subtotal(&[&zero.id, &incomplete.id]),
        Subtotal {
            known_krw: Some(0),
            unpriced_count: 1
        }
    );
    assert_eq!(
        prices.selected_subtotal(&[&incomplete.id]),
        Subtotal {
            known_krw: None,
            unpriced_count: 1
        }
    );
}
