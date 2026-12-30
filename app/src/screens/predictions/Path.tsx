import { useEffect, useMemo, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { api, type Quote } from "@/lib/api";
import { dayText, useLoaded } from "@/lib/macro";
import { changeText, chanceText, type Goal, type Prediction, priceText, type Step, wasRight } from "@/lib/predictions";
import { stateText } from "@/lib/quotes";
import { cn } from "@/lib/utils";
import { Mark as Kind } from "./parts";
import { PathChart } from "./PathChart";
import { type Mark, marksOf } from "./trail";

const REFRESH_MS = 60_000;
const SHOWN = "prediction-trail";
const PARTS = [
  { id: "lines", name: "Earlier ranges" },
  { id: "marks", name: "Marks" },
] as const;

function savedShown() {
  try {
    const saved = JSON.parse(localStorage.getItem(SHOWN) ?? "{}") as Partial<Record<"lines" | "marks", boolean>>;
    return { lines: saved.lines !== false, marks: saved.marks !== false };
  } catch {
    return { lines: true, marks: true };
  }
}

type Props = { row: Prediction; goal: Goal; version: number | undefined; quotes: Quote[]; timezone: string; onOpen: (id: number) => void };

/** Where the price may go, where it goes now, and how all predictions around this one ended. */
export function Path({ row, goal, version, quotes, timezone, onOpen }: Props) {
  const [minute, setMinute] = useState(0);
  const [shown, setShown] = useState(savedShown);
  const [chosenId, setChosen] = useState(row.id);
  const { data, error, key } = useLoaded(`${row.id}/${goal.method}/${version}/${minute}`, () => api.predictionPath(row.id, goal.method));
  const live = Boolean(data?.symbol);
  useEffect(() => {
    if (!live) return;
    const timer = window.setInterval(() => !document.hidden && setMinute((n) => n + 1), REFRESH_MS);
    return () => clearInterval(timer);
  }, [live]);
  const marks = useMemo(() => (data ? marksOf(data.trail, data.bars.map((b) => b.day), goal.ahead) : []), [data, goal.ahead]);
  const at = Math.max(0, marks.findIndex((m) => m.step.id === chosenId));
  const mark = marks[at];
  if (data && !mark) return <p className="text-muted-foreground">This model said nothing about these days.</p>;
  // After another model was chosen, the old answer is still here for a moment.
  if (!data || !mark || !key.startsWith(`${row.id}/${goal.method}/`)) return error ? <p role="alert" className="text-destructive">{error}</p> : <Shapes label="Loading the chart." />;
  const quote = data.symbol ? quotes.find((q) => q.symbol === data.symbol) : undefined;
  const choose = (step: Step) => setChosen(step.id);
  const toggle = (id: "lines" | "marks") => {
    const next = { ...shown, [id]: !shown[id] };
    setShown(next);
    localStorage.setItem(SHOWN, JSON.stringify(next));
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground">
          {!data.symbol ? "Yahoo's daily candles. Instruments of your watchlist have live prices here." : quote ? <>IC Markets, now <span className="text-foreground">{priceText(quote.bid, row.kind)}</span>. {stateText(quote, timezone)}.</> : "IC Markets. Waiting for the live price."}
        </p>
        <div role="group" aria-label="What the chart shows" className="segmented w-fit bg-background">
          {PARTS.map(({ id, name }) => <button key={id} type="button" aria-pressed={shown[id]} onClick={() => toggle(id)}>{name}</button>)}
        </div>
      </div>
      <PathChart name={row.symbol} bars={data.bars} day={row.day} chosen={mark.step} onChoose={choose} {...{ marks, shown, quote }} />
      <Legend marks={marks} />
      <section aria-label="The chosen prediction" className="rounded-lg bg-background p-3">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <h3 className="font-semibold">From the close of {dayText(mark.step.day)}</h3>
          <Kind live={mark.step.live} />
          <div className="ml-auto flex gap-1">
            <Button variant="outline" disabled={at === 0} onClick={() => choose(marks[at - 1]!.step)}>Earlier</Button>
            <Button variant="outline" disabled={at === marks.length - 1} onClick={() => choose(marks[at + 1]!.step)}>Later</Button>
            {mark.step.id !== row.id && <Button variant="outline" onClick={() => onOpen(mark.step.id)}>Open it</Button>}
          </div>
        </div>
        <Ended kind={row.kind} mark={mark} ahead={goal.ahead} quote={quote} />
      </section>
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  );
}

/** What was said, and what came or is so now. */
function Ended({ mark: { step, range, ends, inside, late }, ahead, kind, quote }: { mark: Mark; kind: Prediction["kind"]; ahead: number; quote: Quote | undefined }) {
  const came = step.results.find((r) => r.ahead === ahead);
  const now = !came && quote ? Math.log(quote.bid / step.close) : null;
  const within = now !== null && now >= range.low && now <= range.high;
  return (
    <>
      <p>
        It said: {chanceText(range.chance)} to rise, and with a chance of 80% between {priceText(step.close * Math.exp(range.low), kind)} and {priceText(step.close * Math.exp(range.high), kind)} after {ahead === 1 ? "1 day" : `${ahead} days`}, on {dayText(ends)}.
      </p>
      <p aria-live="polite">
        {came ? (
          <>It came: {changeText(came.move)}, <span className={inside ? "text-positive" : "text-destructive"}>{inside ? "inside the range" : "outside the range"}</span>. The direction was {wasRight(range.chance, came.move) ? "right" : "wrong"}.</>
        ) : now !== null ? (
          <>So far: {changeText(now)}, <span className={within ? "text-positive" : "text-destructive"}>{within ? "inside the range" : "outside the range"}</span>. It is not over yet.</>
        ) : (
          <span className="text-muted-foreground">The result is not known yet.</span>
        )}
        {late && <span className="text-urgent"> Made after the next session had begun, so it is not counted.</span>}
      </p>
    </>
  );
}

const Dot = ({ className }: { className: string }) => <span aria-hidden className={cn("mr-1.5 inline-block size-2.5 rounded-full", className)} />;

function Legend({ marks }: { marks: Mark[] }) {
  const count = (live: boolean) => {
    const ended = marks.filter((m) => m.step.live === live && m.inside !== null && !m.late);
    return { all: ended.length, inside: ended.filter((m) => m.inside).length };
  };
  const [live, tests] = [count(true), count(false)];
  const said = [live.all && `${live.inside} of ${live.all} live ones`, tests.all && `${tests.inside} of ${tests.all} tests`].filter(Boolean);
  return (
    <div className="space-y-1 text-muted-foreground">
      <p className="flex flex-wrap gap-x-4">
        <span><Dot className="bg-positive" />stayed inside</span>
        <span><Dot className="bg-destructive" />went outside</span>
        <span><Dot className="border-2 border-primary" />not over yet</span>
        <span>Pale: a test of the past</span>
      </p>
      {said.length > 0 && <p>Inside the range: {said.join(", ")}. It should be about 8 of 10. Click a day to see its prediction.</p>}
    </div>
  );
}
