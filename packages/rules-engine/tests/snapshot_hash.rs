use onjeon_rules_engine::{Rule, ENGINE_VERSION};
use serde_json::{json, Value as J};
use sha2::{Digest, Sha256};

fn rule_doc(version: &str, inputs: J) -> J {
    json!({
        "schema_version": version,
        "rule_id": "snapshot-test",
        "rule_version": "1",
        "publication_state": "fixture_only",
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "evidence_refs": [],
        "inputs": inputs,
        "eligibility": true,
        "amount": {"krw": 1}
    })
}

fn rule(version: &str, inputs: J) -> Rule {
    Rule::from_json(&rule_doc(version, inputs)).unwrap()
}

fn hash(rule: &Rule, inputs: &J) -> String {
    rule.evaluate(inputs).unwrap().input_snapshot_hash
}

/// Golden pin for the build identifier recorded in every result and release
/// manifest. It is the evaluator version, independent of the Cargo package
/// version (see tools/evidence/audit7-engine-version-bump/README.md).
#[test]
fn engine_version_golden() {
    assert_eq!(ENGINE_VERSION, "0.2.2+snapshot-json-1");
}

#[test]
fn serialized_engine_version_matches_shared_fixtures() {
    let manifest: J = serde_json::from_str(include_str!(
        "../../schemas/codegen/tests/fixtures/ReleaseManifest.fixture.json"
    ))
    .unwrap();
    assert_eq!(manifest["engine_version"], ENGINE_VERSION);
    assert_eq!(
        manifest["rule_schema_versions"],
        json!(["rule-0.1", "rule-0.2"])
    );

    let payable: J = serde_json::from_str(include_str!(
        "../../schemas/codegen/tests/fixtures/EvaluationResult.payable.fixture.json"
    ))
    .unwrap();
    let undetermined: J = serde_json::from_str(include_str!(
        "../../schemas/codegen/tests/fixtures/EvaluationResult.undetermined.fixture.json"
    ))
    .unwrap();
    let evaluated: J = serde_json::from_str(include_str!(
        "../../schemas/codegen/tests/fixtures/ScenarioResult.evaluated.fixture.json"
    ))
    .unwrap();
    let zero_denominator: J = serde_json::from_str(include_str!(
        "../../schemas/codegen/tests/fixtures/ScenarioResult.zero_denominator.fixture.json"
    ))
    .unwrap();

    for (name, fixture, schema_version) in [
        ("payable", &payable, "rule-0.2"),
        ("undetermined", &undetermined, "rule-0.2"),
        ("evaluated scenario", &evaluated["evaluation"], "rule-0.1"),
        (
            "zero denominator scenario",
            &zero_denominator["evaluation"],
            "rule-0.2",
        ),
    ] {
        let result = rule(schema_version, json!({}))
            .evaluate(&json!({}))
            .unwrap();
        let wire = serde_json::to_value(result).unwrap();
        assert_eq!(wire["schema_version"], schema_version, "{name}");
        assert_eq!(wire["engine_version"], manifest["engine_version"], "{name}");
        for field in ["schema_version", "engine_version"] {
            assert_eq!(wire[field], fixture[field], "{name} {field}");
        }
    }
}

#[test]
fn hash_matches_independent_canonical_json_with_all_input_types() {
    let rule = rule(
        "rule-0.2",
        json!({
            "z": "string", "money": "money_krw", "list": "class_money_list",
            "int": "int", "date": "date", "bool": "bool", "absent": "string"
        }),
    );
    let inputs = json!({
        "z": "보험=\n\"\\\t\r\u{0000}\u{001f}\u{007f}\u{0085}\u{200d}\u{2028}😀",
        "money": i64::MAX, "int": i64::MIN, "date": "1970-01-01", "bool": false,
        "list": [{"krw": null, "class": "수술=\n\"\\"}, {"class": "B", "krw": 0}]
    });
    // Hand-written preimage: JSON escaping, sorted keys at every depth, tagged runtime
    // types, dates in epoch days, and explicit unknowns. No Display/Debug formatting.
    let canonical = concat!(
        r#"{"absent":{"type":"unknown"},"bool":{"type":"bool","value":false},"date":{"type":"date","value":0},"int":{"type":"int","value":-9223372036854775808},"list":{"type":"class_money_list","value":[{"class":"수술=\n\"\\","krw":null},{"class":"B","krw":0}]},"money":{"type":"money","value":9223372036854775807},"z":{"type":"string","value":"보험=\n\"\\\t\r\u0000\u001f"#,
        "\u{007f}\u{0085}\u{200d}\u{2028}😀",
        r#""}}"#
    );
    let expected = format!("{:x}", Sha256::digest(canonical.as_bytes()));
    assert_eq!(hash(&rule, &inputs), expected);
    // Repeated evaluations include the same trace and version as well as the same hash.
    let first = rule.evaluate(&inputs).unwrap();
    assert_eq!(first.engine_version, ENGINE_VERSION);
    assert_eq!(
        serde_json::to_vec(&first).unwrap(),
        serde_json::to_vec(&rule.evaluate(&inputs).unwrap()).unwrap()
    );
}

