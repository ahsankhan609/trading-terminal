import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Details } from "@/components/NewsFeed";
import { Shapes } from "@/components/Shapes";
import { Select } from "@/components/ui/input";
import { api, type Instrument, type Live, type Rated, type SentimentFilter } from "@/lib/api";
import { ago, useNews, useNow } from "@/lib/news";
import { formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import { Moods } from "@/screens/sentiment/Moods";
import { QuotesContext } from "@/screens/sentiment/Price";
import { Row } from "@/screens/sentiment/Row";

const SCOPE = "sentiment:scope";
const PAGE = 50;
// All of the 24 hours at once: prices change this list, and a page that stays from before would keep items that left it.
const WHOLE_DAY = 500;
const HEAD = "sticky top-0 z-10 bg-card px-3 py-2 text-left font-normal text-muted-foreground";
const SCOPES = [
  { id: "watchlist", label: "Watchlist", about: "Only news about the instruments in your watchlist" },
  { id: "all", label: "All", about: "News of all sources, about all instruments and the world" },
];

type Props = {
  instruments: Instrument[];
  live: Live | null;
  timezone: string;
  /** Puts an instrument of IC Markets in the watchlist. */
  onAdd: (symbol: string) => Promise<void>;
};

/** How good or bad each news item is, and what the price did after it. */
export function Sentiment({ instruments, live, timezone, onAdd }: Props) {
  const [scope, setScope] = useState(() => (localStorage.getItem(SCOPE) === "all" ? "all" : "watchlist"));
  const [symbol, setSymbol] = useState("");
  const [against, setAgainst] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [opened, setOpened] = useState(() => new Set<number>());
  const minute = useNow(60_000);
  // Prices decide what went the other way, so that list is also asked for again without new news.
  const version = `${live?.news} ${instruments.map((i) => i.symbol).join()} ${against ? minute : ""}`;
  const filter: SentimentFilter = { everything: scope === "all" && !symbol, symbol, against };
  const { items, ended, error, more } = useNews<SentimentFilter, Rated>(filter, version, against ? WHOLE_DAY : PAGE, api.sentiment);
  const quotes = useMemo(() => new Map(live?.quotes.map((q) => [q.symbol, q])), [live?.quotes]);
  const now = useNow();
  const today = formatTime(new Date(now).toISOString(), timezone).split(", ")[0]!;

  const item = useRef<HTMLDivElement>(null);
  const last = useRef<number | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!end.current || ended) return;
    const observer = new IntersectionObserver(([entry]) => entry?.isIntersecting && void more(), { root: scroller.current, rootMargin: "600px" });
    observer.observe(end.current);
    return () => observer.disconnect();
  }, [ended, more, items?.length]);

  /** A change of what is listed closes the item, and the focus stays where it is. */
  function close() {
    last.current = null;
    setOpen(null);
  }
  const show = useCallback((id: number) => {
    setOpen(id);
    setOpened((old) => new Set(old).add(id));
  }, []);

  // The keyboard goes into the opened item, and back to its headline afterwards.
  useEffect(() => {
    if (open === null) {
      if (last.current !== null) scroller.current?.querySelector<HTMLElement>(`[data-item="${last.current}"]`)?.focus({ preventScroll: true });
      return;
    }
    last.current = open;
    item.current?.focus();
    function escape(event: KeyboardEvent) {
      const typing = (event.target as HTMLElement).closest("input, textarea, select");
      if (event.key === "Escape" && !event.defaultPrevented && !typing) setOpen(null);
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open]);

  return (
    <div className="flex h-full flex-col gap-2 px-2">
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <div role="group" aria-label="Which news" className="segmented">
          {SCOPES.map(({ id, label, about }) => (
            <button
              key={id}
              type="button"
              aria-pressed={id === scope && !symbol}
              title={about}
              onClick={() => {
                localStorage.setItem(SCOPE, id);
                setScope(id);
                setSymbol("");
                close();
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <Select aria-label="Instrument" value={symbol} onChange={(e) => {
          setSymbol(e.target.value);
          close();
        }} className="h-8 w-40 border-transparent bg-card">
          <option value="">Any instrument</option>
          {instruments.map((i) => <option key={i.symbol} value={i.symbol}>{i.symbol}</option>)}
        </Select>
        <button
          type="button"
          aria-pressed={against}
          title="Only news of the last 24 hours with a clear rating, after which the price of an instrument it is about moved the other way by at least 0.05 %"
          onClick={() => {
            setAgainst(!against);
            close();
          }}
          className={cn("chip", against && "chip-on")}
        >
          Price went the other way
        </button>
      </div>
      <Moods
        instruments={instruments}
        live={live}
        chosen={symbol}
        onChoose={(next) => {
          setSymbol(next);
          close();
        }}
      />
      <div className="relative min-h-0 flex-1">
        {/* It stays while an item is open over it, so that it keeps its place. */}
        <div ref={scroller} inert={open !== null} className="surface h-full overflow-auto">
          <table aria-label="News and prices" className="w-full min-w-[63rem] table-fixed border-separate border-spacing-0">
            <thead>
              <tr>
                <th scope="col" className={cn(HEAD, "w-32")}>Time</th>
                <th scope="col" className={HEAD}>News</th>
                <th scope="col" className={cn(HEAD, "w-64")}>Score</th>
                <th scope="col" className={cn(HEAD, "w-[22.5rem]")}>Instruments</th>
              </tr>
            </thead>
            <tbody>
              <QuotesContext value={quotes}>
                {items?.map((entry) => (
                  <Row
                    key={entry.id}
                    item={entry}
                    age={ago(entry.published_at, now)}
                    today={today}
                    timezone={timezone}
                    instruments={instruments}
                    opened={opened.has(entry.id)}
                    onOpen={show}
                  />
                ))}
              </QuotesContext>
            </tbody>
          </table>
          {error && <p role="alert" className="p-3 text-destructive">{error}</p>}
          {!items && !error && <Shapes kind="rows" count={8} className="p-3" />}
          {items?.length === 0 && (
            <p className="p-3 text-muted-foreground">
              {against
                ? "No news of the last 24 hours with a clear rating was followed by a price that went the other way."
                : symbol
                  ? `No news about ${symbol} was found.`
                  : "No news yet. The first items come within a minute."}
            </p>
          )}
          <div ref={end} className="h-px" />
        </div>
        {open !== null && (
          <div ref={item} tabIndex={-1} className="absolute inset-0 z-20 flex rounded-lg bg-background outline-none">
            <Details key={open} id={open} {...{ instruments, live, timezone, onAdd }} onClose={() => setOpen(null)} />
          </div>
        )}
      </div>
    </div>
  );
}
