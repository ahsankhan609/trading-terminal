import { type KeyboardEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { dayText } from "@/lib/macro";
import { type BacktestPeriod, type Grid, type GridCell, type Part, percent, type ResultFilters, rText, SESSION_KEYS, SESSIONS, type SessionKey, tone, usePolled } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { Panel, Problem } from "./parts";
import { type Bar, Bars, Curves, Key, Swatch, useTip } from "./plots";

const [WIN, LOSS] = ["var(--candle-up)", "var(--candle-down)"];
const FEW = 20; // closed trades. Fewer say little.
const FEW_DAYS = 20; // all trades of one day move together, so two good days prove nothing
const SURE = 3; // usual errors. With some 45 boxes, one or two are beyond 2 by luck alone.
const STRONG = 0.15; // R of a trade. From here on a box has its full colour
const SHARES = "Shares"; // all of them together
const ALL = "";

/** One box, or several together. Only a single one can be sure. */
type Box = Omit<GridCell, "session" | "sure"> & { session: SessionKey | ""; sure: number | null; boxes: number };
type Spot = { symbol: string; session: SessionKey | "" };
type Mode = "look" | "choose" | "check";
type Rule = "all" | "above" | "best";

const keyOf = ({ symbol, session }: Spot) => `${symbol}|${session}`;
const closedOf = (b: { wins: number; halves: number; losses: number }) => b.wins + b.halves + b.losses;
const mean = ({ r, closed }: { r: number; closed: number }) => (closed ? r / closed : null);
const averageOf = (b: Box) => mean({ r: b.r, closed: closedOf(b) });
const count = (n: number) => n.toLocaleString("en-US");
/** R without decimals that nobody needs: "+164R", "−1,660R", "+4.2R". */
function sumText(r: number | null) {
  if (r === null) return "–";
  const text = Math.abs(r).toLocaleString("en-US", { maximumFractionDigits: Math.abs(r) < 10 ? 1 : 0 });
  return `${text === "0" ? "" : r < 0 ? "−" : "+"}${text}R`;
}

const MEASURES = {
  r: { name: "Net R", text: (b: Box) => sumText(closedOf(b) ? b.r : null) },
  average: { name: "Average", text: (b: Box) => rText(averageOf(b)) },
  earned: { name: "Earned", text: (b: Box) => sumText(closedOf(b) ? b.earned : null) },
  lost: { name: "Lost", text: (b: Box) => sumText(closedOf(b) ? b.lost : null) },
  signals: { name: "Trades", text: (b: Box) => count(b.signals) },
  rate: { name: "Win rate", text: (b: Box) => percent(closedOf(b) ? (b.wins + b.halves) / closedOf(b) : null) },
};
type Measure = keyof typeof MEASURES;

const RULES: Record<Rule, { name: string; about: string }> = {
  all: { name: "Every box", about: "No choice at all: what the others have to beat." },
  above: { name: "Above zero in the first half", about: "Only the boxes that earned something before." },
  best: { name: "Best session of each instrument", about: "Only the session with the best average before, even below zero." },
};

const addPart = (a: Part, b: Part): Part => ({ closed: a.closed + b.closed, won: a.won + b.won, r: a.r + b.r });

function together(boxes: Box[], spot: Spot, name: string, length: number): Box {
  const none = (): Part => ({ closed: 0, won: 0, r: 0 });
  const sum: Box = { ...spot, name, signals: 0, wins: 0, halves: 0, losses: 0, open: 0, earned: 0, lost: 0, r: 0, buys: none(), sells: none(), early: none(), late: none(), days: 0, sure: null, series: Array<number>(length).fill(0), boxes: boxes.length };
  for (const b of boxes) {
    for (const key of ["signals", "wins", "halves", "losses", "open", "earned", "lost", "r"] as const) sum[key] += b[key];
    for (const key of ["buys", "sells", "early", "late"] as const) sum[key] = addPart(sum[key], b[key]);
    b.series.forEach((r, n) => void (sum.series[n]! += r));
  }
  return sum;
}

function addedUp(series: number[]) {
  let sum = 0;
  return series.map((r) => (sum += r));
}

function deepestFall(series: number[]) {
  let [top, fall] = [0, 0];
  for (const sum of addedUp(series)) {
    top = Math.max(top, sum);
    fall = Math.max(fall, top - sum);
  }
  return fall;
}

const enough = (b: Box) => b.days >= FEW_DAYS && b.early.closed >= FEW && b.late.closed >= FEW;
/** 0: it did not hold. 1: above zero in both halves. 2: and too clearly for luck. */
function held(b: Box): 0 | 1 | 2 {
  if (!b.symbol || !b.session || !enough(b) || b.early.r <= 0 || b.late.r <= 0) return 0;
  return (b.sure ?? 0) >= SURE ? 2 : 1;
}

function chosenBy(rule: Rule, boxes: Box[]): Box[] {
  const known = boxes.filter(enough);
  if (rule === "above") return known.filter((b) => b.early.r > 0);
  if (rule === "all") return known;
  const best = new Map<string, Box>();
  for (const b of known) {
    const old = best.get(b.symbol);
    if (!old || mean(b.early)! > mean(old.early)!) best.set(b.symbol, b);
  }
  return [...best.values()];
}

const titleOf = ({ symbol, session }: Spot) => `${symbol || "All instruments"} · ${session ? SESSIONS[session].name : "all sessions"}`;
const say = (b: Box) => `${titleOf(b)}: ${b.signals} trades, earned ${sumText(b.earned)}, lost ${sumText(b.lost)}, net ${sumText(b.r)}, average ${rText(averageOf(b))}`;

function Facts({ box }: { box: Box }) {
  const closed = closedOf(box);
  const rows: [string, string, number?][] = [
    ["Trades", count(box.signals) + (box.open ? `, ${count(box.open)} open` : "")],
    ["Win rate", percent(closed ? (box.wins + box.halves) / closed : null, 1)],
    ["Earned", sumText(closed ? box.earned : null), 1],
    ["Lost", sumText(closed ? box.lost : null), -1],
    ["Net", sumText(closed ? box.r : null), box.r],
    ["Average of a trade", rText(averageOf(box)), box.r],
  ];
  return (
    <dl className="grid grid-cols-[auto_auto] gap-x-6">
      {rows.map(([name, text, sign]) => (
        <div key={name} className="contents">
          <dt className="text-muted-foreground">{name}</dt><dd className={cn("text-right font-semibold", sign !== undefined && closed > 0 && tone(sign))}>{text}</dd>
        </div>
      ))}
    </dl>
  );
}

const HELD = [
  "",
  "Above zero in both halves of its time, but that can still be luck.",
  "Above zero in both halves of its time, and too clearly for luck alone.",
];

function BoxTip({ box }: { box: Box }) {
  const few = closedOf(box) < FEW;
  return (
    <>
      <p className="mb-1 font-semibold">{titleOf(box)}</p>
      <Facts box={box} />
      {(few || held(box) > 0) && <p className="mt-1 text-muted-foreground">{few ? `Only ${closedOf(box)} closed: too few to judge.` : HELD[held(box)]}</p>}
    </>
  );
}

function Mark({ level }: { level: 0 | 1 | 2 }) {
  return level ? <span aria-hidden className={cn("inline-block size-2 rounded-full border-[1.5px] border-foreground", level === 2 && "bg-foreground")} /> : null;
}

type BoxProps = { box: Box | undefined; text: ReactNode; row: number; column: number; first: boolean; pressed: boolean; off: boolean; total: boolean; part?: "late"; onOpen?: () => void };

function BoxButton({ box, text, row, column, first, pressed, off, total, part, onOpen }: BoxProps) {
  const tip = useTip();
  if (!box?.boxes && !off) return <div className="grid h-14 place-items-center text-muted-foreground/60" title="Not traded in this session">·</div>;
  if (!box) return null;
  const average = (part ? mean(box[part]) : averageOf(box)) ?? 0;
  const few = closedOf(box) < FEW;
  const strength = Math.min(1, Math.abs(average) / STRONG) * (few ? 15 : 45);
  const gross = box.earned - box.lost;
  return (
    <button
      type="button" data-row={row} data-column={column} tabIndex={first ? 0 : -1} aria-pressed={onOpen && pressed} aria-label={`${say(box)}${off ? ", left out" : ""}`}
      onClick={onOpen} {...tip(() => <BoxTip box={box} />)}
      className={cn("relative flex h-14 min-w-0 flex-col justify-center gap-1.5 rounded-md border px-1.5 text-center hover:border-strong", pressed ? "border-primary" : "border-transparent", off && "opacity-35 grayscale", !onOpen && "cursor-default!")}
      style={{ background: `color-mix(in srgb, ${average < 0 ? LOSS : WIN} ${strength.toFixed(0)}%, var(${total ? "--muted" : "--background"}))` }}
    >
      <span className={cn("text-sm leading-tight whitespace-nowrap", !few && "font-semibold", off && "line-through")}>{text}</span>
      {gross > 0 && (
        <span aria-hidden className="relative flex h-1 gap-px overflow-hidden rounded-full">
          <span style={{ width: `${(-100 * box.lost) / gross}%`, background: LOSS }} />
          <span className="flex-1" style={{ background: WIN }} />
        </span>
      )}
      <span className="absolute top-1 right-1 leading-none"><Mark level={held(box)} /></span>
    </button>
  );
}

/** The arrow keys go through the boxes, over those that are not traded. */
function walk(event: KeyboardEvent<HTMLDivElement>) {
  const [down, right]: [number, number] = ({ ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] } as Record<string, [number, number]>)[event.key] ?? [0, 0];
  const from = (document.activeElement as HTMLElement).dataset;
  if ((!down && !right) || from.row === undefined) return;
  event.preventDefault();
  let [row, column] = [Number(from.row), Number(from.column)];
  const columns = Number(event.currentTarget.dataset.columns);
  while ((row += down) >= 0 && row <= SESSION_KEYS.length && (column += right) >= 0 && column < columns) {
    const next = event.currentTarget.querySelector<HTMLElement>(`[data-row="${row}"][data-column="${column}"]`);
    if (next) return next.focus();
  }
}

