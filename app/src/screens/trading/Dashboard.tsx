import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { dayText } from "@/lib/macro";
import { formatShort } from "@/lib/time";
import { type BacktestPeriod, GROUP_KEYS, GROUPS, percent, type ResultFilters, type Results, rText, SESSION_KEYS, SESSIONS, type Standing, type Stat, tone, usePolled } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { Compared } from "./Compared";
import { Problem, Tile, TILES } from "./parts";
import { type Bar, Bars, type Column, Columns, Curves, Key, Swatch, Tips, Whole } from "./plots";

const [WIN, HALF, LOSS, OPEN] = ["var(--candle-up)", "var(--half)", "var(--candle-down)", "var(--strong)"];
const PARTS = [
  { name: "Won 1.5R or more", key: "wins", colour: WIN },
  { name: "Won below 1.5R", key: "halves", colour: HALF },
  { name: "Stopped", key: "losses", colour: LOSS },
  { name: "Still open", key: "open", colour: OPEN },
] as const;
const FEW = 20; // closed trades. Fewer say little.
const FEW_DAYS = 20;
const TOP = 10;
const NONE: ResultFilters = { days: 0, session: "", side: "", kind: "" };

const count = (n: number) => n.toLocaleString("en-US");
const closedOf = (s: Stat) => s.signals - s.open;
const signed = (r: number) => (r < 0 ? LOSS : WIN);
const say = (s: Stat) => `${s.name}: ${s.signals} signals, win rate ${percent(s.win_rate)}, average ${rText(s.average)}, total ${rText(s.r)}`;

const MEASURES = {
  average: { name: "Average R", of: (s: Stat) => s.average, text: rText, colour: signed, mark: true },
  rate: { name: "Win rate", of: (s: Stat) => s.win_rate, text: (v: number | null) => percent(v), colour: () => OPEN, mark: true },
  r: { name: "Total R", of: (s: Stat) => (closedOf(s) ? s.r : null), text: rText, colour: signed, mark: false },
  signals: { name: "Signals", of: (s: Stat) => s.signals, text: (v: number | null) => count(v ?? 0), colour: () => OPEN, mark: false },
};
type Measure = keyof typeof MEASURES;

function StatTip({ stat, extra }: { stat: Stat; extra?: ReactNode }) {
  const closed = closedOf(stat);
  return (
    <>
      <p className="font-semibold">{stat.name}{stat.title && <span className="ml-2 font-normal text-muted-foreground">{stat.title}</span>}</p>
      <dl className="mt-1 grid grid-cols-[auto_auto] gap-x-6">
        <dt className="text-muted-foreground">Signals</dt><dd className="text-right font-semibold">{count(stat.signals)}</dd>
        {PARTS.map(({ name, key, colour }) => (
          <div key={key} className="contents">
            <dt className="flex items-center gap-1.5 whitespace-nowrap text-muted-foreground"><Swatch colour={colour} />{name}</dt>
            <dd className="text-right">{count(stat[key])}</dd>
          </div>
        ))}
        <dt className="text-muted-foreground">Win rate</dt><dd className="text-right">{percent(stat.win_rate, 1)}</dd>
        <dt className="text-muted-foreground">Average of a trade</dt><dd className={cn("text-right", tone(stat.average))}>{rText(stat.average)}</dd>
        <dt className="text-muted-foreground">Total</dt><dd className={cn("text-right font-semibold", tone(stat.r))}>{rText(closed ? stat.r : null)}</dd>
      </dl>
      {extra}
      {closed < FEW && <p className="mt-1 text-muted-foreground">Only {closed} closed: too few to judge.</p>}
    </>
  );
}

function Panel({ title, about, side, children, className }: { title: string; about?: ReactNode; side?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("surface min-w-0 p-4", className)}>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {about && <p className="max-w-[90ch] text-muted-foreground">{about}</p>}
        </div>
        {side}
      </div>
      {children}
    </section>
  );
}

type Props = {
  version: number | undefined;
  timezone: string;
  /** Opens the signals of one instrument. */
  onInstrument: (symbol: string) => void;
};

