import { isTauri } from "@tauri-apps/api/core";
import { openUrl } from "@tauri-apps/plugin-opener";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { Explain } from "@/components/AnalystReport";
import { Actual, Bars, effectText, IMPACTS } from "@/components/EventParts";
import { PastResults } from "@/components/PastResults";
import { Shapes } from "@/components/Shapes";
import { Select } from "@/components/ui/input";
import { api, type CalendarEvent, type EventDetails, type EventNote, type Moves, openChart, type Reaction } from "@/lib/api";
import { addDays, type AskedEvent, countdown, dayOf, dayOfEvent, type Day, mondayOf, nameOfDay, useEvents } from "@/lib/calendar";
import { modelName } from "@/lib/models";
import { useNow } from "@/lib/news";
import { formatPercent } from "@/lib/quotes";
import { formatTime } from "@/lib/time";
import { cn, mixed } from "@/lib/utils";

const CURRENCIES = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"];
type Impact = (typeof IMPACTS)[number]["id"];
const SHOWN = "calendar:impacts";

type Span = { unit: "day" | "week"; offset: number };
const SPANS: { label: string; span: Span }[] = [
  { label: "Today", span: { unit: "day", offset: 0 } },
  { label: "This week", span: { unit: "week", offset: 0 } },
  { label: "Next week", span: { unit: "week", offset: 1 } },
];

function daysOf({ unit, offset }: Span, today: Day): [Day, Day] {
  if (unit === "day") return [addDays(today, offset), addDays(today, offset)];
  const monday = addDays(mondayOf(today), offset * 7);
  return [monday, addDays(monday, 6)];
}

function savedImpacts(): Impact[] {
  const saved = localStorage.getItem(SHOWN)?.split(",") ?? ["high", "medium"];
  return IMPACTS.map((i) => i.id).filter((id) => saved.includes(id));
}

const clock = (event: CalendarEvent, timezone: string) =>
  event.whole_day ? "All day" : formatTime(event.at, timezone).split(", ").at(-1)!;

type Props = {
  version: number | undefined;
  timezone: string;
  /** What another place in the app wants to show here. */
  asked: AskedEvent | null;
  /** It is shown, so it is not asked for any more. */
  onShown: () => void;
};

