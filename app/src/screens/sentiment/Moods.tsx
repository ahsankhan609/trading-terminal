import { useEffect, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { api, type Instrument, type Live, type MoodCount } from "@/lib/api";
import { changeToday, changeTone, formatPercent } from "@/lib/quotes";
import { cn } from "@/lib/utils";

const AGAIN = 60_000; // old stories leave the 24 hours, also without new news

type Props = {
  instruments: Instrument[];
  live: Live | null;
  chosen: string;
  onChoose: (symbol: string) => void;
};

/** How many good and bad stories each instrument had. A click shows its news. */
export function Moods({ instruments, live, chosen, onChoose }: Props) {
  const [found, setFound] = useState<MoodCount[] | null>(null);
  const [error, setError] = useState("");
  const version = `${live?.news} ${instruments.map((i) => i.symbol).join()}`;
  useEffect(() => {
    let stale = false;
    const load = () =>
      api.sentimentMoods().then(
        (all) => {
          if (stale) return;
          setFound(all);
          setError("");
        },
        (e: Error) => !stale && setError(e.message),
      );
    void load();
    const timer = window.setInterval(load, AGAIN);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [version]);
  const total = (m: MoodCount) => m.good + m.bad;
  const shown = found?.filter((m) => total(m) + m.neutral > 0).sort((a, b) => total(b) - total(a));
  return (
    <section aria-label="Mood of 24 hours" className="surface shrink-0 px-3 py-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h2 className="font-semibold">Mood of 24 hours</h2>
        <p className="text-sm text-muted-foreground">Scores and comments come from AI models and can be wrong. This is no advice.</p>
      </div>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {!found && !error && <Shapes count={2} className="py-1" />}
      {shown?.length === 0 && <p className="text-muted-foreground">No rated news about your watchlist in the last 24 hours.</p>}
      <div className="mt-1 flex max-h-32 flex-wrap gap-1 overflow-y-auto">
        {shown?.map((m) => {
          const instrument = instruments.find((i) => i.symbol === m.symbol);
          const quote = live?.quotes.find((q) => q.symbol === m.symbol);
          const today = instrument && quote && changeToday(quote, instrument);
          // A few stories, or nearly as many good as bad, say nothing.
          const clear = total(m) >= 3 && Math.abs(m.good - m.bad) / total(m) >= 0.2;
          return (
            <button
              key={m.symbol}
              type="button"
              aria-pressed={chosen === m.symbol}
              title={`${m.symbol}: ${m.good} good, ${m.bad} bad and ${m.neutral} neutral stories in 24 hours${today ? ". The percentage is the change of the price today" : ""}`}
              onClick={() => onChoose(chosen === m.symbol ? "" : m.symbol)}
              className={cn("flex items-baseline gap-2 bg-popover px-2.5 py-0.5 whitespace-nowrap hover:bg-muted", chosen === m.symbol && "bg-selected hover:bg-selected")}
            >
              <span className={cn("font-semibold", clear && (m.good > m.bad ? "text-positive" : "text-destructive"))}>{m.symbol}</span>
              <span>
                <span className="text-positive">▲ {m.good}</span> <span className="text-destructive">▼ {m.bad}</span>
              </span>
              {today && <span className={cn("text-sm", changeTone(today.points))}>{formatPercent(today.percent)}</span>}
            </button>
          );
        })}
      </div>
    </section>
  );
}
