//! Test-only private dispatcher. Each instance owns one isolated subprocess and
//! one private state. Neither requests nor response bodies enter Api's shared cache.
mod evaluations;
pub mod events;
mod plans;
use crate::{Api, Reply};
use onjeon_contracts::frozen::Frozen;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::{BufRead, BufReader, Write},
    path::Path,
    process::{Child, ChildStdout, Command, Stdio},
};

pub fn disabled() -> Reply {
    crate::error(404)
}

pub const CACHE_CONTROL: &str = "private, no-store";
/// Host-only envelope. No Debug or Serialize to avoid accidentally logging a body.
pub struct PrivateReply {
    pub status: u16,
    pub body: Value,
    pub cache_control: &'static str,
}
type Outcome = Result<Value, u16>;

struct Worker {
    child: Child,
    output: BufReader<ChildStdout>,
}
impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
impl Worker {
    fn start(bin: &Path) -> Result<Self, &'static str> {
        let mut child = Command::new(bin)
            .arg("--synthetic")
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "private worker unavailable")?;
        let output = BufReader::new(child.stdout.take().ok_or("missing private pipe")?);
        Ok(Self { child, output })
    }
    fn call(&mut self, method: &str, path: &str, body: Value, pdf: Option<&str>) -> Outcome {
        let input = self.child.stdin.as_mut().ok_or(503u16)?;
        let data = json!({"method":method,"path":path,"body":body,"pdf_ascii":pdf});
        serde_json::to_writer(&mut *input, &data).map_err(|_| 503u16)?;
        input
            .write_all(b"\n")
            .and_then(|_| input.flush())
            .map_err(|_| 503u16)?;
        let mut line = String::new();
        self.output.read_line(&mut line).map_err(|_| 503u16)?;
        let mut doc: Value = serde_json::from_str(&line).map_err(|_| 503u16)?;
        if doc["headers"]["Cache-Control"] != CACHE_CONTROL {
            return Err(503);
        }
        match doc["status"].as_u64() {
            Some(200) => Ok(doc["body"].take()),
            Some(code @ (400 | 403 | 409 | 503)) => Err(code as u16),
            _ => Err(503),
        }
    }
}

