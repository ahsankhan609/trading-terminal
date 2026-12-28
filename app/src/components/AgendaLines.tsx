import { type ReactNode, useLayoutEffect, useRef } from "react";
import { Actual, Bars } from "@/components/EventParts";
import type { CalendarEvent } from "@/lib/api";
import { countdown, dayOf, dayOfEvent, nameOfDay, timeOf, useAgenda } from "@/lib/calendar";
import { useNow } from "@/lib/news";
import { formatShort } from "@/lib/time";

type Props = { symbol: string; version?: number; timezone: string; onEvent: (event: CalendarEvent) => void };

/** The instrument's lines from the calendar: all of today, then what comes next. A click opens the event. */
export function AgendaLines({ symbol, version, timezone, onEvent }: Props) {
  const agenda = useAgenda(symbol, version, timezone);
  const now = useNow(1000);
  const list = useRef<HTMLUListElement>(null);
  const loaded = agenda !== null;
  // On a busy day the list opens at what comes, with the last one that is over above it.
  useLayoutEffect(() => {
    const over = list.current?.querySelectorAll<HTMLElement>("[data-over]");
    const last = over?.[over.length - 1];
    if (list.current && last) list.current.scrollTop = last.offsetTop - list.current.offsetTop;
  }, [symbol, timezone, loaded]);
  if (!agenda) return null;
  const { today, next } = agenda;
  const closed = agenda.closed[0];
  if (!closed && !today.length && !next.length) return null;
  return (
    // About 8 lines, then it scrolls, so a busy day does not push the page down. Focusing a line scrolls to it.
    <ul ref={list} aria-label="From the calendar" className="mt-4 max-h-[16.5rem] max-w-4xl overflow-y-auto border-t p-0.5 pt-1">
      {closed && (
        <Line name={dayOfEvent(closed, timezone) === dayOf(now, timezone) ? "Today" : nameOfDay(dayOfEvent(closed, timezone), "short")} onClick={() => onEvent(closed)}>
          <span className="text-primary">
            {closed.kind === "market"
              ? closed.title
              : `Bank holiday: ${agenda.closed.map((e) => `${e.title} (${e.countries.toSorted().join(", ")})`).join(", ")}`}
          </span>
          {!closed.whole_day && <Quiet> · {formatShort(closed.at, timezone)} for you</Quiet>}
        </Line>
      )}
      {today.map((event) => {
        const over = !event.whole_day && Date.parse(event.at) <= now;
        return (
          <Line key={event.id} over={over} name={event.whole_day ? "Today" : `${event.tentative ? "~" : ""}${timeOf(event.at, timezone)}`} onClick={() => onEvent(event)}>
            <span className={over ? "text-muted-foreground" : undefined}>
              {over && <span className="sr-only">Over: </span>}
              <Name event={event} />
              <span className="ml-2"><Bars importance={event.importance} /></span>
            </span>
            {!over && !event.whole_day && <Countdown event={event} now={now} timezone={timezone} />}
            {event.actual && <> · <Actual event={event} /></>}
            <Quiet>
              {event.forecast && ` · forecast ${event.forecast}`}
              {event.previous && ` · previous ${event.previous}`}
            </Quiet>
          </Line>
        );
      })}
      {!today.length && next.length > 0 && (
        <li className="px-2 py-1 text-muted-foreground">No important events today</li>
      )}
      {next.map((events) => {
        const event = events[0]!; // a moment has at least one
        return (
          <Line key={event.id} name="Next" onClick={() => onEvent(event)}>
            <Name event={event} />{" "}
            {event.whole_day ? (
              <span className="text-primary">{nameOfDay(event.at.slice(0, 10), "short")}</span>
            ) : (
              <>
                <Countdown event={event} now={now} timezone={timezone} />
                <Quiet> · {formatShort(event.at, timezone)}</Quiet>
              </>
            )}
            {event.forecast && <Quiet> · forecast {event.forecast}</Quiet>}
            {events.length > 1 && <Quiet> · {events.length - 1} more</Quiet>}
          </Line>
        );
      })}
    </ul>
  );
}

const Quiet = ({ children }: { children: ReactNode }) => <span className="text-muted-foreground">{children}</span>;

/** The euro has many countries, so theirs is said. */
const Name = ({ event }: { event: CalendarEvent }) => (
  <>
    <span className="font-semibold">{event.currency}</span>
    {event.currency === "EUR" && event.countries.length > 0 && <Quiet> · {event.countries.toSorted().join(", ")}</Quiet>} {event.title}
  </>
);

const Countdown = ({ event, now, timezone }: { event: CalendarEvent; now: number; timezone: string }) => (
  <span className="text-primary" title={formatShort(event.at, timezone)}> in {countdown(Date.parse(event.at) - now)}</span>
);

function Line({ name, over, onClick, children }: { name: string; over?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <li data-over={over || undefined}>
      <button type="button" onClick={onClick} title="Opens it in the calendar" className="flex w-full gap-3 rounded-md px-2 py-1 text-left hover:bg-muted">
        <span className="min-w-14 shrink-0 text-muted-foreground tabular-nums">{name}</span>
        <span className="min-w-0 break-words">{children}</span>
      </button>
    </li>
  );
}
