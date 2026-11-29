// AfyaScribe desktop shell (Tauri v2).
//
// What it does:
//   1. If the AfyaScribe Python backend is not already running on port 5000,
//      start it (backend/.venv/Scripts/python.exe run.py) with no console window.
//   2. Open a native window showing http://localhost:5000.
//   3. Stop the backend again when the window closes.
//
// Microphone capture in the window goes through Microsoft WebView2, which uses the
// Windows audio stack (WASAPI). Speech-to-text runs in the local Python backend
// (faster-whisper), so audio never leaves the computer.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Duration;

use tauri::Manager;

struct Backend(Mutex<Option<Child>>);

fn backend_running() -> bool {
    let addr: SocketAddr = "127.0.0.1:5000".parse().expect("valid address");
    TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok()
}

/// Find the folder that contains backend/run.py (works for `tauri dev` and for an installed app
/// placed next to the backend folder).
fn find_backend_dir() -> Option<PathBuf> {
    let mut candidates = vec![PathBuf::from("../backend"), PathBuf::from("backend")];
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("backend"));
            candidates.push(dir.join("..").join("backend"));
            candidates.push(dir.join("..").join("..").join("..").join("backend"));
        }
    }
    candidates.into_iter().find(|p| p.join("run.py").exists())
}

fn start_backend() -> Option<Child> {
    if backend_running() {
        return None; // already started from VS Code / start-afyascribe.bat
    }
    let dir = find_backend_dir()?;
    let venv_python = dir.join(".venv").join("Scripts").join("python.exe");
    let python = if venv_python.exists() { venv_python } else { PathBuf::from("python") };

    let mut cmd = Command::new(python);
    cmd.arg("run.py").current_dir(&dir);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    let child = cmd.spawn().ok()?;

    // Wait up to 30 seconds for Flask to start listening.
    for _ in 0..60 {
        if backend_running() {
            break;
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    Some(child)
}

fn main() {
    let child = start_backend();

    let app = tauri::Builder::default()
        .manage(Backend(Mutex::new(child)))
        .build(tauri::generate_context!())
        .expect("error while building AfyaScribe");

    app.run(|app_handle, event| {
        if let tauri::RunEvent::Exit = event {
            let state = app_handle.state::<Backend>();
            let mut guard = state.0.lock().unwrap();
            if let Some(mut c) = guard.take() {
                let _ = c.kill();
            }
        }
    });
}
