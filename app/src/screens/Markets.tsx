import { useEffect, useState } from "react";
import { AddInstrument } from "@/components/AddInstrument";
import { AgendaLines } from "@/components/AgendaLines";
import { RelatedNews } from "@/components/RelatedNews";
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
  const tone = cn("text-right", today && !active && changeTone(today.points));
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onSelect}
      title={quote?.closed ? `${i.name}\n${stateText(quote, timezone)}` : i.name}
      className={cn(
        "grid w-full grid-cols-[minmax(0,1fr)_5.5rem_5rem_4.25rem] items-baseline gap-2 border-b px-3 py-1 text-left hover:bg-muted",
        active && "bg-primary text-primary-foreground hover:bg-primary",
      )}
    >
      <span className="truncate font-semibold">
        {i.symbol}
        {label && <span className={cn("ml-2 text-sm font-normal", !active && "text-muted-foreground")}>{label}</span>}
      </span>
      <span className={cn("text-right", old && !active && "text-muted-foreground")}>
        {quote ? <TickPrice value={quote.bid} text={formatPrice(quote.bid, i)} active={active} /> : "–"}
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
            <tr className="border-b">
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
                <tr key={s.timeframe} className="border-b whitespace-nowrap">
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
            className="h-2 flex-1 bg-muted"
          >
            <div className="h-full bg-primary" style={{ width: `${(100 * done) / total}%` }} />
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
    <>
      <h2 className="mt-8 font-semibold text-primary">
        <button type="button" aria-expanded={open} onClick={toggle} className="cursor-pointer hover:underline">
          <span aria-hidden className="inline-block w-5 text-left">{open ? "−" : "+"}</span>
          Price history
        </button>
      </h2>
      {open && (
        <>
          {live && <HistoryProgress history={live.history} onPause={onPause} />}
          <HistoryTable symbol={symbol} timezone={timezone} />
        </>
      )}
    </>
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
    <div className="border-b p-3">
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
    <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-2">
      {changes.map(({ label, change }) => (
        <div key={label}>
          <dt className="text-muted-foreground">{label}</dt>
          <dd className={change ? changeTone(change.points) : "text-muted-foreground"}>
            {change ? `${formatPoints(change.points, i)} (${formatPercent(change.percent)})` : "–"}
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
    <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-2">
      {prices.map(({ label, price }) => (
        <div key={label}>
          <dt className="text-muted-foreground">{label}</dt>
          <dd>{price === undefined ? "–" : formatPrice(price, i)}</dd>
        </div>
      ))}
    </dl>
  );
}

type DetailProps = { instrument: Instrument; quote?: Quote; timezone: string; calendar?: number; onEvent: (event: CalendarEvent) => void };

function Detail({ instrument: i, quote, timezone, calendar, onEvent }: DetailProps) {
  const [error, setError] = useState("");
  const unit = i.asset_class === "rate" ? "%" : "";
  const agenda = <AgendaLines symbol={i.symbol} version={calendar} timezone={timezone} onEvent={onEvent} />;
  return (
    <>
      <div className="flex items-baseline gap-4">
        <h1 className="text-xl font-semibold text-primary">{i.symbol}</h1>
        <button
          type="button"
          onClick={() => openChart(i.symbol).then(() => setError(""), (e) => setError(String(e)))}
          className="underline underline-offset-4 hover:text-primary"
        >
          open chart
        </button>
        {error && <span role="alert" className="text-destructive">The chart window did not open. {error}</span>}
      </div>
      <p className="text-muted-foreground">{i.name}</p>
      {quote ? (
        <>
          <p className={cn("mt-4 text-3xl font-semibold", quote.state === "stale" && "text-muted-foreground")}>
            {formatPrice(quote.bid, i)}{unit}
          </p>
          {quote.ask != null && (
            <p className="mt-1 text-muted-foreground">
              Bid {formatPrice(quote.bid, i)} · Ask {formatPrice(quote.ask, i)} · Spread{" "}
              {(quote.ask - quote.bid).toFixed(i.price_decimals + 1)}
            </p>
          )}
          <p className="mt-1 text-muted-foreground">
            {stateText(quote, timezone)} · {SOURCE_TEXT[quote.source]} · {formatTime(quote.time, timezone, true)}
          </p>
          {agenda}
          <DayPrices instrument={i} quote={quote} />
          <Changes instrument={i} quote={quote} />
        </>
      ) : (
        <>
          <p className="mt-4 text-muted-foreground">Waiting for the first price.</p>
          {agenda}
        </>
      )}
    </>
  );
}

function RemoveInstrument({ symbol, onRemove }: { symbol: string; onRemove: Props["onRemove"] }) {
  const [error, setError] = useState("");
  return (
    <div className="mt-8 flex flex-wrap items-center gap-3">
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
    <div className="flex h-full">
      <section aria-label="Watchlist" className="w-112 shrink-0 overflow-y-auto border-r">
        {live?.brokers.filter((b) => b.state === "closed").map((b) => <OpenBroker key={b.id} broker={b} />)}
        {GROUPS.map(({ title, match }) => {
          const members = instruments.filter(match);
          if (!members.length) return null;
          return (
            <div key={title}>
              <h2 className="border-b bg-muted px-3 py-1 font-semibold text-muted-foreground">{title}</h2>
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
        <AddInstrument onAdd={onAdd} />
      </section>
      {current && (
        <section className="min-w-0 flex-1 overflow-y-auto p-4">
          <Detail instrument={current} quote={quotes.get(current.symbol)} timezone={timezone} calendar={live?.calendar} onEvent={onEvent} />
          <RelatedNews symbol={current.symbol} version={live?.news} timezone={timezone} />
          <PriceHistory symbol={current.symbol} live={live} timezone={timezone} onPause={onPause} />
          <RemoveInstrument key={current.symbol} symbol={current.symbol} onRemove={onRemove} />
        </section>
      )}
    </div>
  );
}
