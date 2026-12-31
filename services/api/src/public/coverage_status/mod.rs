//! Public aggregation on an independently enumerated cohort. A missing reason never counts as an acquisition.
use crate::*;
use onjeon_api_types::{CoverageStatusResponse, CurrentReleaseResponse};
use std::collections::BTreeSet;

pub const LAYERS: [&str; 5] = ["listing", "source_document", "clause", "reference", "price"];
const MEASURES: [&str; 4] = [
    "last_attempt",
    "last_success",
    "content_checked",
    "released",
];

#[derive(Clone)]
pub struct Discovery<'a> {
    pub manifest_id: &'a str,
    pub route: &'a str,
    pub source: &'a str,
    pub surface: &'a str,
    pub round: &'a str,
    pub expected: BTreeSet<&'a str>,
    pub unexplored: BTreeSet<&'a str>,
}

pub struct Observation<'a> {
    pub subject: &'a str,
    /// Ordered as LAYERS. Only Archived has retrievable bytes.
    pub layers: [AcquisitionStatus; 5],
    pub freshness: [Freshness; 4],
}

pub struct Survey<'a> {
    pub version: &'a str,
    pub paths: Vec<Discovery<'a>>,
    pub observations: Vec<Observation<'a>>,
    pub daily: [usize; 5], // target, success, failed, blocked, unattempted
}

impl Survey<'_> {
    pub fn summarize(&self, release: &str) -> Option<Value> {
        let independent = |p: &Discovery<'_>, q: &Discovery<'_>| {
            p.manifest_id != q.manifest_id
                && p.source != q.source
                && p.surface != q.surface
                && p.route != q.route
        };
        if self.version.trim().is_empty()
            || self.paths.iter().any(|p| {
                [p.manifest_id, p.source, p.surface, p.round]
                    .iter()
                    .any(|id| id.trim().is_empty())
                    || !matches!(p.route, "association" | "insurer")
                    || p.round != self.version
                    || p.expected.is_empty()
                    || p.expected.iter().any(|id| id.trim().is_empty())
            })
            || !self
                .paths
                .iter()
                .any(|p| self.paths.iter().any(|q| independent(p, q)))
        {
            return None;
        }
        let target: BTreeSet<_> = self
            .paths
            .iter()
            .flat_map(|p| &p.expected)
            .copied()
            .collect();
        let [total, ok, failed, blocked, unattempted] = self.daily;
        if target.len() != total
            || [ok, failed, blocked, unattempted]
                .iter()
                .try_fold(0usize, |a, v| a.checked_add(*v))?
                != total
        {
            return None;
        }
        let mut seen = BTreeSet::new();
        let mut acquired = [0usize; 5];
        let mut reasons = BTreeMap::new();
        let mut fresh = [0usize; 4];
        for o in &self.observations {
            if !target.contains(o.subject) || !seen.insert(o.subject) {
                return None;
            }
            for (i, state) in o.layers.iter().enumerate() {
                if *state == AcquisitionStatus::Archived {
                    acquired[i] += 1;
                } else {
                    *reasons.entry(state.as_str()).or_insert(0usize) += 1;
                }
            }
            for (i, v) in o.freshness.iter().enumerate() {
                fresh[i] += usize::from(*v == Freshness::Fresh);
            }
        }
        let unseen = target.len() - seen.len();
        if unseen > 0 {
            *reasons.entry("unqueried").or_default() += unseen * LAYERS.len();
        }
        let layers: Vec<_> = LAYERS
            .iter()
            .enumerate()
            .map(|(i, k)| json!({"layer":k,"denominator_count":total,"acquired_count":acquired[i]}))
            .collect();
        let reasons: Vec<_> = reasons
            .into_iter()
            .map(|(status, count)| json!({"acquisition_status":status,"count":count}))
            .collect();
        let measures: Vec<_> = MEASURES
            .iter()
            .enumerate()
            .flat_map(|(i, k)| {
                [
                    json!({"measure":k,"freshness":"fresh","count":fresh[i]}),
                    json!({"measure":k,"freshness":"stale","count":total-fresh[i]}),
                ]
            })
            .collect();
        let status = json!({"release_id":release,"denominator_version":self.version,"layers":layers,
            "unacquired_reasons":reasons,"freshness":measures});
        let _: CoverageStatusResponse = serde_json::from_value(status.clone()).ok()?;
        let paths: Vec<_> = self
            .paths
            .iter()
            .map(|p| {
                json!({"manifest_id":p.manifest_id,"route":p.route,
            "source":p.source,"surface":p.surface,"unexplored":p.unexplored,"expected":p.expected})
            })
            .collect();
        Some(
            json!({"status":status,"basis":{"version":self.version,"paths":paths,
            "daily":{"target":total,"success":ok,"failed":failed,"blocked":blocked,"unattempted":unattempted}}}),
        )
    }
    pub fn exhaustive_copy_allowed(&self) -> bool {
        self.paths.iter().all(|p| p.unexplored.is_empty())
            && self
                .summarize("rel:20261001-1")
                .is_some_and(|summary| summary["status"]["unacquired_reasons"] == json!([]))
    }
}

