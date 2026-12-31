//! Required disposable PostgreSQL instance. There is no external database fallback.
use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};

pub struct Cluster {
    process: Child,
    socket: String,
}

impl Cluster {
    pub fn start() -> Self {
        let mut cmd = Command::new("bash");
        cmd.current_dir(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../knowledge"))
            .args(["test.sh", "--fixture"])
            .env_clear()
            .env("PATH", std::env::var_os("PATH").expect("PATH is required"))
            .env("LC_ALL", "C.UTF-8")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped());
        if let Some(bin) = std::env::var_os("ONJEON_PG_BIN") {
            cmd.env("ONJEON_PG_BIN", bin);
        }
        let mut cluster = Self {
            process: cmd.spawn().expect("cannot start disposable PostgreSQL"),
            socket: String::new(),
        };
        let pipe = cluster.process.stdout.take().unwrap();
        let mut ready = String::new();
        BufReader::new(pipe).read_line(&mut ready).unwrap();
        let socket = ready.strip_suffix('\n').expect("PostgreSQL was not ready");
        let suffix = socket.strip_prefix("/tmp/onjeon-kn04.").unwrap();
        assert_eq!(suffix.len(), 10);
        assert!(suffix.bytes().all(|b| b.is_ascii_alphanumeric()));
        cluster.socket = socket.to_owned();
        cluster
    }

    pub fn connection(&self) -> String {
        format!(
            "host={} port=5432 user=postgres dbname=knowledge_fixture_only connect_timeout=10",
            self.socket
        )
    }
}

impl Drop for Cluster {
    fn drop(&mut self) {
        drop(self.process.stdin.take());
        let status = self.process.wait();
        if !std::thread::panicking() {
            assert!(status.expect("fixture wait failed").success());
        }
    }
}
