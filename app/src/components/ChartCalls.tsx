import type { IChartApi } from "lightweight-charts";
import { Fragment, type RefObject, useContext, useEffect, useMemo, useRef, useState } from "react";
import { type CallMark, CallMarks } from "@/chart/calls";
import type { Feed } from "@/chart/feed";
import { useMarks } from "@/chart/useMarks";
import { panel, useClosing } from "@/components/panel";
import { Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { screenPath } from "@/lib/address";
import { dayText, useLoaded } from "@/lib/macro";
import {
  BUY, type Call, type Calls, chanceText, changeText, METHODS, methodName, type OpenedPrediction, SELL, type Side, sideOf, type TestScore, wasRight,
} from "@/lib/predictions";
import { cn } from "@/lib/utils";
import { LanguageContext, Segments, useLanguage } from "@/screens/macro/parts";
import { Mark, Text, Verdict } from "@/screens/predictions/parts";

const CHOICE = "chart-predictions";
const CARD = 420;
const BESIDE = 16; // between the triangle and its card
const PASSING_MS = 150; // another triangle on the way to the card does not change it

/** Which predictions the charts show. The same for all charts. */
export type CallChoice = { shown: boolean; method: number; ahead: number; tests: boolean };
const FIRST: CallChoice = { shown: true, method: 2, ahead: 1, tests: true };

export function useCallChoice() {
  const [choice, setChoice] = useState<CallChoice>(() => {
    try {
      const saved = { ...FIRST, ...JSON.parse(localStorage.getItem(CHOICE) ?? "{}") } as CallChoice;
      return METHODS.some((m) => m.id === saved.method) && [1, 2, 3].includes(saved.ahead) ? saved : FIRST;
    } catch {
      return FIRST;
    }
  });
  const change = (next: CallChoice) => {
    setChoice(next);
    localStorage.setItem(CHOICE, JSON.stringify(next));
  };
  return [choice, change] as const;
}

const TONE: Record<Side, string> = { buy: "text-positive", sell: "text-destructive", hold: "text-muted-foreground" };
const NAME: Record<Side, string> = { buy: "Buy", sell: "Sell", hold: "Hold" };
const daysText = (ahead: number) => (ahead === 1 ? "1 day" : `${ahead} days`);

function Triangle({ side, filled = true, className }: { side: Side; filled?: boolean; className?: string }) {
  const look = { fill: filled ? "currentColor" : "none", stroke: "currentColor", strokeWidth: 1.5, strokeLinejoin: "round" as const };
  return (
    <svg viewBox="0 0 14 14" aria-hidden className={cn("inline-block size-3.5 shrink-0", TONE[side], className)}>
      {side === "hold" ? <circle cx="7" cy="7" r="2.5" {...look} /> : <path d={side === "buy" ? "M7 2l5.5 9.5h-11z" : "M7 12l5.5-9.5h-11z"} {...look} />}
    </svg>
  );
}

const DAYS = [1, 2, 3].map((id) => ({ id, name: daysText(id) }));

/** The button above the charts, with what the triangles show. */
export function CallsMenu({ choice, onChoice }: { choice: CallChoice; onChoice: (choice: CallChoice) => void }) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  const change = (part: Partial<CallChoice>) => onChoice({ ...choice, ...part });
  return (
    <div ref={box} className="relative shrink-0">
      <button type="button" aria-expanded={open} title="Buy and sell triangles of the models, as a trial" onClick={() => setOpen(!open)} className={cn("bar-button", open && "bg-muted")}>
        <Triangle side="buy" className={cn(!choice.shown && "text-muted-foreground")} />
        <span className={cn(!choice.shown && "text-muted-foreground")}>Predictions</span>
      </button>
      {open && (
        <div className={cn(panel, "right-0 w-[27rem] space-y-4 p-3 whitespace-normal")}>
          <Check checked={choice.shown} onChange={(shown) => change({ shown })}>Show them on the charts</Check>
          <fieldset disabled={!choice.shown} className="space-y-3 disabled:opacity-50">
            <label className="flex items-center justify-between gap-3">
              Model
              <Select value={choice.method} onChange={(e) => change({ method: Number(e.target.value) })} className="h-9 w-52">
                {METHODS.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </Select>
            </label>
            <div className="flex items-center justify-between gap-3">
              Trading days ahead
              <Segments label="Trading days ahead" choices={DAYS} value={choice.ahead} onChange={(ahead) => change({ ahead })} />
            </div>
            <Check checked={choice.tests} onChange={(tests) => change({ tests })}>Also the tests of 2025 and 2026</Check>
          </fieldset>
          <ul className="space-y-1 text-muted-foreground">
            <li><Triangle side="buy" /> Buy: a chance to rise of {chanceText(BUY, 0)} or more</li>
            <li><Triangle side="sell" /> Sell: {chanceText(SELL, 0)} or less</li>
            <li><Triangle side="hold" /> Hold: between them</li>
            <li><Triangle side="buy" /> live <Triangle side="buy" filled={false} className="ml-3" /> a test</li>
          </ul>
          <p className="text-muted-foreground">
            A trial, and not advice. There are predictions for the shares of the Nasdaq 100, 21 stock indices, gold, silver, oil and gas, on charts up to 1 day.
          </p>
        </div>
      )}
    </div>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: (checked: boolean) => void; children: string }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 hover:text-primary">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="size-4 accent-primary" />
      {children}
    </label>
  );
}

