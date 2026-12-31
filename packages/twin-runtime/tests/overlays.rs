use onjeon_contracts::{
    checks::check_plan_diff, AssertionOrigin, DiffType, DurationUnit, ParameterRow, ParameterTable,
    PlanDiff, PlanDiffGroup, Rounding, TraceEntry, MAX_KRW,
};
use onjeon_twin_runtime::{multi_contract::*, plan_diff::*};
use std::collections::BTreeSet;

const RELEASE: &str = "rel:20261201-1";
const A: &str = "eval:01J0000000000000000000000A";
const B: &str = "eval:01J0000000000000000000000B";
fn evidence(id: &str, support: Support) -> Evidence {
    Evidence {
        release_id: RELEASE.into(),
        event_id: "event-a".into(),
        contract_id: format!("contract:01J0000000000000000000000{id}"),
        coverage_id: format!("cov:ted:01J0000000000000000000000{id}/art{id}"),
        input_ref: format!("eval:01J0000000000000000000000{id}"),
        condition_ref: format!("assertion:01J0000000000000000000000{id}"),
        rule_ref: format!("rule:trial-{id}@rule-0.2#0123456789ab"),
        clause_ref: format!(
            "clause:seg:0123456789ab:p12-14:terms:seg-1.0/art{id}#p12:docproc-text@1.0"
        ),
        support,
    }
}

fn catalog(records: &[Evidence]) -> Catalog<'_> {
    Catalog {
        release_id: RELEASE,
        records,
    }
}

fn verify(trace: &[TraceEntry], record: &Evidence) {
    let expected = [
        &record.input_ref,
        &record.condition_ref,
        &record.rule_ref,
        &record.clause_ref,
    ];
    assert_eq!(trace.len(), 4);
    for (node, reference) in trace.iter().zip(expected) {
        assert_eq!(node.evidence_ref.as_ref(), Some(reference));
        assert!(node.path.starts_with(&record.contract_id));
        assert!(node.path.contains(&record.coverage_id));
    }
}

#[test]
fn multi_contract_relation_trace() {
    let inputs = [(A, Some(100)), (B, Some(200))];
    for (support, relation, expected) in [
        (Support::Fixed, Relation::Fixed, [100, 200]),
        (
            Support::Indemnity(Rounding::Floor),
            Relation::Indemnity { loss_krw: 150 },
            [50, 100],
        ),
        (
            Support::Indemnity(Rounding::Floor),
            Relation::Indemnity { loss_krw: 500 },
            [100, 200],
        ),
    ] {
        let records = [evidence("A", support), evidence("B", support)];
        let result = combine(&catalog(&records), relation, &inputs);
        let Outcome::Trial { total_krw, shares } = result else {
            panic!("{result:?}")
        };
        assert_eq!(shares.len(), 2);
        assert_eq!(total_krw, expected[0] + expected[1]);
        for ((share, record), amount) in shares.iter().zip(&records).zip(expected) {
            assert_eq!(share.contract_id, record.contract_id);
            assert_eq!(share.krw, amount);
            verify(&share.trace, record);
        }
    }
    let records = [
        evidence("A", Support::Fixed),
        evidence("B", Support::Forbidden),
    ];
    let Outcome::Held { reason, trace } = combine(&catalog(&records), Relation::Fixed, &inputs)
    else {
        panic!()
    };
    assert_eq!(reason, "약관상 합산 금지");
    verify(&trace, &records[1]);
}

#[test]
fn multi_rejects_unknown_support_missing_amount_duplicate_and_out_of_range() {
    let mut records = [
        evidence("A", Support::Fixed),
        evidence("B", Support::Unknown),
    ];
    let held = |items: &[Evidence], inputs: &[(&str, Option<i64>)]| {
        assert!(matches!(
            combine(&catalog(items), Relation::Fixed, inputs),
            Outcome::Held { .. }
        ))
    };
    let inputs = [(A, Some(5)), (B, Some(10))];
    held(&records, &inputs);
    records[1].support = Support::Fixed;
    records[0].event_id = "foreign".into();
    held(&records, &inputs);
    records[0].event_id = "event-a".into();
    held(&records, &[(A, None), (B, Some(10))]);
    held(&records, &[(A, Some(MAX_KRW)), (B, Some(10))]);
    held(&records, &[(A, Some(10)), (A, Some(10))]);
    for rounding in [Rounding::Ceil, Rounding::Unspecified] {
        let support = Support::Indemnity(rounding);
        let records = [evidence("A", support), evidence("B", support)];
        let trial = |loss_krw, inputs: &[(&str, Option<i64>)]| {
            combine(&catalog(&records), Relation::Indemnity { loss_krw }, inputs)
        };
        assert!(matches!(trial(1, &inputs), Outcome::Held { .. }));
        assert!(matches!(
            trial(10, &[(A, Some(0)), (B, Some(0))]),
            Outcome::Held { .. }
        ));
    }
}

