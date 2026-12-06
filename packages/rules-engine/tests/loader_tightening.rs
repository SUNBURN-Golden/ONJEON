//! Validate example metadata and reject ambiguous or oversized JSON before hashing.
use onjeon_rules_engine::{Rule, RuleError};
use serde_json::{json, Value as J};

const KINDS: [&str; 3] = [
    "synthetic_not_a_real_product",
    "real_clause_design_validation",
    "ontology_case_validation",
];

fn base(version: &str, state: &str) -> J {
    json!({
        "rule_id": "loader-tightening", "rule_version": "1", "schema_version": version,
        "release_id": if state == "fixture_only" { J::Null } else { json!("rel:20261206-1") },
        "publication_state": state,
        "inputs": {"ok": "bool"}, "eligibility": {"input": "ok"},
        "amount": {"krw": 1}, "evidence_refs": ["clause-1"],
        "unknown_policy": "use_three_valued_logic_never_default_to_zero"
    })
}

fn each_rule(mut check: impl FnMut(J)) {
    for version in ["rule-0.1", "rule-0.2"] {
        for state in ["fixture_only", "candidate", "released"] {
            check(base(version, state));
        }
    }
}

fn duplicate_error(text: &str, key: &str) {
    let error = Rule::from_json_str(text).expect_err("duplicate member must not load");
    assert_eq!(error.path, "$");
    assert!(error.message.starts_with("invalid JSON:"), "{error}");
    assert!(
        error
            .message
            .contains(&format!("duplicate JSON key {key:?}")),
        "{error}"
    );
    assert!(error.message.contains("line "), "{error}");
}

fn with_member(doc: &J, member: &str) -> String {
    let text = serde_json::to_string(doc).unwrap();
    format!("{{{member},{}", &text[1..])
}

fn load_both(doc: &J) -> [Result<Rule, RuleError>; 2] {
    [Rule::from_json(doc), Rule::from_json_str(&doc.to_string())]
}

fn assert_json_limit(doc: &J, message: &str) {
    for result in load_both(doc) {
        let Err(error) = result else {
            panic!("oversized rule JSON must fail at load");
        };
        assert_eq!(error.path, "$");
        assert_eq!(error.message, message);
    }
}

#[test]
fn rule_json_depth_limit_is_inclusive() {
    each_rule(|mut doc| {
        let mut eligibility = json!(true);
        // The rule root and the boolean each take one level. Each `all` adds
        // two levels, one for the operator object and one for its arguments.
        for _ in 0..31 {
            eligibility = json!({"all": [eligibility]});
        }
        doc["eligibility"] = eligibility;
        for result in load_both(&doc) {
            assert_eq!(result.unwrap().source_json(), &doc);
        }

        doc["eligibility"] = json!({"not": doc["eligibility"].take()});
        assert_json_limit(&doc, "rule JSON exceeds maximum depth of 64");

        // A chain of `not` objects fits more recursive operators at the same depth.
        let mut eligibility = json!(true);
        for _ in 0..62 {
            eligibility = json!({"not": eligibility});
        }
        doc["eligibility"] = eligibility;
        for result in load_both(&doc) {
            result.unwrap().evaluate(&json!({})).unwrap();
        }
        doc["eligibility"] = json!({"not": doc["eligibility"].take()});
        assert_json_limit(&doc, "rule JSON exceeds maximum depth of 64");
    });
}

#[test]
fn rule_json_node_limit_is_inclusive_and_covers_metadata() {
    each_rule(|mut doc| {
        // Base consumes 14 values including the root, excluding array entries.
        doc["evidence_refs"] = J::Array(
            (0..8_192 - 14)
                .map(|index| json!(format!("clause-{index}")))
                .collect(),
        );
        for result in load_both(&doc) {
            assert_eq!(result.unwrap().source_json(), &doc);
        }

        doc["inputs"]["another_flag"] = json!("bool");
        assert_json_limit(&doc, "rule JSON exceeds maximum node count of 8192");
    });
}

