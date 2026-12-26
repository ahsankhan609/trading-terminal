/**
 * Notices that the user was away: the app was closed, hidden or minimised, or the laptop slept.
 * For that the time and the prices of the last look are kept on this laptop.
 */
import { useEffect, useRef, useState } from "react";
import type { Live } from "@/lib/api";

export type LastLook = { at: number; prices: Record<string, number> };

const KEPT = "last-look";
/** Shorter than this is a break, and there is nothing to tell. */
const AWAY = 4 * 3600_000;
const EVERY = 60_000;

function read(): LastLook | null {
  try {
    return JSON.parse(localStorage.getItem(KEPT) ?? "null") as LastLook | null;
  } catch {
    return null;
  }
}

/** How things were when the user looked last, when that is long ago, and until it is dismissed. */
export function useAway(live: Live | null) {
  const [before, setBefore] = useState<LastLook | null>(null);
  const quotes = useRef(live?.quotes);
  quotes.current = live?.quotes;
  useEffect(() => {
    const look = () => {
      if (document.visibilityState !== "visible") return;
      const last = read();
      const at = Date.now();
      if (last && at - last.at >= AWAY) setBefore(last);
      const prices = { ...last?.prices };
      for (const q of quotes.current ?? []) prices[q.symbol] = q.bid;
      localStorage.setItem(KEPT, JSON.stringify({ at, prices }));
    };
    look();
    const timer = window.setInterval(look, EVERY);
    // Hidden: this was the last look. Shown again: how long was it?
    const changed = () => {
      if (document.visibilityState === "visible") return look();
      const prices = { ...read()?.prices };
      for (const q of quotes.current ?? []) prices[q.symbol] = q.bid;
      localStorage.setItem(KEPT, JSON.stringify({ at: Date.now(), prices }));
    };
    document.addEventListener("visibilitychange", changed);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", changed);
    };
  }, []);
  return { before, dismiss: () => setBefore(null) };
}
