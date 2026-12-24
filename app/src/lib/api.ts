import { invoke, isTauri } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";
import { askForChart, type Content } from "@/chart/tabs";
import { askForNews } from "@/lib/news";

export type Health = {
  state: "connecting" | "connected" | "error";
  message: string;
  postgres: string | null;
  timescaledb: string | null;
  pgvector: string | null;
};

export type Settings = {
  timezone: string | null;
  accent: "amber" | "orange" | "green";
  font_size: number;
  history_paused: boolean;
  /** News sources that are switched off. */
  news_off: string[];
  /** Windows shows urgent news. */
  alerts: boolean;
  alert_sound: boolean;
};

export type Instrument = {
  symbol: string;
  name: string;
  asset_class: "metal" | "energy" | "index" | "fx" | "rate" | "stock" | "fund" | "crypto" | "other";
  is_reference: boolean;
  price_decimals: number;
  aliases: string[];
};

/** An instrument that can be added to the watchlist. `added_as` is its name there, if it already is. */
export type Offered = Pick<Instrument, "symbol" | "name" | "asset_class" | "price_decimals"> & {
  label: string;
  source: "icmarkets" | "yahoo";
  added_as: string | null;
};

export type Quote = {
  symbol: string;
  source: "icmarkets" | "yahoo" | "calculated";
  bid: number;
  ask: number | null;
  /** Today, since the close of the day before. */
  change_pct: number | null;
  /** The last closes before this week and this month. */
  week_close: number | null;
  month_close: number | null;
  time: string;
  /** idle: the market is not trading. stale: the source is not connected. */
  state: "live" | "delayed" | "idle" | "stale";
};

export type SourceStatus = {
  state: "connecting" | "ok" | "downloading" | "busy" | "closed" | "error";
  message: string;
};

export type Broker = SourceStatus & { id: "icmarkets"; name: string };

export type Live = {
  brokers: Broker[];
  yahoo: SourceStatus;
  quotes: Quote[];
  history: { done: number; total: number; paused: boolean; current: string | null };
  /** Goes up when there is news to show. */
  news: number;
  /** Urgent news that waits to be shown by Windows. */
  alerts: number;
};

export type Headline = {
  id: number;
  published_at: string;
  title: string;
  publisher: string | null;
  /** The id of the news source it came from. */
  source: string;
  url: string | null;
  urgent: boolean;
  read: boolean;
  crypto: boolean;
  /** How good it is for what it is about, from −1 to 1. */
  sentiment: number | null;
  /** From 0 to 1: whether it moves whole markets. */
  impact: number | null;
  symbols: string[];
  /** The sentiment for each of the symbols. */
  moods: (number | null)[];
  /** Why it moves the prices, in Urdu, and in one sentence for each of the symbols. */
  comment: string | null;
  /** What the model had read when it wrote the comment. */
  comment_source: "article" | "summary" | "headline" | null;
  comments: (string | null)[];
  /** When it arrived here. */
  ingested_at: string;
};

export type Story = Headline & { body: string | null; author: string | null };

export type NewsFilter = { watchlist?: boolean; crypto?: boolean; symbol?: string; source?: string; urgent?: boolean; search?: string };

/** The names by which news about an instrument is found: those we know, and those the user added. */
export type NewsNames = { found_by: string[]; own: string[] };

export type NewsSource = {
  id: string;
  name: string;
  about: string;
  state: "off" | "waiting" | "ok" | "no_key" | "error";
  message: string;
  checked_at: string | null;
};

export type Timeframe =
  | "1m" | "2m" | "3m" | "5m" | "10m" | "15m" | "30m" | "1h" | "2h" | "4h" | "6h" | "12h" | "1d" | "1w" | "1mo";

/** Start in seconds since 1970, open, high, low, close, volume. */
export type Bar = [time: number, open: number, high: number, low: number, close: number, volume: number | null];

/** Candles before `until` come from another source. */
export type Older = { source: string; until: number };

export type Page = { bars: Bar[]; older: Older[]; closes_at: number | null };