#[test]
fn escaped_strings_match_golden_hash_and_trace() {
    // Pins computed independently with Python json (compact, sorted UTF-8) and hashlib.
    let golden: J =
        serde_json::from_str(include_str!("fixtures/snapshot-json-1.strings.golden.json")).unwrap();
    for version in ["rule-0.1", "rule-0.2"] {
        let value = &golden["value"];
        let trace_result = &golden["trace_result"];
        let mut doc = rule_doc(version, json!({"event": "string"}));
        doc["eligibility"] = json!({"eq": [{"input": "event"}, {"str": value}]});
        let mut inputs = json!({"event": value});
        if version == "rule-0.2" {
            doc["inputs"]["events"] = json!("class_money_list");
            inputs["events"] = json!([{"class": value, "krw": null}, {"class": "B", "krw": 0}]);
        }
        let result = Rule::from_json(&doc).unwrap().evaluate(&inputs).unwrap();
        assert_eq!(
            result.input_snapshot_hash,
            golden["input_snapshot_hashes"][version].as_str().unwrap(),
            "{version} snapshot"
        );
        assert_eq!(
            serde_json::to_value(&result.trace).unwrap(),
            json!([
                {"path": "eligibility.eq[0]", "op": "input", "result": trace_result},
                {"path": "eligibility.eq[1]", "op": "lit", "result": trace_result},
                {"path": "eligibility", "op": "eq", "result": "true"},
                {"path": "amount", "op": "lit", "result": "1 KRW"}
            ]),
            "{version} trace"
        );
    }
}

#[test]
fn date_string_and_ordered_list_match_golden_snapshot() {
    let golden: J = serde_json::from_str(include_str!(
        "fixtures/snapshot-json-1.mixed-inputs.golden.json"
    ))
    .unwrap();
    let rule = rule(
        "rule-0.2",
        json!({"event_code": "string", "events": "class_money_list", "service_date": "date"}),
    );
    // Pin the public evaluation result to a digest computed independently of the engine.
    assert_eq!(
        hash(&rule, &golden["inputs"]),
        golden["input_snapshot_hash"].as_str().unwrap()
    );
}

#[test]
fn delimiter_injection_no_longer_collides() {
    for version in ["rule-0.1", "rule-0.2"] {
        let split = rule(version, json!({"a": "bool", "b": "bool"}));
        let joined = rule(version, json!({"a=true\nb": "bool"}));
        // Both previously hashed the bytes `a=true\nb=false\n`.
        assert_ne!(
            hash(&split, &json!({"a": true, "b": false})),
            hash(&joined, &json!({"a=true\nb": false}))
        );
        let equals = rule(version, json!({"a=": "string"}));
        let plain = rule(version, json!({"a": "string"}));
        assert_ne!(
            hash(&equals, &json!({"a=": "x"})),
            hash(&plain, &json!({"a": "=x"}))
        );
    }
}

