import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Headline, type NewNews, type NewsFilter } from "@/lib/api";

const PAGE = 50;
const ASKED = "news:open";

/** Without an id, only the news of the instrument is shown. */
export type Asked = { id: number | null; symbol: string };

/** Asks the news window for an item. It may still have to open. */
export const askForNews = (asked: Asked) => localStorage.setItem(ASKED, JSON.stringify({ ...asked, at: Date.now() }));

export function askedNews(): Asked | null {
  try {
    return JSON.parse(localStorage.getItem(ASKED) ?? "null") as Asked | null;
  } catch {
    return null;
  }
}

/** Runs when another window asks for an item. Returns how to stop it. */
export function onAskedNews(run: () => void) {
  const changed = (event: StorageEvent) => event.key === ASKED && run();
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

const newestFirst = (a: Headline, b: Headline) => b.published_at.localeCompare(a.published_at) || b.id - a.id;

/**
 * The newest news first. New items come on top when `version` changes, and `more` adds older ones.
 * Without a filter object that stays the same, it would start again every time.
 * Another list of news gives its own `load`, which has to be the same function every time.
 */
export function useNews<F = NewsFilter, T extends Headline = Headline>(
  filter: F,
  version: unknown,
  limit = PAGE,
  load = api.news as unknown as (filter: F, limit: number, before?: number) => Promise<T[]>,
) {
  const key = JSON.stringify(filter);
  const [state, setState] = useState<{ key: string; items: T[]; ended: boolean } | null>(null);
  const [error, setError] = useState("");
  const loading = useRef(false);
  const current = state?.key === key ? state : null;

  useEffect(() => {
    let stale = false;
    let timer: number;
    async function first() {
      try {
        const found = await load(JSON.parse(key) as F, limit);
        if (stale) return;
        setState((old) => {
          const ended = found.length < limit;
          if (old?.key !== key || ended) return { key, items: found, ended };
          // Between the newest page and what was loaded before, nothing may be missing.
          const last = found.at(-1)!;
          const older = old.items.filter((item) => newestFirst(last, item) < 0);
          const joined = old.items.some((item) => item.id === last.id);
          return joined ? { ...old, items: [...found, ...older] } : { key, items: found, ended };
        });
        setError("");
      } catch (e) {
        if (stale) return;
        setError((e as Error).message);
        timer = window.setTimeout(first, 2000);
      }
    }
    void first();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [key, version, limit, load]);

  const last = current?.items.at(-1)?.id;
  const ended = !current || current.ended;
  const more = useCallback(async () => {
    if (loading.current || ended || last === undefined) return;
    loading.current = true;
    try {
      const found = await load(JSON.parse(key) as F, limit, last);
      setState((old) =>
        old?.key === key && old.items.at(-1)?.id === last
          ? { key, items: [...old.items, ...found], ended: found.length < limit }
          : old,
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      loading.current = false;
    }
  }, [key, limit, last, ended, load]);

  return { items: current?.items ?? null, ended, error, more };
}

/** The time now, renewed often enough for "2 minutes ago". */
export function useNow(every = 20_000) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(timer);
  }, [every]);
  return now;
}

export function ago(iso: string, now: number) {
  const minutes = Math.floor((now - Date.parse(iso)) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h ago`;
  const days = Math.floor(minutes / 1440);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

/** Null when there is too little text to say. */
export function readingTime(text: string | null) {
  const words = text?.split(/\s+/).length ?? 0;
  return words < 100 ? null : `${Math.ceil(words / 220)} min read`;
}

export type Tab = keyof NewNews;
const SEEN = "news:seen";

function lastSeen(): Record<Tab, string> {
  const now = new Date().toISOString();
  try {
    return { watchlist: now, all: now, crypto: now, ...JSON.parse(localStorage.getItem(SEEN) ?? "{}") };
  } catch {
    return { watchlist: now, all: now, crypto: now };
  }
}

/** How many items came to each tab since it was last open. The open one has none. */
export function useNewNews(open: Tab, moves: boolean, version: unknown) {
  const [found, setFound] = useState<NewNews | null>(null);
  useEffect(() => {
    let stale = false;
    function look() {
      const seen = lastSeen();
      if (!document.hidden) {
        seen[open] = new Date().toISOString();
        localStorage.setItem(SEEN, JSON.stringify(seen));
      }
      api.newNews(seen, moves).then((counts) => !stale && setFound(counts), () => undefined);
    }
    look();
    document.addEventListener("visibilitychange", look);
    return () => {
      stale = true;
      document.removeEventListener("visibilitychange", look);
    };
  }, [open, moves, version]);
  return found && { ...found, [open]: 0 };
}
