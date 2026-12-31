//! Preserve old release decisions. Only corrected, newly reviewed rule bytes
//! in a later release can support new evaluations.
use onjeon_contracts::evidence_ref::{validate, ParsedRef};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, PartialEq, Eq, Debug)]
pub enum Impact {
    Kept,
    Held,
    Stale,
}
#[derive(Clone, PartialEq, Eq, Debug)]
pub struct Change {
    pub evidence: String,
    pub review_id: String,
    pub from_release: String,
    pub to_release: Option<String>,
    pub affected: Vec<String>,
}
pub struct Isolation {
    release: String,
    published: BTreeSet<String>,
    rule_hash: String,
    rejected_hashes: BTreeSet<String>,
    dependencies: BTreeMap<String, BTreeSet<String>>,
    pending: BTreeSet<String>,
    held: BTreeSet<String>,
    stale: BTreeSet<String>,
    history: Vec<Change>,
}

fn release_order(value: &str) -> Option<(u32, u64)> {
    let (day, no) = value.strip_prefix("rel:")?.split_once('-')?;
    if day.len() != 8 || no.is_empty() || !day.bytes().chain(no.bytes()).all(|b| b.is_ascii_digit())
    {
        return None;
    }
    Some((day.parse().ok()?, no.parse().ok()?))
}
fn hash(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

impl Isolation {
    pub fn new(release: &str, rule_hash: &str, public_refs: &[String]) -> Option<Self> {
        release_order(release)?;
        if !hash(rule_hash)
            || public_refs.is_empty()
            || !public_refs
                .iter()
                .all(|r| matches!(validate(r), Ok(ParsedRef::Clause(_))))
        {
            return None;
        }
        Some(Self {
            release: release.into(),
            published: public_refs.iter().cloned().collect(),
            rule_hash: rule_hash.into(),
            dependencies: BTreeMap::new(),
            pending: BTreeSet::new(),
            rejected_hashes: BTreeSet::new(),
            held: BTreeSet::new(),
            stale: BTreeSet::new(),
            history: vec![],
        })
    }
    /// An opaque public conclusion key is supplied by the knowledge producer.
    /// No account, private contract, statement or report text is accepted.
    pub fn track(&mut self, key: u64, refs: &[String]) -> bool {
        let key = key.to_string();
        if self.dependencies.contains_key(&key)
            || refs.is_empty()
            || refs
                .iter()
                .any(|r| !self.published.contains(r) || self.held.contains(r))
        {
            return false;
        }
        self.dependencies
            .insert(key, refs.iter().cloned().collect());
        true
    }
    pub fn enqueue(&mut self, evidence: &str) -> bool {
        self.published.contains(evidence)
            && !self.held.contains(evidence)
            && self.pending.insert(evidence.into())
    }
    fn affected(&self, evidence: &str) -> Vec<String> {
        self.dependencies
            .iter()
            .filter(|(_, refs)| refs.contains(evidence))
            .map(|(id, _)| id.clone())
            .collect()
    }
    pub fn impact(&self, key: u64) -> Impact {
        let key = key.to_string();
        match self.dependencies.get(&key) {
            Some(refs) if refs.is_disjoint(&self.held) => {
                if self.stale.contains(&key) {
                    Impact::Stale
                } else {
                    Impact::Kept
                }
            }
            _ => Impact::Held,
        }
    }
    pub fn history(&self) -> &[Change] {
        &self.history
    }
    /// A trusted reviewer records the decision. A report by itself never holds a conclusion.
    pub fn hold(&mut self, evidence: &str, review: u64) -> bool {
        if self
            .history
            .iter()
            .any(|e| e.review_id == review.to_string())
            || !self.pending.remove(evidence)
        {
            return false;
        }
        self.rejected_hashes.insert(self.rule_hash.clone());
        self.held.insert(evidence.into());
        self.history.push(Change {
            evidence: evidence.into(),
            review_id: review.to_string(),
            from_release: self.release.clone(),
            to_release: None,
            affected: self.affected(evidence),
        });
        true
    }
    pub fn correct(
        &mut self,
        evidence: &str,
        review: u64,
        new_release: &str,
        new_hash: &str,
    ) -> bool {
        if !self.held.contains(evidence)
            || self
                .history
                .iter()
                .any(|e| e.review_id == review.to_string())
            || release_order(new_release) <= release_order(&self.release)
            || !hash(new_hash)
            || self.rejected_hashes.contains(new_hash)
            || self.rule_hash == new_hash
        {
            return false;
        }
        let affected = self.affected(evidence);
        self.stale.extend(affected.iter().cloned());
        self.held.remove(evidence);
        self.history.push(Change {
            evidence: evidence.into(),
            review_id: review.to_string(),
            from_release: self.release.clone(),
            to_release: Some(new_release.into()),
            affected,
        });
        self.release = new_release.into();
        self.rule_hash = new_hash.into();
        true
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn isolation_keeps_independent_results_and_refuses_rollback() {
        let a = "clause:seg:ddc33e4e3517:p12-14:terms:seg-1.0/art7#p12:docproc-text@1.0".to_owned();
        let b = a.replace("art7", "art8");
        let bad = "a".repeat(64);
        let corrected = "b".repeat(64);
        let mut q = Isolation::new("rel:20261001-1", &bad, &[a.clone(), b.clone()]).unwrap();
        assert!(q.track(1, std::slice::from_ref(&a)));
        assert!(q.track(2, std::slice::from_ref(&b)));
        assert!(q.track(3, &[a.clone(), b.clone()]));
        assert_eq!(q.impact(0), Impact::Held);
        assert!(!q.enqueue("person:private"));
        assert!(q.enqueue(&a));
        assert_eq!(q.impact(1), Impact::Kept);
        assert!(q.hold(&a, 1));
        assert_eq!(q.impact(1), Impact::Held);
        assert_eq!(q.impact(2), Impact::Kept);
        assert_eq!(q.impact(3), Impact::Held);
        assert!(!q.correct(&a, 2, "rel:20261001-2", &bad));
        assert!(!q.correct(&a, 2, "rel:20260901-1", &corrected));
        assert!(q.correct(&a, 2, "rel:20261001-2", &corrected));
        assert_eq!(q.impact(1), Impact::Stale);
        assert_eq!(q.impact(2), Impact::Kept);
        assert_eq!(q.history()[0].affected, ["1", "3"]);
        assert!(q.enqueue(&a));
        assert!(q.hold(&a, 3));
        assert!(!q.correct(&a, 4, "rel:20261001-3", &bad));
        assert_eq!(q.history().len(), 3);
    }
}
