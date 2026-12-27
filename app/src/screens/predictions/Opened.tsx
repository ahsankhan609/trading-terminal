import { useEffect, useMemo, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { dayText, useLoaded, type Words } from "@/lib/macro";
import {
  changeText, chanceText, type Goal, METHODS, methodName, moveOf, type OpenedPrediction, pointsText, priceText, saidOf, toneOf, USUAL, wasRight,
} from "@/lib/predictions";
import { formatShort } from "@/lib/time";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say } from "@/screens/macro/parts";
import { AmericanData, GoalBar, Mark, Text, Verdict } from "./parts";
import { PathChart } from "./PathChart";

const WHY: Words = {
  english: "These reasons say what moved the model. They do not say what moves the market.",
  urdu: "یہ وجوہات بتاتی ہیں کہ model کس چیز سے متاثر ہوا۔ یہ نہیں بتاتیں کہ market کس چیز سے چلتی ہے۔",
};
const UNUSED: Words = {
  english: "Kept with this prediction, but the models do not use it yet: the app does not know enough of its past.",
  urdu: "یہ اس prediction کے ساتھ محفوظ ہے، مگر models اسے ابھی استعمال نہیں کرتے، کیونکہ app کے پاس اس کا پرانا data ابھی کم ہے۔",
};

type Props = { id: number; goal: Goal; onGoal: (goal: Goal) => void; onBack: () => void; version: number | undefined; timezone: string };

/** One prediction, with everything that the models saw. */
export function Opened({ id, goal: chosen, onGoal, onBack, version, timezone }: Props) {
  const { data, error, key } = useLoaded(`${id}/${version}`, () => api.prediction(id));
  const back = <Button variant="outline" onClick={onBack}>Back</Button>;
  if (error || !data || !key.startsWith(`${id}/`)) {
    return <div className="space-y-2">{back}<div className="surface p-4">{error ? <p role="alert" className="text-destructive">{error}</p> : <Shapes label="Loading the prediction." />}</div></div>;
  }
  const { row } = data;
  const goal: Goal = { ...chosen, kind: row.kind, against: chosen.against && row.kind === "share" };
  return (
    <div className="space-y-2">
      <header className="surface flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
        {back}
        <h1 className="text-2xl font-semibold">{row.symbol} <span className="text-base font-normal text-muted-foreground">{row.name}</span></h1>
        <Mark live={row.live} />
        <p className="text-muted-foreground">
          From the close of {dayText(row.day)}, {priceText(row.close)}. {row.live ? `Made ${formatShort(row.made_at, timezone)}` : `A test, by models that learned until ${dayText(data.version.learned_until)}`}.
          {row.results.some((r) => r.late) && <span className="text-urgent"> Made after the next session had begun, so it is not counted.</span>}
        </p>
      </header>
      <GoalBar goal={goal} onGoal={(next) => onGoal({ ...chosen, ahead: next.ahead, method: next.method, ...(row.kind === "share" && { against: next.against }) })} kinds={false} />
      {row.borrowed && <AmericanData />}
      <div className="grid gap-2 xl:grid-cols-2">
        <div className="min-w-0 space-y-2">
          <Part title="What the models said"><Answers opened={data} goal={goal} /></Part>
          <Part title="Where the price may go"><Path opened={data} goal={goal} /></Part>
          <Part title="How similar earlier ones ended"><Alike id={id} goal={goal} /></Part>
          <Part title="Your note"><Note id={id} saved={data.note} /></Part>
        </div>
        <div className="min-w-0 space-y-2">
          <Part title={`Why, for ${methodName(goal.method)}`}><Reasons opened={data} goal={goal} /></Part>
          <Part title="Everything the models saw"><Seen opened={data} /></Part>
        </div>
      </div>
    </div>
  );
}

const Part = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section aria-label={title} className="surface p-4">
    <h2 className="mb-2 font-semibold">{title}</h2>
    {children}
  </section>
);