#[test]
fn multi_w5_expenses_exclude_auto_and_unverified_loss() {
    for kind in [
        Expense::Driver,
        Expense::Travel,
        Expense::Property,
        Expense::Liability,
    ] {
        assert_eq!(expense(kind, Some(true), 110, 30, 75), Ok(75));
    }
    assert!(expense(Expense::Property, None, 0, 0, 0).is_err());
    assert_eq!(expense(Expense::Driver, Some(true), 5, 7, 100), Ok(0));
    assert!(expense(Expense::Auto, Some(true), 5, 0, 100)
        .unwrap_err()
        .contains("범위 밖"));
}

#[test]
fn multi_w6_rate_only_from_unambiguous_parameter_table() {
    let mut table = ParameterTable {
        id: "rate".into(),
        raw_asset_id: format!("raw:sha256:{}", "a".repeat(64)),
        observed_at: None,
        date_key: "enrollment_date".into(),
        elapsed_unit: DurationUnit::CalendarYear,
        value_unit: "bps".into(),
        origin: AssertionOrigin::Fixture,
        rows: vec![ParameterRow {
            date_from: "2024-01-01".into(),
            date_from_inclusive: true,
            date_to: Some("2024-12-31".into()),
            date_to_inclusive: true,
            elapsed_from: 0,
            elapsed_from_inclusive: false,
            elapsed_to: Some(3),
            elapsed_to_inclusive: false,
            value: 125,
        }],
    };
    let mut key = ParameterKey {
        parameter_from: "rate",
        date_key: "enrollment_date",
        date: "2024-01-01",
        elapsed_unit: DurationUnit::CalendarYear,
        elapsed: 1,
    };
    let evaluate =
        |table: &ParameterTable, key: &ParameterKey| interest(table, key, 10_000, Rounding::Floor);
    let (krw, trace) = evaluate(&table, &key).unwrap();
    assert_eq!(krw, 125);
    assert_eq!(trace.evidence_ref.as_ref(), Some(&table.raw_asset_id));
    for elapsed in [0, 3] {
        key.elapsed = elapsed;
        assert!(evaluate(&table, &key).is_none());
    }
    key.elapsed = 2;
    key.date = "2024-12-31";
    assert!(evaluate(&table, &key).is_some());
    key.date = "2025-01-01";
    assert!(evaluate(&table, &key).is_none());
    key.date = "2024-12-31";
    table.value_unit = "KRW".into();
    assert!(evaluate(&table, &key).is_none());
    table.value_unit = "bps".into();
    table.rows.push(table.rows[0].clone());
    assert!(evaluate(&table, &key).is_none());
    table.rows.pop();
    table.raw_asset_id.clear();
    assert!(evaluate(&table, &key).is_none());
}

fn pair() -> (Line<'static>, Line<'static>) {
    let terms = Terms {
        krw: 300,
        waiting_days: 30,
        reduction_days: 0,
        reduction_bps: 0,
        exclusions: BTreeSet::new(),
        end: "2036-12-31".into(),
        count_limit: 5,
        renewal: false,
    };
    let old = Line {
        key: "benefit",
        input: A,
        terms: Some(terms.clone()),
        surrender: Some((500, 250)),
    };
    let new = Line {
        key: "benefit",
        input: B,
        terms: Some(Terms {
            krw: 100,
            waiting_days: 30,
            reduction_days: 60,
            reduction_bps: 5000,
            exclusions: BTreeSet::from(["event".into()]),
            end: "2031-12-31".into(),
            count_limit: 3,
            renewal: true,
        }),
        surrender: None,
    };
    (old, new)
}

