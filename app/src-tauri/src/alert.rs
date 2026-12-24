//! A notification of Windows, in the name of this app.

use std::path::Path;

use windows::core::{w, Result, HSTRING, PCWSTR};
use windows::Data::Xml::Dom::XmlDocument;
use windows::Foundation::TypedEventHandler;
use windows::Win32::System::Registry::{RegSetKeyValueW, HKEY_CURRENT_USER, REG_SZ};
use windows::UI::Notifications::{ToastNotification, ToastNotificationManager};

const APP_ID: &str = "local.macroterminal.app";
const APP_KEY: PCWSTR = w!("Software\\Classes\\AppUserModelId\\local.macroterminal.app");

/// Tells Windows the name and icon that stand on the notifications.
/// Without an installer, nothing else does that.
pub fn register(icon: &Path) -> Result<()> {
    set(w!("DisplayName"), "Macro Terminal")?;
    set(w!("IconUri"), &icon.to_string_lossy())
}

fn set(name: PCWSTR, value: &str) -> Result<()> {
    let text = HSTRING::from(value);
    let bytes = (text.len() as u32 + 1) * 2; // with the zero at the end
    unsafe { RegSetKeyValueW(HKEY_CURRENT_USER, APP_KEY, name, REG_SZ.0, Some(text.as_ptr().cast()), bytes) }.ok()
}

fn escaped(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control())
        .map(|c| match c {
            '&' => "&amp;".into(),
            '<' => "&lt;".into(),
            '>' => "&gt;".into(),
            '"' => "&quot;".into(),
            _ => c.to_string(),
        })
        .collect()
}

pub fn show(title: &str, lines: &[String], sound: bool, clicked: impl Fn() + Send + Sync + 'static) -> Result<()> {
    let texts: String = std::iter::once(title)
        .chain(lines.iter().map(String::as_str))
        .take(3) // Windows shows no more
        .map(|line| format!("<text>{}</text>", escaped(line)))
        .collect();
    let audio = if sound { r#"src="ms-winsoundevent:Notification.Reminder""# } else { r#"silent="true""# };
    let xml = XmlDocument::new()?;
    xml.LoadXml(&HSTRING::from(format!(
        r#"<toast><visual><binding template="ToastGeneric">{texts}</binding></visual><audio {audio}/></toast>"#
    )))?;
    let toast = ToastNotification::CreateToastNotification(&xml)?;
    toast.Activated(&TypedEventHandler::new(move |_, _| {
        clicked();
        Ok(())
    }))?;
    ToastNotificationManager::CreateToastNotifierWithId(&HSTRING::from(APP_ID))?.Show(&toast)
}
