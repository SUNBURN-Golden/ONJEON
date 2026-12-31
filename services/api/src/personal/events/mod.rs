//! DEC-D-06. The user reports only site, report date and the diagnosis they
//! heard. The service cannot infer a disease code, accept files or file a claim.
use onjeon_twin_runtime::contract_twin::date_valid;
use serde_json::{json, Value};

pub fn unresolved(facts: &Value) -> Option<Vec<Value>> {
    let fields = facts.as_object()?;
    if fields.keys().any(|k| {
        !matches!(
            k.as_str(),
            "diagnosis_site" | "reported_on" | "heard_diagnosis"
        )
    }) {
        return None;
    }
    let mut out = vec![];
    for (key, label) in [
        ("diagnosis_site", "진단 부위"),
        ("reported_on", "결과 보고일"),
        ("heard_diagnosis", "들은 진단명"),
    ] {
        match fields.get(key) {
            Some(Value::String(text))
                if !text.trim().is_empty()
                    && text.chars().count() <= 80
                    && !text.chars().any(char::is_control)
                    && (key != "reported_on" || date_valid(text)) => {}
            None | Some(Value::Null) => out.push(json!({"what":label,"confirm_party":"user"})),
            _ => return None,
        }
    }
    out.push(json!({"what":"질병 코드 미확인 · 의료기관에서 확인한 뒤 가입 당시 약관의 지급 조건과 대조하세요.","confirm_party":"user"}));
    for label in ["면책 기간", "제외 사유", "감액", "한도"] {
        out.push(json!({"what":label,"confirm_party":"insurer"}));
    }
    Some(out)
}
