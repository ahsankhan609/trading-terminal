//! Lets Windows start the app, hidden, when the user logs in.

use std::path::Path;

use windows::core::{w, Result, HSTRING, PCWSTR};
use windows::Win32::Foundation::ERROR_FILE_NOT_FOUND;
use windows::Win32::System::Registry::{
    RegDeleteKeyValueW, RegGetValueW, RegSetKeyValueW, HKEY_CURRENT_USER, REG_SZ, RRF_RT_REG_SZ,
};

/// The app starts without its window when this is on its command line.
pub const HIDDEN: &str = "--hidden";
const RUN: PCWSTR = w!("Software\\Microsoft\\Windows\\CurrentVersion\\Run");
const NAME: PCWSTR = w!("Macro Terminal");

pub fn is_on() -> bool {
    unsafe { RegGetValueW(HKEY_CURRENT_USER, RUN, NAME, RRF_RT_REG_SZ, None, None, None) }.is_ok()
}

pub fn set(on: bool) -> Result<()> {
    if !on {
        let result = unsafe { RegDeleteKeyValueW(HKEY_CURRENT_USER, RUN, NAME) };
        return if result == ERROR_FILE_NOT_FOUND { Ok(()) } else { result.ok() };
    }
    let text = HSTRING::from(format!("\"{}\" {HIDDEN}", std::env::current_exe()?.display()));
    let bytes = (text.len() as u32 + 1) * 2; // with the zero at the end
    unsafe { RegSetKeyValueW(HKEY_CURRENT_USER, RUN, NAME, REG_SZ.0, Some(text.as_ptr().cast()), bytes) }.ok()
}

/// It is on until the user switches it off.
pub fn set_once(folder: &Path) {
    let asked = folder.join("starts-with-windows");
    if !cfg!(debug_assertions) && !asked.exists() && set(true).is_ok() {
        let _ = std::fs::write(asked, "");
    }
}
