//! Rule identity follows the shared reference formats, and evidence must be distinct.
use onjeon_rules_engine::{Payout, Rule, RuleError};
use serde_json::{json, Value as J};

fn rule(version: &str, state: &str) -> J {
    json!({
        "rule_id": "identity-evidence", "rule_version": "1", "schema_version": version,
        "release_id": if state == "fixture_only" { J::Null } else { json!("rel:20261206-1") },
        "publication_state": state,
        "inputs": {}, "eligibility": true, "amount": {"krw": 1},
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "evidence_refs": ["clause-2", "clause-1"]
    })
}

fn each_loader(j: &J, mut check: impl FnMut(Result<Rule, RuleError>)) {
    check(Rule::from_json(j));
    check(Rule::from_json_str(&serde_json::to_string(j).unwrap()));
}

fn each_rule(mut check: impl FnMut(J)) {
    for version in ["rule-0.1", "rule-0.2"] {
        for state in ["fixture_only", "candidate", "released"] {
            check(rule(version, state));
        }
    }
}

#[test]
fn rule_ids_and_versions_reject_characters_outside_the_evidence_ref_token() {
    each_rule(|base| {
        for field in ["rule_id", "rule_version"] {
            for invalid in [
                "",
                " ",
                "\t\r\n",
                "\u{000b}\u{000c}",
                "\u{0085}\u{00a0}",
                "\u{2003}\u{3000}",
                "\u{2028}\u{2029}\u{202f}\u{205f}",
                " id",
                "i d",
                "id\n",
                "규칙-암-001",
                "é",
                "１",
                "id@1",
                "id#1",
                "id:1",
                "id/1",
                "id+1",
                "id\0",
            ] {
                let mut j = base.clone();
                j[field] = json!(invalid);
                each_loader(&j, |result| {
                    let err = result.expect_err(&format!("{field} {invalid:?} must fail at load"));
                    assert_eq!(err.path, field);
                    assert!(err.message.contains("^[A-Za-z0-9._-]+$"), "{err}");
                });
            }
        }
    });
}

#[test]
fn identifier_formats_are_checked_after_json_escape_decoding() {
    each_rule(|base| {
        for (field, valid, invalid, pattern) in [
            ("rule_id", r"ID\u002d1", r"ID\u00201", "^[A-Za-z0-9._-]+$"),
            (
                "rule_version",
                r"V\u002e1",
                r"V\u00401",
                "^[A-Za-z0-9._-]+$",
            ),
            (
                "release_id",
                r"rel\u003a20261206-1",
                r"rel:20261206-\u0661",
                "^rel:[0-9]{8}-[0-9]+$",
            ),
        ] {
            let mut j = base.clone();
            j[field] = json!("REPLACE");
            let text = serde_json::to_string(&j).unwrap();
            let invalid_text = text.replace("REPLACE", invalid);
            let err = Rule::from_json_str(&invalid_text).unwrap_err();
            assert_eq!(err.path, field);
            assert!(err.message.contains(pattern), "{err}");
            let valid_text = text.replace("REPLACE", valid);
            if field == "release_id" && base["publication_state"] == "fixture_only" {
                let err = Rule::from_json_str(&valid_text).unwrap_err();
                assert_eq!(err.path, field);
                assert!(err.message.contains("fixture_only"), "{err}");
                continue;
            }
            let decoded: J = serde_json::from_str(&valid_text).unwrap();
            let loaded = Rule::from_json_str(&valid_text).unwrap();
            assert_eq!(loaded.source_json(), &decoded);
            assert_eq!(
                loaded.content_hash(),
                Rule::from_json(&decoded).unwrap().content_hash()
            );
        }
    });
}

#[test]
fn release_ids_require_the_shared_prefix_and_ascii_digit_groups() {
    each_rule(|base| {
        for invalid in [
            "",
            "rel-1",
            "REL:20261206-1",
            "rel:2026120-1",
            "rel:202612060-1",
            "rel:2026-12-06-1",
            "rel:2026120a-1",
            "rel:2026120６-1",
            "rel:20261206",
            "rel:20261206-",
            "rel:20261206-+1",
            "rel:20261206-1-2",
            "rel:20261206-١",
            " rel:20261206-1",
            "rel:20261206-1\n",
            "rel:20261206-1\0",
        ] {
            let mut j = base.clone();
            j["release_id"] = json!(invalid);
            each_loader(&j, |result| {
                let err =
                    result.expect_err(&format!("invalid release {invalid:?} must fail at load"));
                assert_eq!(err.path, "release_id");
                assert!(err.message.contains("^rel:[0-9]{8}-[0-9]+$"), "{err}");
            });
        }
    });
}