/** Everything about the results of ORB, in charts. */
export function Dashboard({ version, timezone, onInstrument }: Props) {
  const [filters, setFilters] = useState(NONE);
  const [tested, setTested] = useState(false); // the backtest, instead of the live signals
  const [period, setPeriod] = useState<BacktestPeriod>("");
  const { data, error } = usePolled(
    JSON.stringify([tested, filters, tested && period]),
    () => (tested ? api.strategyBacktest(filters, period) : api.strategyResults(filters)),
    tested ? 3_600_000 : 30_000, // the backtest only changes with the app
    tested ? undefined : version,
  );
  const { data: strategy } = usePolled("orb", api.strategy, 60_000, version);
  const [last, setLast] = useState<{ tested: boolean; results: Results } | null>(null); // stays while the next one loads
  useEffect(() => void (data && setLast({ tested, results: data })), [data]);
  const found = data ?? (last?.tested === tested ? last.results : null); // but never live figures as those of the backtest
  const change = (next: Partial<ResultFilters>) => setFilters({ ...filters, ...next });
  return (
    <Tips>
      <div className="space-y-2">
        <Problem>{error}</Problem>
        <div className="flex flex-wrap items-center gap-2">
          <Segments label="Which results" className="bg-card" choices={[{ id: "live", name: "Live" }, { id: "tested", name: "Backtest" }]} value={tested ? "tested" : "live"} onChange={(v) => setTested(v === "tested")} />
          {tested ? (
            <Select aria-label="Time" value={period} onChange={(e) => setPeriod(e.target.value as BacktestPeriod)} className="w-52 bg-card">
              <option value="">All older prices</option>
              <option value="old">Until August 2025</option>
              <option value="new">September 2025 to now</option>
            </Select>
          ) : <Select aria-label="Time" value={filters.days} onChange={(e) => change({ days: Number(e.target.value) })} className="w-40 bg-card">
            <option value={0}>Since the start</option>
            <option value={90}>Last 90 days</option>
            <option value={30}>Last 30 days</option>
            <option value={7}>Last 7 days</option>
            <option value={1}>Last 24 hours</option>
          </Select>}
          <Select aria-label="Session" value={filters.session} onChange={(e) => change({ session: e.target.value as ResultFilters["session"] })} className="w-40 bg-card">
            <option value="">All sessions</option>
            {SESSION_KEYS.map((key) => <option key={key} value={key}>{SESSIONS[key].name}</option>)}
          </Select>
          <Select aria-label="Side" value={filters.side} onChange={(e) => change({ side: e.target.value as ResultFilters["side"] })} className="w-40 bg-card">
            <option value="">Buys and sells</option>
            <option value="buy">Only buys</option>
            <option value="sell">Only sells</option>
          </Select>
          <Select aria-label="Instruments" value={filters.kind} onChange={(e) => change({ kind: e.target.value as ResultFilters["kind"] })} className="w-52 bg-card">
            <option value="">All instruments</option>
            {GROUP_KEYS.map((key) => <option key={key} value={key}>{GROUPS[key]}</option>)}
          </Select>
          <span className="text-muted-foreground">
            {tested ? "The same rules on older prices, until 29 December 2026. R is the risk of one trade, after the spread, the nights and a commission (none for Forex)."
              : "Every signal counts, also missed and skipped ones. R is the risk of one trade, after the spread and before commission."}
          </span>
        </div>
        {!found ? !error && <div className="surface p-4"><Shapes label="Loading the dashboard." /></div>
          : !found.total.signals ? <p className="surface p-4">No signal fits these filters yet.</p>
          : <div className={cn("space-y-2 transition-opacity", !data && "opacity-60")}><Charts {...{ found, tested, timezone, onInstrument }} /></div>}
        {strategy && !Object.values(filters).some(Boolean) && <Compared data={strategy} />}
      </div>
    </Tips>
  );
}

