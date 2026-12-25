import { invoke, isTauri } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect } from "react";
import { CLEAR, signed } from "@/components/Mood";
import { api, type Headline, openNews } from "@/lib/api";

/** What the most important item says, and how many more there are. */
function textOf([first, ...rest]: Headline[]) {
  const moods = first!.symbols
    .map((symbol, n) => ({ symbol, mood: first!.moods[n] ?? 0 }))
    .filter(({ mood }) => Math.abs(mood) >= CLEAR)
    .slice(0, 4)
    .map(({ symbol, mood }) => `${symbol} ${mood > 0 ? "▲" : "▼"} ${signed(mood)}`);
  const more = rest.length && `${rest.length} more urgent ${rest.length === 1 ? "item" : "items"}`;
  return { title: first!.title, lines: [moods.join("   "), [first!.publisher, more].filter(Boolean).join(" · ")].filter(Boolean) };
}

const show = (title: string, lines: string[], sound: boolean, id: number | null) =>
  invoke("show_alert", { title, lines, sound, id });

export const testAlert = (sound: boolean) =>
  show("This is a test alert", ["GOLD ▲ +0.60   DXY ▼ −0.45", "Urgent news looks like this. A click opens the news."], sound, null);

/** Instead of the number of a news item. */
const ABOUT_TASKS = -1;

/** Lets Windows show urgent news and problems. Only for the main window, which is always there. */
export function useAlerts(waiting: number, notices: number, sound: boolean, onTasks: () => void) {
  useEffect(() => {
    if (!waiting || !isTauri()) return;
    api.takeAlerts().then((items) => {
      if (!items.length) return;
      const byImpact = [...items].sort((a, b) => (b.impact ?? 0) - (a.impact ?? 0));
      const { title, lines } = textOf(byImpact);
      return show(title, lines, sound, byImpact[0]!.id);
    }).catch((e) => console.error("The alert could not be shown.", e));
    // The sound setting alone must not take the next items.
  }, [waiting]);

  useEffect(() => {
    if (!notices || !isTauri()) return;
    api.takeNotices()
      .then((all) => Promise.all(all.map(({ title, message }) => show(title, [message, "A click shows the tasks."], sound, ABOUT_TASKS))))
      .catch((e) => console.error("The alert could not be shown.", e));
  }, [notices]);

  useEffect(() => {
    if (!isTauri()) return;
    const stop = listen<number | null>("alert-clicked", ({ payload }) => {
      if (payload !== ABOUT_TASKS) return void openNews(payload, "");
      onTasks();
      void invoke("show_main");
    });
    return () => void stop.then((end) => end());
  }, [onTasks]);
}
