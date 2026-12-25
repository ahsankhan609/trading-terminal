import type { Analysis, FigureDetails, How, Impacts, ListedReport, MacroPage, Point, PositionDetails, PricePart, Relations, Report, ReportProgress, Season } from "@/lib/macro";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";
import type { Frames, Looks } from "@/chart/settings";
import { askForChart, type Content } from "@/chart/tabs";
import type { Shape, Tool } from "@/chart/tools";
import { askForNews } from "@/lib/news";

export type Health = {
  state: "connecting" | "connected" | "error";
  message: string;
  postgres: string | null;
  timescaledb: string | null;
  pgvector: string | null;
  /** Missing while the backend itself does not answer. */
  docker?: "unknown" | "starting" | "ok" | "error";
};

/** Something the app needs before prices can be shown. */
export type StartupStep = {
  id: string;
  name: string;
  state: "waiting" | "working" | "ok" | "error";
  message: string;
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
  /** And 15 minutes before an important event, its result, and what the day brings. */
  alert_soon: boolean;
  alert_results: boolean;
  alert_morning: boolean;
  /** Chances of the Fed, big traders at an extreme, and stress. */
  alert_macro: boolean;
  /** Windows says when a background task has stopped for long. */
  alert_problems: boolean;
  /** For each job the models that the user chose. */
  ai_models: Record<string, string[]>;
  paused_tasks: string[];
  /** Where the backups go besides this laptop. */
  backup_cloud: "google" | "onedrive" | "dropbox" | null;
};

/** Something the app does in the background. */
export type Task = {
  id: string;
  name: string;
  about: string;
  state: "working" | "idle" | "waiting" | "paused" | "off" | "error";
  message: string;
  done: number | null;
  total: number | null;
  unit: string;
  per_minute: number | null;
  seconds_left: number | null;
  last: string | null;
  next: string | null;
  can_pause: boolean;
  can_run: boolean;
};

/** How far an instrument of the watchlist is. */
export type Prepared = {
  symbol: string;
  name: string;
  charts: number;
  charts_total: number;
  candles: number;
  news: number;
  rated: number;
  important: number;
  explained: number;
  first: boolean;
};

export type LogEntry = {
  id: number;
  at: string;
  run: string;
  level: "info" | "warning" | "error";
  area: string;
  message: string;
  details: Record<string, unknown> | null;
};
export type LogFilter = { problems?: boolean; area?: string; search?: string; after?: string };

export type TaskHistory = {
  days: { task: string; day: string; done: number }[];
  problems: { task: string; message: string; started_at: string; ended_at: string | null }[];
};

export type Cloud = { id: "google" | "onedrive" | "dropbox"; name: string; installed: boolean; folder: string | null };
/** Taking a newer version of this program from GitHub. */
export type ProgramUpdate = { state: "none" | "working" | "done" | "failed"; message: string };
export type Update = { name: string; installed: string; newest: string };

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
  /** How much of its history is here already, in percent. Null: nothing yet. */
  loaded: number | null;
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
  /** Why it is idle, such as "Closed for Christmas", and until when. */
  closed: string | null;
  opens_at: string | null;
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
  /** The same for the calendar. */
  calendar: number;
  /** And for the Macro screen. */
  macro: number;
  /** Urgent news that waits to be shown by Windows. */
  alerts: number;
  /** Events of the calendar, which wait for the same. */
  calendar_alerts: number;
  /** And problems of the background tasks. */
  notices: number;
  /** What goes on in the background, in a few words. */
  work: string;
  /** `work` is about something that has stopped. */
  problem: boolean;
};

/** Something in the calendar. The figures are written out, with their unit. */
export type CalendarEvent = {
  id: string;
  at: string;
  /** Then `at` is midnight UTC of the date. */
  whole_day: boolean;
  tentative: boolean;
  kind: "release" | "event" | "holiday" | "earnings" | "market";
  currency: string;
  countries: string[];
  title: string;
  importance: "high" | "medium" | "low" | "none";
  actual: string | null;
  forecast: string | null;
  previous: string | null;
  /** The result less the forecast. */
  surprise: string | null;
  /** What the result means for the currency. */
  effect: "positive" | "negative" | null;
  source: string;
  symbols: string[];
};