/** The economic calendar: a day or a week, and beside it the event that was clicked. */
export function Calendar({ version, timezone, asked, onShown }: Props) {
  const now = useNow(1000);
  const today = dayOf(now, timezone);
  const [span, setSpan] = useState<Span>({ unit: "week", offset: 0 });
  const [impacts, setImpacts] = useState(savedImpacts);
  const [currency, setCurrency] = useState("");
  const [open, setOpen] = useState<CalendarEvent | null>(null);
  const [jumps, setJumps] = useState(0);
  const [first, last] = daysOf(span, today);

  useEffect(() => {
    if (!asked) return;
    const { event } = asked;
    const days = event ? Date.parse(mondayOf(dayOfEvent(event, timezone))) - Date.parse(mondayOf(today)) : 0;
    setSpan(event ? { unit: "week", offset: Math.round(days / (7 * 86400_000)) } : { unit: "day", offset: 0 });
    setCurrency("");
    setOpen(event);
    setJumps((n) => n + 1);
    onShown();
  }, [asked, onShown, timezone, today]);
  const { events, problem, error } = useEvents(first, last, timezone, version);

  const listed = useMemo(
    () =>
      events?.filter(
        (e) => (!currency || e.currency === currency) && (e.kind === "holiday" || e.kind === "market" || impacts.includes(e.importance === "none" ? "low" : e.importance)),
      ),
    [events, impacts, currency],
  );
  const next = listed?.find((e) => !e.whole_day && Date.parse(e.at) > now);

  function toggle(id: Impact) {
    const chosen = impacts.includes(id) ? impacts.filter((i) => i !== id) : [...impacts, id];
    localStorage.setItem(SHOWN, chosen.join(","));
    setImpacts(chosen);
  }

  const step = "h-8 bg-card px-3 hover:bg-muted";
  return (
    <div className="flex h-full flex-col gap-2 px-2">
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <button type="button" aria-label={`The ${span.unit} before`} onClick={() => setSpan({ ...span, offset: span.offset - 1 })} className={step}>‹</button>
        <div role="group" aria-label="Which days" className="segmented">
          {SPANS.map(({ label, span: s }) => {
            const active = s.unit === span.unit && s.offset === span.offset;
            return (
              <button
                key={label}
                type="button"
                aria-pressed={active}
                onClick={() => setSpan(s)}
              >
                {label}
              </button>
            );
          })}
        </div>
        <button type="button" aria-label={`The ${span.unit} after`} onClick={() => setSpan({ ...span, offset: span.offset + 1 })} className={step}>›</button>
        <span className="px-1 whitespace-nowrap">{first === last ? nameOfDay(first) : `${nameOfDay(first, "short")} – ${nameOfDay(last, "short")}`}</span>
        <div role="group" aria-label="Importance" className="flex gap-1">
          {IMPACTS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              aria-pressed={impacts.includes(id)}
              onClick={() => toggle(id)}
              className={cn("chip", impacts.includes(id) ? "chip-on text-foreground" : "text-muted-foreground opacity-60")}
            >
              <Bars importance={id} /> {label}
            </button>
          ))}
        </div>
        <Select aria-label="Currency" value={currency} onChange={(e) => setCurrency(e.target.value)} className="h-8 w-40 border-transparent bg-card">
          <option value="">Any currency</option>
          {CURRENCIES.map((c) => <option key={c}>{c}</option>)}
        </Select>
        {next && (
          <button type="button" onClick={() => setOpen(next)} className="ml-auto h-8 min-w-0 truncate px-2 hover:text-primary" title="The next event in this list">
            Next: {next.currency} {next.title} in <span className="font-semibold text-primary">{countdown(Date.parse(next.at) - now)}</span>
          </button>
        )}
      </div>
      {(problem || error) && <p role="alert" className="surface px-3 py-1.5 text-destructive">{error || problem}</p>}
      <div className="flex min-h-0 flex-1 gap-2">
        <List events={listed} total={events?.length ?? 0} {...{ timezone, today, now, next, open, jumps }} onOpen={setOpen} />
        {open && (
          <Details
            key={open.id}
            event={events?.find((e) => e.id === open.id) ?? open}
            {...{ version, timezone, now }}
            onClose={() => setOpen(null)}
          />
        )}
      </div>
    </div>
  );
}

type ListProps = {
  events: CalendarEvent[] | undefined;
  total: number;
  timezone: string;
  today: Day;
  now: number;
  next: CalendarEvent | undefined;
  open: CalendarEvent | null;
  /** Goes up when the list should move to the open event. */
  jumps: number;
  onOpen: (event: CalendarEvent) => void;
};

/** Beside the details there is no room for the figure before and the surprise: the details have them. */
const COLUMNS = "grid grid-cols-[4.25rem_2.25rem_1rem_minmax(0,1fr)_4.75rem] items-baseline gap-x-2 px-3 @md:grid-cols-[4.25rem_2.25rem_1rem_minmax(0,1fr)_4.75rem_4.25rem] @xl:grid-cols-[4.5rem_3rem_1.25rem_minmax(0,1fr)_5.5rem_5.5rem] @xl:gap-x-3 @4xl:grid-cols-[4.5rem_3rem_1.25rem_minmax(0,1fr)_6.5rem_6.5rem_6.5rem_6.5rem]";
const FORECAST = "hidden text-right @md:block"; // not even that with large text in a small window
const WIDE = "hidden text-right @4xl:block";

