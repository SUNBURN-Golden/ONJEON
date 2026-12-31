//! Private correspondence and public gap state are separate projections.
pub mod inquiry;
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Finding {
    Pending,
    Unanswered,
    Conflicting,
    Verified,
}

#[derive(Debug, PartialEq, Eq)]
pub enum State {
    Open,
    AwaitingReply,
    Reviewing,
    Resolved,
}

pub struct Gap {
    questions: BTreeMap<String, Finding>,
    sent: bool,
    reviewed: bool,
}

impl Gap {
    pub fn new(ids: &[&str]) -> Option<Self> {
        let questions: BTreeMap<_, _> = ids
            .iter()
            .map(|id| (id.to_string(), Finding::Pending))
            .collect();
        if ids.is_empty() || ids.len() != questions.len() || ids.iter().any(|i| i.trim().is_empty())
        {
            return None;
        }
        Some(Self {
            questions,
            sent: false,
            reviewed: false,
        })
    }
    pub fn state(&self) -> State {
        if self.reviewed && self.questions.values().all(|f| *f == Finding::Verified) {
            State::Resolved
        } else if self.reviewed {
            State::Reviewing
        } else if self.sent {
            State::AwaitingReply
        } else {
            State::Open
        }
    }
    /// Apply one separately assessed answer per question, atomically. Receiving
    /// a message by itself never closes a question.
    pub fn assess(&mut self, rows: &[(&str, Finding, Option<&str>)]) -> bool {
        let mut next = BTreeMap::new();
        for (id, finding, evidence) in rows {
            if !self.questions.contains_key(*id)
                || (matches!(finding, Finding::Verified)
                    && !evidence.is_some_and(|value| {
                        matches!(
                            onjeon_contracts::evidence_ref::validate(value),
                            Ok(onjeon_contracts::evidence_ref::ParsedRef::Clause(_))
                        )
                    }))
                || next.insert(id.to_string(), *finding).is_some()
            {
                return false;
            }
        }
        if next.len() != self.questions.len() {
            return false;
        }
        self.questions = next;
        self.reviewed = true;
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn gaps_unanswered_or_conflicting_claims_remain_open() {
        let mut gap = Gap::new(&["price", "exclusion"]).unwrap();
        assert_eq!(gap.state(), State::Open);
        assert!(!gap.assess(&[("price", Finding::Verified, None)]));
        assert_eq!(gap.state(), State::Open);
        assert!(gap.assess(&[
            ("price", Finding::Unanswered, None),
            ("exclusion", Finding::Conflicting, None)
        ]));
        assert_eq!(gap.state(), State::Reviewing);
        let source = Some("clause:seg:ddc33e4e3517:p12-14:terms:seg-1.0/art7#p12:docproc-text@1.0");
        assert!(!gap.assess(&[
            ("price", Finding::Verified, source),
            ("price", Finding::Verified, source)
        ]));
        assert!(gap.assess(&[
            ("price", Finding::Verified, source),
            ("exclusion", Finding::Verified, source)
        ]));
        assert_eq!(gap.state(), State::Resolved);
    }
}
