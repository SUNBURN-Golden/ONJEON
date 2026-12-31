//! Single-writer, offline release rehearsal. Only local test snapshots are accepted.
//! The operator supplies pinned release file hashes independently of the store.
//! This is deliberately not an HTTP administration endpoint.
use crate::{json, Api, Digest, Frozen, Reply, Sha256, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File, OpenOptions},
    io::{self, Write},
    path::Path,
};

#[cfg(test)]
mod tests;

fn invalid() -> io::Error {
    io::Error::other("unsafe release state")
}

fn checksum(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

// Stage bytes on the same filesystem. An interrupted operation that left its
// staging file behind blocks retries until the operator checks both generations.
fn replace(root: &Path, name: &str, bytes: &[u8]) -> io::Result<()> {
    let staged = root.join(format!("{name}.next"));
    let mut file = OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(&staged)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    fs::rename(staged, root.join(name))?;
    File::open(root)?.sync_all()
}

#[derive(Clone, Copy)]
pub struct Limits {
    pub mismatch_basis_points: u32,
    pub reports: u32,
    pub quote_disagreements: u32,
}

#[derive(Clone, Copy)]
pub struct Window {
    pub samples: u32,
    pub mismatches: u32,
    pub reports: u32,
    pub quote_disagreements: u32,
}

impl Limits {
    fn blocked(self, w: Window) -> bool {
        w.samples == 0
            || w.mismatches > w.samples
            || self.mismatch_basis_points > 10_000
            || u64::from(w.mismatches) * 10_000
                > u64::from(self.mismatch_basis_points) * u64::from(w.samples)
            || w.reports > self.reports
            || w.quote_disagreements > self.quote_disagreements
    }
}

pub struct Rehearsal<'a> {
    root: &'a Path,
    pins: &'a BTreeMap<String, String>,
    limits: Limits,
    held: BTreeSet<String>,
    api: Api,
}

impl<'a> Rehearsal<'a> {
    fn validate(root: &Path, pins: &BTreeMap<String, String>, id: &str) -> io::Result<Api> {
        let pin = pins.get(id).ok_or_else(invalid)?;
        if !id.starts_with("rel:") || !id[4..].bytes().all(|c| c.is_ascii_digit() || c == b'-') {
            return Err(invalid());
        }
        let dir = root.join(id);
        if !dir.symlink_metadata()?.is_dir() {
            return Err(invalid());
        }
        let read = |name: &str| {
            let path = dir.join(name);
            if !path.symlink_metadata()?.is_file() {
                return Err(invalid());
            }
            fs::read(path)
        };
        let bundle = read("release.json")?;
        if &checksum(&bundle) != pin {
            return Err(invalid());
        }
        let f: Frozen = serde_json::from_slice(&bundle)?;
        let source = read("source.pdf")?;
        if f.manifest.release_id != id
            || f.evidence.raw.sha256 != checksum(&source)
            || f.rule_file.as_bytes() != read("rule.json")?
        {
            return Err(invalid());
        }
        let api = Api::test(f).map_err(|_| invalid())?;
        if !api.verified() {
            return Err(invalid());
        }
        Ok(api)
    }

    pub fn open(
        root: &'a Path,
        pins: &'a BTreeMap<String, String>,
        limits: Limits,
    ) -> io::Result<Self> {
        if root.join("holds.next").try_exists()? {
            return Err(invalid());
        }
        let held: BTreeSet<String> = serde_json::from_slice(&fs::read(root.join("holds"))?)?;
        if held.iter().any(|id| !id.starts_with("cov:")) {
            return Err(invalid());
        }
        let active = fs::read_to_string(root.join("active"))?;
        let mut api = Self::validate(root, pins, &active)?;
        api.held = held.contains(&api.frozen.evidence.coverage);
        Ok(Self {
            root,
            pins,
            limits,
            held,
            api,
        })
    }

    /// The window belongs to this release's one coverage. There is no automatic reset.
    pub fn observe(&mut self, window: Window) -> io::Result<bool> {
        if self.limits.blocked(window) {
            self.api.held = true;
            self.api.responses.clear();
            self.held.insert(self.api.frozen.evidence.coverage.clone());
            replace(self.root, "holds", &serde_json::to_vec(&self.held)?)?;
        }
        Ok(self.api.held)
    }

    pub fn switch(&mut self, id: &str) -> io::Result<()> {
        let mut next = Self::validate(self.root, self.pins, id)?;
        let disk: BTreeSet<String> = serde_json::from_slice(&fs::read(self.root.join("holds"))?)?;
        if disk != self.held
            || self.root.join("holds.next").try_exists()?
            || fs::read_to_string(self.root.join("active"))? != self.api.frozen.manifest.release_id
        {
            return Err(invalid());
        }
        next.held = self.held.contains(&next.frozen.evidence.coverage);
        replace(self.root, "active", id.as_bytes())?;
        self.api = next;
        Ok(())
    }

    pub fn handle(&mut self, method: &str, path: &str, body: Value) -> Reply {
        let (status, mut doc) = self.api.handle(method, path, body);
        if self.api.held && doc["result_state"].is_object() {
            doc["result_state"]["usage_restriction"] = json!("circuit_breaker");
            if doc.get("display_status").is_some() {
                doc["display_status"] = json!("hold");
            }
        }
        (status, doc)
    }

    /// Reapply today's usage restriction to a stored result without rewriting history.
    pub fn history(&self, saved: &Value) -> Value {
        if saved["cov_id"]
            .as_str()
            .is_some_and(|id| id == self.api.frozen.evidence.coverage && !self.held.contains(id))
            && saved["release_id"]
                .as_str()
                .is_some_and(|id| self.pins.contains_key(id))
        {
            return saved.clone();
        }
        json!({"release_id":saved["release_id"],"cov_id":saved["cov_id"],"display_status":"hold",
            "result_state":{"usage_restriction":"hold","reproducible":true}})
    }

    // OTLP JSON. Rebuild from an enum-sized set of fixed values so even
    // resource attributes, route names and free-form error messages cannot leak.
    pub fn metric(&self, unix_nanos: u64) -> Value {
        json!({"resourceMetrics":[{"scopeMetrics":[{"metrics":[{
            "name":"onjeon.circuit.open","gauge":{"dataPoints":[{
                "timeUnixNano":unix_nanos.to_string(),"asInt":u8::from(self.api.held).to_string()
            }]}
        }]}]}]})
    }
}
