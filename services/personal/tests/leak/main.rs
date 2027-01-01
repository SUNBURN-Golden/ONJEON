//! Exercise the same account-scoped transport and sink projections as the binary.
use onjeon_contracts::Sensitivity;
use onjeon_personal::{
    boundary::{combine, Destination::*, Reply},
    transport::Request,
    DocumentReader, Error, LocalReader, PdfPart, Personal, Session, CACHE_CONTROL,
};
use serde_json::{json, Value};

fn request(app: &mut Personal, s: &Session, method: &str, path: &str, body: Value) -> Reply {
    app.handle(
        s,
        Request {
            method,
            path,
            body,
            pdf: None,
        },
        "2026-12-31T00:00:00Z",
        &LocalReader,
    )
}
fn grant(app: &mut Personal, s: &Session, purpose: &str) {
    assert_eq!(
        request(
            app,
            s,
            "POST",
            "/v1/consents",
            json!({"purpose":purpose,"version":"one"})
        )
        .status,
        200
    );
}
fn setup() -> (Personal, Session, String) {
    let mut app = Personal::new("rel:20261001-1", vec![]).unwrap();
    let s = app.create_account().unwrap();
    grant(&mut app, &s, "service_required");
    let response = request(
        &mut app,
        &s,
        "POST",
        "/v1/profiles",
        json!({"relation_label":"self","birth_year":1978}),
    );
    let profile = response.deliver(&s).unwrap()["body"]["profile_id"]
        .as_str()
        .unwrap()
        .to_owned();
    (app, s, profile)
}
fn private_reply() -> Reply {
    let (mut app, s, _) = setup();
    let reply = request(&mut app, &s, "GET", "/v1/me/export", Value::Null);
    assert_eq!(reply.status, 200);
    reply
}

#[test]
fn leak_cross_account_errors_are_indistinguishable_and_uncacheable() {
    let (mut app, s, profile) = setup();
    let other = app.create_account().unwrap();
    grant(&mut app, &other, "service_required");
    let path = format!("/v1/profiles/{profile}");
    let real = request(&mut app, &other, "GET", &path, Value::Null)
        .deliver(&other)
        .unwrap();
    let absent = request(&mut app, &other, "GET", "/v1/profiles/absent", Value::Null)
        .deliver(&other)
        .unwrap();
    assert_eq!(real, absent);
    let expected = onjeon_contracts::errors::catalog()
        .error_response("ONJ-PS-A-030", "local-request")
        .unwrap();
    assert_eq!(
        real,
        json!({"status":403,"body":expected,"headers":{"Cache-Control":CACHE_CONTROL}})
    );
    let own = request(&mut app, &s, "GET", &path, Value::Null);
    assert_eq!(own.status, 200);
    assert_eq!(own.deliver(&other), Err(Error::Forbidden));
    let delivered = request(&mut app, &s, "GET", &path, Value::Null)
        .deliver(&s)
        .unwrap();
    assert_eq!(delivered["headers"]["Cache-Control"], "private, no-store");
    assert_eq!(delivered["body"]["birth_year"], 1978);
}

#[test]
fn leak_logs_expose_status_only() {
    let response = private_reply();
    assert_eq!(response.project(Log).unwrap(), json!({"status":200}));
}

#[test]
fn leak_analytics_rejects_sensitive_replies() {
    assert_eq!(private_reply().project(Analytics), Err(Error::Forbidden));
    assert_eq!(
        combine(&[Sensitivity::PrivatePolicy, Sensitivity::PrivateHealth]),
        Sensitivity::PrivateHealth
    );
    assert_eq!(
        combine(&[Sensitivity::PrivateHealth, Sensitivity::GeneticPrivate]),
        Sensitivity::GeneticPrivate
    );
}

#[test]
fn leak_crash_reports_exclude_body_and_free_text() {
    let (mut app, s, profile) = setup();
    let bad = request(
        &mut app,
        &s,
        "POST",
        "/v1/family-history",
        json!({"profile_id":profile,
        "items":[{"topic":"heart","state":"present","extra":"Canary"}]}),
    );
    assert_eq!(bad.status, 400);
    assert_eq!(bad.project(Crash), Err(Error::Forbidden));
    let delivered = bad.deliver(&s).unwrap();
    assert!(!delivered.to_string().contains("Canary"));
    assert_eq!(delivered, Reply::invalid_request(&s).deliver(&s).unwrap());
    let envelope: onjeon_contracts::ErrorResponse =
        serde_json::from_value(delivered["body"].clone()).unwrap();
    assert!(onjeon_contracts::checks::check_error_response(&envelope).is_empty());
    assert_eq!(private_reply().project(Crash), Err(Error::Forbidden));
}

#[test]
fn leak_search_and_public_destinations_reject_policy_data() {
    let reply = private_reply();
    for destination in [
        Search,
        PublicResponse,
        PublicCache,
        KnowledgeRelease,
        ObjectStore,
    ] {
        assert_eq!(reply.project(destination), Err(Error::Forbidden));
    }
}

#[test]
fn leak_external_ai_and_third_parties_stay_disabled_even_with_consent() {
    let (mut app, s, _) = setup();
    for purpose in [None, Some("document_processing"), Some("external_ai")] {
        if let Some(p) = purpose {
            grant(&mut app, &s, p);
        }
        let reply = request(&mut app, &s, "GET", "/v1/me/export", Value::Null);
        assert_eq!(reply.sensitivity, Sensitivity::PrivateHealth);
        for destination in [ExternalAi, Insurer, Agent] {
            assert_eq!(reply.project(destination), Err(Error::Forbidden));
        }
    }
}

#[test]
fn leak_console_has_no_identifiers_or_sensitive_fields() {
    assert_eq!(
        private_reply().project(Console).unwrap(),
        json!({"status":200})
    );
}

#[test]
fn leak_denominator_signal_is_never_queued() {
    use onjeon_api_types::{ExtractedField, SourceRegion};
    struct AbsentProduct;
    impl DocumentReader for AbsentProduct {
        fn extract(&self, _: &[u8], _: &[u8]) -> onjeon_personal::Result<Vec<ExtractedField>> {
            Ok([
                ("product", "private_canary"),
                ("code", "unlisted"),
                ("date", "2024-04-01"),
                ("insured_amount_krw", "unknown"),
            ]
            .into_iter()
            .map(|(key, value)| ExtractedField {
                field: key.into(),
                read_value: value.into(),
                source_region: Some(SourceRegion {
                    page: 1,
                    x0: 1.,
                    y0: 2.,
                    x1: 11.,
                    y1: 12.,
                }),
            })
            .collect())
        }
    }
    let (mut app, s, profile) = setup();
    grant(&mut app, &s, "document_processing");
    let synthetic = app.export_pdf(&s, "2026-12-31T00:00:00Z").unwrap();
    let upload = app
        .upload(
            &s,
            &profile,
            "sample",
            PdfPart {
                file: &synthetic,
                password: &mut [],
            },
            &AbsentProduct,
        )
        .unwrap();
    let path = format!("/v1/policy-imports/{}", upload.upload_id);
    let detail = request(&mut app, &s, "GET", &path, Value::Null);
    assert_eq!(detail.project(CollectionQueue), Err(Error::Forbidden));
    let body = detail.deliver(&s).unwrap();
    assert_eq!(body["body"]["contract_version_match"], "unmatched");
    assert!(body.to_string().contains("private_canary"));
}
