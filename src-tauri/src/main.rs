#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::{Deserialize, Serialize};
use std::{collections::HashMap, fs, io::Write, os::windows::process::CommandExt, path::{Path, PathBuf}, process::{Child, Command, Stdio}, sync::{Mutex, atomic::{AtomicBool, Ordering}}, time::{Duration, Instant}};
use tauri::{Manager, State};

#[derive(Deserialize)]
struct RuntimeConfig { python: PathBuf }

#[derive(Clone, Serialize)]
struct BackendStatus { phase: String, base_url: Option<String>, error: Option<String>, log_path: String }
struct Backend { child: Option<Child>, endpoint: PathBuf, stop_file: PathBuf, status: BackendStatus }
struct Desktop { backend: Mutex<Backend>, grants: Mutex<HashMap<String, PathBuf>>, closing: AtomicBool, busy: AtomicBool, started: Instant, root: PathBuf, directory: PathBuf }

fn repo_root() -> PathBuf {
    if let Some(path) = std::env::var_os("MIRIA_DESKTOP_ROOT") { return path.into(); }
    let executable = std::env::current_exe().unwrap();
    // Portable distributions place runtime.local.json beside the executable.
    if executable.parent().unwrap().join("runtime.local.json").exists() { return executable.parent().unwrap().into(); }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).parent().unwrap().into()
}

fn pending_backend(session: &PathBuf) -> Backend {
    let endpoint = session.join("endpoint.json");
    let stop_file = session.join("stop");
    let log = session.join("backend.log");
    Backend { child: None, endpoint, stop_file,
        status: BackendStatus { phase: "idle".into(), base_url: None, error: None, log_path: log.to_string_lossy().into() } }
}

#[tauri::command]
fn launch_backend(state: State<Desktop>) {
    let root = &state.root;
    let directory = &state.directory;
    let mut backend = state.backend.lock().unwrap();
    if backend.status.phase != "idle" || state.closing.load(Ordering::Relaxed) { return; }
    backend.status.phase = "starting".into();
    let result = (|| -> Result<Child, String> {
        let config: RuntimeConfig = serde_json::from_slice(&fs::read(root.join("runtime.local.json"))
            .map_err(|_| "Python is not configured. Run scripts/setup-runtime.ps1, then reopen MEMS Camera Controller.".to_string())?).map_err(|e| e.to_string())?;
        let python = if config.python.is_absolute() { config.python } else { root.join(config.python) };
        if !python.is_file() { return Err(format!("Python was not found: {}", python.display())); }
        let stdout = fs::File::create(&backend.status.log_path).map_err(|e| e.to_string())?;
        let stderr = stdout.try_clone().map_err(|e| e.to_string())?;
        let mut command = Command::new(python);
        command.arg("-u").arg(root.join("desktop/runner.py"))
            .arg("--endpoint").arg(&backend.endpoint).arg("--stop-file").arg(&backend.stop_file)
            .arg("--parent-pid").arg(std::process::id().to_string())
            .env("MIRIA_DESKTOP_TOKEN", uuid::Uuid::new_v4().to_string())
            .env("MIRIA_DESKTOP_DATA", directory)
            .env("PYTHONUTF8", "1")
            .current_dir(root).stdin(Stdio::null()).stdout(stdout).stderr(stderr);
        #[cfg(windows)] { use std::os::windows::process::CommandExt; command.creation_flags(0x08000000); }
        command.spawn().map_err(|e| e.to_string())
    })();
    match result { Ok(child) => backend.child = Some(child), Err(error) => { backend.status.phase = "error".into(); backend.status.error = Some(error); } }
}

#[tauri::command]
fn backend_status(state: State<Desktop>) -> BackendStatus {
    let mut backend = state.backend.lock().unwrap();
    if let Some(child) = backend.child.as_mut() {
        if let Ok(Some(code)) = child.try_wait() {
            backend.status.phase = "error".into();
            backend.status.error = Some(format!("Python stopped ({code}). Open the log for details."));
            backend.status.base_url = None;
            backend.child = None;
        } else if let Ok(data) = fs::read(&backend.endpoint) {
            if let Ok(value) = serde_json::from_slice::<serde_json::Value>(&data) {
                backend.status.base_url = value["base_url"].as_str().map(String::from);
                backend.status.phase = "running".into();
            }
        }
    }
    backend.status.clone()
}

fn stop_backend(state: &Desktop) {
    let mut backend = state.backend.lock().unwrap();
    let _ = fs::write(&backend.stop_file, b"stop");
    if let Some(mut child) = backend.child.take() {
        let deadline = Instant::now() + Duration::from_secs(12);
        loop {
            if matches!(child.try_wait(), Ok(Some(_))) { break; }
            if Instant::now() >= deadline { let _ = child.kill(); let _ = child.wait(); break; }
            std::thread::sleep(Duration::from_millis(100));
        }
    }
}