type Props = {
  tested: boolean;
  filters: ResultFilters;
  period: BacktestPeriod;
  version: number | undefined;
  onInstrument: (symbol: string) => void;
  onShares: () => void;
};

/** Which session suits which instrument: three rows, and one place below them for everything else. */
export function SessionGrid({ tested, filters, period, version, onInstrument, onShares }: Props) {
  const { data, error } = usePolled(
    JSON.stringify(["grid", tested, filters, tested && period]),
    () => api.strategyGrid(tested ? "backtest" : "live", filters, period),
    tested ? 60_000 : 30_000, // the server keeps the sums of a backtest until there is a new one
    tested ? undefined : version,
  );
  const [last, setLast] = useState<{ tested: boolean; grid: Grid } | null>(null); // stays while the next one loads
  useEffect(() => void (data && setLast({ tested, grid: data })), [data]);
  const grid = data ?? (last?.tested === tested ? last.grid : null);
  return (
    <>
      <Problem>{error}</Problem>
      {grid?.cells.length ? <div className={cn("transition-opacity", !data && "opacity-60")}><Boxes {...{ grid, onInstrument, onShares }} /></div> : (
        <Panel title="Which session suits which instrument?">
          {grid ? <p className="text-muted-foreground">{tested ? "The single trades of this backtest are not in the database yet. They appear here by themselves once they are stored." : "No signal fits these filters yet."}</p>
            : !error && <Shapes label="Adding up the trades." />}
        </Panel>
      )}
    </>
  );
}

