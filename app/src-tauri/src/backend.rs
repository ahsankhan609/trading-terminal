//! Starts the Python backend, starts it again if it stops, and tells the UI how to reach it.
//!
//! The backend exits when its stdin closes. Windows closes that pipe when this process
//! ends for any reason, including a crash, so no Python process is ever left behind.

use std::fs::{self, File};
use std::io::{self, Write};
use std::net::TcpListener;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::State;
use uuid::Uuid;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const MOST_FAILURES: u32 = 3; // in a row, until the user has to look at it
const HEALTHY: Duration = Duration::from_secs(120); // after this, a stop is not one "in a row"

#[derive(Clone, Serialize)]
pub struct Endpoint {
    url: String,
    token: String,
}

pub struct Backend {
    endpoint: Endpoint,
    failure: Arc<Mutex<Option<String>>>, // why it does not run, when it was given up
}

/// The app runs from this project's folder on this laptop, so the path is fixed at build time.
fn backend_dir() -> PathBuf {
    let project = Path::new(env!("CARGO_MANIFEST_DIR")).ancestors().nth(2);
    project.expect("app/src-tauri is two levels deep").join("backend")
}

pub fn start(log_dir: &Path) -> io::Result<Backend> {
    fs::create_dir_all(log_dir)?;
    let port = TcpListener::bind("127.0.0.1:0")?.local_addr()?.port();
    let endpoint = Endpoint {
        url: format!("http://127.0.0.1:{port}"),
        token: format!("{}{}", Uuid::new_v4().simple(), Uuid::new_v4().simple()),
    };
    let failure = Arc::new(Mutex::new(None));
    let (token, log, shared) = (endpoint.token.clone(), log_dir.join("backend.log"), failure.clone());
    thread::spawn(move || {
        let message = keep_running(port, &token, &log);
        *shared.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) = Some(message);
    });
    Ok(Backend { endpoint, failure })
}

/// Returns only when it cannot go on, with the reason.
fn keep_running(port: u16, token: &str, log: &Path) -> String {
    let python = backend_dir().join(r".venv\Scripts\python.exe");
    let mut failures = 0;
    loop {
        // Installs what is missing, in the versions of uv.lock. It takes a moment if nothing is.
        // After a failure everything is installed again, because a file may be damaged.
        let folder = log.parent().unwrap_or(log);
        if failures > 0 {
            match restore_files() {
                Ok(0) => {}
                Ok(count) => note(folder, "warning", &format!("{count} missing files of the program were brought back")),
                Err(error) => note(folder, "warning", &format!("Missing files were not brought back: {error}")),
            }
        }
        let checking = Instant::now();
        let repaired = install_packages(failures > 0);
        note(folder, "info", &format!("The packages were checked in {:.1} seconds", checking.elapsed().as_secs_f32()));
        if !python.exists() {
            return "The Python packages are missing and could not be installed. Check the internet connection, or run scripts\\setup.ps1.".into();
        }
        if let Err(error) = repaired {
            note(folder, "warning", &format!("The packages were not checked: {error}"));
        }
        let started = Instant::now();
        if let Err(error) = run(&python, port, token, log) {
            return format!("The backend could not start: {error}");
        }
        note(folder, "error", &format!("The backend stopped after {} seconds", started.elapsed().as_secs()));
        failures = if started.elapsed() > HEALTHY { 1 } else { failures + 1 };
        if failures >= MOST_FAILURES {
            return format!("The backend stopped {failures} times. Details are in {}", log.display());
        }
        // The log of a run that failed is kept, because the next run writes a new one.
        let _ = fs::copy(log, log.with_file_name("backend-failed.log"));
        thread::sleep(Duration::from_secs(2));
    }
}

/// A line for the log in the database. The backend reads this file when it has a connection.
fn note(folder: &Path, level: &str, message: &str) {
    let at = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs_f64();
    let line = serde_json::json!({ "at": at, "level": level, "area": "app", "message": message });
    let file = File::options().create(true).append(true).open(folder.join("waiting-shell.jsonl"));
    let _ = file.and_then(|mut file| writeln!(file, "{line}"));
}

/// Brings back files of the program that were deleted, from Git's own copy in this folder.
/// Files that were only changed are left alone.
fn restore_files() -> io::Result<usize> {
    let git = |arguments: &[&str]| {
        Command::new("git")
            .args(arguments)
            .current_dir(backend_dir())
            .stdin(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW)
            .output()
    };
    let listed = git(&["ls-files", "--deleted", "-z", "--", ".", ":/docker-compose.yml"])?;
    let text = String::from_utf8_lossy(&listed.stdout).into_owned();
    let missing: Vec<&str> = text.split('\0').filter(|name| !name.is_empty()).collect();
    if missing.is_empty() {
        return Ok(0);
    }
    let restored = git(&[&["checkout", "--quiet", "--"], missing.as_slice()].concat())?;
    if restored.status.success() { Ok(missing.len()) } else { Err(io::Error::other("git checkout failed")) }
}

fn install_packages(again: bool) -> io::Result<()> {
    let mut uv = Command::new("uv");
    // --inexact keeps the tools for tests, which the app itself does not need.
    uv.args(["sync", "--frozen", "--inexact", "--no-dev"]);
    if again {
        uv.arg("--reinstall");
    }
    let status = uv
        .current_dir(backend_dir())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW)
        .status()?;
    if status.success() { Ok(()) } else { Err(io::Error::other(format!("uv: {status}"))) }
}

/// Runs it until it stops.
fn run(python: &Path, port: u16, token: &str, log: &Path) -> io::Result<()> {
    let log_file = File::create(log)?;
    let mut child = Command::new(python)
        .args(["-m", "macro_terminal"])
        .current_dir(backend_dir())
        .env("MT_API_PORT", port.to_string())
        .env("MT_API_TOKEN", token)
        .env("MT_PARENT_WATCH", "1")
        .env("MT_DOCKER", "1")
        .env("MT_LOG_FOLDER", log.parent().unwrap_or(log))
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(log_file.try_clone()?)
        .stderr(log_file)
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()?;
    let pipe = child.stdin.take(); // wait() would close it, and with it the backend
    let status = child.wait();
    drop(pipe);
    status.map(|_| ())
}

#[tauri::command]
pub fn backend(state: State<'_, Backend>) -> Result<Endpoint, String> {
    match &*state.failure.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) {
        Some(message) => Err(message.clone()),
        None => Ok(state.endpoint.clone()),
    }
}
