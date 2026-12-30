use onjeon_rules_engine::{AmountOut, EvalError, Payout, Rule};
use serde_json::{json, Value as J};

fn base(eligibility: J, amount: J) -> J {
    json!({
        "rule_id": "t", "rule_version": "1", "schema_version": "rule-0.1", "calendar": "Asia/Seoul",
        "inputs": {"amt": "money_krw", "d1": "date", "d2": "date", "n": "int", "flag": "bool"},
        "eligibility": eligibility, "amount": amount,
        "unknown_policy": "use_three_valued_logic_never_default_to_zero",
        "evidence_refs": ["x"], "publication_state": "fixture_only"
    })
}

fn amount_of(rule_amount: J, inputs: J) -> AmountOut {
    let rule = Rule::from_json(&base(json!(true), rule_amount)).unwrap();
    match rule.evaluate(&inputs).unwrap().payout {
        Payout::Payable { amount } => amount,
        other => panic!("expected payable, got {other:?}"),
    }
}

#[test]
fn rounding_modes_are_explicit_and_exact() {
    let mk = |mode: &str| json!({"multiply_rate": ["amt", "0.5", {"rounding": mode, "unit": 1}]});
    // 1001 * 0.5 = 500.5 ; 1003 * 0.5 = 501.5
    for (amt, floor, ceil, half_up, half_even) in
        [(1001, 500, 501, 501, 500), (1003, 501, 502, 502, 502)]
    {
        let inp = json!({"amt": amt});
        assert_eq!(
            amount_of(mk("floor"), inp.clone()),
            AmountOut::Exact { krw: floor }
        );
        assert_eq!(
            amount_of(mk("ceil"), inp.clone()),
            AmountOut::Exact { krw: ceil }
        );
        assert_eq!(
            amount_of(mk("half_up"), inp.clone()),
            AmountOut::Exact { krw: half_up }
        );
        assert_eq!(
            amount_of(mk("half_even"), inp.clone()),
            AmountOut::Exact { krw: half_even }
        );
        assert_eq!(
            amount_of(mk("unspecified"), inp),
            AmountOut::Range {
                min_krw: floor,
                max_krw: ceil
            }
        );
    }
    // exact results collapse an unspecified range to a single value
    assert_eq!(
        amount_of(mk("unspecified"), json!({"amt": 1000})),
        AmountOut::Exact { krw: 500 }
    );
}

#[test]
fn rounding_to_unit() {
    let r = json!({"multiply_rate": ["amt", "0.333", {"rounding": "floor", "unit": 10}]});
    // 10000 * 0.333 = 3330 exactly; 10001 * 0.333 = 3330.333 -> 3330
    assert_eq!(
        amount_of(r.clone(), json!({"amt": 10000})),
        AmountOut::Exact { krw: 3330 }
    );
    assert_eq!(
        amount_of(r, json!({"amt": 10001})),
        AmountOut::Exact { krw: 3330 }
    );
}

#[test]
fn cap_min_max_add_with_ranges() {
    let spec = json!({"apply_cap": [{"multiply_rate": ["amt", "0.5", {"rounding": "unspecified", "unit": 1}]}, {"krw": 500}]});
    assert_eq!(
        amount_of(spec, json!({"amt": 1001})),
        AmountOut::Exact { krw: 500 }
    );
    let add = json!({"add": [{"krw": 100}, {"multiply_rate": ["amt", "0.5", {"rounding": "unspecified", "unit": 1}]}]});
    assert_eq!(
        amount_of(add, json!({"amt": 1001})),
        AmountOut::Range {
            min_krw: 600,
            max_krw: 601
        }
    );
}

#[test]
fn days_between_inclusivity_is_explicit() {
    let mk = |s: bool, e: bool| {
        Rule::from_json(&base(
            json!({"gte": [{"days_between": ["d1", "d2", {"inclusive_start": s, "inclusive_end": e}]}, 0]}),
            json!({"krw": 1}),
        ))
        .unwrap()
    };
    // Observe the computed gap through the trace.
    let gap = |s: bool, e: bool, d1: &str, d2: &str| -> String {
        let r = mk(s, e).evaluate(&json!({"d1": d1, "d2": d2})).unwrap();
        r.trace
            .iter()
            .find(|t| t.op == "days_between")
            .unwrap()
            .result
            .clone()
    };
    assert_eq!(gap(true, false, "2026-01-01", "2026-06-30"), "180"); // 180 days after start
    assert_eq!(gap(true, true, "2026-01-01", "2026-01-01"), "1");
    assert_eq!(gap(true, false, "2026-01-01", "2026-01-01"), "0");
    assert_eq!(gap(false, false, "2026-01-01", "2026-01-02"), "0");
}