#[tauri::command]
fn set_activity(busy: bool, state: State<Desktop>) { state.busy.store(busy, Ordering::Relaxed); }

#[tauri::command]
fn startup_phase(phase: String, state: State<Desktop>) -> Result<(), String> {
    if !["first_paint", "api_ready", "controls_mounted"].contains(&phase.as_str()) { return Err("Unknown startup phase".into()); }
    let backend = state.backend.lock().unwrap();
    let path = backend.endpoint.with_file_name("startup.jsonl");
    let mut file = fs::OpenOptions::new().append(true).create(true).open(path).map_err(|e| e.to_string())?;
    writeln!(file, "{}", serde_json::json!({"phase": phase, "elapsed_ms": state.started.elapsed().as_millis()})).map_err(|e| e.to_string())
}

#[tauri::command]
fn open_backend_log(state: State<Desktop>) -> Result<(), String> {
    Command::new("notepad.exe").arg(&state.backend.lock().unwrap().status.log_path).spawn().map(|_| ()).map_err(|e| e.to_string())
}

// A fixed address: the page cannot ask Windows to open anything else.
#[tauri::command]
fn open_website() -> Result<(), String> {
    Command::new("rundll32.exe").args(["url.dll,FileProtocolHandler", "https://kahald.com"]).spawn().map(|_| ()).map_err(|e| e.to_string())
}

#[derive(Serialize)]
struct FileGrant { id: String, name: String, path: String, directory: bool }
fn grant(path: PathBuf, state: &Desktop) -> FileGrant {
    let id = uuid::Uuid::new_v4().to_string();
    let result = FileGrant { id: id.clone(), name: path.file_name().unwrap_or_default().to_string_lossy().into(), path: path.to_string_lossy().into(), directory: path.is_dir() };
    state.grants.lock().unwrap().insert(id, path); result
}

#[tauri::command]
async fn pick_path(directory: bool, suggested_name: Option<String>, app: tauri::AppHandle) -> Result<Option<FileGrant>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let dialog = rfd::FileDialog::new();
        let path = if directory { dialog.pick_folder() } else { dialog.set_file_name(suggested_name.unwrap_or_default()).save_file() };
        Ok(path.map(|p| grant(p, &app.state::<Desktop>())))
    }).await.map_err(|e| e.to_string())?
}

fn granted(state: &Desktop, id: &str) -> Result<PathBuf, String> {
    state.grants.lock().unwrap().get(id).cloned().ok_or_else(|| "File access was not selected by the user".into())
}
fn safe_child(parent: PathBuf, name: &str) -> Result<PathBuf, String> {
    if name.is_empty() || name == "." || name == ".." || name.contains(['/', '\\', ':']) { return Err("Invalid file name".into()); }
    let path = parent.join(name);
    if path.exists() && fs::symlink_metadata(&path).map_err(|e| e.to_string())?.file_type().is_symlink() { return Err("Symbolic links are not supported".into()); }
    Ok(path)
}

#[tauri::command]
fn child_file(id: String, name: String, state: State<Desktop>) -> Result<FileGrant, String> {
    let parent = granted(&state, &id)?;
    if !parent.is_dir() { return Err("Not a directory".into()); }
    Ok(grant(safe_child(parent, &name)?, &state))
}

#[tauri::command]
fn write_file(request: tauri::ipc::Request<'_>, state: State<Desktop>) -> Result<(), String> {
    let id = request.headers().get("x-file-grant").and_then(|h| h.to_str().ok()).ok_or("Missing file grant")?;
    let path = granted(&state, id)?;
    let tauri::ipc::InvokeBody::Raw(bytes) = request.body() else { return Err("Expected binary data".into()); };
    fs::write(path, bytes).map_err(|e| e.to_string())
}

/// Copying is only needed when the chosen folder is on another drive.
fn move_file(source: &Path, target: &Path) -> Result<(), String> {
    if fs::rename(source, target).is_ok() { return Ok(()); }
    fs::copy(source, target).map_err(|e| e.to_string())?;
    fs::remove_file(source).map_err(|e| e.to_string())
}

/// Moves a finished recording to the path the user chose, without loading it into memory.
#[tauri::command]
async fn save_recording(id: String, recording: String, app: tauri::AppHandle) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || {
        let state = app.state::<Desktop>();
        let target = granted(&state, &id)?;
        move_file(&safe_child(state.directory.join("recordings"), &recording)?, &target)
    }).await.map_err(|e| e.to_string())?
}