function List({ events, total, timezone, today, now, next, open, jumps, onOpen }: ListProps) {
  const days = useMemo(() => {
    const found = new Map<Day, CalendarEvent[]>();
    for (const event of events ?? []) {
      const day = dayOfEvent(event, timezone);
      found.set(day, [...(found.get(day) ?? []), event]);
    }
    // The newest first: the last day of the week, and within a day the latest time. What lasts all
    // day stands at the top of its day.
    return [...found]
      .map(([day, list]) => [day, list.toReversed().toSorted((a, b) => Number(b.whole_day) - Number(a.whole_day))] as const)
      .sort(([a], [b]) => b.localeCompare(a));
  }, [events, timezone]);

  // A week opens at the open event, or else at today. Later changes in the list do not move it.
  const box = useRef<HTMLElement>(null);
  const loaded = events !== undefined;
  useEffect(() => {
    const list = box.current;
    const row = list?.querySelector("[aria-current]");
    const now = list?.querySelector<HTMLElement>("[data-today]");
    if (row) void row.scrollIntoView({ block: "center" });
    else if (list) list.scrollTop = now ? now.offsetTop - list.offsetTop - (list.firstElementChild as HTMLElement).offsetHeight : 0;
  }, [loaded, jumps]);

  function move(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const rows = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("li button")];
    const row = rows[rows.indexOf(event.target as HTMLButtonElement) + (event.key === "ArrowDown" ? 1 : -1)];
    if (!row) return;
    event.preventDefault();
    row.focus();
    if (open) row.click(); // the details follow while they are open
  }

  return (
    <section ref={box} aria-label="Events" onKeyDown={move} className={cn("surface @container min-w-0 overflow-y-auto", open ? "w-1/2 shrink-0" : "flex-1")}>
      <div aria-hidden className={cn(COLUMNS, "sticky top-0 z-10 border-b bg-card py-1.5 text-muted-foreground")}>
        <span>Time</span><span className="col-span-3">Event</span>
        <span className="text-right">Actual</span><span className={FORECAST}>Forecast</span>
        <span className={WIDE}>Previous</span><span className={WIDE}>Surprise</span>
      </div>
      {!events && <Shapes kind="rows" count={8} className="p-3" />}
      {events?.length === 0 && (
        <p className="p-3 text-muted-foreground">{total ? "Nothing was found with these filters." : "Nothing is known for these days yet."}</p>
      )}
      {days.map(([day, list]) => (
        <section key={day} aria-label={nameOfDay(day)} data-today={day === today || undefined}>
          <h2 className={cn("border-b bg-muted/40 px-3 py-1.5 font-semibold", day === today && "text-primary")}>
            {nameOfDay(day)}{day === today && " · Today"}
          </h2>
          <ul>
            {list.map((event) => (
              <li key={event.id}>
                <Row {...{ event, timezone, now }} isNext={event.id === next?.id} active={event.id === open?.id} onOpen={() => onOpen(event)} />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </section>
  );
}

type RowProps = { event: CalendarEvent; timezone: string; now: number; isNext: boolean; active: boolean; onOpen: () => void };

function Row({ event, timezone, now, isNext, active, onOpen }: RowProps) {
  const over = !event.whole_day && Date.parse(event.at) < now;
  const quiet = event.kind === "holiday" || (over && !event.actual);
  return (
    <button
      type="button"
      aria-current={active || undefined}
      onClick={onOpen}
      className={cn(COLUMNS, "w-full rounded-none border-b border-l-3 border-l-transparent py-1.5 text-left hover:bg-muted", isNext && "border-l-primary", active && "border-l-primary bg-selected hover:bg-selected")}
    >
      <span className="whitespace-nowrap text-muted-foreground">{event.tentative && "~"}{clock(event, timezone)}</span>
      <span className="font-semibold">{event.currency}</span>
      <Bars importance={event.importance} />
      <span className={cn("col-start-4 min-w-0", quiet && "text-muted-foreground", event.importance === "high" && !quiet && "font-semibold", event.kind === "market" && "text-primary")}>
        {event.title}
        {event.kind === "holiday" && ` (${event.countries.toSorted().join(", ")})`}
        {isNext && <span className="ml-2 font-normal whitespace-nowrap text-primary">in {countdown(Date.parse(event.at) - now)}</span>}
      </span>
      <span className="text-right font-semibold"><Actual event={event} /></span>
      <span className={FORECAST}>{event.forecast}</span>
      <span className={WIDE}>{event.previous}</span>
      <span className={cn(WIDE, "text-muted-foreground")}>{event.surprise}</span>
    </button>
  );
}

type DetailsProps = { event: CalendarEvent; version: number | undefined; timezone: string; now: number; onClose: () => void };

function Details({ event, version, timezone, now, onClose }: DetailsProps) {
  const [details, setDetails] = useState<EventDetails | null>(null);
  const [error, setError] = useState("");
  const known = event.kind === "release" || event.kind === "event";
  useEffect(() => {
    if (!known) return;
    let stale = false;
    api.calendarEvent(event.id).then(
      (found) => {
        if (stale) return;
        setDetails(found);
        setError("");
      },
      (e: Error) => !stale && setError(e.message),
    );
    return () => {
      stale = true;
    };
  }, [event.id, known, version]);

  const left = Date.parse(event.at) - now;
  const time = event.whole_day ? nameOfDay(event.at.slice(0, 10)) : `${formatTime(event.at, timezone)} · ${timezone}`;
  const figures = [["Actual", <Actual key="a" event={event} />], ["Forecast", event.forecast], ["Previous", event.previous], ["Surprise", event.surprise]] as const;
  return (
    <article aria-label="Event" className="surface pop @container min-w-0 flex-1 overflow-y-auto p-5">
      <button type="button" aria-label="Close" title="Close" onClick={onClose} className="float-right -mt-2 px-2 text-xl hover:text-primary">×</button>
      <p className="flex items-center gap-3 text-muted-foreground"><Bars importance={event.importance} /> {[event.currency, ...event.countries].join(" · ")}</p>
      <h1 className="mt-2 text-2xl leading-snug font-semibold">{event.title}</h1>
      <p className="mt-2 text-muted-foreground">
        {time}
        {!event.whole_day && left > 0 && <> · <span className="text-primary">in {countdown(left)}</span></>}
        {event.tentative && " · The time is not certain"}
      </p>
      {(event.kind === "release" || event.kind === "earnings") && (
        <dl className="mt-4 grid grid-cols-2 gap-2 @md:grid-cols-4">
          {figures.map(([name, value]) => (
            <div key={name} className="tile py-2">
              <dt className="text-muted-foreground">{name}</dt>
              <dd className="text-lg font-semibold">{value || "–"}</dd>
            </div>
          ))}
        </dl>
      )}
      {event.kind === "release" && !event.actual && left < 0 && <p className="mt-2 text-muted-foreground">The result is not known yet. Some come to us an hour or more after they are published. “Explain this result” appears here with it.</p>}
      {event.effect && <p className="mt-2 text-muted-foreground">{effectText(event)}, compared with the forecast. Prices can still move the other way.</p>}
      {event.kind === "release" && event.actual && event.id.startsWith("v") && (
        <Explain topic={`event/${event.id}`} title={`${event.currency} ${event.title}: ${event.actual}`} className="mt-4">Explain this result</Explain>
      )}
      {error && <p role="alert" className="mt-3 text-destructive">{error}</p>}
      {details && <Note id={event.id} saved={details.note} />}
      {details && details.past.length > 1 && <PastResults past={details.past} timezone={timezone} />}
      {details && details.reactions.length > 0 && <Reactions reactions={details.reactions} />}
      <p className="mt-6 text-muted-foreground">
        Source: {event.source}.
        {details?.url && (
          <button type="button" onClick={() => openLink(details.url!).catch((e) => setError(String(e)))} className="ml-2 underline underline-offset-4 hover:text-primary">
            Official website
          </button>
        )}
      </p>
    </article>
  );
}

async function openLink(url: string) {
  if (isTauri()) await openUrl(url);
  else window.open(url, "_blank", "noreferrer");
}

const READING = 700; // milliseconds: who only passes by does not need an explanation
const AGAIN = 30_000;
const MOST = 6; // times

/** What the event is, in Urdu, and in English after a click. */
function Note({ id, saved }: { id: string; saved: EventNote | null }) {
  const [written, setWritten] = useState<EventNote | null>(null);
  const [english, setEnglish] = useState(false);
  const [tries, setTries] = useState(0);
  const gaveUp = tries >= MOST;
  const note = saved ?? written;
  const missing = !note;
  useEffect(() => {
    if (!missing || gaveUp) return;
    let stale = false;
    const timer = window.setTimeout(() => {
      api.explainEvent(id).then((found) => !stale && setWritten(found), () => !stale && setTries((n) => n + 1));
    }, tries ? AGAIN : READING);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [id, missing, gaveUp, tries]);
  return (
    <section aria-label="Explanation" className="mt-5 border-l-2 border-l-primary pl-4">
      {note && (english ? <p className="leading-relaxed">{note.english}</p> : <p lang="ur" dir="rtl" className="font-urdu text-lg">{mixed(note.urdu)}</p>)}
      {note && (
        <p className="mt-2 text-muted-foreground">
          <button type="button" onClick={() => setEnglish(!english)} className="mr-3 underline underline-offset-4 hover:text-primary">{english ? "اردو" : "English"}</button>
          Written by {note.model ? modelName(note.model) : "an AI model"}. It can be wrong.
        </p>
      )}
      {!note && (
        <p role="status" className="text-muted-foreground">
          {gaveUp ? "No explanation could be written now." : tries ? "The free models are busy. The app asks again by itself." : "The explanation is being written."}
        </p>
      )}
    </section>
  );
}

const strength = (r: Reaction) => (r.usual ? r.typical / r.usual : 0);

/** How the prices of the watchlist moved after the last releases. The strongest reaction comes first. */
function Reactions({ reactions }: { reactions: Reaction[] }) {
  const judged = reactions.some((r) => r.higher || r.lower);
  return (
    <section aria-label="How prices moved" className="mt-6">
      <h2 className="font-semibold">The hour after it</h2>
      <p className="mt-1 text-muted-foreground">
        How far prices moved after the last releases, and in the same hour on other days.
        {judged && " With few releases, the averages can be chance."}
      </p>
      <div className="overflow-x-auto">
        <table className="mt-2 w-full text-right whitespace-nowrap">
          <thead className="text-muted-foreground">
            <tr className="align-bottom">
              <th className="py-1 text-left font-normal">Instrument</th>
              <th className="px-3 font-normal">After it</th>
              <th className="px-3 font-normal">Other days</th>
              {judged && <th className="px-3 font-normal">Above forecast</th>}
              {judged && <th className="pl-3 font-normal">Below forecast</th>}
            </tr>
          </thead>
          <tbody>
            {reactions.toSorted((a, b) => strength(b) - strength(a)).map((r) => (
              <tr key={r.symbol} className="border-t">
                <td className="py-1 text-left">
                  <button type="button" title="Opens the chart" onClick={() => void openChart(r.symbol)} className="font-semibold hover:text-primary">{r.symbol}</button>
                </td>
                <td className="px-3">{r.typical.toFixed(2)}%</td>
                <td className="px-3 text-muted-foreground">{r.usual === null ? "–" : `${r.usual.toFixed(2)}%`}</td>
                {judged && <td className="px-3"><Average moves={r.higher} /></td>}
                {judged && <td className="pl-3"><Average moves={r.lower} /></td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Average({ moves }: { moves: Moves | null }) {
  if (!moves) return <span className="text-muted-foreground">–</span>;
  return (
    <span title={`The average of ${moves.count} releases. The price rose after ${moves.up} of them.`}>
      {formatPercent(moves.average)} <span className="text-muted-foreground">({moves.up}/{moves.count} up)</span>
    </span>
  );
}
