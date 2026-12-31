//! Compare the accepted candidate to the serialized release rule, before promotion.
use onjeon_rules_engine::Rule;
use onjeon_twin_runtime::shadow::shadow_compare;
use serde_json::{json, Value};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let [before, after]: [Value; 2] = serde_json::from_reader(std::io::stdin().lock())?;
    let inputs = [
        json!({}),
        json!({"accident":false}),
        json!({"accident":true}),
        json!({"accident":true,"excluded":false}),
        json!({"accident":true,"excluded":true}),
    ];
    let report = shadow_compare(
        &Rule::from_json(&before)?,
        &Rule::from_json(&after)?,
        &inputs,
    )?;
    serde_json::to_writer(std::io::stdout(), &report)?;
    Ok(())
}
