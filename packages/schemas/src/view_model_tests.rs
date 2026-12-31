use super::*;

fn assert_violation(violations: Vec<Violation>, rule: &str) {
    assert!(
        violations.iter().any(|violation| violation.rule == rule),
        "expected {rule}, got {violations:?}"
    );
}

#[test]
fn view_and_snapshot_fixtures_pass_the_contract_checks() {
    macro_rules! check_fixture {
        ($name:literal, $check:ident) => {
            assert_eq!(
                $check(&serde_json::from_str(fixture!($name)).unwrap()),
                vec![],
                $name
            );
        };
    }
    check_fixture!("PlanView", check_plan_view);
    check_fixture!("CoverageDetail", check_coverage_detail);
    check_fixture!("CompareView", check_compare_view);
    check_fixture!("ScenarioResult.evaluated", check_scenario_result);
    check_fixture!("EvidenceView", check_evidence_view);
    check_fixture!("NeedResult", check_need_result);
    check_fixture!("ReleaseManifest", check_release_manifest);
    check_fixture!("ContractSnapshot", check_contract_snapshot);
}

#[test]
fn amount_evidence_axes_required() {
    fn exercise<T: DeserializeOwned>(wire: &Value) {
        assert!(serde_json::from_value::<T>(wire.clone()).is_ok());
        for key in ["evidence_kind", "applicability"] {
            let mut missing = wire.clone();
            missing.as_object_mut().unwrap().remove(key);
            assert!(
                serde_json::from_value::<T>(missing).is_err(),
                "missing {key}"
            );
            for value in [json!("invented"), Value::Null] {
                let mut invalid = wire.clone();
                invalid[key] = value;
                assert!(
                    serde_json::from_value::<T>(invalid).is_err(),
                    "invalid {key}"
                );
            }
        }
        for status in ["applies", "not_applies", "unverified"] {
            let mut summary = wire.clone();
            summary["evidence_kind"] = json!("summary");
            summary["applicability"] = json!(status);
            assert_eq!(
                serde_json::from_value::<T>(summary).is_ok(),
                status == "unverified"
            );
        }
    }

    let detail: Value = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    for amount in detail["layers"][1]["lines"][0]["amounts"]
        .as_array()
        .unwrap()
    {
        exercise::<Amount>(amount);
    }
    let comparison: Value = serde_json::from_str(fixture!("CompareView")).unwrap();
    for cell in comparison["axes"][0]["per_column"].as_array().unwrap() {
        exercise::<CompareCell>(cell);
    }
}

#[test]
fn headline_amount_requires_valid_confirmed_scenario_and_terms() {
    let detail: CoverageDetail = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    let amounts = detail.layers[1].lines[0].amounts.as_ref().unwrap();
    assert_eq!(headline_amount_krw(&amounts[1]), None);
    let mut amount = amounts[0].clone();
    for &kind in EvidenceKind::ALL {
        amount.evidence_kind = kind;
        amount.applicability = if kind == EvidenceKind::Summary {
            Applicability::Unverified
        } else {
            Applicability::Applies
        };
        for prefix in ["scenario", "premium", "candidate", "clause"] {
            amount.source = Some(format!("{prefix}:fixture"));
            assert!(check_amount(&amount).is_empty());
            let eligible = prefix == "scenario" && kind == EvidenceKind::Terms;
            assert_eq!(headline_amount_krw(&amount), eligible.then_some(0));
        }
    }
    amount.evidence_kind = EvidenceKind::Terms;
    amount.source = Some("scenario:".into());
    assert_eq!(headline_amount_krw(&amount), None);
    amount.source = Some("scenario:fixture".into());
    amount.display_status = DisplayStatus::DataMissing;
    assert_eq!(headline_amount_krw(&amount), None);
}

#[test]
fn absent_view_money_and_explicit_null_have_distinct_wire_shapes() {
    let missing = serde_json::json!({"display_status": "data_missing", "evidence_kind":"terms", "applicability":"unverified"});
    assert!(serde_json::from_value::<Amount>(missing.clone()).is_ok());
    for key in ["krw", "source"] {
        let mut null_field = missing.clone();
        null_field[key] = Value::Null;
        assert!(serde_json::from_value::<Amount>(null_field).is_err());
    }

    let unavailable = serde_json::json!({
        "display_status": "data_missing",
        "price_unavailable_reason": "unqueried"
    });
    assert!(serde_json::from_value::<PriceLine>(unavailable.clone()).is_ok());
    let mut null_krw = unavailable;
    null_krw["krw"] = Value::Null;
    assert!(serde_json::from_value::<PriceLine>(null_krw).is_err());
}

#[test]
fn serde_rejects_invalid_amount_view_line_and_price_line() {
    let mut amount: Amount =
        serde_json::from_value(json!({"display_status": "data_missing", "evidence_kind":"terms", "applicability":"unverified"})).unwrap();
    amount.krw = Some(0);
    assert!(serde_json::to_value(&amount).is_err());
    assert!(serde_json::from_value::<Amount>(json!({
        "display_status": "data_missing", "evidence_kind":"terms", "applicability":"unverified",
        "krw": 0
    }))
    .is_err());
    amount.display_status = DisplayStatus::Confirmed;
    amount.source = Some("scenario:fixture".into());
    assert_eq!(
        serde_json::from_value::<Amount>(serde_json::to_value(&amount).unwrap()).unwrap(),
        amount
    );

    let detail: CoverageDetail = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    let mut line = detail.layers[0].lines[0].clone();
    assert_eq!(line.display_status, DisplayStatus::Confirmed);
    let mut wire = serde_json::to_value(&line).unwrap();
    line.refs.clear();
    wire["refs"] = json!([]);
    assert!(serde_json::to_value(&line).is_err());
    assert!(serde_json::from_value::<ViewLine>(wire.clone()).is_err());
    let mut nested: Value = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    nested["layers"][0]["lines"][0] = wire;
    assert!(serde_json::from_value::<CoverageDetail>(nested).is_err());

    let plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    let mut price = plan.groups[0].price_line.clone();
    let mut wire = serde_json::to_value(&price).unwrap();
    price.krw = None;
    wire.as_object_mut().unwrap().remove("krw");
    assert!(serde_json::to_value(&price).is_err());
    assert!(serde_json::from_value::<PriceLine>(wire.clone()).is_err());
    let mut nested: Value = serde_json::from_str(fixture!("PlanView")).unwrap();
    nested["groups"][0]["price_line"] = wire;
    assert!(serde_json::from_value::<PlanView>(nested).is_err());
}

