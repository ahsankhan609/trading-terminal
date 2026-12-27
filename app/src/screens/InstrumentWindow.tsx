import { CandlestickSeries, ColorType, createChart, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { Bars } from "@/components/EventParts";
import { Hint } from "@/components/Hint";
import { dayText, Facts, PriceLine } from "@/components/InstrumentCard";
import { Mood, MoodSymbol, signed } from "@/components/Mood";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import {
  api, type Bar, type CompanyFigures, type InstrumentCard, type InstrumentPage, type MoodDay, openChart, openNews, type Settings,
} from "@/lib/api";
import { clockFor } from "@/lib/bars";
import { countdown, openEvent } from "@/lib/calendar";
import { askedInstrument, onAskedInstrument, short, useCard, type Which } from "@/lib/instrument";
import { instrumentPath, onBack, show } from "@/lib/address";
import { applyLook, CHART_FONT } from "@/lib/look";
import { CLEAR } from "@/lib/meaning";
import { ago, useNews, useNow } from "@/lib/news";
import { formatShort, systemTimezone } from "@/lib/time";
import { cn } from "@/lib/utils";

const REFRESH = 60_000; // milliseconds, for what changes slowly

/** One instrument in a window of its own, also one that is not in the watchlist. */
export function InstrumentWindow({ which: first }: { which: Which | null }) {
  const [which, setWhich] = useState(() => first ?? askedInstrument());
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState("");
  useEffect(() => onAskedInstrument(() => setWhich(askedInstrument())), []);
  useEffect(() => {
    if (which && settings) show(instrumentPath(which));
  }, [which, settings]);
  useEffect(() => onBack((page) => page.kind === "instrument" && setWhich(page.which)), []);
  useEffect(() => {
    let timer: number;
    let stopped = false;
    async function load() {
      try {
        const [found, list] = await Promise.all([api.settings(), api.instruments()]);
        if (stopped) return;
        applyLook(found);
        // Somebody can type an address by hand: in small letters, or of something not in the watchlist.
        setWhich((now) => {
          if (!now?.watched) return now;
          const known = list.find((i) => i.symbol.toUpperCase() === now.symbol.toUpperCase());
          return known ? { symbol: known.symbol, watched: true } : { ...now, watched: false };
        });
        setSettings(found);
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
  }, []);
  if (!settings) return error ? <p className="p-4">{error}</p> : <Shapes kind="cards" className="p-2" />;
  if (!which) return <p className="p-4">Click on the name of an instrument in the news to see it here.</p>;
  return (
    <Shown
      key={`${which.symbol} ${which.watched}`}
      which={which}
      timezone={settings.timezone ?? systemTimezone}
      onAdded={(symbol) => setWhich({ symbol, watched: true })}
    />
  );
}

function Shown({ which, timezone, onAdded }: { which: Which; timezone: string; onAdded: (symbol: string) => void }) {
  const { card, error } = useCard(which);
  const [page, setPage] = useState<InstrumentPage | null>(null);
  const [failed, setFailed] = useState("");
  const { symbol, watched } = which;
  useEffect(() => {
    document.title = `${symbol} · Macro Terminal`;
    let stale = false;
    let timer: number;
    const load = () =>
      api.instrumentPage({ symbol, watched }).then(
        (found) => {
          if (stale) return;
          setPage(found);
          timer = window.setTimeout(load, REFRESH);
        },
        () => !stale && (timer = window.setTimeout(load, 5000)),
      );
    void load();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [symbol, watched]);
  return (
    <main className="h-full overflow-y-auto p-2">
      <header className="surface flex flex-wrap items-start gap-x-8 gap-y-3 p-4">
        <div>
          <h1 className="text-xl font-semibold">{symbol}</h1>
          <p className="text-muted-foreground">{card?.name}</p>
          {card && <PriceLine card={card} large />}
          {card?.time && <p className="text-sm text-muted-foreground">IC Markets, {formatShort(card.time, timezone)}</p>}
        </div>
        {card && <div className="w-full max-w-xl"><Facts card={card} wide /></div>}
        <div className="ml-auto flex gap-2">
          {watched ? (
            <Button onClick={() => openChart(symbol).catch((e) => setFailed(String(e)))}>Open the full chart</Button>
          ) : (
            card && <Adding card={card} onAdded={onAdded} />
          )}
        </div>
        {(error || failed) && <p role="alert" className="w-full text-destructive">{failed || error}</p>}
      </header>
      <div className="mt-2 grid gap-2 min-[900px]:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0 space-y-2">
          <Part title="Daily candles">
            {page && card ? <DailyChart bars={page.days} card={card} timezone={timezone} /> : <Waiting />}
          </Part>
          <Part title="Sentiment of the last 30 days">{page ? <Moods days={page.moods} /> : <Waiting />}</Part>
          <Figures which={which} />
        </div>
        <div className="min-w-0 space-y-2">
          <Part title="Coming events that move it">
            {!page ? <Waiting /> : page.coming.length ? <Coming page={page} timezone={timezone} /> : <Nothing>No important event in the next three weeks.</Nothing>}
          </Part>
          <Part title="Newest news"><ItsNews which={which} /></Part>
        </div>
      </div>
    </main>
  );
}

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="surface p-4">
      <h2 className="mb-2 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

const Waiting = () => <Shapes />;
const Nothing = ({ children }: { children: string }) => <p className="text-muted-foreground">{children}</p>;

function Adding({ card, onAdded }: { card: InstrumentCard; onAdded: (symbol: string) => void }) {
  const [state, setState] = useState<"" | "adding" | "failed">("");
  async function add() {
    setState("adding");
    try {
      const { symbol } = await api.addInstrument({ symbol: card.offered_as!, source: "icmarkets" });
      onAdded(symbol);
    } catch {
      setState("failed");
    }
  }
  return (
    <div>
      <Button disabled={state === "adding"} onClick={() => void add()}>{state === "adding" ? "Adding" : "Add to watchlist"}</Button>
      {state === "failed" && <p role="alert" className="mt-1 text-destructive">It could not be added. Please try again.</p>}
    </div>
  );
}

/** Candles only. The chart window has the indicators and drawings. */
function DailyChart({ bars, card, timezone }: { bars: Bar[]; card: InstrumentCard; timezone: string }) {
  const box = useRef<HTMLDivElement>(null);
  const series = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const decimals = card.price_decimals;
  useEffect(() => {
    const theme = getComputedStyle(document.documentElement);
    const colour = (name: string) => theme.getPropertyValue(name).trim();
    const chart = createChart(box.current!, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colour("--card") },
        textColor: colour("--muted-foreground"),
        fontFamily: CHART_FONT,
        fontSize: Math.round(parseFloat(theme.fontSize) * 0.8),
      },
      grid: { vertLines: { color: colour("--grid") }, horzLines: { color: colour("--grid") } },
      rightPriceScale: { borderColor: colour("--border") },
      timeScale: { borderColor: colour("--border") },
      localization: { locale: "en-GB" },
      handleScroll: { mouseWheel: false }, // the wheel moves the page
      handleScale: { mouseWheel: false },
    });
    const [up, down] = [colour("--candle-up"), colour("--candle-down")];
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false,
      priceFormat: { type: "price", precision: decimals, minMove: 10 ** -decimals },
    });
    const clock = clockFor("1d", timezone);
    candles.setData(bars.map(([time, open, high, low, close]) => ({ time: clock(time) as UTCTimestamp, open, high, low, close })));
    chart.timeScale().setVisibleLogicalRange({ from: bars.length - 130, to: bars.length + 3 });
    series.current = candles;
    return () => {
      series.current = null;
      chart.remove();
    };
  }, [bars, decimals, timezone]);
  const last = bars.at(-1);
  const { price } = card;
  useEffect(() => {
    if (!last || price === null) return;
    const [time, open, high, low] = last;
    series.current?.update({
      time: clockFor("1d", timezone)(time) as UTCTimestamp, open, high: Math.max(high, price), low: Math.min(low, price), close: price,
    });
  }, [last, price, timezone]);
  if (!bars.length) return <Nothing>MetaTrader 5 has no daily candles for it yet.</Nothing>;
  return <div ref={box} role="img" aria-label="Daily candles" className="h-80" />;
}

