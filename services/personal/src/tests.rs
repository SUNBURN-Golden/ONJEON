use super::*;
use crate::mapping::Candidate;
use onjeon_api_types::*;
use onjeon_contracts::{ContractVersionMatch, ValueState};
use onjeon_twin_runtime::contract_twin::PinnedCoverage;
use serde_json::json;

const NOW: &str = "2026-12-31T01:23:45Z";
const RELEASE: &str = "rel:20261001-1";
fn candidate() -> Candidate {
    let fixture: ContractSnapshot = serde_json::from_str(include_str!(
        "../../../packages/schemas/codegen/tests/fixtures/ContractSnapshot.fixture.json"
    ))
    .unwrap();
    Candidate {
        product: "demo".into(),
        code: "alpha".into(),
        link: PinnedCoverage {
            release_id: RELEASE.into(),
            sc_id: fixture.sales_config_ref.sc_id,
            cov_id: fixture.components[0].cov_ref.clone(),
            edition: fixture.applied_editions[0].clone(),
        },
    }
}
fn grant(app: &mut Personal, s: &Session, purpose: &str) -> String {
    app.grant(
        s,
        ConsentRequest {
            purpose: purpose.into(),
            version: "1".into(),
        },
        NOW,
    )
    .unwrap()
    .consent_id
}
fn profile(app: &mut Personal, s: &Session, label: &str) -> String {
    app.create_profile(
        s,
        ProfileCreateRequest {
            relation_label: label.into(),
            birth_year: None,
        },
    )
    .unwrap()
    .profile_id
}
fn setup(catalog: Vec<Candidate>) -> (Personal, Session, String) {
    let mut app = Personal::new(RELEASE, catalog).unwrap();
    let s = app.create_account().unwrap();
    grant(&mut app, &s, "service_required");
    grant(&mut app, &s, "document_processing");
    let p = profile(&mut app, &s, "self");
    (app, s, p)
}
fn submit(app: &mut Personal, s: &Session, p: &str, key: &str) -> String {
    let file = export::synthetic_pdf();
    app.upload(
        s,
        p,
        key,
        PdfPart {
            file: &file,
            password: &mut [],
        },
        &LocalReader,
    )
    .unwrap()
    .upload_id
}
fn confirmations(app: &Personal, s: &Session, id: &str) -> PolicyImportConfirmRequest {
    let fields = app
        .import_detail(s, id)
        .unwrap()
        .extracted
        .into_iter()
        .map(|f| FieldConfirmation {
            field: f.field,
            confirmed_value: f.read_value,
            edited: false,
        })
        .collect();
    PolicyImportConfirmRequest { fields }
}
fn edit(req: &mut PolicyImportConfirmRequest, k: &str, v: &str) {
    let field = req.fields.iter_mut().find(|f| f.field == k).unwrap();
    field.confirmed_value = v.into();
    field.edited = true;
}

#[test]
fn import_pdf_only_disposes_password_on_failure_success_and_replay() {
    struct SyntheticLocked;
    impl DocumentReader for SyntheticLocked {
        fn extract(&self, file: &[u8], password: &[u8]) -> Result<Vec<ExtractedField>> {
            if password != [2, 3, 4] {
                return Err(Error::Invalid);
            }
            LocalReader.extract(file, &[])
        }
    }
    let (mut app, s, p) = setup(vec![candidate()]);
    for (file, mut bytes, ok) in [
        (b"image".to_vec(), [2, 3, 4], false),
        (export::synthetic_pdf(), [4, 5, 6], false),
        (export::synthetic_pdf(), [2, 3, 4], true),
        (export::synthetic_pdf(), [2, 3, 4], true),
    ] {
        let r = app.upload(
            &s,
            &p,
            "first",
            PdfPart {
                file: &file,
                password: &mut bytes,
            },
            &SyntheticLocked,
        );
        assert_eq!(bytes, [0, 0, 0]);
        assert_eq!(r.is_ok(), ok);
    }
    let foreign = app.create_account().unwrap();
    let mut bytes = [2, 3, 4];
    assert_eq!(
        app.upload(
            &foreign,
            &p,
            "first",
            PdfPart {
                file: &export::synthetic_pdf(),
                password: &mut bytes
            },
            &SyntheticLocked
        ),
        Err(Error::Forbidden)
    );
    assert_eq!(bytes, [0, 0, 0]);
    assert_eq!(app.records[&s.0].imports.len(), 1);
    assert!(
        app.upload(
            &s,
            &p,
            "first",
            PdfPart {
                file: b"%PDF-other",
                password: &mut []
            },
            &LocalReader
        ) == Err(Error::Conflict)
    );
}

