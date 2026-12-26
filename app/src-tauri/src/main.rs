#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod alert;
mod autostart;
mod backend;
mod closing;
mod tray;

use tauri::{AppHandle, Emitter, Manager, Theme, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent};

/// Ends the app that is running, as Quit does: macro-terminal.exe --quit
const QUIT: &str = "--quit";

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
            .background_color((19, 23, 34).into())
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

/// The page itself knows which instrument it was asked for.
#[tauri::command]
async fn open_instrument(app: AppHandle) -> Result<(), String> {
    open_window(&app, "instrument", "Macro Terminal instrument")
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
async fn show_alert(app: AppHandle, title: String, lines: Vec<String>, sound: bool, about: String) -> Result<(), String> {
    let clicked = move || {
        let _ = app.emit_to("main", "alert-clicked", about.as_str());
    };
    alert::show(&title, &lines, sound, clicked).map_err(|e| e.message())
}

#[tauri::command]
fn show_main(app: AppHandle) {
    tray::show_main(&app);
}

#[tauri::command]
fn starts_with_windows() -> bool {
    autostart::is_on()
}

#[tauri::command]
fn set_starts_with_windows(on: bool) -> Result<(), String> {
    autostart::set(on).map_err(|e| e.message())
}

/// Windows needs the icon of the alerts as a file.
fn register_alerts(folder: &std::path::Path) -> Result<(), Box<dyn std::error::Error>> {
    let icon = folder.join("alert.png");
    std::fs::write(&icon, include_bytes!("../icons/128x128.png"))?;
    Ok(alert::register(&icon)?)
}

fn main() {
    tauri::Builder::default()
        .manage(closing::Closing::default())
        // Must be the first plugin. A second start shows the window of the one that runs.
        .plugin(tauri_plugin_single_instance::init(|app, arguments, _| {
            if arguments.iter().any(|a| a == QUIT) {
                closing::quit(app);
            } else if !arguments.iter().any(|a| a == autostart::HIDDEN) {
                tray::show_main(app);
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![backend::backend, open_charts, open_news, open_instrument, open_translation, show_alert, show_main, starts_with_windows, set_starts_with_windows, closing::finish_quit])
        .setup(|app| {
            let log_dir = app.path().app_log_dir()?;
            if std::env::args().any(|a| a == QUIT) {
                std::process::exit(0); // there was nothing to end
            }
            app.manage(backend::start(&log_dir)?);
            autostart::set_once(&log_dir);
            tray::add(app)?;
            if !std::env::args().any(|a| a == autostart::HIDDEN) {
                tray::show_main(app.handle());
            } else {
                tray::hide_main(app.handle());
            }
            if let Err(error) = register_alerts(&log_dir) {
                eprintln!("alerts have no name and icon: {error}");
            }
            Ok(())
        })
        // The X only hides the main window, with a short fade. The app ends with Quit, beside the clock.
        .on_window_event(|window, event| {
            if let (WindowEvent::CloseRequested { api, .. }, "main") = (event, window.label()) {
                api.prevent_close();
                closing::close_to_tray(window.app_handle(), |app| {
                    if let Ok(folder) = app.path().app_log_dir() {
                        tray::explain_once(app, &folder);
                    }
                });
            }
        })
        .run(tauri::generate_context!())
        .expect("Macro Terminal could not start");
}