pub struct PrivateApi {
    worker: Worker,
    frozen: Frozen,
    imports: BTreeMap<String, String>,
    evaluations: BTreeMap<String, Value>,
    plans: BTreeMap<String, plans::SavedPlan>,
    assumptions: BTreeMap<String, Value>,
    retired: BTreeSet<String>,
    requests: BTreeMap<(String, String), (String, String)>,
    withdrawn: bool,
    held: BTreeSet<String>,
    deleted: bool,
    namespace: String,
    sequence: u64,
}
impl PrivateApi {
    /// Only a trusted host chooses the executable. Neither a path nor an account
    /// selector is accepted on the request wire.
    pub fn synthetic(frozen: Frozen, binary: &Path) -> Result<Self, &'static str> {
        let api = Api::test(frozen)?;
        if !api.verified() {
            return Err("unverified release");
        }
        let mut worker = Worker::start(binary)?;
        let me = worker
            .call("GET", "/v1/me", Value::Null, None)
            .map_err(|_| "no private session")?;
        if me["release_id"] != api.frozen.manifest.release_id {
            return Err("private release mismatch");
        }
        let namespace = me["account_id"]
            .as_str()
            .ok_or("missing account")?
            .to_owned();
        Ok(Self {
            worker,
            namespace,
            frozen: api.frozen,
            imports: BTreeMap::new(),
            evaluations: BTreeMap::new(),
            plans: BTreeMap::new(),
            assumptions: BTreeMap::new(),
            retired: BTreeSet::new(),
            requests: BTreeMap::new(),
            withdrawn: false,
            held: BTreeSet::new(),
            deleted: false,
            sequence: 0,
        })
    }
    pub fn withdraw_release(&mut self) {
        self.withdrawn = true;
    }
    /// Apply an authenticated knowledge-side hold; request bodies cannot set it.
    pub fn apply_hold(&mut self, evidence: &str, audit: &Value) -> Result<(), &'static str> {
        if self.frozen.evidence.clause.id != evidence {
            return Err("unrelated evidence");
        }
        Api::test(self.frozen.clone())?.apply_hold(audit)?;
        self.held.insert(evidence.into());
        Ok(())
    }
    fn release(&self) -> &str {
        &self.frozen.manifest.release_id
    }
    fn next_id(&mut self, prefix: &str) -> String {
        self.sequence += 1;
        let digest = format!(
            "{:X}",
            Sha256::digest(format!("{}|{prefix}|{}", self.namespace, self.sequence))
        );
        format!("{prefix}:0{}", &digest[..25])
    }
    pub fn handle(
        &mut self,
        method: &str,
        path: &str,
        body: Value,
        pdf: Option<&str>,
    ) -> PrivateReply {
        let (status, body) = match self.dispatch(method, path, body, pdf) {
            Ok(doc) => (200, doc),
            Err(code) => {
                let name = match code {
                    403 => "ONJ-PS-A-030",
                    409 if self.deleted => "ONJ-PS-S-031",
                    409 => "conflict",
                    429 => "ONJ-AP-L-020",
                    503 => "unavailable",
                    _ => "ONJ-AP-V-001",
                };
                (code, json!({"code":name}))
            }
        };
        PrivateReply {
            status,
            body,
            cache_control: CACHE_CONTROL,
        }
    }
    fn dispatch(&mut self, method: &str, path: &str, body: Value, pdf: Option<&str>) -> Outcome {
        if pdf.is_some() && (method, path) != ("POST", "/v1/policy-imports") {
            return Err(400);
        }
        let parts: Vec<_> = path.split('/').collect();
        if self.deleted
            && !matches!(
                (method, parts.as_slice()),
                ("GET", ["", "v1", "me"])
                    | ("GET", ["", "v1", "me", "deletion-jobs", _])
                    | ("DELETE", ["", "v1", "me", "data"])
            )
        {
            return Err(if method == "GET" { 403 } else { 409 });
        }
        match (method, parts.as_slice()) {
            ("GET", ["", "v1", "me", "export"]) => {
                let mut export = self.authorized()?;
                let ids: Vec<_> = self.evaluations.keys().cloned().collect();
                let mut results = Vec::new();
                for id in ids {
                    // Revalidate consent and project live holds before returning any result.
                    let evaluation = match self.evaluation(&id) {
                        Err(403) => continue,
                        other => other?,
                    };
                    for item in evaluation["results"].as_array().ok_or(503u16)? {
                        results.push(item["result"].clone());
                    }
                }
                export["results"] = Value::Array(results);
                Ok(export)
            }
            ("DELETE", ["", "v1", "me", "data"]) => {
                let response = self.worker.call(method, path, body, None)?;
                self.deleted = true;
                self.imports.clear();
                self.evaluations.clear();
                self.plans.clear();
                self.assumptions.clear();
                self.retired.clear();
                self.requests.clear();
                Ok(response)
            }
            ("POST", ["", "v1", "policy-imports", upload, "confirm"]) => {
                let result = self.worker.call(method, path, body, None)?;
                self.imports.insert(
                    result["contract_id"].as_str().ok_or(503u16)?.to_owned(),
                    upload.to_string(),
                );
                Ok(result)
            }
            ("POST", ["", "v1", "evaluations" | "plans"]) => {
                self.authorized()?;
                if self.withdrawn || !self.held.is_empty() {
                    return Err(409);
                }
                let key = body["idempotency_key"]
                    .as_str()
                    .filter(|s| !s.trim().is_empty() && s.len() <= 128)
                    .ok_or(400u16)?;
                let identity = (path.to_owned(), key.to_owned());
                let digest = format!("{:x}", Sha256::digest(body.to_string()));
                let plan = path == "/v1/plans";
                if let Some((last, id)) = self.requests.get(&identity).cloned() {
                    if digest != last {
                        return Err(409);
                    }
                    return if plan {
                        self.plan(&id)
                    } else {
                        self.evaluation(&id)
                    };
                }
                if self.requests.len() >= 512 {
                    return Err(429);
                }
                let id = self.next_id(if plan { "plan" } else { "eval" });
                let result = if plan {
                    self.save_plan(&id, body)?
                } else {
                    self.evaluate(&id, body)?
                };
                self.requests.insert(identity, (digest, id));
                Ok(result)
            }
            ("GET", ["", "v1", "evaluations", id]) => {
                self.authorized()?;
                self.evaluation(id)
            }
            ("GET", ["", "v1", "plans", id]) => {
                self.authorized()?;
                self.plan(id)
            }
            ("POST", ["", "v1", "plans", id, "diff"]) => {
                self.authorized()?;
                self.diff(id, body)
            }
            ("POST", ["", "v1", "me", "assumptions"]) => {
                self.authorized()?;
                self.assume(body)
            }
            _ => self.worker.call(method, path, body, pdf),
        }
    }
    fn authorized(&mut self) -> Outcome {
        self.worker.call("GET", "/v1/me/export", Value::Null, None)
    }
    fn result_state(&self, hold: bool) -> Value {
        let mut state = crate::state();
        if self.withdrawn {
            state["knowledge_freshness"] = json!("withdrawn");
        }
        if self.withdrawn || hold {
            state["usage_restriction"] = json!("hold");
        }
        state
    }
}
