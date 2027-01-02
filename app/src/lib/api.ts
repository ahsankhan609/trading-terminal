import type { Calls, Contest, Goal, HistoryFilters, Kind, NewestPredictions, OpenedPrediction, Patterns, PredictionHistory, PredictionPath, Renewed, Similar } from "@/lib/predictions";
import type { Account, AccountWanted, Analysis as AccountAnalysis, BacktestPeriod, DoubtFilters, DoubtPage, Grid as SessionGrid, OpenedSignal, Source as TradeSource, ResultFilters, ReviewWanted, Results, SignalFilters, SignalPage, Strategy, TradePage } from "@/lib/trading";
import type { Analysis, FigureDetails, How, Impacts, ListedReport, MacroPage, Point, PositionDetails, PricePart, Relations, Report, ReportProgress, Season } from "@/lib/macro";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";
import type { Frames, Looks } from "@/chart/settings";
import { askForChart, type Content } from "@/chart/tabs";
import type { Shape, Tool } from "@/chart/tools";
import { askForInstrument, type Which } from "@/lib/instrument";
import { chartPath, instrumentPath, newsPath, openTab } from "@/lib/address";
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

/** A photo of Unsplash for the start screen, with its photographer. */
export type Photo = { url: string; author: string; author_url: string; download: string };

/** A short quote of an investor, from Wikiquote. */
export type Saying = { text: string; author: string; source: string };

/** Something the app needs before prices can be shown. */
export type StartupStep = {
  id: string;
  name: string;
  state: "waiting" | "working" | "ok" | "error";
  message: string;
};

