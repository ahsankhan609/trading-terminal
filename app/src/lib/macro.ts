import { useEffect, useRef, useState } from "react";
import { nameOfDay } from "@/lib/calendar";

/** A day as "2026-12-24", and the value of it. */
export type Point = [string, number];
export type Words = { urdu: string; english: string };

export type Chance = { low: number; high: number; chance: number };
export type Meeting = { day: string; rate: number; change: number; lower: number; same: number; higher: number; chances: Chance[] };
export type Fed = {
  low: number;
  high: number;
  effective: number;
  day: string;
  meetings: Meeting[];
  past: { day: string; lower: number; same: number; higher: number; rate: number }[];
};

export type Group = "rates" | "inflation" | "jobs" | "growth" | "stress" | "money";
export type Figure = Words & {
  id: string;
  name: string;
  group: Group;
  unit: string;
  digits: number;
  mark: number | null;
  daily: boolean;
  value: number | null;
  day: string | null;
  released: string | null;
  before: number | null;
  week: number | null;
  month: number | null;
  year: number | null;
  rank: number | null;
  spark: number[];
};
export type FigureDetails = { figure: Figure; points: Point[]; recessions: [string, string][] };

export type Side = { who: string; long: number; short: number; net: number; week: number | null };
export type Position = {
  code: string;
  name: string;
  symbol: string;
  /** The instrument falls when this future rises. */
  against: boolean;
  financial: boolean;
  day: string;
  open_interest: number;
  net: number;
  share: number;
  week: number | null;
  rank: number | null;
  sides: Side[];
};
/** How often the price of a market went the way of one group: so many weeks, of so many. */
export type Habit = { who: string; same_week: [number, number]; same_week_is_luck: boolean; week_after: [number, number]; week_after_is_luck: boolean };
export type PositionDetails = { position: Position; habits: Habit[]; past: [string, number, number][] };

export type Fact = { value: number; day: string; before: number | null; since: string };
export type Country = {
  currency: string;
  rate: Fact | null;
  inflation: Fact | null;
  core: Fact | null;
  unemployment: Fact | null;
  growth: Fact | null;
  real: number | null;
  next_decision: string | null;
};
export type MacroPage = { fed: Fed | null; figures: Figure[]; positions: Position[]; countries: Country[]; fred: boolean };

export type Pair = { a: string; b: string; values: (number | null)[]; changed: boolean };
export type Relations = { windows: number[]; names: { id: string; name: string }[]; pairs: Pair[]; day: string | null };
export type Impact = {
  symbol: string;
  release: string;
  count: number;
  average: number;
  up: number;
  usual: number | null;
  typical: number;
  chance: boolean;
};
export type Impacts = { symbols: string[]; releases: string[]; found: Impact[] };
export type Season = {
  symbol: string;
  source: string;
  first: number;
  now: number | null;
  months: { month: number; count: number; average: number; middle: number; up: number; chance: boolean }[];
};
/** Prices of one source. Older ones continue it, each as a part of its own. */
export type PricePart = { source: string; points: Point[] };

export type InstrumentView = {
  symbol: string;
  price: number | null;
  direction: "up" | "down" | "unclear";
  sure: "low" | "medium" | "high";
  summary: Words;
  economy: Words;
  positions: Words;
  news: Words;
  patterns: Words;
  /** Not in the older reports. */
  missed: Words | null;
  speaks_for_rise: Words[];
  speaks_for_fall: Words[];
  levels: { price: number; name: string; why: Words }[];
  would_change: Words[];
};
export type Overview = Record<"headline" | "fed" | "economy" | "stress" | "positions" | "news" | "watch", Words> & { missed: Words | null };
export type Report = {
  id: number;
  written_at: string;
  symbols: string[];
  model: string;
  small: boolean;
  content: { overview: Overview; instruments: InstrumentView[]; unknown: string[] };
};
export type ListedReport = { id: number; written_at: string; symbols: string[]; headline: Words };
/** Which models write. */
export type How = "strong" | "small";
export type ReportProgress = {
  running: boolean;
  /** No model is free. */
  waiting: boolean;
  /** When they are asked again. */
  again_at: string | null;
  done: number;
  of: number;
  doing: string;
  error: string;
  last: number | null;
};

/** A report about one thing on the screen. It is never saved. */
export type AnalystReport = {
  headline: Words;
  summary: Words[];
  sections: { id: string; name: string; text: Words }[];
  views: { market: string; leaning: "up" | "down" | "unclear"; text: Words }[];
  terms: { term: string; meaning: Words }[];
  unknown: string[];
};
export type AnalystQuestion = { question: string; answer: Words | null; model: string; unknown: string[]; error: string };
export type Analysis = {
  topic: string;
  /** "waiting": no model is free. */
  status: "none" | "writing" | "waiting" | "ready";
  /** When they are asked again. */
  again_at: string | null;
  written_at: string | null;
  model: string;
  small: boolean;
  report: AnalystReport | null;
  /** There are newer numbers now. */
  outdated: boolean;
  error: string;
  questions: AnalystQuestion[];
};

/** -0.0 is shown as 0. */
const cleaned = (value: number, digits: number) => (Number(value.toFixed(digits)) === 0 ? 0 : value);
const text = (value: number, digits: number) =>
  Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** "4.25%", "181 K", "$5.89 T" or "−0.85" */
export function valueText(value: number | null | undefined, unit: string, digits: number) {
  if (value === null || value === undefined) return "–";
  const clean = cleaned(value, digits);
  const sign = clean < 0 ? "−" : "";
  if (unit === "T$") return `${sign}$${text(clean, digits)} T`;
  return `${sign}${text(clean, digits)}${unit === "%" ? "%" : unit && ` ${unit}`}`;
}

/** The same with its sign. A change of a percentage is in points, so it has no % of its own. */
export function changeText(value: number | null | undefined, unit: string, digits: number) {
  if (value === null || value === undefined) return "–";
  const clean = cleaned(value, digits);
  return `${clean > 0 ? "+" : ""}${valueText(clean, unit === "%" ? "" : unit, digits)}`;
}

export const wholeText = (value: number) => valueText(value, "", 0);
export const percentText = (share: number) => (share > 0 && share < 0.01 ? "<1%" : `${Math.round(share * 100)}%`);

/** "24 Dec 2026", or "Nov 2026" for a figure about a month. */
export const dayText = (day: string, daily = true) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...(daily && { day: "numeric" }), month: "short", year: "numeric" }).format(new Date(day));

export const shortDay = (day: string) => nameOfDay(day, "short");
export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const EXTREME = 0.95;
export const isExtreme = (rank: number | null) => rank !== null && (rank >= EXTREME || rank <= 1 - EXTREME);

/** Loads again when the key changes. The old data stays until the new is there. */
export function useLoaded<T>(key: string, load: () => Promise<T>): { data: T | null; error: string; key: string } {
  const [state, setState] = useState<{ data: T | null; error: string; key: string }>({ data: null, error: "", key: "" });
  const newest = useRef(load);
  newest.current = load;
  useEffect(() => {
    let stale = false;
    newest.current().then(
      (data) => !stale && setState({ data, error: "", key }),
      (e: Error) => !stale && setState((old) => ({ ...old, error: e.message, key })),
    );
    return () => void (stale = true);
  }, [key]);
  return state;
}