function Charts({ found, tested, timezone, onInstrument }: { found: Results; tested: boolean; timezone: string; onInstrument: (symbol: string) => void }) {
  const { total, days, step } = found;
  const each = { day: "on each day", week: "in each week", month: "in each month" }[step];
  const dateText = (day: string) => (step === "month" ? day.slice(0, 7) : dayText(day));
  const closed = closedOf(total);
  const [measure, setMeasure] = useState<Measure>("average");
  const groups = { measure, usual: MEASURES[measure].mark ? MEASURES[measure].of(total) : null };
  return (
    <>
      {!tested && step === "day" && days.length < FEW_DAYS && (
        <p role="note" className="surface px-3 py-1.5 text-urgent">
          Only {days.length} trading {days.length === 1 ? "day" : "days"} so far. Shares move together, so one falling day can make all sells win. Treat every difference below as a first hint, not as a fact.
        </p>
      )}
      <div className={TILES}>
        <Tile name="Signals">{count(total.signals)}</Tile>
        <Tile name="Win rate">{percent(total.win_rate, 1)}</Tile>
        <Tile name="Total" className={tone(total.r)}>{rText(closed ? total.r : null)}</Tile>
        <Tile name="Average of a trade" className={tone(total.average)}>{rText(total.average)}</Tile>
        <Tile name="Won R for each lost R">{found.profit_factor === null ? "–" : found.profit_factor.toFixed(2)}</Tile>
        <Tile name="Deepest fall">{rText(closed ? -found.fall : null)}</Tile>
        <Tile name="Most losses in a row">{found.losses_in_a_row}</Tile>
      </div>
      <Panel title="How the signals ended">
        <Whole label="How the signals ended" parts={PARTS.map(({ name, key, colour }) => ({ name, value: total[key], colour }))} />
        <div className="mt-2"><Key items={[...PARTS]} /></div>
      </Panel>
      <Instruments {...{ found, onInstrument }} />
      <Sessions found={found} />
      <Rankings {...{ found, onInstrument }} />
      <Growth {...{ found, timezone }} />
      <div className="grid gap-2 xl:grid-cols-2">
        <Panel title="How much each trade made" about="How many closed trades ended with which result. The outer bars hold everything beyond them.">
          <Spread found={found} />
        </Panel>
        <Panel title={`Signals ${each}`} about={{ day: "By the trading day of the market.", week: "Named by the Monday of the week.", month: "By the trading day of the market." }[step]}>
          <Columns
            label={`Signals ${each}`}
            upright={days.length > 12}
            columns={days.map((d) => {
              const stat = { ...d, name: dateText(d.name) };
              return { id: d.name, label: dateText(d.name), text: say(stat), tip: () => <StatTip stat={stat} />, parts: PARTS.map(({ key, colour }) => ({ value: d[key], colour })), cap: days.length > 12 ? undefined : count(d.signals) };
            })}
          />
          <Key items={[...PARTS]} />
        </Panel>
      </div>
      <div className="flex flex-wrap items-center gap-3 px-1 pt-2">
        <h2 className="text-lg font-semibold">What makes the difference?</h2>
        <Segments label="What the bars show" className="bg-card" choices={Object.entries(MEASURES).map(([id, { name }]) => ({ id: id as Measure, name }))} value={measure} onChange={setMeasure} />
        <span className="text-muted-foreground">{groups.usual !== null && "The dashed line is the average of all. "}Pale bars have fewer than {FEW} closed trades.</span>
      </div>
      <div className="grid gap-2 md:grid-cols-2 2xl:grid-cols-3">
        <Groups title="Session and side" stats={found.sides} {...groups} />
        <Groups title="Time after the box" about="In which hour after the first 30 minutes the signal came." stats={found.hours} {...groups} />
        <Groups title="First or later entry" about="Which breakout of the session it was." stats={found.entries} {...groups} />
        <Groups title="Height of the box" about="As a part of the price, in four groups of about the same size." stats={found.boxes} {...groups} />
        <Groups title="How long it was held" about="Closed trades only. This is known only afterwards." stats={found.held} {...groups} />
        {!tested && <Groups title="Traded or left out" about="Missed: found too late. Skipped: an account left it out." stats={found.found} {...groups} />}
      </div>
      {(found.best.length > 0 || found.worst.length > 0) && (
        <div className="grid gap-2 md:grid-cols-2">
          <Standings title="Better than the average" rows={found.best} />
          <Standings title="Worse than the average" rows={found.worst} />
        </div>
      )}
    </>
  );
}

