import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { useEffect, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { dayText } from "@/lib/macro";
import {
  type Came, changeText, chanceText, type Goal, type Kind, KINDS, METHODS, methodName, moveOf, type PredictionHistory, saidOf, toneOf, wasRight,
} from "@/lib/predictions";
import { cn } from "@/lib/utils";
import { CELL, HEAD } from "@/screens/macro/parts";
import { GoalBar, Later, Mark, Verdict } from "./parts";

type Props = { goal: Goal; onGoal: (goal: Goal) => void; onOpen: (id: number) => void; symbols: string[]; version: number | undefined; tests: boolean; onTests: (tests: boolean) => void };

/** Every prediction: one row for each instrument and day, with the three models side by side. */
export function History({ goal, onGoal, onOpen, symbols, version, tests, onTests }: Props) {
  const [kind, setKind] = useState<Kind | "">("");
  const [symbol, setSymbol] = useState("");
  const [came, setCame] = useState<Came>("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [skip, setSkip] = useState(0);
  const [found, setFound] = useState<PredictionHistory | null>(null);
  const [error, setError] = useState("");
  // Only shares are compared with the Nasdaq 100.
  const against = goal.against && (kind === "" || kind === "share");
  const key = JSON.stringify([goal.ahead, against, goal.method, kind, symbol, came, since, until, tests, version]);
  useEffect(() => setSkip(0), [key]);
  useEffect(() => {
    let stale = false;
    const timer = window.setTimeout(() => {
      api.predictionHistory({ ahead: goal.ahead, against, method: goal.method, kind, symbol: symbol.trim(), came, since, until, tests, skip }).then(
        (next) => {
          if (stale) return;
          setFound((old) => (skip && old ? { ...next, missed: old.missed, rows: [...old.rows, ...next.rows] } : next));
          setError("");
        },
        (e: Error) => !stale && setError(e.message),
      );
    }, 200); // somebody may still be typing
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [key, skip]);
  const asked = { ...goal, against };
  return (
    <div className="space-y-2">
      <GoalBar goal={{ ...goal, kind: kind || "share" }} onGoal={(next) => onGoal({ ...goal, ahead: next.ahead, against: next.against, method: next.method })} kinds={false} />
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="What was predicted" value={kind} onChange={(e) => setKind(e.target.value as Kind | "")} className="w-44 bg-card">
          <option value="">{against ? "All shares" : "Everything"}</option>
          {KINDS.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
        </Select>
        <Input aria-label="Instrument" placeholder="Instrument" list="predicted-symbols" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-32 bg-card" />
        <datalist id="predicted-symbols">{symbols.map((s) => <option key={s} value={s} />)}</datalist>
        <Select aria-label={`How ${methodName(goal.method)} did`} value={came} onChange={(e) => setCame(e.target.value as Came)} className="w-44 bg-card">
          <option value="">Right and wrong</option>
          <option value="right">Only right</option>
          <option value="wrong">Only wrong</option>
          <option value="open">Without a result</option>
        </Select>
        <label className="flex items-center gap-2 text-muted-foreground">From<Input type="date" value={since} onChange={(e) => setSince(e.target.value)} className="w-38 bg-card" /></label>
        <label className="flex items-center gap-2 text-muted-foreground">to<Input type="date" value={until} onChange={(e) => setUntil(e.target.value)} className="w-38 bg-card" /></label>
        <button type="button" aria-pressed={tests} onClick={() => onTests(!tests)} className={cn("chip", tests && "chip-on")}>Also tests from the past</button>
      </div>
      {error && <p role="alert" className="surface px-3 py-1.5 text-destructive">{error}</p>}
      {!found ? !error && <div className="surface p-4"><Shapes label="Loading the history." /></div> : (
        <>
          {found.missed.length > 0 && (
            <details className="surface px-4 py-2">
              <summary className="cursor-pointer">{found.missed.reduce((n, m) => n + m.symbols.length, 0).toLocaleString("en-US")} predictions were missed, and not made later yet</summary>
              <ul className="mt-2 max-h-60 space-y-1 overflow-y-auto text-muted-foreground">
                {found.missed.map((m) => <li key={`${m.kind}${m.day}${m.reason}`}><span className="text-foreground">{dayText(m.day)}</span>: {m.symbols.length > 12 ? `${m.symbols.length} instruments` : m.symbols.join(", ")}. {m.reason}</li>)}
              </ul>
            </details>
          )}
          <section className="surface overflow-x-auto py-2">
            {!found.rows.length ? <p className="px-4 py-2">{tests ? "Nothing fits these filters." : "No live prediction fits these filters. Turn on the tests from the past to see older ones."}</p> : (
              <table className="w-full">
                <thead>
                  <tr className="text-left">
                    <th className={HEAD}>Close of</th>
                    <th className={HEAD}>Instrument</th>
                    {METHODS.map((m) => <th key={m.id} className={cn(HEAD, "text-right", m.id === goal.method && "text-foreground")}>{m.name}</th>)}
                    <th className={cn(HEAD, "text-right")}>What came</th>
                    <th className={HEAD}>In the range</th>
                    <th className={HEAD} />
                  </tr>
                </thead>
                <tbody>
                  {found.rows.map((row) => {
                    // All others in a list with shares have only up or down.
                    const own = row.kind === "share" ? asked : { ...asked, against: false };
                    const move = moveOf(row, own);
                    const said = saidOf(row, own);
                    const late = row.results.some((r) => r.ahead === goal.ahead && r.late);
                    return (
                      <tr key={row.id} onClick={() => onOpen(row.id)} className="cursor-pointer border-t border-border/60 hover:bg-muted/50">
                        <td className={CELL}>{dayText(row.day)}</td>
                        <td className={CELL}>
                          <PageLink to={screenPath("predictions", `${row.id}`)} className="font-semibold hover:text-primary" onOpen={() => onOpen(row.id)}>{row.symbol}</PageLink>
                        </td>
                        {METHODS.map((m) => {
                          const chance = saidOf(row, { ...own, method: m.id })?.chance;
                          return (
                            <td key={m.id} className={cn(CELL, "text-right")}>
                              {chance !== undefined && <span className={toneOf(chance)}>{chanceText(chance)}</span>}{" "}
                              <span className="inline-block w-3">{chance !== undefined && move !== null && <Verdict right={wasRight(chance, move)} />}</span>
                            </td>
                          );
                        })}
                        <td className={cn(CELL, "text-right")}>{move === null ? <span className="text-muted-foreground">not yet</span> : changeText(move)}</td>
                        <td className={CELL}>{move !== null && said && (move > said.low && move < said.high ? "yes" : "no")}</td>
                        <td className={cn(CELL, "text-right")}>
                          {row.noted && <span className="mr-2 text-muted-foreground">Note</span>}
                          {late && <span className="mr-2 text-urgent">Late, not counted</span>}
                          {row.later && <span className="mr-2"><Later /></span>}
                          <Mark live={row.live} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </section>
          <div className="flex items-center gap-3 px-1 text-muted-foreground">
            {found.rows.length.toLocaleString("en-US")} of {found.count.toLocaleString("en-US")}
            {found.rows.length < found.count && <Button variant="outline" onClick={() => setSkip(found.rows.length)}>Show more</Button>}
          </div>
        </>
      )}
    </div>
  );
}