const ABOUT: Record<Mode, string> = {
  look: "Click a box to see it in detail below. The outer boxes are the sums.",
  choose: "Click a box to leave it out, or a sum to switch its whole row or column. Below is what would have changed.",
  check: "Would a choice made on the first half of the time have worked in the second? Each box shows its average before, and then after.",
};

function Boxes({ grid, onInstrument, onShares }: { grid: Grid; onInstrument: (symbol: string) => void; onShares: () => void }) {
  const [mode, setMode] = useState<Mode>("look");
  const [measure, setMeasure] = useState<Measure>("r");
  const [order, setOrder] = useState<SessionKey | "" | "name">("name");
  const [spot, setSpot] = useState<Spot | null>(null);
  const [left, setLeft] = useState<ReadonlySet<string>>(new Set());
  const [rule, setRule] = useState<Rule>("above");

  const length = grid.starts.length;
  const boxes = useMemo(() => grid.cells.map((c): Box => ({ ...c, boxes: 1 })), [grid]);
  const byKey = useMemo(() => new Map(boxes.map((b) => [keyOf(b), b])), [boxes]);
  const sessions = SESSION_KEYS.filter((key) => boxes.some((b) => b.session === key));
  const counted = useMemo(() => {
    if (mode === "look") return boxes;
    return mode === "choose" ? boxes.filter((b) => !left.has(keyOf(b))) : chosenBy(rule, boxes);
  }, [mode, boxes, left, rule]);
  const inside = useMemo(() => new Set(counted.map(keyOf)), [counted]);
  const sums = useMemo(() => {
    const found = new Map<string, Box>();
    const add = (at: Spot, name: string) => found.set(keyOf(at), together(counted.filter((b) => (!at.symbol || b.symbol === at.symbol) && (!at.session || b.session === at.session)), at, name, length));
    for (const session of [ALL, ...SESSION_KEYS] as const) add({ symbol: ALL, session }, "");
    for (const { symbol, name } of boxes) if (!found.has(keyOf({ symbol, session: ALL }))) add({ symbol, session: ALL }, name);
    return found;
  }, [counted, boxes, length]);
  const symbols = useMemo(() => {
    const names = [...new Set(boxes.map((b) => b.symbol))].toSorted((a, b) => Number(a === SHARES) - Number(b === SHARES) || a.localeCompare(b));
    if (order === "name") return names;
    const value = (symbol: string) => {
      const found = boxes.filter((b) => b.symbol === symbol && (!order || b.session === order));
      return found.length ? averageOf(together(found, { symbol, session: order }, "", length)) ?? -Infinity : -Infinity;
    };
    const values = new Map(names.map((symbol) => [symbol, value(symbol)]));
    return names.toSorted((a, b) => (values.get(a) === values.get(b) ? 0 : values.get(b)! - values.get(a)!));
  }, [boxes, order, length]);

  const at = (s: Spot) => (s.symbol && s.session ? byKey : sums).get(keyOf(s));
  const best = boxes.toSorted((a, b) => b.r - a.r)[0]!;
  const shown = (spot && at(spot)) || best; // without a choice, the box that earned the most
  const columns = [ALL, ...symbols];

  function open(s: Spot) {
    if (mode === "look") return setSpot(s);
    const keys = boxes.filter((b) => (!s.symbol || b.symbol === s.symbol) && (!s.session || b.session === s.session)).map(keyOf);
    const next = new Set(left);
    const all = keys.every((key) => !left.has(key));
    for (const key of keys) all ? next.add(key) : next.delete(key);
    setLeft(next);
  }
  const keep = (wanted: Box[]) => {
    const keys = new Set(wanted.map(keyOf));
    setLeft(new Set(boxes.map(keyOf).filter((key) => !keys.has(key))));
  };
  const textOf = (b: Box | undefined): ReactNode => {
    if (!b) return "";
    if (mode !== "check") return MEASURES[measure].text(b);
    if (!b.boxes) return "–";
    return (b.boxes > 1 || enough(b)) ? <span className="text-xs">{rText(mean(b.early))}<br />→ {rText(mean(b.late))}</span> : <span className="text-xs font-normal">too few</span>;
  };

  return (
    <Panel
      title="Which session suits which instrument?"
      about={<>{ABOUT[mode]} {dayText(grid.since!)} to {dayText(grid.until!)}.</>}
      side={<Segments label="What to do" choices={[{ id: "look", name: "Explore" }, { id: "choose", name: "What if" }, { id: "check", name: "Honest check" }]} value={mode} onChange={setMode} />}
    >
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {mode !== "check" && <Segments label="What the boxes show" className="max-w-full overflow-x-auto" choices={Object.entries(MEASURES).map(([id, { name }]) => ({ id: id as Measure, name }))} value={measure} onChange={setMeasure} />}
        <Select aria-label="Order of the instruments" value={order} onChange={(e) => setOrder(e.target.value as typeof order)} className="w-56">
          <option value="name">Order: by name</option>
          <option value="">Order: best average</option>
          {sessions.map((key) => <option key={key} value={key}>Order: best in {SESSIONS[key].name}</option>)}
        </Select>
      </div>
      <div className="overflow-x-auto pb-2">
        <div role="group" aria-label="Instruments and sessions. The arrow keys go through the boxes" data-columns={columns.length} onKeyDown={walk} className="grid gap-1" style={{ gridTemplateColumns: `5.5rem repeat(${columns.length}, minmax(4.4rem, 1fr))` }}>
          <span className="sticky left-0 z-10 bg-card" />
          {columns.map((symbol) => <span key={symbol} title={sums.get(keyOf({ symbol, session: ALL }))?.name || undefined} className="truncate text-center text-xs font-semibold">{symbol || "All"}</span>)}
          {[...sessions, ALL as ""].map((session, row) => (
            <div key={session} className="contents">
              <span className="sticky left-0 z-10 flex items-center gap-1.5 bg-card text-sm font-semibold">{session ? <><Swatch colour={`var(--${session})`} />{SESSIONS[session].name}</> : "All"}</span>
              {columns.map((symbol, column) => {
                const here = { symbol, session };
                const box = at(here);
                const total = !symbol || !session;
                const off = mode !== "look" && !!box && (total ? !box.boxes : !inside.has(keyOf(here)));
                return <BoxButton key={symbol} {...{ box, row, column, total, off }} first={!row && !column} text={textOf(box)} pressed={mode === "look" ? keyOf(shown) === keyOf(here) : mode === "choose" && !off} part={mode === "check" ? "late" : undefined} onOpen={mode === "check" ? undefined : () => open(here)} />;
              })}
            </div>
          ))}
        </div>
      </div>
      <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
        <span className="flex items-center gap-1.5"><Swatch colour={LOSS} />R lost</span>
        <span className="flex items-center gap-1.5"><Swatch colour={WIN} />R earned</span>
        <span>The colour is the average of a trade: full from {STRONG}R on, pale below {FEW} closed trades.{mode === "check" && " Here it is that of the second half."}</span>
        <span className="flex items-center gap-1.5"><Mark level={1} />Above zero in both halves</span>
        <span className="flex items-center gap-1.5"><Mark level={2} />and too clearly for luck</span>
      </p>
      <div className="mt-4 border-t border-border pt-4">
        {mode === "look" && <Detail {...{ grid, shown, at, sessions, onInstrument, onShares }} />}
        {mode === "choose" && <WhatIf {...{ grid, boxes, counted, keep }} />}
        {mode === "check" && <Check {...{ boxes, rule }} onRule={setRule} />}
      </div>
    </Panel>
  );
}