export type Indicator = {
  id: string;
  name: string;
  description: string;
  inputs: { id: string; label: string; default: number; min: number; max: number; whole: boolean }[];
  lines: { id: string; label: string; style: "line" | "histogram"; tone: "up" | "down" | null }[];
  overlay: boolean;
  band: [string, string] | null;
  levels: number[];
  decimals: number | null;
  intraday: boolean;
  volume: boolean;
};

export type IndicatorValues = {
  times: number[];
  lines: Record<string, (number | null)[]>;
  after: Record<string, (number | null)[]>;
};

export type SavedLayout = Content & { id: number; name: string };

export type SeriesHistory = {
  symbol: string;
  timeframe: string;
  first_candle: string | null;
  last_candle: string | null;
  candles: number | null;
  complete: boolean;
  checked_at: string | null;
  open: number;
  quiet: number;
  missing: number;
  longest_start: string | null;
  longest_end: string | null;
};

export type Provider = {
  id: string;
  name: string;
  purpose: string;
  signup_url: string;
  enabled: boolean;
  configured: boolean;
  /** A login for MetaTrader 5 instead of an API key. */
  broker: boolean;
  fields: { id: string; label: string; secret: boolean }[];
};

export type TestResult = { ok: boolean; message: string };

/** No answer yet: normal while Python starts. Any other error means waiting will not help. */
export class BackendUnreachable extends Error {
  message = "The backend is not responding.";
}

type Backend = { url: string; token: string };

/** The desktop shell picks the port and token. In a plain browser they come from scripts/dev-browser.ps1. */
async function locateBackend(): Promise<Backend> {
  if (isTauri()) return invoke<Backend>("backend");
  const { VITE_API_URL: url, VITE_API_TOKEN: token } = import.meta.env;
  if (!url || !token) throw new Error("Open Macro Terminal as the desktop app, not in a browser.");
  return { url, token };
}

let backend: Promise<Backend> | undefined;

