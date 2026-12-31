use super::*;
use crate::{freeze, Criterion, CriterionScope, CriterionSource, CriterionVersion};
use onjeon_contracts::CorrectionReason;
use serde_json::{json, Value};

fn version(name: &str, n: u32, source: CriterionSourceKind) -> CriterionVersion {
    CriterionVersion {
        id: format!("{name}@{n}"),
        criterion_id: name.into(),
        version: n,
        valid_from: "2026-10-20".into(),
        valid_to: None,
        sources: vec![CriterionSource {
            ref_: format!("raw:sha256:{}", crate::canon::sha256_hex(b"test fixture")),
            evidence_kind: source,
        }],
        rationale: "Synthetic scope test".into(),
        recorded_at: "2026-10-20T00:00:00Z".into(),
        supersedes: (n > 1).then(|| format!("{name}@{}", n - 1)),
        correction_reason: (n > 1).then_some(CorrectionReason::ErrorCorrection),
        origin: AssertionOrigin::Pipeline,
    }
}

fn fixture() -> (CriterionStore, CriteriaRelease, Value) {
    let mut store = CriterionStore::new();
    for (id, kind, source) in [
        (
            "crit:notice",
            CriterionKind::ApplicabilityRule,
            CriterionSourceKind::RegulatorNotice,
        ),
        (
            "crit:question",
            CriterionKind::QuestionRule,
            CriterionSourceKind::TermsFact,
        ),
        (
            "crit:editorial",
            CriterionKind::QuestionRule,
            CriterionSourceKind::Editorial,
        ),
        (
            "crit:priority",
            CriterionKind::PriorityRule,
            CriterionSourceKind::TermsFact,
        ),
    ] {
        store
            .insert_criterion(Criterion {
                id: id.into(),
                kind,
                label: "Only for preflight tests".into(),
                scope: CriterionScope {
                    situations: vec!["accident".into()],
                    subjects: vec!["demo".into()],
                },
                recorded_at: "2026-10-20T00:00:00Z".into(),
            })
            .unwrap();
        store.insert_version(version(id, 1, source)).unwrap();
    }
    let release = freeze(&store, "crel:20261020-1", "2026-10-20T01:00:00Z").unwrap();
    let record = json!({
        "id":"fixture-preflight", "criteria_release_id":release.id,
        "applied_criterion_versions":["crit:notice@1"], "defaults_enabled":false,
        "approval_ref":{"decision_id":"DEC-D-08","approved_by":"synthetic-test-only",
                        "recorded_at":"2026-10-20T10:00:00.1+09:00"}
    });
    (store, release, record)
}

#[test]
fn application_missing_is_closed_and_no_default_is_exposed() {
    let (store, r, record) = fixture();
    let defaults = DefaultsStore::new();
    assert_eq!(
        preflight(None, &r, &store, &defaults).unwrap(),
        Preview::default()
    );
    let scoped = preflight(Some(&record.to_string()), &r, &store, &defaults).unwrap();
    assert!(scoped.contains(&r.id, "crit:notice@1"));
    assert!(!scoped.contains(&r.id, "crit:question@1"));
    assert_eq!(defaults.for_service().count(), 0);
}

#[test]
fn application_refuses_defaults_editorial_or_unverified_members() {
    let (store, r, record) = fixture();
    let defaults = DefaultsStore::new();
    for (key, bad) in [
        ("defaults_enabled", json!(true)),
        ("defaults_basis_ref", json!("raw:unsafe")),
        ("applied_criterion_versions", json!(["crit:editorial@1"])),
        ("applied_criterion_versions", json!(["crit:priority@1"])),
        (
            "applied_criterion_versions",
            json!(["crit:notice@1", "crit:notice@1"]),
        ),
        ("applied_criterion_versions", json!(["crit:missing@1"])),
        ("applied_criterion_versions", json!([])),
        ("approval_ref", Value::Null),
        ("score", json!(4)),
    ] {
        let mut change = record.clone();
        change[key] = bad;
        assert!(
            preflight(Some(&change.to_string()), &r, &store, &defaults).is_err(),
            "{key}"
        );
    }
    let mut tampered = r.clone();
    tampered.content_sha256.clear();
    assert_eq!(
        preflight(Some(&record.to_string()), &tampered, &store, &defaults),
        Err(Rejected::Release)
    );
}

#[test]
fn application_requires_complete_approval_after_freeze() {
    let (store, r, record) = fixture();
    for (key, bad) in [
        ("decision_id", "other"),
        ("approved_by", "  "),
        ("recorded_at", "invalid"),
        ("recorded_at", "2026-10-20T09:59:59.999+09:00"),
    ] {
        let mut change = record.clone();
        change["approval_ref"][key] = json!(bad);
        assert_eq!(
            preflight(Some(&change.to_string()), &r, &store, &DefaultsStore::new()),
            Err(Rejected::Approval)
        );
        change["approval_ref"].as_object_mut().unwrap().remove(key);
        assert_eq!(
            preflight(Some(&change.to_string()), &r, &store, &DefaultsStore::new()),
            Err(Rejected::Malformed)
        );
    }
}

#[test]
fn application_correction_needs_a_new_release_reference() {
    let (mut store, r, mut record) = fixture();
    store
        .insert_version(version(
            "crit:notice",
            2,
            CriterionSourceKind::RegulatorNotice,
        ))
        .unwrap();
    let corrected = freeze(&store, "crel:20261020-2", "2026-10-20T01:01:00Z").unwrap();
    let defaults = DefaultsStore::new();
    let old = preflight(Some(&record.to_string()), &r, &store, &defaults).unwrap();
    let changed = crate::diff_releases(&r, &corrected, Some(&store));
    assert_eq!(changed.affected_version_ids(), ["crit:notice@1"]);
    assert!(changed
        .affected_version_ids()
        .iter()
        .any(|id| old.contains(&r.id, id)));
    assert!(old.contains(&r.id, "crit:notice@1"));
    assert!(!old.contains(&corrected.id, "crit:notice@2"));
    assert_eq!(
        preflight(Some(&record.to_string()), &corrected, &store, &defaults),
        Err(Rejected::Release)
    );
    record["criteria_release_id"] = json!(corrected.id);
    record["approval_ref"]["recorded_at"] = json!("2026-10-21T00:00:00Z");
    assert_eq!(
        preflight(Some(&record.to_string()), &corrected, &store, &defaults),
        Err(Rejected::Member)
    );
    record["applied_criterion_versions"] = json!(["crit:notice@2"]);
    let new = preflight(Some(&record.to_string()), &corrected, &store, &defaults).unwrap();
    assert!(new.contains(&corrected.id, "crit:notice@2"));
    assert!(!new.contains(&r.id, "crit:notice@1"));
}
