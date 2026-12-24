import type { Instrument, Quote } from "@/lib/api";

export const STATE_TEXT = {
  live: "Live",
  delayed: "About 10 minutes late",
  idle: "No new price: the market is probably closed",
  stale: "Not connected. This is the last price received",
};

export const SOURCE_TEXT = {
  icmarkets: "IC Markets",
  yahoo: "Yahoo Finance",
  calculated: "calculated from six currency pairs",
};

export const formatPrice = (value: number, i: Instrument) =>
  value.toLocaleString("en-US", { minimumFractionDigits: i.price_decimals, maximumFractionDigits: i.price_decimals });
export const sign = (value: number) => (value >= 0 ? "+" : "−");
export const formatPercent = (value: number) => `${sign(value)}${Math.abs(value).toFixed(2)}%`;
export const formatPoints = (value: number, i: Instrument) => sign(value) + formatPrice(Math.abs(value), i);
export const changeTone = (value: number) => (value >= 0 ? "text-positive" : "text-destructive");

export type Change = { points: number; percent: number };

export const changeSince = (quote: Quote, close: number | null): Change | null =>
  close ? { points: quote.bid - close, percent: (quote.bid / close - 1) * 100 } : null;

export function changeToday(quote: Quote, i: Instrument) {
  if (quote.change_pct == null) return null;
  // The percentage is rounded, so the close it was measured from is, too.
  return changeSince(quote, Number((quote.bid / (1 + quote.change_pct / 100)).toFixed(i.price_decimals)));
}