/** The predictions of a chart, those of the chosen model first. Nothing while they are switched off. */
export function useCalls(symbol: string, choice: CallChoice, on: boolean, version?: number) {
  const asked = `${symbol}/${choice.ahead}`;
  const { data } = useLoaded(`${on}/${asked}/${version}`, async () => (on ? { asked, found: await api.chartPredictions(symbol, choice.ahead) } : null));
  // After an error, those of the last instrument are still there.
  const found = on && data?.asked === asked && data.found.kind ? data.found : null;
  return useMemo(() => found && { ...found, calls: choice.tests ? found.calls : found.calls.filter((c) => c.live) }, [found, choice.tests]);
}

const chanceOf = (call: Call, method: number) => call.chances[method - 1] ?? 0.5;

/** Whose triangles these are, and how many of them were right. */
export function CallsLegend({ found, choice }: { found: Calls; choice: CallChoice }) {
  const { right, count } = useMemo(() => {
    const known = found.calls.filter((c) => c.move !== null && !c.late && sideOf(chanceOf(c, choice.method)) !== "hold");
    return { count: known.length, right: known.filter((c) => wasRight(chanceOf(c, choice.method), c.move!)).length };
  }, [found, choice.method]);
  return (
    <p className="w-fit rounded-sm bg-card/80 pr-1">
      {methodName(choice.method)}, {daysText(choice.ahead)}{" "}
      <span className="text-muted-foreground">
        trial{count > 0 && ` · ${right} of ${count} triangles were right (${chanceText(right / count, 0)})`}
      </span>
    </p>
  );
}

type Props = {
  chart: IChartApi;
  feed: Feed;
  box: RefObject<HTMLDivElement | null>;
  found: Calls;
  choice: CallChoice;
  /** Something is being drawn, so no card opens in the way. */
  busy: boolean;
};

/** Triangles at the candles, and what every model said when the mouse is on one. */
export function ChartCalls({ chart, feed, box, found, choice, busy }: Props) {
  const { open, enter, leave } = useMarks<number>(chart);
  const [drawn, setDrawn] = useState<CallMarks | null>(null);
  const marks = useMemo<CallMark[]>(
    () => found.calls.map((c) => ({ id: c.id, time: Date.parse(c.at) / 1000, live: c.live, side: sideOf(chanceOf(c, choice.method)) })),
    [found, choice.method],
  );

  useEffect(() => {
    const candles = chart.panes()[0]?.getSeries()[0];
    if (!candles) return;
    const theme = getComputedStyle(document.documentElement);
    const colour = (name: string) => theme.getPropertyValue(name).trim();
    const made = new CallMarks(feed, {
      buy: colour("--positive"), sell: colour("--destructive"), hold: colour("--muted-foreground"), background: colour("--card"), ring: colour("--foreground"),
    });
    candles.attachPrimitive(made);
    setDrawn(made);
    return () => {
      candles.detachPrimitive(made);
      setDrawn(null);
    };
  }, [chart, feed]);

  useEffect(() => drawn?.set(marks, open), [drawn, marks, open]);

  const hover = useRef({ open, enter, leave });
  hover.current = { open, enter, leave };
  useEffect(() => {
    const element = box.current;
    if (!element || !drawn) return;
    let on: number | null = null; // the triangle under the mouse
    let waiting = 0;
    const point = (id: number | null) => {
      if (id === on) return;
      on = id;
      clearTimeout(waiting);
      const { open, enter, leave } = hover.current;
      if (id === null) leave();
      else if (open === null) enter(id);
      else waiting = window.setTimeout(() => enter(id), PASSING_MS);
    };
    const moved = (event: PointerEvent) => {
      const at = element.getBoundingClientRect();
      point(event.buttons || busy ? null : (drawn.near(event.clientX - at.left, event.clientY - at.top)?.id ?? null));
    };
    const left = (event: PointerEvent) => {
      if (!(event.relatedTarget as Element | null)?.closest?.("[data-call]")) return point(null);
      // To the card, which has already said that the mouse is there.
      clearTimeout(waiting);
      on = null;
    };
    element.addEventListener("pointermove", moved);
    element.addEventListener("pointerleave", left);
    return () => {
      clearTimeout(waiting);
      element.removeEventListener("pointermove", moved);
      element.removeEventListener("pointerleave", left);
    };
  }, [drawn, box, busy]);

  const call = found.calls.find((c) => c.id === open);
  const spot = drawn?.spotOf(open);
  if (!call || !spot || !box.current) return null;
  const { clientWidth, clientHeight } = box.current;
  const width = Math.min(CARD, clientWidth - 16);
  const right = spot.x + BESIDE + width <= clientWidth - 8;
  const left = right ? spot.x + BESIDE : Math.max(8, spot.x - BESIDE - width);
  const low = spot.y > clientHeight / 2;
  const edge = Math.max(8, (low ? clientHeight - spot.y : spot.y) - 60);
  return (
    <CallCard
      key={call.id}
      {...{ call, choice }}
      scores={found.scores}
      style={{ left, width, [low ? "bottom" : "top"]: edge, maxHeight: clientHeight - edge - 8 }}
      onEnter={() => enter(call.id)}
      onLeave={leave}
    />
  );
}