/** One bar for each day: up for good news, down for bad news. The numbers say how much news. */
function Moods({ days }: { days: MoodDay[] }) {
  if (days.every((d) => !d.news)) return <Nothing>No rated news in these days.</Nothing>;
  return (
    <div>
      <div className="flex h-28 items-stretch gap-0.5">
        {days.map((d) => (
          <Hint key={d.day} width={230} className="flex min-w-0 flex-1 flex-col hover:bg-muted" tip={() => <MoodTip day={d} />}>
            <span aria-hidden className="flex flex-1 items-end border-b border-input">
              {d.mood !== null && d.mood > 0 && <span style={{ height: `${d.mood * 100}%` }} className={cn("min-h-px w-full", d.mood >= CLEAR ? "bg-positive" : "bg-input")} />}
            </span>
            <span aria-hidden className="flex flex-1 items-start">
              {d.mood !== null && d.mood < 0 && <span style={{ height: `${-d.mood * 100}%` }} className={cn("min-h-px w-full", d.mood <= -CLEAR ? "bg-destructive" : "bg-input")} />}
            </span>
            <span className="sr-only">{dayText(d.day)}: {d.mood === null ? "no news" : signed(d.mood)}</span>
          </Hint>
        ))}
      </div>
      <div aria-hidden className="mt-1 flex gap-0.5 text-center text-[0.65rem] text-muted-foreground">
        {days.map((d) => <span key={d.day} className="min-w-0 flex-1">{d.news || ""}</span>)}
      </div>
      <p className="mt-1 flex justify-between text-sm text-muted-foreground">
        <span>{dayText(days[0]!.day, false)}</span>
        <span>Numbers: news of the day</span>
        <span>today</span>
      </p>
    </div>
  );
}

function MoodTip({ day }: { day: MoodDay }) {
  return (
    <>
      <p>{dayText(day.day)}</p>
      <p className="text-muted-foreground">{day.mood === null ? "No rated news" : `Average ${signed(day.mood)} from ${day.news} news`}</p>
    </>
  );
}

