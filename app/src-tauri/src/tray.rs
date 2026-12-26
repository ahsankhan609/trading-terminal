//! The icon beside the clock. The app goes on there when its window is closed.

use std::path::Path;

use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{App, AppHandle, Manager};

use crate::alert;
use crate::closing::{self, Closing};

pub fn show_main(app: &AppHandle) {
    app.state::<Closing>().shown_again();
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.as_ref().show();
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

/// Its page is hidden too. Without that it goes on drawing, which takes a third of a processor core.
pub fn hide_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.hide();
        let _ = window.as_ref().hide();
    }
}

pub fn add(app: &App) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open Macro Terminal", true, None::<&str>)?;
    let quit_item = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let mut icon = TrayIconBuilder::with_id("main")
        .tooltip("Macro Terminal")
        .menu(&Menu::with_items(app, &[&open, &quit_item])?)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => show_main(app),
            // Everything closes with this process: the other windows, the backend, MetaTrader 5,
            // and Docker if it was started for the app.
            "quit" => closing::quit(app),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_main(tray.app_handle());
            }
        });
    if let Some(image) = app.default_window_icon() {
        icon = icon.icon(image.clone());
    }
    icon.build(app)?;
    Ok(())
}

/// The first time, Windows says where the app went.
pub fn explain_once(app: &AppHandle, folder: &Path) {
    let told = folder.join("told-about-the-icon");
    if told.exists() {
        return;
    }
    let lines = ["News and prices go on in the background.", "To end it: right click on its icon beside the clock, then Quit."].map(String::from);
    let handle = app.clone();
    let clicked = move || show_main(&handle);
    if alert::show("Macro Terminal is still running", &lines, false, clicked).is_ok() {
        let _ = std::fs::write(told, "");
    }
}
