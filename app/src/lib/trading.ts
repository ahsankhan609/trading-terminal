import { useEffect, useRef, useState } from "react";
import { type Instrument, openInstrument } from "@/lib/api";
import type { Which } from "@/lib/instrument";
import { repeat } from "@/lib/shown";

export type MarketKind = "share" | "index" | "metal" | "energy" | "fx";
/** win: it reached 1.5R. half: it reached only 1R, where a half was closed. Both are won. */
export type Result = "win" | "half" | "loss" | "void";
/** Why the engine doubts a trade. */
export type Doubt = "hair" | "order" | "hole" | "size" | "spread" | "entry";
export const DOUBTS: Record<Doubt, { name: string; about: string }> = {
  hair: { name: "Decided by a hair", about: "With its levels 2% of the risk nearer or further, it would have ended differently. Look if a candle really closed beyond the stop, or really touched the level." },
  order: { name: "Order unknown", about: "One 5-minute candle touched the emergency stop and also 1R or 1.5R. The app counts the stop. A 1-minute chart shows which came first." },
  hole: { name: "Missing candles", about: "Candles are missing while the trade was open, so a stop or a target could have been reached unseen." },
  size: { name: "Unusual size", about: "It lost more than 2R or won more than 10R. Mostly a jump of the price, sometimes a wrong price." },
  spread: { name: "Wide spread", about: "The spread was more than a quarter of the risk, so the costs decide more than the price." },
  entry: { name: "Entry by a hair", about: "The candle of the signal closed outside the box by less than 2% of the risk. Another chart may show no breakout." },
};
export const DOUBT_KEYS = Object.keys(DOUBTS) as Doubt[];
/** What the user decided about a trade. */
export type Verdict = "right" | "wrong";
export type Source = "live" | "backtest";
export type DoubtFilters = { source: Source; doubt: Doubt | ""; state: "" | "open" | "reopened" | Verdict; symbol: string; skip: number };
export type DoubtedTrade = Market & {
  /** Only of a live signal. */
  id: number | null;
  session: SessionKey;
  decimals: number;
  number: number;
  side: 1 | -1;
  at: string;
  entry: number;
  stop: number;
  emergency: number;
  /** This and the next four are null when it is open again. */
  closed_at: string | null;
  exit: number | null;
  result: Result | null;
  ended_by: Ending | null;
  r: number | null;
  doubts: Doubt[];
  verdict: Verdict | null;
  note: string;
  /** It was judged, but a new rule gave it another result. */
  changed: boolean;
  /** It was judged as `judged`, but a new rule keeps it open. */
  reopened: boolean;
  judged: Verdict | null;
};
export type DoubtPage = { count: number; rows: DoubtedTrade[]; trades: number; doubted: number; reopened: number; right: number; wrong: number; kinds: Partial<Record<Doubt, number>> };
export type ReviewWanted = { source: Source; symbol: string; session: SessionKey; at: string; verdict: Verdict | null; note: string };

/** Why a trade ended. */
export type Ending = "stop" | "emergency" | "breakeven" | "trail" | "session" | "split";
export type Market = { symbol: string; broker_symbol: string; name: string; kind: MarketKind };

/** Where a half is closed. */
export const oneR = ({ entry, stop }: { entry: number; stop: number }) => 2 * entry - stop;

/** ORB is one strategy, traded in three sessions. */
export type SessionKey = "asia" | "london" | "new-york";
type Session = {
  name: string;
  /** Whose clock the times below are of. */
  place: string;
  box: string;
  signals: string;
  hours: number;
  entries: string;
  markets: string;
};
export const SESSIONS: Record<SessionKey, Session> = {
  asia: { name: "Asia", place: "Tokyo", box: "09:00 to 09:30", signals: "09:35 to 15:30", hours: 6.5, entries: "No limit", markets: "Gold" },
  london: { name: "London", place: "London", box: "08:00 to 08:30", signals: "08:35 to 16:00", hours: 8, entries: "No limit", markets: "US100, US500, gold, silver, WTI, Brent" },
  "new-york": { name: "New York", place: "New York", box: "09:30 to 10:00", signals: "10:05 to 15:55", hours: 6.5, entries: "2 a day", markets: "The same six, 10 currency pairs and 121 American shares" },
};
export const SESSION_KEYS = Object.keys(SESSIONS) as SessionKey[];

/** Instruments that are compared with each other: their costs and results differ. */
export type MarketGroup = "other" | "fx" | "share";
export const GROUPS: Record<MarketGroup, string> = { other: "Indices, metals and oil", fx: "Forex", share: "Shares" };
export const GROUP_KEYS = Object.keys(GROUPS) as MarketGroup[];
export const groupOf = (kind: MarketKind | undefined): MarketGroup => (kind === "share" || kind === "fx" ? kind : "other");