/** What stands in the header of an instrument. Each is one moment, its main event first. */
export type Agenda = { last: CalendarEvent[]; next: CalendarEvent[]; closed: CalendarEvent[] };

/** What an AI model can do, and what it did today. */
export type AiModel = {
  model: string;
  name: string;
  about: string;
  kind: "text" | "rating";
  /** The names of its jobs. */
  jobs: string[];
  answered: number;
  refused: number;
  a_minute: number;
  /** The limit, and how much of it is used. */
  a_day: number | null;
  used: number;
  limit_reached: boolean;
  /** It was busy, so it is left alone until then. */
  rests_until: string | null;
  last: "ok" | "busy" | "limit" | "error" | null;
  last_at: string | null;
};
/** A job, the models that do it in this order, and those that the app would choose. */
export type AiJob = { id: string; name: string; about: string; kind: "text" | "rating"; models: string[]; ours: string[] };

/** How often the ratings of one model were right. */
export type RatingRecord = { model: string; after: "hour" | "day"; calls: number; days: number; right: number; average: number; luck: boolean; few: boolean };
export type AiPage = { jobs: AiJob[]; models: AiModel[]; new_day_at: string; ratings: RatingRecord[] };
export type CalendarAlert = { title: string; lines: string[]; event_id: string | null; macro: string | null };

export type Past = { at: string; actual: number; forecast: number | null; text: string; forecast_text: string | null };
export type Moves = { count: number; average: number; up: number };

/** How a price moved in the hour after an event, in percent. */
export type Reaction = { symbol: string; typical: number; usual: number | null; higher: Moves | null; lower: Moves | null };
export type EventNote = { urdu: string; english: string; model: string };

