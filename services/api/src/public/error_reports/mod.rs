//! A report is a review request, never an automatic decision. Only the public
//! evidence ID crosses into the review queue. No user-provided text is echoed.
use crate::{error, Api, Reply};
use onjeon_api_types::{ErrorReportReceipt, ErrorReportRequest};
use serde_json::{json, Value};
use std::collections::{BTreeMap, VecDeque};

#[derive(Default)]
pub(crate) struct Inbox {
    quarantine: BTreeMap<String, ErrorReportRequest>,
    pending: VecDeque<String>,
}
impl Api {
    pub(crate) fn report(&mut self, body: Value) -> Reply {
        let Ok(request) = serde_json::from_value::<ErrorReportRequest>(body.clone()) else {
            return error(400);
        };
        if json!(request) != body
            || request.category.is_empty()
            || request.category.len() > 48
            || !request
                .category
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b == b'_')
            || request
                .free_text
                .as_ref()
                .is_some_and(|s| s.chars().count() > 1024 || s.contains('\0'))
        {
            return error(400);
        }
        if !self.verified() || request.evidence_ref != self.frozen.evidence.clause.id {
            return error(404);
        }
        // Bound the local per-instance queue even when the reviewer is offline.
        if self.reports.quarantine.len() >= 32 {
            return error(429);
        }
        let id = format!("report-{}", self.reports.quarantine.len() + 1);
        self.reports.pending.push_back(request.evidence_ref.clone());
        self.reports.quarantine.insert(id.clone(), request);
        (
            200,
            json!(ErrorReportReceipt {
                report_id: id,
                release_id: self.frozen.manifest.release_id.clone()
            }),
        )
    }
    pub fn next_report_evidence(&mut self) -> Option<String> {
        self.reports.pending.pop_front()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use onjeon_contracts::frozen::Frozen;
    #[test]
    fn error_reports_queue_contains_only_public_reference_and_is_bounded() {
        let f: Frozen = serde_json::from_str(include_str!(
            "../../../../../docs/gates/s1/mock/release.json"
        ))
        .unwrap();
        let reference = f.evidence.clause.id.clone();
        let mut api = Api::test(f).unwrap();
        let send = |api: &mut Api, key: &str| {
            api.handle(
                "POST",
                "/v1/error-reports",
                json!({"evidence_ref":key,"category":"amount","free_text":"private-canary"}),
            )
        };
        assert_eq!(send(&mut api, "person:untrusted").0, 404);
        assert!(api.next_report_evidence().is_none());
        let (status, receipt) = send(&mut api, &reference);
        assert_eq!(status, 200);
        assert!(!receipt.to_string().contains("private-canary"));
        assert_eq!(
            api.reports.quarantine[receipt["report_id"].as_str().unwrap()]
                .free_text
                .as_deref(),
            Some("private-canary")
        );
        assert_eq!(
            api.next_report_evidence().as_deref(),
            Some(reference.as_str())
        );
        assert!(api.next_report_evidence().is_none());
        for _ in 1..32 {
            assert_eq!(send(&mut api, &reference).0, 200)
        }
        assert_eq!(send(&mut api, &reference).0, 429);
        assert!(!api.held);
    }
}
