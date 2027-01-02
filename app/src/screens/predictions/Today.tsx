import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { useMemo } from "react";
import { Hint } from "@/components/Hint";
import { Shapes } from "@/components/Shapes";
import { dayText, type Words } from "@/lib/macro";
import {
  changeText, chanceText, type Goal, honestChance, isGood, lateText, METHODS, moveOf, type NewestPredictions, type Prediction, priceText, saidOf, toneOf, wasRight,
} from "@/lib/predictions";
import { formatShort } from "@/lib/time";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say } from "@/screens/macro/parts";
import { AmericanData, GoalBar, Later, Mark, RangeBar, Verdict } from "./parts";

const ABOUT: Words = {
  english:
    "This is a trial, and not advice. In tests on all years since 2013, no model found the direction more often than the simple rule \"always the usual direction\". " +
    "What worked was the range: about 8 of 10 results were inside it. So look at the range first, and treat the order and the direction as an experiment that we watch.",
  urdu:
    "یہ صرف ایک آزمائش ہے، مشورہ نہیں۔ 2013 سے اب تک کے tests میں کوئی model اس سادہ اصول سے بہتر نہیں نکلا کہ \"ہمیشہ عام direction\"۔ " +
    "جو چیز کام آئی وہ range ہے: 10 میں سے تقریباً 8 نتیجے اس کے اندر رہے۔ اس لیے پہلے range دیکھیں، اور ترتیب اور direction کو ایک تجربہ سمجھیں جسے ہم دیکھ رہے ہیں۔",
};

const ABOUT_GOODS: Words = {
  english:
    "This is a trial, and not advice. In tests on all years since 2013, the range was a little better than a simple one, and nearly 8 of 10 results were inside it. For silver and gas it was often too narrow. " +
    "The direction is not proven: a small lead for oil on older prices was gone on those of IC Markets. So look at the range first.",
  urdu:
    "یہ صرف ایک آزمائش ہے، مشورہ نہیں۔ 2013 سے اب تک کے tests میں range ایک سادہ range سے تھوڑی بہتر رہی، اور 10 میں سے تقریباً 8 نتیجے اس کے اندر رہے۔ silver اور gas کے لیے یہ اکثر تنگ نکلی۔ " +
    "direction ثابت نہیں: پرانی prices پر oil کی چھوٹی سی برتری IC Markets کی prices پر نہیں رہی۔ اس لیے پہلے range دیکھیں۔",
};

type Props = { data: NewestPredictions; goal: Goal; onGoal: (goal: Goal) => void; onOpen: (id: number) => void; timezone: string };

export function Today({ data, goal, onGoal, onOpen, timezone }: Props) {
  const rows = useMemo(() => {
    const chance = (row: Prediction) => saidOf(row, goal)?.chance ?? 0;
    return data.rows.filter((r) => r.kind === goal.kind).sort((a, b) => chance(b) - chance(a));
  }, [data.rows, goal]);
  const version = data.versions.find((v) => v.kind === goal.kind);
  const missed = data.missed.filter((m) => m.kind === goal.kind);
  return (
    <div className="space-y-2">
      <section className="surface space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Mark live />
          <State data={data} timezone={timezone} />
        </div>
        <Say words={isGood(goal.kind) ? ABOUT_GOODS : ABOUT} />
      </section>
      <GoalBar {...{ goal, onGoal }} />
      {rows.some((r) => r.borrowed) && <AmericanData />}
      {!version ? (
        <section className="surface p-4">
          {data.state.doing ? <Shapes label="The models are learning." /> : <p>There are no predictions yet. They start by themselves when the prices are loaded.</p>}
        </section>
      ) : !rows.length ? (
        <p className="surface p-4">There is no prediction for the next session yet.</p>
      ) : (
        <List {...{ rows, goal, onOpen }} honest={data.honest} />
      )}
      {(missed.length > 0 || (goal.kind === "share" && data.too_new.length > 0)) && (
        <section className="surface space-y-1 p-4 text-muted-foreground">
          {missed.map((m) => (
            <p key={`${m.day}${m.reason}`}><span className="text-foreground">Missed, close of {dayText(m.day)}:</span> {m.symbols.length > 12 ? `${m.symbols.length} instruments` : m.symbols.join(", ")}. {m.reason}</p>
          ))}
          {missed.length > 0 && <p>These predictions are made later, as soon as the prices are there, by the models of that time and only from what was known at that close.</p>}
          {goal.kind === "share" && data.too_new.length > 0 && <p><span className="text-foreground">Too new to predict:</span> {data.too_new.join(", ")}. The models need 61 days of prices.</p>}
        </section>
      )}
      {version && (
        <p className="px-1 text-muted-foreground">
          Models No. {version.number} learned from {version.rows.toLocaleString("en-US")} days until {dayText(version.learned_until)}. {isGood(goal.kind) ? `They learned from older prices of MetaQuotes and Yahoo${version.number > 1 ? ", and from those of IC Markets since 2023" : ""}, and predict from those of IC Markets at 17:00 in New York.` : "Prices come from Yahoo, as closed on the home exchange."}
        </p>
      )}
    </div>
  );
}

function State({ data: { state, rows }, timezone }: { data: NewestPredictions; timezone: string }) {
  if (state.problem) return <p role="alert" className="text-destructive">{state.problem}</p>;
  if (state.paused) return <p>Paused in Settings, under Tasks. Days in the pause are predicted afterwards.</p>;
  if (state.doing) return <p>{state.doing}</p>;
  const last = rows.reduce((newest, r) => (r.made_at > newest ? r.made_at : newest), "");
  return (
    <p className="text-muted-foreground">
      {last && `Last made ${formatShort(last, timezone)}. `}{state.next && `Next ${formatShort(state.next, timezone)}, or as soon as the computer is on.`}
      {state.testing && ` ${state.testing}.`}
    </p>
  );
}

