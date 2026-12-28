import { createContext, useContext } from "react";
import { Hint } from "@/components/Hint";
import { TickPrice } from "@/components/TickPrice";
import type { Instrument, Quote } from "@/lib/api";
import { CLEAR } from "@/lib/meaning";
import { changeTone, formatPercent, formatPrice, stateText } from "@/lib/quotes";
import { formatShort } from "@/lib/time";
import { cn } from "@/lib/utils";

/** The live quotes by symbol. Only the price cells read them, so the rows stay as they are. */
export const QuotesContext = createContext(new Map<string, Quote>());

const STILL = 0.05; // percent, as in mood_page.py

type Props = {
  symbol: string;
  instrument: Instrument | undefined;
  /** The rating of the news for this instrument. */
  mood: number | null;
  published: string;
  /** The last price before the news, and its time. */
  price: number | null;
  priceTime: string | null;
  timezone: string;
};

/** Three cells of a line: the price now, its change since the news, and whether it went the way of the rating. */
export function Price({ symbol, instrument, mood, published, price, priceTime, timezone }: Props) {
  const quote = useContext(QuotesContext).get(symbol);
  const exact = quote && price ? (quote.bid / price - 1) * 100 : null;
  // What is written as 0.00 % has no sign and no colour.
  const change = exact !== null && Math.abs(exact) < 0.005 ? 0 : exact;
  const quiet = quote && quote.state !== "live" && quote.state !== "delayed";
  // A market that has not traded since the news has not answered it.
  const answered = quote && Date.parse(quote.time) > Date.parse(published);
  const way =
    answered && change !== null && mood !== null && Math.abs(mood) >= CLEAR && Math.abs(change) >= STILL
      ? Math.sign(mood) === Math.sign(change)
      : null;
  return (
    <>
      <span title={quote ? stateText(quote, timezone) : "No price at the moment"} className={cn("text-right", quiet && "text-muted-foreground")}>
        {quote && instrument ? <TickPrice value={quote.bid} text={formatPrice(quote.bid, instrument)} /> : "–"}
      </span>
      <span className={cn("text-right", !change || quiet ? "text-muted-foreground" : changeTone(change))}>
        {change !== null && priceTime && instrument ? (
          <Hint tip={() => `From ${formatPrice(price!, instrument)} at ${formatShort(priceTime, timezone)}, the last price before the news`}>
            {formatPercent(change)}
          </Hint>
        ) : (
          "–"
        )}
      </span>
      <span className={cn("text-center", way ? "text-positive" : "text-destructive")}>
        {way !== null && (
          <span role="img" aria-label={way ? "went the way of the rating" : "went the other way"} title={way ? "The price went the way of the rating" : "The price went the other way"}>
            {way ? "✓" : "✗"}
          </span>
        )}
      </span>
    </>
  );
}
