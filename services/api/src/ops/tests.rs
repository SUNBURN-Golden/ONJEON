use super::*;
use crate::{Engine, RULE_PATH};
use std::{io::Read, path::PathBuf, process::Command};

const PREVIOUS: &str = "rel:20261001-1";
const CURRENT: &str = "rel:20261001-2";
const LIMITS: Limits = Limits {
    mismatch_basis_points: 100,
    reports: 3,
    quote_disagreements: 2,
};
const SAFE: Window = Window {
    samples: 100,
    mismatches: 1,
    reports: 3,
    quote_disagreements: 2,
};

struct Store {
    root: PathBuf,
    pins: BTreeMap<String, String>,
    original: BTreeMap<PathBuf, Vec<u8>>,
    request: Value,
}

impl Drop for Store {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.root).unwrap();
    }
}

impl Store {
    fn new(name: &str) -> Self {
        let root = std::env::temp_dir().join(format!("onjeon-{name}-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let source = Command::new("python3").args(["-I","-c","import runpy, sys; sys.stdout.buffer.write(runpy.run_path('../../tools/gate/s1_source.py')['source_pdf']())"]).output().unwrap();
        assert!(source.status.success());
        let mut f: Frozen =
            serde_json::from_str(include_str!("../../../../docs/gates/s1/mock/release.json"))
                .unwrap();
        let request = json!({"cov_id":f.evidence.coverage,"facts":{"accident":true,"excluded":false},"idempotency_key":"drill"});
        let mut pins = BTreeMap::new();
        let mut original = BTreeMap::new();
        for id in [PREVIOUS, CURRENT] {
            let dir = root.join(id);
            fs::create_dir(&dir).unwrap();
            f.manifest.release_id = id.into();
            f.rule_file = f.rule_file.replace(PREVIOUS, id);
            f.manifest.rule_files.insert(
                RULE_PATH.to_owned(),
                Engine::file_hashes(f.rule_file.as_bytes()).unwrap().0,
            );
            f.manifest.content_sha256 = checksum(&f.canonical_bytes());
            let release = serde_json::to_vec(&f).unwrap();
            pins.insert(id.into(), checksum(&release));
            for (name, bytes) in [
                ("release.json", release),
                ("rule.json", f.rule_file.as_bytes().to_vec()),
                ("source.pdf", source.stdout.clone()),
            ] {
                fs::write(dir.join(name), &bytes).unwrap();
                original.insert(dir.join(name), bytes);
            }
        }
        fs::write(root.join("active"), CURRENT).unwrap();
        fs::write(root.join("holds"), "[]").unwrap();
        Self {
            root,
            pins,
            original,
            request,
        }
    }
    fn open(&self) -> Rehearsal<'_> {
        Rehearsal::open(&self.root, &self.pins, LIMITS).unwrap()
    }
    fn scenario(&self, api: &mut Rehearsal) -> Value {
        let (code, body) = api.handle("POST", "/v1/scenarios", self.request.clone());
        assert_eq!(code, 200);
        body
    }
    fn assert_blocked(&self, api: &mut Rehearsal) {
        let calls = api.api.engine_calls;
        let response = self.scenario(api);
        assert_eq!(response["display_status"], "hold");
        assert_eq!(
            response["result_state"]["usage_restriction"],
            "circuit_breaker"
        );
        assert!(response.get("evaluation").is_none() && response.get("explain").is_none());
        assert_eq!(api.api.engine_calls, calls);
        let path = format!("/v1/coverages/{}", api.api.frozen.evidence.coverage);
        let (code, coverage) = api.handle("GET", &path, Value::Null);
        assert_eq!(code, 200);
        assert_eq!(coverage["display_status"], "hold");
        assert!(!coverage.to_string().contains("amounts"));
    }
}

#[test]
fn circuit_breaker() {
    for (index, window) in [
        Window {
            mismatches: 2,
            ..SAFE
        },
        Window { reports: 4, ..SAFE },
        Window {
            quote_disagreements: 3,
            ..SAFE
        },
        Window { samples: 0, ..SAFE },
        Window {
            mismatches: 101,
            ..SAFE
        },
    ]
    .into_iter()
    .enumerate()
    {
        let store = Store::new(&format!("breaker-{index}"));
        let mut api = store.open();
        assert!(!api.observe(SAFE).unwrap());
        let saved = store.scenario(&mut api);
        assert_eq!(saved["display_status"], "confirmed");
        assert_eq!(api.history(&saved), saved);
        assert!(api.observe(window).unwrap());
        assert!(api.observe(SAFE).unwrap());
        store.assert_blocked(&mut api);
        store.assert_blocked(&mut store.open());
        assert_eq!(api.history(&saved)["display_status"], "hold");
        let expected: Value = serde_json::from_str(include_str!(
            "../../../../infra/observability/open.otlp.json"
        ))
        .unwrap();
        assert_eq!(api.metric(1), expected);
    }
}

#[test]
fn manifest_swap() {
    let store = Store::new("rollback");
    let mut api = store.open();
    let saved = store.scenario(&mut api);
    assert_eq!(saved["display_status"], "confirmed");
    assert!(api.observe(Window { reports: 7, ..SAFE }).unwrap());
    let active = store.root.join("active");
    let holds = store.root.join("holds");
    let notices = fs::read(&holds).unwrap();
    for name in ["release.json", "rule.json", "source.pdf"] {
        let path = store.root.join(PREVIOUS).join(name);
        fs::write(&path, "tamper").unwrap();
        assert!(api.switch(PREVIOUS).is_err());
        assert_eq!(fs::read_to_string(&active).unwrap(), CURRENT);
        fs::write(&path, &store.original[&path]).unwrap();
    }
    assert!(api.switch("../untrusted").is_err());
    fs::write(&holds, "[]").unwrap();
    assert!(api.switch(PREVIOUS).is_err());
    fs::write(&holds, &notices).unwrap();
    let mut prior = File::open(&active).unwrap();
    api.switch(PREVIOUS).unwrap();
    let mut opened = String::new();
    prior.read_to_string(&mut opened).unwrap();
    assert_eq!(opened, CURRENT);
    assert_eq!(fs::read_to_string(&active).unwrap(), PREVIOUS);
    assert_eq!(fs::read(holds).unwrap(), notices);
    for (path, bytes) in &store.original {
        assert_eq!(fs::read(path).unwrap(), *bytes);
    }
    let mut restored = store.open();
    assert_eq!(store.scenario(&mut restored)["release_id"], PREVIOUS);
    store.assert_blocked(&mut restored);
    assert_eq!(restored.history(&saved)["release_id"], CURRENT);
    assert_eq!(restored.history(&saved)["display_status"], "hold");
    assert!(restored.history(&saved).get("evaluation").is_none());
}