const seconds = (day: string) => Date.parse(day) / 1000;

function Lines({ grid, label, tracks }: { grid: Grid; label: string; tracks: { name: string; colour: string; values: number[]; wide?: boolean }[] }) {
  // From the first result on, because some instruments begin years after the others.
  const from = Math.max(0, Math.min(...tracks.map(({ values }) => values.findIndex((v) => v !== 0)).map((n) => (n < 0 ? grid.starts.length : n))) - 1);
  const begin = from < grid.starts.length - 1 ? from : 0;
  const times = useMemo(() => grid.starts.slice(begin).map(seconds), [grid, begin]);
  const drawn = useMemo(() => tracks.map((t) => ({ ...t, values: t.values.slice(begin) })), [tracks, begin]);
  const text = (time: number) => dayText(new Date(time * 1000).toISOString().slice(0, 10));
  return (
    <>
      <Curves {...{ label, times }} tracks={drawn} height={210} format={sumText} timeText={(t) => `${grid.step === "week" ? "Week of " : ""}${text(t)}`} axisText={text} />
      <Key items={tracks} />
    </>
  );
}

type DetailProps = { grid: Grid; shown: Box; at: (spot: Spot) => Box | undefined; sessions: SessionKey[]; onInstrument: (symbol: string) => void; onShares: () => void };

