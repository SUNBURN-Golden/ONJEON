use onjeon_contracts::{
    checks::PremiumComparisonBasis, Assertion, AssertionOrigin, PremiumObservation,
    PublicPriceBasis, ReviewStatus,
};
use onjeon_knowledge_premium::{compare_price, Price, Subtotal};

const BASIS: PremiumComparisonBasis<'_> = PremiumComparisonBasis {
    id: "cb-fixture",
    required_condition_dimensions: &["age", "sex"],
};

fn standalone(id: usize, amount: i64) -> PremiumObservation {
    let mut row: PremiumObservation = serde_json::from_str(include_str!(
        "../../../../packages/schemas/codegen/tests/fixtures/PremiumObservation.full.fixture.json"
    ))
    .unwrap();
    row.id = format!("premium:{id:026}");
    row.product_ref = Some(
        format!("product:fixture-insurer/product-{id}")
            .try_into()
            .unwrap(),
    );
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
fn unknown_cycles_cannot_form_a_comparison_group() {
    for cycle in [
        "unknown",
        "NOT_DISCLOSED",
        "conflicting",
        "Unreadable",
        "not_found",
    ] {
        let mut rows = [standalone(1, 100), standalone(2, 200)];
        for row in &mut rows {
            row.payment_cycle = Some(cycle.into());
        }
        let prices = compare_price(&rows[0].id, &BASIS, &rows, &[]);
        assert!(prices.by_price().is_empty());
        assert_eq!(prices.selected_subtotal(&[&rows[0].id]).known_krw, None);
    }
}

#[test]
fn invalid_nested_amount_or_evidence_disqualifies_derived_prices() {
    let base = standalone(1, 100);
    for (amount, reference, ok) in [
        (100, "", false),
        (-100, base.evidence[0].ref_.as_str(), false),
        (100, base.evidence[0].ref_.as_str(), true),
    ] {
        let mut row = base.clone();
        row.value_state = onjeon_contracts::ValueState::Derived;
        row.derivation_kind = Some(onjeon_contracts::DerivationKind::PeriodTotalOverCount);
        row.derivation=Some(serde_json::from_value(serde_json::json!({"kind":"period_total_over_count","count":2,"result_krw":100,"inputs":[{"amount_krw":amount,"evidence_ref":reference},{"amount_krw":200-amount,"evidence_ref":base.evidence[0].ref_}]})).unwrap());
        assert_eq!(
            compare_price(&row.id, &BASIS, std::slice::from_ref(&row), &[])
                .by_price()
                .len(),
            usize::from(ok)
        );
    }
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
    let prices = compare_price(&low.id, &BASIS, &rows, &[]);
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
    assert!(compare_price("absent", &BASIS, &rows, &[])
        .by_price()
        .is_empty());
    assert!(compare_price(&held.id, &BASIS, &rows, &[])
        .by_price()
        .is_empty());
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
            compare_price(&reference.id, &BASIS, &rows, &[]).by_price(),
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
        |p| p.comparison_basis_id = Some("other".to_owned().try_into().unwrap()),
        |p| p.price_basis = PublicPriceBasis::TableDerived,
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
            compare_price(&reference.id, &BASIS, &rows, &[]).by_price(),
            [Price {
                id: &reference.id,
                krw: 100
            }],
            "case {index}"
        );
    }
}