#[test]
fn every_diff_type_must_use_its_vocabulary_group() {
    let vocabulary: Value = serde_json::from_str(include_str!("../vocabulary.json")).unwrap();
    let diff_types = vocabulary["axes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|axis| axis["id"] == "diff_type")
        .unwrap()["values"]
        .as_array()
        .unwrap();
    let mut plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    plan.diff.as_mut().unwrap().groups[0].items.truncate(1);
    plan.diff.as_mut().unwrap().groups[0].items[0]
        .amounts
        .clear();
    for entry in diff_types {
        let diff_type = serde_json::from_value(entry["code"].clone()).unwrap();
        let expected: DiffGroup = serde_json::from_value(entry["group"].clone()).unwrap();
        for &group in DiffGroup::ALL {
            let group_under_test = &mut plan.diff.as_mut().unwrap().groups[0];
            group_under_test.group = group;
            group_under_test.items[0].diff_type = diff_type;
            let violations = check_plan_view(&plan);
            if group == expected {
                assert!(violations.is_empty(), "{diff_type:?}: {violations:?}");
            } else {
                assert_eq!(violations.len(), 1, "{diff_type:?} in {group:?}");
                assert_violation(violations, "plan_diff_type_matches_group");
            }
        }
    }
}

#[test]
fn plan_checks_diff_availability_duplicate_groups_and_diff_amounts() {
    let mut plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    plan.diff_available = false;
    assert_violation(check_plan_view(&plan), "plan_diff_is_available");
    plan.diff_available = true;
    let diff = plan.diff.as_mut().unwrap();
    diff.groups.push(diff.groups[0].clone());
    assert_violation(check_plan_view(&plan), "plan_diff_group_unique");
    let diff = plan.diff.as_mut().unwrap();
    diff.groups.pop();
    diff.groups[0].items[0].amounts[0].source = Some("scenario:".into());
    assert_violation(check_plan_view(&plan), "plan_diff_amount_has_source");
    plan.diff = None;
    assert!(check_plan_view(&plan).is_empty()); // Comparison is available via the separate action.
    plan.diff_available = false;
    assert!(check_plan_view(&plan).is_empty());
}

#[test]
fn plan_diff_requires_coverage_and_evidence_even_without_amounts() {
    let plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    for (is_coverage, invalid) in [
        (true, vec![]),
        (true, vec!["cov:latest".into()]),
        (false, vec![]),
        (false, vec!["not-evidence".into()]),
        (
            false,
            vec!["clause:seg:0123456789ab:p12-14:terms:seg-1.0/art7#p15:docproc-text@1.0".into()],
        ),
    ] {
        let mut plan = plan.clone();
        let exclusion = &mut plan.diff.as_mut().unwrap().groups[0].items[1];
        assert_eq!(exclusion.diff_type, DiffType::NewExclusion);
        assert!(exclusion.amounts.is_empty());
        if is_coverage {
            exclusion.coverage_refs = invalid;
        } else {
            exclusion.refs = invalid;
        }
        assert_violation(
            check_plan_view(&plan),
            "plan_diff_item_has_coverage_and_evidence",
        );
    }
}

#[test]
fn unknown_and_incomparable_diffs_cannot_carry_known_amounts() {
    let plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    let mut diff = plan.diff.unwrap();
    let group = &mut diff.groups[0];
    group.group = DiffGroup::CostAndUnknown;
    group.items.truncate(1);
    let confirmed = group.items[0].amounts[0].clone();
    for diff_type in [DiffType::Unknown, DiffType::PriceBasisDiff] {
        diff.groups[0].items[0].diff_type = diff_type;
        for krw in [0, 1_000_000] {
            diff.groups[0].items[0].amounts = vec![Amount {
                krw: Some(krw),
                ..confirmed.clone()
            }];
            assert_violation(check_plan_diff(&diff), "plan_diff_amount_unavailable");
        }
        for amounts in [
            vec![],
            vec![Amount {
                display_status: DisplayStatus::DataMissing,
                krw: None,
                source: None,
                ..confirmed.clone()
            }],
        ] {
            diff.groups[0].items[0].amounts = amounts;
            assert!(check_plan_diff(&diff).is_empty());
        }
    }
}

#[test]
fn budget_and_current_payment_use_only_exact_krw() {
    let mut wire: Value = serde_json::from_str(fixture!("PlanView")).unwrap();
    wire["budget"]["value_krw"] = json!(150_001);
    for key in ["value_man", "min_man", "max_man", "step_man"] {
        wire["budget"][key] = json!(0);
    }
    wire["budget"]["current_paid"]["man"] = json!(0);
    let plan: PlanView = serde_json::from_value(wire).unwrap();
    let budget = serde_json::to_value(&plan.budget).unwrap();
    assert_eq!(budget["value_krw"], json!(150_001));
    assert_eq!(budget["current_paid"]["krw"], json!(120_000));
    assert_eq!(budget.as_object().unwrap().len(), 6);
    assert_eq!(budget["current_paid"].as_object().unwrap().len(), 3);
    assert!(check_plan_view(&plan).is_empty());
    for invalidate in [
        |budget: &mut Budget| budget.value_krw = -1,
        |budget: &mut Budget| budget.min_krw = -1,
        |budget: &mut Budget| budget.max_krw = MAX_KRW + 1,
        |budget: &mut Budget| budget.step_krw = -1,
        |budget: &mut Budget| budget.current_paid.as_mut().unwrap().krw = MAX_KRW + 1,
    ] {
        let mut plan = plan.clone();
        invalidate(&mut plan.budget);
        assert_violation(check_plan_view(&plan), "plan_budget_uses_exact_krw");
    }
    let mut plan = plan;
    plan.budget.current_paid = None;
    assert!(check_plan_view(&plan).is_empty());
}

#[test]
fn confirmed_zero_price_requires_candidates_and_premium_observations() {
    let mut plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    let price = &mut plan.groups[0].price_line;
    price.krw = Some(vec![0]);
    let observations = price.premium_observation_ids.as_mut().unwrap();
    observations.truncate(1);
    let observations = observations.clone();
    for count in [None, Some(0), Some(-1)] {
        plan.groups[0].price_line.candidates = count;
        assert_violation(check_plan_view(&plan), "plan_price_candidate_count");
    }
    plan.groups[0].price_line.candidates = Some(1);
    for refs in [
        vec![],
        vec!["premium:malformed".into()],
        vec!["a:01ARZ3NDEKTSV4RRFFQ69G5FAV".into()],
    ] {
        plan.groups[0].price_line.premium_observation_ids = Some(refs);
        assert_violation(check_plan_view(&plan), "plan_price_observation_refs");
    }
    plan.groups[0].price_line.premium_observation_ids = Some(observations);
    plan.groups[1].price_line.candidates = Some(0);
    assert!(check_plan_view(&plan).is_empty());
    assert!(serde_json::to_value(&plan).is_ok());
}

#[test]
fn price_wire_requires_distinct_observations_and_enough_candidates_for_a_range() {
    let plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    let price = &plan.groups[0].price_line;
    let refs = price.premium_observation_ids.as_ref().unwrap();
    for (count, refs, rule) in [
        (1, refs.clone(), "plan_price_candidate_count"),
        (2, vec![refs[0].clone()], "plan_price_observation_refs"),
        (2, vec![refs[0].clone(); 2], "plan_price_observation_refs"),
        (
            3,
            vec![
                refs[0].clone(),
                refs[1].clone(),
                "premium:01H8XGJWBWBAQ4Z4RN3XPQ3BDX".into(),
            ],
            "plan_price_observation_refs",
        ),
        (
            2,
            vec![refs[0].clone(), "premium:malformed".into()],
            "plan_price_observation_refs",
        ),
    ] {
        let mut wire = serde_json::to_value(price).unwrap();
        wire["candidates"] = json!(count);
        wire["premium_observation_ids"] = json!(refs);
        let invalid_price = PriceLine {
            candidates: Some(count),
            premium_observation_ids: Some(refs),
            ..price.clone()
        };
        let incoming = serde_json::from_value::<PriceLine>(wire).unwrap_err();
        assert!(incoming.to_string().contains(rule), "{incoming}");
        let outgoing = serde_json::to_value(&invalid_price).unwrap_err();
        assert!(outgoing.to_string().contains(rule), "{outgoing}");
    }
    let mut price = price.clone();
    price.candidates = Some(2);
    price.krw.as_mut().unwrap().reverse();
    price.premium_observation_ids.as_mut().unwrap().reverse();
    assert_eq!(
        serde_json::from_value::<PriceLine>(serde_json::to_value(&price).unwrap()).unwrap(),
        price
    );
}

#[test]
fn plan_checks_displayed_and_unavailable_prices() {
    let plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    let price = &plan.groups[0].price_line;
    let mut missing_reason = plan.clone();
    missing_reason.groups[1].price_line.price_unavailable_reason = None;
    assert_violation(
        check_plan_view(&missing_reason),
        "plan_price_has_basis_or_unavailable_reason",
    );

    let mut price_with_no_basis = price.clone();
    price_with_no_basis.basis = None;
    let mut price_with_bad_date = price.clone();
    price_with_bad_date.as_of = Some("2026-02-29".into());
    let mut price_with_unavailable_reason = price.clone();
    price_with_unavailable_reason.price_unavailable_reason =
        plan.groups[1].price_line.price_unavailable_reason;
    let mut unavailable_with_prices = price_with_unavailable_reason.clone();
    unavailable_with_prices.display_status = DisplayStatus::DataMissing;
    for invalid in [
        price_with_no_basis,
        price_with_bad_date,
        price_with_unavailable_reason,
        unavailable_with_prices,
        PriceLine {
            krw: None,
            ..price.clone()
        },
    ]
    .into_iter()
    .chain(
        [vec![], vec![0, 1, 2], vec![-1]]
            .into_iter()
            .map(|krw| PriceLine {
                krw: Some(krw),
                ..price.clone()
            }),
    ) {
        let mut plan = plan.clone();
        plan.groups[0].price_line = invalid;
        assert!(serde_json::to_value(&plan).is_err());
        assert_violation(
            check_plan_view(&plan),
            "plan_price_has_basis_or_unavailable_reason",
        );
    }
    for krw in [vec![0], vec![21_049, 21_050], vec![21_050, 21_049]] {
        let mut plan = plan.clone();
        let price = &mut plan.groups[0].price_line;
        price.krw = Some(krw.clone());
        price
            .premium_observation_ids
            .as_mut()
            .unwrap()
            .truncate(krw.len());
        let wire = serde_json::to_value(&plan).unwrap();
        assert_eq!(
            wire["groups"][0]["price_line"]["krw"],
            serde_json::json!(krw)
        );
        assert!(wire["groups"][0]["price_line"].get("man").is_none());
        assert!(check_plan_view(&plan).is_empty());
    }
}

#[test]
fn plan_krw_preserves_adjacent_amounts_through_the_wire_limit() {
    let mut plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    let krw = [MAX_KRW - 1, MAX_KRW];
    let price = &mut plan.groups[0].price_line;
    price.krw = Some(krw.to_vec());
    plan.budget.value_krw = MAX_KRW;
    let decoded: PlanView = serde_json::from_str(&serde_json::to_string(&plan).unwrap()).unwrap();
    assert_eq!(
        decoded.groups[0].price_line.krw.as_deref(),
        Some(krw.as_slice())
    );
    assert_eq!(decoded.budget.value_krw, MAX_KRW);
    assert!(check_plan_view(&decoded).is_empty());

    plan.budget.value_krw = MAX_KRW + 1;
    let price = &mut plan.groups[0].price_line;
    let unsafe_krw = [MAX_KRW + 1, MAX_KRW + 2];
    price.krw = Some(unsafe_krw.to_vec());
    let violations = check_plan_view(&plan);
    assert_eq!(violations.len(), 2, "{violations:?}");
    assert_violation(violations.clone(), "plan_budget_uses_exact_krw");
    assert_violation(violations, "plan_price_has_basis_or_unavailable_reason");
}

#[test]
fn shared_krw_limit_applies_to_amounts_outside_plan_prices() {
    let mut detail: CoverageDetail = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    detail.layers[1].lines[0].amounts.as_mut().unwrap()[0].krw = Some(MAX_KRW + 1);
    assert_violation(
        check_coverage_detail(&detail),
        "coverage_line_values_have_sources",
    );

    let mut scenario: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    let evaluation = scenario.evaluation.as_mut().unwrap();
    evaluation.payout.amount.as_mut().unwrap().krw = Some(MAX_KRW + 1);
    assert_violation(check_scenario_result(&scenario), "amount_out_krw_range");

    let mut snapshot: ContractSnapshot =
        serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    snapshot.components[0].insured_amount_krw = Some(MAX_KRW + 1);
    assert_violation(
        check_contract_snapshot(&snapshot),
        "contract_component_valid",
    );

    let mut premium: PremiumObservation =
        serde_json::from_str(fixture!("PremiumObservation.full")).unwrap();
    premium.raw_amount = Some(MAX_KRW + 1);
    premium.components.as_mut().unwrap()[0].insured_amount_krw = Some(MAX_KRW + 1);
    let violations = check_premium_observation(&premium);
    assert_violation(violations.clone(), "chk_premium_amount_range");
    assert_violation(violations, "chk_premium_priced_subject");
}

#[test]
fn plan_checks_nested_reasons_and_unresolved_references() {
    let mut plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    plan.groups[0].need.as_mut().unwrap().reasons[0]
        .assertion_refs
        .clear();
    assert_violation(check_plan_view(&plan), "need_reason_has_basis_by_kind");
    plan.groups[1].unresolved_items[0].refs[0] = "unresolved".into();
    assert_violation(check_plan_view(&plan), "plan_unresolved_refs_valid");
    plan.groups[0].need = None;
    plan.groups[1].unresolved_items[0].refs.clear();
    assert!(check_plan_view(&plan).is_empty());
}

#[test]
fn coverage_checks_line_refs_amounts_and_value_sources() {
    let detail: CoverageDetail = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    for refs in [
        vec![],
        vec!["clause:seg:0123456789ab:p12-14:terms:seg-1.0/art7#p15:docproc-text@1.0".into()],
    ] {
        let mut detail = detail.clone();
        detail.layers[0].lines[0].refs = refs;
        assert_violation(check_coverage_detail(&detail), "coverage_line_has_evidence");
    }
    let mut bad_amount = detail.clone();
    bad_amount.layers[1].lines[0].amounts.as_mut().unwrap()[0].source = Some("scenario: ".into());
    assert_violation(
        check_coverage_detail(&bad_amount),
        "coverage_line_values_have_sources",
    );
    let mut bad_value = detail.clone();
    bad_value.layers[1].lines[0].values.as_mut().unwrap()[0].source = "".into();
    assert_violation(
        check_coverage_detail(&bad_value),
        "coverage_line_values_have_sources",
    );
    let mut misordered = detail;
    misordered.layers.swap(0, 1);
    assert_violation(
        check_coverage_detail(&misordered),
        "coverage_exclusion_layer_position",
    );
}

#[test]
fn missing_display_data_rejects_zero_at_each_amount_boundary() {
    let zero = Amount {
        display_status: DisplayStatus::Confirmed,
        krw: Some(0),
        source: Some("scenario:fixture".into()),
        evidence_kind: EvidenceKind::Terms,
        applicability: Applicability::Applies,
    };
    let missing = Amount {
        display_status: DisplayStatus::DataMissing,
        krw: None,
        source: None,
        ..zero.clone()
    };
    let mut coverage: CoverageDetail = serde_json::from_str(fixture!("CoverageDetail")).unwrap();
    let mut comparison: CompareView = serde_json::from_str(fixture!("CompareView")).unwrap();
    let mut scenario: ScenarioResult =
        serde_json::from_str(fixture!("ScenarioResult.evaluated")).unwrap();
    let mut plan: PlanView = serde_json::from_str(fixture!("PlanView")).unwrap();
    coverage.layers[1].lines[0].amounts = Some(vec![]);
    comparison.axes[0].per_column[0].amounts = Some(vec![]);

    let invalid_amounts = DisplayStatus::ALL
        .iter()
        .copied()
        .filter(|status| *status != DisplayStatus::Confirmed)
        .map(|display_status| Amount {
            display_status,
            ..zero.clone()
        })
        .chain([
            Amount {
                krw: None,
                ..zero.clone()
            },
            Amount {
                source: None,
                ..zero.clone()
            },
        ])
        .collect::<Vec<_>>();
    macro_rules! check_amounts {
        ($document:ident, $field:expr, $check:ident, $rule:literal $(, $parent_status:expr)?) => {
            $field = vec![zero.clone()];
            assert!($check(&$document).is_empty());
            for amount in &invalid_amounts {
                $field = vec![amount.clone()];
                assert_violation($check(&$document), $rule);
            }
            $(
                $parent_status = DisplayStatus::DataMissing;
                $field = vec![zero.clone()];
                assert_violation($check(&$document), $rule);
            )?
            $field = vec![missing.clone()];
            assert!($check(&$document).is_empty());
        };
    }
    check_amounts!(
        coverage,
        *coverage.layers[1].lines[0].amounts.as_mut().unwrap(),
        check_coverage_detail,
        "coverage_line_values_have_sources",
        coverage.layers[1].lines[0].display_status
    );
    check_amounts!(
        comparison,
        *comparison.axes[0].per_column[0].amounts.as_mut().unwrap(),
        check_compare_view,
        "compare_cell_amount_has_source",
        comparison.axes[0].per_column[0].display_status
    );
    check_amounts!(
        scenario,
        scenario.explain.as_mut().unwrap().amounts,
        check_scenario_result,
        "scenario_explain_amount_matches_state",
        scenario.display_status
    );
    check_amounts!(
        plan,
        plan.diff.as_mut().unwrap().groups[0].items[0].amounts,
        check_plan_view,
        "plan_diff_amount_has_source"
    );
}

#[test]
fn compare_cells_need_evidence_for_facts_applicability_and_amounts() {
    let view: CompareView = serde_json::from_str(fixture!("CompareView")).unwrap();
    for status in [DisplayStatus::Confirmed, DisplayStatus::NotApplicable] {
        for refs in [None, Some(vec![]), Some(vec!["not-evidence".into()])] {
            let mut view = view.clone();
            let cell = &mut view.axes[0].per_column[0];
            cell.display_status = status;
            cell.applicability = Applicability::Unverified;
            cell.refs = refs;
            assert_violation(check_compare_view(&view), "compare_cell_has_evidence");
        }
    }
    let mut view = view;
    view.axes[0].per_column[1].evidence_kind = EvidenceKind::Terms;
    for applicability in [Applicability::Applies, Applicability::NotApplies] {
        view.axes[0].per_column[1].applicability = applicability;
        assert_violation(check_compare_view(&view), "compare_cell_has_evidence");
    }
    view.axes[0].per_column[1].applicability = Applicability::Unverified;
    view.axes[0].per_column[1].amounts = Some(vec![Amount {
        display_status: DisplayStatus::DataMissing,
        krw: None,
        source: None,
        evidence_kind: EvidenceKind::Summary,
        applicability: Applicability::Unverified,
    }]);
    assert!(check_compare_view(&view).is_empty());

    view.axes[0].per_column[1].display_status = DisplayStatus::UnderReview;
    let amount = Amount {
        display_status: DisplayStatus::Confirmed,
        krw: Some(0),
        source: Some("scenario:fixture".into()),
        evidence_kind: EvidenceKind::Terms,
        applicability: Applicability::Applies,
    };
    view.axes[0].per_column[1].amounts = Some(vec![amount.clone()]);
    assert_violation(check_compare_view(&view), "compare_cell_has_evidence");
    view.axes[0].per_column[1].refs = view.axes[0].per_column[0].refs.clone();
    for kind in ["scenario", "premium", "candidate", "clause"] {
        view.axes[0].per_column[1].amounts = Some(vec![Amount {
            source: Some(format!("{kind}:fixture")),
            ..amount.clone()
        }]);
        assert!(check_compare_view(&view).is_empty());
    }
    for bad in [
        Amount {
            source: Some("estimated:fixture".into()),
            ..amount.clone()
        },
        Amount {
            source: Some("scenario:".into()),
            ..amount.clone()
        },
        Amount {
            krw: Some(-1),
            ..amount
        },
    ] {
        view.axes[0].per_column[1].amounts = Some(vec![bad]);
        assert_violation(check_compare_view(&view), "compare_cell_amount_has_source");
    }
}

#[test]
fn compare_rejects_dropped_duplicate_and_unknown_columns_or_prices() {
    let view: CompareView = serde_json::from_str(fixture!("CompareView")).unwrap();
    let mut duplicate_column = view.clone();
    duplicate_column.columns.push(view.columns[0].clone());
    assert_violation(
        check_compare_view(&duplicate_column),
        "compare_columns_unique",
    );

    let mut omitted_cell = view.clone();
    omitted_cell.axes[0].per_column.pop();
    assert_violation(
        check_compare_view(&omitted_cell),
        "compare_cells_match_columns",
    );
    let mut foreign_cell = view.clone();
    foreign_cell.axes[0].per_column[0].sc_id = "sc:01J0000000000000000000000A".into();
    assert_violation(
        check_compare_view(&foreign_cell),
        "compare_cells_match_columns",
    );
    let mut duplicate_cell = view.clone();
    duplicate_cell.axes[0]
        .per_column
        .push(view.axes[0].per_column[0].clone());
    assert_violation(
        check_compare_view(&duplicate_cell),
        "compare_cells_match_columns",
    );

    let mut wrong_basis = view.clone();
    wrong_basis.comparison_basis_id = Some("other-basis".into());
    assert_violation(
        check_compare_view(&wrong_basis),
        "compare_price_matches_basis",
    );
    let mut double_counted = view.clone();
    double_counted
        .price
        .as_mut()
        .unwrap()
        .comparable_columns
        .push(view.columns[1].sc_id.clone());
    assert_violation(
        check_compare_view(&double_counted),
        "compare_price_partitions_columns",
    );
    let mut missing_price = view;
    missing_price
        .price
        .as_mut()
        .unwrap()
        .unpriced_columns
        .clear();
    assert_violation(
        check_compare_view(&missing_price),
        "compare_price_partitions_columns",
    );
    missing_price.price = None;
    assert!(check_compare_view(&missing_price).is_empty());
}

#[test]
fn evidence_requires_matching_entry_point_and_typed_chain_steps() {
    let view: EvidenceView = serde_json::from_str(fixture!("EvidenceView")).unwrap();
    let mut empty = view.clone();
    empty.chain.clear();
    assert_violation(check_evidence_view(&empty), "evidence_chain_starts_at_ref");
    let mut wrong_head = view.clone();
    wrong_head.ref_ = view.chain[1].ref_.clone();
    assert_violation(
        check_evidence_view(&wrong_head),
        "evidence_chain_starts_at_ref",
    );
    let mut wrong_level = view;
    wrong_level.chain[2].level = "criterion".into();
    assert_violation(
        check_evidence_view(&wrong_level),
        "evidence_chain_ref_matches_level",
    );
}

#[test]
fn evidence_checks_document_links_and_quote_provenance() {
    let mut view: EvidenceView = serde_json::from_str(fixture!("EvidenceView")).unwrap();
    view.quote_shown = true;
    assert!(check_evidence_view(&view).is_empty());
    for (index, new_ref) in [
        (1, "seg:0123456789ab:p12-16:terms:seg-1.0"),
        (
            2,
            "raw:sha256:1123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        ),
        (
            3,
            "obs:src:org:fixture/web/1/2026-10-01T09:00:00Z/1123456789abcdef",
        ),
    ] {
        let mut broken = view.clone();
        broken.chain[index].ref_ = new_ref.into();
        assert_violation(check_evidence_view(&broken), "evidence_document_chain_link");
    }
    let mut truncated = view.clone();
    truncated.chain.pop();
    assert_violation(
        check_evidence_view(&truncated),
        "evidence_document_chain_link",
    );
    view.chain.insert(
        2,
        ChainStep {
            level: "edition".into(),
            ref_: "ted:01BX5ZZKBKACTAV9WEVGEMMVRY".into(),
            display: "fixture edition".into(),
            source_url: None,
            observed_at: None,
        },
    );
    assert!(check_evidence_view(&view).is_empty());
    view.chain.remove(0);
    view.ref_ = view.chain[0].ref_.clone();
    assert_violation(check_evidence_view(&view), "evidence_quote_has_clause");
    view.quote_shown = false;
    assert!(check_evidence_view(&view).is_empty());
}

#[test]
fn need_reasons_require_the_basis_for_each_statement_kind() {
    let mut result: NeedResult = serde_json::from_str(fixture!("NeedResult")).unwrap();
    let fact = result.reasons.remove(0);
    let unknown = result.reasons.remove(0);
    assert_violation(check_need_result(&result), "need_has_reasons");
    let base = NeedReason {
        assertion_refs: vec![],
        ..fact.clone()
    };
    let remove_basis = [
        (fact, base.clone()),
        (
            unknown.clone(),
            NeedReason {
                unknown_overlap: Some(vec![]),
                ..unknown
            },
        ),
        (
            NeedReason {
                statement_kind: "user_assumption".into(),
                user_assumption_ref: Some("assume:01J0000000000000000000000A@1".into()),
                ..base.clone()
            },
            NeedReason {
                statement_kind: "user_assumption".into(),
                user_assumption_ref: Some("assume:01J0000000000000000000000A@x".into()),
                ..base.clone()
            },
        ),
        (
            NeedReason {
                statement_kind: "calc_result".into(),
                eval_ref: Some("eval:01J0000000000000000000000A".into()),
                ..base.clone()
            },
            NeedReason {
                statement_kind: "calc_result".into(),
                ..base.clone()
            },
        ),
        (
            NeedReason {
                statement_kind: "criteria_eval".into(),
                criterion_version_ref: Some("crit:diag@1".into()),
                ..base.clone()
            },
            NeedReason {
                statement_kind: "criteria_eval".into(),
                ..base.clone()
            },
        ),
    ];
    result.criteria_release_id = Some("crel:20261001-1".into());
    for (good, bad) in remove_basis {
        result.reasons = vec![good];
        assert!(
            check_need_result(&result).is_empty(),
            "{:?}",
            result.reasons
        );
        let good = result.reasons[0].clone();
        result.reasons[0].evidence.push("garbled evidence".into());
        assert_violation(check_need_result(&result), "need_reason_has_basis_by_kind");
        result.reasons = vec![bad];
        assert_violation(check_need_result(&result), "need_reason_has_basis_by_kind");
        result.reasons = vec![NeedReason {
            statement_kind: "new_kind".into(),
            ..good
        }];
        assert_violation(check_need_result(&result), "need_reason_has_basis_by_kind");
    }
    result.criteria_release_id = None;
    result.reasons = vec![NeedReason {
        statement_kind: "criteria_eval".into(),
        criterion_version_ref: Some("crit:diag@1".into()),
        ..base
    }];
    assert_violation(check_need_result(&result), "need_criteria_has_release");
}

#[test]
fn public_need_reasons_require_checked_request_assumptions_and_other_bases() {
    use std::collections::BTreeMap;

    let mut result: PublicNeedResult = serde_json::from_str(fixture!("PublicNeedResult")).unwrap();
    let assumptions = BTreeMap::from([("monthly_budget".to_owned(), serde_json::json!(100_000))]);
    assert!(check_public_need_result(&result, &assumptions).is_empty());
    assert_violation(
        check_public_need_result(&result, &BTreeMap::new()),
        "need_reason_has_basis_by_kind",
    );
    let key = result.reasons[1].request_assumption_key.take();
    assert_violation(
        check_public_need_result(&result, &assumptions),
        "need_reason_has_basis_by_kind",
    );
    result.reasons[1].request_assumption_key = key;

    let mut broken_fact = result.clone();
    broken_fact.reasons[0].assertion_refs.clear();
    assert_violation(
        check_public_need_result(&broken_fact, &assumptions),
        "need_reason_has_basis_by_kind",
    );
    let mut broken_unknown = result.clone();
    broken_unknown.reasons[2].unknown_overlap = Some(vec![]);
    assert_violation(
        check_public_need_result(&broken_unknown, &assumptions),
        "need_reason_has_basis_by_kind",
    );
    result.reasons[1].evidence.push("invalid evidence".into());
    assert_violation(
        check_public_need_result(&result, &assumptions),
        "need_reason_has_basis_by_kind",
    );
    result.reasons[1].evidence.clear();
    result.reasons[1].request_assumption_key = None;
    result.reasons[1].statement_kind = "calc_result".into();
    assert_violation(
        check_public_need_result(&result, &assumptions),
        "need_reason_has_basis_by_kind",
    );
    result.reasons[1].eval_ref = Some("eval:01J0000000000000000000000A".into());
    assert!(check_public_need_result(&result, &assumptions).is_empty());
    result.reasons[1].statement_kind = "criteria_eval".into();
    result.reasons[1].eval_ref = None;
    assert_violation(
        check_public_need_result(&result, &assumptions),
        "need_reason_has_basis_by_kind",
    );
    result.reasons[1].criterion_version_ref = Some("crit:diag@1".into());
    assert_eq!(
        check_public_need_result(&result, &assumptions)[0].rule,
        "need_criteria_has_release"
    );
    result.criteria_release_id = Some("crel:20261001-1".into());
    assert!(check_public_need_result(&result, &assumptions).is_empty());

    result.reasons.clear();
    assert_violation(
        check_public_need_result(&result, &assumptions),
        "need_has_reasons",
    );
}

#[test]
fn release_manifest_checks_canonical_members_and_hashes() {
    let mut manifest: ReleaseManifest = serde_json::from_str(fixture!("ReleaseManifest")).unwrap();
    let nodes = ["node:a", "node:b"].map(|id| PublicIdentifier::try_from(id.to_owned()).unwrap());
    manifest.members.nodes = nodes.to_vec();
    assert!(check_release_manifest(&manifest).is_empty());
    for ids in [[&nodes[1], &nodes[0]], [&nodes[0], &nodes[0]]] {
        manifest.members.nodes = ids.into_iter().cloned().collect();
        assert_violation(
            check_release_manifest(&manifest),
            "release_members_sorted_unique",
        );
    }
    manifest
        .rule_files
        .insert("rules/bad.json".into(), "missing-hash".into());
    assert_violation(check_release_manifest(&manifest), "release_hashes_valid");
    manifest.rule_files.remove("rules/bad.json");
    let mut bad_hash = manifest.clone();
    bad_hash.content_sha256.make_ascii_uppercase();
    assert_violation(check_release_manifest(&bad_hash), "release_hashes_valid");
    let mut bad_model = manifest.clone();
    bad_model.model_versions[0].model_ref_hash.clear();
    assert_violation(check_release_manifest(&bad_model), "release_hashes_valid");
    manifest
        .rule_files
        .insert(" ".into(), manifest.content_sha256.clone());
    assert_violation(check_release_manifest(&manifest), "release_hashes_valid");
}

#[test]
fn release_manifest_checks_withdrawal_and_supersession() {
    let mut manifest: ReleaseManifest = serde_json::from_str(fixture!("ReleaseManifest")).unwrap();
    manifest.superseded_by = Some(manifest.release_id.clone());
    assert_violation(
        check_release_manifest(&manifest),
        "release_cannot_supersede_itself",
    );
    manifest.superseded_by = Some("rel:20261002-1".into());
    manifest.withdrawal_reason = Some("fixture correction".into());
    assert_violation(
        check_release_manifest(&manifest),
        "release_withdrawal_has_time_and_reason",
    );
    manifest.withdrawn_at = Some("2026-10-02T12:00:00+09:00".into());
    assert!(check_release_manifest(&manifest).is_empty());
    for reason in [None, Some(" ".into())] {
        manifest.withdrawal_reason = reason;
        assert_violation(
            check_release_manifest(&manifest),
            "release_withdrawal_has_time_and_reason",
        );
    }
    manifest.withdrawal_reason = Some("fixture correction".into());
    manifest.withdrawn_at = Some("2026-10-32T12:00:00Z".into());
    assert_violation(
        check_release_manifest(&manifest),
        "release_withdrawal_has_time_and_reason",
    );
    manifest.frozen_at = "2026-02-30T09:00:00Z".into();
    assert_violation(
        check_release_manifest(&manifest),
        "release_timestamps_valid",
    );
}

#[test]
fn snapshot_deserializes_only_private_policy_and_health_sensitivity() {
    let base: serde_json::Value = serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    for expected in [
        ContractSnapshotSensitivity::PrivatePolicy,
        ContractSnapshotSensitivity::PrivateHealth,
    ] {
        let mut wire = base.clone();
        wire["sensitivity"] = expected.as_str().into();
        let snapshot = serde_json::from_value::<ContractSnapshot>(wire.clone()).unwrap();
        assert_eq!(snapshot.sensitivity, expected);
        assert_eq!(serde_json::to_value(snapshot).unwrap(), wire);
    }
    for invalid in ["public_product", "genetic_private", "unknown"] {
        let mut wire = base.clone();
        wire["sensitivity"] = invalid.into();
        assert!(
            serde_json::from_value::<ContractSnapshot>(wire).is_err(),
            "{invalid}"
        );
    }
}

#[test]
fn snapshot_checks_edition_evidence_and_periods() {
    let mut snapshot: ContractSnapshot =
        serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    snapshot.applied_editions[0].to = Some(snapshot.applied_editions[0].from.clone());
    assert!(check_contract_snapshot(&snapshot).is_empty());
    for end in ["2024-02-30", "2023-12-31"] {
        snapshot.applied_editions[0].to = Some(end.into());
        assert_violation(
            check_contract_snapshot(&snapshot),
            "contract_edition_period_valid",
        );
    }
    snapshot.applied_editions[0].basis_evidence.clear();
    assert_violation(
        check_contract_snapshot(&snapshot),
        "contract_edition_has_evidence",
    );
    snapshot.sales_config_ref.match_ = ContractVersionMatch::Unmatched;
    snapshot.applied_editions.clear();
    assert!(check_contract_snapshot(&snapshot).is_empty());
}

#[test]
fn snapshot_checks_condition_and_usage_metadata() {
    let mut snapshot: ContractSnapshot =
        serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    let good_condition = snapshot.special_conditions[0].clone();
    for bad in [
        SnapshotSpecialCondition {
            kind: "contains spaces".into(),
            ..good_condition.clone()
        },
        SnapshotSpecialCondition {
            cov_ref: Some("cov:broken".into()),
            ..good_condition.clone()
        },
        SnapshotSpecialCondition {
            basis_evidence: Some("garbled evidence".into()),
            ..good_condition
        },
    ] {
        snapshot.special_conditions[0] = bad;
        assert_violation(
            check_contract_snapshot(&snapshot),
            "contract_special_condition_valid",
        );
    }
    snapshot.special_conditions.clear();
    let good_counter = snapshot.usage_counters[0].clone();
    for bad in [
        SnapshotUsageCounter {
            kind: "contains spaces".into(),
            ..good_counter.clone()
        },
        SnapshotUsageCounter {
            count: -1,
            ..good_counter.clone()
        },
        SnapshotUsageCounter {
            as_of: Some("2026-02-30".into()),
            ..good_counter.clone()
        },
        SnapshotUsageCounter {
            period_basis: Some(" ".into()),
            ..good_counter.clone()
        },
        SnapshotUsageCounter {
            basis_evidence: Some("garbled evidence".into()),
            ..good_counter
        },
    ] {
        snapshot.usage_counters[0] = bad;
        assert_violation(
            check_contract_snapshot(&snapshot),
            "contract_usage_counter_valid",
        );
    }
    snapshot.usage_counters.clear();
    assert!(check_contract_snapshot(&snapshot).is_empty());
}

#[test]
fn snapshot_checks_component_amounts_and_user_confirmation() {
    let snapshot: ContractSnapshot = serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    let component = &snapshot.components[0];
    for invalid in [
        SnapshotComponent {
            cov_ref: "cov:latest".into(),
            ..component.clone()
        },
        SnapshotComponent {
            insured_amount_krw: Some(-1),
            ..component.clone()
        },
        SnapshotComponent {
            as_of: "2026-10-32".into(),
            ..component.clone()
        },
    ] {
        let mut snapshot = snapshot.clone();
        snapshot.components[0] = invalid;
        assert_violation(
            check_contract_snapshot(&snapshot),
            "contract_component_valid",
        );
    }
    let mut snapshot = snapshot;
    snapshot.components[0].confirm_party = ConfirmParty::Document;
    assert_violation(
        check_contract_snapshot(&snapshot),
        "contract_component_confirmed_by_user",
    );
    snapshot.components[0].fact_source = FactSource::PdfExtracted;
    snapshot.user_confirmed_at = None;
    assert!(check_contract_snapshot(&snapshot).is_empty());
    snapshot.user_confirmed_at = Some("2026-10-01".into());
    assert_violation(
        check_contract_snapshot(&snapshot),
        "contract_confirmation_time_valid",
    );
}

#[test]
fn snapshot_component_amount_follows_value_state_and_keeps_unknown_reason() {
    let snapshot: ContractSnapshot = serde_json::from_str(fixture!("ContractSnapshot")).unwrap();
    assert!(check_contract_snapshot(&snapshot).is_empty());

    for state in [ValueState::Observed, ValueState::Derived] {
        let mut known = snapshot.clone();
        known.components[0].value_state = state;
        assert!(check_contract_snapshot(&known).is_empty(), "{state:?}");

        known.components[0].insured_amount_krw = None;
        assert_violation(
            check_contract_snapshot(&known),
            "chk_contract_component_amount_matches_value_state",
        );

        let mut with_reason = snapshot.clone();
        with_reason.components[0].value_state = state;
        with_reason.components[0].unknown_reason =
            Some("A reason would contradict a known amount".into());
        assert_violation(
            check_contract_snapshot(&with_reason),
            "chk_contract_component_unknown_reason_matches_value_state",
        );
    }

    for state in [
        ValueState::NotFound,
        ValueState::Unreadable,
        ValueState::Conflicting,
        ValueState::NotApplicable,
        ValueState::NotDisclosed,
    ] {
        let mut unknown = snapshot.clone();
        unknown.components[0].value_state = state;
        unknown.components[0].insured_amount_krw = None;
        unknown.components[0].unknown_reason = Some("PDF page unreadable".into());
        assert!(check_contract_snapshot(&unknown).is_empty(), "{state:?}");

        unknown.components[0].insured_amount_krw = Some(0);
        assert_violation(
            check_contract_snapshot(&unknown),
            "chk_contract_component_amount_matches_value_state",
        );

        unknown.components[0].insured_amount_krw = None;
        for reason in [None, Some(String::new()), Some(" \t\n".into())] {
            unknown.components[0].unknown_reason = reason;
            assert_violation(
                check_contract_snapshot(&unknown),
                "chk_contract_component_unknown_reason_matches_value_state",
            );
        }
    }
}
