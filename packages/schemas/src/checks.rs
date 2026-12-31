//! Cross-field invariants of the contract types.
//!
//! JSON Schema in this package has no `enum`/`const` of its own (enums come only
//! from the vocabulary), so rules like "accepted needs a review decision" are
//! checked here, against the typed vocabulary enums. Each violation carries the
//! name of the database constraint or contract rule it mirrors.

use std::collections::{BTreeMap, HashSet};

use crate::evidence_ref::{
    is_hex, is_iso_date, is_rfc3339, is_ulid, kind_of, no_ws, validate, ParsedRef, RefKind,
};
use crate::{
    Amount, AmountKind, AmountOut, Applicability, Assertion, AssertionOrigin, CompareCell,
    CompareView, ConfirmParty, ContractEffectKind, ContractSnapshot, CoverageDetail,
    DerivationKind, DiffType, DiscoveryManifest, DisplayStatus, DocRole, ErrorClass, ErrorResponse,
    EvaluationResult, EvidenceKind, EvidenceView, FactSource, NeedReason, NeedResult, Payout,
    PlanDiff, PlanDiffGroup, PlanView, PremiumDerivationRounding, PremiumObservation, PriceLine,
    PublicNeedResult, PublicPriceBasis, PublicScenarioResult, PublicationState, ReleaseManifest,
    ReviewStatus, Rounding, SaleStatus, ScenarioResult, Tri, ValueState, ViewLine, MAX_KRW,
};

/// `origin` value of rows that exist only for tests (02_구현계약 §1.2, §8): vocabulary axis
/// `assertion_origin` (1.6.0). A fixture row is never accepted and never comparison-eligible.
pub const ORIGIN_FIXTURE: AssertionOrigin = AssertionOrigin::Fixture;

/// Wire spellings retained for callers that compare serialized results.
pub const CONTRACT_EFFECT_NONE: &str = "none";
pub const CONTRACT_EFFECT_APPLIES: &str = "applies";
pub const CONTRACT_EFFECT_UNDETERMINED: &str = "undetermined";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Violation {
    /// Constraint or rule name, for example `chk_accepted_needs_decision`.
    pub rule: &'static str,
    pub message: String,
}

fn v(rule: &'static str, message: &str) -> Violation {
    Violation {
        rule,
        message: message.to_string(),
    }
}

pub fn check_discovery_manifest(manifest: &DiscoveryManifest) -> Vec<Violation> {
    let mut out = Vec::new();
    let queried_roles: HashSet<_> = manifest.queried_doc_roles.iter().copied().collect();
    if queried_roles.len() != manifest.queried_doc_roles.len() {
        out.push(v(
            "discovery_queried_document_roles",
            "queried_doc_roles must not contain duplicate roles",
        ));
    }

    if manifest.source_id == "disclosure_life-kyobo-lifeplanet" {
        if queried_roles
            != HashSet::from([DocRole::Terms, DocRole::Summary, DocRole::BusinessMethod])
        {
            out.push(v(
                "discovery_lifeplanet_document_roles",
                "LifePlanet requires terms, summary and business_method in queried_doc_roles",
            ));
        }
        let expected_tabs = [
            (
                SaleStatus::OnSale,
                "GET",
                "https://www.lifeplanet.co.kr/disclosure/good/HPDA11S0.dev",
            ),
            (
                SaleStatus::Discontinued,
                "GET",
                "https://www.lifeplanet.co.kr/disclosure/good/HPDA21S0.dev",
            ),
        ];
        let requests: HashSet<_> = manifest
            .listings
            .iter()
            .map(|listing| {
                (
                    listing.sale_status,
                    listing.request.method.as_str(),
                    listing.request.url.as_str(),
                )
            })
            .collect();
        if manifest.listings.len() != expected_tabs.len()
            || requests != HashSet::from(expected_tabs)
        {
            out.push(v(
                "discovery_lifeplanet_listing_scope",
                "manifest requires exactly one GET for each LifePlanet tab (on_sale and discontinued)",
            ));
        }
    }

    for (index, listing) in manifest.listings.iter().enumerate() {
        let path = format!("listings[{index}]");
        if listing.termination.is_some() == listing.gap.is_some() {
            out.push(v(
                "discovery_listing_evidence",
                &format!("{path} requires exactly one of termination and gap"),
            ));
        }
        if listing.termination.as_ref().is_some_and(|termination| {
            i64::try_from(listing.rows.len()) != Ok(termination.row_count)
        }) {
            out.push(v(
                "discovery_listing_row_count",
                &format!("{path}.termination.row_count must equal the number of rows"),
            ));
        }
        for (row_index, row) in listing.rows.iter().enumerate() {
            let documents = &row.expected_documents;
            let roles: HashSet<_> = documents.iter().map(|document| document.doc_role).collect();
            if documents.len() != queried_roles.len() || roles != queried_roles {
                out.push(v(
                    "discovery_row_document_roles",
                    &format!("{path}.rows[{row_index}].expected_documents requires one document per queried role"),
                ));
            }
            for (doc_index, document) in documents.iter().enumerate() {
                if document.listing_row_id != row.listing_row_id {
                    out.push(v(
                        "discovery_document_row_id",
                        &format!("{path}.rows[{row_index}].expected_documents[{doc_index}].listing_row_id must match its containing row"),
                    ));
                }
            }
        }
    }
    let all_terminated = manifest
        .listings
        .iter()
        .all(|listing| listing.termination.is_some());
    if manifest.complete != all_terminated {
        out.push(v(
            "discovery_manifest_completion",
            "complete must agree with termination evidence for all listings",
        ));
    }
    out
}

pub fn check_assertion(a: &Assertion) -> Vec<Violation> {
    let mut out = Vec::new();
    if a.review_status == ReviewStatus::Accepted && a.review_decision_id.is_none() {
        out.push(v(
            "chk_accepted_needs_decision",
            "accepted assertion has no review_decision_id",
        ));
    }
    if a.origin == ORIGIN_FIXTURE && a.review_status == ReviewStatus::Accepted {
        out.push(v(
            "chk_fixture_never_accepted",
            "origin=fixture can never be accepted (ONJ-KN-S-050)",
        ));
    }
    if a.object.is_some() == a.value.is_some() {
        out.push(v(
            "assertion_object_xor_value",
            "exactly one of object (relation) and value (attribute) is required",
        ));
    }
    out
}

/// Integer division with an explicit rounding mode. None means the division must be exact;
/// `Rounding::Unspecified` is not reproducible and is rejected for a derived price.
fn round_div(total: i64, count: i64, rounding: Option<&PremiumDerivationRounding>) -> Option<i64> {
    if count <= 0 {
        return None;
    }
    let Some(rounding) = rounding else {
        return (total % count == 0).then_some(total / count);
    };
    if rounding.unit_krw <= 0 {
        return None;
    }
    let denominator = count.checked_mul(rounding.unit_krw)?;
    let quotient = total / denominator;
    let remainder = total % denominator;
    let units = match rounding.mode {
        Rounding::Floor => quotient,
        Rounding::Ceil => quotient + i64::from(remainder != 0),
        Rounding::HalfUp => quotient + i64::from(remainder >= denominator - remainder),
        Rounding::HalfEven => {
            let complement = denominator - remainder;
            quotient
                + i64::from(
                    remainder > complement || (remainder == complement && quotient % 2 != 0),
                )
        }
        Rounding::Unspecified => return None,
    };
    units.checked_mul(rounding.unit_krw)
}

