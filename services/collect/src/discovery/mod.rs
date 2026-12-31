//! Replay of the independent association and issuer survey routes. The
//! reconciliation stage consumes both manifests and a prior registry snapshot.
//! No network transport, model credentials or production denominator are exposed.
use crate::adapters::{
    exploration_state_of, record_manifest, split_url, DiscoveryManifest, Enumerator, Fetch,
    FetchError, FetchResponse, ListParser, ListPlan, Pagination, RobotsGate, RunMeta, ScopeDesc,
    LIST_PAGE_MAX_BYTES,
};
use crate::{digest::sha256_hex, LocalStore};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Route {
    Association,
    Insurer,
}

#[derive(Clone)]
pub struct SurveyInput<'a> {
    pub route: Route,
    pub agent: &'a str,
    pub source_id: &'a str,
    pub entrypoint: &'a str,
    pub status: u16,
    pub body: &'a [u8],
}

/// Only a pre-existing fixture capture can answer the enumerator's requests.
impl Fetch for SurveyInput<'_> {
    fn fetch(&self, url: &str, max_bytes: usize) -> Result<FetchResponse, FetchError> {
        let (status, mime, bytes) = if url.ends_with("/robots.txt") {
            (200, "text/plain", b"User-agent: *\nAllow: /\n".as_slice())
        } else if url == self.entrypoint {
            (self.status, "application/json", self.body)
        } else {
            return Err(FetchError::Refused);
        };
        if bytes.len() > max_bytes {
            return Err(FetchError::TooLarge);
        }
        Ok(FetchResponse {
            status,
            headers: vec![("content-type".into(), mime.into())],
            body: bytes.to_vec(),
            truncated: false,
        })
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PriorInventory {
    registry_id: String,
    institution_id: String,
    recorded_epoch: u64,
    expected: BTreeSet<String>,
    undisclosed: BTreeSet<String>,
}

#[derive(Debug, Serialize)]
pub struct Surface {
    pub route: Route,
    pub agent: String,
    pub manifest_key: String,
    pub input_sha256: String,
    pub manifest: DiscoveryManifest,
}

#[derive(Debug, Serialize)]
pub struct MissingSignal {
    /// Chapman estimate minus the observed union, as an exact fraction.
    pub numerator: u128,
    pub denominator: u128,
}

#[derive(Debug, Serialize)]
pub struct Survey {
    pub environment: &'static str,
    pub registry_id: String,
    pub registry_sha256: String,
    pub surfaces: [Surface; 2],
    pub expected: BTreeSet<String>,
    pub association_only: BTreeSet<String>,
    pub insurer_only: BTreeSet<String>,
    pub newly_discovered: BTreeSet<String>,
    pub not_seen: BTreeSet<String>,
    pub unexplored: BTreeSet<String>,
    pub blocked: BTreeSet<String>,
    pub undisclosed: BTreeSet<String>,
    pub missing_signal: Option<MissingSignal>,
}

fn enumerate(input: &SurveyInput<'_>, prior: &PriorInventory, epoch: u64) -> DiscoveryManifest {
    let plan = ListPlan {
        scope: ScopeDesc {
            axis: "product_list".into(),
            institution_id: prior.institution_id.clone(),
            sale_status: None,
            channel: None,
            period_from: None,
            period_to: None,
            doc_roles: vec![],
        },
        query_signature: format!("fixture-{:?}", input.route),
        entrypoint: input.entrypoint.into(),
        pagination: Pagination::SinglePage,
        parser: ListParser::Json {
            items_path: match input.route {
                Route::Association => "listings",
                Route::Insurer => "products",
            }
            .into(),
            id_field: "edition_id".into(),
            total_field: Some("total".into()),
            next_field: None,
        },
        max_pages: 1,
    };
    Enumerator {
        fetch: input,
        gate: &mut RobotsGate::new(3600),
        clock: &|| epoch,
        page_cap_bytes: LIST_PAGE_MAX_BYTES,
        rate_policy: "fixture_only".into(),
    }
    .run(
        &plan,
        &RunMeta {
            survey_round: format!("fixture-{epoch}"),
            source_id: input.source_id.into(),
            adapter_version: "offline-1".into(),
        },
    )
}

/// Compare two different surfaces. The expected denominator remains the prior
/// inventory. Newly found editions are review candidates, never silently merged.
pub fn survey_fixture(
    store: &LocalStore,
    registry: &[u8],
    inputs: &[SurveyInput<'_>],
    epoch: u64,
) -> Result<Survey, &'static str> {
    let prior: PriorInventory =
        serde_json::from_slice(registry).map_err(|_| "independent inventory required")?;
    if prior.registry_id.trim().is_empty()
        || prior.institution_id.trim().is_empty()
        || prior.recorded_epoch >= epoch
        || prior.expected.is_empty()
        || prior.expected.iter().any(|s| s.trim().is_empty())
        || !prior.undisclosed.is_subset(&prior.expected)
    {
        return Err("invalid prior inventory");
    }
    let [first, second] = inputs else {
        return Err("both survey routes required");
    };
    let (left, right) = match (first.route, second.route) {
        (Route::Association, Route::Insurer) => (first, second),
        (Route::Insurer, Route::Association) => (second, first),
        _ => return Err("two different routes required"),
    };
    let mut hosts = BTreeSet::new();
    let mut ids = BTreeSet::from([prior.registry_id.as_str()]);
    for input in inputs {
        let (scheme, host, _, path) =
            split_url(input.entrypoint).map_err(|_| "invalid fixture URL")?;
        if scheme != "https"
            || !host.ends_with(".test")
            || !hosts.insert(host.to_ascii_lowercase())
            || path.ends_with("/robots.txt")
            || input.agent.trim().is_empty()
            || !onjeon_contracts::evidence_ref::is_registry_source_id(input.source_id)
            || !ids.insert(input.source_id)
            || input.body == registry
            || input.body.is_empty()
        {
            return Err("independent fixture origins required");
        }
    }
    if left.body == right.body || left.agent.trim().eq_ignore_ascii_case(right.agent.trim()) {
        return Err("reused survey agent or input");
    }
    let mut blocked = BTreeSet::new();
    let mut unexplored = BTreeSet::new();
    let mut run = |input: &SurveyInput<'_>| -> Result<Surface, &'static str> {
        let manifest = enumerate(input, &prior, epoch);
        for gap in &manifest.gaps {
            let key = format!("{}:{}", input.source_id, gap.range);
            if gap.kind == "blocked" || gap.kind == "hold" {
                blocked.insert(key);
            } else {
                unexplored.insert(key);
            }
        }
        let (manifest_key, _) =
            record_manifest(store, &manifest).map_err(|_| "manifest persistence failed")?;
        Ok(Surface {
            route: input.route,
            agent: input.agent.into(),
            manifest_key,
            input_sha256: sha256_hex(input.body),
            manifest,
        })
    };
    let surfaces = [run(left)?, run(right)?];
    let [a, b] = surfaces.each_ref().map(|surface| {
        surface
            .manifest
            .discovered_ids
            .iter()
            .cloned()
            .collect::<BTreeSet<_>>()
    });
    let observed = a.union(&b).cloned().collect::<BTreeSet<_>>();
    let association_only: BTreeSet<_> = a.difference(&b).cloned().collect();
    let insurer_only: BTreeSet<_> = b.difference(&a).cloned().collect();
    let both = surfaces
        .iter()
        .all(|surface| exploration_state_of(&surface.manifest.termination).reached_evidence());
    let overlap = a.intersection(&b).count();
    let missing_signal = (both && overlap != 0).then_some(MissingSignal {
        numerator: association_only.len() as u128 * insurer_only.len() as u128,
        denominator: overlap as u128 + 1,
    });
    Ok(Survey {
        environment: "test",
        registry_id: prior.registry_id,
        registry_sha256: sha256_hex(registry),
        surfaces,
        association_only,
        insurer_only,
        newly_discovered: observed.difference(&prior.expected).cloned().collect(),
        not_seen: prior.expected.difference(&observed).cloned().collect(),
        expected: prior.expected,
        unexplored,
        blocked,
        undisclosed: prior.undisclosed,
        missing_signal,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    const PRIOR:&[u8]=br#"{"registry_id":"earlier","institution_id":"agent-fixture","recorded_epoch":1,"expected":["a","b","c"],"undisclosed":["c"]}"#;
    fn inputs() -> [SurveyInput<'static>; 2] {
        [
            SurveyInput {
                route: Route::Association,
                agent: "association-survey",
                source_id: "association",
                entrypoint: "https://registry.test/listings",
                status: 200,
                body: br#"{"listings":[{"edition_id":"a"},{"edition_id":"b"}],"total":2}"#,
            },
            SurveyInput {
                route: Route::Insurer,
                agent: "insurer-survey",
                source_id: "insurer",
                entrypoint: "https://issuer.test/products",
                status: 200,
                body: br#"{"products":[{"edition_id":"a"},{"edition_id":"new"}],"total":2}"#,
            },
        ]
    }
    struct Scratch(PathBuf);
    impl Scratch {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "onjeon-discovery-{}-{}",
                std::process::id(),
                std::thread::current().name().unwrap().replace(':', "-")
            ));
            std::fs::create_dir(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Scratch {
        fn drop(&mut self) {
            std::fs::remove_dir_all(&self.0).unwrap();
        }
    }

    #[test]
    fn denominator_two_path_survey() {
        let dir = Scratch::new();
        let store = LocalStore::new(&dir.0);
        let paths = inputs();
        let report = survey_fixture(&store, PRIOR, &paths, 2).unwrap();
        assert_eq!(report.expected.len(), 3);
        assert_eq!(report.association_only, BTreeSet::from(["b".into()]));
        assert_eq!(report.insurer_only, BTreeSet::from(["new".into()]));
        assert_eq!(report.newly_discovered, report.insurer_only);
        assert_ne!(
            report.surfaces[0].manifest.manifest_id,
            report.surfaces[1].manifest.manifest_id
        );
        for surface in report.surfaces {
            let bytes = std::fs::read(dir.0.join(surface.manifest_key)).unwrap();
            assert_eq!(
                serde_json::from_slice::<serde_json::Value>(&bytes).unwrap(),
                serde_json::to_value(surface.manifest).unwrap()
            );
        }
        assert!(survey_fixture(&store, PRIOR, &paths[..1], 2).is_err());
        assert!(survey_fixture(&store, paths[0].body, &paths, 2).is_err());
        assert!(survey_fixture(&store, PRIOR, &paths, 1).is_err());
        for mutation in 0..4 {
            let mut bad = inputs();
            match mutation {
                0 => bad[1].agent = bad[0].agent,
                1 => bad[1].body = bad[0].body,
                2 => bad[1].entrypoint = bad[0].entrypoint,
                _ => bad[1].route = bad[0].route,
            }
            assert!(survey_fixture(&store, PRIOR, &bad, 2).is_err());
        }
    }

    #[test]
    fn denominator_agreement_not_completeness() {
        let dir = Scratch::new();
        let store = LocalStore::new(&dir.0);
        let mut paths = inputs();
        paths[1].body = br#"{"products":[{"edition_id":"b"},{"edition_id":"a"}],"total":2}"#;
        let report = survey_fixture(&store, PRIOR, &paths, 2).unwrap();
        assert!(
            report.newly_discovered.is_empty()
                && report.insurer_only.is_empty()
                && report.association_only.is_empty()
        );
        assert_eq!(report.not_seen, BTreeSet::from(["c".into()]));
        assert_eq!(report.undisclosed, report.not_seen);
        assert_eq!(report.missing_signal.as_ref().unwrap().numerator, 0);
        let value = serde_json::to_value(report).unwrap();
        for flag in ["complete", "all_products", "exhaustive"] {
            assert!(value.get(flag).is_none());
        }
        paths[1].status = 403;
        paths[0].body = br#"{"listings":[{"edition_id":"a"}],"total":2}"#;
        let incomplete = survey_fixture(&store, PRIOR, &paths, 3).unwrap();
        assert!(incomplete.missing_signal.is_none());
        assert_eq!(
            (
                incomplete.unexplored.len(),
                incomplete.blocked.len(),
                incomplete.undisclosed.len()
            ),
            (1, 1, 1)
        );
    }
}
