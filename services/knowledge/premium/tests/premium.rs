use onjeon_contracts::{Assertion, AssertionOrigin, PremiumObservation, PriceBasis, ReviewStatus};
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
    let prices = compare_price(&low.id, &rows, &[]);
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
    assert!(compare_price("absent", &rows, &[]).by_price().is_empty());
    assert!(compare_price(&held.id, &rows, &[]).by_price().is_empty());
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
            compare_price(&reference.id, &rows, &[]).by_price(),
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
            compare_price(&reference.id, &rows, &[]).by_price(),
            [Price {
                id: &reference.id,
                krw: 100
            }],
            "case {index}"
        );
    }
}

#[test]
fn subtotal_counts_each_priced_subject_once_and_holds_competing_revisions() {
    let first = standalone(1, 100);
    let other_product = standalone(2, 250);
    let mut repeat = first.clone();
    repeat.id = format!("premium:{:026}", 3);
    let mut revision = first.clone();
    revision.id = format!("premium:{:026}", 4);
    let source = format!("raw:sha256:{}", "f".repeat(64));
    revision.source_revision = Some(source.clone());
    revision.evidence[0].ref_ = source;

    // A revision can repeat the amount. A conflicting amount can also occur within a revision.
    for (different_revision, coverage_line, amount) in [
        (true, false, 100),
        (true, false, 140),
        (false, false, 140),
        (true, true, 140),
        (false, true, 100),
    ] {
        let mut competing = if different_revision {
            revision.clone()
        } else {
            repeat.clone()
        };
        competing.id = revision.id.clone();
        competing.raw_amount = Some(amount);
        if coverage_line {
            competing.coverage_ref =
                Some(competing.components.as_ref().unwrap()[0].cov_ref.clone());
        }
        let rows = [
            competing.clone(),
            other_product.clone(),
            repeat.clone(),
            first.clone(),
        ];
        let prices = compare_price(&first.id, &rows, &[]);
        assert_eq!(prices.by_price().len(), 4);
        assert_eq!(
            prices.selected_subtotal(&[&first.id, &repeat.id, &other_product.id]),
            Subtotal {
                known_krw: Some(350),
                unpriced_count: 0
            }
        );
        assert_eq!(
            prices.selected_subtotal(&[&competing.id]),
            Subtotal {
                known_krw: Some(i128::from(amount)),
                unpriced_count: 0
            }
        );
        assert_eq!(
            prices.selected_subtotal(&[&first.id, &competing.id, &repeat.id]),
            Subtotal {
                known_krw: None,
                unpriced_count: 1
            }
        );
        assert_eq!(
            prices.selected_subtotal(&[&competing.id, &first.id, &other_product.id]),
            Subtotal {
                known_krw: Some(250),
                unpriced_count: 1
            }
        );
    }
}

// Each insurer's terms use distinct coverage occurrences, including the two riders.
fn insurer_bundle(id: usize, amount: i64) -> PremiumObservation {
    let mut row = standalone(id, amount);
    row.product_ref = Some(format!("product:insurer-{id}/plan"));
    row.package_binding = Some("source_bundle".into());
    let main = row.components.as_ref().unwrap()[0].clone();
    row.components = Some(
        (0..3)
            .map(|index| {
                let mut component = main.clone();
                component.cov_ref = format!("cov:ted:{id:026}/art{index}");
                component.insured_amount_krw = Some(10_000_000);
                component
            })
            .collect(),
    );
    row
}

fn kind_mapping(id: usize, row: &PremiumObservation, index: usize, kind: &str) -> Assertion {
    let mut a: Assertion = serde_json::from_str(include_str!(
        "../../../../packages/schemas/codegen/tests/fixtures/Assertion.relation.fixture.json"
    ))
    .unwrap();
    a.subject = row.components.as_ref().unwrap()[index].cov_ref.clone();
    a.predicate = "maps_to_concept".into();
    a.object = Some(format!("concept:{kind}"));
    a.id = format!("a:{id:026}");
    a.scope.sales_config = row.sales_config_ref.clone();
    a.scope.contract_kind = None;
    a.origin = AssertionOrigin::Pipeline;
    a.review_status = ReviewStatus::Accepted;
    a.review_decision_id = row.review_decision_id.clone();
    a
}