/// A derived amount must carry a structured, reproducible derivation, and a directly observed
/// amount must not. The rule mirrors the checker (`tools/validation_check.py`) and the DB
/// constraint `chk_premium_derivation`.
fn check_premium_derivation(p: &PremiumObservation, out: &mut Vec<Violation>) {
    let derived = p.value_state == ValueState::Derived;
    let kind = p.derivation_kind;
    if !derived {
        if kind.is_some_and(|k| k != DerivationKind::None) || p.derivation.is_some() {
            out.push(v(
                "chk_premium_derivation_matches_value_state",
                "only value_state=derived may carry a derivation or a non-none derivation_kind",
            ));
        }
        // table_derived is the evidence type of a reproduced amount, never of an observed one.
        if p.price_basis == PublicPriceBasis::TableDerived {
            out.push(v(
                "chk_premium_table_derived_requires_derivation",
                "price_basis=table_derived needs value_state=derived",
            ));
        }
        return;
    }
    let Some(kind) = kind.filter(|k| *k != DerivationKind::None) else {
        out.push(v(
            "chk_premium_derivation_matches_value_state",
            "a derived amount needs derivation_kind other than none",
        ));
        return;
    };
    let Some(derivation) = p.derivation.as_ref() else {
        out.push(v(
            "chk_premium_derivation_matches_value_state",
            "a derived amount needs a structured derivation",
        ));
        return;
    };
    if derivation.kind != kind
        || p.raw_amount != Some(derivation.result_krw)
        || derivation.inputs.is_empty()
        || derivation
            .inputs
            .iter()
            .any(|i| !valid_krw(i.amount_krw) || validate(&i.evidence_ref).is_err())
    {
        out.push(v(
            "chk_premium_derivation_matches_value_state",
            "derivation.kind, derivation.result_krw=raw_amount and evidenced whole-won inputs are required",
        ));
        return;
    }
    let artifacts = derivation
        .rate_artifact_ref
        .as_deref()
        .is_some_and(|id| !id.trim().is_empty())
        && derivation
            .reproduction_record_ref
            .as_deref()
            .is_some_and(|id| !id.trim().is_empty());
    // table_derived is the evidence type of the reproduced source amount: a rate-table
    // reproduction, or an annual amount that is itself a reproduction divided by 12.
    if p.price_basis == PublicPriceBasis::TableDerived
        && !matches!(
            kind,
            DerivationKind::RateTableReproduction | DerivationKind::AnnualOver12
        )
    {
        out.push(v(
            "chk_premium_derivation_requirements",
            "price_basis=table_derived requires derivation_kind=rate_table_reproduction or annual_over_12",
        ));
    }
    let requirements = match kind {
        DerivationKind::None => Some("derivation_kind=none cannot produce a derived amount"),
        DerivationKind::RateTableReproduction => {
            (!(p.price_basis == PublicPriceBasis::TableDerived && artifacts)).then_some(
                "rate_table_reproduction needs price_basis=table_derived and both artifact refs",
            )
        }
        DerivationKind::PeriodTotalOverCount => {
            let count = derivation.count;
            let reproduced = count.is_some_and(|count| count >= 2)
                && derivation
                    .inputs
                    .iter()
                    .try_fold(0_i64, |sum, input| sum.checked_add(input.amount_krw))
                    .and_then(|total| {
                        round_div(total, count.unwrap_or(0), derivation.rounding.as_ref())
                    })
                    == Some(derivation.result_krw);
            (!reproduced)
                .then_some("period_total_over_count needs count>=2 and a reproducible total/count")
        }
        DerivationKind::AnnualOver12 => {
            // 연납 금액에서만 ÷12 월평균을 만들 수 있다. 월납 관측을 annual_over_12로
            // 표시하면 실제 월납과 구별되지 않으므로 payment_cycle=annual을 요구한다.
            let annual_cycle = p.payment_cycle.as_deref() == Some("annual");
            let reproduced = derivation.count == Some(12)
                && derivation
                    .inputs
                    .iter()
                    .try_fold(0_i64, |sum, input| sum.checked_add(input.amount_krw))
                    .and_then(|total| round_div(total, 12, derivation.rounding.as_ref()))
                    == Some(derivation.result_krw);
            // 연납 금액 자체가 요율표 재현이면 price_basis=table_derived를 유지하되
            // 그 재현 산출물 근거가 있어야 한다.
            let evidence_type_ok = p.price_basis != PublicPriceBasis::TableDerived || artifacts;
            (!(annual_cycle && reproduced && !p.comparison_eligible && evidence_type_ok)).then_some(
                "annual_over_12 needs count=12, payment_cycle=annual, a reproducible amount, comparison_eligible=false, and rate artifacts when price_basis=table_derived",
            )
        }
    };
    if let Some(message) = requirements {
        out.push(v("chk_premium_derivation_requirements", message));
    }
}

/// The selected basis's required dimensions come from the applicable label dictionary.
/// The caller supplies the registered definition independently of the observations.
pub struct PremiumComparisonBasis<'a> {
    pub id: &'a str,
    pub required_condition_dimensions: &'a [&'a str],
}

/// Validate the observation against a selected basis as well as the standalone contract.
pub fn check_premium_observation_for_basis(
    p: &PremiumObservation,
    basis: &PremiumComparisonBasis<'_>,
) -> Vec<Violation> {
    let mut out = check_premium_observation(p);
    let dimensions = basis.required_condition_dimensions;
    let mut unique = HashSet::new();
    let matches_basis = p.comparison_basis_id.as_deref() == Some(basis.id);
    let absent = |name: &&str| p.conditions.as_ref().is_none_or(|c| !c.contains_key(*name));
    if p.comparison_eligible
        && (!matches_basis
            || dimensions.is_empty()
            || !dimensions
                .iter()
                .all(|name| !name.trim().is_empty() && unique.insert(*name))
            || dimensions.iter().any(absent))
    {
        out.push(v(
            "chk_premium_basis_conditions",
            "comparison_eligible needs the selected basis and all its required condition dimensions",
        ));
    }
    if !p.comparison_eligible
        && matches_basis
        && dimensions.iter().filter(|name| absent(name)).any(|name| {
            !p.missing_dimensions
                .iter()
                .any(|marker| marker == "conditions" || condition_key(marker) == Some(*name))
        })
    {
        out.push(v(
            "chk_premium_basis_conditions",
            "missing required basis conditions need a declared gap",
        ));
    }
    out
}

// An unqualified fixed field (including the legacy as_of spelling) refers to
// the observation. Prefix once to address a condition with a colliding key.
fn condition_key(marker: &str) -> Option<&str> {
    match marker {
        "conditions"
        | "package_binding"
        | "source_as_of"
        | "as_of"
        | "payment_cycle"
        | "comparison_basis_id"
        | "components" => None,
        _ => Some(marker.strip_prefix("conditions.").unwrap_or(marker)),
    }
}

fn known_condition_value(value: &str) -> bool {
    let value = value.trim();
    !value.is_empty()
        && ![
            "unknown",
            "not_found",
            "unreadable",
            "conflicting",
            "not_disclosed",
        ]
        .iter()
        .any(|unknown| value.eq_ignore_ascii_case(unknown))
}

