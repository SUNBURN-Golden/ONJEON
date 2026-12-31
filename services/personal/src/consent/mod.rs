use crate::{id, Error, Personal, Records, Result, Session};
use onjeon_api_types::{ConsentRequest, ConsentResponse, ConsentWithdrawal};
use onjeon_contracts::evidence_ref::is_rfc3339;

// Compare canonical timestamps only, never offsets or variable-length fractions.
fn utc_seconds(now: &str) -> bool {
    now.len() == 20 && now.ends_with('Z') && is_rfc3339(now)
}

fn features(purpose: &str) -> Result<&'static [&'static str]> {
    match purpose {
        "service_required" => Ok(&[
            "profiles",
            "policy_import",
            "contract_calculation",
            "family_history",
            "external_ai",
        ]),
        "document_processing" => Ok(&["policy_import", "contract_calculation", "external_ai"]),
        "external_ai" => Ok(&["external_ai"]),
        "family_history" => Ok(&["family_history"]),
        _ => Err(Error::Invalid),
    }
}

impl Records {
    pub(crate) fn require(&self, purpose: &str) -> Result<()> {
        if self.consents.contains_key("service_required") && self.consents.contains_key(purpose) {
            Ok(())
        } else {
            Err(Error::Forbidden)
        }
    }
}
impl Personal {
    pub fn grant(
        &mut self,
        s: &Session,
        request: ConsentRequest,
        now: &str,
    ) -> Result<ConsentResponse> {
        let release_id = self.release.clone();
        let records = self.write(s)?;
        features(&request.purpose)?;
        if !utc_seconds(now)
            || request.version.is_empty()
            || request.version.len() > 40
            || !request
                .version
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b".-_".contains(&b))
        {
            return Err(Error::Invalid);
        }
        if request.purpose != "service_required" {
            records.require("service_required")?;
        }
        if records.consents.contains_key(&request.purpose) {
            return Err(Error::Conflict);
        }
        let grant = ConsentResponse {
            release_id,
            consent_id: id("consent")?,
            purpose: request.purpose,
            version: request.version,
            granted_at: now.into(),
        };
        records
            .consents
            .insert(grant.purpose.clone(), grant.clone());
        Ok(grant)
    }

    pub fn withdraw(&mut self, s: &Session, key: &str, now: &str) -> Result<ConsentWithdrawal> {
        let release_id = self.release.clone();
        let records = self.write(s)?;
        let grant = records
            .consents
            .values()
            .find(|c| c.consent_id == key)
            .ok_or(Error::Forbidden)?;
        if !utc_seconds(now) || now < grant.granted_at.as_str() {
            return Err(Error::Invalid);
        }
        let purpose = grant.purpose.clone();
        let disabled_features = features(&purpose)?.iter().map(|s| s.to_string()).collect();
        records.consents.retain(|key, grant| {
            if key == &purpose
                || purpose == "service_required"
                || (purpose == "document_processing" && key == "external_ai")
            {
                records.withdrawals.push((grant.clone(), now.into()));
                false
            } else {
                true
            }
        });
        if purpose == "family_history" || purpose == "service_required" {
            records.family.clear()
        }
        Ok(ConsentWithdrawal {
            release_id,
            consent_id: key.into(),
            withdrawn_at: now.into(),
            disabled_features,
        })
    }
}
