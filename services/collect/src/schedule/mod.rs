//! Offline manual daily check. There is no timed trigger before O17.
use crate::digest::sha256_hex;
use onjeon_contracts::{evidence_ref::is_rfc3339, SourceChange};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};
use std::io::Write;
use std::process::{Command, Stdio};

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Fingerprint {
    pub sha256: String,
    pub html_v3: Option<String>,
}

impl Fingerprint {
    /// The same normalizer used by verify_sources.py. Never reuse older hash rules.
    pub fn from_bytes(bytes: &[u8], html_host: Option<&str>) -> Result<Self, &'static str> {
        if bytes.is_empty() {
            return Err("empty body");
        }
        let html_v3 = if let Some(host) = html_host {
            let mut child = Command::new("python3")
                .arg("-I")
                .arg(concat!(env!("CARGO_MANIFEST_DIR"), "/src/schedule/html.py"))
                .arg(host)
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()
                .map_err(|_| "HTML normalizer unavailable")?;
            let sent = child
                .stdin
                .take()
                .ok_or("normalizer stdin")?
                .write_all(bytes);
            let result = child.wait_with_output().map_err(|_| "normalizer failed")?;
            let text = std::str::from_utf8(&result.stdout).map_err(|_| "invalid hash")?;
            let hash = text
                .trim()
                .strip_prefix("html-visible-text-v3 ")
                .ok_or("wrong rule")?;
            if sent.is_err()
                || !result.status.success()
                || hash.len() != 64
                || !hash
                    .bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
            {
                return Err("invalid HTML v3 hash");
            }
            Some(hash.to_owned())
        } else {
            None
        };
        Ok(Self {
            sha256: sha256_hex(bytes),
            html_v3,
        })
    }

    pub fn change(&self, prior: &Self) -> SourceChange {
        if self.sha256 == prior.sha256 {
            SourceChange::UnchangedBytes
        } else if self.html_v3.is_some() && self.html_v3 == prior.html_v3 {
            SourceChange::BytesChangedContentSame
        } else {
            SourceChange::Changed
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Check {
    Observed(Fingerprint),
    Failed,
    Blocked,
}

#[derive(Debug, Clone, Serialize)]
pub struct SourceState {
    pub last_verified: Option<Fingerprint>,
    pub last_attempt: Option<String>,
    pub last_success: Option<String>,
    pub latest_observation: Option<Fingerprint>,
    pub change: Option<SourceChange>,
    pub warning: bool,
    pub blocked: bool,
}

#[derive(Debug, Serialize)]
pub struct DailyReport {
    pub day_utc: String,
    pub target: usize,
    pub successful: usize,
    pub failed: usize,
    pub blocked: usize,
    pub unattempted: usize,
    pub sources: BTreeMap<String, SourceState>,
    pub affected: BTreeSet<String>,
}

#[derive(Default)]
pub enum Trigger {
    #[default]
    Manual,
    Scheduled,
}

/// Bidirectional closure of all linked definitions, annexes, overrides and consumers.
fn impacted(mut roots: BTreeSet<String>, links: &[(&str, &str)]) -> BTreeSet<String> {
    let mut adjacent = BTreeMap::<&str, Vec<&str>>::new();
    for &(a, b) in links {
        adjacent.entry(a).or_default().push(b);
        adjacent.entry(b).or_default().push(a);
    }
    let mut queue: Vec<_> = roots.iter().cloned().collect();
    while let Some(node) = queue.pop() {
        for &next in adjacent.get(node.as_str()).into_iter().flatten() {
            if roots.insert(next.into()) {
                queue.push(next.into());
            }
        }
    }
    roots
}

/// Replay attempts in chronological order. The target snapshot comes from the
/// day's source registry, never from the successful observations. Retries do
/// not add to the denominator or count a successful source twice.
pub fn daily_check(
    trigger: Trigger,
    day_utc: &str,
    registry: &BTreeMap<String, Option<Fingerprint>>,
    attempts: &[(&str, &str, Check)],
    references: &[(&str, &str)],
) -> Result<DailyReport, &'static str> {
    if !matches!(trigger, Trigger::Manual) {
        return Err("O17 required for scheduled execution");
    }
    if !is_rfc3339(&format!("{day_utc}T00:00:00Z"))
        || registry.keys().any(|key| key.trim().is_empty())
    {
        return Err("invalid daily source snapshot");
    }
    let mut sources: BTreeMap<_, _> = registry
        .iter()
        .map(|(id, prior)| {
            (
                id.clone(),
                SourceState {
                    last_verified: prior.clone(),
                    last_attempt: None,
                    last_success: None,
                    latest_observation: None,
                    change: None,
                    warning: true,
                    blocked: false,
                },
            )
        })
        .collect();
    let mut changed = BTreeSet::new();
    for (id, at, attempt) in attempts {
        let state = sources
            .get_mut(*id)
            .ok_or("attempt not registered for this day")?;
        if !is_rfc3339(at)
            || at.len() != 20
            || !at.starts_with(day_utc)
            || !at.ends_with('Z')
            || state
                .last_attempt
                .as_deref()
                .is_some_and(|last| last >= *at)
        {
            return Err("out of day or unordered source observation");
        }
        state.last_attempt = Some((*at).into());
        state.blocked = matches!(attempt, Check::Blocked);
        state.warning = true;
        if let Check::Observed(current) = attempt {
            state.last_success = Some((*at).into());
            state.change = state
                .latest_observation
                .as_ref()
                .or(state.last_verified.as_ref())
                .map(|prior| current.change(prior));
            state.latest_observation = Some(current.clone());
            state.warning = state
                .last_verified
                .as_ref()
                .is_none_or(|good| good.sha256 != current.sha256);
            if state.warning {
                changed.insert((*id).into());
            }
        }
    }
    let successful = sources
        .values()
        .filter(|s| s.last_success.is_some())
        .count();
    let blocked = sources
        .values()
        .filter(|s| s.last_success.is_none() && s.blocked)
        .count();
    let unattempted = sources
        .values()
        .filter(|s| s.last_attempt.is_none())
        .count();
    Ok(DailyReport {
        day_utc: day_utc.into(),
        target: sources.len(),
        successful,
        blocked,
        unattempted,
        failed: sources.len() - successful - blocked - unattempted,
        sources,
        affected: impacted(changed, references),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    const DAY: &str = "2026-10-01";
    const T1: &str = "2026-10-01T00:00:00Z";
    const T2: &str = "2026-10-01T02:00:00Z";

    #[test]
    fn daily_check_achievement_rate() {
        let prior = Fingerprint::from_bytes(b"verified", None).unwrap();
        let registry = ["ok", "retry", "failed", "blocked", "unattempted"]
            .map(|id| (id.into(), Some(prior.clone())))
            .into();
        let events = [
            ("ok", T1, Check::Observed(prior.clone())),
            ("ok", T2, Check::Failed),
            ("retry", T1, Check::Failed),
            ("retry", T2, Check::Observed(prior.clone())),
            ("failed", T1, Check::Failed),
            ("blocked", T1, Check::Blocked),
        ];
        let report = daily_check(Trigger::default(), DAY, &registry, &events, &[]).unwrap();
        assert_eq!((report.successful, report.target), (2, 5));
        assert_eq!(
            (report.failed, report.blocked, report.unattempted),
            (1, 1, 1)
        );
        assert!(report.sources["ok"].warning);
        assert_eq!(report.sources["ok"].last_success.as_deref(), Some(T1));
        assert_eq!(report.sources["ok"].last_attempt.as_deref(), Some(T2));
        assert_eq!(report.sources["failed"].last_verified, Some(prior));
        assert!(report.affected.is_empty());
        assert!(daily_check(Trigger::Scheduled, DAY, &registry, &events, &[]).is_err());
        assert!(daily_check(Trigger::Manual, "2026-10-02", &registry, &events, &[]).is_err());
        assert!(daily_check(
            Trigger::Manual,
            DAY,
            &registry,
            &[("other", T1, Check::Failed)],
            &[]
        )
        .is_err());
    }

    #[test]
    fn html_v3_and_bidirectional_impact_preserve_the_verified_version() {
        let html = |s: &str| Fingerprint::from_bytes(s.as_bytes(), Some("example.test")).unwrap();
        let prior = html("<p>100</p><script>v=1</script>");
        let changed = html("<p>100</p><script>v=2</script>");
        assert_eq!(prior.change(&prior), SourceChange::UnchangedBytes);
        assert_eq!(
            changed.change(&prior),
            SourceChange::BytesChangedContentSame
        );
        assert_eq!(html("<p>101</p>").change(&prior), SourceChange::Changed);
        let registry = [("source".into(), Some(prior.clone()))].into();
        let report = daily_check(
            Trigger::Manual,
            DAY,
            &registry,
            &[("source", T1, Check::Observed(changed))],
            &[
                ("source", "annex"),
                ("override", "annex"),
                ("override", "rule"),
                ("rule", "annex"),
                ("x", "y"),
            ],
        )
        .unwrap();
        assert_eq!(
            report.affected,
            ["source", "annex", "override", "rule"]
                .map(str::to_owned)
                .into()
        );
        assert!(report.sources["source"].warning);
        assert_eq!(report.sources["source"].last_verified, Some(prior));
    }
}