/// Validate the stored fields. Comparison also requires the selected basis definition.
pub fn check_premium_observation(p: &PremiumObservation) -> Vec<Violation> {
    let mut out = Vec::new();
    let amount_known = match p.value_state {
        ValueState::Observed | ValueState::Derived => true,
        ValueState::NotFound
        | ValueState::Unreadable
        | ValueState::Conflicting
        | ValueState::NotApplicable
        | ValueState::NotDisclosed => false,
    };
    if p.raw_amount.is_some() != amount_known {
        out.push(v(
            "chk_premium_amount_matches_value_state",
            "raw_amount is required for observed or derived and forbidden for other value states",
        ));
    }
    if p.raw_amount.is_some_and(|amount| !valid_krw(amount)) {
        out.push(v(
            "chk_premium_amount_range",
            "raw_amount must be within the whole-won wire range",
        ));
    }
    let reason_valid = match &p.unknown_reason {
        Some(reason) => !amount_known && !reason.trim().is_empty(),
        None => amount_known,
    };
    if !reason_valid {
        out.push(v(
            "chk_premium_unknown_reason_matches_value_state",
            "a non-blank unknown_reason is required for unavailable amounts and forbidden for observed or derived",
        ));
    }
    check_premium_derivation(p, &mut out);
    if p.review_status == ReviewStatus::Accepted && p.review_decision_id.is_none() {
        out.push(v(
            "chk_accepted_needs_decision",
            "accepted observation has no review_decision_id",
        ));
    }
    if p.origin == ORIGIN_FIXTURE && p.review_status == ReviewStatus::Accepted {
        out.push(v(
            "chk_fixture_never_accepted",
            "origin=fixture can never be accepted (ONJ-KN-S-050)",
        ));
    }
    let has_value = |value: Option<&str>| value.is_some_and(|value| !value.trim().is_empty());
    let fixed_dimensions = [
        (
            "conditions",
            p.conditions.as_ref().is_some_and(|c| !c.is_empty()),
        ),
        ("package_binding", has_value(p.package_binding.as_deref())),
        ("source_as_of", has_value(p.source_as_of.as_deref())),
        ("payment_cycle", has_value(p.payment_cycle.as_deref())),
        (
            "comparison_basis_id",
            has_value(p.comparison_basis_id.as_deref()),
        ),
    ];
    let mut missing_fields = HashSet::new();
    let mut missing_conditions = HashSet::new();
    for name in &p.missing_dimensions {
        match condition_key(name) {
            Some(key) if key.trim().is_empty() => out.push(v(
                "chk_premium_missing_dimensions",
                "missing_dimensions entries must name a non-blank field or condition key",
            )),
            Some(key) => {
                missing_conditions.insert(key);
            }
            None => {
                missing_fields.insert(if name == "as_of" {
                    "source_as_of"
                } else {
                    name.as_str()
                });
            }
        }
    }

    let mut dimensions_complete = true;
    let mut check_dimension = |dimension: &str, present, marked_missing| {
        dimensions_complete &= present;
        if marked_missing == present {
            let message = if present {
                format!("{dimension} has a value and must be removed from missing_dimensions")
            } else {
                format!("{dimension} is absent and must be listed in missing_dimensions")
            };
            out.push(v("chk_premium_missing_dimensions", &message));
        }
    };
    let conditions_gap = missing_fields.contains("conditions");
    for (field, present) in fixed_dimensions {
        // A nonempty map may be partial. A group-level marker must be backed
        // by at least one unknown value or a declared omitted condition.
        if field == "conditions"
            && present
            && conditions_gap
            && (!missing_conditions.is_empty()
                || p.conditions
                    .iter()
                    .flatten()
                    .any(|(_, value)| !known_condition_value(value)))
        {
            continue;
        }
        check_dimension(field, present, missing_fields.contains(field));
    }
    // The label dictionary defines the open set of condition keys. The record
    // can report additional missing keys that are not in its conditions map.
    for (key, value) in p.conditions.iter().flatten() {
        check_dimension(
            &format!("conditions.{key}"),
            !key.trim().is_empty() && known_condition_value(value),
            missing_conditions.contains(key.as_str())
                || (conditions_gap && (!known_condition_value(value) || key.trim().is_empty())),
        );
    }

    let components = p.components.as_deref().unwrap_or_default();
    let mut component_refs = HashSet::new();
    if p.sales_config_ref
        .as_deref()
        .is_some_and(|id| !id.strip_prefix("sc:").is_some_and(is_ulid))
        || p.coverage_ref
            .as_deref()
            .is_some_and(|id| !is_coverage_ref(id))
        || p.components.as_ref().is_some_and(Vec::is_empty)
        || components.iter().any(|component| {
            !is_coverage_ref(&component.cov_ref)
                || !component_refs.insert(&component.cov_ref)
                || component
                    .insured_amount_krw
                    .is_some_and(|amount| !valid_krw(amount))
        })
    {
        out.push(v(
            "chk_premium_priced_subject",
            "priced subject references must be valid and component coverage references must be unique with amounts within the whole-won wire range",
        ));
    }
    if p.source_revision
        .as_deref()
        .is_some_and(|id| kind_of(id) != Some(RefKind::Raw))
    {
        out.push(v(
            "chk_premium_source_revision",
            "source_revision must identify immutable source bytes with a raw:sha256 reference",
        ));
    }
    let start = p.effective_from.as_deref();
    let end = p.effective_to.as_deref();
    let open_ended = p.effective_open_ended == Some(true);
    let period_valid = start.is_none_or(is_iso_date)
        && end.is_none_or(is_iso_date)
        && start.zip(end).is_none_or(|(from, to)| from <= to)
        && !(open_ended && end.is_some());
    if !period_valid {
        out.push(v(
            "chk_premium_effective_period",
            "the effective period must use valid dates in order and cannot have both an end date and an open end",
        ));
    }
    let composition_complete = !components.is_empty()
        && components.iter().all(|c| c.insured_amount_krw.is_some())
        && p.coverage_ref
            .as_ref()
            .is_none_or(|id| components.len() == 1 && components[0].cov_ref == *id)
        && (p.package_binding.as_deref() != Some("source_bundle") || components.len() >= 2);
    if p.comparison_eligible {
        // A `conflicting`, `not_found`, `unreadable`, `not_applicable` or `not_disclosed`
        // observation has no comparable amount even when raw_amount is present by mistake.
        // Tie the state to eligibility explicitly instead of relying on the amount rule.
        let comparable_state = matches!(p.value_state, ValueState::Observed | ValueState::Derived);
        if !comparable_state || p.raw_amount.is_none() {
            out.push(v(
                "chk_premium_raw_vs_eligible",
                "comparison_eligible needs value_state=observed|derived and an amount",
            ));
        }
        let covers_basis_date = period_valid
            && p.source_as_of.as_deref().is_some_and(|as_of| {
                is_iso_date(as_of)
                    && start.is_some_and(|from| from <= as_of)
                    && (open_ended || end.is_some_and(|to| as_of <= to))
            });
        if !dimensions_complete
            || p.evidence.is_empty()
            || p.payment_cycle
                .as_deref()
                .is_none_or(|id| !no_ws(id) || !known_condition_value(id))
            || p.comparison_basis_id.is_none()
            || p.package_binding.is_none()
            || p.product_ref.is_none()
            || p.sales_config_ref.is_none()
            || p.source_revision.is_none()
            || !composition_complete
            || !covers_basis_date
            || !p.missing_dimensions.is_empty()
        {
            out.push(v(
                "chk_premium_raw_vs_eligible",
                "comparison_eligible needs an observed or derived state, an evidenced payment cycle and comparison basis, a complete priced subject, a source revision and a period covering source_as_of (K13, I8)",
            ));
        }
        if p.review_status != ReviewStatus::Accepted {
            out.push(v(
                "chk_premium_raw_vs_eligible",
                "comparison_eligible needs review_status=accepted",
            ));
        }
    }
    // Match public.chk_premium_missing_components for inserts of raw observations too.
    if p.package_binding.is_some()
        && !composition_complete
        && !missing_fields.contains("components")
    {
        out.push(v(
            "chk_premium_missing_components",
            "a known binding with an incomplete priced subject needs a components gap",
        ));
    }
    out
}

fn is_coverage_ref(id: &str) -> bool {
    id.strip_prefix("cov:ted:")
        .and_then(|id| id.split_once('/'))
        .is_some_and(|(edition, path)| is_ulid(edition) && no_ws(path))
}

fn valid_refs(refs: &[String]) -> bool {
    refs.iter().all(|reference| validate(reference).is_ok())
}

/// DEC-D-15. A summary can be shown as evidence, never as an applicability finding.
fn valid_evidence_pair(kind: EvidenceKind, applicability: Applicability) -> bool {
    kind != EvidenceKind::Summary || applicability == Applicability::Unverified
}

/// Eligibility for the large amount slot only. Other sources remain available in evidence.
pub fn headline_amount_krw(amount: &Amount) -> Option<i64> {
    if valid_amount(amount)
        && amount.evidence_kind == EvidenceKind::Terms
        && amount
            .source
            .as_deref()
            .is_some_and(|s| s.starts_with("scenario:"))
    {
        amount.krw
    } else {
        None
    }
}

fn valid_amount(amount: &Amount) -> bool {
    if !valid_evidence_pair(amount.evidence_kind, amount.applicability) {
        return false;
    }
    match (amount.display_status, amount.krw, amount.source.as_deref()) {
        (DisplayStatus::Confirmed, Some(krw), Some(source)) => {
            valid_krw(krw)
                && source.split_once(':').is_some_and(|(kind, id)| {
                    matches!(kind, "scenario" | "premium" | "candidate" | "clause") && no_ws(id)
                })
        }
        (status, None, None) => status != DisplayStatus::Confirmed,
        _ => false,
    }
}

pub(crate) fn check_amount(amount: &Amount) -> Vec<Violation> {
    if valid_amount(amount) {
        return Vec::new();
    }
    vec![v(
        "amount_matches_display_status",
        "confirmed requires whole won and a source, other states omit both, summary must be unverified",
    )]
}