function Detail({ grid, shown, at, sessions, onInstrument, onShares }: DetailProps) {
  const { symbol, session } = shown;
  const tracks = useMemo(() => [
    ...sessions.flatMap((key) => {
      const box = at({ symbol, session: key });
      return box?.boxes ? [{ name: SESSIONS[key].name, colour: `var(--${key})`, values: addedUp(box.series), wide: key === session }] : [];
    }),
    ...(session ? [] : [{ name: "Together", colour: "var(--foreground)", values: addedUp(shown.series), wide: true }]),
  ], [grid, shown]);
  const parts: [string, Part][] = [["1st half", shown.early], ["2nd half", shown.late], ["Buys", shown.buys], ["Sells", shown.sells]];
  const level = held(shown);
  return (
    <div className="grid gap-x-10 gap-y-5 lg:grid-cols-[17rem_minmax(0,1fr)] 2xl:grid-cols-[17rem_minmax(0,1fr)_24rem]">
      <div aria-live="polite">
        <h3 className="mb-2 font-semibold">{titleOf(shown)}</h3>
        <Facts box={shown} />
        <p className="mt-2 text-muted-foreground">Deepest fall {sumText(-deepestFall(shown.series))}, by {grid.step}.</p>
        {symbol === SHARES ? <Button variant="outline" className="mt-3" onClick={onShares}>Show each share</Button>
          : symbol && <Button variant="outline" className="mt-3" onClick={() => onInstrument(symbol)}>Live signals of {symbol}</Button>}
      </div>
      <div className="min-w-0">
        <h3 className="mb-2 text-muted-foreground">{symbol || "All instruments"}: results added up, by session</h3>
        <Lines grid={grid} label={`${titleOf(shown)}, results added up`} tracks={tracks} />
      </div>
      <div className="lg:col-span-2 2xl:col-span-1">
        <h3 className="mb-2 text-muted-foreground">Does it hold? Average of a trade</h3>
        <Bars
          narrow label="Average of a trade in parts"
          bars={parts.map(([name, part]): Bar => {
            const text = `${name}: ${count(part.closed)} closed, ${percent(part.closed ? part.won / part.closed : null, 1)} won, net ${sumText(part.r)}`;
            return { id: name, name, value: mean(part), written: rText(mean(part)), colour: part.r < 0 ? LOSS : WIN, faint: part.closed < FEW, text, tip: () => <p>{text}</p> };
          })}
        />
        <p className="mt-2 text-muted-foreground">
          {shown.boxes > 1 ? "Click a single box to see if it held up."
            : !enough(shown) ? `It needs ${FEW_DAYS} trading days, and ${FEW} closed trades in each half, before this says anything.`
            : level ? HELD[level] : "It was not above zero in both halves, so this session is not a reliable choice for it."}
        </p>
      </div>
    </div>
  );
}

