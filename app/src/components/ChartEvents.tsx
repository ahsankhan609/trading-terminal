import type { IChartApi } from "lightweight-charts";
import { type RefObject, useEffect, useState } from "react";
import type { Feed } from "@/chart/feed";
import { useMarks } from "@/chart/useMarks";
import { Actual } from "@/components/EventParts";
import { api, type CalendarEvent } from "@/lib/api";
import { countdown, nameOfDay, openEvent } from "@/lib/calendar";
import { useNow } from "@/lib/news";
import { formatShort, formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const LISTED = 6; // in one card
const NEAR = 16; // pixels: marks that are closer become one
const CARD = 360;
const BESIDE = 12; // between the line and the card
const ABOVE_NEWS = 28; // the marks of the news are below them

type Mark = { x: number; events: CalendarEvent[]; coming: boolean };

type Props = {
  chart: IChartApi;
  feed: Feed;
  box: RefObject<HTMLDivElement | null>;
  symbol: string;
  /** Goes up when there is something new in the calendar. */
  version?: number;
  timezone: string;
};

export function CalendarIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 14 14" aria-hidden className={cn("size-3.5", className)}>
      <path d="M1 2.5h12v11H1z M4 0.5v3 M10 0.5v3" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path d="M1 3h12v3H1z" fill="currentColor" />
    </svg>
  );
}

/** Green or red when all results of a mark say the same about the currency. */
function toneOf({ events, coming }: Mark) {
  if (coming) return "text-primary";
  const effects = new Set(events.map((e) => e.effect).filter(Boolean));
  if (effects.size !== 1) return "text-muted-foreground";
  return effects.has("positive") ? "text-positive" : "text-destructive";
}

/** The important events, below the candles of their time, and the coming ones to the right of them. */
export function ChartEvents({ chart, feed, box, symbol, version, timezone }: Props) {
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const { open, enter, leave } = useMarks<string>(chart);
  const now = useNow();
  const first = feed.bars[0]?.bar[0];
  useEffect(() => {
    if (first === undefined) return;
    let stale = false;
    let timer: number;
    const load = () =>
      api.chartEvents(symbol, new Date(first * 1000)).then(
        (found) => !stale && setEvents(found),
        () => {
          if (!stale) timer = window.setTimeout(load, 5000);
        },
      );
    void load();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [symbol, first, version]);

  if (!events.length || !feed.bars.length || !box.current) return null;
  const scale = chart.timeScale();
  const width = scale.width();
  const last = feed.bars.length - 1;
  const marks: Mark[] = [];
  for (const event of events) {
    const at = Date.parse(event.at);
    const coming = at > now;
    const index = feed.indexOf(at / 1000);
    const x = scale.logicalToCoordinate((coming ? index : Math.min(last, index)) as Parameters<typeof scale.logicalToCoordinate>[0]);
    if (index < 0 || x === null || x < 0 || x > width) continue;
    const near = marks.at(-1);
    if (near && near.coming === coming && x - near.x < NEAR) near.events.push(event);
    else marks.push({ x, events: [event], coming });
  }
  const shown = marks.find((m) => m.events[0]!.id === open);
  const bottom = scale.height() + ABOVE_NEWS;
  const room = Math.min(CARD, width - 8);
  // Left of the line, because what the prices did after the event is on the right.
  const beside = (x: number) => (x - BESIDE - room >= 4 ? x - BESIDE - room : Math.min(x + BESIDE, width - room - 4));

  return (
    <div role="group" aria-label={`Events for ${symbol}`} className="pointer-events-none absolute inset-0 z-20">
      {shown && (
        <span aria-hidden className="absolute top-0 border-l border-dotted border-foreground/70" style={{ left: shown.x, bottom: bottom + 18 }} />
      )}
      {marks.map((mark) => {
        const { id, title, at } = mark.events[0]!;
        return (
          <button
            key={id}
            type="button"
            aria-label={`${title}, ${formatTime(at, timezone)}${mark.events.length > 1 ? `, and ${mark.events.length - 1} more` : ""}`}
            aria-expanded={id === open}
            onPointerEnter={() => enter(id)}
            onPointerLeave={leave}
            onClick={() => enter(id)}
            className={cn("pointer-events-auto absolute flex size-4.5 -translate-x-1/2 items-center justify-center rounded-sm bg-card", toneOf(mark), id === open && "ring-1 ring-foreground")}
            style={{ left: mark.x, bottom }}
          >
            <CalendarIcon />
          </button>
        );
      })}
      {shown && (
        <Card
          key={open}
          mark={shown}
          now={now}
          timezone={timezone}
          style={{ left: beside(shown.x), bottom: bottom + 24, width: room }}
          onEnter={() => enter(open!)}
          onLeave={leave}
        />
      )}
    </div>
  );
}

type CardProps = {
  mark: Mark;
  now: number;
  timezone: string;
  style: { left: number; bottom: number; width: number };
  onEnter: () => void;
  onLeave: () => void;
};

function Card({ mark, now, timezone, style, onEnter, onLeave }: CardProps) {
  const [error, setError] = useState("");
  const more = mark.events.length - LISTED;
  return (
    <div onPointerEnter={onEnter} onPointerLeave={onLeave} style={style} className="pop pointer-events-auto absolute rounded-lg border border-l-4 border-input border-l-primary bg-popover p-3 shadow-float">
      <ul>
        {mark.events.slice(0, LISTED).map((event, n) => (
          <li key={event.id}>
            {event.at !== mark.events[n - 1]?.at && (
              <p className={cn("text-muted-foreground", n && "mt-2")}>
                {event.whole_day ? nameOfDay(event.at.slice(0, 10), "short") : formatShort(event.at, timezone)}
                {mark.coming && !event.whole_day && <span className="text-primary"> · in {countdown(Date.parse(event.at) - now)}</span>}
              </p>
            )}
            <button
              type="button"
              title="Opens it in the calendar"
              onClick={() => openEvent(event).catch((e) => setError(`The calendar did not open. ${String(e)}`))}
              className="block w-full py-0.5 text-left hover:text-primary"
            >
              <span className="font-semibold">{event.currency}</span> {event.title} <Actual event={event} />
              <span className="text-muted-foreground">
                {event.forecast && ` · forecast ${event.forecast}`}
                {event.previous && ` · previous ${event.previous}`}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="mt-1 text-muted-foreground">And {more} more. Zoom in to see them.</p>}
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  );
}