fn valid_display_amounts(amounts: &[Amount], status: DisplayStatus) -> bool {
    amounts.iter().all(|amount| {
        valid_amount(amount) && (status != DisplayStatus::DataMissing || amount.krw.is_none())
    })
}

fn valid_krw(krw: i64) -> bool {
    (0..=MAX_KRW).contains(&krw)
}

/// Checks the classification, amounts and references for either form of two-plan comparison.
pub fn check_plan_diff(diff: &PlanDiff) -> Vec<Violation> {
    check_diff_groups(&diff.groups)
}

fn check_diff_groups(diff_groups: &[PlanDiffGroup]) -> Vec<Violation> {
    let mut out = Vec::new();
    let mut groups = HashSet::new();
    for group in diff_groups {
        if !groups.insert(group.group) {
            out.push(v(
                "plan_diff_group_unique",
                "a diff group appears more than once",
            ));
        }
        for item in &group.items {
            if item.coverage_refs.is_empty()
                || !item.coverage_refs.iter().all(|id| is_coverage_ref(id))
                || item.refs.is_empty()
                || !valid_refs(&item.refs)
            {
                out.push(v(
                    "plan_diff_item_has_coverage_and_evidence",
                    "each diff item needs valid coverage and evidence references",
                ));
            }
            let expected = item.diff_type.group();
            if group.group != expected {
                out.push(v(
                    "plan_diff_type_matches_group",
                    &format!(
                        "{} belongs to {}, found {}",
                        item.diff_type.as_str(),
                        expected.as_str(),
                        group.group.as_str()
                    ),
                ));
            }
            if !item.amounts.iter().all(valid_amount) {
                out.push(v(
                    "plan_diff_amount_has_source",
                    "diff amounts must match their display state and have a source when known",
                ));
            }
            if matches!(item.diff_type, DiffType::Unknown | DiffType::PriceBasisDiff)
                && item.amounts.iter().any(|amount| amount.krw.is_some())
            {
                out.push(v(
                    "plan_diff_amount_unavailable",
                    "unknown differences and mismatched price bases cannot carry a whole-won difference",
                ));
            }
        }
    }
    out
}

/// Serde boundary for the shared PlanDiff used in PlanView and PlanDiffResponse.
pub(crate) mod plan_diff_groups {
    use super::{check_diff_groups, PlanDiffGroup};
    use serde::{Deserialize, Deserializer, Serialize, Serializer};

    pub(crate) fn deserialize<'de, D: Deserializer<'de>>(
        deserializer: D,
    ) -> Result<Vec<PlanDiffGroup>, D::Error> {
        let groups = Vec::<PlanDiffGroup>::deserialize(deserializer)?;
        if let Some(violation) = check_diff_groups(&groups).first() {
            return Err(serde::de::Error::custom(violation.rule));
        }
        Ok(groups)
    }

    pub(crate) fn serialize<S: Serializer>(
        groups: &[PlanDiffGroup],
        serializer: S,
    ) -> Result<S::Ok, S::Error> {
        if let Some(violation) = check_diff_groups(groups).first() {
            return Err(serde::ser::Error::custom(violation.rule));
        }
        groups.serialize(serializer)
    }
}

/// Checks plan amounts, price evidence and the optional embedded diff.
pub fn check_plan_view(plan: &PlanView) -> Vec<Violation> {
    let mut out = Vec::new();
    let budget = &plan.budget;
    if ![
        budget.value_krw,
        budget.min_krw,
        budget.max_krw,
        budget.step_krw,
    ]
    .into_iter()
    .chain(budget.current_paid.iter().map(|paid| paid.krw))
    .all(valid_krw)
    {
        out.push(v(
            "plan_budget_uses_exact_krw",
            "budget and current payments need whole-won values within the wire range",
        ));
    }
    if let Some(diff) = &plan.diff {
        if !plan.diff_available {
            out.push(v(
                "plan_diff_is_available",
                "a diff payload requires diff_available",
            ));
        }
        out.extend(check_plan_diff(diff));
    }
    for group in &plan.groups {
        out.extend(check_price_line(&group.price_line));
        for item in &group.unresolved_items {
            if !valid_refs(&item.refs) {
                out.push(v(
                    "plan_unresolved_refs_valid",
                    "invalid unresolved item reference",
                ));
            }
        }
        if let Some(need) = &group.need {
            check_need_reasons(need.reasons.iter().map(NeedReasonBasis::from), &mut out);
        }
    }
    out
}

pub(crate) fn check_price_line(price: &PriceLine) -> Vec<Violation> {
    let mut out = Vec::new();
    let confirmed = price.display_status == DisplayStatus::Confirmed;
    let krw = price.krw.as_deref().unwrap_or_default();
    let valid_price = if confirmed {
        price.price_unavailable_reason.is_none()
            && price.basis.is_some()
            && price.as_of.as_deref().is_some_and(is_iso_date)
            && (1..=2).contains(&krw.len())
            && krw.iter().copied().all(valid_krw)
    } else {
        price.krw.is_none() && price.price_unavailable_reason.is_some()
    };
    if !valid_price {
        out.push(v(
            "plan_price_has_basis_or_unavailable_reason",
            "a confirmed price needs one or two whole-won amounts within the wire range, basis and date. An unavailable price needs a reason and omits amounts",
        ));
    }

    let min_candidates = if !confirmed {
        0
    } else if krw.len() == 2 {
        2
    } else {
        1
    };
    if price.candidates.unwrap_or_default() < min_candidates {
        out.push(v(
            "plan_price_candidate_count",
            "candidate count must be nonnegative and cover each confirmed price",
        ));
    }

    let valid_refs = if confirmed {
        match price.premium_observation_ids.as_deref() {
            Some(refs) => {
                refs.len() == krw.len()
                    && refs.iter().all(|id| kind_of(id) == Some(RefKind::Premium))
                    && refs.iter().collect::<HashSet<_>>().len() == refs.len()
            }
            None => false,
        }
    } else {
        price.premium_observation_ids.is_none()
    };
    if !valid_refs {
        out.push(v(
            "plan_price_observation_refs",
            "each confirmed price needs its own premium observation ID at the corresponding position",
        ));
    }
    out
}

pub(crate) fn check_view_line(line: &ViewLine) -> Vec<Violation> {
    let mut out = Vec::new();
    if line.refs.is_empty() || !valid_refs(&line.refs) {
        out.push(v(
            "coverage_line_has_evidence",
            "each view line needs valid evidence",
        ));
    }
    if !valid_display_amounts(
        line.amounts.as_deref().unwrap_or_default(),
        line.display_status,
    ) || !line
        .values
        .iter()
        .flatten()
        .all(|value| no_ws(&value.source))
    {
        out.push(v(
            "coverage_line_values_have_sources",
            "values need sources and amounts must match their display state",
        ));
    }
    out
}

/// Checks I6 references and the position of the exclusion layer.
pub fn check_coverage_detail(detail: &CoverageDetail) -> Vec<Violation> {
    let mut out = Vec::new();
    for (index, layer) in detail.layers.iter().enumerate() {
        if layer.layer == "when_not_paid"
            && (index != 1 || detail.layers[0].layer != "what_is_covered")
        {
            out.push(v(
                "coverage_exclusion_layer_position",
                "when_not_paid must be the second layer after what_is_covered",
            ));
        }
        for line in &layer.lines {
            out.extend(check_view_line(line));
        }
    }
    out
}

pub(crate) fn check_compare_cell(cell: &CompareCell) -> Vec<Violation> {
    if valid_evidence_pair(cell.evidence_kind, cell.applicability) {
        return Vec::new();
    }
    vec![v(
        "summary_is_unverified",
        "summary evidence must be unverified",
    )]
}

