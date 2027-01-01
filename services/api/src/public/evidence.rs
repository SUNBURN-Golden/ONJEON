use crate::*;
impl Api {
    pub(crate) fn evidence(&self, id: &str) -> Reply {
        let f = &self.frozen;
        let e = &f.evidence;
        if id != e.clause.id {
            return error(404);
        }
        if !self.verified() || self.held {
            // An EvidenceView must have a complete chain. Related public
            // projections report data_missing and omit the amount.
            return error(404);
        }
        let coordinates = e
            .clause
            .bbox
            .iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>()
            .join(",");
        let quote = if self.show_quote { &e.clause.quote } else { "" };
        let display = format!(
            "{} · {}쪽 · [{}] {}",
            e.clause.clause_path, e.clause.page, coordinates, quote
        );
        let doc = json!({"release_id":f.manifest.release_id,"ref":id,"quote_shown":self.show_quote,
            "chain":[{"level":"clause","ref":id,"display":display},
              {"level":"segment","ref":e.segment.id,"display":"보통약관 구획"},
              {"level":"edition","ref":e.edition.id,"display":"확인된 약관 판"},
              {"level":"raw","ref":e.raw.id,"display":"합성 문서"},
              {"level":"source","ref":e.observation.id,"display":"시험 출처","source_url":e.observation.url,"observed_at":e.observation.observed_at}],
            "result_state":self.result_state()});
        match serde_json::from_value::<EvidenceView>(doc.clone()) {
            Ok(value) if check_evidence_view(&value).is_empty() => (200, doc),
            _ => error(500),
        }
    }
}
