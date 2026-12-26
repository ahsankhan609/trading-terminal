import { useCallback, useEffect, useRef, useState } from "react";
import { api, type CalendarEvent, type Headline, type Instrument, type Live, type NewsFilter } from "@/lib/api";
import { type Day, dayOf, dayOfEvent } from "@/lib/calendar";
import { changeToday, type Change } from "@/lib/quotes";

/**
 * What the start screen shows while it waits. The database does not answer yet then, so all of it was
 * kept on this laptop the last time.
 */
export type StartFacts = {
  gold?: { price: number; decimals: number; change: Change | null; at: string };
  /** The events of one day that matter most. */
  events?: { day: Day; list: CalendarEvent[] };
  news?: Pick<Headline, "title" | "publisher" | "published_at" | "urgent">;
  quote?: { text: string; author: string; source: string };
};

const KEPT = "start-facts";
const GOLD = "GOLD";
const EVERY = 5 * 60_000; // for the events and the news
const PRICE_EVERY = 10_000; // live prices come many times a second
const DAY = 24 * 3600_000;

function read(): StartFacts {
  try {
    return JSON.parse(localStorage.getItem(KEPT) ?? "{}") as StartFacts;
  } catch {
    return {};
  }
}

async function todaysEvents(timezone: string) {
  const now = Date.now();
  const day = dayOf(now, timezone);
  const { events } = await api.calendar(new Date(now - DAY), new Date(now + 2 * DAY));
  const today = events.filter((e) => dayOfEvent(e, timezone) === day);
  const high = today.filter((e) => e.importance === "high");
  return { day, list: (high.length ? high : today.filter((e) => e.importance === "medium")).slice(0, 40) };
}

/** The newest urgent news of the last day about the watchlist, or else simply the newest one. */
async function topNews() {
  const watchlist: NewsFilter = { watchlist: true };
  const [urgent] = await api.news({ ...watchlist, urgent: true }, 1);
  const found = urgent && Date.now() - Date.parse(urgent.published_at) < DAY ? urgent : (await api.news(watchlist, 1))[0];
  return found && { title: found.title, publisher: found.publisher, published_at: found.published_at, urgent: found.urgent };
}

/** Reads what was kept, and keeps it up to date while the app runs. */
export function useStartFacts(connected: boolean, instruments: Instrument[], live: Live | null, timezone: string) {
  const [facts, setFacts] = useState(read);
  const keep = useCallback((part: StartFacts) => {
    setFacts((old) => {
      const next = { ...old, ...part };
      localStorage.setItem(KEPT, JSON.stringify(next));
      return next;
    });
  }, []);

  useEffect(() => {
    if (!connected) return;
    let stale = false;
    // What cannot be read now stays as it was.
    const load = () => {
      todaysEvents(timezone).then((events) => !stale && keep({ events }), () => undefined);
      topNews().then((news) => !stale && news && keep({ news }), () => undefined);
    };
    load();
    const timer = window.setInterval(load, EVERY);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [connected, timezone, keep]);

  const priceKept = useRef(0);
  useEffect(() => {
    const instrument = instruments.find((i) => i.symbol === GOLD);
    const quote = live?.quotes.find((q) => q.symbol === GOLD);
    if (!instrument || !quote || Date.now() - priceKept.current < PRICE_EVERY) return;
    priceKept.current = Date.now();
    keep({ gold: { price: quote.bid, decimals: instrument.price_decimals, change: changeToday(quote, instrument), at: quote.time } });
  }, [instruments, live, keep]);

  return facts;
}