async function findBackend(): Promise<Backend> {
  backend ??= locateBackend();
  try {
    return await backend;
  } catch (error) {
    backend = undefined;
    throw error instanceof Error ? error : new Error(String(error));
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const target = await findBackend();

  let response: Response;
  try {
    response = await fetch(target.url + path, {
      method,
      headers: { "X-MT-Token": target.token, ...(body !== undefined && { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(30_000),
    });
  } catch {
    backend = undefined; // ask the shell again: it knows if the backend process has stopped
    throw new BackendUnreachable();
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (HTTP ${response.status}).`);
  }
  return data as T;
}

const CHANGED = "changed";

/** Tells the other windows that the watchlist or the settings are different now. */
function announce<T>(result: T) {
  localStorage.setItem(CHANGED, crypto.randomUUID());
  return result;
}

/** Runs when another window has changed the watchlist or the settings. Returns how to stop it. */
export function onOtherWindow(run: () => void) {
  const changed = (event: StorageEvent) => event.key === CHANGED && run();
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

export const api = {
  health: () => request<Health>("GET", "/health"),
  instruments: () => request<Instrument[]>("GET", "/instruments"),
  searchSymbols: (search: string) => request<Offered[]>("GET", `/symbols?search=${encodeURIComponent(search)}`),
  addInstrument: ({ symbol, source }: Offered) => 
    request<{ symbol: string }>("POST", "/instruments", { symbol, source }).then(announce),
  removeInstrument: (symbol: string) => 
    request<null>("DELETE", `/instruments/${encodeURIComponent(symbol)}`).then(announce),
  settings: () => request<Settings>("GET", "/settings"),
  history: (symbol: string) => request<SeriesHistory[]>("GET", `/history?symbol=${encodeURIComponent(symbol)}`),
  /** The newest candles that start before `before`, oldest first. */
  candles: (symbol: string, timeframe: Timeframe, limit: number, before?: number) => {
    const query = new URLSearchParams({ symbol, timeframe, limit: String(limit) });
    if (before !== undefined) query.set("before", new Date(before * 1000).toISOString());
    return request<Page>("GET", `/candles?${query}`);
  },
  indicators: () => request<Indicator[]>("GET", "/indicators"),
  indicatorValues: (
    id: string,
    inputs: Record<string, number>,
    symbol: string,
    timeframe: Timeframe,
    limit: number,
    before?: number,
  ) => {
    const given = Object.entries(inputs).map(([key, value]) => [key, String(value)]);
    const query = new URLSearchParams({ ...Object.fromEntries(given), symbol, timeframe, limit: String(limit) });
    if (before !== undefined) query.set("before", new Date(before * 1000).toISOString());
    return request<IndicatorValues>("GET", `/indicators/${id}?${query}`);
  },
  saveSettings: (changes: Partial<Settings>) => request<Settings>("PUT", "/settings", changes).then(announce),
  layouts: () => request<SavedLayout[]>("GET", "/layouts"),
  saveLayout: (layout: Omit<SavedLayout, "id">) => request<SavedLayout>("PUT", "/layouts", layout),
  deleteLayout: (id: number) => request<null>("DELETE", `/layouts/${id}`),
  news: (filter: NewsFilter, limit: number, before?: number) => {
    const query = new URLSearchParams({ limit: String(limit) });
    for (const [key, value] of Object.entries({ ...filter, before })) if (value) query.set(key, String(value));
    return request<Headline[]>("GET", `/news?${query}`);
  },
  story: (id: number) => request<Story>("GET", `/news/${id}`),
  markRead: (id: number) => request<null>("POST", `/news/${id}/read`),
  newsNames: (symbol: string) => request<NewsNames>("GET", `/news/names?symbol=${encodeURIComponent(symbol)}`),
  saveNewsNames: (symbol: string, names: string[]) => request<NewsNames>("PUT", "/news/names", { symbol, names }),
  takeAlerts: () => request<Headline[]>("POST", "/news/alerts"),
  newsSources: () => request<NewsSource[]>("GET", "/news/sources"),
  providers: () => request<Provider[]>("GET", "/credentials"),
  saveKey: (id: string, values: Record<string, string>) => request<Provider>("PUT", `/credentials/${id}`, values),
  deleteKey: (id: string) => request<Provider>("DELETE", `/credentials/${id}`),
  testKey: (id: string) => request<TestResult>("POST", `/credentials/${id}/test`),
  checkBroker: (id: Broker["id"]) => request<TestResult>("POST", `/brokers/${id}/check`),
};

/** Show the chart window, with a tab for this instrument. */
export async function openChart(symbol: string) {
  askForChart(symbol);
  if (isTauri()) await invoke("open_charts");
  else window.open("/?charts", "charts");
}

/** Show the news window, with this item if there is one, in the news of this instrument. */
export async function openNews(id: number | null, symbol: string) {
  askForNews({ id, symbol });
  if (isTauri()) await invoke("open_news");
  else window.open("/?news", "news");
}

/** The object from before when nothing in it changed, so that its chart does not have to look again. */
function unchanged(quote: Quote, live: Live | null) {
  const before = live?.quotes.find((q) => q.symbol === quote.symbol);
  return before && JSON.stringify(before) === JSON.stringify(quote) ? before : quote;
}

/**
 * Quotes and price-source status, pushed by the backend. Null while there is no connection.
 * The backend is told which instrument is on screen, because it loads that one's history first.
 */
export function useLive(selected: string): Live | null {
  const [live, setLive] = useState<Live | null>(null);
  const latest = useRef(selected);
  const open = useRef<WebSocket>(null);
  useEffect(() => {
    latest.current = selected;
    if (open.current?.readyState === WebSocket.OPEN) open.current.send(selected);
  }, [selected]);
  useEffect(() => {
    let socket: WebSocket | undefined;
    let timer: number | undefined;
    let stopped = false;
    const retry = () => {
      if (stopped) return;
      setLive(null);
      timer = window.setTimeout(connect, 1000);
    };
    async function connect() {
      try {
        const { url, token } = await findBackend();
        if (stopped) return;
        // A WebSocket cannot carry the token in a header, so it goes in as the subprotocol.
        socket = new WebSocket(url.replace("http", "ws") + "/live", token);
        open.current = socket;
        socket.onopen = () => open.current?.send(latest.current);
        socket.onmessage = (event) => {
          const next = JSON.parse(event.data) as Live;
          setLive((before) => ({ ...next, quotes: next.quotes.map((quote) => unchanged(quote, before)) }));
        };
        socket.onclose = retry;
      } catch {
        retry();
      }
    }
    void connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket?.close();
    };
  }, []);
  return live;
}