#[test]
fn import_requires_explicit_confirmations_and_edit_flags() {
    let (mut app, s, p) = setup(vec![candidate()]);
    for state in [
        PolicyHoldingsStatus::Unknown,
        PolicyHoldingsStatus::Skipped,
        PolicyHoldingsStatus::NoneDeclared,
    ] {
        assert_eq!(
            app.declare_holdings(&s, &p, state)
                .unwrap()
                .policy_holdings_status,
            state
        );
        assert!(app.export(&s, NOW).unwrap().contracts.is_empty());
    }
    let upload = submit(&mut app, &s, &p, "first");
    let detail = app.import_detail(&s, &upload).unwrap();
    assert!(detail.extracted.iter().all(|e| e.source_region.is_some()));
    assert_eq!(
        app.profile(&s, &p).unwrap().policy_holdings_status,
        PolicyHoldingsStatus::PendingConfirmation
    );
    let mut req = confirmations(&app, &s, &upload);
    let field = req.fields.pop().unwrap();
    assert_eq!(
        app.confirm(&s, &upload, req.clone(), NOW),
        Err(Error::Invalid)
    );
    req.fields.push(field);
    edit(&mut req, "insured_amount_krw", "0");
    let mut bad = req.clone();
    for f in &mut bad.fields {
        f.edited = false;
    }
    assert_eq!(app.confirm(&s, &upload, bad, NOW), Err(Error::Invalid));
    assert!(app.export(&s, NOW).unwrap().contracts.is_empty());
    let saved = app.confirm(&s, &upload, req.clone(), NOW).unwrap();
    assert_eq!(app.confirm(&s, &upload, req, NOW).unwrap(), saved);
    assert_eq!(
        app.profile(&s, &p).unwrap().policy_holdings_status,
        PolicyHoldingsStatus::Confirmed
    );
    let export = app.export(&s, NOW).unwrap();
    assert_eq!(
        export.contracts[0].components[0].insured_amount_krw,
        Some(0)
    );
}

#[test]
fn mapping_ignores_latest_and_holds_only_dependent_conclusions() {
    let mut old = candidate();
    old.link.edition.to = Some("2024-12-31".into());
    let mut future = candidate();
    future.link.edition.from = "2025-01-01".into();
    future.link.sc_id = "sc:01BX5ZZKBKACTAV9WEVGEMMVRY".into();
    let (mut app, s, p) = setup(vec![future, old]);
    let first = submit(&mut app, &s, &p, "first");
    let mut req = confirmations(&app, &s, &first);
    edit(&mut req, "insured_amount_krw", "unknown");
    let matched = app.confirm(&s, &first, req, NOW).unwrap().contract_id;
    let second = submit(&mut app, &s, &p, "second");
    let mut req = confirmations(&app, &s, &second);
    edit(&mut req, "code", "unknown");
    let held = app.confirm(&s, &second, req, NOW).unwrap().contract_id;
    assert_eq!(
        app.import_detail(&s, &second)
            .unwrap()
            .contract_version_match,
        Some(ContractVersionMatch::Unmatched)
    );
    let ready = |deps: &[String]| app.dependencies_ready(&s, &p, Some(deps)).unwrap();
    assert!(ready(&[]));
    assert!(ready(std::slice::from_ref(&matched)));
    assert!(!ready(&[matched, held]));
    assert!(!app.dependencies_ready(&s, &p, None).unwrap());
    let export = app.export(&s, NOW).unwrap();
    assert_eq!(export.contracts.len(), 1);
    assert_eq!(
        export.contracts[0].applied_editions[0].to.as_deref(),
        Some("2024-12-31")
    );
    let c = &export.contracts[0].components[0];
    assert_eq!(c.value_state, ValueState::Unreadable);
    assert_eq!(c.insured_amount_krw, None);
}

#[test]
fn mapping_ambiguous_or_invalid_evidence_never_selects_a_version() {
    let mut extra = candidate();
    extra.link.sc_id = "sc:01BX5ZZKBKACTAV9WEVGEMMVRY".into();
    let (mut app, s, p) = setup(vec![candidate(), extra]);
    let upload = submit(&mut app, &s, &p, "first");
    let c = app
        .confirm(&s, &upload, confirmations(&app, &s, &upload), NOW)
        .unwrap();
    assert_eq!(
        app.import_detail(&s, &upload)
            .unwrap()
            .contract_version_match,
        Some(ContractVersionMatch::Ambiguous)
    );
    assert!(!app
        .dependencies_ready(&s, &p, Some(&[c.contract_id]))
        .unwrap());
    assert!(app.dependencies_ready(&s, &p, Some(&[])).unwrap());
    let mut invalid = candidate();
    invalid.link.edition.basis_evidence = "clause:invented".into();
    assert!(Personal::new(RELEASE, vec![invalid]).is_err());
    assert!(Personal::new("rel:20270101-1", vec![candidate()]).is_err());
}

