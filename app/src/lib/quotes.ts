import type { Instrument, Quote } from "@/lib/api";
import { formatShort, formatSpan } from "@/lib/time";

const STATE_TEXT = {
  live: "Live",
  delayed: "About 10 minutes late",
  idle: "No new price at the moment",
  stale: "Not connected. This is the last price received",
};

/** Such as "Closed for Christmas, opens Mon 28 Dec, 03:00 (in 2 d 17 h)". */
export function closedText(reason: string, opensAt: string | null, timezone: string) {
  if (!opensAt) return reason;
  const seconds = (Date.parse(opensAt) - Date.now()) / 1000;
  return `${reason}, opens ${formatShort(opensAt, timezone)}${seconds > 0 ? ` (in ${formatSpan(seconds)})` : ""}`;
}

export const stateText = (quote: Quote, timezone: string) =>
  quote.closed ? closedText(quote.closed, quote.opens_at, timezone) : STATE_TEXT[quote.state];

/** The market that opens next, when only crypto is traded. */
export function allClosed(quotes: Quote[], instruments: Instrument[]) {
  const crypto = new Set(instruments.filter((i) => i.asset_class === "crypto").map((i) => i.symbol));
  const others = quotes.filter((q) => !crypto.has(q.symbol));
  if (!others.length || others.some((q) => !q.closed || !q.opens_at)) return null;
  return others.reduce((a, b) => (Date.parse(b.opens_at!) < Date.parse(a.opens_at!) ? b : a));
}

export const SOURCE_TEXT = {
  icmarkets: "IC Markets",
  yahoo: "Yahoo Finance",
  calculated: "calculated from six currency pairs",
};

export const formatPrice = (value: number, i: Pick<Instrument, "price_decimals">) =>
  value.toLocaleString("en-US", { minimumFractionDigits: i.price_decimals, maximumFractionDigits: i.price_decimals });
export const sign = (value: number) => (value >= 0 ? "+" : "−");
export const formatPercent = (value: number) => `${sign(value)}${Math.abs(value).toFixed(2)}%`;
export const formatPoints = (value: number, i: Pick<Instrument, "price_decimals">) => sign(value) + formatPrice(Math.abs(value), i);
export const changeTone = (value: number) => (value >= 0 ? "text-positive" : "text-destructive");

export type Change = { points: number; percent: number };

export const changeSince = (quote: Quote, close: number | null): Change | null =>
  close ? { points: quote.bid - close, percent: (quote.bid / close - 1) * 100 } : null;

export function changeToday(quote: Quote, i: Instrument) {
  if (quote.change_pct == null) return null;
  // The percentage is rounded, so the close it was measured from is, too.
  return changeSince(quote, Number((quote.bid / (1 + quote.change_pct / 100)).toFixed(i.price_decimals)));
}
