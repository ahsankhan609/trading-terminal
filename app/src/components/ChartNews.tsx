import type { IChartApi } from "lightweight-charts";
import { type RefObject, useEffect, useMemo, useRef, useState } from "react";
import type { Feed } from "@/chart/feed";
import { Mood, moodOf } from "@/components/Mood";
import { Bolt, Flash } from "@/components/NewsFeed";
import { type Headline, openNews } from "@/lib/api";
import { ago, useNews, useNow } from "@/lib/news";
import { formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const COUNT = 200; // the newest items about the instrument
const LISTED = 4; // in one card
const NEAR = 14; // pixels: marks that are closer become one
const CARD = 340;
const LEAVING_MS = 250; // to move the mouse from a mark to its card
const JUST_IN_MS = 90_000;

type Mark = { x: number; items: Headline[] };

type Props = {
  chart: IChartApi;
  feed: Feed;
  box: RefObject<HTMLDivElement | null>;
  symbol: string;
  /** Goes up when there is news to show. */
  version?: number;
  timezone: string;
};

/** The news about the instrument, below the candles of its time. The newest item stands at the newest candle. */
export function ChartNews({ chart, feed, box, symbol, version, timezone }: Props) {
  const filter = useMemo(() => ({ symbol }), [symbol]);
  const { items } = useNews(filter, version, COUNT);
  const now = useNow();
  const [, setMoved] = useState(0);
  const [open, setOpen] = useState<number | "newest" | null>(null); // the first item of the mark that is open
  const leaving = useRef(0);

  useEffect(() => {
    const moved = () => setMoved((n) => n + 1);
    const scale = chart.timeScale();
    scale.subscribeVisibleLogicalRangeChange(moved);
    scale.subscribeSizeChange(moved);
    return () => {
      scale.unsubscribeVisibleLogicalRangeChange(moved);
      scale.unsubscribeSizeChange(moved);
      clearTimeout(leaving.current);
    };
  }, [chart]);

  useEffect(() => {
    if (open === null) return;
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(null);
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open]);

  const newest = items?.[0];
  if (!items || !newest || !feed.bars.length || !box.current) return null;
  const scale = chart.timeScale();
  const width = scale.width();
  const place = (index: number) => scale.logicalToCoordinate(index as Parameters<typeof scale.logicalToCoordinate>[0]);
  const last = feed.bars.length - 1;
  const lastX = place(last);
  const seen = lastX !== null && lastX > 0 && lastX < width;

  const marks: Mark[] = [];
  for (const item of items) {
    const index = Math.min(last, feed.indexOf(Date.parse(item.published_at) / 1000));
    const x = index < 0 ? null : place(index);
    if (x === null || x < 0 || x > width) continue;
    const near = marks.at(-1);
    if (near && Math.abs(near.x - x) < NEAR) near.items.push(item);
    // Beside the newest candle there is the large mark already.
    else if (!seen || Math.abs(lastX - x) >= NEAR + 4) marks.push({ x, items: [item] });
  }

  const enter = (key: number | "newest") => {
    clearTimeout(leaving.current);
    setOpen(key);
  };
  const leave = () => {
    clearTimeout(leaving.current);
    leaving.current = window.setTimeout(() => setOpen(null), LEAVING_MS);
  };
  const shown = open === "newest" ? (seen ? { x: lastX, items } : undefined) : marks.find((m) => m.items[0]!.id === open);
  const bottom = scale.height() + 3;
  const justIn = now - Date.parse(newest.ingested_at ?? newest.published_at) < JUST_IN_MS;

  return (
    <div role="group" aria-label={`News about ${symbol}`} className="pointer-events-none absolute inset-0 z-10">
      {marks.map(({ x, items: [first, ...rest] }) => (
        <button
          key={first!.id}
          type="button"
          aria-label={`${rest.length + 1} news, ${formatTime(first!.published_at, timezone)}`}
          onPointerEnter={() => enter(first!.id)}
          onPointerLeave={leave}
          onClick={() => enter(first!.id)}
          className="pointer-events-auto absolute flex size-4 -translate-x-1/2 items-center justify-center"
          style={{ left: x, bottom }}
        >
          <span
            className={cn(
              "size-1.5 rounded-full",
              [first!, ...rest].some((i) => i.urgent) ? "bg-[#ff8533]" : "bg-news",
              open === first!.id && "ring-2 ring-foreground",
            )}
          />
        </button>
      ))}
      {seen && (
        <button
          type="button"
          aria-label={`Latest news about ${symbol}`}
          aria-expanded={open === "newest"}
          onPointerEnter={() => enter("newest")}
          onPointerLeave={leave}
          onClick={() => enter("newest")}
          className={cn(
            "pointer-events-auto absolute flex size-6 -translate-x-1/2 items-center justify-center rounded-full bg-news text-white",
            justIn && "motion-safe:animate-pulse",
            open === "newest" && "ring-2 ring-foreground",
          )}
          style={{ left: lastX, bottom }}
        >
          <Bolt className="h-3.5 w-2.5 fill-current" />
        </button>
      )}
      {shown && (
        <Card
          title={open === "newest" ? "Latest updates" : "News at this time"}
          items={shown.items}
          symbol={symbol}
          now={now}
          timezone={timezone}
          style={{
            left: Math.max(4, Math.min(shown.x - CARD / 2, width - CARD - 4)),
            bottom: bottom + 30,
            width: Math.min(CARD, width - 8),
          }}
          onEnter={() => enter(open!)}
          onLeave={leave}
        />
      )}
    </div>
  );
}

type CardProps = {
  title: string;
  items: Headline[];
  symbol: string;
  now: number;
  timezone: string;
  style: { left: number; bottom: number; width: number };
  onEnter: () => void;
  onLeave: () => void;
};

function Card({ title, items, symbol, now, timezone, style, onEnter, onLeave }: CardProps) {
  const [error, setError] = useState("");
  const show = (id: number | null) => openNews(id, symbol).catch((e) => setError(`The news window did not open. ${String(e)}`));
  const more = items.length - LISTED;
  return (
    <div
      onPointerEnter={onEnter}
      onPointerLeave={onLeave}
      style={style}
      className="pointer-events-auto absolute border border-l-4 border-l-news bg-card p-3 shadow-lg shadow-black"
    >
      <p className="flex items-center gap-2 font-semibold">
        <Bolt className="h-3.5 w-2.5 fill-news" /> {title}
      </p>
      <ul>
        {items.slice(0, LISTED).map((item) => (
          <li key={item.id}>
            <button type="button" onClick={() => void show(item.id)} className="mt-2 block w-full text-left hover:text-primary">
              <span className="block truncate text-muted-foreground" title={formatTime(item.published_at, timezone)}>
                <Mood mood={moodOf(item, symbol)} /> {ago(item.published_at, now)} · {item.publisher}
              </span>
              <span className="line-clamp-3">
                {item.urgent && <><Flash /> </>}
                {item.title}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => void show(null)} className="mt-2 text-news hover:underline">
        See all{more > 0 && title !== "Latest updates" ? ` (${more} more here)` : ""} ›
      </button>
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  );
}
