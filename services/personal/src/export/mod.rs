use crate::{Error, Personal, Result, Session};
use onjeon_api_types::ExportResponse;
use onjeon_contracts::evidence_ref::is_rfc3339;
use std::fmt::Write;

impl Personal {
    pub fn export(&self, s: &Session, now: &str) -> Result<ExportResponse> {
        let records = self.read(s)?;
        records.require("service_required")?;
        if !is_rfc3339(now) {
            return Err(Error::Invalid);
        }
        Ok(ExportResponse {
            release_id: self.release.clone(),
            generated_at: now.into(),
            profiles: records.profiles.values().cloned().collect(),
            contracts: records.snapshots.values().cloned().collect(),
            results: vec![],
        })
    }
    /// Owner-only, single-page printable summary. Reject oversize rather than truncating.
    pub fn export_pdf(&self, s: &Session, now: &str) -> Result<Vec<u8>> {
        let view = self.export(s, now)?;
        let mut lines = vec![format!("ONJEON {} {}", view.release_id, view.generated_at)];
        for p in view.profiles {
            lines.push(format!(
                "{} {} {}",
                p.profile_id,
                p.relation_label,
                p.policy_holdings_status.as_str()
            ));
            for c in view
                .contracts
                .iter()
                .filter(|c| c.person_id == p.profile_id)
            {
                lines.push(format!("{} {}", c.id, c.sales_config_ref.sc_id));
                for component in &c.components {
                    let amount = component
                        .insured_amount_krw
                        .map(|n| n.to_string())
                        .unwrap_or_else(|| "unknown".into());
                    lines.push(format!("{} KRW {}", component.cov_ref, amount));
                }
            }
        }
        pdf(&lines)
    }
}

/// Minimal PDF 1.4 text writer with byte offsets and literal-string escaping.
fn pdf(lines: &[String]) -> Result<Vec<u8>> {
    if lines.len() > 50
        || lines
            .iter()
            .any(|line| line.len() > 90 || !line.bytes().all(|b| matches!(b, 32..=126)))
    {
        return Err(Error::Invalid);
    }
    let mut stream = "BT /F1 10 Tf 30 800 Td 15 TL\n".to_owned();
    for line in lines {
        let escaped = line
            .replace('\\', "\\\\")
            .replace('(', "\\(")
            .replace(')', "\\)");
        writeln!(stream, "({escaped}) Tj T*").unwrap();
    }
    stream.push_str("ET\n");
    let mut out = String::from("%PDF-1.4\n");
    let mut offsets = Vec::new();
    for body in [
        "<< /Type /Catalog /Pages 2 0 R >>".into(),
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>".into(),
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>".into(),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>".into(),
        format!("<< /Length {} >>\nstream\n{stream}endstream",stream.len()),
    ]{
        offsets.push(out.len());
        writeln!(out,"{} 0 obj\n{body}\nendobj",offsets.len()).unwrap();
    }
    let xref = out.len();
    out.push_str("xref\n0 6\n0000000000 65535 f \n");
    for offset in offsets {
        writeln!(out, "{offset:010} 00000 n ").unwrap();
    }
    writeln!(
        out,
        "trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{xref}\n%%EOF"
    )
    .unwrap();
    Ok(out.into_bytes())
}

#[cfg(test)]
pub(crate) fn synthetic_pdf() -> Vec<u8> {
    pdf(&[
        "product=demo".into(),
        "code=alpha".into(),
        "date=2024-08-19".into(),
        "insured_amount_krw=470021".into(),
    ])
    .unwrap()
}