/// Checks the alignment of comparison columns, cells and price availability.
pub fn check_compare_view(view: &CompareView) -> Vec<Violation> {
    let mut out = Vec::new();
    let columns: HashSet<_> = view
        .columns
        .iter()
        .map(|column| column.sc_id.as_str())
        .collect();
    if columns.len() != view.columns.len() {
        out.push(v(
            "compare_columns_unique",
            "sc_id must identify a single column",
        ));
    }
    for axis in &view.axes {
        let cells: HashSet<_> = axis
            .per_column
            .iter()
            .map(|cell| cell.sc_id.as_str())
            .collect();
        if cells != columns || cells.len() != axis.per_column.len() {
            out.push(v(
                "compare_cells_match_columns",
                "each axis needs one cell for each column",
            ));
        }
        for cell in &axis.per_column {
            out.extend(check_compare_cell(cell));
            let amounts = cell.amounts.as_deref().unwrap_or_default();
            let has_amounts = amounts.iter().any(|amount| amount.krw.is_some());
            let needs_refs = has_amounts
                || matches!(
                    cell.display_status,
                    DisplayStatus::Confirmed | DisplayStatus::NotApplicable
                )
                || matches!(
                    cell.applicability,
                    Applicability::Applies | Applicability::NotApplies
                );
            let refs_ok = cell
                .refs
                .as_ref()
                .map_or(!needs_refs, |refs| !refs.is_empty() && valid_refs(refs));
            if !refs_ok {
                out.push(v(
                    "compare_cell_has_evidence",
                    "a factual cell or amount needs valid evidence",
                ));
            }
            if !valid_display_amounts(amounts, cell.display_status) {
                out.push(v(
                    "compare_cell_amount_has_source",
                    "comparison amounts must match their display state and have a source when known",
                ));
            }
        }
    }
    if let Some(price) = &view.price {
        if view.comparison_basis_id.as_ref() != Some(&price.basis_id) || !no_ws(&price.basis_id) {
            out.push(v(
                "compare_price_matches_basis",
                "the price block must use the view's comparison basis",
            ));
        }
        let priced_and_unpriced: HashSet<_> = price
            .comparable_columns
            .iter()
            .map(String::as_str)
            .chain(
                price
                    .unpriced_columns
                    .iter()
                    .map(|column| column.sc_id.as_str()),
            )
            .collect();
        if priced_and_unpriced != columns
            || priced_and_unpriced.len()
                != price.comparable_columns.len() + price.unpriced_columns.len()
        {
            out.push(v(
                "compare_price_partitions_columns",
                "each column must appear once as priced or unpriced",
            ));
        }
    }
    out
}

/// Validates the local links of an evidence chain. Storage proves membership and provenance.
pub fn check_evidence_view(view: &EvidenceView) -> Vec<Violation> {
    let mut out = Vec::new();
    if validate(&view.ref_).is_err() || view.chain.first().is_none_or(|step| step.ref_ != view.ref_)
    {
        out.push(v(
            "evidence_chain_starts_at_ref",
            "the evidence chain must start at the requested reference",
        ));
    }
    let parsed: Vec<_> = view
        .chain
        .iter()
        .map(|step| validate(&step.ref_).ok())
        .collect();
    for (index, step) in view.chain.iter().enumerate() {
        let reference = parsed[index].as_ref();
        let valid_level = match step.level.as_str() {
            "viewmodel" => no_ws(&step.ref_),
            "evaluation" => matches!(reference, Some(ParsedRef::Evaluation(_))),
            "rule" => matches!(reference, Some(ParsedRef::Rule(_))),
            "assertion" => matches!(reference, Some(ParsedRef::Assertion(_))),
            "clause" => matches!(reference, Some(ParsedRef::Clause(_))),
            "segment" => matches!(reference, Some(ParsedRef::Segment(_))),
            "edition" => matches!(reference, Some(ParsedRef::Edition(_))),
            "premium" => matches!(reference, Some(ParsedRef::Premium(_))),
            "raw" => matches!(reference, Some(ParsedRef::Raw(_))),
            "source" => matches!(reference, Some(ParsedRef::Observation(_))),
            "criterion" => matches!(reference, Some(ParsedRef::Criterion(_))),
            _ => false,
        };
        if !valid_level {
            out.push(v(
                "evidence_chain_ref_matches_level",
                "a chain step needs a valid reference of its level",
            ));
        }
        let next = parsed.get(index + 1).and_then(Option::as_ref);
        let linked = match reference {
            Some(ParsedRef::Clause(clause)) => {
                matches!(next, Some(ParsedRef::Segment(segment)) if *segment == clause.segment)
            }
            Some(ParsedRef::Segment(segment)) => {
                let raw = if matches!(next, Some(ParsedRef::Edition(_))) {
                    parsed.get(index + 2).and_then(Option::as_ref)
                } else {
                    next
                };
                matches!(raw, Some(ParsedRef::Raw(sha)) if sha.starts_with(&segment.raw_sha))
            }
            Some(ParsedRef::Raw(sha)) => {
                matches!(next, Some(ParsedRef::Observation(obs)) if sha.starts_with(&obs.sha16))
            }
            _ => true,
        };
        if !linked {
            out.push(v(
                "evidence_document_chain_link",
                "clause, segment, raw and observation must link to the same document",
            ));
        }
    }
    if view.quote_shown
        && !parsed
            .iter()
            .any(|reference| matches!(reference, Some(ParsedRef::Clause(_))))
    {
        out.push(v(
            "evidence_quote_has_clause",
            "a shown quote needs its clause",
        ));
    }
    out
}

struct NeedReasonBasis<'a> {
    kind: &'a str,
    evidence: &'a [String],
    assertions: &'a [String],
    criterion: Option<&'a str>,
    evaluation: Option<&'a str>,
    assumption_valid: bool,
    unknown_overlap_valid: bool,
}

impl<'a> From<&'a NeedReason> for NeedReasonBasis<'a> {
    fn from(reason: &'a NeedReason) -> Self {
        Self {
            kind: &reason.statement_kind,
            evidence: &reason.evidence,
            assertions: &reason.assertion_refs,
            criterion: reason.criterion_version_ref.as_deref(),
            evaluation: reason.eval_ref.as_deref(),
            assumption_valid: reason
                .user_assumption_ref
                .as_deref()
                .and_then(|id| id.strip_prefix("assume:"))
                .and_then(|id| id.split_once('@'))
                .is_some_and(|(id, version)| {
                    is_ulid(id)
                        && !version.is_empty()
                        && version.bytes().all(|byte| byte.is_ascii_digit())
                }),
            unknown_overlap_valid: reason.unknown_overlap.as_ref().is_some_and(|items| {
                !items.is_empty() && items.iter().all(|item| no_ws(&item.ref_))
            }),
        }
    }
}

fn check_need_reasons<'a>(
    reasons: impl ExactSizeIterator<Item = NeedReasonBasis<'a>>,
    out: &mut Vec<Violation>,
) {
    if reasons.len() == 0 {
        out.push(v(
            "need_has_reasons",
            "a need verdict requires at least one reason",
        ));
    }
    for reason in reasons {
        let has_basis = match reason.kind {
            "fact" => {
                !reason.assertions.is_empty()
                    && reason
                        .assertions
                        .iter()
                        .all(|id| id.strip_prefix("a:").is_some_and(is_ulid))
            }
            "criteria_eval" => reason.criterion.and_then(kind_of) == Some(RefKind::Criterion),
            "user_assumption" => reason.assumption_valid,
            "calc_result" => reason.evaluation.and_then(kind_of) == Some(RefKind::Evaluation),
            "unknown" => reason.unknown_overlap_valid,
            _ => false,
        };
        if !has_basis || !valid_refs(reason.evidence) {
            out.push(v(
                "need_reason_has_basis_by_kind",
                "each need reason requires evidence for its statement kind",
            ));
        }
    }
}

fn check_need_criteria_release(
    release_id: Option<&str>,
    needs_criteria: bool,
    out: &mut Vec<Violation>,
) {
    if needs_criteria && release_id.is_none_or(|id| !no_ws(id)) {
        out.push(v(
            "need_criteria_has_release",
            "a criteria evaluation requires a criteria release",
        ));
    }
}

/// Checks the reason payload and the presence of the criteria release reference when used.
pub fn check_need_result(result: &NeedResult) -> Vec<Violation> {
    let mut out = Vec::new();
    check_need_reasons(result.reasons.iter().map(NeedReasonBasis::from), &mut out);
    check_need_criteria_release(
        result.criteria_release_id.as_deref(),
        result
            .reasons
            .iter()
            .any(|reason| reason.statement_kind == "criteria_eval"),
        &mut out,
    );
    out
}