#[test]
fn plan_diff_switch_diff_evidence_trace() {
    let (old, new) = pair();
    let records = [evidence("A", Support::Fixed), evidence("B", Support::Fixed)];
    let run = |items: &[Evidence]| {
        compare(
            &catalog(items),
            std::slice::from_ref(&old),
            std::slice::from_ref(&new),
        )
    };
    let result = run(&records);
    assert_eq!(result.changes.len(), 8);
    for change in result.changes {
        verify(&change.trace[..4], &records[0]);
        verify(&change.trace[4..], &records[1]);
        assert_eq!(change.item.refs.len(), 8);
        assert_eq!(change.dependency.deps.assertions.len(), 2);
        assert_eq!(change.dependency.deps.rules.len(), 2);
        let diff = PlanDiff {
            groups: vec![PlanDiffGroup {
                group: change.item.diff_type.group(),
                items: vec![change.item],
            }],
        };
        assert!(check_plan_diff(&diff).is_empty());
    }
    let broken = |items: &[Evidence]| {
        let answer = run(items);
        assert!(answer.changes.is_empty());
        assert_eq!(answer.held_keys, ["benefit"]);
    };
    broken(&records[..1]);
    broken(&[records[0].clone(), records[1].clone(), records[1].clone()]);
    for role in 0..4 {
        let mut altered = records.clone();
        match role {
            0 => altered[0].rule_ref.clear(),
            1 => altered[1].condition_ref.clear(),
            2 => altered[0].clause_ref = records[1].clause_ref.clone(),
            _ => altered[1].release_id = "rel:20260101-1".into(),
        }
        broken(&altered);
    }
}

#[test]
fn plan_diff_includes_losses() {
    let (old, mut new) = pair();
    let records = [evidence("A", Support::Fixed), evidence("B", Support::Fixed)];
    let run = |other: &[Line]| compare(&catalog(&records), std::slice::from_ref(&old), other);
    let result = run(std::slice::from_ref(&new));
    let changes: Vec<_> = result
        .changes
        .iter()
        .map(|change| (change.item.diff_type, change.delta_krw))
        .collect();
    for item in [
        (DiffType::LoseAmount, Some(200)),
        (DiffType::NewWaiting, None),
        (DiffType::NewReduction, None),
        (DiffType::NewExclusion, None),
        (DiffType::SurrenderLoss, Some(250)),
        (DiffType::LimitChange, None),
        (DiffType::TermChange, None),
        (DiffType::RenewalChange, None),
    ] {
        assert!(changes.contains(&item));
    }
    new.terms = None;
    let removal = run(&[new]);
    assert_eq!(removal.changes[0].item.diff_type, DiffType::LoseCoverage);
    assert_eq!(removal.changes[0].delta_krw, Some(300));
    assert_eq!(run(&[]).held_keys, ["benefit"]);
}

#[test]
fn multi_dependency_keeps_only_independent_shares_when_an_edition_becomes_ambiguous() {
    use onjeon_contracts::ContractVersionMatch;
    use onjeon_twin_runtime::dependency::{self, edition_unknown, Contribution};
    let inputs = [(A, Some(100)), (B, Some(200))];
    for (support, relation, state, amount) in [
        (Support::Fixed, Relation::Fixed, "partial", Some(100)),
        (
            Support::Indemnity(Rounding::Floor),
            Relation::Indemnity { loss_krw: 150 },
            "held",
            None,
        ),
    ] {
        let records = [evidence("A", support), evidence("B", support)];
        let Outcome::Trial { shares, .. } = combine(&catalog(&records), relation, &inputs) else {
            panic!()
        };
        let parts: Vec<_> = shares
            .iter()
            .map(|s| Contribution {
                contract_id: &s.contract_id,
                krw: Some(s.krw),
                dependency: Some(&s.dependency),
            })
            .collect();
        let unknown =
            edition_unknown(&records[1].contract_id, ContractVersionMatch::Ambiguous).unwrap();
        // Even before aggregation, both pro-rata shares depend on B.
        let result =
            dependency::compose(&parts, dependency::Relation::Independent, Some(&[unknown]));
        assert_eq!(result.krw, amount);
        assert_eq!(result.info.dependency_state, state);
    }
}
