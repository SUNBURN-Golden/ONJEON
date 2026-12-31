//! Same scenario, stable column order. A second synthetic coverage has no verified terms.
use crate::*;
use onjeon_api_types::ComparisonRequest;
const MISSING: &str = "cov:ted:01H8XGJWBWBAQ4Z4RN3XPQ3BDY/art2";
const SECOND: &str = "sc:01ARZ3NDEKTSV4RRFFQ69G5FAV";
const PRIMARY: &str = "sc:01BX5ZZKBKACTAV9WEVGEMMVRY";
impl Api {
    pub(crate) fn comparisons(&mut self, body: Value) -> Reply {
        let Ok(request) = serde_json::from_value::<ComparisonRequest>(body.clone()) else {
            return error(400);
        };
        let cov = self.frozen.evidence.coverage.clone();
        let direct = request.cov_ids == Some(vec![cov.clone(), MISSING.into()])
            && request.concept_id.is_none();
        let concept =
            request.cov_ids.is_none() && request.concept_id.as_deref() == Some("fixed-accident");
        if !(direct || concept) || request.comparison_basis_id.is_some() {
            return error(400);
        }
        let Some(scenario) = request.scenario else {
            return error(400);
        };
        // Only the generated projection contributes to the calculation or cache key.
        let input = json!(scenario);
        let digest = Sha256::digest(input.to_string().as_bytes());
        let key = format!("compare-{digest:x}");
        let (status, result) = self.scenarios(json!({"cov_id":cov,"facts":scenario.facts,
            "assumptions":scenario.assumptions.unwrap_or_default(),"idempotency_key":key}));
        if status != 200 {
            return (status, result);
        }
        let display = &result["display_status"];
        let known = result["evaluation"].is_object();
        let mut payable = json!({"sc_id":PRIMARY,"value":"조건 확인 필요","display_status":display,
            "evidence_kind":"terms","applicability":"unverified"});
        let mut condition = payable.clone();
        if known {
            let reference = &self.frozen.evidence.clause.id;
            condition = json!({"sc_id":PRIMARY,"value":"사고가 발생하고 제외 사유가 없는 경우","refs":[reference],
                "display_status":"confirmed","evidence_kind":"terms","applicability":"applies"});
            payable["amounts"] = result["explain"]["amounts"].clone();
            payable["refs"] = json!([reference]);
            payable["value"] = result["explain"]["text"].clone();
            payable["applicability"] = json!(match display.as_str() {
                Some("confirmed") => "applies",
                Some("not_applicable") => "not_applies",
                _ => "unverified",
            });
        }
        let pending = json!({"sc_id":SECOND,"value":"약관 확인 필요","display_status":"data_missing",
            "evidence_kind":"summary","applicability":"unverified"});
        let view = json!({"release_id":result["release_id"],"result_state":result["result_state"],
            "columns":[{"sc_id":PRIMARY,"cov_id":cov,"capability_state":if known{"enabled"}else{"blocked"},"display_status":display},
                {"sc_id":SECOND,"cov_id":MISSING,"capability_state":"blocked","display_status":"data_missing"}],
            "axes":[{"concept_axis":"eligibility","per_column":[condition,pending]},
                {"concept_axis":"scenario","per_column":[payable,pending]}],
            "scope_relations":[],"not_comparable_reasons":[{"column":SECOND,"reason":"terms_missing"}]});
        if serde_json::from_value::<CompareView>(view.clone())
            .is_ok_and(|v| check_compare_view(&v).is_empty())
        {
            (200, view)
        } else {
            error(500)
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn query() -> Value {
        json!({"concept_id":"fixed-accident","scenario":{"facts":{"accident":true,"excluded":false}}})
    }
    fn api() -> Api {
        Api::test(
            serde_json::from_str(include_str!(
                "../../../../../docs/gates/s1/mock/release.json"
            ))
            .unwrap(),
        )
        .unwrap()
    }
    #[test]
    fn comparison_no_composite_score() {
        let (status, view) = api().comparisons(query());
        assert_eq!(status, 200);
        for name in ["rank", "recommended", "score", "best"] {
            assert!(!view.to_string().contains(name));
        }
        assert_eq!(view["columns"][1]["display_status"], "data_missing");
        let row = &view["axes"][1]["per_column"];
        assert_eq!(row[1]["applicability"], "unverified");
        assert!(row[0]["amounts"][0]["source"]
            .as_str()
            .unwrap()
            .starts_with("scenario:"));
        assert_eq!(row[0]["amounts"][0]["krw"], 5000000);
    }
    #[test]
    fn comparison_exclusion_changes_result() {
        let mut q = query();
        q["scenario"]["facts"]["excluded"] = json!(true);
        let (status, view) = api().comparisons(q);
        assert_eq!(status, 200);
        assert_eq!(view["columns"][0]["display_status"], "not_applicable");
        assert!(!view.to_string().contains("5000000"));
        assert!(view["axes"][0]["per_column"][0]["value"]
            .as_str()
            .unwrap()
            .contains("제외"));
    }
}