const percent = (value: number | null) => (value === null ? "–" : `${value.toFixed(1)}%`);
const plain = (value: number | null) => (value === null ? "–" : value.toFixed(2));

function Figures({ which: { symbol, watched } }: { which: Which }) {
  const [found, setFound] = useState<CompanyFigures | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let stale = false;
    api.companyFigures({ symbol, watched }).then((f) => !stale && setFound(f), (e: Error) => !stale && setError(e.message));
    return () => {
      stale = true;
    };
  }, [symbol, watched]);
  if (!found) return error ? <Part title="Company"><Nothing>{error}</Nothing></Part> : null;
  const next = found.next_earnings;
  const facts: [string, string, string?][] = [
    ["Market value", found.market_value === null ? "–" : `${short(found.market_value)} ${found.currency}`],
    ["Price / earnings", plain(found.pe), "The price of a share divided by the earnings per share of the last 12 months"],
    ["The same, expected", plain(found.forward_pe), "With the earnings that analysts expect for the next 12 months"],
    ["Earnings per share", plain(found.earnings_per_share), "Of the last 12 months"],
    ["Sales growth", percent(found.sales_growth), "The last 12 months against the 12 months before"],
    ["Gross margin", percent(found.gross_margin), "What is left of the sales after the cost of the products"],
    ["Net margin", percent(found.net_margin), "What is left of the sales after all costs"],
    ["Dividend", percent(found.dividend), "Per year, of the price"],
    ["Beta", plain(found.beta), "How much it moves with the market. More than 1 is more than the market"],
    [`Last results${found.last_quarter ? `, ${found.last_quarter}` : ""}`, found.last_actual === null ? "–" : `${plain(found.last_actual)}, expected ${plain(found.last_estimate)}`, "Earnings per share"],
    ["Next results", next ? `${dayText(next.day)}${next.when ? `, ${next.when}` : ""}` : "–"],
  ];
  const all = found.buy + found.hold + found.sell;
  return (
    <Part title={["Company", found.company, found.industry].filter(Boolean).join(" · ")}>
      <dl className="grid grid-cols-1 gap-x-8 gap-y-1 min-[640px]:grid-cols-2">
        {facts.map(([name, value, tip]) => (
          <div key={name} title={tip} className="flex justify-between gap-3 border-b border-dotted">
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="text-right">{value}</dd>
          </div>
        ))}
        {all > 0 && (
          <div title="What analysts of banks say. It is not advice, and they are often wrong" className="flex justify-between gap-3 border-b border-dotted">
            <dt className="text-muted-foreground">{all} analysts</dt>
            <dd>{found.buy} buy, {found.hold} hold, {found.sell} sell</dd>
          </div>
        )}
      </dl>
      <p className="mt-2 text-sm text-muted-foreground">From Finnhub, {dayText(found.taken_at)}.</p>
    </Part>
  );
}

function Coming({ page, timezone }: { page: InstrumentPage; timezone: string }) {
  const now = useNow();
  return (
    <ul>
      {page.coming.map((event) => (
        <li key={event.id} className="group">
          <button type="button" title="Opens the calendar" onClick={() => void openEvent(event)} className="flex w-full items-baseline gap-3 rounded-none border-b py-1.5 text-left group-last:border-b-0 hover:bg-muted">
            <Bars importance={event.importance} />
            <span className="min-w-0 flex-1">
              {event.currency} {event.title}
              {event.forecast && <span className="text-muted-foreground"> · expected {event.forecast}</span>}
            </span>
            <span className="shrink-0 text-right text-muted-foreground">
              {event.whole_day ? dayText(event.at) : formatShort(event.at, timezone)}
              {!event.whole_day && <span className="block text-sm">in {countdown(Date.parse(event.at) - now)}</span>}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const NEWS = 25;

function ItsNews({ which: { symbol, watched } }: { which: Which }) {
  const now = useNow();
  const [failed, setFailed] = useState("");
  const { items, error } = useNews(watched ? { symbol, moves: false } : { about: symbol }, Math.floor(now / REFRESH), NEWS);
  if (error || failed) return <p role="alert" className="text-destructive">{failed || error}</p>;
  if (!items) return <Waiting />;
  if (!items.length) return <Nothing>No news about it yet.</Nothing>;
  return (
    <ul>
      {items.map((item) => (
        <li key={item.id} className="group">
          <button
            type="button"
            onClick={() => openNews(item.id, watched ? symbol : "").catch((e) => setFailed(String(e)))}
            className="w-full rounded-none border-b py-1.5 text-left group-last:border-b-0 hover:bg-muted"
          >
            <span className="flex gap-3 text-sm text-muted-foreground">
              <span>{ago(item.published_at, now)}</span>
              <span className="truncate">{item.publisher}</span>
              <span className="ml-auto">{watched ? <MoodSymbol item={item} symbol={symbol} /> : <Mood item={item} />}</span>
            </span>
            {item.title}
          </button>
        </li>
      ))}
    </ul>
  );
}
