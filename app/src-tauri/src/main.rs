#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod alert;
mod backend;

use tauri::{AppHandle, Emitter, Manager, Theme, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent};

/// Shows a window of its own, and makes it if it is not there yet. Its page is index.html?name.
fn open_window(app: &AppHandle, name: &str, title: &str) -> Result<(), String> {
    let shown = if let Some(window) = app.get_webview_window(name) {
        window.unminimize().and_then(|()| window.set_focus())
    } else {
        WebviewWindowBuilder::new(app, name, WebviewUrl::App(format!("index.html?{name}").into()))
            .title(title)
            .inner_size(1200.0, 760.0)
            .min_inner_size(640.0, 400.0)
            .theme(Some(Theme::Dark))
            .background_color((0, 0, 0).into())
            .disable_drag_drop_handler() // it is for files, and would stop the tabs from being dragged
            .build()
            .map(|_| ())
    };
    shown.map_err(|e| e.to_string())
}

/// The page itself knows which tabs it has.
/// It is async because creating a window in a normal command locks up on Windows.
#[tauri::command]
async fn open_charts(app: AppHandle) -> Result<(), String> {
    open_window(&app, "charts", "Macro Terminal charts")
}

/// The page itself knows which item it was asked for.
#[tauri::command]
async fn open_news(app: AppHandle) -> Result<(), String> {
    open_window(&app, "news", "Macro Terminal news")
}

/// Shows Google Translate with this text in it. The page comes from the internet, so its window has
/// no capability: Tauri refuses every command from it. Links to other sites do not open there.
#[tauri::command]
async fn open_translation(app: AppHandle, text: String, to: String) -> Result<(), String> {
    let query = [("sl", "auto"), ("tl", to.as_str()), ("op", "translate"), ("text", text.as_str())];
    let url = Url::parse_with_params("https://translate.google.com/", query).map_err(|e| e.to_string())?;
    let shown = if let Some(window) = app.get_webview_window("translate") {
        window.navigate(url).and_then(|()| window.unminimize()).and_then(|()| window.set_focus())
    } else {
        WebviewWindowBuilder::new(&app, "translate", WebviewUrl::External(url))
            .title("Google Translate")
            .inner_size(1100.0, 760.0)
            .min_inner_size(480.0, 400.0)
            .on_navigation(|to| {
                let host = to.host_str().unwrap_or_default();
                to.scheme() == "https" && (host == "google.com" || host.ends_with(".google.com"))
            })
            .build()
            .map(|_| ())
    };
    shown.map_err(|e| e.to_string())
}

/// Lets Windows show urgent news. A click tells the main window which item it was,
/// or none for a test.
#[tauri::command]
async fn show_alert(app: AppHandle, title: String, lines: Vec<String>, sound: bool, id: Option<i64>) -> Result<(), String> {
    let clicked = move || {
        let _ = app.emit_to("main", "alert-clicked", id);
    };
    alert::show(&title, &lines, sound, clicked).map_err(|e| e.message())
}

/// Windows needs the icon of the alerts as a file.
fn register_alerts(folder: &std::path::Path) -> Result<(), Box<dyn std::error::Error>> {
    let icon = folder.join("alert.png");
    std::fs::write(&icon, include_bytes!("../icons/128x128.png"))?;
    Ok(alert::register(&icon)?)
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![backend::backend, open_charts, open_news, open_translation, show_alert])
        .setup(|app| {
            let log_dir = app.path().app_log_dir()?;
            app.manage(backend::start(&log_dir));
            if let Err(error) = register_alerts(&log_dir) {
                eprintln!("alerts have no name and icon: {error}");
            }
            Ok(())
        })
        // Closing the main window closes the others too, and with them the backend and MetaTrader 5.
        .on_window_event(|window, event| {
            if window.label() == "main" && matches!(event, WindowEvent::Destroyed) {
                window.app_handle().exit(0);
            }
        })
        .run(tauri::generate_context!())
        .expect("Macro Terminal could not start");
}