/** All days and models of the question. */
function Answers({ opened: { row, usual }, goal }: { opened: OpenedPrediction; goal: Goal }) {
  const cell = (chance: number, ahead: number) => {
    const move = moveOf(row, { ahead, against: goal.against });
    return <><span className={toneOf(chance)}>{chanceText(chance)}</span> <span className="inline-block w-3">{move !== null && <Verdict right={wasRight(chance, move)} />}</span></>;
  };
  return (
    <div className="overflow-x-auto">
      <table>
        <thead>
          <tr className="text-right">
            <th className={cn(HEAD, "pl-0 text-left")}>{goal.against ? "Chance to beat the Nasdaq 100" : "Chance to rise"}</th>
            {[1, 2, 3].map((n) => <th key={n} className={cn(HEAD, n === goal.ahead && "text-foreground")}>{n === 1 ? "1 day" : `${n} days`}</th>)}
          </tr>
        </thead>
        <tbody className="text-right">
          {METHODS.map((m) => (
            <tr key={m.id} className={cn("border-t border-border/60", m.id === goal.method && "font-semibold")}>
              <th scope="row" className={cn(CELL, "pl-0 text-left font-[inherit]")}>{m.name}</th>
              {[1, 2, 3].map((ahead) => <td key={ahead} className={CELL}>{cell(saidOf(row, { ...goal, ahead, method: m.id })?.chance ?? 0.5, ahead)}</td>)}
            </tr>
          ))}
          <tr className="border-t border-border/60 text-muted-foreground">
            <th scope="row" className={cn(CELL, "pl-0 text-left font-normal")}>{USUAL}</th>
            {[1, 2, 3].map((ahead) => <td key={ahead} className={CELL}>{cell(usual[(goal.against ? 3 : 0) + ahead - 1] ?? 0.5, ahead)}</td>)}
          </tr>
          <tr className="border-t border-border/60">
            <th scope="row" className={cn(CELL, "pl-0 text-left font-normal")}>What came{goal.against && ", against the index"}</th>
            {[1, 2, 3].map((ahead) => {
              const move = moveOf(row, { ahead, against: goal.against });
              return <td key={ahead} className={cn(CELL, "pr-7")}>{move === null ? <span className="text-muted-foreground">not yet</span> : changeText(move)}</td>;
            })}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function Path({ opened, goal }: { opened: OpenedPrediction; goal: Goal }) {
  const { row } = opened;
  const ranges = useMemo(() => row.said.filter((s) => !s.against && s.method === goal.method), [row, goal.method]);
  const range = ranges.find((r) => r.ahead === goal.ahead);
  const after = opened.bars.some((b) => b.day > row.day);
  return (
    <>
      <PathChart {...{ opened, ranges }} />
      {range && (
        <p className="mt-2">
          After {goal.ahead === 1 ? "1 day" : `${goal.ahead} days`}, 8 of 10 results should be between {priceText(row.close * Math.exp(range.low))} and {priceText(row.close * Math.exp(range.high))} ({changeText(range.low)} to {changeText(range.high)}).
          <span className="text-muted-foreground"> The dashed lines are this range. {after && `The candles after ${dayText(row.day)} came later: the models did not see them.`}</span>
        </p>
      )}
    </>
  );
}

const odds = (chance: number) => Math.log(chance / (1 - chance)) * 25; // in points, near 50 %

function Reasons({ opened: { row, usual, why }, goal }: { opened: OpenedPrediction; goal: Goal }) {
  const found = why.find((w) => w.ahead === goal.ahead && w.against === goal.against && w.method === goal.method);
  const said = saidOf(row, goal);
  if (!found || !said) return null;
  const start = usual[(goal.against ? 3 : 0) + goal.ahead - 1] ?? 0.5;
  const rest = odds(said.chance) - odds(start) - found.reasons.reduce((sum, r) => sum + r.points, 0);
  const most = Math.max(...found.reasons.map((r) => Math.abs(r.points)), Math.abs(rest), 0.5);
  return (
    <div className="space-y-3">
      <p>
        It starts from {chanceText(start)}, how often {goal.against ? "shares were better than the index" : "prices rose"} before, and comes to <span className={cn("font-semibold", toneOf(said.chance))}>{chanceText(said.chance)}</span>. The five strongest reasons, in points:
      </p>
      <table className="w-full">
        <tbody>
          {found.reasons.map((r, n) => (
            <tr key={n} className="border-t border-border/60">
              <th scope="row" className="py-1.5 pr-3 text-left font-normal"><Text words={r.label} />{r.value && <span className="block text-muted-foreground"><Text words={r.value} /></span>}</th>
              <td className="w-40 py-1.5"><Push points={r.points} most={most} /></td>
              <td className="w-14 py-1.5 text-right">{pointsText(r.points)}</td>
            </tr>
          ))}
          <tr className="border-t border-border/60 text-muted-foreground">
            <th scope="row" className="py-1.5 pr-3 text-left font-normal">Everything else together</th>
            <td className="w-40 py-1.5"><Push points={rest} most={most} /></td>
            <td className="w-14 py-1.5 text-right">{pointsText(rest)}</td>
          </tr>
        </tbody>
      </table>
      <Say words={WHY} />
    </div>
  );
}

/** To the right for a higher chance, to the left for a lower one. */
function Push({ points, most }: { points: number; most: number }) {
  const size = (Math.abs(points) / most) * 50;
  return (
    <span aria-hidden className="relative block h-3">
      <span className={cn("absolute inset-y-0 rounded-sm", points > 0 ? "bg-positive" : "bg-destructive")} style={points > 0 ? { left: "50%", width: `${size}%` } : { right: "50%", width: `${size}%` }} />
      <span className="absolute inset-y-0 left-1/2 w-px bg-strong" />
    </span>
  );
}

function Alike({ id, goal }: { id: number; goal: Goal }) {
  const { data, error } = useLoaded(JSON.stringify([id, goal]), () => api.similarPredictions(id, goal));
  if (error) return <p role="alert" className="text-destructive">{error}</p>;
  if (!data) return <Shapes count={2} label="Loading similar predictions." />;
  if (!data.at(-1)?.rows) return <p className="text-muted-foreground">There is no earlier prediction with nearly this chance.</p>;
  return (
    <div className="space-y-2">
      <table>
        <thead>
          <tr className="text-right">
            <th className={cn(HEAD, "pl-0 text-left")}>Chance within 3 points of this one</th>
            <th className={HEAD}>Predictions</th><th className={HEAD}>Days</th><th className={HEAD}>Direction right</th><th className={HEAD}>Average move</th>
          </tr>
        </thead>
        <tbody className="text-right">
          {data.map((s) => (
            <tr key={s.of} className={cn("border-t border-border/60", s.days < 30 && "text-muted-foreground")}>
              <th scope="row" className={cn(CELL, "pl-0 text-left font-normal")}>{s.of === "instrument" ? "The same instrument" : goal.kind === "share" ? "All shares" : "All indices"}</th>
              <td className={CELL}>{s.rows.toLocaleString("en-US")}</td>
              <td className={CELL}>{s.days.toLocaleString("en-US")}</td>
              <td className={CELL}>{s.right === null ? "–" : chanceText(s.right)}</td>
              <td className={CELL}>{s.move === null ? "–" : changeText(s.move)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-muted-foreground">
        {data.at(-1)!.live ? `${data.at(-1)!.live.toLocaleString("en-US")} of them were live, the others tests of the last 2 years.` : "All of them are tests of the last 2 years."} Grey: fewer than 30 days, too few to learn from.
      </p>
    </div>
  );
}

function Seen({ opened: { facts, groups, more, row } }: { opened: OpenedPrediction }) {
  const known: [string, string][] = [];
  if (more.news !== undefined) known.push(["Rated news of the last 7 days", `${more.news}${more.mood !== undefined ? `, on average ${more.mood > 0 ? "+" : ""}${more.mood.toFixed(2)}` : ""}`]);
  if (more.earnings) known.push(["Next earnings", dayText(more.earnings)]);
  return (
    <div className="space-y-4">
      {Object.entries(groups).map(([id, name]) => (
        <div key={id}>
          <h3 className="mb-1 text-muted-foreground"><Text words={name} /></h3>
          <Lines lines={facts.filter((f) => f.group === id).map((f) => [f.name, <Text words={f.label} />, f.value ? <Text words={f.value} /> : <span className="text-muted-foreground">not known</span>])} />
        </div>
      ))}
      {row.live && known.length > 0 && (
        <div>
          <h3 className="mb-1 text-muted-foreground">Not used yet</h3>
          <Lines lines={known.map(([name, value]) => [name, name, value])} />
          <Say words={UNUSED} className="mt-2" />
        </div>
      )}
    </div>
  );
}

const Lines = ({ lines }: { lines: [string, React.ReactNode, React.ReactNode][] }) => (
  <dl>
    {lines.map(([key, name, value]) => (
      <div key={key} className="flex justify-between gap-4 border-t border-border/60 py-1"><dt className="min-w-0">{name}</dt><dd className="shrink-0 text-right">{value}</dd></div>
    ))}
  </dl>
);

function Note({ id, saved }: { id: number; saved: string }) {
  const [text, setText] = useState(saved);
  const [kept, setKept] = useState(saved);
  const [state, setState] = useState<"" | "saving" | "saved" | "failed">("");
  useEffect(() => {
    setText(saved);
    setKept(saved);
    setState("");
  }, [id]);
  async function save() {
    setState("saving");
    try {
      await api.savePredictionNote(id, text);
      setKept(text);
      setState("saved");
    } catch {
      setState("failed");
    }
  }
  return (
    <div className="space-y-2">
      <textarea
        aria-label="Your note" value={text} maxLength={5000} rows={4} onChange={(e) => { setText(e.target.value); setState(""); }}
        placeholder="What do you think about it?" className="w-full border border-input bg-background px-2.5 py-1.5 placeholder:text-muted-foreground hover:border-strong"
      />
      <div className="flex items-center gap-3">
        <Button disabled={text === kept || state === "saving"} onClick={() => void save()}>Save the note</Button>
        <span role="status" className={state === "failed" ? "text-destructive" : "text-muted-foreground"}>
          {state === "saved" ? "Saved. The prediction itself never changes." : state === "failed" ? "It was not saved. Please try again." : ""}
        </span>
      </div>
    </div>
  );
}

