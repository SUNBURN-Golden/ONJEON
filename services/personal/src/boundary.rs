//! The original response can leave only through its authenticated account.
//! Logs and operations get a separate allowlisted projection without body or identifiers.
use crate::{Error, Result, Session, CACHE_CONTROL};
use onjeon_contracts::Sensitivity;
use serde_json::{json, Value};

#[derive(Clone, Copy)]
pub enum Destination {
    Log,
    Analytics,
    Crash,
    Search,
    ExternalAi,
    Insurer,
    Agent,
    Console,
    PublicResponse,
    PublicCache,
    KnowledgeRelease,
    ObjectStore,
    CollectionQueue,
}

pub fn combine(labels: &[Sensitivity]) -> Sensitivity {
    use Sensitivity::*;
    [GeneticPrivate, PrivateHealth, PrivatePolicy, PublicProduct]
        .into_iter()
        .find(|label| labels.contains(label))
        .unwrap_or(PrivatePolicy)
}

/// Deliberately no Debug, Display or Serialize implementation.
pub struct Reply {
    owner: String,
    pub status: u16,
    pub sensitivity: Sensitivity,
    body: Value,
}

impl Reply {
    pub fn invalid_request(s: &Session) -> Self {
        Self::new(s, Err(Error::Invalid), Sensitivity::PrivatePolicy)
    }

    pub(crate) fn new(s: &Session, data: Result<Value>, label: Sensitivity) -> Self {
        let (status, body) = match data {
            Ok(body) => (200, body),
            Err(e) => {
                let (status, code) = e.public_error();
                let body = onjeon_contracts::errors::catalog()
                    .error_response(code, "local-request")
                    .expect("registered HTTP error");
                (status, json!(body))
            }
        };
        Self {
            owner: s.0.clone(),
            status,
            body,
            sensitivity: combine(&[Sensitivity::PrivatePolicy, label]),
        }
    }
    pub fn deliver(self, s: &Session) -> Result<Value> {
        if s.0 != self.owner {
            return Err(Error::Forbidden);
        }
        Ok(json!({"status":self.status,"headers":{"Cache-Control":CACHE_CONTROL},"body":self.body}))
    }
    pub fn project(&self, target: Destination) -> Result<Value> {
        match target {
            Destination::Log | Destination::Console => Ok(json!({"status":self.status})),
            // D-17: consent alone never authorizes a transfer. No processor qualifies
            // in this synthetic deployment, and no data is sent to any provider.
            _ => Err(Error::Forbidden),
        }
    }
}