/// Checks public reasons against their evidence and the explicit assumptions of the same request.
pub fn check_public_need_result(
    result: &PublicNeedResult,
    explicit_assumptions: &BTreeMap<String, serde_json::Value>,
) -> Vec<Violation> {
    let mut out = Vec::new();
    let reasons = result.reasons.iter().map(|reason| NeedReasonBasis {
        kind: &reason.statement_kind,
        evidence: &reason.evidence,
        assertions: &reason.assertion_refs,
        criterion: reason.criterion_version_ref.as_deref(),
        evaluation: reason.eval_ref.as_deref(),
        assumption_valid: reason
            .request_assumption_key
            .as_ref()
            .is_some_and(|key| explicit_assumptions.contains_key(key.as_str())),
        unknown_overlap_valid: reason
            .unknown_overlap
            .as_ref()
            .is_some_and(|items| !items.is_empty()),
    });
    check_need_reasons(reasons, &mut out);
    check_need_criteria_release(
        result.criteria_release_id.as_deref(),
        result
            .reasons
            .iter()
            .any(|reason| reason.statement_kind == "criteria_eval"),
        &mut out,
    );
    out
}

/// Checks manifest metadata locally. Rehashing needs the frozen rows and rule file bytes.
pub fn check_release_manifest(manifest: &ReleaseManifest) -> Vec<Violation> {
    let mut out = Vec::new();
    let members = &manifest.members;
    for (name, ids) in [
        ("raw_assets", &members.raw_assets),
        ("segments", &members.segments),
        ("terms_editions", &members.terms_editions),
        ("terms_lineages", &members.terms_lineages),
        ("clauses", &members.clauses),
        ("nodes", &members.nodes),
        ("assertions", &members.assertions),
        ("conflicts", &members.conflicts),
        ("gaps", &members.gaps),
        ("premium_observations", &members.premium_observations),
    ] {
        if !ids.windows(2).all(|pair| pair[0] < pair[1]) {
            out.push(v(
                "release_members_sorted_unique",
                &format!("{name} must contain sorted, unique IDs"),
            ));
        }
    }
    let sha256 = |hash: &str| is_hex(hash, 64, 64);
    if ![
        &manifest.content_sha256,
        &manifest.capability_table_hash,
        &manifest.explain_template_hash,
    ]
    .into_iter()
    .all(|hash| sha256(hash))
        || !manifest
            .rule_files
            .iter()
            .all(|(path, hash)| !path.trim().is_empty() && sha256(hash))
        || !manifest
            .model_versions
            .iter()
            .all(|model| sha256(&model.model_ref_hash))
    {
        out.push(v(
            "release_hashes_valid",
            "manifest hashes must be lowercase SHA-256 values and rule paths must be non-blank",
        ));
    }
    if !is_rfc3339(&manifest.created_at) || !is_rfc3339(&manifest.frozen_at) {
        out.push(v(
            "release_timestamps_valid",
            "created_at and frozen_at must be valid timestamps",
        ));
    }
    let withdrawal_ok = match (&manifest.withdrawn_at, &manifest.withdrawal_reason) {
        (None, None) => true,
        (Some(at), Some(reason)) => is_rfc3339(at) && !reason.trim().is_empty(),
        _ => false,
    };
    if !withdrawal_ok {
        out.push(v(
            "release_withdrawal_has_time_and_reason",
            "a withdrawal needs a valid time and reason",
        ));
    }
    if manifest.superseded_by.as_ref() == Some(&manifest.release_id) {
        out.push(v(
            "release_cannot_supersede_itself",
            "superseded_by must name another release",
        ));
    }
    out
}

fn is_kind_code(kind: &str) -> bool {
    let mut bytes = kind.bytes();
    bytes.next().is_some_and(|b| b.is_ascii_lowercase())
        && bytes.all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
}

/// Checks the private snapshot's evidence, conditions, usage counters and confirmation metadata.
pub fn check_contract_snapshot(snapshot: &ContractSnapshot) -> Vec<Violation> {
    let mut out = Vec::new();
    for edition in &snapshot.applied_editions {
        if validate(&edition.basis_evidence).is_err() {
            out.push(v(
                "contract_edition_has_evidence",
                "an applied edition needs valid basis evidence",
            ));
        }
        if !is_iso_date(&edition.from)
            || edition
                .to
                .as_ref()
                .is_some_and(|to| !is_iso_date(to) || to < &edition.from)
        {
            out.push(v(
                "contract_edition_period_valid",
                "applied edition dates must be valid and in order",
            ));
        }
    }
    for component in &snapshot.components {
        let amount_known = matches!(
            component.value_state,
            ValueState::Observed | ValueState::Derived
        );
        if !is_coverage_ref(&component.cov_ref)
            || component
                .insured_amount_krw
                .is_some_and(|amount| !valid_krw(amount))
            || !is_iso_date(&component.as_of)
        {
            out.push(v(
                "contract_component_valid",
                "a component needs a coverage reference, a whole-won amount within the wire range when present and a valid date",
            ));
        }
        if component.insured_amount_krw.is_some() != amount_known {
            out.push(v(
                "chk_contract_component_amount_matches_value_state",
                "insured_amount_krw is required for observed or derived and forbidden for other value states",
            ));
        }
        let reason_valid = match &component.unknown_reason {
            Some(reason) => !amount_known && !reason.trim().is_empty(),
            None => amount_known,
        };
        if !reason_valid {
            out.push(v(
                "chk_contract_component_unknown_reason_matches_value_state",
                "a non-blank unknown_reason is required for unavailable amounts and forbidden for observed or derived",
            ));
        }
        if component.fact_source == FactSource::UserConfirmedExtract
            && component.confirm_party != ConfirmParty::User
        {
            out.push(v(
                "contract_component_confirmed_by_user",
                "user_confirmed_extract requires confirm_party=user",
            ));
        }
    }
    for condition in &snapshot.special_conditions {
        if !is_kind_code(&condition.kind)
            || condition
                .cov_ref
                .as_deref()
                .is_some_and(|id| !is_coverage_ref(id))
            || condition
                .basis_evidence
                .as_deref()
                .is_some_and(|reference| validate(reference).is_err())
        {
            out.push(v(
                "contract_special_condition_valid",
                "a special condition needs a kind code and valid coverage and evidence references when supplied",
            ));
        }
    }
    for counter in &snapshot.usage_counters {
        if !is_kind_code(&counter.kind)
            || counter.count < 0
            || counter
                .as_of
                .as_deref()
                .is_some_and(|date| !is_iso_date(date))
            || counter
                .period_basis
                .as_deref()
                .is_some_and(|basis| !no_ws(basis))
            || counter
                .basis_evidence
                .as_deref()
                .is_some_and(|reference| validate(reference).is_err())
        {
            out.push(v(
                "contract_usage_counter_valid",
                "a usage counter needs a kind code, a non-negative count and valid period and evidence metadata when supplied",
            ));
        }
    }
    if snapshot
        .user_confirmed_at
        .as_deref()
        .is_some_and(|at| !is_rfc3339(at))
    {
        out.push(v(
            "contract_confirmation_time_valid",
            "user_confirmed_at must be a valid timestamp",
        ));
    }
    out
}

/// A public scenario carries a strict subset of the personal evaluation fields.
/// Apply the same release, publication, display and payout rules to its wire representation.
pub fn check_public_scenario_result(s: &PublicScenarioResult) -> Vec<Violation> {
    match serde_json::to_value(s).and_then(serde_json::from_value::<ScenarioResult>) {
        Ok(scenario) => check_scenario_result(&scenario),
        Err(_) => vec![v("public_scenario_shape", "invalid public scenario shape")],
    }
}

