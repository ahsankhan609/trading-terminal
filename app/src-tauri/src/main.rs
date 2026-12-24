#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;

use tauri::{AppHandle, Manager, Theme, WebviewUrl, WebviewWindowBuilder, WindowEvent};

/// One window for each instrument. `name` is the symbol as it is written in a URL.
/// It is async because creating a window in a normal command locks up on Windows.
#[tauri::command]
async fn open_chart(app: AppHandle, symbol: String, name: String) -> Result<(), String> {
    let id: String = name.chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect();
    let label = format!("chart-{id}");
    let shown = if let Some(window) = app.get_webview_window(&label) {
        window.unminimize().and_then(|()| window.set_focus())
    } else {
        WebviewWindowBuilder::new(&app, label, WebviewUrl::App(format!("index.html?chart={name}").into()))
            .title(format!("{symbol} chart"))
            .inner_size(1200.0, 760.0)
            .min_inner_size(640.0, 400.0)
            .theme(Some(Theme::Dark))
            .background_color((0, 0, 0).into())
            .build()
            .map(|_| ())
    };
    shown.map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![backend::backend, open_chart])
        .setup(|app| {
            let log_dir = app.path().app_log_dir()?;
            app.manage(backend::start(&log_dir));
            Ok(())
        })
        // Closing the main window closes the charts too, and with them the backend and MetaTrader 5.
        .on_window_event(|window, event| {
            if window.label() == "main" && matches!(event, WindowEvent::Destroyed) {
                window.app_handle().exit(0);
            }
        })
        .run(tauri::generate_context!())
        .expect("Macro Terminal could not start");
}
