use onjeon_ai_review::labels::*;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

#[test]
fn extraction_o03_label_promotion_needs_approved_dictionary_and_unambiguous_mapping() {
    let mut dictionary: Value = serde_json::from_slice(CANDIDATE).unwrap();
    assert!(candidate_complete(CANDIDATE));
    let mut incomplete = dictionary.clone();
    incomplete["kinds"].as_array_mut().unwrap().pop();
    assert!(!candidate_complete(
        &serde_json::to_vec(&incomplete).unwrap()
    ));
    let registered = vec!["O03".to_string()];
    let check = |d: &Value, registered: &[String], approved: bool| {
        let bytes = serde_json::to_vec(d).unwrap();
        let approval = Approval {
            registered_decisions: registered,
            approved,
            reviewer: "fixture",
            review_evidence: "fixture_only",
            dictionary_sha256: &format!("{:x}", Sha256::digest(&bytes)),
            version: "v1-candidate.1",
        };
        promote(
            &bytes,
            &approval,
            "보장 대상",
            Some(Code {
                system: "KCD",
                revision: 8,
                target_revision: 9,
                code: "SYNTHETIC",
            }),
        )
    };
    assert_eq!(check(&dictionary, &[], true), Err(Block::Unregistered));
    assert_eq!(
        check(&dictionary, &registered, true),
        Err(Block::Unapproved)
    );
    // No approval is recorded. Mutate only an in-memory copy for the positive test.
    dictionary["status"] = json!("approved");
    assert_eq!(
        check(&dictionary, &registered, false),
        Err(Block::Unapproved)
    );
    assert_eq!(
        check(&dictionary, &registered, true),
        Err(Block::UnknownMapping)
    );
    let raw = format!("raw:sha256:{}", "a".repeat(64));
    for edition in dictionary["editions"].as_array_mut().unwrap() {
        edition["raw_asset"] = json!(raw);
    }
    let mapping = json!({"system":"KCD","from_revision":8,"to_revision":9,
        "from_code":"SYNTHETIC","to_code":"MOCK","evidence":raw});
    dictionary["mappings"] = json!([mapping]);
    assert_eq!(
        check(&dictionary, &registered, true),
        Ok(Some("MOCK".into()))
    );
    dictionary["mappings"] = json!([mapping, mapping]);
    assert_eq!(
        check(&dictionary, &registered, true),
        Err(Block::UnknownMapping)
    );
}