function Instruments({ found: { instruments }, onInstrument }: { found: Results; onInstrument: (symbol: string) => void }) {
  const [by, setBy] = useState<"signals" | "r">("signals");
  const [table, setTable] = useState(false);
  const rows = useMemo(() => (by === "signals" ? instruments : instruments.filter(closedOf).toSorted((a, b) => b.r - a.r)), [instruments, by]);
  return (
    <Panel
      title={`All instruments with ${by === "signals" ? "signals" : "a closed trade"}: ${count(rows.length)}`}
      about={`${by === "signals" ? "The most signals first." : "The most R first."} Click a bar to see its signals.`}
      side={(
        <div className="flex flex-wrap gap-2">
          <Segments label="Order" choices={[{ id: "signals", name: "Signals" }, { id: "r", name: "Total R" }]} value={by} onChange={setBy} />
          <Segments label="Shown as" choices={[{ id: "chart", name: "Chart" }, { id: "table", name: "Table" }]} value={table ? "table" : "chart"} onChange={(v) => setTable(v === "table")} />
        </div>
      )}
    >
      {table ? (
        <div className="max-h-96 overflow-auto">
          <table className="w-full">
            <thead className="sticky top-0 bg-card">
              <tr className="text-right">
                <th className={cn(HEAD, "text-left")}>Instrument</th>
                {["Signals", "1.5R or more", "Below 1.5R", "Stopped", "Open", "Win rate", "Average", "Total"].map((name) => <th key={name} className={HEAD}>{name}</th>)}
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.name} className="border-t border-border/60 text-right hover:bg-muted/50">
                  <td className={cn(CELL, "text-left")}><button type="button" className="font-semibold hover:text-primary" title={s.title} onClick={() => onInstrument(s.name)}>{s.name}</button></td>
                  {[s.signals, s.wins, s.halves, s.losses, s.open].map((n, i) => <td key={i} className={CELL}>{n}</td>)}
                  <td className={CELL}>{percent(s.win_rate)}</td>
                  <td className={cn(CELL, tone(s.average))}>{rText(s.average)}</td>
                  <td className={cn(CELL, tone(s.r))}>{rText(closedOf(s) ? s.r : null)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <Columns
            key={by} label="Instruments" upright
            format={by === "r" ? (v) => `${v < 0 ? "−" : ""}${Number(Math.abs(v).toFixed(2))}R` : undefined}
            columns={rows.map((s): Column => ({
              id: s.name, label: s.name, text: say(s), tip: () => <StatTip stat={s} />, onOpen: () => onInstrument(s.name),
              parts: by === "r" ? [{ value: s.r, colour: signed(s.r) }] : PARTS.map(({ key, colour }) => ({ value: s[key], colour })),
            }))}
          />
          {by === "signals" && <Key items={[...PARTS]} />}
        </>
      )}
    </Panel>
  );
}

function Sessions({ found: { sessions } }: { found: Results }) {
  const most = sessions.toSorted((a, b) => b.signals - a.signals)[0]!;
  const often = sessions.filter((s) => s.per_market !== null).toSorted((a, b) => b.per_market! - a.per_market!)[0];
  const perDay = (v: number | null) => (v === null ? "–" : v.toFixed(2));
  const chart = (title: string, value: (s: Results["sessions"][number]) => number | null, text: (v: number | null) => string) => (
    <div>
      <h3 className="mb-1 text-muted-foreground">{title}</h3>
      <Bars
        narrow label={title}
        bars={sessions.map((s): Bar => ({
          id: s.key, name: s.name, value: value(s), written: text(value(s)), colour: `var(--${s.key})`, text: say(s),
          tip: () => <StatTip stat={s} extra={<p className="mt-1">{perDay(s.per_market)} <span className="text-muted-foreground">signals of one instrument on one day</span></p>} />,
        }))}
      />
    </div>
  );
  return (
    <Panel
      title="Asia, London and New York"
      about={<>{most.name} has the most signals: {count(most.signals)}. It watches {most.markets} {most.markets === 1 ? "instrument" : "instruments"}{sessions.filter((s) => s !== most).map((s) => `, ${s.name} ${s.markets}`)}.{often && often.key !== most.key && ` For each instrument on a day, ${often.name} gives the most.`}</>}
    >
      <div className="grid gap-x-10 gap-y-4 md:grid-cols-2 2xl:grid-cols-4">
        {chart("Signals", (s) => s.signals, (v) => count(v ?? 0))}
        {chart("Signals of one instrument on one day", (s) => s.per_market, perDay)}
        {chart("Win rate", (s) => s.win_rate, (v) => percent(v, 1))}
        {chart("Average of a trade", (s) => s.average, rText)}
      </div>
    </Panel>
  );
}

function Rankings({ found: { instruments }, onInstrument }: { found: Results; onInstrument: (symbol: string) => void }) {
  const closed = instruments.filter(closedOf);
  const list = (title: string, about: string, stats: Stat[], value: (s: Stat) => number, text: (v: number) => string, colour: string, none: string) => (
    <Panel title={title} about={about}>
      {!stats.length ? <p className="text-muted-foreground">{none}</p> : (
        <Bars
          narrow label={title}
          bars={stats.slice(0, TOP).map((s): Bar => ({ id: s.name, name: s.name, value: value(s), written: text(value(s)), colour, text: say(s), tip: () => <StatTip stat={s} />, onOpen: () => onInstrument(s.name) }))}
        />
      )}
    </Panel>
  );
  return (
    <div className="grid gap-2 lg:grid-cols-3">
      {list("Earned the most R", `The ${TOP} best instruments.`, closed.filter((s) => s.r > 0).toSorted((a, b) => b.r - a.r), (s) => s.r, rText, WIN, "None is above zero.")}
      {list("Most often won below 1.5R", "Trades that made 1R and whose rest was closed near the entry, and shares that closed with a profit at the end of the day.", closed.filter((s) => s.halves).toSorted((a, b) => b.halves - a.halves || b.halves / closedOf(b) - a.halves / closedOf(a)), (s) => s.halves, count, HALF, "None yet.")}
      {list("Lost the most R", `The ${TOP} worst instruments.`, closed.filter((s) => s.r < 0).toSorted((a, b) => a.r - b.r), (s) => -s.r, (v) => rText(-v), LOSS, "None is below zero.")}
    </div>
  );
}