/// A blocked scenario makes no engine call, so it carries no evaluation or explanation (02 §1.7).
/// A result can also carry no evaluation without a link block (for example a circuit-breaker
/// hold), so a missing evaluation is only a violation when the payload claims an engine
/// conclusion: an explanation, `display_status=confirmed` or `display_status=not_applicable`.
pub fn check_scenario_result(s: &ScenarioResult) -> Vec<Violation> {
    let mut out = Vec::new();
    if let Some(code) = &s.result_code {
        if code != crate::errors::DATE_OUT_OF_RANGE
            || s.display_status != DisplayStatus::Hold
            || s.evaluation.is_some()
            || !s.blocked_by.is_empty()
        {
            out.push(v(
                "date_range_result_means_hold",
                "date-range failure requires a held result without an evaluation or link blockers",
            ));
        }
    }
    if !s.blocked_by.is_empty() && (s.evaluation.is_some() || s.explain.is_some()) {
        out.push(v(
            "blocked_means_no_engine_call",
            "blocked_by is set but evaluation or explain is present",
        ));
    }
    if let Some(explain) = &s.explain {
        if s.evaluation.is_none() {
            out.push(v(
                "explain_requires_evaluation",
                "an explanation without an engine evaluation has no result to explain",
            ));
        }
        if !explain.amounts.iter().all(valid_amount) {
            out.push(v(
                "explain_amount_has_source",
                "each explanation amount needs a valid source",
            ));
        }
    }
    if s.explain
        .as_ref()
        .is_some_and(|explain| !valid_display_amounts(&explain.amounts, s.display_status))
    {
        out.push(v(
            "scenario_explain_amount_matches_state",
            "scenario explanation amounts must match their display state and have a source when known",
        ));
    }
    if let Some(e) = &s.evaluation {
        out.extend(check_evaluation_result(e));
        if e.release_id
            .as_ref()
            .is_some_and(|release| release != &s.release_id)
        {
            out.push(v(
                "evaluation_release_matches_result",
                "evaluation.release_id must be the release_id echoed by the result",
            ));
        }
        if e.amount_issues
            .as_ref()
            .is_some_and(|issues| !issues.is_empty())
            && s.display_status != DisplayStatus::Hold
        {
            out.push(v(
                "calculation_issue_means_hold",
                "an amount calculation issue requires display_status=hold",
            ));
        }
    }
    check_scenario_display_status(s, &mut out);
    out
}

/// `confirmed` is an accepted, observed or derived value, so it cannot accompany an undetermined
/// payout, an unknown amount or a missing evaluation. `not_applicable` is a confirmed
/// non-application, so it needs an evaluation that reports `not_payable`.
fn check_scenario_display_status(s: &ScenarioResult, out: &mut Vec<Violation>) {
    match s.display_status {
        DisplayStatus::Confirmed => {
            let determined = match &s.evaluation {
                None => false,
                Some(e) => {
                    e.payout.kind != Payout::Undetermined
                        && (e.payout.kind != Payout::Payable
                            || e.payout
                                .amount
                                .as_ref()
                                .is_some_and(|amount| amount.kind != AmountKind::Unknown))
                }
            };
            if !determined {
                out.push(v(
                    "confirmed_requires_determined_payout",
                    "display_status=confirmed needs an evaluation whose payout is determined (not undetermined, not an unknown payable amount)",
                ));
            }
        }
        DisplayStatus::NotApplicable
            if s.evaluation
                .as_ref()
                .is_none_or(|e| e.payout.kind != Payout::NotPayable) =>
        {
            out.push(v(
                "not_applicable_requires_not_payable",
                "display_status=not_applicable needs an evaluation with payout.kind=not_payable",
            ));
        }
        _ => {}
    }
}

/// Engine result shape (packages/rules-engine `Rule::evaluate`): payout and contract effect follow
/// eligibility, and every `kind` carries exactly the fields of that kind.
pub fn check_evaluation_result(e: &EvaluationResult) -> Vec<Violation> {
    let mut out = check_evaluation_evidence(e);

    let expected = match e.eligibility {
        Tri::True => Payout::Payable,
        Tri::False => Payout::NotPayable,
        Tri::Unknown => Payout::Undetermined,
    };
    if e.payout.kind != expected {
        out.push(v(
            "payout_matches_eligibility",
            &format!(
                "eligibility={} needs payout.kind={}, found {}",
                e.eligibility.as_str(),
                expected.as_str(),
                e.payout.kind.as_str()
            ),
        ));
    }
    let (want_amount, want_conditional) = match e.payout.kind {
        Payout::Payable => (true, false),
        Payout::Undetermined => (false, true),
        Payout::NotPayable => (false, false),
    };
    if e.payout.amount.is_some() != want_amount
        || e.payout.conditional_amount.is_some() != want_conditional
    {
        out.push(v(
            "payout_fields_match_kind",
            "payable carries amount only, undetermined conditional_amount only, not_payable neither",
        ));
    }
    for a in [&e.payout.amount, &e.payout.conditional_amount]
        .into_iter()
        .flatten()
    {
        out.extend(check_amount_out(a));
    }
    if e.amount_issues
        .as_ref()
        .is_some_and(|issues| !issues.is_empty())
        && !e
            .payout
            .amount
            .as_ref()
            .or(e.payout.conditional_amount.as_ref())
            .is_some_and(|amount| amount.kind == AmountKind::Unknown)
    {
        out.push(v(
            "calculation_issue_means_unknown_amount",
            "an amount calculation issue requires an unknown amount",
        ));
    }
    if let Some(ce) = &e.contract_effect {
        let (want_effect, want_conditional, allowed) = match ce.kind {
            ContractEffectKind::None => (false, false, true),
            ContractEffectKind::Applies => (true, false, e.eligibility == Tri::True),
            ContractEffectKind::Undetermined => (false, true, e.eligibility == Tri::Unknown),
        };
        if ce.effect.is_some() != want_effect || ce.conditional_effect.is_some() != want_conditional
        {
            out.push(v(
                "contract_effect_fields_match_kind",
                "applies carries effect only, undetermined conditional_effect only, none neither",
            ));
        }
        if !allowed {
            out.push(v(
                "contract_effect_matches_eligibility",
                &format!(
                    "eligibility={} cannot have contract_effect.kind={}",
                    e.eligibility.as_str(),
                    ce.kind.as_str()
                ),
            ));
        }
    }
    out
}

/// Local evidence checks. Historic engine fixtures have no release binding and
/// may still contain local IDs. A trace annotation always uses a canonical ref.
pub fn check_evaluation_evidence(e: &EvaluationResult) -> Vec<Violation> {
    let mut out = Vec::new();
    if e.publication_state
        .is_some_and(|state| (state == PublicationState::FixtureOnly) != e.release_id.is_none())
    {
        out.push(v(
            "release_matches_publication_state",
            "fixture_only requires a null release_id; candidate and released require a release_id",
        ));
    }
    // The rule loader already refuses a publishable rule without evidence (principle 5) and
    // permits an empty list only for fixture-only rules. A release id also marks a publishable
    // rule, so the legacy shape without publication_state cannot bypass the evidence check.
    // An unconditional JSON Schema `minItems` would reject legitimate fixture-only engine output.
    let publishable = e.release_id.is_some()
        || e.publication_state
            .is_some_and(|state| state != PublicationState::FixtureOnly);
    if publishable && e.evidence_refs.is_empty() {
        out.push(v(
            "evidence_refs_required_for_publishable_rule",
            "a rule that belongs to a release needs at least one evidence reference",
        ));
    }
    let mut refs = HashSet::new();
    for reference in &e.evidence_refs {
        if reference.trim().is_empty()
            || !refs.insert(reference)
            || (e.release_id.is_some() && validate(reference).is_err())
        {
            out.push(v(
                "evaluation_evidence_ref",
                "invalid or duplicate rule evidence",
            ));
        }
    }
    for entry in &e.trace {
        if let Some(reference) = &entry.evidence_ref {
            if validate(reference).is_err() || !refs.contains(reference) {
                out.push(v(
                    "trace_evidence_ref",
                    &format!("{} needs a valid reference in evidence_refs", entry.path),
                ));
            }
        }
    }
    out
}

fn check_amount_out(a: &AmountOut) -> Vec<Violation> {
    let (krw, min, max) = (a.krw.is_some(), a.min_krw.is_some(), a.max_krw.is_some());
    let ok = match a.kind {
        AmountKind::Exact => krw && !min && !max,
        AmountKind::Range => !krw && min && max && a.min_krw <= a.max_krw,
        AmountKind::Unknown => !krw && !min && !max,
    };
    let mut violations = Vec::new();
    if !ok {
        violations.push(v(
            "amount_fields_match_kind",
            "exact carries krw only, range min_krw <= max_krw only, unknown no amount",
        ));
    }
    if [a.krw, a.min_krw, a.max_krw]
        .into_iter()
        .flatten()
        .any(|amount| !valid_krw(amount))
    {
        violations.push(v(
            "amount_out_krw_range",
            "payout amounts must be within the whole-won wire range",
        ));
    }
    violations
}