#[test]
fn rule_json_node_budget_is_shared_by_eligibility_and_amount() {
    each_rule(|mut doc| {
        let wide = json!({"all": vec![json!({"all": vec![true; 64]}); 63]});
        let eligibility = wide.clone();
        let amount = json!({"if": wide, "then": {"krw": 1}, "else": {"krw": 2}});
        for (field, expression) in [("eligibility", &eligibility), ("amount", &amount)] {
            let mut single = doc.clone();
            single[field] = expression.clone();
            for result in load_both(&single) {
                result.expect("each expression alone fits the rule budget");
            }
        }

        doc["eligibility"] = eligibility;
        doc["amount"] = amount;
        assert_json_limit(&doc, "rule JSON exceeds maximum node count of 8192");
    });
}

#[test]
fn example_kind_rejects_wrong_types_blank_and_unknown_values() {
    each_rule(|base| {
        for value in [
            J::Null,
            json!(true),
            json!(1),
            json!(1.5),
            json!([]),
            json!({}),
            json!({"release_id": "x"}),
            json!(""),
            json!(" \t\u{3000}"),
            json!("synthetic"),
            json!("REAL_CLAUSE_DESIGN_VALIDATION"),
            json!(" ontology_case_validation"),
            json!("ontology_case_validation\n"),
        ] {
            let mut doc = base.clone();
            doc["example_kind"] = value;
            for result in [
                Rule::from_json(&doc),
                Rule::from_json_str(&serde_json::to_string(&doc).unwrap()),
            ] {
                let error = result.expect_err("invalid example kind must not load");
                assert_eq!(error.path, "example_kind");
                for kind in KINDS {
                    assert!(error.message.contains(kind), "{error}");
                }
            }
        }
    });
}

#[test]
fn example_kind_requires_fixture_only() {
    each_rule(|mut doc| {
        for kind in KINDS {
            doc["example_kind"] = json!(kind);
            for result in load_both(&doc) {
                if doc["publication_state"] == "fixture_only" {
                    assert_eq!(result.unwrap().source_json(), &doc);
                } else {
                    let error = result.expect_err("validation examples must be fixture_only");
                    assert_eq!(error.path, "example_kind");
                    assert!(error.message.contains("fixture_only"), "{error}");
                }
            }
        }
    });
}

#[test]
fn example_kind_is_optional_and_fixture_tags_preserve_source_hash_and_results() {
    each_rule(|base| {
        let untagged = Rule::from_json(&base).unwrap();
        if base["publication_state"] != "fixture_only" {
            return;
        }
        let mut hashes = std::collections::BTreeSet::new();
        hashes.insert(untagged.content_hash().to_owned());
        for kind in KINDS {
            let mut doc = base.clone();
            doc["example_kind"] = json!(kind);
            let text = serde_json::to_string_pretty(&doc).unwrap();
            let loaded = Rule::from_json_str(&text).unwrap();
            let reloaded = Rule::from_json(loaded.source_json()).unwrap();
            assert_eq!(loaded.source_json(), &doc);
            assert_eq!(loaded.content_hash(), reloaded.content_hash());
            assert!(hashes.insert(loaded.content_hash().to_owned()));
            for inputs in [json!({"ok": true}), json!({"ok": false}), json!({})] {
                let result = loaded.evaluate(&inputs).unwrap();
                assert_eq!(result.payout, untagged.evaluate(&inputs).unwrap().payout);
                assert_eq!(result.rule_content_hash, loaded.content_hash());
                assert_eq!(
                    serde_json::to_vec(&result).unwrap(),
                    serde_json::to_vec(&reloaded.evaluate(&inputs).unwrap()).unwrap()
                );
            }
        }
    });
}

#[test]
fn evaluation_serializes_the_rule_publication_state() {
    each_rule(|doc| {
        for result in load_both(&doc) {
            let rule = result.unwrap();
            for inputs in [json!({"ok": true}), json!({"ok": false}), json!({})] {
                let result = serde_json::to_value(rule.evaluate(&inputs).unwrap()).unwrap();
                assert_eq!(result["publication_state"], doc["publication_state"]);
                assert_eq!(result["release_id"], doc["release_id"]);
            }
        }
    });
}

#[test]
fn duplicate_top_level_members_fail_even_when_identical_or_last_value_is_valid() {
    each_rule(|mut doc| {
        if doc["publication_state"] == "fixture_only" {
            doc["example_kind"] = json!(KINDS[0]);
        }
        doc["calendar"] = json!("Asia/Seoul");
        if doc["schema_version"] == "rule-0.2" {
            doc["contract_effect"] = json!("none");
        }
        for (key, value) in doc.as_object().unwrap() {
            let encoded_key = serde_json::to_string(key).unwrap();
            for earlier in [value.clone(), J::Null, json!({"ignored": true})] {
                duplicate_error(&with_member(&doc, &format!("{encoded_key}:{earlier}")), key);
            }
        }
    });
}

