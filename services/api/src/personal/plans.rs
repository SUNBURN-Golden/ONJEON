use super::{Outcome, PrivateApi};
use onjeon_api_types::{AssumptionRequest, PlanCreateRequest, PlanDiffRequest};
use onjeon_contracts::{
    checks::check_plan_view, DiffType, PlanAction, PlanDiff, PlanView, MAX_KRW,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

pub(super) struct SavedPlan {
    view: Value,
    action: PlanAction,
    assumptions: Value,
}

impl PrivateApi {
    pub(super) fn assume(&mut self, body: Value) -> Outcome {
        let req: AssumptionRequest = serde_json::from_value(body.clone()).map_err(|_| 400u16)?;
        if body != json!(req)
            || !matches!(req.name.as_str(), "accident" | "excluded")
            || !req.value.is_boolean()
        {
            return Err(400);
        }
        let active = self
            .assumptions
            .iter()
            .find(|(key, doc)| !self.retired.contains(*key) && doc["name"] == req.name)
            .map(|(id, _)| id);
        if req.supersedes.as_ref() != active {
            return Err(409);
        }
        let key = if let Some(previous) = req.supersedes {
            let (id, version) = previous.rsplit_once('@').ok_or(409u16)?;
            let next = version
                .parse::<u64>()
                .ok()
                .and_then(|v| v.checked_add(1))
                .ok_or(409u16)?;
            let key = format!("{id}@{next}");
            self.retired.insert(previous);
            key
        } else {
            format!("{}@1", self.next_id("assume"))
        };
        self.assumptions.insert(key.clone(), body);
        Ok(json!({"release_id":self.release(),"assumption_ref":key}))
    }

    pub(super) fn save_plan(&mut self, id: &str, body: Value) -> Outcome {
        let req: PlanCreateRequest = serde_json::from_value(body.clone()).map_err(|_| 400u16)?;
        if body != json!(req) {
            return Err(400);
        }
        let [edit] = req.edits.as_slice() else {
            return Err(400);
        };
        let cov = &self.frozen.evidence.coverage;
        if &edit.target != cov
            || !matches!(
                edit.action,
                PlanAction::Keep | PlanAction::Add | PlanAction::Remove
            )
        {
            return Err(400);
        }
        // Only one comparison basis in this synthetic release. Unpriced
        // coverage stays visible and cannot be treated as within budget.
        let basis = req
            .comparison_basis_id
            .as_deref()
            .filter(|s| *s == "test-fixed")
            .ok_or(400u16)?;
        let budget = req
            .budget_krw
            .filter(|x| (0..=MAX_KRW).contains(x))
            .ok_or(400u16)?;
        let date = self.frozen.manifest.frozen_at.get(..10).ok_or(503u16)?;
        let assumptions = json!(self
            .assumptions
            .iter()
            .filter(|(id, _)| !self.retired.contains(*id))
            .collect::<std::collections::BTreeMap<_, _>>());
        let inputs = json!([self.release(), date, basis, assumptions, req.edits, budget]);
        let hash = format!("{:x}", Sha256::digest(inputs.to_string()));
        let view = json!({"view":"my_design","plan_id":id,"input_hash":hash,"release_id":self.release(),"data_as_of":date,
            "budget":{"value_krw":budget,"set_by_user":true,"min_krw":0,"max_krw":MAX_KRW,"step_krw":1},
            "tab":"proposal","comparison_basis_id":basis,"price_caption":{"text":"같은 기준의 공시 가격 확인 필요","conditions_ref":basis},
            "groups":[{"id":"accident","title":"사고 보장","plan_action":edit.action,"row_label":"needs_condition",
                "price_line":{"display_status":"data_missing","price_unavailable_reason":"unqueried"},
                "coverage_occurrence_ids":[cov],"unresolved_items":[{"display_status":"hold","line":"이 기준의 가격 확인 필요","refs":[self.frozen.evidence.clause.id]}]}],
            "data_missing_count":1,"unpriced_count":1,"diff_available":true,"synthetic":true,"result_state":self.result_state(false)});
        let typed: PlanView = serde_json::from_value(view.clone()).map_err(|_| 503u16)?;
        if !check_plan_view(&typed).is_empty() {
            return Err(503);
        }
        self.plans.insert(
            id.into(),
            SavedPlan {
                view: view.clone(),
                action: edit.action,
                assumptions,
            },
        );
        Ok(view)
    }
    pub(super) fn plan(&self, id: &str) -> Outcome {
        let mut view = self.plans.get(id).ok_or(403u16)?.view.clone();
        view["result_state"] = self.result_state(!self.held.is_empty());
        Ok(view)
    }
    pub(super) fn diff(&self, id: &str, body: Value) -> Outcome {
        let req: PlanDiffRequest = serde_json::from_value(body.clone()).map_err(|_| 400u16)?;
        if json!(req) != body {
            return Err(400);
        }
        if self.withdrawn || !self.held.is_empty() {
            return Err(409);
        }
        let new = self.plans.get(id).ok_or(403u16)?;
        let old = self.plans.get(&req.against_plan_id).ok_or(403u16)?;
        if old.assumptions != new.assumptions
            || ["release_id", "data_as_of", "comparison_basis_id"]
                .iter()
                .any(|k| old.view[*k] != new.view[*k])
        {
            return Err(409);
        }
        let change = match (
            old.action == PlanAction::Remove,
            new.action == PlanAction::Remove,
        ) {
            (false, true) => DiffType::LoseCoverage,
            (true, false) => DiffType::GainCoverage,
            _ => DiffType::Unchanged,
        };
        let item = |kind: DiffType| {
            json!({"group":kind.group(),"items":[{"diff_type":kind,"amounts":[],
            "coverage_refs":[self.frozen.evidence.coverage],"refs":[self.frozen.evidence.clause.id]}]})
        };
        let diff = json!({"groups":[item(change),item(DiffType::Unknown)]});
        serde_json::from_value::<PlanDiff>(diff.clone()).map_err(|_| 503u16)?;
        Ok(
            json!({"release_id":self.release(),"plan_id":id,"against_plan_id":req.against_plan_id,"diff":diff}),
        )
    }
}
