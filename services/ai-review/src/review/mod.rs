//! Model families are execution policy, never fields in provider responses.
use super::{valid_label, CallRecord, Error, Pending, ReviewDecision, Worker, VERSION};
use onjeon_ai_gateway::AttemptStatus;
use onjeon_contracts::{
    checks, Assertion, AssertionOrigin, ClauseOccurrence, HoldReason, ReviewStatus,
};
use serde::{Deserialize, Serialize};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Environment {
    Test,
    Production,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewPolicy {
    pub author: String,
    pub approver: String,
    pub red_team: String,
}

/// C-19 records and digests only. No prompts, source quotes, model IDs or outputs.
#[derive(Debug, Clone, Serialize)]
pub struct AuditLog {
    pub calls: [CallRecord; 3],
    pub degraded: bool,
    pub source_sha256: String,
    pub clause_sha256: String,
    pub assertion_sha256: String,
    pub proposal_sha256: String,
    pub approval_sha256: String,
    pub code_checks_passed: bool,
    pub counterexamples: u32,
    pub cross_doc_conflict: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct Reviewed {
    pub assertion: Assertion,
    pub clause: ClauseOccurrence,
    pub decision: ReviewDecision,
    pub audit: AuditLog,
}

fn hash<T: Serialize>(v: &T) -> String {
    format!(
        "{:x}",
        Sha256::digest(serde_json::to_vec(&json!(v)).expect("serializable audit record"))
    )
}

impl AuditLog {
    fn families(&self) -> Vec<String> {
        self.calls
            .iter()
            .map(|r| r.model.provider_family_label.clone())
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect()
    }

    fn reason(&self) -> Option<HoldReason> {
        if self.counterexamples != 0 {
            Some(HoldReason::Counterexample)
        } else if self.cross_doc_conflict {
            Some(HoldReason::ConflictingSources)
        } else if self.proposal_sha256 != self.approval_sha256 {
            Some(HoldReason::AgentDisagreement)
        } else if !self.code_checks_passed {
            Some(HoldReason::CodeCheckFailed)
        } else {
            None
        }
    }

    fn decision(&self, assertion: &Assertion) -> ReviewDecision {
        let labels = self.families();
        ReviewDecision {
            id: format!("rd:{}", &assertion.id[2..]),
            environment: "test".into(),
            outcome: if self.reason().is_some() {
                "hold"
            } else {
                "accepted"
            }
            .into(),
            families_count: labels.len() as u32,
            provider_family_labels: labels,
            code_checks_passed: self.code_checks_passed,
            redteam_counterexamples: self.counterexamples,
            cross_doc_conflict_free: !self.cross_doc_conflict,
            prompt_version: VERSION.into(),
            audit_log_sha256: hash(self),
            decided_at: assertion.time.recorded_at.clone(),
        }
    }
}

impl Reviewed {
    /// Recheck the linked records before handing an in-memory decision to the
    /// test release builder. This integrity check is not a production credential.
    pub fn verify(&self) -> bool {
        let a = &self.assertion;
        let audit = &self.audit;
        let calls = &audit.calls;
        let labels = audit.families();
        let author = &calls[0].model.provider_family_label;
        let expected_status = if audit.reason().is_some() {
            ReviewStatus::Hold
        } else {
            ReviewStatus::Accepted
        };
        onjeon_contracts::evidence_ref::assertion_ref_from_id(&a.id).is_ok()
            && a.origin == AssertionOrigin::Pipeline
            && a.review_status == expected_status
            && a.hold_reason == audit.reason()
            && a.review_decision_id.as_ref() == Some(&self.decision.id)
            && checks::check_assertion(a).is_empty()
            && hash(a) == audit.assertion_sha256
            && hash(&self.clause) == audit.clause_sha256
            && labels.len() >= 2
            && audit.degraded == (labels.len() < 3)
            && author != &calls[1].model.provider_family_label
            && author != &calls[2].model.provider_family_label
            && calls
                .iter()
                .zip(["extract", "approve", "red-team"])
                .all(|(call, role)| {
                    call.status == AttemptStatus::Ok
                        && call.model.prompt_version == role
                        && valid_label(&call.model.provider_family_label)
                        && call.run_id == a.created_by_run
                        && call.schema_version == VERSION
                })
            && self.decision == audit.decision(a)
    }
}

impl Worker {
    /// Absence of an independent family leaves the pending record unchanged.
    /// D-02 has no registered production providers or policy. Refuse before any call.
    pub fn review(
        &mut self,
        pending: &Pending,
        policy: &ReviewPolicy,
        environment: Environment,
    ) -> Result<Option<Reviewed>, Error> {
        if environment != Environment::Test {
            return Err(Error::ProductionDisabled);
        }
        if policy.author != pending.author.model.provider_family_label {
            return Err(Error::InvalidIdentity);
        }
        let available = self.gateway.families();
        if policy.author == policy.approver
            || policy.author == policy.red_team
            || [&policy.author, &policy.approver, &policy.red_team]
                .iter()
                .any(|f| !available.contains(&f.as_str()))
        {
            return Ok(None);
        }

        // Independent re-extraction. The approver never receives the author's answer.
        let source = &pending.source;
        source.check()?;
        let (approval, approver_call) = self.propose(source, &policy.approver, "approve")?;
        let rechecked = source.bind(&approval);
        let red_schema = json!({
            "type":"object","additionalProperties":false,
            "required":["counterexamples","cross_doc_conflict"],
            "properties":{"counterexamples":{"type":"integer","minimum":0,"maximum":4294967295_u32},
                          "cross_doc_conflict":{"type":"boolean"}}
        });
        let (red, red_call) = self.call(
            source,
            &policy.red_team,
            "red-team",
            &red_schema,
            json!({"author":pending.proposal,"approver":approval}),
        )?;
        let mut audit = AuditLog {
            calls: [pending.author.clone(), approver_call, red_call],
            degraded: policy.red_team == policy.approver,
            source_sha256: hash(source),
            assertion_sha256: String::new(),
            clause_sha256: hash(&source.clause),
            proposal_sha256: hash(&pending.proposal),
            approval_sha256: hash(&approval),
            code_checks_passed: rechecked.is_ok(),
            counterexamples: serde_json::from_value(red["counterexamples"].clone())
                .map_err(|_| Error::Unresolved)?,
            cross_doc_conflict: red["cross_doc_conflict"]
                .as_bool()
                .ok_or(Error::Unresolved)?,
        };
        let mut assertion = pending.assertion.clone();
        assertion.hold_reason = audit.reason();
        assertion.review_status = if assertion.hold_reason.is_some() {
            ReviewStatus::Hold
        } else {
            ReviewStatus::Accepted
        };
        assertion.review_decision_id = Some(format!("rd:{}", &assertion.id[2..]));
        audit.assertion_sha256 = hash(&assertion);
        let reviewed = Reviewed {
            decision: audit.decision(&assertion),
            assertion,
            clause: source.clause.clone(),
            audit,
        };
        if !reviewed.verify() {
            return Err(Error::InvalidAudit);
        }
        Ok(Some(reviewed))
    }
}
