import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Waiting } from "@/components/Waiting";
import { api, type Instrument } from "@/lib/api";
import { type How, type InstrumentView, type Overview, type ReportProgress, useLoaded, valueText, type Words } from "@/lib/macro";
import { modelName } from "@/lib/models";
import { formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import { DIRECTIONS, Say, SIDE_BY_SIDE } from "./parts";

const CHOSEN = "macro:report-symbols";
const MOST = 12;

const OVERVIEW: { id: keyof Overview; name: string }[] = [
  { id: "fed", name: "The Fed and interest rates" },
  { id: "economy", name: "Inflation, jobs and growth" },
  { id: "stress", name: "Stress and money in the system" },
  { id: "positions", name: "Big traders (COT)" },
  { id: "news", name: "News of the week" },
  { id: "watch", name: "What comes next" },
  { id: "missed", name: "What is easy to miss" },
];
const PARTS = [
  { id: "economy", name: "The economy and this market" },
  { id: "positions", name: "Big traders (COT)" },
  { id: "news", name: "News" },
  { id: "patterns", name: "Habits: together, after results, months" },
  { id: "missed", name: "What is easy to miss" },
] as const;
const chosenSymbols = () => localStorage.getItem(CHOSEN)?.split(",") ?? ["GOLD", "US100", "EURUSD"];

type Props = { instruments: Instrument[]; timezone: string };

/** Written when it is asked for, from the numbers of this screen. All of them are kept. */
export function Report({ instruments, timezone }: Props) {
  const [progress, setProgress] = useState<ReportProgress | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const running = progress?.running ?? false;
  const { data: list } = useLoaded(`${progress?.last}`, api.macroReports);
  const id = open ?? list?.[0]?.id ?? null;
  const { data: report, error: failed } = useLoaded(`${id}`, async () => (id === null ? null : api.macroReport(id)));

  useEffect(() => {
    let timer: number;
    const ask = () => api.macroReportProgress().then((next) => {
      setProgress(next);
      if (next.running) timer = window.setTimeout(ask, 1000);
    }, () => { timer = window.setTimeout(ask, 3000); });
    void ask();
    return () => clearTimeout(timer);
  }, [running]);

  async function write(symbols: string[], how: How = "strong") {
    setError("");
    try {
      setProgress(await api.writeMacroReport(symbols, how));
      setOpen(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="flex flex-col gap-2 lg:h-full lg:flex-row">
      <div className="surface shrink-0 pb-2 lg:w-80 lg:overflow-y-auto">
        <Asking instruments={instruments} running={running} onWrite={write} />
        <div role="status" className="px-3">
          {running && !progress!.waiting && <p className="pb-3 text-primary">{progress!.doing} ({progress!.done} of {progress!.of} parts done). It takes one to three minutes, also when you leave this page.</p>}
        </div>
        {progress && progress.waiting && (
          <div className="px-3 pb-3">
            <Waiting
              againAt={progress.again_at}
              doing={progress.doing && `${progress.doing} (${progress.done} of ${progress.of} parts done)`}
              onSmall={() => void write(chosenSymbols(), "small")}
              onStop={() => void api.stopMacroReport().then(setProgress, (e: Error) => setError(e.message))}
            />
          </div>
        )}
        {(error || progress?.error) && !running && <p role="alert" className="px-3 pb-3 text-destructive">{error || progress!.error}</p>}
        <h2 className="border-t px-3 pt-3 pb-1 font-semibold">Reports</h2>
        {list?.length === 0 && <p className="px-3 pb-3 text-muted-foreground">None yet. Choose instruments and write the first one.</p>}
        <ul className="max-h-40 overflow-y-auto px-1.5 lg:max-h-none">
          {list?.map((r) => (
            <li key={r.id}>
              <button type="button" aria-current={r.id === id || undefined} onClick={() => setOpen(r.id)} className={cn("w-full px-1.5 py-1.5 text-left hover:bg-muted", r.id === id && "bg-selected hover:bg-selected")}>
                <span className={cn(r.id === id && "font-semibold text-primary")}>{formatTime(r.written_at, timezone)}</span>
                <span className="block truncate text-muted-foreground">{r.symbols.join(", ")}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div className={cn("min-w-0 flex-1 lg:min-h-0 lg:overflow-y-auto", (report || failed) && "surface p-4")}>
        {failed && <p role="alert" className="text-destructive">{failed}</p>}
        {report && (
          <article key={report.id} className="space-y-8 lg:px-2">
            <header>
              <h1 className="font-semibold">Report of {formatTime(report.written_at, timezone)}</h1>
              <Say words={report.content.overview.headline} className="mt-2 max-w-none text-xl font-semibold" />
              <p className="mt-2 text-muted-foreground">
                Written by {modelName(report.model)} from the numbers of this app. A model can be wrong, and nobody knows the future.
                {report.small && " This is a small model: it is simpler and more often wrong."}
                {report.content.unknown.length > 0 && ` These numbers in the text are not in our data, so do not trust them: ${report.content.unknown.join(", ")}.`}
              </p>
            </header>
            {report.content.instruments.length > 0 && <Glance views={report.content.instruments} />}
            <div className={SIDE_BY_SIDE}>
              {OVERVIEW.map(({ id: part, name }) => <Part key={part} name={name} words={report.content.overview[part]} />)}
            </div>
            {report.content.instruments.map((view) => <View key={view.symbol} view={view} />)}
          </article>
        )}
      </div>
    </div>
  );
}

function Asking({ instruments, running, onWrite }: { instruments: Instrument[]; running: boolean; onWrite: (symbols: string[]) => void }) {
  const [chosen, setChosen] = useState<string[]>(chosenSymbols);
  const symbols = instruments.map((i) => i.symbol).filter((s) => chosen.includes(s));
  function toggle(symbol: string) {
    const next = symbols.includes(symbol) ? symbols.filter((s) => s !== symbol) : [...symbols, symbol];
    localStorage.setItem(CHOSEN, next.join(","));
    setChosen(next);
  }
  return (
    <fieldset disabled={running} className="p-3">
      <legend className="sr-only">Instruments of the report</legend>
      <p className="mb-2 font-semibold">Write a report about</p>
      <div className="flex flex-wrap gap-1.5">
        {instruments.map(({ symbol }) => {
          const on = symbols.includes(symbol);
          return (
            <button
              key={symbol}
              type="button"
              aria-pressed={on}
              disabled={!on && symbols.length >= MOST}
              onClick={() => toggle(symbol)}
              className={cn("chip px-2.5 disabled:opacity-50", on ? "chip-on" : "text-muted-foreground")}
            >
              {symbol.split(".")[0]}
            </button>
          );
        })}
      </div>
      <Button className="mt-3 w-full" disabled={running || !symbols.length} onClick={() => onWrite(symbols)}>{running ? "Writing…" : "Write a new report"}</Button>
    </fieldset>
  );
}

const Direction = ({ view }: { view: InstrumentView }) => (
  <>
    <span className={cn("font-semibold", DIRECTIONS[view.direction].colour)}>{DIRECTIONS[view.direction].text}</span>{" "}
    <span className="text-muted-foreground">{view.sure === "medium" ? "medium sure" : view.sure === "high" ? "quite sure" : "not sure"}</span>
  </>
);

const priceText = (price: number) => valueText(price, "", price > 1000 ? 1 : price > 20 ? 2 : 4);

function Glance({ views }: { views: InstrumentView[] }) {
  return (
    <ul className="flex flex-wrap gap-2">
      {views.map((view) => (
        <li key={view.symbol}>
          <a href={`#report-${view.symbol}`} onClick={(e) => { e.preventDefault(); document.getElementById(`report-${view.symbol}`)?.scrollIntoView({ block: "start" }); }} className="block rounded-md bg-muted/50 px-3 py-1.5 hover:bg-muted">
            <span className="font-semibold">{view.symbol.split(".")[0]}</span> <Direction view={view} />
          </a>
        </li>
      ))}
    </ul>
  );
}

function Part({ name, words }: { name: string; words: Words | null }) {
  if (!words) return null;
  return (
    <section>
      <h2 className="mb-3 border-b pb-2 font-semibold text-primary">{name}</h2>
      <Say words={words} className="max-w-none" />
    </section>
  );
}

function Reasons({ name, reasons }: { name: string; reasons: Words[] }) {
  return (
    <section>
      <h3 className="mb-3 font-semibold">{name}</h3>
      <ul className="space-y-5">{reasons.map((r) => <li key={r.english} className="border-l-2 pl-3"><Say words={r} className="max-w-none" /></li>)}</ul>
    </section>
  );
}

function View({ view }: { view: InstrumentView }) {
  return (
    <section id={`report-${view.symbol}`} className="space-y-8 border-t pt-6">
      <header>
        <h2 className="text-lg"><span className="font-semibold">{view.symbol}</span> <Direction view={view} /></h2>
        {view.price !== null && <p className="text-muted-foreground">Price when this was written: {priceText(view.price)}</p>}
      </header>
      <Say words={view.summary} className="max-w-none" />
      <div className={SIDE_BY_SIDE}>
        <Reasons name="▲ Speaks for a rise" reasons={view.speaks_for_rise} />
        <Reasons name="▼ Speaks for a fall" reasons={view.speaks_for_fall} />
      </div>
      <div className={SIDE_BY_SIDE}>{PARTS.map(({ id, name }) => <Part key={id} name={name} words={view[id]} />)}</div>
      {view.levels.length > 0 && (
        <section>
          <h3 className="mb-1 font-semibold">Important levels</h3>
          <table className="w-full">
            <tbody>
              {view.levels.map((level) => (
                <tr key={level.name} className="border-t align-top">
                  <td className="w-28 py-1.5 pr-3 text-right font-semibold">{priceText(level.price)}</td>
                  <td className="w-40 py-1.5 pr-3 text-muted-foreground">{level.name}</td>
                  <td className="py-1.5"><Say words={level.why} className="max-w-none" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <Reasons name="What would change this view" reasons={view.would_change} />
    </section>
  );
}