function Growth({ found: { curve, sessions }, timezone }: { found: Results; timezone: string }) {
  const { times, tracks } = useMemo(() => ({
    times: curve.map((p) => p[0]),
    tracks: [
      ...SESSION_KEYS.map((key, n) => ({ name: SESSIONS[key].name, colour: `var(--${key})`, values: curve.map((p) => p[n + 2]!) })).filter((_, n) => sessions[n]!.signals),
      { name: "All", colour: "var(--foreground)", values: curve.map((p) => p[1]), wide: true },
    ].toReversed(),
  }), [curve, sessions]);
  const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
  const long = times.length > 1 && times.at(-1)! - times[0]! > 6 * 86400;
  return (
    <Panel title="All results added up" about="The sum in R after each closed trade, as if every signal was traded with the same risk. No account could hold that many at once.">
      {!times.length ? <p className="text-muted-foreground">No trade is closed yet.</p> : (
        <>
          <Curves label="All results added up" {...{ times, tracks }} format={rText} timeText={(s) => formatShort(iso(s), timezone)} axisText={(s) => (long ? dayText(iso(s).slice(0, 10)) : formatShort(iso(s), timezone))} />
          <Key items={tracks} />
        </>
      )}
    </Panel>
  );
}

function Spread({ found: { spread, total } }: { found: Results }) {
  const closed = closedOf(total);
  const r = (v: number) => `${v < 0 ? "−" : ""}${Math.abs(v)}`;
  if (!spread.length) return <p className="text-muted-foreground">No trade is closed yet.</p>;
  return (
    <>
      <Columns
        label="How much each trade made"
        columns={spread.map(({ start, end, count: n }) => {
          const text = `${r(start)}R to ${r(end)}R`;
          const part = percent(closed ? n / closed : null, 1);
          return {
            id: `${start}`, label: r(start), text: `${text}: ${n} trades, ${part}`, cap: n ? count(n) : undefined,
            parts: [{ value: n, colour: start < 0 ? LOSS : WIN }],
            tip: () => <><p className="text-muted-foreground">{text}</p><p><span className="font-semibold">{count(n)}</span> trades · {part}</p></>,
          };
        })}
      />
      <p className="text-center text-xs text-muted-foreground">R, from this value to the next</p>
    </>
  );
}

function Groups({ title, about, stats, measure, usual }: { title: string; about?: string; stats: Stat[]; measure: Measure; usual: number | null }) {
  const { of, text, colour } = MEASURES[measure];
  return (
    <Panel title={title} about={about}>
      {!stats.length ? <p className="text-muted-foreground">Nothing yet.</p> : (
        <Bars
          label={title} mark={usual}
          bars={stats.map((s): Bar => {
            const value = of(s);
            return { id: s.name, name: s.name, value, written: text(value), colour: colour(value ?? 0), faint: closedOf(s) < FEW, text: say(s), tip: () => <StatTip stat={s} /> };
          })}
        />
      )}
    </Panel>
  );
}

function Standings({ title, rows }: { title: string; rows: Standing[] }) {
  return (
    <Panel title={title} about={`Groups from above with at least ${FEW} closed trades. They overlap, and the best of many is partly luck.`}>
      {!rows.length ? <p className="text-muted-foreground">None.</p> : (
        <table className="w-full">
          <tbody>
            {rows.map((g) => (
              <tr key={`${g.about} ${g.name}`} className="border-t border-border/60 first:border-0">
                <td className="py-1.5"><span className="font-semibold">{g.name}</span> <span className="text-muted-foreground">{g.about}</span></td>
                <td className="py-1.5 text-right text-muted-foreground">{count(g.closed)} closed</td>
                <td className="py-1.5 pl-4 text-right">{percent(g.win_rate)} won</td>
                <td className={cn("py-1.5 pl-4 text-right font-semibold", tone(g.average))}>{rText(g.average)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