#[test]
fn valid_identifiers_are_preserved_in_every_result_state() {
    each_rule(|base| {
        for (id, version, release) in [
            ("identity-evidence", "1", "rel:20261206-1"),
            ("Az09._-", "v1.2.3-RC_1", "rel:20261206-0002"),
            (".", "_", "rel:00000000-123456789012345678901234567890"),
        ] {
            let mut j = base.clone();
            j["rule_id"] = json!(id);
            j["rule_version"] = json!(version);
            if j["publication_state"] != "fixture_only" {
                j["release_id"] = json!(release);
            }
            j["inputs"] = json!({"eligible": "bool"});
            j["eligibility"] = json!({"input": "eligible"});
            let expected_release = j["release_id"].as_str();
            each_loader(&j, |result| {
                let loaded = result.unwrap();
                assert_eq!(loaded.rule_id(), id);
                assert_eq!(loaded.rule_version(), version);
                assert_eq!(loaded.release_id(), expected_release);
                assert_eq!(loaded.source_json(), &j);
                let reloaded = Rule::from_json(loaded.source_json()).unwrap();
                assert_eq!(loaded.content_hash(), reloaded.content_hash());
                for inputs in [
                    json!({"eligible": true}),
                    json!({"eligible": false}),
                    json!({"eligible": null}),
                    json!({}),
                ] {
                    let evaluated = loaded.evaluate(&inputs).unwrap();
                    match inputs.get("eligible").and_then(J::as_bool) {
                        Some(true) => assert!(matches!(evaluated.payout, Payout::Payable { .. })),
                        Some(false) => assert!(matches!(evaluated.payout, Payout::NotPayable)),
                        None => assert!(matches!(evaluated.payout, Payout::Undetermined { .. })),
                    }
                    assert_eq!(evaluated.rule_id, id);
                    assert_eq!(evaluated.rule_version, version);
                    assert_eq!(evaluated.release_id.as_deref(), expected_release);
                    assert_eq!(evaluated.rule_content_hash, loaded.content_hash());
                    let output = serde_json::to_value(&evaluated).unwrap();
                    for field in ["rule_id", "rule_version", "release_id", "publication_state"] {
                        assert_eq!(output[field], j[field]);
                    }
                    assert_eq!(
                        serde_json::to_vec(&evaluated).unwrap(),
                        serde_json::to_vec(&reloaded.evaluate(&inputs).unwrap()).unwrap()
                    );
                }
            });
        }
    });
}

#[test]
fn blank_evidence_refs_cannot_satisfy_the_evidence_requirement() {
    each_rule(|base| {
        for blank in ["", " ", "\t\r\n", "\u{2003}\u{3000}"] {
            for refs in [json!([blank]), json!(["clause-1", blank])] {
                let mut j = base.clone();
                let index = refs.as_array().unwrap().len() - 1;
                j["evidence_refs"] = refs;
                each_loader(&j, |result| {
                    let err = result.expect_err("blank evidence must fail at load");
                    assert_eq!(err.path, format!("evidence_refs[{index}]"));
                    assert!(err.message.contains("blank"), "{err}");
                });
            }
        }
    });
}

#[test]
fn duplicate_evidence_refs_are_rejected_at_the_repeated_index() {
    each_rule(|base| {
        for (refs, index) in [
            (json!(["clause-1", "clause-1"]), 1),
            (json!(["clause-2", "clause-1", "clause-2"]), 2),
        ] {
            let mut j = base.clone();
            j["evidence_refs"] = refs;
            each_loader(&j, |result| {
                let err = result.expect_err("duplicate evidence must fail at load");
                assert_eq!(err.path, format!("evidence_refs[{index}]"));
                assert!(err.message.contains("duplicate"), "{err}");
            });
        }
    });
}

#[test]
fn empty_evidence_list_is_allowed_only_for_fixtures() {
    each_rule(|mut j| {
        j["evidence_refs"] = json!([]);
        each_loader(&j, |result| {
            if j["publication_state"] == "fixture_only" {
                assert!(result.unwrap().evidence_refs().is_empty());
            } else {
                let err = result.expect_err("publishable rule must cite evidence");
                assert_eq!(err.path, "evidence_refs");
                assert!(err.message.contains("at least one"), "{err}");
            }
        });
    });
}

#[test]
fn valid_identity_and_distinct_refs_survive_loading_reloading_and_evaluation() {
    each_rule(|j| {
        each_loader(&j, |result| {
            let loaded = result.unwrap();
            assert_eq!(loaded.rule_id(), "identity-evidence");
            assert_eq!(loaded.evidence_refs(), ["clause-2", "clause-1"]);
            assert_eq!(loaded.source_json(), &j);
            let reloaded = Rule::from_json(loaded.source_json()).unwrap();
            assert_eq!(loaded.content_hash(), reloaded.content_hash());
            let evaluated = loaded.evaluate(&json!({})).unwrap();
            assert_eq!(evaluated.rule_id, loaded.rule_id());
            assert_eq!(evaluated.evidence_refs, loaded.evidence_refs());
            assert_eq!(evaluated.rule_content_hash, loaded.content_hash());
        });
    });
}