export type Settings = {
  timezone: string | null;
  accent: "blue" | "amber" | "orange" | "green";
  font_size: number;
  /** How much the pages move. */
  movement: "off" | "calm" | "lively";
  history_paused: boolean;
  /** News sources that are switched off. */
  news_off: string[];
  /** Show urgent news. */
  alerts: boolean;
  /** Also very important news outside the watchlist. */
  alert_others: boolean;
  alert_sound: boolean;
  /** And 15 minutes before an important event, its result, and what the day brings. */
  alert_soon: boolean;
  alert_results: boolean;
  alert_morning: boolean;
  /** Chances of the Fed, big traders at an extreme, and stress. */
  alert_macro: boolean;
  /** Say when a background task has stopped for long. */
  alert_problems: boolean;
  alert_backup: boolean;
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

/** `rows` counts those of every table. */
export type BackupContents = { made_at: string; newest_price: string | null; newest_news: string | null; rows: Record<string, number> };
export type BackupFile = { name: string; made_at: string; bytes: number; before_update: boolean; contents: BackupContents | null };
export type RestoreStatus = {
  state: "none" | "working" | "ready" | "failed";
  message: string;
  contents: BackupContents | null;
  /** The data that was in use before. */
  kept: { name: string; until: string; bytes: number }[];
};
export type BackupFolder = {
  folder: string;
  /** The newest first. */
  files: BackupFile[];
  running: boolean;
  doing: string;
  error: string;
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
  /** And for the Predictions screen. */
  predictions: number;
  /** Raised by every new signal, and when one is closed. */
  trading: number;
  /** The id of the newest alert. */
  bell: number;
  /** How many alerts were not looked at yet. */
  unseen: number;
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

/** What stands in the header of an instrument. */
export type Agenda = {
  /** All of today's events of its currencies by time, those already over included. */
  today: CalendarEvent[];
  /** For each currency with nothing left today, its next coming moment, the main event first. */
  next: CalendarEvent[][];
  /** Why the market may be closed. */
  closed: CalendarEvent[];
};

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
/** An alert, new or old. `about` says what a click opens. */
export type Notification = { id: number; at: string; title: string; lines: string[]; about: string; seen: boolean };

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
  /** How good or bad the event itself is, from −1 to 1, whatever prices do. Null while FinBERT has not read it. */
  event_mood: number | null;
  /** Instruments of the watchlist, those that it is directly about first. */
  symbols: string[];
  /** For each of the symbols: false when the news only moves its price. */
  direct: boolean[];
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
  /** Instruments of IC Markets that are not in the watchlist. */
  others: string[];
  other_names: string[];
  /** It is about none of the instruments of IC Markets. */
  general: boolean;
  /** How many other websites have the same story. */
  told_by: number;
  /** What is known of it. */
  text: Reading;
  /** What the model had read when it rated it. */
  rated_from: Reading | null;
  /** By the user, for later. */
  saved: boolean;
  /** The last price before the news, and its time, for each of the symbols. */
  prices: (number | null)[];
  price_times: (string | null)[];
};

export type Reading = "article" | "summary" | "headline";

/** Another website with the same story. */
export type Teller = Pick<Headline, "id" | "published_at" | "title" | "publisher" | "url">;
/** The name of an instrument in one paragraph; −1 is the headline. */
export type Mark = { paragraph: number; start: number; end: number; symbol: string; name: string; watched: boolean };
export type Story = Headline & {
  body: string | null;
  author: string | null;
  /** Such as Yahoo, which only links to the website. */
  found_through: string | null;
  /** Another website with the same story, whose text this is. */
  text_from: string | null;
  /** Its page was not read yet. */
  readable: boolean;
  note: string | null;
  tellers: Teller[];
  marks: Mark[];
  /** The sentences with the most important numbers. */
  facts: string[];
  /** How often ratings of this website's and this author's news came true. */
  site: RatingRecord[];
  by: RatingRecord[];
};

export type NextEarnings = { day: string; when: string; estimate: number | null };

/** An instrument, also one outside the watchlist, with its price now. */
export type InstrumentCard = {
  symbol: string;
  offered_as: string | null;
  name: string;
  asset_class: string;
  price_decimals: number;
  watched: boolean;
  price: number | null;
  ask: number | null;
  points: number | null;
  percent: number | null;
  time: string | null;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number | null;
  year_low: number | null;
  year_high: number | null;
  today: Bar[];
  /** The average of the ratings of 7 days, and how many there were. */
  mood: number | null;
  news: number;
  next_earnings: NextEarnings | null;
};
export type MoodDay = { day: string; mood: number | null; news: number };
export type InstrumentPage = { days: Bar[]; moods: MoodDay[]; coming: CalendarEvent[] };
export type CompanyFigures = {
  company: string;
  industry: string;
  currency: string;
  market_value: number | null;
  pe: number | null;
  forward_pe: number | null;
  earnings_per_share: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  sales_growth: number | null;
  dividend: number | null;
  beta: number | null;
  buy: number;
  hold: number;
  sell: number;
  last_actual: number | null;
  last_estimate: number | null;
  last_quarter: string;
  next_earnings: NextEarnings | null;
  taken_at: string;
};

export type NewsFilter = {
  watchlist?: boolean;
  crypto?: boolean;
  symbol?: string;
  /** False: only news that is directly about the watchlist or the symbol. */
  moves?: boolean;
  /** Any instrument, by its name at IC Markets. */
  about?: string;
  kind?: string;
  source?: string;
  urgent?: boolean;
  /** Only news with its whole text. */
  full_text?: boolean;
  /** Only news of 24 hours after which the price went the other way. */
  against?: boolean;
  saved?: boolean;
  search?: string;
};

/** Different stories of the last 24 hours about one instrument. */
export type MoodCount = { symbol: string; good: number; bad: number; neutral: number };

/** An instrument outside the watchlist with much more news than usual. */
export type Talked = { symbol: string; name: string; asset_class: string; today: number; usual: number; mood: number | null };
export type NewNews = { watchlist: number; all: number; crypto: number };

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
  | "1m" | "2m" | "3m" | "5m" | "10m" | "15m" | "30m" | "45m" | "1h" | "2h" | "3h" | "4h" | "6h" | "12h"
  | "1d" | "1w" | "1mo" | "3mo" | "6mo" | "12mo";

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

/** The backend writes its token into the page that it serves. The desktop shell picks the port and
 *  token itself, and in development they come from scripts/dev-browser.ps1. */
async function locateBackend(): Promise<Backend> {
  if (isTauri()) return invoke<Backend>("backend");
  const served = document.querySelector<HTMLMetaElement>('meta[name="mt-token"]');
  if (served) return { url: `${location.origin}/api`, token: served.content };
  const { VITE_API_URL: url, VITE_API_TOKEN: token } = import.meta.env;
  if (!url || !token) throw new Error("This page was not opened from Macro Terminal itself.");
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

/** The changes that this window is still sending. */
const writing = new Set<Promise<unknown>>();
/** Waits until they are sent, whether they worked or not. */
export const written = () => Promise.allSettled([...writing]);

/** `seconds` is how long the answer may take. */
function request<T>(method: string, path: string, body?: unknown, seconds = 30): Promise<T> {
  const sent = send<T>(method, path, body, seconds);
  if (method !== "GET" && !path.startsWith("/closing/")) {
    writing.add(sent);
    const done = () => writing.delete(sent);
    void sent.then(done, done);
  }
  return sent;
}

async function send<T>(method: string, path: string, body: unknown, seconds: number): Promise<T> {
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
  // The app was started again, and has a new token and perhaps a new version of this page.
  if (response.status === 401 && target.url === `${location.origin}/api`) location.reload();
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (HTTP ${response.status}).`);
  }
  return data as T;
}

/** Sends a large file, and says how much of it is there (0 to 1). `fetch` cannot tell that. */
async function upload(file: File, onSent: (part: number) => void) {
  const target = await findBackend();
  await new Promise<void>((done, failed) => {
    const sending = new XMLHttpRequest();
    sending.open("PUT", `${target.url}/restore/file`);
    sending.setRequestHeader("X-MT-Token", target.token);
    sending.upload.onprogress = (event) => onSent(event.loaded / (event.total || 1));
    sending.onerror = () => failed(new BackendUnreachable());
    sending.onload = () => {
      if (sending.status < 300) return done();
      let detail = `Request failed (HTTP ${sending.status}).`;
      try {
        detail = (JSON.parse(sending.responseText) as { detail?: string }).detail ?? detail;
      } catch {
        // No answer of the backend itself.
      }
      failed(new Error(detail));
    };
    sending.send(file);
  });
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

const queryOf = ({ symbol, watched }: Which) => new URLSearchParams({ symbol, watched: String(watched) });

export const api = {
  health: () => request<Health>("GET", "/health"),
  startup: () => request<StartupStep[]>("GET", "/startup"),
  photo: () => request<{ key: boolean; photo: Photo | null }>("GET", "/start/photo"),
  photoUsed: (download: string) => request<boolean>("POST", "/start/photo/used", { download }),
  sayings: () => request<Saying[]>("GET", "/start/sayings", undefined, 90),
  finishWriting: () => request<{ ok: boolean; message: string }>("POST", "/closing/database", undefined, 4),
  closeMetatrader: () => request<{ ok: boolean; message: string }>("POST", "/closing/metatrader", undefined, 4),
  retryStartup: () => request<null>("POST", "/startup/retry"),
  instruments: () => request<Instrument[]>("GET", "/instruments"),
  searchSymbols: (search: string) => request<Offered[]>("GET", `/symbols?search=${encodeURIComponent(search)}`),
  addInstrument: ({ symbol, source }: Pick<Offered, "symbol" | "source">) =>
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
  notifications: () => request<Notification[]>("GET", "/bell"),
  markNotificationsSeen: (last: number) => request<null>("POST", "/bell/seen", { last }),
  clouds: () => request<Cloud[]>("GET", "/clouds"),
  backups: () => request<BackupFolder>("GET", "/backups"),
  /** Where the browser can download it. It is right for some minutes. */
  backupAddress: async (name: string) => (await findBackend()).url + (await request<string>("POST", `/backups/${name}/ticket`)),
  restore: () => request<RestoreStatus>("GET", "/restore"),
  bringBack: upload,
  useBackup: () => request<null>("POST", "/restore/use", undefined, 60),
  forgetBackup: () => request<null>("DELETE", "/restore", undefined, 60),
  goBackTo: (name: string) => request<null>("POST", `/restore/kept/${name}/use`, undefined, 60),
  deleteKept: (name: string) => request<null>("DELETE", `/restore/kept/${name}`, undefined, 60),
  choices: () => request<{ at: string | null; values: Record<string, string> }>("GET", "/choices"),
  saveChoices: (values: Record<string, string>) => request<string>("PUT", "/choices", { values }),
  openBackups: () => request<null>("POST", "/backups/open"),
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
    if (filter.moves === false) query.set("moves", "false");
    return request<Headline[]>("GET", `/news?${query}`);
  },
  newsMoods: () => request<MoodCount[]>("GET", "/news/moods"),
  /** How much came to each tab since the time it was looked at. */
  newNews: (seen: Record<keyof NewNews, string>, moves: boolean) =>
    request<NewNews>("GET", `/news/new?${new URLSearchParams({ watchlist: seen.watchlist, everything: seen.all, crypto: seen.crypto, moves: String(moves) })}`),
  mostTalked: () => request<Talked[]>("GET", "/news/talked"),
  story: (id: number) => request<Story>("GET", `/news/${id}`),
  /** For an item without a comment. It takes some seconds. */
  explainNews: (id: number) => request<Story>("POST", `/news/${id}/comment`, undefined, 180),
  markRead: (id: number) => request<null>("POST", `/news/${id}/read`),
  keepNews: (id: number, saved: boolean, note: string | null) => request<null>("PUT", `/news/${id}/saved`, { saved, note }),
  instrumentCard: (which: Which) => request<InstrumentCard>("GET", `/instrument?${queryOf(which)}`),
  instrumentPage: (which: Which) => request<InstrumentPage>("GET", `/instrument/page?${queryOf(which)}`),
  companyFigures: (which: Which) => request<CompanyFigures | null>("GET", `/instrument/figures?${queryOf(which)}`),
  newsNames: (symbol: string) => request<NewsNames>("GET", `/news/names?symbol=${encodeURIComponent(symbol)}`),
  saveNewsNames: (symbol: string, names: string[]) => request<NewsNames>("PUT", "/news/names", { symbol, names }),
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
  predictions: () => request<NewestPredictions>("GET", "/predictions"),
  predictionHistory: (filters: HistoryFilters) => {
    const wanted = Object.entries(filters).filter(([, value]) => value !== "").map(([name, value]) => [name, String(value)]);
    return request<PredictionHistory>("GET", `/predictions/history?${new URLSearchParams(wanted)}`);
  },
  predictionContest: (kind: Kind, ahead: number, against: boolean) => request<Contest>("GET", `/predictions/contest?${new URLSearchParams({ kind, ahead: `${ahead}`, against: `${against}` })}`),
  predictionPatterns: ({ kind, ahead, against, method }: Goal, tests: boolean) =>
    request<Patterns>("GET", `/predictions/patterns?${new URLSearchParams({ kind, ahead: `${ahead}`, against: `${against}`, method: `${method}`, tests: `${tests}` })}`),
  chartPredictions: (symbol: string, ahead: number) => request<Calls>("GET", `/predictions/chart?${new URLSearchParams({ symbol, ahead: `${ahead}` })}`),
  newModels: () => request<Renewed[]>("GET", "/predictions/renewal"),
  decideAboutModels: (kind: Kind, number: number, use: boolean) => request<void>("POST", `/predictions/renewal/${kind}/${number}`, { use }),
  prediction: (id: number) => request<OpenedPrediction>("GET", `/predictions/${id}`),
  similarPredictions: (id: number, { ahead, against, method }: Goal) =>
    request<Similar[]>("GET", `/predictions/${id}/similar?${new URLSearchParams({ ahead: `${ahead}`, against: `${against}`, method: `${method}` })}`),
  predictionPath: (id: number, method: number) => request<PredictionPath>("GET", `/predictions/${id}/path?method=${method}`),
  savePredictionNote: (id: number, note: string) => request<void>("PUT", `/predictions/${id}/note`, { note }),
  signals: ({ symbol, session, side, result, skip }: SignalFilters) => request<SignalPage>("GET", `/signals?${new URLSearchParams({ symbol, session, side, result, skip: `${skip}` })}`),
  signal: (id: number) => request<OpenedSignal>("GET", `/signals/${id}`),
  doubts: ({ source, doubt, state, symbol, skip }: DoubtFilters) => request<DoubtPage>("GET", `/strategies/orb/doubts?${new URLSearchParams({ source, doubt, state, symbol, skip: `${skip}` })}`),
  reviewTrade: (wanted: ReviewWanted) => request<void>("PUT", "/strategies/orb/reviews", wanted),
  strategy: () => request<Strategy>("GET", "/strategies/orb"),
  strategyResults: ({ days, session, side, kind }: ResultFilters) => request<Results>("GET", `/strategies/orb/results?${new URLSearchParams({ days: `${days}`, session, side, kind })}`),
  /** The same charts for the trades on older prices. */
  strategyBacktest: ({ session, side, kind }: ResultFilters, period: BacktestPeriod) => request<Results>("GET", `/strategies/orb/backtest?${new URLSearchParams({ period, session, side, kind })}`),
  /** Every instrument in every session, from the stored trades. */
  strategyGrid: (source: TradeSource, { days, session, side, kind }: ResultFilters, period: BacktestPeriod) => request<SessionGrid>("GET", `/strategies/orb/grid?${new URLSearchParams({ source, days: `${days}`, period, session, side, kind })}`),
  accounts: () => request<Account[]>("GET", "/paper"),
  account: (id: number) => request<AccountAnalysis>("GET", `/paper/${id}`),
  accountTrades: (id: number, state: "open" | "closed" | "left", skip: number) => request<TradePage>("GET", `/paper/${id}/trades?${new URLSearchParams({ state, skip: `${skip}` })}`),
  makeAccount: (wanted: AccountWanted) => request<{ id: number }>("POST", "/paper", wanted),
  changeAccount: (id: number, wanted: AccountWanted) => request<void>("PUT", `/paper/${id}`, wanted),
  deleteAccount: (id: number) => request<void>("DELETE", `/paper/${id}`),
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
  agenda: (symbol: string, timezone: string) =>
    request<Agenda>("GET", `/calendar/agenda?symbol=${encodeURIComponent(symbol)}&timezone=${encodeURIComponent(timezone)}`),
  /** The important events for a chart of this instrument, the oldest first. */
  chartEvents: (symbol: string, start: Date) =>
    request<CalendarEvent[]>("GET", `/calendar/marks?${new URLSearchParams({ symbol, start: start.toISOString() })}`),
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
  else openTab("charts", chartPath(symbol));
}

/** Show the news window, with this item if there is one, in the news of this instrument. */
export async function openNews(id: number | null, symbol: string) {
  askForNews({ id, symbol });
  if (isTauri()) await invoke("open_news");
  else openTab("news", newsPath({ id, symbol }));
}

/** Show the window with one instrument. */
export async function openInstrument(which: Which) {
  askForInstrument(which);
  if (isTauri()) await invoke("open_instrument");
  else openTab("instrument", instrumentPath(which));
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
        if (timer) await api.health(); // finds out when this page is too old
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