#[test]
fn days_between_rejects_reversed_dates_for_every_inclusivity() {
    for (s, e) in [(false, false), (true, false), (false, true), (true, true)] {
        let rule = Rule::from_json(&base(
            json!({"gte": [{"days_between": ["d1", "d2", {"inclusive_start": s, "inclusive_end": e}]}, 0]}),
            json!({"krw": 1}),
        ))
        .unwrap();
        // Forward and same-day are fine; one day reversed is an error, not a negative number.
        assert!(rule
            .evaluate(&json!({"d1": "2026-01-01", "d2": "2026-01-01"}))
            .is_ok());
        let err = rule
            .evaluate(&json!({"d1": "2026-01-02", "d2": "2026-01-01"}))
            .unwrap_err();
        assert!(
            matches!(&err, EvalError::Type { message, .. } if message.contains("1 day(s) earlier")),
            "inclusive_start={s} inclusive_end={e}: {err}"
        );
        assert!(rule
            .evaluate(&json!({"d1": "2026-06-30", "d2": "2026-01-01"}))
            .is_err());
    }
}

#[test]
fn date_add_never_assumes_365_days_per_year() {
    let rule = Rule::from_json(&base(
        json!({"eq": [{"date_add": ["d1", {"value": 1, "unit": "calendar_year", "month_end": "clamp"}]}, "d2"]}),
        json!({"krw": 1}),
    ))
    .unwrap();
    // 2024-02-29 + 1 calendar year = 2025-02-28 (clamped), not +365 days (2025-02-28 is +365 here, so also check a leap span)
    let ok = rule
        .evaluate(&json!({"d1": "2024-02-29", "d2": "2025-02-28"}))
        .unwrap();
    assert_eq!(serde_json::to_value(ok.eligibility).unwrap(), "true");
    let leap_span = rule
        .evaluate(&json!({"d1": "2023-03-01", "d2": "2024-03-01"}))
        .unwrap();
    assert_eq!(
        serde_json::to_value(leap_span.eligibility).unwrap(),
        "true",
        "a calendar year across a leap day is 366 days"
    );
}

#[test]
fn loader_rejects_everything_outside_the_allow_list() {
    let bad = |e: J, a: J| Rule::from_json(&base(e, a)).unwrap_err().to_string();
    assert!(bad(json!({"exec": "rm -rf"}), json!({"krw": 1})).contains("allow-list"));
    assert!(bad(json!(true), json!({"multiply": ["amt", "0.5"]})).contains("multiply_rate"));
    assert!(bad(
        json!(true),
        json!({"multiply_rate": ["amt", "0.5", {"unit": 1}]})
    )
    .contains("rounding is required"));
    assert!(bad(
        json!(true),
        json!({"multiply_rate": ["amt", "0.5", {"rounding": "floor"}]})
    )
    .contains("unit is required"));
    assert!(bad(json!({"gte": ["n", 0.5]}), json!({"krw": 1})).contains("floating-point"));
    assert!(
        bad(json!({"gte": ["nope", 0]}), json!({"krw": 1})).contains("neither a declared input")
    );
    assert!(bad(json!({"gte": [["n"], 0]}), json!({"krw": 1})).contains("bare array"));
    assert!(bad(
        json!(true),
        json!({"date_add": ["d1", {"value": 1, "unit": "calendar_year"}]})
    )
    .contains("month_end"));
    assert!(bad(
        json!(true),
        json!({"days_between": ["d1", "d2", {"inclusive_start": true}]})
    )
    .contains("required"));
}

