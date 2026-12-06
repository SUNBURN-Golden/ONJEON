use onjeon_rules_engine::Rule;
use serde_json::{json, Value};

const CLAIM: &str = "assertion:01ARZ3NDEKTSV4RRFFQ69G5FAV";
const CLAUSE: &str = "clause:seg:0123456789ab:p1-2:terms:seg-1.0/art1#p1:docproc-text@1.0";

fn rule() -> Value {
    json!({
        "rule_id": "trace-rule", "rule_version": "1", "schema_version": "rule-0.2",
        "inputs": {"pay": "bool", "count": "int"}, "eligibility": "pay",
        "amount": {"if": "pay", "then": {"multiply_count": [{"krw": 2}, "count"]}, "else": {"krw": 3}},
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "publication_state": "fixture_only", "evidence_refs": [CLAIM, CLAIM.replace("assertion:", "ted:"), CLAUSE],
        "trace_evidence_refs": {"eligibility": CLAIM, "amount.then": CLAUSE}
    })
}

#[test]
fn trace_marks_only_executed_annotated_nodes_and_retains_deferred_errors() {
    let source = rule();
    let engine = Rule::from_json_str(&source.to_string()).unwrap();
    let unannotated = {
        let mut source = source.clone();
        source
            .as_object_mut()
            .unwrap()
            .remove("trace_evidence_refs");
        Rule::from_json(&source).unwrap()
    };
    assert_ne!(engine.content_hash(), unannotated.content_hash());
    for (inputs, expect_then) in [
        (json!({"pay": true, "count": 1}), true),
        (json!({"pay": false, "count": 1}), false),
        (json!({"count": i64::MAX}), true),
    ] {
        let value = serde_json::to_value(engine.evaluate(&inputs).unwrap()).unwrap();
        let legacy = serde_json::to_value(unannotated.evaluate(&inputs).unwrap()).unwrap();
        assert!(legacy["trace"]
            .as_array()
            .unwrap()
            .iter()
            .all(|entry| entry.get("evidence_ref").is_none()));
        let entries = value["trace"].as_array().unwrap();
        let marked: Vec<_> = entries
            .iter()
            .filter_map(|entry| {
                entry
                    .get("evidence_ref")
                    .map(|reference| (entry["path"].as_str().unwrap(), reference.as_str().unwrap()))
            })
            .collect();
        if expect_then {
            assert_eq!(
                marked,
                vec![("eligibility", CLAIM), ("amount.then", CLAUSE)]
            );
        } else {
            assert_eq!(marked, vec![("eligibility", CLAIM)]);
        }
        if inputs.get("pay").is_none() {
            let deferred = entries
                .iter()
                .find(|entry| entry["path"] == "amount.then")
                .unwrap();
            assert!(deferred["result"].as_str().unwrap().starts_with("error:"));
        }
        assert_eq!(
            engine.evaluate(&inputs).unwrap(),
            Rule::from_json(&source).unwrap().evaluate(&inputs).unwrap()
        );
    }
}

#[test]
fn loader_rejects_unbound_annotations_and_paths_that_are_not_expressions() {
    let cases = [
        (json!(null), "must be an object"),
        (json!({"amount": "not-listed"}), "must reference an entry"),
        (json!({"amount": [CLAIM]}), "must reference an entry"),
        (
            json!({"amount.else.krw": CLAUSE}),
            "must name an expression path",
        ),
        (
            json!({"amount.then.multiply_count[2]": CLAUSE}),
            "must name an expression path",
        ),
        (json!({"": CLAUSE}), "must name an expression path"),
    ];
    for (annotations, message) in cases {
        let mut source = rule();
        source["trace_evidence_refs"] = annotations;
        for err in [
            Rule::from_json(&source).unwrap_err(),
            Rule::from_json_str(&source.to_string()).unwrap_err(),
        ] {
            assert!(err.to_string().contains("trace_evidence_refs"), "{err}");
            assert!(err.to_string().contains(message), "{err}");
        }
    }
}
