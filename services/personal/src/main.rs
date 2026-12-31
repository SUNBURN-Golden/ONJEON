//! One isolated synthetic session per process. JSON Lines on a private pipe,
//! no HTTP listener, credential lookup, public cache, logging or network client.
use onjeon_contracts::AppliedEdition;
use onjeon_personal::mapping::Candidate;
use onjeon_personal::{transport::Request, LocalReader, PdfPart, Personal};
use onjeon_twin_runtime::contract_twin::PinnedCoverage;
use serde::Deserialize;
use serde_json::{json, Value};
use std::io::{self, BufRead, Write};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    method: String,
    path: String,
    #[serde(default)]
    body: Value,
    pdf_ascii: Option<String>,
}

fn main() -> io::Result<()> {
    if std::env::args().nth(1).as_deref() != Some("--synthetic") {
        std::process::exit(2)
    }
    let release = "rel:20261001-1";
    let edition = "ted:01BX5ZZKBKACTAV9WEVGEMMVRY";
    let synthetic = Candidate {
        product: "demo".into(),
        code: "alpha".into(),
        link: PinnedCoverage {
            release_id: release.into(),
            sc_id: "sc:01ARZ3NDEKTSV4RRFFQ69G5FAV".into(),
            cov_id: format!("cov:{edition}/art7"),
            edition: AppliedEdition {
                ted_id: edition.into(),
                basis_evidence:
                    "clause:seg:0123456789ab:p12-14:terms:seg-1.0/art7#p12:docproc-text@1.0".into(),
                from: "2024-01-01".into(),
                to: Some("2024-12-31".into()),
            },
        },
    };
    let mut app = Personal::new(release, vec![synthetic]).expect("synthetic release");
    let s = app.create_account().expect("local account");
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let line = line?;
        let data = match serde_json::from_str::<Input>(&line) {
            Ok(input) => {
                let mut password = [];
                let pdf = input.pdf_ascii.as_ref().map(|f| PdfPart {
                    file: f.as_bytes(),
                    password: &mut password,
                });
                let request = Request {
                    method: &input.method,
                    path: &input.path,
                    body: input.body,
                    pdf,
                };
                let reply = app.handle(&s, request, "2026-12-31T00:00:00Z", &LocalReader);
                if input.method == "DELETE" && input.path == "/v1/me/data" && reply.status == 200 {
                    for _ in 0..6 {
                        app.delete_next(&s).expect("local deletion");
                    }
                }
                reply.deliver(&s).expect("same account")
            }
            Err(_) => {
                json!({"status":400,"headers":{"Cache-Control":onjeon_personal::CACHE_CONTROL},"body":{"code":"invalid_request"}})
            }
        };
        serde_json::to_writer(&mut out, &data)?;
        out.write_all(b"\n")?;
        out.flush()?;
    }
    Ok(())
}