#[test]
fn loader_rejects_duplicate_json_keys_at_every_depth() {
    // Keep these as raw JSON: constructing a Value would already discard duplicates.
    let cases = [
        (
            r#""amount":{"krw":1}"#,
            r#""amount":{"krw":1},"amount":{"krw":100000000}"#,
            "amount",
        ),
        (
            r#""amount":{"krw":1}"#,
            r#""amount":{"krw":1},"\u0061mount":{"krw":100000000}"#,
            "amount",
        ),
        (
            r#""rule_version":"1""#,
            r#""rule_version":"1","rule_version":"1""#,
            "rule_version",
        ),
        (
            r#""amt":"money_krw""#,
            r#""amt":"bool","amt":"money_krw""#,
            "amt",
        ),
        (
            r#""eligibility":true"#,
            r#""eligibility":{"all":[false],"all":[true]}"#,
            "all",
        ),
        (
            r#""amount":{"krw":1}"#,
            r#""amount":{"krw":1,"krw":100000000}"#,
            "krw",
        ),
        (
            r#""amount":{"krw":1}"#,
            r#""amount":{"add":[{"krw":1},{"krw":1,"krw":100000000}]}"#,
            "krw",
        ),
        (
            r#""amount":{"krw":1}"#,
            r#""amount":{"multiply_rate":[{"krw":1},"0.5",{"rounding":"floor","unit":1,"rounding":"ceil"}]}"#,
            "rounding",
        ),
        (
            r#""amount":{"krw":1}"#,
            r#""amount":{"if":true,"then":{"krw":1},"else":{"krw":1},"then":{"krw":100000000}}"#,
            "then",
        ),
    ];
    for version in ["rule-0.1", "rule-0.2"] {
        let mut value = base(json!(true), json!({"krw": 1}));
        value["schema_version"] = json!(version);
        let source = value.to_string();
        for (original, replacement, key) in cases {
            let duplicate = source.replacen(original, replacement, 1);
            assert_ne!(duplicate, source, "test must insert duplicate `{key}`");
            let err = Rule::from_json_str(&duplicate).unwrap_err();
            assert_eq!(err.path, "$", "{version}: {err}");
            assert!(
                err.message.contains(&format!("duplicate JSON key `{key}`")),
                "{version}: {err}"
            );
            assert!(err.message.contains("line ") && err.message.contains("column "));
            let byte_error =
                onjeon_rules_engine::parse_rule_json(duplicate.as_bytes()).unwrap_err();
            assert_eq!(err.message, format!("invalid JSON: {byte_error}"));
        }
    }
}

#[test]
fn loader_unique_json_preserves_source_hash_and_evaluation() {
    // Repeated key names in distinct objects are valid, including inside arrays.
    for version in ["rule-0.1", "rule-0.2"] {
        let mut value = base(
            json!({"all": [true, {"gte": ["n", i64::MIN]}]}),
            json!({"add": [{"krw": 1}, {"krw": i64::MAX - 1}]}),
        );
        value["schema_version"] = json!(version);
        value["release_id"] = J::Null;
        value["evidence_refs"] = json!(["한글 근거"]);
        let source = serde_json::to_string_pretty(&value).unwrap();
        assert_eq!(
            onjeon_rules_engine::parse_rule_json(source.as_bytes()).unwrap(),
            value
        );
        let expected = Rule::from_json(&value).unwrap();
        let loaded = Rule::from_json_str(&source).unwrap();
        assert_eq!(loaded.source_json(), &value);
        assert_eq!(loaded.content_hash(), expected.content_hash());
        let inputs = json!({"n": 0});
        let result = loaded.evaluate(&inputs).unwrap();
        assert_eq!(
            serde_json::to_value(&result).unwrap(),
            serde_json::to_value(expected.evaluate(&inputs).unwrap()).unwrap()
        );
        assert_eq!(
            result.payout,
            Payout::Payable {
                amount: AmountOut::Exact { krw: i64::MAX }
            }
        );
    }
}

