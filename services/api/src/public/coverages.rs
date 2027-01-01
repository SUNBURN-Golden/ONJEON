use crate::*;
const CONDITIONS: [(&str, &str); 5] = [
    ("waiting", "면책 기간 · 추가 확인 필요"),
    (
        "exclusion",
        "제외 조건 · 제외 사유가 있으면 지급 대상에서 제외",
    ),
    ("reduction", "감액 · 추가 확인 필요"),
    ("limit", "한도 · 정액 지급"),
    (
        "missing_inputs",
        "확인할 조건 · 사고 발생 여부와 제외 사유는 사용자가 확인",
    ),
];
pub fn complete(lines: &[Value]) -> bool {
    CONDITIONS.iter().all(|(kind, label)| {
        lines.iter().any(|l| {
            l["kind"] == *kind
                && l["line"] == *label
                && l["refs"].as_array().is_some_and(|r| !r.is_empty())
        })
    })
}
impl Api {
    pub(crate) fn coverage(&self, id: &str) -> Reply {
        let f = &self.frozen;
        if id != f.evidence.coverage {
            return error(404);
        }
        let ready = self.verified() && !self.held && f.capabilities.get("explain") == Some(&true);
        let status = if ready { "confirmed" } else { "data_missing" };
        let mut layers = vec![];
        if ready {
            let reference = &f.evidence.clause.id;
            let lines:Vec<_>=CONDITIONS.iter().map(|(kind,label)|json!({"kind":kind,"line":label,"display_status":status,"refs":[reference]})).collect();
            if !complete(&lines) {
                return error(500);
            }
            layers.push(json!({"layer":"what_is_covered","lines":[{"line":"사고 발생 시 정액 지급","display_status":status,
                "refs":[reference],"amounts":[super::amount(f.template.amount_krw,reference)]}]}));
            layers.push(json!({"layer":"when_not_paid","lines":lines}));
        } else {
            layers.push(json!({"layer":"what_is_covered","lines":[]}));
        }
        let doc = json!({"release_id":f.manifest.release_id,"cov_id":id,"title":"모의 사고 정액 담보",
           "data_as_of":f.evidence.observation.observed_at.get(..10).unwrap_or_default(),
           "display_status":status,"capabilities":[{"capability":"explain","state":if ready{"enabled"}else{"blocked"}}],
           "layers":layers,"result_state":self.result_state()});
        match serde_json::from_value::<CoverageDetail>(doc.clone()) {
            Ok(value) if check_coverage_detail(&value).is_empty() => (200, doc),
            _ => error(500),
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn coverage_decisive_conditions_not_hidden() {
        let rows: Vec<_> = CONDITIONS
            .iter()
            .map(|(kind, label)| json!({"kind":kind,"line":label,"refs":["ref"]}))
            .collect();
        assert!(complete(&rows));
        for i in 0..rows.len() {
            let mut mutation = rows.clone();
            mutation.remove(i);
            assert!(!complete(&mutation));
        }
    }
}
