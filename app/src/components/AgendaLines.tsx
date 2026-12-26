import type { ReactNode } from "react";
import { Actual } from "@/components/EventParts";
import type { CalendarEvent } from "@/lib/api";
import { countdown, dayOf, dayOfEvent, nameOfDay, useAgenda } from "@/lib/calendar";
import { ago, useNow } from "@/lib/news";
import { formatShort } from "@/lib/time";

type Props = { symbol: string; version?: number; timezone: string; onEvent: (event: CalendarEvent) => void };

/** Up to three lines about the instrument from the calendar. A click opens the event. */
export function AgendaLines({ symbol, version, timezone, onEvent }: Props) {
  const agenda = useAgenda(symbol, version);
  const now = useNow(1000);
  if (!agenda) return null;
  const [closed, last, next] = [agenda.closed[0], agenda.last[0], agenda.next[0]];
  if (!closed && !last && !next) return null;
  const today = dayOf(now, timezone);
  const others = (events: CalendarEvent[]) => events.length > 1 && <Quiet> · {events.length - 1} more</Quiet>;
  return (
    <ul aria-label="From the calendar" className="mt-4 max-w-4xl border-t pt-1">
      {closed && (
        <Line name={dayOfEvent(closed, timezone) === today ? "Today" : nameOfDay(dayOfEvent(closed, timezone), "short")} onClick={() => onEvent(closed)}>
          <span className="text-primary">
            {closed.kind === "market"
              ? closed.title
              : `Bank holiday: ${agenda.closed.map((e) => `${e.title} (${e.countries.toSorted().join(", ")})`).join(", ")}`}
          </span>
          {!closed.whole_day && <Quiet> · {formatShort(closed.at, timezone)} for you</Quiet>}
        </Line>
      )}
      {last && (
        <Line name="Last" onClick={() => onEvent(last)}>
          <Name event={last} /> <Actual event={last} />
          <Quiet>
            {last.forecast && ` · forecast ${last.forecast}`}
            {last.previous && ` · previous ${last.previous}`}
          </Quiet>
          {others(agenda.last)}
          <Quiet> · {ago(last.at, now)}</Quiet>
        </Line>
      )}
      {next && (
        <Line name="Next" onClick={() => onEvent(next)}>
          <Name event={next} />{" "}
          {next.whole_day ? <span className="text-primary">{nameOfDay(next.at.slice(0, 10), "short")}</span> : (
            <span className="text-primary" title={formatShort(next.at, timezone)}>in {countdown(Date.parse(next.at) - now)}</span>
          )}
          {!next.whole_day && <Quiet> · {formatShort(next.at, timezone)}</Quiet>}
          {next.forecast && <Quiet> · forecast {next.forecast}</Quiet>}
          {others(agenda.next)}
        </Line>
      )}
    </ul>
  );
}

const Quiet = ({ children }: { children: ReactNode }) => <span className="text-muted-foreground">{children}</span>;

const Name = ({ event }: { event: CalendarEvent }) => (
  <>
    <span className="font-semibold">{event.currency}</span> {event.title}
  </>
);

function Line({ name, onClick, children }: { name: string; onClick: () => void; children: ReactNode }) {
  return (
    <li>
      <button type="button" onClick={onClick} title="Opens it in the calendar" className="flex w-full gap-3 rounded-md px-2 py-1 text-left hover:bg-muted">
        <span className="min-w-14 shrink-0 text-muted-foreground">{name}</span>
        <span className="min-w-0">{children}</span>
      </button>
    </li>
  );
}