#[test]
fn subtotal_holds_conflicting_whole_product_coverage_targets() {
    let mut first = insurer_bundle(1, 100);
    first.package_binding = Some("none".into());
    let mut repeat = first.clone();
    repeat.id = format!("premium:{:026}", 2);
    repeat.components.as_mut().unwrap().reverse();
    let mut conflict = first.clone();
    conflict.id = format!("premium:{:026}", 3);
    conflict.components.as_mut().unwrap()[2].cov_ref = format!("cov:ted:{:026}/other-rider", 1);

    let mappings = [
        kind_mapping(0, &first, 0, "death"),
        kind_mapping(1, &first, 1, "surgery"),
        kind_mapping(2, &first, 2, "disability"),
        kind_mapping(3, &conflict, 2, "disability"),
    ];
    let rows = [first.clone(), repeat.clone(), conflict.clone()];
    let prices = compare_price(&first.id, &rows, &mappings);
    assert_eq!(prices.by_price().len(), 3);
    assert_eq!(
        prices.selected_subtotal(&[&first.id, &repeat.id]),
        Subtotal {
            known_krw: Some(100),
            unpriced_count: 0
        }
    );
    assert_eq!(
        prices.selected_subtotal(&[&conflict.id, &repeat.id, &first.id]),
        Subtotal {
            known_krw: None,
            unpriced_count: 1
        }
    );
}

#[test]
fn premium_compares_whole_bundles_by_reviewed_kinds_amounts_and_multiplicity() {
    let first = insurer_bundle(1, 100);
    let mut other = insurer_bundle(2, 130);
    let third = insurer_bundle(3, 130);
    let mut mappings = Vec::new();
    for row in [&first, &other, &third] {
        for (index, kind) in ["death", "surgery", "surgery"].into_iter().enumerate() {
            mappings.push(kind_mapping(mappings.len(), row, index, kind));
        }
    }
    other.components.as_mut().unwrap().reverse();
    let mut wrong_amount = other.clone();
    wrong_amount.id = format!("premium:{:026}", 4);
    wrong_amount.components.as_mut().unwrap()[0].insured_amount_krw = Some(20_000_000);
    mappings.last_mut().unwrap().object = Some("concept:death".into());
    let rows = [first.clone(), third, other.clone(), wrong_amount];
    let prices = compare_price(&first.id, &rows, &mappings);
    assert_eq!(
        prices.by_price(),
        [
            Price {
                id: &first.id,
                krw: 100
            },
            Price {
                id: &other.id,
                krw: 130
            }
        ]
    );
    assert_eq!(
        prices.selected_subtotal(&[&first.id]),
        Subtotal {
            known_krw: None,
            unpriced_count: 1
        }
    );

    // Distinct clauses sharing only their names, or an unreviewed/scoped-out mapping,
    // do not establish a common kind.
    assert_eq!(compare_price(&first.id, &rows, &[]).by_price().len(), 1);
    for change in [
        (|a: &mut Assertion| a.review_status = ReviewStatus::Pending) as fn(&mut Assertion),
        |a| a.scope.sales_config = Some(format!("sc:{:026}", 99)),
        |a| a.time.effective_to = Some("2026-01-02".into()),
        |a| a.evidence.clear(),
    ] {
        let mut incomplete = mappings.clone();
        change(&mut incomplete[4]);
        assert_eq!(
            compare_price(&first.id, &rows, &incomplete).by_price(),
            [Price {
                id: &first.id,
                krw: 100
            }]
        );
    }
}

#[test]
fn premium_distinguishes_an_evidenced_zero_from_an_unpriced_selection() {
    let zero = standalone(1, 0);
    let mut incomplete = standalone(2, 0);
    incomplete.conditions = None;
    incomplete.missing_dimensions.push("conditions".into());
    incomplete.comparison_eligible = false;
    let rows = [zero.clone(), incomplete.clone()];
    let prices = compare_price(&zero.id, &rows, &[]);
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