const SAYS: Record<Side, string> = { buy: "Up", sell: "Down", hold: "Hold" };

type CardProps = {
  call: Call;
  choice: CallChoice;
  scores: TestScore[];
  style: React.CSSProperties;
  onEnter: () => void;
  onLeave: () => void;
};

function CallCard({ call, choice, scores, style, onEnter, onLeave }: CardProps) {
  const [language] = useLanguage();
  const { data } = useLoaded(`${call.id}`, () => api.prediction(call.id));
  const side = sideOf(chanceOf(call, choice.method));
  const [score] = scores;
  return (
    <LanguageContext value={language}>
      <div
        data-call
        role="group"
        aria-label={`Predictions of ${dayText(call.day)}`}
        onPointerEnter={onEnter}
        onPointerLeave={onLeave}
        style={style}
        className="pop absolute z-20 overflow-y-auto rounded-lg border border-input bg-popover p-3 shadow-float"
      >
        <p className="flex items-center gap-2 font-semibold">
          <Triangle side={side} filled={call.live} /> For {NAME[side]} (Trial only) <span className="ml-auto"><Mark live={call.live} /></span>
        </p>
        <p className="mt-1 text-sm text-muted-foreground">
          From the close of {dayText(call.day)}, for the next {choice.ahead === 1 ? "trading day" : `${choice.ahead} trading days`}
        </p>
        <table className="mt-2 w-full">
          <thead>
            <tr className="text-right text-sm text-muted-foreground">
              <th className="text-left font-normal">Model</th>
              <th className="pl-3 font-normal">Score</th>
              <th className="pl-3 font-normal">Confidence</th>
              <th className="pl-3 font-normal">Says</th>
            </tr>
          </thead>
          <tbody>
            {METHODS.map((m) => {
              const chance = chanceOf(call, m.id);
              const says = sideOf(chance);
              const right = scores.find((s) => s.method === m.id)?.right;
              return (
                <Fragment key={m.id}>
                  <tr className="border-t border-border/60 text-right">
                    <th scope="row" className={cn("pt-1.5 text-left", m.id !== choice.method && "font-normal")}>{m.name}</th>
                    <td className="pt-1.5 pl-3">{right === undefined ? "–" : chanceText(right)}</td>
                    <td className="pt-1.5 pl-3">{chanceText(Math.max(chance, 1 - chance))}</td>
                    <td className={cn("pt-1.5 pl-3 font-semibold whitespace-nowrap", TONE[says])}>
                      {SAYS[says]} {call.move !== null && says !== "hold" && <Verdict right={wasRight(chance, call.move)} />}
                    </td>
                  </tr>
                  <tr>
                    <td colSpan={4} className="pb-1.5 text-sm text-muted-foreground">
                      <Because opened={data} method={m.id} ahead={choice.ahead} up={chance > 0.5} />
                    </td>
                  </tr>
                </Fragment>
              );
            })}
          </tbody>
        </table>
        <p className="mt-2">
          {call.move === null ? "The result is not known yet." : <>What came: <span className="font-semibold">{changeText(call.move)}</span></>}
          {call.late && <span className="text-urgent"> Made too late, so it is not counted.</span>}
        </p>
        {data?.row.borrowed && <p className="mt-1 text-sm text-urgent">The models used American data, not that of the home country.</p>}
        <p className="mt-1 text-sm text-muted-foreground">
          {score && `Score: how often it was right in the tests of ${score.since}${score.until > score.since ? ` to ${score.until}` : ""}. The usual direction alone: ${chanceText(score.usual_right)}. `}
          Confidence: the chance that the model gives to its own direction.
        </p>
        <a href={screenPath("predictions", `${call.id}`)} target="_blank" rel="noopener" className="mt-2 inline-block font-semibold text-primary hover:underline">
          Open this prediction <span aria-hidden>→</span>
        </a>
      </div>
    </LanguageContext>
  );
}

/** The strongest reason that points the way the model went. */
function Because({ opened, method, ahead, up }: { opened: OpenedPrediction | null; method: number; ahead: number; up: boolean }) {
  const english = useContext(LanguageContext) === "english";
  const why = opened?.why.find((w) => w.method === method && w.ahead === ahead && !w.against);
  const reason = why?.reasons.find((r) => r.points > 0 === up);
  return (
    <span dir={english ? undefined : "rtl"} className="block min-h-5">
      {reason && <>{english ? "Why" : <span className="font-urdu text-[1.1em]">وجہ</span>}: <Text words={reason.label} />{reason.value && <>: <Text words={reason.value} /></>}</>}
    </span>
  );
}
