use onjeon_contracts::{
    ConclusionDependency, ConclusionDeps, ContractVersionMatch, UnknownOverlap, MAX_KRW,
};
use onjeon_twin_runtime::dependency::*;

fn record(id: &str) -> ConclusionDependency {
    ConclusionDependency {
        conclusion_id: format!("amount:{id}"),
        deps: ConclusionDeps {
            assertions: vec![format!("assertion:{id}")],
            facts: vec![edition_key(id)],
            rules: vec![format!("rule:{id}")],
            criteria: vec![format!("criterion:{id}")],
        },
        unknown_overlap: vec![],
        produced_by: "engine_trace".into(),
    }
}
fn amount<'a>(id: &'a str, dependency: &'a ConclusionDependency) -> Contribution<'a> {
    Contribution {
        contract_id: id,
        krw: Some(400),
        dependency: Some(dependency),
    }
}
#[test]
fn dependency_uncertainty_partial_hold() {
    let (a, b) = (record("A"), record("B"));
    let unresolved = [edition_unknown("B", ContractVersionMatch::Ambiguous).unwrap()];
    let parts = [amount("A", &a), amount("B", &b)];
    let decide = |items: &[Contribution], relation| compose(items, relation, Some(&unresolved));
    let single = decide(&parts[..1], Relation::Independent);
    assert_eq!(single.info.dependency_state, "kept");
    assert_eq!(single.krw, Some(400));
    let other = decide(&parts[1..], Relation::Independent);
    assert_eq!(other.info.dependency_state, "held");
    assert_eq!(other.krw, None);
    assert_eq!(other.info.unknown_overlap, unresolved);
    let partial = decide(&parts, Relation::Independent);
    assert_eq!(partial.info.dependency_state, "partial");
    assert_eq!(partial.info.excluded_contracts, ["B"]);
    assert_eq!(partial.krw, Some(400));
    let coupled = decide(&parts, Relation::Coupled);
    assert_eq!(coupled.info.dependency_state, "held");
    assert_eq!(coupled.krw, None);
    let missing = Contribution {
        dependency: None,
        ..amount("A", &a)
    };
    assert_eq!(
        decide(&[missing], Relation::Independent).reason,
        Some("의존 미확인")
    );
    let mut empty = record("A");
    empty.deps = ConclusionDeps {
        assertions: vec![],
        facts: vec![],
        rules: vec![],
        criteria: vec![],
    };
    assert_eq!(
        decide(&[amount("A", &empty)], Relation::Independent).reason,
        Some("의존 미확인")
    );
    assert_eq!(compose(&parts, Relation::Independent, None).krw, None);
}

#[test]
fn dependency_partial_hold_independent_contract_kept() {
    assert!(edition_unknown("A", ContractVersionMatch::Matched).is_none());
    let (mut a, mut b) = (record("A"), record("B"));
    b.unknown_overlap = vec![edition_unknown("B", ContractVersionMatch::Unmatched).unwrap()];
    let decide = |a: &ConclusionDependency| {
        compose(
            &[amount("A", a), amount("B", &b)],
            Relation::Independent,
            Some(&[]),
        )
    };
    let answer = decide(&a);
    let response = serde_json::to_value(answer.info).unwrap();
    assert_eq!(response["dependency_state"], "partial");
    assert_eq!(response["excluded_contracts"][0], "B");
    assert_eq!(response["unknown_overlap"][0]["state"], "not_found");
    assert_eq!(answer.krw, Some(400));
    assert!(!needs_review(Some(&a), &[edition_key("B")]));
    a.deps.facts.push(edition_key("B"));
    assert!(needs_review(Some(&a), &[edition_key("B")]));
    assert!(needs_review(None, &[]));
    assert_eq!(decide(&a).info.dependency_state, "held");
}

#[test]
fn dependency_no_completeness_from_equal_candidates() {
    let equal = ambiguous_candidates("B", &[Some(0), Some(0)]);
    assert_eq!(equal.krw, None);
    assert_eq!(equal.info.dependency_state, "held");
    assert_eq!(equal.info.unknown_overlap[0].ref_, edition_key("B"));
    assert_eq!(equal.reason, Some("후보가 같은 결과를 내지만 판은 미확인"));
    for values in [vec![None, None], vec![Some(5)], vec![Some(5), Some(4)]] {
        let result = ambiguous_candidates("B", &values);
        assert_eq!(result.info.dependency_state, "held");
        assert_eq!(result.reason, Some("판 미확인"));
    }
}

#[test]
fn dependency_intersects_all_axes_and_never_fills_missing_with_zero() {
    let (a, b) = (record("A"), record("B"));
    for key in ["rule:A", "criterion:A", "assertion:A"] {
        let u = UnknownOverlap {
            ref_: key.into(),
            state: "hold".into(),
        };
        assert_eq!(
            compose(&[amount("A", &a)], Relation::Independent, Some(&[u])).krw,
            None
        );
    }
    let decide = |items: &[Contribution]| compose(items, Relation::Independent, Some(&[]));
    for krw in [None, Some(-1), Some(MAX_KRW)] {
        let parts = [
            Contribution {
                krw,
                ..amount("A", &a)
            },
            amount("B", &b),
        ];
        assert_eq!(decide(&parts).krw, None);
    }
    assert_eq!(decide(&[amount("A", &a), amount("A", &a)]).krw, None);
    assert_eq!(decide(&[amount("A", &b)]).krw, None);
}