function WhatIf({ grid, boxes, counted, keep }: { grid: Grid; boxes: Box[]; counted: Box[]; keep: (boxes: Box[]) => void }) {
  const [all, mine] = useMemo(() => [boxes, counted].map((some) => together(some, { symbol: ALL, session: ALL }, "", grid.starts.length)) as [Box, Box], [grid, boxes, counted]);
  const tracks = useMemo(() => [
    { name: "All boxes", colour: "var(--strong)", values: addedUp(all.series) },
    { name: "Your choice", colour: "var(--foreground)", values: addedUp(mine.series), wide: true },
  ], [all, mine]);
  const rate = (b: Box) => percent(closedOf(b) ? (b.wins + b.halves) / closedOf(b) : null, 1);
  const rows: [string, (b: Box) => string, ((b: Box) => number | null)?][] = [
    ["Boxes", (b) => `${b.boxes}`],
    ["Trades", (b) => count(b.signals)],
    ["Win rate", rate],
    ["Average of a trade", (b) => rText(averageOf(b)), averageOf],
    ["Net", (b) => sumText(b.r), (b) => b.r],
    [`Deepest fall, by ${grid.step}`, (b) => sumText(-deepestFall(b.series))],
  ];
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">Trade only:</span>
        <Button variant="outline" onClick={() => keep(boxes)}>All boxes</Button>
        <Button variant="outline" onClick={() => keep(boxes.filter((b) => b.r > 0))}>Above zero</Button>
        <Button variant="outline" onClick={() => keep(boxes.filter(held))}>Above zero in both halves</Button>
        <Button variant="outline" onClick={() => keep([])}>None</Button>
      </div>
      <div className="grid gap-x-10 gap-y-5 lg:grid-cols-[24rem_minmax(0,1fr)]">
        <div>
          <table className="w-full" aria-live="polite">
            <thead><tr className="text-right"><th className={HEAD} /><th className={HEAD}>All boxes</th><th className={cn(HEAD, "text-foreground")}>Your choice</th></tr></thead>
            <tbody>
              {rows.map(([name, text, value]) => (
                <tr key={name} className="border-t border-border/60 text-right">
                  <td className={cn(CELL, "text-left text-muted-foreground")}>{name}</td>
                  <td className={CELL}>{text(all)}</td>
                  <td className={cn(CELL, "font-semibold", value && tone(value(mine)))}>{text(mine)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-urgent">This choice knows the results already, so it always looks better than it will be. "Honest check" shows how much of it lasts.</p>
        </div>
        <div className="min-w-0"><Lines grid={grid} label="Your choice and all boxes, results added up" tracks={tracks} /></div>
      </div>
    </>
  );
}

function Check({ boxes, rule, onRule }: { boxes: Box[]; rule: Rule; onRule: (rule: Rule) => void }) {
  const found = (Object.keys(RULES) as Rule[]).map((id) => {
    const chosen = chosenBy(id, boxes);
    const [early, late] = (["early", "late"] as const).map((half) => chosen.reduce((sum, b) => addPart(sum, b[half]), { closed: 0, won: 0, r: 0 })) as [Part, Part];
    return { id, boxes: chosen.length, early, late };
  });
  const [all, now] = [found[0]!, found.find((f) => f.id === rule)!];
  if (!all.boxes) return <p className="text-muted-foreground">Too early: no box has {FEW_DAYS} trading days and {FEW} closed trades in both halves of its time yet. This check fills itself as trades come in. "Backtest" above has enough of them.</p>;
  const [before, after, usual] = [mean(now.early), mean(now.late), mean(all.late)!];
  return (
    <div className="grid gap-x-10 gap-y-4 xl:grid-cols-[minmax(0,1fr)_26rem]">
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className="text-right">
              <th className={cn(HEAD, "text-left")}>Chosen on the first half</th>
              {["Boxes", "Average before", "Average after", "Trades after", "Net after"].map((name) => <th key={name} className={HEAD}>{name}</th>)}
            </tr>
          </thead>
          <tbody>
            {found.map(({ id, boxes: n, early, late }) => (
              <tr key={id} className={cn("border-t border-border/60 text-right", id === rule && "bg-muted/50")}>
                <td className={cn(CELL, "text-left whitespace-normal")}>
                  <button type="button" aria-pressed={id === rule} className="text-left hover:text-primary" onClick={() => onRule(id)}><span className="font-semibold">{RULES[id].name}</span><br /><span className="text-muted-foreground">{RULES[id].about}</span></button>
                </td>
                <td className={CELL}>{n}</td>
                <td className={cn(CELL, tone(mean(early)))}>{rText(mean(early))}</td>
                <td className={cn(CELL, "font-semibold", tone(mean(late)))}>{rText(mean(late))}</td>
                <td className={CELL}>{count(late.closed)}</td>
                <td className={cn(CELL, tone(late.r))}>{sumText(late.closed ? late.r : null)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p aria-live="polite" className="self-center">
        {rule === "all" ? "Click one of the two choices to see how it did against trading everything."
          : after === null ? "No box fits this choice."
          : <>These boxes made <b className={tone(before)}>{rText(before)}</b> a trade before, and <b className={tone(after)}>{rText(after)}</b> after. Trading everything made {rText(usual)} after. {after > 0 && after > usual ? "So the choice helped, and stayed above zero." : after > usual ? "So the choice lost less than trading everything, but it did not earn anything." : "So the choice did not help."}</>}
        <span className="mt-2 block text-muted-foreground">The time of each instrument is cut in the middle, the same for all its sessions. Only boxes with {FEW_DAYS} trading days and {FEW} closed trades in both halves take part.</span>
      </p>
    </div>
  );
}
