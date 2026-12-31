//! Draft and owner-entered record only. This module has no outbound transport.
use super::{Gap, State};
use sha2::{Digest, Sha256};
#[derive(Debug)]
pub struct Approval {
    draft_hash: String,
}
pub struct ManualRecord {
    pub approved_hash: String,
    pub recorded_at: String,
}
impl Gap {
    pub fn draft(&self) -> String {
        let lines: Vec<_> = self
            .questions
            .iter()
            .filter(|(_, f)| **f != super::Finding::Verified)
            .map(|(id, _)| {
                format!("• {id} 항목을 확인할 수 있는 공시 문서와 해당 쪽을 알려 주세요.")
            })
            .collect();
        format!("AI 작성 보조 · 발송 전 검토용 초안\n{}", lines.join("\n"))
    }
    pub fn record_manual_delivery(
        &mut self,
        approval: Approval,
        text: &str,
        timestamp: &str,
    ) -> Option<ManualRecord> {
        if self.state() != State::Open
            || text != self.draft()
            || approval.draft_hash != digest(text)
            || !onjeon_contracts::evidence_ref::is_rfc3339(timestamp)
        {
            return None;
        }
        self.sent = true;
        Some(ManualRecord {
            approved_hash: approval.draft_hash,
            recorded_at: timestamp.into(),
        })
    }
}
fn digest(text: &str) -> String {
    format!("{:x}", Sha256::digest(text.as_bytes()))
}
/// Caller supplies the exact preview confirmed by the human. No approval is
/// inferred from draft creation or from the existence of a response.
pub fn confirmed_preview(text: &str, confirmed: bool) -> Option<Approval> {
    (confirmed && !text.trim().is_empty()).then(|| Approval {
        draft_hash: digest(text),
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn inquiry_requires_manual_confirmation_for_exact_copy() {
        let mut gap = Gap::new(&["price"]).unwrap();
        let preview = gap.draft();
        assert!(preview.contains("AI 작성 보조"));
        assert!(confirmed_preview(&preview, false).is_none());
        let at = "2026-12-31T00:00:00Z";
        let approved = || confirmed_preview(&preview, true).unwrap();
        assert!(gap
            .record_manual_delivery(approved(), "changed", at)
            .is_none());
        assert_eq!(gap.state(), State::Open);
        assert!(gap
            .record_manual_delivery(approved(), &preview, at)
            .is_some());
        assert_eq!(gap.state(), State::AwaitingReply);
        assert!(gap
            .record_manual_delivery(approved(), &preview, at)
            .is_none());
    }
}
