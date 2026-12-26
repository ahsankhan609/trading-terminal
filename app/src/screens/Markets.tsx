import { useEffect, useState } from "react";
import { AddInstrument } from "@/components/AddInstrument";
import { AgendaLines } from "@/components/AgendaLines";
import { MarketStatus } from "@/components/MarketStatus";
import { RelatedNews } from "@/components/RelatedNews";
import { SectionTitle } from "@/components/SectionTitle";
import { TickPrice } from "@/components/TickPrice";
import { Button } from "@/components/ui/button";
import { api, type Bar, type CalendarEvent, openChart, type Broker, type Instrument, type Live, type Offered, type Quote, type SeriesHistory } from "@/lib/api";
import { join, withPrice } from "@/lib/bars";
import { changeSince, changeToday, changeTone, formatPercent, formatPoints, formatPrice, SOURCE_TEXT, stateText } from "@/lib/quotes";
import { formatDay, formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const GROUPS = [
  { title: "Metals", match: (i: Instrument) => i.asset_class === "metal" },
  { title: "Energy", match: (i: Instrument) => i.asset_class === "energy" },
  { title: "Indices", match: (i: Instrument) => i.asset_class === "index" && !i.is_reference },
  { title: "Forex", match: (i: Instrument) => i.asset_class === "fx" },
  { title: "Stocks", match: (i: Instrument) => i.asset_class === "stock" },
  { title: "Funds", match: (i: Instrument) => i.asset_class === "fund" },
  { title: "Crypto", match: (i: Instrument) => i.asset_class === "crypto" },
  { title: "Other", match: (i: Instrument) => i.asset_class === "other" },
  { title: "Reference", match: (i: Instrument) => i.is_reference },
];

const STATE_LABEL = { live: "", delayed: "late", idle: "idle", stale: "old" };
const STATE_DOT = { live: "bg-positive", delayed: "bg-urgent", idle: "bg-muted-foreground", stale: "bg-destructive" };
/** Symbol, price, and the change of today in points and percent. Narrower in a small window. */
const COLUMNS =
  "grid grid-cols-[minmax(0,1fr)_5.25rem_4.75rem_4.25rem] gap-2 px-2.5 max-[1100px]:grid-cols-[minmax(0,1fr)_4.75rem_4.75rem_3.75rem] max-[1100px]:gap-1.5";

function Row({ instrument: i, quote, active, timezone, onSelect }: {
  instrument: Instrument;
  quote?: Quote;
  active: boolean;
  timezone: string;
  onSelect: () => void;
}) {
  const label = quote && (quote.closed ? "closed" : STATE_LABEL[quote.state]);
  const old = quote?.state === "idle" || quote?.state === "stale";
  const today = quote && changeToday(quote, i);
  const tone = cn("text-right", today && changeTone(today.points));
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onSelect}
      title={quote?.closed ? `${i.name}\n${stateText(quote, timezone)}` : i.name}
      className={cn(COLUMNS, "w-full items-baseline rounded-md py-1 text-left hover:bg-muted", active && "bg-selected shadow-[inset_3px_0_0_var(--accent-hue)] hover:bg-selected")}
    >
      <span className="truncate font-semibold">
        {i.symbol}
        {label && (
          <>
            <span className="ml-2 text-sm font-normal text-muted-foreground max-[1100px]:sr-only">{label}</span>
            {/* In a small window there is no room for the word. */}
            <span aria-hidden title={label} className={cn("ml-1 hidden size-1.5 rounded-full align-middle max-[1100px]:inline-block", quote.closed ? "bg-strong" : STATE_DOT[quote.state])} />
          </>
        )}
      </span>
      <span className={cn("text-right", old && "text-muted-foreground")}>
        {quote ? <TickPrice value={quote.bid} text={formatPrice(quote.bid, i)} /> : "–"}
      </span>
      <span className={tone}>{today && formatPoints(today.points, i)}</span>
      <span className={tone}>{today && formatPercent(today.percent)}</span>
    </button>
  );
}

