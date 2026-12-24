//! Starts the Python backend and tells the UI how to reach it.
//!
//! The backend exits when its stdin closes. Windows closes that pipe when this process
//! ends for any reason, including a crash, so no Python process is ever left behind.

use std::fs::{self, File};
use std::io;
use std::net::TcpListener;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use serde::Serialize;
use tauri::State;
use uuid::Uuid;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Clone, Serialize)]
pub struct Endpoint {
    url: String,
    token: String,
}

struct Running {
    child: Child, // also keeps the stdin pipe open
    endpoint: Endpoint,
    log: PathBuf,
}

pub struct Backend(Mutex<Result<Running, String>>);

/// The app runs from this project's folder on this laptop, so the path is fixed at build time.
fn backend_dir() -> PathBuf {
    let project = Path::new(env!("CARGO_MANIFEST_DIR")).ancestors().nth(2);
    project.expect("app/src-tauri is two levels deep").join("backend")
}

pub fn start(log_dir: &Path) -> Backend {
    let python = backend_dir().join(r".venv\Scripts\python.exe");
    let result = if python.exists() {
        spawn(&python, log_dir).map_err(|e| format!("The backend could not start: {e}"))
    } else {
        Err("The backend is not set up. Run scripts\\setup.ps1, then reopen the app.".into())
    };
    Backend(Mutex::new(result))
}

fn spawn(python: &Path, log_dir: &Path) -> io::Result<Running> {
    fs::create_dir_all(log_dir)?;
    let log = log_dir.join("backend.log");
    let log_file = File::create(&log)?;

    let port = TcpListener::bind("127.0.0.1:0")?.local_addr()?.port();
    let token = format!("{}{}", Uuid::new_v4().simple(), Uuid::new_v4().simple());

    let child = Command::new(python)
        .args(["-m", "macro_terminal"])
        .current_dir(backend_dir())
        .env("MT_API_PORT", port.to_string())
        .env("MT_API_TOKEN", &token)
        .env("MT_PARENT_WATCH", "1")
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(log_file.try_clone()?)
        .stderr(log_file)
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()?;

    let url = format!("http://127.0.0.1:{port}");
    Ok(Running { child, endpoint: Endpoint { url, token }, log })
}

#[tauri::command]
pub fn backend(state: State<'_, Backend>) -> Result<Endpoint, String> {
    let mut guard = state.0.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    let running = guard.as_mut().map_err(|message| message.clone())?;
    match running.child.try_wait() {
        Ok(None) => Ok(running.endpoint.clone()),
        _ => Err(format!(
            "The backend stopped. Reopen the app. Details are in {}",
            running.log.display()
        )),
    }
}
