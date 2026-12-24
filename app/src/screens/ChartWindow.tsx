import { useEffect, useState } from "react";
import type { Study } from "@/chart/studies";
import { PriceChart } from "@/components/PriceChart";
import { AddIndicator } from "@/components/StudyList";
import { TickPrice } from "@/components/TickPrice";
import { api, type Indicator, type Instrument, type Settings, type Timeframe, useLive } from "@/lib/api";
import { TIMEFRAMES } from "@/lib/bars";
import { changeToday, changeTone, formatPercent, formatPoints, formatPrice, SOURCE_TEXT, STATE_TEXT } from "@/lib/quotes";
import { formatTime, systemTimezone } from "@/lib/time";
import { cn } from "@/lib/utils";

const STUDIES = "indicators";

/** The indicators this instrument had the last time, or else the ones that were used last. */
function savedStudies(symbol: string): Study[] {
  try {
    const saved = localStorage.getItem(`${STUDIES}:${symbol}`) ?? localStorage.getItem(STUDIES);
    return saved ? (JSON.parse(saved) as Study[]) : [];
  } catch {
    return [];
  }
}

/** The chart of one instrument, in a window of its own. */
export function ChartWindow({ symbol }: { symbol: string }) {
  const live = useLive(symbol);
  const [timeframe, setTimeframe] = useState<Timeframe>("1d");
  const [loaded, setLoaded] = useState<{ instrument?: Instrument; settings: Settings; indicators: Indicator[] } | null>(null);
  const [error, setError] = useState("");
  const [studies, setStudies] = useState(() => savedStudies(symbol));

  function changeStudies(next: Study[]) {
    setStudies(next);
    for (const key of [`${STUDIES}:${symbol}`, STUDIES]) localStorage.setItem(key, JSON.stringify(next));
  }

  useEffect(() => {
    let timer: number;
    let stopped = false;
    async function load() {
      try {
        const [instruments, settings, indicators] = await Promise.all([api.instruments(), api.settings(), api.indicators()]);
        if (stopped) return;
        document.documentElement.dataset.accent = settings.accent;
        document.documentElement.style.fontSize = `${settings.font_size}px`;
        setLoaded({ instrument: instruments.find((i) => i.symbol === symbol), settings, indicators });
        setError("");
      } catch (e) {
        if (stopped) return;
        setError((e as Error).message);
        timer = window.setTimeout(load, 1000);
      }
    }
    void load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [symbol]);

  if (!loaded) return <p className="p-4">{error || "Loading."}</p>;
  const { instrument, settings, indicators } = loaded;
  if (!instrument) return <p className="p-4">{symbol} is not in the watchlist any more. You can close this window.</p>;

  const timezone = settings.timezone ?? systemTimezone;
  const quote = live?.quotes.find((q) => q.symbol === symbol);
  const today = quote && changeToday(quote, instrument);
  return (
    <div className="flex h-full flex-col">
      <header className="flex shrink-0 flex-wrap items-baseline gap-x-5 gap-y-1 border-b px-3 py-2">
        <h1 className="text-xl font-semibold text-primary" title={instrument.name}>{symbol}</h1>
        {quote && (
          <>
            <span className="text-xl font-semibold">
              <TickPrice value={quote.bid} text={formatPrice(quote.bid, instrument)} active={false} />
            </span>
            {today && (
              <span className={changeTone(today.points)}>
                {formatPoints(today.points, instrument)} ({formatPercent(today.percent)}) today
              </span>
            )}
            <span className="text-muted-foreground">
              {STATE_TEXT[quote.state]} · {SOURCE_TEXT[quote.source]} · {formatTime(quote.time, timezone, true)}
            </span>
          </>
        )}
      </header>
      <div className="flex shrink-0 border-b">
        <div role="group" aria-label="Timeframe" className="flex min-w-0 overflow-x-auto">
        {TIMEFRAMES.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={t.id === timeframe}
            onClick={() => setTimeframe(t.id)}
            className={cn(
              "h-8 shrink-0 border-r px-3 hover:bg-muted",
              t.id === timeframe && "bg-primary font-semibold text-primary-foreground hover:bg-primary",
            )}
          >
            {t.label}
          </button>
        ))}
        </div>
        <AddIndicator indicators={indicators} studies={studies} onStudies={changeStudies} />
      </div>
      <main className="min-h-0 flex-1">
        <PriceChart instrument={instrument} quote={quote} timeframe={timeframe} timezone={timezone} indicators={indicators} studies={studies} onStudies={changeStudies} />
      </main>
    </div>
  );
}