#[test]
fn consent_family_history_own_profile_only_no_numeric_output() {
    let (mut app, s, p) = setup(vec![]);
    let proxy = profile(&mut app, &s, "parent");
    let family = |profile: &str| FamilyHistoryRequest {
        profile_id: profile.into(),
        items: vec![FamilyHistoryItem {
            topic: "cancer".into(),
            state: "present".into(),
        }],
    };
    assert_eq!(app.family_history(&s, family(&p)), Err(Error::Forbidden));
    let key = grant(&mut app, &s, "family_history");
    assert_eq!(
        app.family_history(&s, family(&proxy)),
        Err(Error::Forbidden)
    );
    let ack = app.family_history(&s, family(&p)).unwrap();
    assert_eq!(
        serde_json::to_value(ack).unwrap(),
        json!({"profile_id":p,"release_id":RELEASE})
    );
    let mut invalid = family(&p);
    invalid.items[0].topic = "free text".into();
    assert_eq!(app.family_history(&s, invalid), Err(Error::Invalid));
    let backup = app.backup();
    let withdrawn = app.withdraw(&s, &key, NOW).unwrap();
    app.restore(backup);
    assert_eq!(withdrawn.disabled_features, ["family_history"]);
    assert_eq!(app.family_history(&s, family(&p)), Err(Error::Forbidden));
    assert!(app.records[&s.0].family.is_empty());
}

#[test]
fn foreign_backup_cannot_resurrect_a_deleted_account() {
    let (mut app, s, p) = setup(vec![candidate()]);
    let upload = submit(&mut app, &s, &p, "first");
    app.confirm(&s, &upload, confirmations(&app, &s, &upload), NOW)
        .unwrap();
    let backup = app.backup();
    app.start_deletion(&s).unwrap();
    for _ in 0..6 {
        app.delete_next(&s).unwrap();
    }
    let (mut fresh, other, _) = setup(vec![candidate()]);
    fresh.restore(backup);
    assert_eq!(fresh.me(&s), Err(Error::Forbidden));
    assert_eq!(fresh.export(&s, NOW), Err(Error::Forbidden));
    assert!(fresh.me(&other).is_ok());
}

#[test]
fn deletion_drops_every_late_write_even_after_restore() {
    let (mut app, s, p) = setup(vec![candidate()]);
    let upload = submit(&mut app, &s, &p, "first");
    let req = confirmations(&app, &s, &upload);
    let backup = app.backup();
    let job = app.start_deletion(&s).unwrap();
    assert_eq!(app.start_deletion(&s).unwrap(), job);
    assert_eq!(
        app.confirm(&s, &upload, req.clone(), NOW),
        Err(Error::Deleting)
    );
    assert_eq!(app.export(&s, NOW), Err(Error::Forbidden));
    for (n, expected) in [
        "source_files",
        "extracted_values",
        "index",
        "cache",
        "derived_results",
        "external_processing",
    ]
    .iter()
    .enumerate()
    {
        let progress = app.delete_next(&s).unwrap();
        assert_eq!(progress.steps[n].step, *expected);
        assert_eq!(
            progress
                .steps
                .iter()
                .filter(|step| step.state == "done")
                .count(),
            n + 1
        );
    }
    app.restore(backup);
    assert!(!app.records.contains_key(&s.0));
    assert_eq!(
        app.confirm(&s, &upload, req, NOW)
            .unwrap_err()
            .public_error(),
        (409, "ONJ-PS-S-031")
    );
    assert_eq!(app.late_writes_rejected(&s).unwrap(), 2);
    assert!(app.me(&s).unwrap().deletion_pending);
}

#[test]
fn export_json_pdf_are_scoped_to_the_account() {
    let (mut app, s, p) = setup(vec![candidate()]);
    let upload = submit(&mut app, &s, &p, "first");
    app.confirm(&s, &upload, confirmations(&app, &s, &upload), NOW)
        .unwrap();
    let other = app.create_account().unwrap();
    grant(&mut app, &other, "service_required");
    let export = app.export(&s, NOW).unwrap();
    assert_eq!(export.contracts.len(), 1);
    let doc = serde_json::to_string(&export).unwrap();
    assert!(doc.contains("470021") && !doc.contains("password"));
    let pdf = app.export_pdf(&s, NOW).unwrap();
    assert!(pdf.starts_with(b"%PDF-1.4"));
    assert!(String::from_utf8(pdf).unwrap().contains("KRW 470021"));
    assert!(app.export(&other, NOW).unwrap().contracts.is_empty());
    assert!(!String::from_utf8(app.export_pdf(&other, NOW).unwrap())
        .unwrap()
        .contains("470021"));
}
