#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;

use tauri::Manager;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![backend::backend])
        .setup(|app| {
            let log_dir = app.path().app_log_dir()?;
            app.manage(backend::start(&log_dir));
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Macro Terminal could not start");
}
