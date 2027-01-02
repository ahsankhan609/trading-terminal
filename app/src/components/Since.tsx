import { createContext, useContext } from "react";
import { moodOf } from "@/components/Mood";
import type { Headline, Instrument, Quote } from "@/lib/api";
import { CLEAR } from "@/lib/meaning";
import { changeTone, formatPercent, formatPrice, stateText } from "@/lib/quotes";
import { formatShort } from "@/lib/time";

/** The live quotes by symbol, for what the price did since a news item. */
export const QuotesContext = createContext(new Map<string, Quote>());

const STILL = 0.05; // percent, as in news_prices.py

/** What the price did since the news. `way`: whether it went as the news was rated, null when that cannot be said. */
function sinceNews(item: Headline, symbol: string, quote: Quote | undefined) {
  const n = item.symbols.indexOf(symbol);
  const price = item.prices[n] ?? null;
  const from = item.price_times[n] ?? null;
  // A market that has not traded since the news has not answered it.
  if (!quote || price === null || from === null || Date.parse(quote.time) <= Date.parse(item.published_at)) return null;
  const exact = (quote.bid / price - 1) * 100;
  const change = Math.abs(exact) < 0.005 ? 0 : exact; // what is written as 0.00 % has no sign and no colour
  const mood = moodOf(item, symbol);
  const way = mood !== null && Math.abs(mood) >= CLEAR && Math.abs(change) >= STILL ? Math.sign(mood) === Math.sign(change) : null;
  return { price, from, change, way };
}

function Sign({ way, title }: { way: boolean; title: string }) {
  return (
    <span role="img" aria-label={title} title={title} className={way ? "text-positive" : "text-destructive"}>
      {way ? "✓" : "✗"}
    </span>
  );
}

const wayText = (way: boolean, change: number) =>
  `${formatPercent(change)} since the news: the price went ${way ? "the way of the rating" : "the other way"}. Something else can have moved it`;

/** In the list: only whether the price went the way of the rating. Nothing while that cannot be said. */
export function Way({ item, symbol }: { item: Headline; symbol: string }) {
  const since = sinceNews(item, symbol, useContext(QuotesContext).get(symbol));
  if (!since || since.way === null) return null;
  return <span className="ml-1"><Sign way={since.way} title={wayText(since.way, since.change)} /></span>;
}

type Props = { item: Headline; symbol: string; instrument: Instrument | undefined; timezone: string };

/** In the opened item: how much the price changed since the news, or why that is not known. */
export function Since({ item, symbol, instrument, timezone }: Props) {
  const quote = useContext(QuotesContext).get(symbol);
  const since = sinceNews(item, symbol, quote);
  if (!since) {
    const known = quote && item.prices[item.symbols.indexOf(symbol)] != null;
    return (
      <span title={known ? `No price has come since the news. ${stateText(quote, timezone)}` : "The price before the news or the price now is not known"} className="text-muted-foreground">
        {!known ? "–" : quote.closed ? "market closed" : "no price yet"}
      </span>
    );
  }
  const { price, from, change, way } = since;
  return (
    <>
      <span
        title={`From ${instrument ? formatPrice(price, instrument) : price} at ${formatShort(from, timezone)}, the last price before the news`}
        className={change ? changeTone(change) : "text-muted-foreground"}
      >
        {formatPercent(change)}
      </span>
      {way !== null && <span className="ml-1.5"><Sign way={way} title={wayText(way, change)} /></span>}
    </>
  );
}
