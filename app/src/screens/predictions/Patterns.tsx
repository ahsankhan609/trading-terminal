import { useState } from "react";
import { Shapes } from "@/components/Shapes";
import { api } from "@/lib/api";
import { useLoaded, type Words } from "@/lib/macro";
import { chanceText, type Goal, methodName, type PatternPart, pointsText } from "@/lib/predictions";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say, Segments } from "@/screens/macro/parts";
import { GoalBar } from "./parts";

const NAMES: Record<string, string> = {
  chance: "How sure the model was",
  agree: "Do the models agree?",
  side: "What it said",
  size: "How much the instrument usually moves",
  fear: "Fear in the market",
  event: "Next big US date: Fed, jobs or inflation",
  earnings: "Until its earnings",
  symbol: "Instrument",
};
const ABOUT: Words = {
  english:
    "In which situations was the model right more often? With so many groups, some look good or bad only by luck. Grey ones have fewer than 30 days: ignore them. " +
    "What counts is the difference to the usual direction, and whether a pattern of the tests also shows up in the live predictions.",
  urdu:
    "model کن حالات میں زیادہ بار صحیح تھا؟ اتنے سارے groups میں سے کچھ محض اتفاق سے اچھے یا برے نظر آتے ہیں۔ gray رنگ والوں میں 30 سے کم دن ہیں، انہیں نظر انداز کریں۔ " +
    "اہم بات عام direction سے فرق ہے، اور یہ کہ tests کا کوئی pattern کیا live predictions میں بھی نظر آتا ہے۔",
};

type Props = { goal: Goal; onGoal: (goal: Goal) => void; version: number | undefined; tests: boolean; onTests: (tests: boolean) => void };

export function Patterns({ goal, onGoal, version, tests, onTests }: Props) {
  const { data, error } = useLoaded(JSON.stringify([goal, tests, version]), () => api.predictionPatterns(goal, tests));
  return (
    <div className="space-y-2">
      <GoalBar {...{ goal, onGoal }}>
        <Segments
          label="From" className="bg-card" value={tests ? "tests" : "live"} onChange={(id) => onTests(id === "tests")}
          choices={[{ id: "live", name: "Live" }, { id: "tests", name: "Tests of the last 2 years" }]}
        />
      </GoalBar>
      <section className="surface p-4"><Say words={ABOUT} /></section>
      {error && <p role="alert" className="surface px-3 py-1.5 text-destructive">{error}</p>}
      {!data ? !error && <div className="surface p-4"><Shapes label="Loading the patterns." /></div>
        : !data.rows ? <p className="surface p-4">{tests ? "The past years are not tested yet." : "No live prediction has a result yet. Look at the tests until then."}</p> : (
          <>
            <p className="px-1 text-muted-foreground">{methodName(goal.method)}, {data.rows.toLocaleString("en-US")} predictions on {data.days.toLocaleString("en-US")} days</p>
            <div className="gap-2 lg:columns-2 2xl:columns-3">
              {data.patterns.map((p) => <Group key={p.id} id={p.id} parts={p.parts} />)}
            </div>
          </>
        )}
    </div>
  );
}

function Group({ id, parts }: { id: string; parts: PatternPart[] }) {
  const [worst, setWorst] = useState(false);
  const many = id === "symbol";
  const lead = (p: PatternPart) => p.right - p.usual_right;
  const listed = many ? [...parts].sort((a, b) => (worst ? 1 : -1) * (lead(a) - lead(b))) : parts;
  return (
    <section aria-label={NAMES[id]} className="surface mb-2 break-inside-avoid py-3">
      <h2 className="flex items-center justify-between px-3 pb-1 font-semibold">
        {NAMES[id]}
        {many && <button type="button" onClick={() => setWorst(!worst)} className="font-normal text-muted-foreground underline underline-offset-4 hover:text-primary">{worst ? "Best first" : "Worst first"}</button>}
      </h2>
      <div className={cn(many && "max-h-96 overflow-y-auto")}>
        <table className="w-full">
          <thead>
            <tr className="text-right">
              <th className={cn(HEAD, "text-left")} />
              {id === "chance" && <th className={HEAD}>It said</th>}
              <th className={HEAD}>Right</th>
              <th className={HEAD}>Lead</th>
              <th className={HEAD}>Days</th>
            </tr>
          </thead>
          <tbody className="text-right">
            {listed.map((p) => (
              <tr key={p.name} className={cn("border-t border-border/60", p.few && "text-muted-foreground")}>
                <th scope="row" className={cn(CELL, "text-left font-normal")}>{p.name}</th>
                {id === "chance" && <td className={CELL}>{chanceText(p.said)}</td>}
                <td className={CELL}>{chanceText(p.right)}</td>
                <td className={cn(CELL, !p.few && (lead(p) > 0 ? "text-positive" : lead(p) < 0 && "text-destructive"))}>{pointsText(lead(p) * 100)}</td>
                <td className={CELL}>{p.days.toLocaleString("en-US")}{p.few && <span className="sr-only">, too few</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