fn sample(subject: &str) -> Survey<'_> {
    use AcquisitionStatus::*;
    Survey {
        version: "test-survey-1",
        paths: vec![
            Discovery {
                manifest_id: "test-association-1",
                route: "association",
                source: "test-a",
                surface: "association/catalog",
                round: "test-survey-1",
                expected: BTreeSet::from([subject, "test-unacquired"]),
                unexplored: BTreeSet::new(),
            },
            Discovery {
                manifest_id: "test-insurer-1",
                route: "insurer",
                source: "test-b",
                surface: "insurer/products",
                round: "test-survey-1",
                expected: BTreeSet::from([subject]),
                unexplored: BTreeSet::from(["test-unacquired"]),
            },
        ],
        observations: vec![
            Observation {
                subject,
                layers: [Archived, Archived, Archived, Archived, NotDisclosed],
                freshness: [Freshness::Fresh; 4],
            },
            Observation {
                subject: "test-unacquired",
                layers: [Blocked; 5],
                freshness: [
                    Freshness::Fresh,
                    Freshness::Stale,
                    Freshness::Stale,
                    Freshness::Stale,
                ],
            },
        ],
        daily: [2, 1, 0, 1, 0],
    }
}
impl Api {
    pub(crate) fn coverage_status(&self, path: &str) -> Reply {
        if !self.verified() || self.held {
            return error(404);
        }
        let manifest = &self.frozen.manifest;
        let Some(summary) = sample(&self.frozen.evidence.coverage).summarize(&manifest.release_id)
        else {
            return error(500);
        };
        let status = &summary["status"];
        match path {
            "/v1/releases/current" => {
                let value = json!({"release_id":manifest.release_id,"created_at":manifest.created_at,"onto_version":manifest.onto_version,
                    "coverage_summary":{"denominator_version":status["denominator_version"],"layers":status["layers"]}});
                match serde_json::from_value::<CurrentReleaseResponse>(value.clone()) {
                    Ok(_) => (200, value),
                    Err(_) => error(500),
                }
            }
            "/v1/coverage-status" => (200, status.clone()),
            _ => error(404),
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn coverage_status_counts_acquired_only() {
        let mut survey = sample("test");
        let response = survey.summarize("rel:20261001-1").unwrap();
        let status = &response["status"];
        assert_eq!(status["layers"][1]["acquired_count"], 1);
        assert_eq!(status["layers"][4]["acquired_count"], 0);
        assert_eq!(status["layers"][0]["denominator_count"], 2);
        assert_eq!(status["freshness"].as_array().unwrap().len(), 8);
        assert_eq!(response["basis"]["daily"]["blocked"], 1);
        survey.observations.clear();
        assert_eq!(
            survey.summarize("rel:20261001-1").unwrap()["status"]["layers"][0]["acquired_count"],
            0
        );
    }
    #[test]
    fn coverage_copy_requires_denominator() {
        let mut survey = sample("test");
        assert!(!survey.exhaustive_copy_allowed());
        for o in &mut survey.observations {
            o.layers = [AcquisitionStatus::Archived; 5];
        }
        assert!(!survey.exhaustive_copy_allowed());
        survey.paths[1].unexplored.clear();
        assert!(survey.exhaustive_copy_allowed());
        survey.version = "";
        assert!(!survey.exhaustive_copy_allowed());
    }
    #[test]
    fn coverage_denominator_basis_independent() {
        let mut s = sample("test");
        s.paths[1].source = s.paths[0].source;
        assert!(s.summarize("rel:20261001-1").is_none());
        s.paths.truncate(1);
        assert!(s.summarize("rel:20261001-1").is_none());
        s.paths.clear();
        assert!(s.summarize("rel:20261001-1").is_none());
        let mut s = sample("test");
        s.observations[0].subject = "discovered-only";
        assert!(s.summarize("rel:20261001-1").is_none());
    }
}