export type SignalRow = Market & {
  id: number;
  session: SessionKey;
  decimals: number;
  /** Which entry of the session it is, from 1. */
  number: number;
  /** 1: buy, -1: sell. */
  side: 1 | -1;
  at: string;
  /** Found too late to be traded, because the app was not running. */
  late: boolean;
  /** The accounts that skipped it, each on a line with its reason. */
  skipped: string | null;
  entry: number;
  stop: number;
  /** Where a touch ends the trade at once. */
  emergency: number;
  target: number;
  box_high: number;
  box_low: number;
  /** When a half was closed at 1R, and the stop went to the entry. */
  moved_at: string | null;
  /** What that half was closed at. */
  half: number | null;
  /** When 1.5R was reached, and the stop began to follow the price. */
  ran_at: string | null;
  /** Where that stop is, or was at the end. A candle has to close beyond it. */
  trail: number | null;
  closed_at: string | null;
  exit: number | null;
  result: Result | null;
  ended_by: Ending | null;
  /** Of both halves together, in risks, after the spread. */
  r: number | null;
  /** Why it deserves a second look. Empty also while it is open. */
  doubts: Doubt[];
};
export type Count = {
  /** Empty: all. */
  session: SessionKey | "";
  symbol: string;
  buys: number;
  buys_won: number;
  buys_lost: number;
  /** Of the won ones: only 1R, not 1.5R. */
  buys_half: number;
  sells: number;
  sells_won: number;
  sells_lost: number;
  sells_half: number;
  r: number;
};
export type SignalFilters = { symbol: string; session: SessionKey | ""; side: "" | "buy" | "sell"; result: "" | "open" | "won" | "win" | "half" | "loss" | "late" | "skipped"; skip: number };
export type SignalPage = { count: number; rows: SignalRow[]; markets: Count[]; total: Count; skipped: { signals: number; won: number; lost: number; r: number }; ok: boolean; message: string; read_until: string | null };
export type OpenedSignal = {
  row: SignalRow;
  /** Seconds, open, high, low, close. */
  candles: [number, number, number, number, number][];
  /** All signals of this instrument on that day, in all sessions, the oldest first. */
  day: SignalRow[];
  /** When the sessions of these signals opened. */
  opens: Partial<Record<SessionKey, string>>;
  /** What an open trade could be closed at. */
  now: number | null;
  review: { verdict: Verdict; note: string; changed: boolean } | null;
  taken: { id: number; name: string; currency: string; state: TradeState; reason: string; units: number | null; profit: number | null }[];
};
type Tested = { wins: number; halves: number; losses: number; r: number };
export type Backtest = { since: string; buy: Tested; sell: Tested };
/** One sentence of the rules. The last change marks what it added, and keeps what it replaced. */
export type StrategyLine = { section: string; text: string; fresh: boolean; removed: boolean };
/** One version of the rules, and what it did on older prices. `first`: the instruments that are in all versions. */
export type StrategyVersion = {
  version: number; decided_at: string; name: string;
  results: { session: SessionKey; first: boolean; trades: number; won: number; r: number; worst: number | null }[];
};
export type Strategy = { changed_at: string; tested_at: string; lines: StrategyLine[]; versions: StrategyVersion[]; markets: Market[]; sessions: Record<SessionKey, { live: Count[]; total: Count; backtest: Record<string, Backtest>; }> };

