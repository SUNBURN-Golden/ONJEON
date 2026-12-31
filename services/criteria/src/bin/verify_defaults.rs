//! Strict T-KN-13 delivery gate, independent from the offline unit tests.
use onjeon_criteria::defaults::{load_dir, Result};
use std::path::Path;

fn main() -> Result<()> {
    let repo = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let store = load_dir(
        &repo.join("data/criteria/defaults/candidates"),
        &repo.join("var/criteria-defaults/raw-assets"),
    )?;
    println!(
        "{} verified candidate editions, {} applied",
        store.versions().count(),
        store.for_service().count()
    );
    Ok(())
}
