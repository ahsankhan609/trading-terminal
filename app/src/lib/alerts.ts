import { invoke, isTauri } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect } from "react";
import { CLEAR, signed } from "@/components/Mood";
import { api, type Headline, type Live, openNews } from "@/lib/api";
import type { AskedEvent } from "@/lib/calendar";

/** What the most important item says, and how many more there are. */
function textOf([first, ...rest]: Headline[]) {
  const moods = first!.symbols
    .map((symbol, n) => ({ symbol, mood: first!.moods[n] ?? 0 }))
    .filter(({ mood }) => Math.abs(mood) >= CLEAR)
    .slice(0, 4)
    .map(({ symbol, mood }) => `${symbol} ${mood > 0 ? "▲" : "▼"} ${signed(mood)}`);
  if (!moods.length && first!.others.length) moods.push(`${first!.others.slice(0, 4).join("   ")}   not in your watchlist`);
  const more = rest.length && `${rest.length} more urgent ${rest.length === 1 ? "item" : "items"}`;
  return { title: first!.title, lines: [moods.join("   "), [first!.publisher, more].filter(Boolean).join(" · ")].filter(Boolean) };
}

/** `about` says what a click opens: "news:12", "event:v34", "macro:fed", "calendar", "backup" or "tasks". */
const show = (title: string, lines: string[], sound: boolean, about: string) =>
  invoke("show_alert", { title, lines, sound, about });

export const testAlert = (sound: boolean) =>
  show("This is a test alert", ["GOLD ▲ +0.60   DXY ▼ −0.45", "Urgent news looks like this. A click opens the news."], sound, "news");

const failed = (e: unknown) => console.error("The alert could not be shown.", e);

/** Lets Windows show urgent news, events and problems. Only for the main window, which is always there. */
export function useAlerts(live: Live | null, sound: boolean, onTasks: () => void, onEvent: (asked: AskedEvent) => void, onMacro: (part: string) => void) {
  const { alerts = 0, calendar_alerts: events = 0, notices = 0 } = live ?? {};
  // The sound setting alone must not take the next items.
  useEffect(() => {
    if (!alerts || !isTauri()) return;
    api.takeAlerts().then((items) => {
      if (!items.length) return;
      const byImpact = [...items].sort((a, b) => (b.impact ?? 0) - (a.impact ?? 0));
      const { title, lines } = textOf(byImpact);
      return show(title, lines, sound, `news:${byImpact[0]!.id}`);
    }).catch(failed);
  }, [alerts]);

  useEffect(() => {
    if (!events || !isTauri()) return;
    api.takeCalendarAlerts()
      .then((all) => Promise.all(all.map((a) => show(a.title, a.lines, sound, a.event_id ? `event:${a.event_id}` : a.macro ? `macro:${a.macro}` : "calendar"))))
      .catch(failed);
  }, [events]);

  useEffect(() => {
    if (!notices || !isTauri()) return;
    api.takeNotices()
      .then((all) => Promise.all(all.map(({ title, message, about }) => show(title, [message, about === "backup" ? "A click opens its folder." : "A click shows the tasks."], sound, about))))
      .catch(failed);
  }, [notices]);

  useEffect(() => {
    if (!isTauri()) return;
    const stop = listen<string>("alert-clicked", ({ payload }) => {
      const [kind, id] = payload.split(":");
      if (kind === "news") return void openNews(id ? Number(id) : null, "");
      if (kind === "backup") return void api.openBackups().catch(failed);
      if (kind === "tasks") onTasks();
      else if (kind === "macro") onMacro(id ?? "");
      else if (!id) onEvent({ event: null });
      else api.calendarEvent(id).then(({ event }) => onEvent({ event }), () => onEvent({ event: null }));
      void invoke("show_main");
    });
    return () => void stop.then((end) => end());
  }, [onTasks, onEvent, onMacro]);
}