const TIMEFRAMES = 8; // that are loaded: 1m, 5m, 15m, 30m, 1h, 4h, 1d and 1w

/** Refreshes on its own while the instrument is shown, because loading adds to it all the time. */
function useHistory(symbol: string) {
  const [history, setHistory] = useState<{ symbol: string; series: SeriesHistory[] }>({ symbol, series: [] });
  const [error, setError] = useState("");
  useEffect(() => {
    let stopped = false;
    let timer: number;
    async function poll() {
      let wait = 5000;
      try {
        const series = await api.history(symbol);
        if (stopped) return;
        if (series.length < TIMEFRAMES) wait = 1000; // a new instrument fills up quickly
        setHistory({ symbol, series });
        setError("");
      } catch (e) {
        if (!stopped) setError((e as Error).message);
      }
      if (!stopped) timer = window.setTimeout(poll, wait);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [symbol]);
  return { series: history.symbol === symbol ? history.series : [], error };
}

function gapText(s: SeriesHistory) {
  if (!s.checked_at) return "Not checked yet";
  if (s.open) return `Asking again for ${s.open.toLocaleString("en-US")}`;
  if (!s.missing && !s.quiet) return "None";
  const parts = [];
  if (s.missing) parts.push(`${s.missing.toLocaleString("en-US")} not at source`);
  if (s.quiet) parts.push(`${s.quiet.toLocaleString("en-US")} quiet`);
  return parts.join(", ");
}

function HistoryTable({ symbol, timezone }: { symbol: string; timezone: string }) {
  const { series, error } = useHistory(symbol);
  if (error) return <p className="mt-3 text-destructive">{error}</p>;
  if (!series.length) return <p className="mt-3">Nothing is stored yet for {symbol}. Loading starts by itself.</p>;
  const longest = series
    .filter((s) => s.missing && s.longest_start && s.longest_end)
    .sort((a, b) => span(b) - span(a))[0];
  return (
    <>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full max-w-4xl text-left">
          <thead className="text-muted-foreground">
            <tr className="border-b text-sm">
              {["Candle", "From", "To", "Candles", "Gaps", "Status"].map((h) => (
                <th key={h} className={cn("py-1 pr-6 font-normal whitespace-nowrap", h === "Candles" && "text-right")}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {series.map((s) => {
              const show = (iso: string | null) =>
                !iso ? "–" : s.timeframe === "1d" || s.timeframe === "1w" ? formatDay(iso) : formatTime(iso, timezone);
              return (
                <tr key={s.timeframe} className="border-b whitespace-nowrap last:border-0 hover:bg-muted">
                  <td className="py-1 pr-6 font-semibold">{s.timeframe}</td>
                  <td className="pr-6">{show(s.first_candle)}</td>
                  <td className="pr-6">{show(s.last_candle)}</td>
                  <td className="pr-6 text-right">{s.candles?.toLocaleString("en-US") ?? "–"}</td>
                  <td className="pr-6">{gapText(s)}</td>
                  <td className={s.complete ? "text-positive" : "text-primary"}>{s.complete ? "Loaded" : "Loading"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-3 max-w-[80ch] text-muted-foreground">
        2m and 3m are built from the 1m candles, 10m from 5m, 2h, 6h and 12h from 1h, and 1 month from the daily ones. Weekends, daily breaks and
        holidays are not counted as gaps. “Quiet” is up to an hour without trades. “Not at source” is longer, and was requested
        again without result.
      </p>
      {longest && (
        <p className="mt-2 max-w-[80ch] text-muted-foreground">
          Longest gap: {formatDay(longest.longest_start!)} to {formatDay(longest.longest_end!)} ({longest.timeframe}).
        </p>
      )}
    </>
  );
}

const span = (s: SeriesHistory) => Date.parse(s.longest_end!) - Date.parse(s.longest_start!);

function HistoryProgress({ history, onPause }: { history: Live["history"]; onPause: (paused: boolean) => Promise<void> }) {
  const [error, setError] = useState("");
  const { done, total, paused, current } = history;
  if (!total) return null;
  const finished = done === total;
  return (
    <div className="mt-2">
      {!finished && (
        <div className="flex max-w-4xl items-center gap-3">
          <div
            role="progressbar"
            aria-label="Price history loaded"
            aria-valuenow={done}
            aria-valuemax={total}
            className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted"
          >
            <div className="h-full w-full origin-left rounded-full bg-primary" style={{ transform: `scaleX(${done / total})` }} />
          </div>
          <Button variant="outline" onClick={() => onPause(!paused).then(() => setError(""), (e: Error) => setError(e.message))}>
            {paused ? "Continue loading" : "Pause loading"}
          </Button>
        </div>
      )}
      <p className="text-muted-foreground">
        {finished
          ? "Everything the sources offer is loaded."
          : `${done} of ${total} series loaded for all instruments. ${paused ? "Paused." : (current ?? "")}`}
        {finished && current && ` ${current}.`}
      </p>
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  );
}

const HISTORY_OPEN = "price-history-open";

/** Closed until it is clicked, and then as it was left the last time. */
function PriceHistory({ symbol, live, timezone, onPause }: { symbol: string } & Pick<Props, "live" | "timezone" | "onPause">) {
  const [open, setOpen] = useState(() => localStorage.getItem(HISTORY_OPEN) === "true");
  function toggle() {
    localStorage.setItem(HISTORY_OPEN, String(!open));
    setOpen(!open);
  }
  return (
    <section aria-label="Price history" className="surface p-4">
      <SectionTitle open={open} onToggle={toggle}>Price history</SectionTitle>
      {open && (
        <>
          {live && <HistoryProgress history={live.history} onPause={onPause} />}
          <HistoryTable symbol={symbol} timezone={timezone} />
        </>
      )}
    </section>
  );
}

function OpenBroker({ broker }: { broker: Broker }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  async function open() {
    setBusy(true);
    const result = await api.checkBroker(broker.id).catch((e: Error) => ({ ok: false, message: e.message }));
    setText(result.ok ? "" : result.message);
    setBusy(false);
  }
  return (
    <div className="mx-2 mt-2 rounded-lg bg-muted p-3">
      <p className="mb-2">MetaTrader 5 of {broker.name} is closed, so its prices are not moving.</p>
      <Button disabled={busy} onClick={open}>{busy ? "Opening…" : "Open it"}</Button>
      {text && <p role="alert" className="mt-2 text-destructive">{text}</p>}
    </div>
  );
}

/** The gain or loss of today, this week and this month, in points and percent. */
function Changes({ instrument: i, quote }: { instrument: Instrument; quote: Quote }) {
  const changes = [
    { label: "Today", change: changeToday(quote, i) },
    { label: "This week", change: changeSince(quote, quote.week_close) },
    { label: "This month", change: changeSince(quote, quote.month_close) },
  ];
  return (
    <dl className="mt-4 grid max-w-2xl grid-cols-3 gap-2">
      {changes.map(({ label, change }) => (
        <div key={label} className={cn("rounded-md px-3 py-2", !change ? "bg-background" : change.points >= 0 ? "bg-positive/10" : "bg-destructive/10")}>
          <dt className="text-sm text-muted-foreground">{label}</dt>
          <dd className={cn("font-semibold", change ? changeTone(change.points) : "text-muted-foreground")}>
            {change ? (
              <>
                <span className="whitespace-nowrap">{formatPercent(change.percent)}</span>{" "}
                <span className="font-normal whitespace-nowrap">{formatPoints(change.points, i)}</span>
              </>
            ) : "–"}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** The daily candle of today, moving with the price, and the close of the day before. */
function useDay(symbol: string, quote?: Quote) {
  const [days, setDays] = useState<{ symbol: string; bars: Bar[] }>({ symbol, bars: [] });
  useEffect(() => {
    let stopped = false;
    let timer: number;
    async function poll() {
      try {
        const { bars } = await api.candles(symbol, "1d", 2);
        // The prices of the last few seconds are not in the database yet, so they are kept.
        if (!stopped) setDays((old) => ({ symbol, bars: ((old.symbol === symbol && join(old.bars, bars)) || bars).slice(-2) }));
      } catch {
        // The old numbers stay until the backend answers again.
      }
      if (!stopped) timer = window.setTimeout(poll, 5000);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [symbol]);
  const price = quote?.bid;
  const time = quote && Date.parse(quote.time) / 1000;
  useEffect(() => {
    if (price === undefined || time === undefined) return;
    setDays((old) => {
      const last = old.symbol === symbol ? old.bars.at(-1) : undefined;
      const next = last && withPrice(last, price, time, 86400);
      return next ? { symbol, bars: [...old.bars.slice(0, -1), next] } : old;
    });
  }, [symbol, price, time, days.bars.length]);
  if (days.symbol !== symbol) return null;
  const today = days.bars.at(-1);
  return today ? { today, before: days.bars.at(-2) } : null;
}

/** Open, high, low and close of today, and where the day before ended. */
function DayPrices({ instrument: i, quote }: { instrument: Instrument; quote?: Quote }) {
  const day = useDay(i.symbol, quote);
  const [, open, high, low, close] = day?.today ?? [];
  const prices = [
    { label: "Open", price: open },
    { label: "High", price: high },
    { label: "Low", price: low },
    { label: "Close", price: close },
    { label: "Previous close", price: day?.before?.[4] },
  ];
  return (
    <dl className="mt-4 flex max-w-2xl flex-wrap justify-between gap-x-6 gap-y-2">
      {prices.map(({ label, price }) => (
        <div key={label}>
          <dt className="text-sm text-muted-foreground">{label}</dt>
          <dd>{price === undefined ? "–" : formatPrice(price, i)}</dd>
        </div>
      ))}
    </dl>
  );
}

type DetailProps = { instrument: Instrument; quote?: Quote; timezone: string; calendar?: number; onEvent: (event: CalendarEvent) => void };

/** The instrument with its price of now, and what happened to it. */
function Detail({ instrument: i, quote, timezone, calendar, onEvent }: DetailProps) {
  const [error, setError] = useState("");
  const unit = i.asset_class === "rate" ? "%" : "";
  const agenda = <AgendaLines symbol={i.symbol} version={calendar} timezone={timezone} onEvent={onEvent} />;
  return (
    <section aria-label={i.symbol} className="surface p-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[1.5rem] leading-tight font-semibold tracking-tight">{i.symbol}</h1>
          <p className="truncate text-muted-foreground" title={i.name}>{i.name}</p>
        </div>
        <Button variant="outline" className="shrink-0" onClick={() => openChart(i.symbol).then(() => setError(""), (e) => setError(String(e)))}>
          <svg viewBox="0 0 20 20" aria-hidden className="size-4 fill-none stroke-primary" strokeWidth={1.6} strokeLinecap="round">
            <path d="M5 3v3M5 13v3M3 6h4v7H3zM14 4v3M14 15v2M12 7h4v8h-4z" />
          </svg>
          Open chart
        </Button>
      </div>
      {error && <p role="alert" className="mt-2 text-destructive">The chart window did not open. {error}</p>}
      {quote ? (
        <>
          <div className="mt-3 flex flex-wrap items-end gap-x-5 gap-y-1">
            <p className={cn("text-[2.4rem] leading-none font-semibold tracking-tight", quote.state === "stale" && "text-muted-foreground")}>
              {formatPrice(quote.bid, i)}{unit}
            </p>
            {quote.ask != null && (
              <p className="text-muted-foreground">
                Bid {formatPrice(quote.bid, i)} · Ask {formatPrice(quote.ask, i)} · Spread{" "}
                {(quote.ask - quote.bid).toFixed(i.price_decimals + 1)}
              </p>
            )}
          </div>
          <p className="mt-2 text-muted-foreground">
            <span aria-hidden className={cn("mr-2 inline-block size-2 rounded-full", quote.closed ? "bg-muted-foreground" : STATE_DOT[quote.state])} />
            {stateText(quote, timezone)} · {SOURCE_TEXT[quote.source]} · {formatTime(quote.time, timezone, true)}
          </p>
          <Changes instrument={i} quote={quote} />
          <DayPrices instrument={i} quote={quote} />
          {agenda}
        </>
      ) : (
        <>
          <p className="mt-4 text-muted-foreground">Waiting for the first price.</p>
          {agenda}
        </>
      )}
    </section>
  );
}

function RemoveInstrument({ symbol, onRemove }: { symbol: string; onRemove: Props["onRemove"] }) {
  const [error, setError] = useState("");
  return (
    <div className="flex flex-wrap items-center gap-3 px-1 py-2">
      <Button variant="outline" onClick={() => onRemove(symbol).catch((e: Error) => setError(e.message))}>
        Remove from watchlist
      </Button>
      <span className="text-muted-foreground">Its saved history stays, and you can add it again.</span>
      {error && <span role="alert" className="text-destructive">{error}</span>}
    </div>
  );
}

type Props = {
  instruments: Instrument[];
  selected: string;
  onSelect: (symbol: string) => void;
  live: Live | null;
  timezone: string;
  onAdd: (found: Offered) => Promise<void>;
  onRemove: (symbol: string) => Promise<void>;
  onPause: (paused: boolean) => Promise<void>;
  onEvent: (event: CalendarEvent) => void;
};

export function Markets({ instruments, selected, onSelect, live, timezone, onAdd, onRemove, onPause, onEvent }: Props) {
  const current = instruments.find((i) => i.symbol === selected);
  const quotes = new Map(live?.quotes.map((q) => [q.symbol, q]));
  return (
    <div className="flex h-full gap-2 px-2">
      <section aria-label="Watchlist" className="surface flex w-120 shrink-0 flex-col overflow-hidden max-[1100px]:w-92">
        <div className={cn(COLUMNS, "mx-1.5 shrink-0 border-b pt-3 pb-2 text-sm text-muted-foreground")}>
          <h2 className="font-semibold text-foreground">Watchlist</h2>
          <span className="text-right">Price</span>
          <span className="text-right">Change</span>
          <span className="text-right">%</span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto pb-2">
          {live?.brokers.filter((b) => b.state === "closed").map((b) => <OpenBroker key={b.id} broker={b} />)}
          {GROUPS.map(({ title, match }) => {
            const members = instruments.filter(match);
            if (!members.length) return null;
            return (
              <div key={title} className="px-1.5">
                <h3 className="px-2.5 pt-3 pb-1 text-sm font-semibold text-muted-foreground">{title}</h3>
                {members.map((i) => (
                  <Row
                    key={i.symbol}
                    instrument={i}
                    quote={quotes.get(i.symbol)}
                    active={i.symbol === selected}
                    timezone={timezone}
                    onSelect={() => onSelect(i.symbol)}
                  />
                ))}
              </div>
            );
          })}
          <div className="px-1.5 pt-2">
            <AddInstrument onAdd={onAdd} />
          </div>
        </div>
      </section>
      {current && (
        <div className="min-w-0 flex-1 space-y-2 overflow-y-auto">
          <MarketStatus />
          <Detail instrument={current} quote={quotes.get(current.symbol)} timezone={timezone} calendar={live?.calendar} onEvent={onEvent} />
          <RelatedNews symbol={current.symbol} version={live?.news} timezone={timezone} />
          <PriceHistory symbol={current.symbol} live={live} timezone={timezone} onPause={onPause} />
          <RemoveInstrument key={current.symbol} symbol={current.symbol} onRemove={onRemove} />
        </div>
      )}
    </div>
  );
}