#[test]
fn duplicate_nested_members_fail_in_inputs_expressions_parameters_and_dead_branches() {
    each_rule(|base| {
        for (field, raw, key) in [
            ("inputs", r#"{"ok":"int","ok":"bool"}"#, "ok"),
            ("amount", r#"{"krw":0,"krw":1}"#, "krw"),
            (
                "eligibility",
                r#"{"input":"missing","input":"ok"}"#,
                "input",
            ),
            ("eligibility", r#"{"all":[false],"all":[true]}"#, "all"),
            (
                "amount",
                r#"{"multiply_rate":[{"krw":1},"0.5",{"rounding":"ceil","rounding":"floor","unit":1}]}"#,
                "rounding",
            ),
            (
                "amount",
                r#"{"multiply_rate":[{"krw":1},"0.5",{"rounding":"floor","unit":100,"unit":1}]}"#,
                "unit",
            ),
            (
                "eligibility",
                r#"{"eq":[{"date_add":[{"date":"2026-01-01"},{"value":2,"value":1,"unit":"day"}]},{"date":"2026-01-02"}]}"#,
                "value",
            ),
        ] {
            let mut doc = base.clone();
            doc.as_object_mut().unwrap().remove(field);
            duplicate_error(&with_member(&doc, &format!("{field:?}:{raw}")), key);
            if field != "inputs" {
                let fallback = &base[field];
                let dead_branch = format!(r#"{{"if":false,"then":{raw},"else":{fallback}}}"#);
                duplicate_error(&with_member(&doc, &format!("{field:?}:{dead_branch}")), key);
            }
        }
    });
    let mut doc = base("rule-0.2", "fixture_only");
    doc.as_object_mut().unwrap().remove("amount");
    duplicate_error(
        &with_member(
            &doc,
            r#""amount":{"multiply_rate":[{"krw":1},{"anniversary_band":[{"date":"2020-01-01"},{"date":"2026-01-01"},[[0,"0.5"]],{"boundary":"upper_inclusive","boundary":"lower_inclusive"}]},{"rounding":"floor","unit":1}]}"#,
        ),
        "boundary",
    );
}

#[test]
fn duplicate_keys_are_compared_after_json_string_decoding() {
    each_rule(|base| {
        for member in [
            r#""rule_\u0069d":"earlier""#,
            r#""\u0072ule_id":"loader-tightening""#,
        ] {
            duplicate_error(&with_member(&base, member), "rule_id");
        }
        let mut doc = base.clone();
        doc.as_object_mut().unwrap().remove("inputs");
        for (raw, key) in [
            (r#""inputs":{"ok":"bool","\u006fk":"bool"}"#, "ok"),
            (
                r#""inputs":{"규칙":"bool","\uaddc\uce59":"bool","ok":"bool"}"#,
                "규칙",
            ),
            (
                r#""inputs":{"a\"b":"bool","a\u0022b":"bool","ok":"bool"}"#,
                "a\"b",
            ),
        ] {
            duplicate_error(&with_member(&doc, raw), key);
        }
    });
}

#[test]
fn repeated_keys_in_separate_objects_and_key_like_string_contents_are_valid() {
    each_rule(|mut doc| {
        doc["evidence_refs"][0] = json!("{\"rule_id\":1,\"rule_id\":2} \\ \"규칙\"");
        doc["eligibility"] = json!({"all": [
            {"eq": [{"str": "규칙"}, {"str": "규칙"}]},
            {"eq": [{"krw": 1}, {"krw": 1}]}
        ]});
        let text = serde_json::to_string_pretty(&doc).unwrap();
        let escaped = text.replace("규칙", r"\uaddc\uce59");
        for text in [text, escaped] {
            let loaded = Rule::from_json_str(&text).unwrap();
            let value_loaded = Rule::from_json(&doc).unwrap();
            assert_eq!(loaded.source_json(), &doc);
            assert_eq!(loaded.content_hash(), value_loaded.content_hash());
            assert_eq!(
                loaded.evaluate(&json!({})).unwrap(),
                value_loaded.evaluate(&json!({})).unwrap()
            );
        }
    });
}