/// The class letter that an `error_class` value carries inside `code`
/// (`ONJ-<zone>-<class letter>-<nnn>`, 02_구현계약 §4.2). The vocabulary axis `error_class`
/// names the classes with words; the letter set `VANSLUXT` of the `code` pattern is fixed here.
pub fn error_class_letter(class: ErrorClass) -> char {
    match class {
        ErrorClass::Validation => 'V',
        ErrorClass::Auth => 'A',
        ErrorClass::NotFound => 'N',
        ErrorClass::StateConflict => 'S',
        ErrorClass::Limit => 'L',
        ErrorClass::Unsupported => 'U',
        ErrorClass::Internal => 'X',
        ErrorClass::Timeout => 'T',
    }
}

/// The `error_class` value for a class letter of `code`; `None` for a letter outside `VANSLUXT`.
pub fn error_class_for_letter(letter: &str) -> Option<ErrorClass> {
    ErrorClass::ALL
        .iter()
        .copied()
        .find(|c| error_class_letter(*c).to_string() == letter)
}

/// `error_class` is the vocabulary word for the class letter of `code` (`ONJ-<zone>-<class>-<nnn>`).
pub fn check_error_response(e: &ErrorResponse) -> Vec<Violation> {
    let class = e.code.split('-').nth(2).unwrap_or("");
    if error_class_for_letter(class) != Some(e.error_class) {
        return vec![v(
            "error_class_matches_code",
            "error_class does not correspond to the class letter in code",
        )];
    }
    Vec::new()
}

/// Check a content-addressed archive record without requiring a release manifest.
/// The archive writer still verifies the bytes themselves before linking this key.
pub fn check_raw_asset(raw: &crate::RawAsset) -> Vec<Violation> {
    let mut out = Vec::new();
    let sha = &raw.sha256;
    if !is_hex(sha, 64, 64)
        || raw.id != format!("raw:sha256:{sha}")
        || raw.object_key != format!("objects/sha256/{}/{}/{sha}", &sha[..2], &sha[2..4])
        || raw.bytes <= 0
    {
        out.push(v(
            "raw_asset_content_address",
            "expected one full digest for the ID and archive key, and positive bytes",
        ));
    }
    let mut seen = HashSet::new();
    if raw.observation_refs.is_empty()
        || raw.observation_refs.iter().any(|id| {
            !seen.insert(id)
                || !matches!(validate(id), Ok(ParsedRef::Observation(obs))
            if obs.registry_source_id().is_some() && sha.starts_with(&obs.sha16))
        })
    {
        out.push(v(
            "raw_asset_observations",
            "expected distinct registry observations for this digest",
        ));
    }
    out
}

/// Reproduce the archive observation ID from its independent source, time and bytes.
pub fn check_source_observation(obs: &crate::SourceObservation) -> Vec<Violation> {
    let mut out = Vec::new();
    let expected = crate::evidence_ref::registry_observation_ref(
        &obs.source_id,
        &obs.observed_at,
        &obs.sha256,
    );
    if expected.as_ref() != Ok(&obs.id) || obs.raw_asset_id != format!("raw:sha256:{}", obs.sha256)
    {
        out.push(v(
            "source_observation_identity",
            "observation ID or raw reference disagrees with source, time or digest",
        ));
    }
    let http_url = obs
        .url
        .strip_prefix("https://")
        .or_else(|| obs.url.strip_prefix("http://"));
    if !http_url.is_some_and(|s| no_ws(s) && !s.starts_with('/'))
        || obs.content_type.trim().is_empty()
        || obs.bytes <= 0
        || obs.source_change == Some(crate::SourceChange::FetchFailed)
    {
        out.push(v(
            "source_observation_archive",
            "an archived observation requires a successful fetch with URL, content type and bytes",
        ));
    }
    out
}

fn valid_pdf_box(coords: &[f64]) -> bool {
    matches!(coords, [x0, y0, x1, y1] if x0 < x1 && y0 < y1)
        && coords.iter().all(|&v| v.is_finite() && v >= 0.0)
}

/// A record ID names a physical occurrence. A reference to part of the
/// occurrence may add coordinates, but the coordinates never enter this ID.
pub fn check_clause_occurrence(clause: &crate::ClauseOccurrence) -> Vec<Violation> {
    let mut out = Vec::new();
    let path = clause.path_slug.as_ref().unwrap_or(&clause.clause_path);
    let expected = format!(
        "clause:{}/{}#p{}:{}",
        clause.segment_id, path, clause.page, clause.extraction_edition
    );
    if expected != clause.id
        || !matches!((validate(&clause.id), validate(&clause.raw_asset_id)),
        (Ok(ParsedRef::Clause(c)), Ok(ParsedRef::Raw(sha))) if c.bbox.is_none()
            && sha.starts_with(&c.segment.raw_sha) && c.segment.to_string() == clause.segment_id
            && c.path_slug == *path && i64::from(c.page) == clause.page)
    {
        out.push(v("clause_occurrence_identity", "clause ID must reproduce the segment, source, path, physical page and extraction edition"));
    }
    if clause.clause_path.trim().is_empty()
        || clause.quote.trim().is_empty()
        || !valid_pdf_box(&clause.bbox)
        || clause
            .words
            .iter()
            .flatten()
            .any(|word| !valid_pdf_box(&word.bbox))
    {
        out.push(v(
            "clause_occurrence_provenance",
            "expected path, exact quote and ordered PDF coordinates",
        ));
    }
    out
}

pub fn check_code_set(codes: &crate::CodeSet) -> Vec<Violation> {
    let mut out = Vec::new();
    if !no_ws(&codes.id)
        || !no_ws(&codes.code_system)
        || !no_ws(&codes.edition)
        || !no_ws(&codes.judged_as_of)
        || codes.ranges.is_empty()
        || codes.ranges.iter().any(|range| !no_ws(range))
    {
        out.push(v(
            "code_set_edition",
            "code ranges require a code system, edition and judgment time",
        ));
    }
    if codes.notice.trim().is_empty()
        || !is_iso_date(&codes.notice_date)
        || !is_iso_date(&codes.effective)
        || !matches!(validate(&codes.raw_asset_id), Ok(ParsedRef::Raw(_)))
    {
        out.push(v(
            "code_set_source",
            "expected a source digest, notice, notice date and effective date",
        ));
    }
    out
}

/// An omitted upper endpoint is never inclusive. Equal endpoints must both be included.
fn nonempty_interval<T: Ord>(
    from: &T,
    include_from: bool,
    to: Option<&T>,
    include_to: bool,
) -> bool {
    match to {
        None => !include_to,
        Some(end) => from < end || (from == end && include_from && include_to),
    }
}

pub fn check_parameter_table(table: &crate::ParameterTable) -> Vec<Violation> {
    let mut out = Vec::new();
    if !no_ws(&table.id)
        || !matches!(validate(&table.raw_asset_id), Ok(ParsedRef::Raw(_)))
        || !matches!(table.date_key.as_str(), "enrollment_date" | "renewal_date")
        || !no_ws(&table.value_unit)
        || table.rows.is_empty()
    {
        out.push(v(
            "parameter_table_source",
            "expected an addressable source, date key, value unit and rows",
        ));
    }
    let open = table
        .rows
        .iter()
        .any(|r| r.date_to.is_none() || r.elapsed_to.is_none());
    if !table.observed_at.as_deref().map_or(!open, is_rfc3339) {
        out.push(v(
            "parameter_table_observed",
            "an open range requires an RFC3339 observation time",
        ));
    }
    for row in &table.rows {
        if !is_iso_date(&row.date_from)
            || row.date_to.as_deref().is_some_and(|d| !is_iso_date(d))
            || !nonempty_interval(
                &row.date_from,
                row.date_from_inclusive,
                row.date_to.as_ref(),
                row.date_to_inclusive,
            )
            || row.elapsed_from < 0
            || row.value < 0
            || (table.value_unit == "KRW" && !valid_krw(row.value))
            || !nonempty_interval(
                &row.elapsed_from,
                row.elapsed_from_inclusive,
                row.elapsed_to.as_ref(),
                row.elapsed_to_inclusive,
            )
        {
            out.push(v("parameter_table_row", "expected ordered date and elapsed ranges, exclusive open bounds and a nonnegative value"));
        }
    }
    out
}