/** One group of signals on the Dashboard. The four parts add up to its signals. */
export type Stat = {
  name: string;
  /** The long name of an instrument. */
  title: string;
  signals: number;
  wins: number;
  halves: number;
  losses: number;
  /** Or cancelled by a share split. */
  open: number;
  win_rate: number | null;
  average: number | null;
  r: number;
};
export type Standing = { about: string; name: string; closed: number; win_rate: number; average: number };
export type Results = {
  total: Stat;
  profit_factor: number | null;
  losses_in_a_row: number;
  /** The deepest one of the sum, in risks. */
  fall: number;
  since: string | null;
  /** The most signals first. */
  instruments: Stat[];
  /** markets: how many it watches. per_market: signals of one instrument on one day. */
  sessions: (Stat & { key: SessionKey; markets: number; per_market: number | null })[];
  /** Seconds, the sum of all, and of Asia, London and New York. */
  curve: [number, number, number, number, number][];
  spread: { start: number; end: number; count: number }[];
  sides: Stat[];
  entries: Stat[];
  hours: Stat[];
  boxes: Stat[];
  held: Stat[];
  days: Stat[];
  /** What the days are. Weeks are named by their Monday, months by their first day. */
  step: "day" | "week" | "month";
  found: Stat[];
  best: Standing[];
  worst: Standing[];
};
/** Some of the closed trades of a box of the grid. */
export type Part = { closed: number; won: number; r: number };
/** One instrument in one session. */
export type GridCell = {
  symbol: string;
  name: string;
  session: SessionKey;
  signals: number;
  wins: number;
  halves: number;
  losses: number;
  /** Or cancelled by a share split. */
  open: number;
  /** The sum of all results above zero, and of all below it, in risks. */
  earned: number;
  lost: number;
  r: number;
  buys: Part;
  sells: Part;
  /** Before and after the middle of the time of its instrument. */
  early: Part;
  late: Part;
  /** With a closed trade. */
  days: number;
  /** How many times its usual error the average day is away from zero. */
  sure: number | null;
  /** R in each of the days or weeks of the grid. */
  series: number[];
};
export type Grid = { since: string | null; until: string | null; step: "day" | "week"; starts: string[]; cells: GridCell[] };
export type ResultFilters = { days: number; session: SessionKey | ""; side: "" | "buy" | "sell"; kind: "" | MarketGroup };
/** Older prices: all, or those before and since September 2025, when the candles of IC Markets for currencies begin. */
export type BacktestPeriod = "" | "old" | "new";

export type AccountWanted = {
  name: string;
  notes: string;
  currency: string;
  start_balance: number;
  sessions: SessionKey[];
  /** Which instruments it trades. Empty: all. */
  markets: string[];
  /** Parts, such as 0.0025 for 0.25%. */
  risk: number;
  most_risk: number;
  commission: "order" | "unit" | "percent";
  commission_buy: number;
  commission_sell: number;
  /** Part of the spread. */
  slippage: number;
  nights: boolean;
};
export type Account = AccountWanted & {
  id: number;
  created_at: string;
  /** It has traded, so only its name and notes can change. */
  fixed: boolean;
  balance: number;
  equity: number;
  open_trades: number;
  open_risk: number;
  leverage: number;
  closed_trades: number;
  win_rate: number | null;
};
export type Score = { trades: number; wins: number; halves: number; losses: number; win_rate: number | null; profit: number; r: number | null; profit_factor: number | null };
export type Group = Score & { name: string };
export type Analysis = {
  account: Account;
  score: Score;
  facts: {
    best: number | null;
    worst: number | null;
    average_win: number | null;
    average_loss: number | null;
    drawdown: number;
    drawdown_part: number;
    wins_in_a_row: number;
    losses_in_a_row: number;
    held: number | null;
    commission: number;
    nights: number;
    skipped: number;
    missed: number;
  };
  /** Seconds, balance, equity. */
  curve: [number, number, number][];
  months: { month: string; profit: number; growth: number }[];
  sessions: Group[];
  sides: Group[];
  entries: Group[];
  markets: Group[];
  weekdays: Group[];
  hours: Group[];
};
export type TradeState = "open" | "closed" | "skipped" | "missed";
export type Trade = Market & {
  id: number;
  session: SessionKey;
  decimals: number;
  number: number;
  side: 1 | -1;
  at: string;
  stop: number;
  target: number;
  entry: number;
  moved_at: string | null;
  ran_at: string | null;
  trail: number | null;
  state: TradeState;
  reason: string;
  units: number | null;
  price: number | null;
  risked: number | null;
  commission: number | null;
  nights: number | null;
  closed_at: string | null;
  exit: number | null;
  /** What was closed at 1R. */
  half_units: number | null;
  half_exit: number | null;
  half_profit: number | null;
  /** Of an open trade: as if it was closed now. With the half that was closed before. */
  profit: number | null;
  now?: number;
  result: Result | null;
  ended_by: Ending | null;
};
export type TradePage = { count: number; rows: Trade[] };

export const CURRENCIES = ["USD", "EUR", "GBP", "AUD", "NZD", "CHF", "CAD", "JPY"];
export const PLAYGROUND: AccountWanted = {
  name: "", notes: "", currency: "USD", start_balance: 100_000, sessions: SESSION_KEYS, markets: [], risk: 0.0025, most_risk: 0.05,
  commission: "order", commission_buy: 1, commission_sell: 1, slippage: 0, nights: true,
};

