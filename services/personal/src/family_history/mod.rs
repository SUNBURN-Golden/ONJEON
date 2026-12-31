use crate::{Error, Personal, Result, Session};
use onjeon_api_types::{FamilyHistoryAck, FamilyHistoryRequest};
use std::collections::BTreeSet;

impl Personal {
    pub fn family_history(
        &mut self,
        s: &Session,
        request: FamilyHistoryRequest,
    ) -> Result<FamilyHistoryAck> {
        let records = self.write(s)?;
        records.require("family_history")?;
        let profile = records
            .profiles
            .get(&request.profile_id)
            .ok_or(Error::Forbidden)?;
        if profile.relation_label != "self" {
            return Err(Error::Forbidden);
        }
        let mut seen = BTreeSet::new();
        if request.items.is_empty()
            || request.items.iter().any(|item| {
                !matches!(item.topic.as_str(), "cancer" | "heart" | "stroke")
                    || !seen.insert(&item.topic)
                    || !matches!(
                        item.state.as_str(),
                        "present" | "absent" | "unknown" | "skipped"
                    )
            })
        {
            return Err(Error::Invalid);
        }
        records
            .family
            .insert(request.profile_id.clone(), request.items);
        Ok(FamilyHistoryAck {
            release_id: self.release.clone(),
            profile_id: request.profile_id,
        })
    }
}
