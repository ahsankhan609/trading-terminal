import { useEffect, useState } from "react";
import { Hint } from "@/components/Hint";
import { api, type Instrument, type Live, type MoodCount } from "@/lib/api";
import { changeToday, changeTone, formatPercent } from "@/lib/quotes";
import { cn } from "@/lib/utils";

const AGAIN = 60_000; // old stories leave the 24 hours, also without new news
const SHOWN = 4; // instruments before "+20 more", so that it stays one line

type Props = {
  instruments: Instrument[];
  live: Live | null;
  chosen: string;
  onChoose: (symbol: string) => void;
};

const total = (m: MoodCount) => m.good + m.bad;

/** How many good and bad stories each instrument had in 24 hours. A click shows its news. */
export function NewsMoods({ instruments, live, chosen, onChoose }: Props) {
  const [found, setFound] = useState<MoodCount[]>([]);
  const [all, setAll] = useState(false);
  const version = `${live?.news} ${instruments.map((i) => i.symbol).join()}`;
  useEffect(() => {
    let stale = false;
    // Without an answer the line stays as it is: the list below says what is wrong.
    const load = () => api.newsMoods().then((counts) => !stale && setFound(counts), () => undefined);
    void load();
    const timer = window.setInterval(load, AGAIN);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [version]);
  const sorted = found.filter((m) => total(m) > 0).sort((a, b) => total(b) - total(a));
  if (!sorted.length) return null;
  const shown = all ? sorted : sorted.filter((m, n) => n < SHOWN || m.symbol === chosen);
  const more = sorted.length - shown.length;
  return (
    <section aria-label="Mood of 24 hours" className="surface flex shrink-0 flex-wrap items-center gap-1.5 px-3 py-1.5">
      <Hint className="mr-1 text-muted-foreground" tip={() => "Good ▲ and bad ▼ stories about your instruments in the last 24 hours, and the change of their price today. The ratings come from AI models and can be wrong. This is no advice. A click on an instrument shows its news."}>
        Mood of 24 hours
      </Hint>
      {shown.map((m) => {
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
            className={cn("flex items-baseline gap-1.5 rounded-full bg-popover px-2.5 text-sm whitespace-nowrap hover:bg-muted", chosen === m.symbol && "bg-selected hover:bg-selected")}
          >
            <span className={cn("font-semibold", clear && (m.good > m.bad ? "text-positive" : "text-destructive"))}>{m.symbol}</span>
            <span><span className="text-positive">▲{m.good}</span> <span className="text-destructive">▼{m.bad}</span></span>
            {today && <span className={changeTone(today.points)}>{formatPercent(today.percent)}</span>}
          </button>
        );
      })}
      {(all || more > 0) && (
        <button type="button" aria-expanded={all} onClick={() => setAll(!all)} className="px-1 text-sm text-muted-foreground underline underline-offset-4 hover:text-primary">
          {all ? "Show less" : `+${more} more`}
        </button>
      )}
    </section>
  );
}