#[test]
fn premium_operations_reject_equal_unknown_or_incomplete_conditions() {
    let basis = PremiumComparisonBasis {
        id: BASIS.id,
        required_condition_dimensions: &["age", "sex", "risk_class"],
    };
    let mut first = standalone(1, 100);
    let mut second = standalone(2, 200);
    for row in [&mut first, &mut second] {
        row.conditions
            .as_mut()
            .unwrap()
            .insert("risk_class".into(), "not_applicable".into());
    }
    let rows = [first.clone(), second.clone()];
    let prices = compare_price(&first.id, &basis, &rows, &[]);
    assert_eq!(prices.by_price().len(), 2);
    assert_eq!(prices.within_budget(200).len(), 2);
    assert_eq!(
        prices.selected_subtotal(&[&first.id, &second.id]).known_krw,
        Some(300)
    );

    let corruptions: &[fn(&mut PremiumObservation)] = &[
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("sex".into(), "not_disclosed".into());
        },
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("sex".into(), "\tNOT_DISCLOSED ".into());
        },
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("sex".into(), "unknown".into());
        },
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("sex".into(), "not_found".into());
        },
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("sex".into(), "unreadable".into());
        },
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("sex".into(), "conflicting".into());
        },
        |row| {
            row.conditions
                .as_mut()
                .unwrap()
                .insert("channel".into(), "not_disclosed".into());
        },
        |row| {
            row.conditions.as_mut().unwrap().remove("risk_class");
        },
    ];
    for (index, corrupt) in corruptions.iter().enumerate() {
        let mut rows = [first.clone(), second.clone()];
        for row in &mut rows {
            corrupt(row);
            assert!(row.missing_dimensions.is_empty(), "case {index}");
        }
        let prices = compare_price(&first.id, &basis, &rows, &[]);
        assert!(prices.by_price().is_empty(), "case {index}");
        assert!(prices.within_budget(200).is_empty(), "case {index}");
        assert_eq!(
            prices.selected_subtotal(&[&first.id, &second.id]),
            Subtotal {
                known_krw: None,
                unpriced_count: 2,
            },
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
        let prices = compare_price(&first.id, &BASIS, &rows, &[]);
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
    row.product_ref = Some(format!("product:insurer-{id}/plan").try_into().unwrap());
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
    let prices = compare_price(&first.id, &BASIS, &rows, &mappings);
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
fn subtotal_holds_a_selected_configuration_with_a_different_insured_amount() {
    let first = standalone(1, 100);
    let other = standalone(2, 250);
    let mut conflict = first.clone();
    conflict.id = format!("premium:{:026}", 3);
    conflict.components.as_mut().unwrap()[0].insured_amount_krw = Some(20_000_000);
    let rows = [first.clone(), other.clone(), conflict.clone()];
    let prices = compare_price(&first.id, &BASIS, &rows, &[]);
    assert_eq!(
        prices.by_price(),
        [
            Price {
                id: &first.id,
                krw: 100
            },
            Price {
                id: &other.id,
                krw: 250
            }
        ]
    );
    for selected in [
        [first.id.as_str(), conflict.id.as_str()],
        [&conflict.id, &first.id],
    ] {
        assert_eq!(
            prices.selected_subtotal(&selected),
            Subtotal {
                known_krw: None,
                unpriced_count: 1
            }
        );
    }
    assert_eq!(
        prices.selected_subtotal(&[&first.id, &conflict.id, &other.id]),
        Subtotal {
            known_krw: Some(250),
            unpriced_count: 1
        }
    );
    assert_eq!(
        prices.selected_subtotal(&[&first.id]),
        Subtotal {
            known_krw: Some(100),
            unpriced_count: 0
        }
    );

    // An ineligible raw observation for the same configuration (e.g. missing insured amount)
    // also marks the whole sales configuration as one unpriced item when selected alongside it.
    let mut raw_same_config = first.clone();
    raw_same_config.id = format!("premium:{:026}", 4);
    raw_same_config.comparison_eligible = false;
    raw_same_config.missing_dimensions.push("components".into());
    raw_same_config.components.as_mut().unwrap()[0].insured_amount_krw = None;
    let rows_with_raw = [first.clone(), other.clone(), raw_same_config.clone()];
    let prices_with_raw = compare_price(&first.id, &BASIS, &rows_with_raw, &[]);
    assert_eq!(
        prices_with_raw.selected_subtotal(&[&first.id, &raw_same_config.id, &other.id]),
        Subtotal {
            known_krw: Some(250),
            unpriced_count: 1
        }
    );

    // Multi-component standalone configurations where one rider's insured amount differs
    // are dropped from comparison before subtotal and must still count as one unpriced item.
    let mut multi = insurer_bundle(10, 180);
    multi.package_binding = Some("none".into());
    let mut multi_conflict = multi.clone();
    multi_conflict.id = format!("premium:{:026}", 11);
    multi_conflict.components.as_mut().unwrap()[2].insured_amount_krw = Some(25_000_000);
    let multi_rows = [multi.clone(), multi_conflict.clone()];
    let multi_prices = compare_price(&multi.id, &BASIS, &multi_rows, &[]);
    assert_eq!(
        multi_prices.by_price(),
        [Price {
            id: &multi.id,
            krw: 180
        }]
    );
    assert_eq!(
        multi_prices.selected_subtotal(&[&multi.id, &multi_conflict.id]),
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
    let prices = compare_price(&first.id, &BASIS, &rows, &mappings);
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

    let mut invalid = mappings.clone();
    let basis = &mut invalid[3].evidence[0].ref_;
    *basis = basis.replace("#p12", "#p15");
    assert_eq!(
        compare_price(&first.id, &BASIS, &rows, &invalid)
            .by_price()
            .len(),
        1
    );

    invalid[3].evidence.push(mappings[3].evidence[0].clone());
    assert_eq!(
        compare_price(&first.id, &BASIS, &rows, &invalid)
            .by_price()
            .len(),
        1
    );

    // Distinct clauses sharing only their names, or an unreviewed/scoped-out mapping,
    // do not establish a common kind.
    assert_eq!(
        compare_price(&first.id, &BASIS, &rows, &[])
            .by_price()
            .len(),
        1
    );
    for change in [
        (|a: &mut Assertion| a.review_status = ReviewStatus::Pending) as fn(&mut Assertion),
        |a| a.scope.sales_config = Some(format!("sc:{:026}", 99)),
        |a| a.time.effective_to = Some("2026-01-02".into()),
        |a| a.evidence.clear(),
    ] {
        let mut incomplete = mappings.clone();
        change(&mut incomplete[4]);
        assert_eq!(
            compare_price(&first.id, &BASIS, &rows, &incomplete).by_price(),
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
    let prices = compare_price(&zero.id, &BASIS, &rows, &[]);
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

#[test]
fn premium_basis_not_mixed() {
    let reference = standalone(1, 100);
    let changes: &[fn(&mut PremiumObservation)] = &[
        |r| {
            r.conditions
                .as_mut()
                .unwrap()
                .insert("age".into(), "41".into());
        },
        |r| {
            let raw = format!("raw:sha256:{}", "a".repeat(64));
            r.source_revision = Some(raw.clone());
            r.evidence[0].ref_ = raw;
        },
        |r| {
            r.components.as_mut().unwrap()[0].cov_ref =
                "cov:ted:01ARZ3NDEKTSV4RRFFQ69G5FAZ/rider".into()
        },
        |r| r.package_binding = Some("requires_main".into()),
        |r| r.comparison_basis_id = Some("other".to_owned().try_into().unwrap()),
    ];
    for change in changes {
        let mut conflicting = reference.clone();
        conflicting.id = format!("premium:{:026}", 2);
        change(&mut conflicting);
        let rows = [reference.clone(), conflicting.clone()];
        let comparison = compare_price(&reference.id, &BASIS, &rows, &[]);
        assert_eq!(
            comparison.selected_subtotal(&[&reference.id, &conflicting.id]),
            Subtotal {
                known_krw: None,
                unpriced_count: 1
            }
        );
    }

    let mut duplicate = reference.clone();
    duplicate.raw_amount = Some(99);
    let rows = [reference.clone(), duplicate];
    let comparison = compare_price(&reference.id, &BASIS, &rows, &[]);
    assert!(comparison.by_price().is_empty());
    assert!(comparison.within_budget(1000).is_empty());
    assert_eq!(
        comparison.selected_subtotal(&[&reference.id]).known_krw,
        None
    );
}
