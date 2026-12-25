import { invoke, isTauri } from "@tauri-apps/api/core";
import { useEffect, useState } from "react";
import { type Agenda, api, type CalendarEvent } from "@/lib/api";

const DAY = 24 * 3600_000;

/** A day as "2026-12-28". Such days can be compared and counted without a time zone. */
export type Day = string;

export function dayOf(at: number | string, timezone: string): Day {
  return new Intl.DateTimeFormat("en-CA", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(at));
}

export const addDays = (day: Day, days: number): Day => new Date(Date.parse(day) + days * DAY).toISOString().slice(0, 10);

/** Weeks start on Monday, as they do for the markets. */
export const mondayOf = (day: Day): Day => addDays(day, -((new Date(day).getUTCDay() + 6) % 7));

export const nameOfDay = (day: Day, weekday: "long" | "short" = "long") =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday, day: "numeric", month: "long" }).format(new Date(day));

/** The day in which an event is listed. Whole days are the same date everywhere. */
export const dayOfEvent = (event: CalendarEvent, timezone: string) => dayOf(event.at, event.whole_day ? "UTC" : timezone);

/** "2 d 4 h", "3 h 05 min" or "4:09" */
export function countdown(milliseconds: number) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  const [days, hours, minutes] = [Math.floor(seconds / 86400), Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60];
  if (days) return `${days} d ${hours} h`;
  if (hours) return `${hours} h ${String(minutes).padStart(2, "0")} min`;
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

/** "10 Dec 2026" */
export const dateOf = (iso: string, timezone: string) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: timezone, day: "numeric", month: "short", year: "numeric" }).format(new Date(iso));

const ASKED = "calendar:open";

/** Without an event, the calendar of today. */
export type AskedEvent = { event: CalendarEvent | null };

/** Shows an event in the main window, asked for by another one. */
export async function openEvent(event: CalendarEvent) {
  localStorage.setItem(ASKED, JSON.stringify({ event, at: Date.now() }));
  if (isTauri()) await invoke("show_main");
}

/** Runs when another window asks for an event. Returns how to stop it. */
export function onAskedEvent(run: (asked: AskedEvent) => void) {
  const changed = ({ key, newValue }: StorageEvent) => key === ASKED && newValue && run(JSON.parse(newValue) as AskedEvent);
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

const LATER = 5 * 60_000; // an entry can also be over without a change in the calendar

/** The last and the next important event of an instrument, and why it may be closed. */
export function useAgenda(symbol: string, version: number | undefined): Agenda | null {
  const [state, setState] = useState<{ symbol: string; agenda: Agenda } | null>(null);
  useEffect(() => {
    let stale = false;
    let timer: number;
    async function load() {
      let wait = LATER;
      try {
        const agenda = await api.agenda(symbol);
        if (stale) return;
        setState({ symbol, agenda });
        const next = agenda.next[0];
        const left = next && !next.whole_day ? Date.parse(next.at) - Date.now() : LATER;
        wait = Math.max(1000, Math.min(LATER, left + 1000));
      } catch {
        wait = 5000; // the lines from before stay until the backend answers again
      }
      if (!stale) timer = window.setTimeout(load, wait);
    }
    void load();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [symbol, version]);
  return state?.symbol === symbol ? state.agenda : null;
}

/** The events of some days. They are asked for again when `version` changes. */
export function useEvents(first: Day, last: Day, timezone: string, version: number | undefined) {
  const [state, setState] = useState<{ key: string; events: CalendarEvent[]; problem: string } | null>(null);
  const [error, setError] = useState("");
  const key = `${first} ${last} ${timezone}`;
  useEffect(() => {
    let stale = false;
    let timer: number;
    async function load() {
      try {
        // A day more on both sides, because days begin at other times in other zones.
        const found = await api.calendar(new Date(Date.parse(first) - DAY), new Date(Date.parse(last) + 2 * DAY));
        if (stale) return;
        const events = found.events.filter((event) => {
          const day = dayOfEvent(event, timezone);
          return day >= first && day <= last;
        });
        setState({ key, events, problem: found.problem });
        setError("");
      } catch (e) {
        if (stale) return;
        setError((e as Error).message);
        timer = window.setTimeout(load, 2000);
      }
    }
    void load();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [key, first, last, timezone, version]);
  const current = state?.key === key ? state : null;
  return { events: current?.events ?? null, problem: current?.problem ?? "", error };
}