#[test]
fn loader_strict_json_still_rejects_floats_malformed_and_trailing_data() {
    let source = base(json!(true), json!({"krw": 1})).to_string();
    for literal in ["1.5", "1e2", "18446744073709551615"] {
        let invalid = source.replace(r#""krw":1"#, &format!(r#""krw":{literal}"#));
        let err = Rule::from_json_str(&invalid).unwrap_err();
        assert_eq!(err.path, "amount.krw");
    }
    for invalid in [
        format!("{source} {{}}"),
        source[..source.len() - 1].to_string(),
        source.replace(r#""krw":1"#, r#""krw":1,"#),
        "[1,2,3]".to_string(),
    ] {
        assert!(Rule::from_json_str(&invalid).is_err(), "{invalid}");
    }
}

#[test]
fn artifact_json_rejects_duplicates_before_metadata_is_removed() {
    let source = base(json!(true), json!({"krw": 1})).to_string();
    for (metadata, key) in [
        (
            r#""inputs_from_outside_dsl":[],"inputs_from_outside_dsl":[]"#,
            "inputs_from_outside_dsl",
        ),
        (
            r#""inputs_from_outside_dsl":[{"name":"a","\u006eame":"b"}]"#,
            "name",
        ),
        (
            r#""inputs_from_outside_dsl":[{"duration":{"value":1,"value":90}}]"#,
            "value",
        ),
    ] {
        let artifact = format!("{{{metadata},{}", &source[1..]);
        let err = onjeon_rules_engine::parse_rule_json(artifact.as_bytes()).unwrap_err();
        assert!(
            err.to_string()
                .contains(&format!("duplicate JSON key `{key}`")),
            "{err}"
        );
        assert!(err.line() > 0 && err.column() > 0, "{err}");
    }
    let artifact = format!("{{\"inputs_from_outside_dsl\":[],{}", &source[1..]);
    let mut value = onjeon_rules_engine::parse_rule_json(artifact.as_bytes()).unwrap();
    assert_eq!(
        value
            .as_object_mut()
            .unwrap()
            .remove("inputs_from_outside_dsl"),
        Some(json!([]))
    );
    let loaded = Rule::from_json(&value).unwrap();
    let expected = Rule::from_json_str(&source).unwrap();
    assert_eq!(loaded.source_json(), expected.source_json());
    assert_eq!(loaded.content_hash(), expected.content_hash());
    assert_eq!(
        serde_json::to_value(loaded.evaluate(&json!({})).unwrap()).unwrap(),
        serde_json::to_value(expected.evaluate(&json!({})).unwrap()).unwrap()
    );
}

#[test]
fn artifact_json_rejects_invalid_bytes_syntax_and_trailing_data() {
    for bytes in [
        &b"{\"name\":\"\xff\"}"[..],
        &b"{\"name\":"[..],
        &b"{} {}"[..],
        &b"{\"name\":1,}"[..],
    ] {
        assert!(
            onjeon_rules_engine::parse_rule_json(bytes).is_err(),
            "{bytes:?}"
        );
    }
}

#[test]
fn loader_enforces_rule_level_invariants() {
    let mut j = base(json!(true), json!({"krw": 1}));
    j["unknown_policy"] = json!("default_to_zero");
    assert!(
        Rule::from_json(&j).is_err(),
        "unknown policy must forbid defaulting to zero"
    );

    let mut j = base(json!(true), json!({"krw": 1}));
    j["publication_state"] = json!("released");
    j["evidence_refs"] = json!([]);
    assert!(
        Rule::from_json(&j)
            .unwrap_err()
            .to_string()
            .contains("evidence"),
        "published rules need evidence (principle 5)"
    );

    // A blank evidence ref satisfies "non-empty list" but cites nothing.
    for state in ["released", "candidate", "fixture_only"] {
        for refs in [json!([""]), json!(["  "]), json!(["clause-1", "\t\n"])] {
            let mut j = base(json!(true), json!({"krw": 1}));
            j["publication_state"] = json!(state);
            if state != "fixture_only" {
                j["release_id"] = json!("rel:20261206-1");
            }
            j["evidence_refs"] = refs.clone();
            let e = Rule::from_json(&j).unwrap_err().to_string();
            assert!(
                e.contains("evidence_refs") && e.contains("blank"),
                "{state} {refs}: blank evidence ref must be rejected, got {e}"
            );
        }
    }
    let mut j = base(json!(true), json!({"krw": 1}));
    j["publication_state"] = json!("released");
    j["release_id"] = json!("rel:20261206-1");
    j["evidence_refs"] = json!(["clause-1"]);
    assert!(Rule::from_json(&j).is_ok(), "non-blank ref still accepted");

    let mut j = base(json!(true), json!({"krw": 1}));
    j["extra_key"] = json!(1);
    assert!(Rule::from_json(&j).is_err());

    let mut j = base(json!(true), json!({"krw": 1}));
    j["schema_version"] = json!("rule-9.9");
    assert!(Rule::from_json(&j).is_err());
}

#[test]
fn evaluation_rejects_undeclared_or_mistyped_inputs() {
    let rule = Rule::from_json(&base(json!({"gte": ["n", 0]}), json!({"krw": 1}))).unwrap();
    assert!(
        rule.evaluate(&json!({"typo": 1})).is_err(),
        "undeclared inputs are typos, not ignorable"
    );
    assert!(rule.evaluate(&json!({"n": "five"})).is_err());
    assert!(
        rule.evaluate(&json!({"n": 1.5})).is_err(),
        "no floats in inputs"
    );
    assert!(rule.evaluate(&json!([1])).is_err());
    assert!(
        rule.evaluate(&json!({"amt": -5})).is_err(),
        "negative money is rejected"
    );
}

#[test]
fn date_add_params_are_a_closed_key_set() {
    for version in ["rule-0.1", "rule-0.2"] {
        for unit in ["day", "calendar_month", "calendar_year"] {
            let allowed = if unit == "day" {
                "only value and unit"
            } else {
                "only value, unit and month_end"
            };
            // Include the exact audit example and non-scalar values: unknown keys
            // must be rejected regardless of the value they contain.
            for (key, value) in [
                ("x", json!(1)),
                ("extra", json!(true)),
                ("typo", J::Null),
                ("options", json!({})),
            ] {
                let mut params = json!({"value": 1, "unit": unit});
                if unit != "day" {
                    params["month_end"] = json!("clamp");
                }
                params[key] = value;
                let mut doc = base(
                    json!({"eq": [{"date_add": ["d1", params]}, "d2"]}),
                    json!({"krw": 1}),
                );
                doc["schema_version"] = json!(version);
                let err = Rule::from_json(&doc).unwrap_err();
                assert_eq!(err.path, "eligibility.eq[0].date_add");
                assert!(
                    err.message.contains(allowed),
                    "{version}/{unit}/{key}: {err}"
                );
            }
        }
    }
}

#[test]
fn date_add_required_keys_cannot_be_replaced_by_unknown_keys() {
    for version in ["rule-0.1", "rule-0.2"] {
        for unit in ["day", "calendar_month", "calendar_year"] {
            let mut params = json!({"value": 1, "unit": unit});
            if unit != "day" {
                params["month_end"] = json!("clamp");
            }
            // Keep the expected key count while replacing a mandatory key.
            for key in params.as_object().unwrap().keys() {
                let mut replaced = params.clone();
                let value = replaced.as_object_mut().unwrap().remove(key).unwrap();
                replaced["x"] = value;
                let mut doc = base(
                    json!({"eq": [{"date_add": ["d1", replaced]}, "d2"]}),
                    json!({"krw": 1}),
                );
                doc["schema_version"] = json!(version);
                let err = Rule::from_json(&doc).unwrap_err();
                assert_eq!(err.path, "eligibility.eq[0].date_add");
                assert!(err.message.contains(key), "{version}/{unit}/{key}: {err}");
            }
        }
    }
}

#[test]
fn date_add_rejects_day_month_end_and_unknown_keys_in_unselected_branches() {
    for version in ["rule-0.1", "rule-0.2"] {
        for (key, value, message) in [
            ("x", json!(1), "only value and unit"),
            ("month_end", json!("clamp"), "month_end"),
            ("month_end", J::Null, "month_end"),
        ] {
            let mut params = json!({"value": 1, "unit": "day"});
            params[key] = value;
            let mut doc = base(
                json!(true),
                json!({"if": false,
                    "then": {"if": {"eq": [{"date_add": ["d1", params]}, "d2"]},
                        "then": {"krw": 1}, "else": {"krw": 0}},
                    "else": {"krw": 0}}),
            );
            doc["schema_version"] = json!(version);
            let err = Rule::from_json(&doc).unwrap_err();
            assert_eq!(err.path, "amount.then.if.eq[0].date_add");
            assert!(err.message.contains(message), "{version}/{key}: {err}");
        }
    }
}

#[test]
fn date_add_exact_key_sets_preserve_calendar_results() {
    for version in ["rule-0.1", "rule-0.2"] {
        for (params, start, end) in [
            (
                json!({"value": 1, "unit": "day"}),
                "2024-02-28",
                "2024-02-29",
            ),
            (
                json!({"value": 1, "unit": "calendar_month", "month_end": "clamp"}),
                "2024-01-31",
                "2024-02-29",
            ),
            (
                json!({"value": 1, "unit": "calendar_year", "month_end": "clamp"}),
                "2024-02-29",
                "2025-02-28",
            ),
        ] {
            let mut doc = base(
                json!({"eq": [{"date_add": ["d1", params]}, "d2"]}),
                json!({"krw": 1}),
            );
            doc["schema_version"] = json!(version);
            let rule = Rule::from_json(&doc).unwrap();
            let result = rule.evaluate(&json!({"d1": start, "d2": end})).unwrap();
            assert_eq!(
                result.payout,
                Payout::Payable {
                    amount: AmountOut::Exact { krw: 1 }
                }
            );
        }
    }
}
