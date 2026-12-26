//! Closing: the X fades the window out before it goes, and Quit saves first.
//! Neither of the two can keep the app open: Quit is also used by `--quit`, updates and scripts.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::Duration;

use tauri::{AppHandle, Emitter, Manager};

use crate::tray;

/// How long the saving screen may take before the app ends anyway.
const LIMIT: Duration = Duration::from_secs(6);
/// And if the app does not end when it is asked, it is stopped this much later.
const STUCK: Duration = Duration::from_secs(3);
/// The page fades in this time.
const FADE: Duration = Duration::from_millis(200);

#[derive(Default)]
pub struct Closing {
    quitting: AtomicBool,
    shown: AtomicU64,
}

impl Closing {
    /// True only the first time.
    fn begin(&self) -> bool {
        !self.quitting.swap(true, Ordering::SeqCst)
    }

    /// For a hide that comes later.
    fn ticket(&self) -> u64 {
        self.shown.load(Ordering::SeqCst)
    }

    /// The window is shown, so a hide that is still to come is given up.
    pub fn shown_again(&self) {
        self.shown.fetch_add(1, Ordering::SeqCst);
    }

    fn still(&self, ticket: u64) -> bool {
        self.ticket() == ticket
    }
}

/// Calls `end` after the limit, and `stop` if the program still runs a while later.
fn end_after(limit: Duration, stuck: Duration, end: impl FnOnce() + Send + 'static, stop: impl FnOnce() + Send + 'static) {
    thread::spawn(move || {
        thread::sleep(limit);
        end();
        thread::sleep(stuck);
        stop();
    });
}

/// Shows the saving screen, which ends the app when it is done. A second Quit ends it at once.
pub fn quit(app: &AppHandle) {
    if !app.state::<Closing>().begin() {
        return app.exit(0);
    }
    // First the time limit, so that nothing below can keep the app open.
    let handle = app.clone();
    end_after(LIMIT, STUCK, move || handle.exit(0), || std::process::exit(0));
    tray::show_main(app);
    for (label, window) in app.webview_windows() {
        if label != "main" {
            let _ = window.hide(); // its page goes on, and sends what it has not saved
        }
    }
    let _ = app.emit_to("main", "quitting", ());
}

/// The X: the page fades, then the window is hidden and `after` runs.
pub fn close_to_tray(app: &AppHandle, after: impl FnOnce(&AppHandle) + Send + 'static) {
    let ticket = app.state::<Closing>().ticket();
    let _ = app.emit_to("main", "closing", ());
    let handle = app.clone();
    thread::spawn(move || {
        thread::sleep(FADE);
        let on_main = handle.clone();
        let _ = handle.run_on_main_thread(move || {
            if on_main.state::<Closing>().still(ticket) {
                tray::hide_main(&on_main);
                after(&on_main);
            }
        });
    });
}

/// The saving screen is done.
#[tauri::command]
pub fn finish_quit(app: AppHandle) {
    app.exit(0);
}

#[cfg(test)]
mod tests {
    use std::sync::mpsc;

    use super::*;

    #[test]
    fn only_the_first_quit_shows_the_saving_screen() {
        let closing = Closing::default();
        assert!(closing.begin());
        assert!(!closing.begin());
    }

    #[test]
    fn a_window_shown_again_is_not_hidden() {
        let closing = Closing::default();
        let ticket = closing.ticket();
        assert!(closing.still(ticket));
        closing.shown_again();
        assert!(!closing.still(ticket));
    }

    #[test]
    fn the_app_ends_even_when_the_page_says_nothing() {
        let (sent, got) = mpsc::channel();
        let second = sent.clone();
        let short = Duration::from_millis(20);
        end_after(short, short, move || sent.send("end").unwrap(), move || second.send("stop").unwrap());
        let wait = Duration::from_secs(5);
        assert_eq!(got.recv_timeout(wait), Ok("end"));
        assert_eq!(got.recv_timeout(wait), Ok("stop"));
    }
}
