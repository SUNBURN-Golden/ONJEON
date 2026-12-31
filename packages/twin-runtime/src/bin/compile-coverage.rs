use onjeon_twin_runtime::compiler::compile;
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let e = serde_json::from_reader(std::io::stdin().lock())?;
    let release = std::env::args().nth(1).ok_or("release ID required")?;
    serde_json::to_writer(std::io::stdout(), &compile(&e, &release)?)?;
    Ok(())
}