/// Explorer parses its own command line, so the path is quoted here and not by Rust.
fn explorer_argument(path: &Path) -> Result<String, String> {
    if path.is_file() { return Ok(format!("/select,\"{}\"", path.display())); }
    // The file was moved or deleted: its folder is still the useful place to open.
    let folder = if path.is_dir() { path } else { path.parent().filter(|p| p.is_dir()).ok_or("The folder no longer exists")? };
    let text = folder.display().to_string();
    // A drive root ends in a backslash, which would escape the closing quote.
    Ok(if text.ends_with('\\') { text } else { format!("\"{text}\"") })
}

/// Only opens locations the user chose in a save dialog.
#[tauri::command]
fn open_folder(id: String, state: State<Desktop>) -> Result<(), String> {
    let argument = explorer_argument(&granted(&state, &id)?)?;
    Command::new("explorer.exe").raw_arg(argument).spawn().map(|_| ()).map_err(|e| e.to_string())
}

fn main() {
    let started = Instant::now();
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") { let _ = window.unminimize(); let _ = window.set_focus(); }
        }))
        .setup(move |app| {
            let root = repo_root();
            let directory = app.path().app_local_data_dir()?;
            let session = directory.join("sessions").join(uuid::Uuid::new_v4().to_string());
            fs::create_dir_all(&session)?;
            // The first painted React frame explicitly starts Python, so imports
            // cannot compete with the WebView's initial render.
            app.manage(Desktop { backend: Mutex::new(pending_backend(&session)), grants: Mutex::new(HashMap::new()), closing: AtomicBool::new(false), busy: AtomicBool::new(false), started, root, directory });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![launch_backend, backend_status, set_activity, startup_phase, open_backend_log, open_website, pick_path, child_file, write_file, save_recording, open_folder])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let app = window.app_handle().clone();
                let state = app.state::<Desktop>();
                if state.closing.swap(true, Ordering::SeqCst) { return; }
                tauri::async_runtime::spawn_blocking(move || {
                    let state = app.state::<Desktop>();
                    if state.busy.load(Ordering::Relaxed) && rfd::MessageDialog::new()
                        .set_title("Close MEMS Camera Controller?").set_description("A task is running. Closing the application will stop motion and capture. Unsaved videos remain in the application data folder.")
                        .set_buttons(rfd::MessageButtons::YesNo).show() != rfd::MessageDialogResult::Yes {
                        state.closing.store(false, Ordering::SeqCst); return;
                    }
                    if let Some(window) = app.get_webview_window("main") {
                        let _ = window.eval("window.dispatchEvent(new Event('miria-closing'))");
                    }
                    // Let React dispose SSE/MJPEG connections before Uvicorn drains.
                    std::thread::sleep(Duration::from_millis(150));
                    stop_backend(&state); app.exit(0);
                });
            }
        })
        .run(tauri::generate_context!()).expect("MEMS Camera Controller failed");
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn filenames_cannot_escape_selected_directory() {
        for name in ["", "..", "../secret", "a/b", "a\\b", "C:secret"] { assert!(safe_child(PathBuf::from("data"), name).is_err()); }
        assert_eq!(safe_child(PathBuf::from("data"), "img_0001.png").unwrap(), PathBuf::from("data/img_0001.png"));
    }
    #[test] fn explorer_selects_files_and_falls_back_to_the_folder() {
        let directory = std::env::temp_dir().join(format!("ảnh, {}", uuid::Uuid::new_v4()));
        fs::create_dir_all(&directory).unwrap();
        let file = directory.join("a b.png");
        assert_eq!(explorer_argument(&file).unwrap(), format!("\"{}\"", directory.display()));
        fs::write(&file, b"png").unwrap();
        assert_eq!(explorer_argument(&file).unwrap(), format!("/select,\"{}\"", file.display()));
        assert_eq!(explorer_argument(&directory).unwrap(), format!("\"{}\"", directory.display()));
        assert!(!explorer_argument(Path::new("C:\\")).unwrap().contains('"'));
        fs::remove_dir_all(&directory).unwrap();
        assert!(explorer_argument(&file).is_err());
    }
    #[test] fn moving_a_recording_replaces_the_target_and_keeps_the_source_on_failure() {
        let directory = std::env::temp_dir().join(uuid::Uuid::new_v4().to_string());
        fs::create_dir_all(&directory).unwrap();
        let (source, target) = (directory.join("a.mp4"), directory.join("b.mp4"));
        fs::write(&source, b"video").unwrap();
        assert!(move_file(&source, &directory.join("missing/b.mp4")).is_err());
        assert!(source.exists());
        fs::write(&target, b"old").unwrap();
        move_file(&source, &target).unwrap();
        assert_eq!(fs::read(&target).unwrap(), b"video");
        assert!(!source.exists());
        fs::remove_dir_all(directory).unwrap();
    }
}
