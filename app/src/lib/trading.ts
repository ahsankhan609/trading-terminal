import { useEffect, useRef, useState } from "react";
import { type Instrument, openInstrument } from "@/lib/api";
import type { Which } from "@/lib/instrument";

export type MarketKind = "share" | "index" | "metal" | "energy";
/** win: it reached 1.5R. half: it reached only 1R, where a half was closed. Both are won. */
export type Result = "win" | "half" | "loss" | "void";
export type Market = { symbol: string; broker_symbol: string; name: string; kind: MarketKind };

/** Where a half is closed. */
export const oneR = ({ entry, stop }: { entry: number; stop: number }) => 2 * entry - stop;

export type StrategyKey = "orb" | "orb-asia" | "orb-london";
export const STRATEGY_NAMES: Record<StrategyKey, string> = { orb: "ORB", "orb-asia": "ORB Asia", "orb-london": "ORB London" };
/** Where the session is, and when its signals come there. */
export const STRATEGY_TIMES: Record<StrategyKey, { place: string; when: string; hours: number }> = {
  orb: { place: "New York", when: "on American trading days, from 10:05 to 15:55 in New York", hours: 6.5 },
  "orb-asia": { place: "Tokyo", when: "from 09:35 to 15:30 in Tokyo, from Monday to Friday", hours: 6.5 },
  "orb-london": { place: "London", when: "from 08:35 to 15:55 in London, from Monday to Friday", hours: 8 },
};

export type SignalRow = Market & {
  id: number;
  strategy: StrategyKey;
  decimals: number;
  /** Which entry of the day it is, from 1. */
  number: number;
  /** 1: buy, -1: sell. */
  side: 1 | -1;
  at: string;
  /** Found too late to be traded, because the app was not running. */
  late: boolean;
  entry: number;
  stop: number;
  target: number;
  box_high: number;
  box_low: number;
  /** When a half was closed at 1R, and the stop went to the entry. */
  moved_at: string | null;
  /** What that half was closed at. */
  half: number | null;
  /** When 1.5R was reached, and the stop began to follow the price. */
  ran_at: string | null;
  /** Where that stop is, or was at the end. */
  trail: number | null;
  closed_at: string | null;
  exit: number | null;
  result: Result | null;
  /** Of both halves together, in risks, after the spread. */
  r: number | null;
};
export type Count = {
  /** Empty: all. */
  strategy: StrategyKey | "";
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
export type SignalFilters = { symbol: string; side: "" | "buy" | "sell"; result: "" | "open" | "won" | "win" | "half" | "loss" | "late"; skip: number };
export type SignalPage = { count: number; rows: SignalRow[]; markets: Count[]; total: Count; ok: boolean; message: string; read_until: string | null };
export type OpenedSignal = {
  row: SignalRow;
  /** Seconds, open, high, low, close. */
  candles: [number, number, number, number, number][];
  opens: string;
  /** What an open trade could be closed at. */
  now: number | null;
  taken: { id: number; name: string; currency: string; state: TradeState; reason: string; units: number | null; profit: number | null }[];
};
type Tested = { wins: number; halves: number; losses: number; r: number };
type Backtest = { since: string; buy: Tested; sell: Tested };
export type Strategy = { markets: Market[]; live: Count[]; total: Count; backtest: Record<string, Backtest>; others: Partial<Record<StrategyKey, { markets: string[]; live: Count; backtest: Record<string, Backtest> }>> };

export type AccountWanted = {
  name: string;
  notes: string;
  currency: string;
  start_balance: number;
  strategies: StrategyKey[];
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
  sides: Group[];
  entries: Group[];
  markets: Group[];
  weekdays: Group[];
  hours: Group[];
};
export type TradeState = "open" | "closed" | "skipped" | "missed";
export type Trade = Market & {
  id: number;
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
};
export type TradePage = { count: number; rows: Trade[] };

export const CURRENCIES = ["USD", "EUR", "GBP", "AUD", "NZD", "CHF", "CAD", "JPY"];
export const PLAYGROUND: AccountWanted = {
  name: "", notes: "", currency: "USD", start_balance: 100_000, strategies: ["orb"], markets: [], risk: 0.0025, most_risk: 0.05,
  commission: "order", commission_buy: 1, commission_sell: 1, slippage: 0, nights: true,
};

/** "US100, GOLD", or how many when there are too many to read. */
export const marketsText = (markets: string[]) => (!markets.length ? "All" : markets.length > 4 ? `${markets.length} chosen` : markets.join(", "));
export const strategiesText = (keys: StrategyKey[]) => keys.map((key) => STRATEGY_NAMES[key]).join(", ");
export const winRate = (won: number, lost: number) => (won + lost ? won / (won + lost) : null);
export const percent = (part: number | null, digits = 0) => (part === null ? "–" : `${(part * 100).toFixed(digits)}%`);
const sign = (value: number, text: string) => (Number(text.replace(/[^\d]/g, "")) === 0 ? text : `${value < 0 ? "−" : "+"}${text}`);
/** "+1.50R" */
export const rText = (r: number | null) => (r === null ? "–" : `${sign(r, Math.abs(r).toFixed(2))}R`);
export const growthText = (part: number) => sign(part, `${Math.abs(part * 100).toFixed(2)}%`);
export function money(value: number | null, currency: string, signed = false) {
  if (value === null) return "–";
  const text = new Intl.NumberFormat("en-US", { style: "currency", currency, currencyDisplay: "narrowSymbol" }).format(Math.abs(value));
  return signed ? sign(value, text) : value < 0 ? `−${text}` : text;
}
export const priceOf = (value: number | null, { decimals }: { decimals: number }) =>
  value === null ? "–" : value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
export const tone = (value: number | null) => (!value ? "" : value > 0 ? "text-positive" : "text-destructive");
export const RESULTS: Record<Result, string> = { win: "1.5R or more", half: "Only 1R", loss: "Stop", void: "Cancelled: share split" };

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

/** Loads at once when the key changes, and again and again while the page can be seen. */
export function usePolled<T>(key: string, load: () => Promise<T>, every = 3000) {
  const [state, setState] = useState<{ key: string; data: T | null; error: string }>({ key, data: null, error: "" });
  const newest = useRef(load);
  newest.current = load;
  const [round, setRound] = useState(0);
  useEffect(() => {
    let stale = false;
    let timer: number;
    async function go() {
      if (!document.hidden) {
        try {
          const data = await newest.current();
          if (stale) return;
          // The same answer stays the same object, so that nothing is drawn again.
          setState((old) => ({ key, data: old.key === key && JSON.stringify(old.data) === JSON.stringify(data) ? old.data : data, error: "" }));
        } catch (e) {
          if (stale) return;
          setState((old) => ({ key, data: old.key === key ? old.data : null, error: (e as Error).message }));
        }
      }
      timer = window.setTimeout(go, every);
    }
    void go();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [key, every, round]);
  const same = state.key === key;
  return { data: same ? state.data : null, error: same ? state.error : "", again: () => setRound((n) => n + 1) };
}
