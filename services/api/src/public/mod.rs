pub mod comparisons;
pub mod coverage_status;
mod coverages;
pub(crate) mod error_reports;
mod evidence;
mod need;
mod scenarios;

use serde_json::{json, Value};
fn amount(krw: i64, source: &str) -> Value {
    json!({"display_status":"confirmed","krw":krw,"source":source,"evidence_kind":"terms","applicability":"applies"})
}