#[test]
fn object_order_and_null_vs_missing_do_not_change_the_snapshot() {
    for version in ["rule-0.1", "rule-0.2"] {
        let a = rule(
            version,
            serde_json::from_str(r#"{"z":"string","a":"bool"}"#).unwrap(),
        );
        let b = rule(
            version,
            serde_json::from_str(r#"{"a":"bool","z":"string"}"#).unwrap(),
        );
        let x = serde_json::from_str(r#"{"z":"보험","a":true}"#).unwrap();
        let y = serde_json::from_str(r#"{"a":true,"z":"보험"}"#).unwrap();
        assert_eq!(hash(&a, &x), hash(&b, &y));
        assert_eq!(
            hash(&a, &json!({})),
            hash(&a, &json!({"z": null, "a": null}))
        );
        assert_ne!(hash(&a, &json!({})), hash(&a, &json!({"a": false})));
        assert_ne!(hash(&a, &json!({})), hash(&a, &json!({"z": "unknown"})));
    }
}

#[test]
fn runtime_types_and_string_bytes_remain_distinct() {
    for version in ["rule-0.1", "rule-0.2"] {
        let mut hashes = std::collections::BTreeSet::new();
        for (ty, value) in [
            ("bool", json!(false)),
            ("int", json!(0)),
            ("money_krw", json!(0)),
            ("date", json!("1970-01-01")),
            ("string", json!("0")),
            ("string", json!("unknown")),
            ("string", json!("")),
            ("string", json!("\n")),
            ("string", json!("\\n")),
            ("string", json!("é")),
            ("string", json!("e\u{0301}")),
            ("string", J::Null),
        ] {
            let rule = rule(version, json!({"x": ty}));
            assert!(
                hashes.insert(hash(&rule, &json!({"x": value}))),
                "{ty}: {value}"
            );
        }
        let window = rule(version, json!({"x":"bool"}));
        let inputs = json!({"x":null});
        let failed = window
            .evaluate_with_date_range_errors(&inputs, ["x"])
            .unwrap();
        let canonical = br#"{"x":{"type":"date_out_of_range"}}"#;
        assert_eq!(
            failed.input_snapshot_hash,
            format!("{:x}", Sha256::digest(canonical))
        );
        assert!(hashes.insert(failed.input_snapshot_hash));
        assert!(matches!(
            window.evaluate(&json!({"x":{"type":"date_out_of_range"}})),
            Err(onjeon_rules_engine::EvalError::BadInput { .. })
        ));
        assert!(matches!(
            window.evaluate_with_date_range_errors(&inputs, ["other"]),
            Err(onjeon_rules_engine::EvalError::UnknownInput(name)) if name == "other"
        ));
    }
}

#[test]
fn every_input_name_is_hashed_including_release_id_and_json_metacharacters() {
    for version in ["rule-0.1", "rule-0.2"] {
        let mut hashes = std::collections::BTreeSet::new();
        for name in [
            "release_id",
            "a=b",
            "a\nb",
            "a\\nb",
            "\"\\\t\u{0000}",
            "보험😀",
        ] {
            let rule = rule(version, json!({name: "bool"}));
            let a = hash(&rule, &json!({name: true}));
            assert_ne!(a, hash(&rule, &json!({name: false})), "{name}");
            assert!(hashes.insert(a), "{name}");
        }
    }
}

#[test]
fn list_member_order_amount_and_class_are_preserved_but_object_order_is_not() {
    let rule = rule("rule-0.2", json!({"events": "class_money_list"}));
    let initial = json!({"events": [{"class": "A=\n", "krw": null}, {"class": "B", "krw": 1}]});
    let reversed_keys =
        serde_json::from_str(r#"{"events":[{"krw":null,"class":"A=\n"},{"krw":1,"class":"B"}]}"#)
            .unwrap();
    assert_eq!(hash(&rule, &initial), hash(&rule, &reversed_keys));
    assert_eq!(
        hash(&rule, &json!({"events": []})),
        hash(&rule, &json!({"events": null}))
    );
    let mut hashes = std::collections::BTreeSet::from([hash(&rule, &initial)]);
    for inputs in [
        json!({"events": [{"class": "B", "krw": 1}, {"class": "A=\n", "krw": null}]}),
        json!({"events": [{"class": "A=\n", "krw": 0}, {"class": "B", "krw": 1}]}),
        json!({"events": [{"class": "A=\\n", "krw": null}, {"class": "B", "krw": 1}]}),
        json!({"events": onjeon_rules_engine::confirmed_empty_class_money_list()}),
        json!({"events": null}),
    ] {
        assert!(hashes.insert(hash(&rule, &inputs)), "{inputs}");
    }
}