export type EventDetails = {
  event: CalendarEvent;
  period: string | null;
  past: Past[];
  reactions: Reaction[];
  note: EventNote | null;
  url: string | null;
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
  comment_model: string | null;
  /** Another website with the same story, for which the comment was written. */
  comment_from: string | null;
  rating_model: string | null;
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

/** The volume at each price. The lowest row is first, and begins at `low`. */
export type VolumeProfile = {
  low: number;
  high: number;
  step: number;
  up: number[];
  down: number[];
  poc: number;
  vah: number;
  val: number;
  vwap: number;
  deviation: number;
  candles: number;
  timeframe: string;
  developing: [time: number, poc: number, vah: number, val: number, vwap: number, deviation: number][];
  curve: number[];
  /** The first and last row of each place with little volume. */
  thin: [number, number][];
  peaks: number[];
  valleys: number[];
  /** When the price came back to a level. Null for one where it did not, or for all while the profile still grows. */
  touched: Record<"poc" | "vah" | "val" | "vwap", number | null> | null;
};
export type DayProfile = VolumeProfile & { start: number; end: number };
type ProfileQuery = Record<string, string | number | boolean>;

/** What an average has from before the candles on screen. Volume before `until` counts `factor` times. */
export type VolumeSums = { volume: number; money: number; squares: number; factors: { until: number; factor: number }[] };

/** A look for new drawings. The one without a name is what a tool starts with. */
export type DrawingTemplate = { tool: Tool; name: string; content: { settings: Looks; frames?: Frames } };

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

/** `seconds` is how long the answer may take. */
async function request<T>(method: string, path: string, body?: unknown, seconds = 30): Promise<T> {
  const target = await findBackend();

  let response: Response;
  try {
    response = await fetch(target.url + path, {
      method,
      headers: { "X-MT-Token": target.token, ...(body !== undefined && { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(seconds * 1000),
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

const textOf = (query: ProfileQuery) => Object.fromEntries(Object.entries(query).map(([key, value]) => [key, String(value)]));
const isoOf = (time: number) => new Date(time * 1000).toISOString();

export const api = {
  health: () => request<Health>("GET", "/health"),
  startup: () => request<StartupStep[]>("GET", "/startup"),
  retryStartup: () => request<null>("POST", "/startup/retry"),
  instruments: () => request<Instrument[]>("GET", "/instruments"),
  searchSymbols: (search: string) => request<Offered[]>("GET", `/symbols?search=${encodeURIComponent(search)}`),
  addInstrument: ({ symbol, source }: Offered) => 
    request<{ symbol: string }>("POST", "/instruments", { symbol, source }).then(announce),
  removeInstrument: (symbol: string) => 
    request<null>("DELETE", `/instruments/${encodeURIComponent(symbol)}`).then(announce),
  settings: () => request<Settings>("GET", "/settings"),
  tasks: () => request<Task[]>("GET", "/tasks"),
  taskHistory: (timezone: string) => request<TaskHistory>("GET", `/tasks/history?timezone=${encodeURIComponent(timezone)}`),
  runTask: (id: string) => request<null>("POST", `/tasks/${id}/run`),
  pauseTask: (id: string, paused: boolean) => request<Settings>("PUT", `/tasks/${id}/paused`, paused).then(announce),
  preparation: () => request<Prepared[]>("GET", "/preparation"),
  prepareFirst: (symbol: string) => request<null>("POST", "/preparation/first", { symbol }),
  log: (filter: LogFilter, before?: number) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries({ ...filter, before })) if (value) query.set(key, String(value));
    return request<LogEntry[]>("GET", `/log?${query}`);
  },
  logReport: () => request<{ text: string }>("GET", "/log/report"),
  noteError: (message: string, details: string) => request<null>("POST", "/log", { message, details }),
  takeNotices: () => request<{ title: string; message: string }[]>("POST", "/tasks/notices"),
  clouds: () => request<Cloud[]>("GET", "/clouds"),
  openGoogleDrive: () => request<null>("POST", "/clouds/google/open"),
  programUpdate: () => request<ProgramUpdate>("GET", "/updates/program"),
  updateProgram: () => request<null>("POST", "/updates/program"),
  updates: () => request<Update[]>("GET", "/updates"),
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
  volumeProfile: (symbol: string, start: number, end: number | null, query: ProfileQuery) => {
    const times = { start: isoOf(start), ...(end && { end: isoOf(end) }) };
    return request<VolumeProfile>("GET", `/volume/profile?${new URLSearchParams({ symbol, ...times, ...textOf(query) })}`);
  },
  volumeDays: (symbol: string, days: number, newest: boolean, query: ProfileQuery) =>
    request<DayProfile[]>("GET", `/volume/days?${new URLSearchParams({ symbol, ...textOf({ days, newest, ...query }) })}`),
  volumeSums: (symbol: string, timeframe: Timeframe, start: number, end: number, price: string) => {
    const query = new URLSearchParams({ symbol, timeframe, start: isoOf(start), end: isoOf(end), price });
    return request<VolumeSums>("GET", `/volume/sums?${query}`);
  },
  /** Null when none were ever saved. */
  drawings: (symbol: string) => request<Shape[] | null>("GET", `/drawings?symbol=${encodeURIComponent(symbol)}`),
  saveDrawings: (symbol: string, shapes: Shape[]) => request<null>("PUT", "/drawings", { symbol, shapes }),
  drawingTemplates: () => request<DrawingTemplate[]>("GET", "/drawings/templates"),
  saveDrawingTemplate: (template: DrawingTemplate) => request<null>("PUT", "/drawings/templates", template),
  deleteDrawingTemplate: (tool: Tool, name: string) =>
    request<null>("DELETE", `/drawings/templates?${new URLSearchParams({ tool, name })}`),
  layouts: () => request<SavedLayout[]>("GET", "/layouts"),
  saveLayout: (layout: Omit<SavedLayout, "id">) => request<SavedLayout>("PUT", "/layouts", layout),
  deleteLayout: (id: number) => request<null>("DELETE", `/layouts/${id}`),
  news: (filter: NewsFilter, limit: number, before?: number) => {
    const query = new URLSearchParams({ limit: String(limit) });
    for (const [key, value] of Object.entries({ ...filter, before })) if (value) query.set(key, String(value));
    return request<Headline[]>("GET", `/news?${query}`);
  },
  story: (id: number) => request<Story>("GET", `/news/${id}`),
  /** For an item without a comment. It takes some seconds. */
  explainNews: (id: number) => request<Story>("POST", `/news/${id}/comment`, undefined, 180),
  markRead: (id: number) => request<null>("POST", `/news/${id}/read`),
  newsNames: (symbol: string) => request<NewsNames>("GET", `/news/names?symbol=${encodeURIComponent(symbol)}`),
  saveNewsNames: (symbol: string, names: string[]) => request<NewsNames>("PUT", "/news/names", { symbol, names }),
  takeAlerts: () => request<Headline[]>("POST", "/news/alerts"),
  newsSources: () => request<NewsSource[]>("GET", "/news/sources"),
  calendar: (start: Date, end: Date) =>
    request<{ events: CalendarEvent[]; problem: string }>(
      "GET", `/calendar?${new URLSearchParams({ start: start.toISOString(), end: end.toISOString() })}`,
    ),
  macro: () => request<MacroPage>("GET", "/macro"),
  macroFigure: (id: string) => request<FigureDetails>("GET", `/macro/figures/${encodeURIComponent(id)}`),
  macroPosition: (code: string) => request<PositionDetails>("GET", `/macro/positions/${encodeURIComponent(code)}`),
  macroRelations: () => request<Relations>("GET", "/macro/relations"),
  macroRelation: (a: string, b: string) => request<Point[]>("GET", `/macro/relation?${new URLSearchParams({ a, b })}`),
  macroImpacts: () => request<Impacts>("GET", "/macro/impacts"),
  macroSeason: (symbol: string) => request<Season>("GET", `/macro/season?symbol=${encodeURIComponent(symbol)}`),
  macroPrice: (symbol: string) => request<PricePart[]>("GET", `/macro/price?symbol=${encodeURIComponent(symbol)}`),
  macroReports: () => request<ListedReport[]>("GET", "/macro/reports"),
  macroReport: (id: number) => request<Report>("GET", `/macro/reports/${id}`),
  macroReportProgress: () => request<ReportProgress>("GET", "/macro/reports/progress"),
  writeMacroReport: (symbols: string[], how: How = "strong") => request<ReportProgress>("POST", "/macro/reports", { symbols, how }),
  stopMacroReport: () => request<ReportProgress>("POST", "/macro/reports/stop"),
  analysis: (topic: string) => request<Analysis>("GET", `/analyst?topic=${encodeURIComponent(topic)}`),
  writeAnalysis: (topic: string, title: string, how: How = "strong") => request<Analysis>("POST", "/analyst", { topic, title, how }),
  stopAnalysis: (topic: string) => request<Analysis>("POST", "/analyst/stop", { topic }),
  ai: () => request<AiPage>("GET", "/ai"),
  askAnalyst: (topic: string, question: string) => request<Analysis>("POST", "/analyst/questions", { topic, question }),
  agenda: (symbol: string) => request<Agenda>("GET", `/calendar/agenda?symbol=${encodeURIComponent(symbol)}`),
  /** The important events for a chart of this instrument, the oldest first. */
  chartEvents: (symbol: string, start: Date) =>
    request<CalendarEvent[]>("GET", `/calendar/marks?${new URLSearchParams({ symbol, start: start.toISOString() })}`),
  takeCalendarAlerts: () => request<CalendarAlert[]>("POST", "/calendar/alerts"),
  calendarEvent: (id: string) => request<EventDetails>("GET", `/calendar/${id}`),
  /** Written by an AI model when it is asked for the first time, which takes some seconds. */
  explainEvent: (id: string) => request<EventNote>("POST", `/calendar/${id}/note`, undefined, 120),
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
/** Sent instead of an instrument while the window is hidden: prices then come once a second. */
export const HIDDEN = "(hidden)";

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
