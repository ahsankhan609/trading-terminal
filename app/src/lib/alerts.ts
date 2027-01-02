import { invoke, isTauri } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useCallback, useEffect, useRef, useState } from "react";
import icon from "@/assets/icon.png";
import { api, type Live, type Notification as Note, openNews } from "@/lib/api";
import type { AskedEvent } from "@/lib/calendar";

const SHOWN = "last-alert";
/** An older one is only in the bell: it came while no page was open. */
const FRESH_MS = 10 * 60_000;
const TOASTS = 3;

export type Permission = NotificationPermission | "unsupported";
export const permission = (): Permission => ("Notification" in window ? Notification.permission : "unsupported");

type Open = (about: string) => void;
type Text = Pick<Note, "title" | "lines" | "about">;

/** The browser shows it, also over other programs. False when it may not. */
function popUp(note: Text, key: string, sound: boolean, open: Open): boolean {
  if (permission() !== "granted") return false;
  // With the same tag, several open tabs show it only once.
  const shown = new Notification(note.title, { body: note.lines.join("\n"), tag: `macro-terminal-${key}`, silent: !sound, icon });
  shown.onclick = () => {
    window.focus();
    open(note.about);
    shown.close();
  };
  return true;
}

/** Returns false when the browser does not allow alerts. */
export async function testAlert(sound: boolean): Promise<boolean> {
  const note = { title: "This is a test alert", lines: ["GOLD ▲ +0.60   DXY ▼ −0.45", "Urgent news looks like this. A click opens the news."], about: "news" };
  if (isTauri()) {
    await invoke("show_alert", { ...note, sound });
    return true;
  }
  if (permission() === "default") await Notification.requestPermission();
  return popUp(note, `test-${Date.now()}`, sound, () => void openNews(null, "").catch(() => undefined));
}

type Openers = {
  onTasks: () => void;
  onNews: () => void;
  onEvent: (asked: AskedEvent) => void;
  onMacro: (part: string) => void;
  onSignals: () => void;
  onModels: () => void;
};

/** What a click on an alert opens. `about` is "news:12", "event:v34", "macro:fed", "signals", "calendar", "backup", "models" or "tasks". */
export function useOpenAlert({ onTasks, onNews, onEvent, onMacro, onSignals, onModels }: Openers): Open {
  return useCallback((about) => {
    const [kind, id] = about.split(":");
    if (kind === "news") void openNews(id ? Number(id) : null, "").catch(onNews);
    else if (kind === "backup") void api.openBackups().catch(onTasks);
    else if (kind === "tasks") onTasks();
    else if (kind === "models") onModels();
    else if (kind === "macro") onMacro(id ?? "");
    else if (kind === "signals") onSignals();
    else if (!id) onEvent({ event: null });
    else api.calendarEvent(id).then(({ event }) => onEvent({ event }), () => onEvent({ event: null }));
  }, [onTasks, onNews, onEvent, onMacro, onSignals, onModels]);
}

/** Shows new alerts as they come. Signals are only in the bell, without a sound: there are dozens a day. Returns those that the browser may not show, for the page itself. */
export function useAlerts(live: Live | null, sound: boolean, open: Open) {
  const [toasts, setToasts] = useState<Note[]>([]);
  const newest = live?.bell ?? 0;
  const now = useRef({ sound, open });
  useEffect(() => void (now.current = { sound, open }));

  useEffect(() => {
    if (!newest) return;
    const last = Number(localStorage.getItem(SHOWN) ?? newest);
    localStorage.setItem(SHOWN, String(newest));
    if (newest <= last) return;
    api.notifications().then((all) => {
      const fresh = all.filter((n) => n.about !== "signals" && n.id > last && !n.seen && Date.now() - Date.parse(n.at) < FRESH_MS).reverse();
      for (const note of fresh) {
        const { sound, open } = now.current;
        if (isTauri()) void invoke("show_alert", { title: note.title, lines: note.lines, about: note.about, sound });
        else if (!popUp(note, String(note.id), sound, open)) setToasts((before) => [...before.filter((n) => n.id !== note.id), note].slice(-TOASTS));
      }
    }).catch((e: unknown) => console.error("The alerts could not be read.", e));
  }, [newest]);

  useEffect(() => {
    if (!isTauri()) return;
    const stop = listen<string>("alert-clicked", ({ payload }) => {
      now.current.open(payload);
      if (!payload.startsWith("news") && payload !== "backup") void invoke("show_main");
    });
    return () => void stop.then((end) => end());
  }, []);

  const close = useCallback((id: number) => setToasts((before) => before.filter((n) => n.id !== id)), []);
  return { toasts, close };
}