function List({ rows, goal, honest, onOpen }: { rows: Prediction[]; goal: Goal; honest: NewestPredictions["honest"]; onOpen: (id: number) => void }) {
  const range = { ...goal, against: false }; // where the price may go, whatever the question is
  const most = Math.max(...rows.flatMap((r) => [Math.abs(saidOf(r, range)?.low ?? 0), saidOf(r, range)?.high ?? 0]), 0.001);
  const known = rows.some((r) => moveOf(r, goal) !== null);
  const days = [...new Set(rows.map((r) => r.day))];
  return (
    <section className="surface overflow-x-auto py-2">
      {days.length === 1 && days[0] && (
        <p className="px-4 py-1 text-muted-foreground">From the close of {dayText(days[0])}, for {goal.ahead === 1 ? "the next trading day" : `the next ${goal.ahead} trading days together`}</p>
      )}
      <table className="w-full">
        <thead>
          <tr className="text-left">
            <th className={cn(HEAD, "w-10 text-right")}>#</th>
            <th className={HEAD}>Instrument</th>
            {days.length > 1 && <th className={HEAD}>Close of</th>}
            <th className={cn(HEAD, "text-right")}>Last close</th>
            <th className={HEAD} colSpan={2}>
              <Hint focusable tip={() => "8 of 10 results should end between these two prices."}>Likely range</Hint>
            </th>
            <th className={cn(HEAD, "text-right")}>
              <Hint focusable tip={() => (goal.against ? "The chance to do better than the Nasdaq 100. Below 50%: rather worse." : "The chance to rise. Below 50%: rather a fall.")}>{goal.against ? "Better" : "Rises"}</Hint>
            </th>
            <th className={cn(HEAD, "text-right")}>
              <Hint focusable tip={() => "In the tests since 2013: how often this direction came true when the model gave such a chance. 50% is a coin."}>True in tests</Hint>
            </th>
            <th className={cn(HEAD, "text-center")}>
              <Hint focusable tip={() => `One arrow for each model: ${METHODS.map((m) => m.name).join(", ")}.`}>Models</Hint>
            </th>
            {known && <th className={cn(HEAD, "text-right")}>What came</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, n) => {
            const [said, wide, move] = [saidOf(row, goal), saidOf(row, range), moveOf(row, goal)];
            if (!said || !wide) return null;
            const came = honestChance(honest, goal, said.chance);
            return (
              <tr key={row.id} onClick={() => onOpen(row.id)} className="cursor-pointer border-t border-border/60 hover:bg-muted/50">
                <td className={cn(CELL, "text-right text-muted-foreground")}>{n + 1}</td>
                <td className={cn(CELL, "max-w-56 truncate")}>
                  <PageLink to={screenPath("predictions", `${row.id}`)} className="font-semibold hover:text-primary" onOpen={() => onOpen(row.id)}>{row.symbol}</PageLink>{" "}
                  <span className="text-muted-foreground">{row.name}</span>
                  {row.later && <span className="ml-2"><Later /></span>}
                  {lateText(row) && (
                    <Hint tip={() => `Made ${lateText(row)} after the close, when trading had begun again. The models saw only what was known at the close.`}>
                      <span className="ml-2 rounded-full border border-input px-2 text-[0.8rem] whitespace-nowrap text-muted-foreground">+{lateText(row)}</span>
                    </Hint>
                  )}
                </td>
                {days.length > 1 && <td className={CELL}>{dayText(row.day)}</td>}
                <td className={cn(CELL, "text-right")}>{priceText(row.close, row.kind)}</td>
                <td className={cn(CELL, "pr-0")}><RangeBar low={wide.low} high={wide.high} most={most} result={goal.against ? null : move} /></td>
                <td className={CELL}>
                  {priceText(row.close * Math.exp(wide.low), row.kind)} to {priceText(row.close * Math.exp(wide.high), row.kind)}{" "}
                  <span className="hidden text-muted-foreground 2xl:inline">{changeText(wide.low, 1)} to {changeText(wide.high, 1)}</span>
                </td>
                <td className={cn(CELL, "text-right font-semibold", toneOf(said.chance))}>{chanceText(said.chance)}</td>
                <td className={cn(CELL, "text-right text-muted-foreground")}>{came === null ? "–" : chanceText(came, 0)}</td>
                <td className={cn(CELL, "text-center")}><Arrows row={row} goal={goal} /></td>
                {known && <td className={cn(CELL, "text-right")}>{move === null ? "" : <>{changeText(move)} <Verdict right={wasRight(said.chance, move)} /></>}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function Arrows({ row, goal }: { row: Prediction; goal: Goal }) {
  const chances = METHODS.map((m) => ({ name: m.name, chance: saidOf(row, { ...goal, method: m.id })?.chance ?? 0.5 }));
  return (
    <Hint width={240} tip={() => chances.map((c) => <p key={c.name} className="flex justify-between"><span>{c.name}</span><span className={toneOf(c.chance)}>{chanceText(c.chance)}</span></p>)}>
      {chances.map((c) => <span key={c.name} className={cn("px-0.5", toneOf(c.chance))}><span className="sr-only">{c.name}: {chanceText(c.chance)} </span><span aria-hidden>{c.chance > 0.5 ? "▲" : "▼"}</span></span>)}
    </Hint>
  );
}
