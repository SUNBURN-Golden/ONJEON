//! Offline construction of test-only assertion bundles for structural coverage.
//! A fixture may describe a scenario without enabling a service capability.
use onjeon_contracts::{
    checks::check_assertion,
    evidence_ref::{assertion_ref_from_id, is_rfc3339, validate, ParsedRef},
    Assertion, AssertionOrigin, AssertionValue, HoldReason, PublicationState, RelationType,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const STRUCTURES: [&str; 9] = [
    "indemnity",
    "caregiver",
    "surgery",
    "hospitalization",
    "death",
    "driver",
    "rider_dependency",
    "renewal",
    "price",
];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Fixture {
    publication_state: PublicationState,
    origin: AssertionOrigin,
    recorded_at: String,
    dictionary_version: String,
    cases: Vec<Case>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Case {
    structure: String,
    event: BTreeMap<String, Value>,
    unsupported: String,
    claims: Vec<Claim>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Claim {
    id: String,
    label: String,
    predicate: String,
    value: Option<AssertionValue>,
    object: Option<String>,
    hold_reason: Option<HoldReason>,
}

#[derive(Debug)]
pub struct FixtureCase {
    pub event: BTreeMap<String, Value>,
    pub unsupported: String,
    pub assertions: Vec<(String, Assertion)>,
}

impl FixtureCase {
    pub fn capability(&self) -> Result<(), &'static str> {
        Err("ONJ-TW-U-010")
    }
}

/// Preserve fixture identity, never synthesize an approval, and require all
/// declared structures and dictionary kinds to be represented.
pub fn fixture_cases(
    bytes: &[u8],
    dictionary: &Value,
) -> Result<BTreeMap<String, FixtureCase>, &'static str> {
    let input: Fixture = serde_json::from_slice(bytes).map_err(|_| "invalid structure fixture")?;
    if input.publication_state != PublicationState::FixtureOnly
        || input.origin != AssertionOrigin::Fixture
        || !is_rfc3339(&input.recorded_at)
        || dictionary["version"] != input.dictionary_version
        || dictionary["status"] != "candidate"
    {
        return Err("fixture-only draft dictionary required");
    }
    let kinds = dictionary["kinds"]
        .as_array()
        .ok_or("missing label dictionary")?;
    let labels = kinds
        .iter()
        .map(|entry| entry["kind"].as_str().ok_or("missing kind"))
        .collect::<Result<BTreeSet<_>, _>>()?;
    let mut seen = BTreeSet::new();
    let mut covered = BTreeSet::new();
    let mut cases = BTreeMap::new();
    for case in input.cases {
        if !STRUCTURES.contains(&case.structure.as_str())
            || cases.contains_key(&case.structure)
            || case.unsupported.trim().is_empty()
            || case.claims.is_empty()
            || case.event.is_empty()
        {
            return Err("missing or duplicated structural case");
        }
        let mut assertions = Vec::new();
        for claim in case.claims {
            let assertion_ref =
                assertion_ref_from_id(&claim.id).map_err(|_| "invalid assertion id")?;
            let relation = RelationType::ALL
                .iter()
                .any(|r| r.as_str() == claim.predicate);
            if !seen.insert(assertion_ref)
                || !labels.contains(claim.label.as_str())
                || claim.predicate.trim().is_empty()
                || relation != claim.object.is_some()
                || (matches!(claim.predicate.as_str(), "parameter_from" | "defined_by")
                    && claim.hold_reason != Some(HoldReason::ReferenceUnresolved))
                || claim.value.is_some() == claim.object.is_some()
                || claim.object.as_deref().is_some_and(|s| s.trim().is_empty())
                || claim
                    .value
                    .as_ref()
                    .is_some_and(|v| v.raw.trim().is_empty() || v.normalized.is_none())
            {
                return Err("invalid or repeated structural claim");
            }
            let role = if case.structure == "rider_dependency" {
                "rider_terms"
            } else {
                "terms"
            };
            let path = format!("{}/{}", case.structure, claim.predicate);
            let basis =
                format!("clause:seg:0123456789ab:p1-1:{role}:fixture-1/{path}#p1:fixture@1");
            if !matches!(validate(&basis), Ok(ParsedRef::Clause(_))) {
                return Err("invalid fixture clause");
            }
            let mut evidence = vec![json!({"ref":basis, "role":"basis"})];
            if claim.label == "가입 제약" {
                evidence.push(
                    json!({"ref":basis.replace(":terms:", ":summary:"), "role":"cross_check"}),
                );
            }
            let status = if claim.hold_reason.is_some() {
                "hold"
            } else {
                "pending"
            };
            let row: Assertion = serde_json::from_value(json!({
                "id":claim.id, "subject":format!("cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/{}",case.structure),
                "predicate":claim.predicate, "value":claim.value, "object":claim.object,
                "scope":{"contract_kind":[if role == "terms" { "main" } else { "rider" }]},
                "time":{"recorded_at":input.recorded_at, "observed_at":input.recorded_at},
                "evidence":evidence, "criticality":"c0", "value_state":"observed",
                "review_status":status, "hold_reason":claim.hold_reason,
                "origin":input.origin, "onto_version":"onto-0.2", "created_by_run":"run-fixture-structures",
                "extractor":{"tool":"fixture", "version":"1"}
            })).map_err(|_| "invalid assertion contract")?;
            if !check_assertion(&row).is_empty() {
                return Err("invalid fixture assertion");
            }
            covered.insert(claim.label.clone());
            assertions.push((claim.label, row));
        }
        cases.insert(
            case.structure,
            FixtureCase {
                event: case.event,
                unsupported: case.unsupported,
                assertions,
            },
        );
    }
    if cases.len() != STRUCTURES.len()
        || labels.len() != kinds.len()
        || !labels.iter().all(|kind| covered.contains(*kind))
    {
        return Err("incomplete structural coverage");
    }
    Ok(cases)
}