/** "US100, GOLD", or how many when there are too many to read. */
export const marketsText = (markets: string[]) => (!markets.length ? "All" : markets.length > 4 ? `${markets.length} chosen` : markets.join(", "));
export const sessionsText = (keys: SessionKey[]) => (keys.length === SESSION_KEYS.length ? "All" : keys.map((key) => SESSIONS[key].name).join(", "));
export const winRate = (won: number, lost: number) => (won + lost ? won / (won + lost) : null);
/** Of all signals of a count. */
export const rateOf = (c: Count) => winRate(c.buys_won + c.sells_won, c.buys_lost + c.sells_lost);
/** Of all closed signals of a count, in risks. */
export const averageOf = (c: Count) => {
  const closed = c.buys_won + c.buys_lost + c.sells_won + c.sells_lost;
  return closed ? c.r / closed : null;
};
export const percent = (part: number | null, digits = 0) => (part === null ? "–" : `${(part * 100).toFixed(digits)}%`);
const sign = (value: number, text: string) => (Number(text.replace(/[^\d]/g, "")) === 0 ? text : `${value < 0 ? "−" : "+"}${text}`);
/** "+1.50R" */
export const rText = (r: number | null, digits = 2) => (r === null ? "–" : `${sign(r, Math.abs(r).toFixed(digits))}R`);
export const growthText = (part: number) => sign(part, `${Math.abs(part * 100).toFixed(2)}%`);
export function money(value: number | null, currency: string, signed = false) {
  if (value === null) return "–";
  const text = new Intl.NumberFormat("en-US", { style: "currency", currency, currencyDisplay: "narrowSymbol" }).format(Math.abs(value));
  return signed ? sign(value, text) : value < 0 ? `−${text}` : text;
}
export const priceOf = (value: number | null, { decimals }: { decimals: number }) =>
  value === null ? "–" : value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
export const tone = (value: number | null) => (!value ? "" : value > 0 ? "text-positive" : "text-destructive");
/** How a trade ended, in words. */
export const ENDINGS: Record<Ending, string> = {
  stop: "Stop: a candle closed at the middle of the box or beyond",
  emergency: "Emergency exit: the price touched 1.5R against the trade",
  breakeven: "Breakeven: a candle closed at the entry or beyond",
  trail: "3 ATR stop: a candle closed beyond it",
  session: "End of the session",
  split: "Share split",
};
/** The same for the chart, in one or two words. */
export const SHORT_ENDINGS: Record<Ending, string> = { stop: "Stop", emergency: "Emergency exit", breakeven: "Breakeven", trail: "3 ATR stop", session: "Session end", split: "Split" };
export const RESULTS: Record<Result, string> = { win: "1.5R or more", half: "Below 1.5R", loss: "Stop", void: "Cancelled: share split" };

type Named = Pick<Market, "symbol" | "broker_symbol" | "kind">;

/** Which page an instrument has, also when it is not in the watchlist. */
export function whichOf(market: Named, instruments: Instrument[]): Which {
  const ours = market.kind === "share" ? market.broker_symbol : market.symbol;
  const watched = instruments.some((i) => i.symbol === ours);
  return { symbol: watched ? ours : market.broker_symbol, watched };
}

export function openMarket(market: Named, instruments: Instrument[]) {
  void openInstrument(whichOf(market, instruments)).catch((e: unknown) => console.error("The instrument could not be opened.", e));
}

/**
 * Loads at once when the key changes, and again and again while the page can be seen. A new `version` only asks again:
 * what is on screen stays until the answer is there.
 */
export function usePolled<T>(key: string, load: () => Promise<T>, every = 3000, version?: number) {
  const [state, setState] = useState<{ key: string; data: T | null; error: string }>({ key, data: null, error: "" });
  const newest = useRef(load);
  newest.current = load;
  const [round, setRound] = useState(0);
  const known = useRef<number>(undefined);
  useEffect(() => {
    if (version === undefined || version === known.current) return;
    // The first one only comes after the page has loaded, and says nothing new.
    if (known.current !== undefined) setRound((n) => n + 1);
    known.current = version;
  }, [version]);
  useEffect(() => {
    let stale = false;
    const end = repeat(async () => {
      try {
        const data = await newest.current();
        // The same answer stays the same object, so that nothing is drawn again.
        if (!stale) setState((old) => ({ key, data: old.key === key && JSON.stringify(old.data) === JSON.stringify(data) ? old.data : data, error: "" }));
      } catch (e) {
        if (!stale) setState((old) => ({ key, data: old.key === key ? old.data : null, error: (e as Error).message }));
      }
    }, every);
    return () => {
      stale = true;
      end();
    };
  }, [key, every, round]);
  const same = state.key === key;
  return { data: same ? state.data : null, error: same ? state.error : "", again: () => setRound((n) => n + 1) };
}
