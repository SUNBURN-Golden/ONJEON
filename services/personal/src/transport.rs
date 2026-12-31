//! Offline request adapter for the generated personal v1 types. Multipart bytes
//! arrive separately and are never embedded in the serializable request body.
use crate::{boundary::Reply, DocumentReader, Error, PdfPart, Personal, Result, Session};
use onjeon_contracts::Sensitivity;
use serde::{de::DeserializeOwned, Serialize};
use serde_json::Value;

pub struct Request<'a> {
    pub method: &'a str,
    pub path: &'a str,
    pub body: Value,
    pub pdf: Option<PdfPart<'a>>,
}

fn decode<T: DeserializeOwned + Serialize>(body: Value) -> Result<T> {
    let req: T = serde_json::from_value(body.clone()).map_err(|_| Error::Invalid)?;
    if serde_json::to_value(&req).ok() != Some(body) {
        return Err(Error::Invalid);
    }
    Ok(req)
}
fn response<T: Serialize>(v: T) -> Result<Value> {
    serde_json::to_value(v).map_err(|_| Error::Unavailable)
}

impl Personal {
    pub fn handle(
        &mut self,
        s: &Session,
        r: Request<'_>,
        now: &str,
        reader: &dyn DocumentReader,
    ) -> Reply {
        let label = match r.path {
            "/v1/family-history" | "/v1/me/export" => Sensitivity::PrivateHealth,
            _ => Sensitivity::PrivatePolicy,
        };
        Reply::new(s, self.dispatch(s, r, now, reader), label)
    }
    fn dispatch(
        &mut self,
        s: &Session,
        r: Request<'_>,
        now: &str,
        reader: &dyn DocumentReader,
    ) -> Result<Value> {
        let parts: Vec<_> = r.path.split('/').collect();
        if r.pdf.is_some() && (r.method, r.path) != ("POST", "/v1/policy-imports") {
            return Err(Error::Invalid);
        }
        match (r.method, parts.as_slice()) {
            ("GET", ["", "v1", "me"]) => response(self.me(s)?),
            ("GET", ["", "v1", "me", "export"]) => response(self.export(s, now)?),
            ("DELETE", ["", "v1", "me", "data"]) => response(self.start_deletion(s)?),
            ("GET", ["", "v1", "me", "deletion-jobs", key]) => response(self.deletion_job(s, key)?),
            ("POST", ["", "v1", "consents"]) => response(self.grant(s, decode(r.body)?, now)?),
            ("DELETE", ["", "v1", "consents", key]) => response(self.withdraw(s, key, now)?),
            ("POST", ["", "v1", "profiles"]) => response(self.create_profile(s, decode(r.body)?)?),
            ("GET", ["", "v1", "profiles", key]) => response(self.profile(s, key)?),
            ("POST", ["", "v1", "family-history"]) => {
                response(self.family_history(s, decode(r.body)?)?)
            }
            ("POST", ["", "v1", "policy-imports"]) => {
                #[derive(serde::Deserialize, serde::Serialize)]
                #[serde(deny_unknown_fields)]
                struct Metadata {
                    profile_id: String,
                    idempotency_key: String,
                }
                let form: Metadata = decode(r.body)?;
                response(self.upload(
                    s,
                    &form.profile_id,
                    &form.idempotency_key,
                    r.pdf.ok_or(Error::Invalid)?,
                    reader,
                )?)
            }
            ("GET", ["", "v1", "policy-imports", key]) => response(self.import_detail(s, key)?),
            ("POST", ["", "v1", "policy-imports", key, "confirm"]) => {
                response(self.confirm(s, key, decode(r.body)?, now)?)
            }
            _ => Err(Error::Forbidden),
        }
    }
}
