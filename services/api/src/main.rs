//! Loopback-only Axum listener for an immutable mock release.
use axum::{
    body::Bytes,
    extract::{rejection::BytesRejection, DefaultBodyLimit, State},
    http::{header, HeaderValue, Method, StatusCode, Uri},
    response::{IntoResponse, Response},
    Json, Router,
};
use onjeon_api::Api;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::sync::{Arc, Mutex};

async fn serve(
    State(api): State<Arc<Mutex<Api>>>,
    method: Method,
    uri: Uri,
    bytes: Result<Bytes, BytesRejection>,
) -> Response {
    let path = percent_encoding::percent_decode_str(uri.path()).decode_utf8();
    let body = match bytes {
        Ok(bytes) if bytes.is_empty() => Ok(Value::Null),
        Ok(bytes) => serde_json::from_slice(&bytes).map_err(|_| 400u16),
        Err(rejection) => Err(rejection.status().as_u16()),
    };
    let mut api = api.lock().expect("API state");
    let (status, value, etag) = match (path, body) {
        (Ok(path), Ok(body)) => {
            let (code, result) = api.handle(method.as_str(), &path, body);
            let tag = (method == Method::GET
                && code == 200
                && (path.starts_with("/v1/coverages/") || path.starts_with("/v1/evidence/")))
            .then(|| {
                let key = api.cache_key(&path, uri.query().unwrap_or("test-fixed"));
                format!("\"{:x}\"", Sha256::digest(format!("{key}|{result}")))
            });
            (code, result, tag)
        }
        (_, body) => {
            let (code, result) = onjeon_api::error(body.err().unwrap_or(400));
            (code, result, None)
        }
    };
    let mut response = (StatusCode::from_u16(status).unwrap(), Json(value)).into_response();
    let cache = if let Some(tag) = etag {
        response
            .headers_mut()
            .insert(header::ETAG, HeaderValue::from_str(&tag).unwrap());
        "private, max-age=0, must-revalidate"
    } else {
        "no-store"
    };
    response
        .headers_mut()
        .insert(header::CACHE_CONTROL, HeaderValue::from_static(cache));
    response
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let file = args.next().ok_or("expected test snapshot")?;
    let mut api = Api::test(serde_json::from_reader(std::fs::File::open(file)?)?)?;
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--held-review" => {
                let file = args.next().ok_or("missing hold audit")?;
                let audit: Value = serde_json::from_reader(std::fs::File::open(file)?)?;
                api.apply_hold(&audit)?;
            }
            "--no-quote" => api.show_quote = false,
            _ => return Err("unknown flag".into()),
        }
    }
    let app = Router::new()
        .fallback(serve)
        .layer(DefaultBodyLimit::max(65536))
        .with_state(Arc::new(Mutex::new(api)));
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(async {
            let listener = tokio::net::TcpListener::bind(("127.0.0.1", 0)).await?;
            println!("http://{}", listener.local_addr()?);
            axum::serve(listener, app).await
        })?;
    Ok(())
}
