import { useMemo, useState } from "react";
import { type Line, LineChart } from "@/components/LineChart";
import { Shapes } from "@/components/Shapes";
import { Select } from "@/components/ui/input";
import { api, type Instrument } from "@/lib/api";
import { type Impact, MONTHS, type Relations as RelationsData, type Season, useLoaded, type Words } from "@/lib/macro";
import { formatPercent } from "@/lib/quotes";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say, Segments } from "./parts";

const PARTS = [
  { id: "together", name: "Move together" },
  { id: "impact", name: "After results" },
  { id: "season", name: "Months" },
] as const;
type PartId = (typeof PARTS)[number]["id"];

const short = (symbol: string) => symbol.split(".")[0]!;

export function Relations({ version, instruments }: { version: number | undefined; instruments: Instrument[] }) {
  const [part, setPart] = useState<PartId>("together");
  return (
    <div className="surface space-y-4 p-4">
      <Segments label="What to compare" choices={[...PARTS]} value={part} onChange={setPart} />
      {part === "together" ? <Together version={version} /> : part === "impact" ? <AfterResults version={version} /> : <Months instruments={instruments} />}
    </div>
  );
}

const Waiting = ({ error, children }: { error: string; children: string }) =>
  error ? <p role="alert" className="text-destructive">{error}</p> : (
    <div className="space-y-3">
      <p className="text-muted-foreground">{children}</p>
      <Shapes count={5} />
    </div>
  );

// ----------------------------------------------------------------- correlations
const TOGETHER: Words = {
  english:
    "100 means that two markets always moved the same way on the same day, −100 always the other way, and near 0 there was no connection. " +
    "If you hold two markets with a high number, it is nearly the same trade twice. Such connections change: a frame marks pairs where the last 20 days " +
    "are very different from the last year. Click a number to see its past.",
  urdu:
    "100 کا مطلب ہے کہ دونوں markets ہمیشہ ایک ہی دن ایک ہی طرف چلیں، −100 کا مطلب ہمیشہ الٹی طرف، اور 0 کے قریب کوئی تعلق نہیں۔ " +
    "اگر آپ ایسی دو چیزوں میں trade کریں جن کا عدد زیادہ ہو تو یہ تقریباً ایک ہی trade دو بار ہے۔ یہ تعلق بدلتے رہتے ہیں: " +
    "جن کے گرد خانہ بنا ہے ان کے پچھلے 20 دن پورے سال سے بہت مختلف ہیں۔ کسی عدد پر click کریں تو اس کا ماضی نظر آئے گا۔",
};

function Together({ version }: { version: number | undefined }) {
  const { data, error } = useLoaded(`${version}`, api.macroRelations);
  const [window, setWindow] = useState(1);
  const [pair, setPair] = useState<[string, string] | null>(null);
  if (!data) return <Waiting error={error}>Comparing the prices.</Waiting>;
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <Segments label="Days" value={window} onChange={setWindow} choices={data.windows.map((days, n) => ({ id: n, name: `${days} days` }))} />
        <span className="flex items-center gap-2 text-muted-foreground"><span aria-hidden className="size-3 bg-second" /> Same way</span>
        <span className="flex items-center gap-2 text-muted-foreground"><span aria-hidden className="size-3 bg-primary" /> Other way</span>
        <span className="flex items-center gap-2 text-muted-foreground"><span aria-hidden className="size-3 border border-foreground" /> Changed lately</span>
      </div>
      <Matrix data={data} window={window} pair={pair} onPair={setPair} />
      {pair && <Past key={pair.join(" ")} pair={pair} names={data.names} version={version} onClose={() => setPair(null)} />}
      <Say words={TOGETHER} />
    </>
  );
}

function Matrix({ data, window, pair, onPair }: { data: RelationsData; window: number; pair: [string, string] | null; onPair: (pair: [string, string]) => void }) {
  const found = useMemo(() => new Map(data.pairs.flatMap((p) => [[`${p.a} ${p.b}`, p], [`${p.b} ${p.a}`, p]] as const)), [data]);
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-center">
        <thead>
          <tr>
            <td />
            {data.names.map((n) => <th key={n.id} className="h-24 w-9 min-w-9 align-bottom font-normal"><span className="inline-block rotate-180 whitespace-nowrap [writing-mode:vertical-rl]">{n.name}</span></th>)}
          </tr>
        </thead>
        <tbody>
          {data.names.map((row) => (
            <tr key={row.id}>
              <th scope="row" className="pr-2 text-left font-normal whitespace-nowrap">{row.name}</th>
              {data.names.map((column) => {
                const p = found.get(`${row.id} ${column.id}`);
                const value = p?.values[window] ?? null;
                if (!p || value === null) return <td key={column.id} className="h-8 text-border">{p ? "·" : ""}</td>;
                const open = pair?.includes(row.id) && pair.includes(column.id);
                const number = Math.round(value * 100);
                return (
                  <td key={column.id} className="p-0">
                    <button
                      type="button"
                      aria-label={`${row.name} and ${column.name}: ${number}`}
                      title={`${row.name} and ${column.name}: ${data.windows.map((d, n) => `${d} days ${p.values[n] === null ? "–" : Math.round(p.values[n]! * 100)}`).join(", ")}`}
                      onClick={() => onPair([row.id, column.id])}
                      className={cn("relative h-8 w-9 rounded-none hover:outline hover:outline-primary", p.changed && "border border-foreground", open && "outline-2 outline-primary")}
                    >
                      <span aria-hidden className={cn("absolute inset-0", value > 0 ? "bg-second" : "bg-primary")} style={{ opacity: Math.abs(value) * 0.6 }} />
                      <span className="relative">{number < 0 ? `−${-number}` : number}</span>
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Past({ pair: [a, b], names, version, onClose }: { pair: [string, string]; names: RelationsData["names"]; version: number | undefined; onClose: () => void }) {
  const { data, error } = useLoaded(`${a} ${b} ${version}`, () => api.macroRelation(a, b));
  const name = (id: string) => names.find((n) => n.id === id)?.name ?? id;
  const lines: Line[] = useMemo(
    () => [{ name: "Correlation of the 60 days before", stroke: "stroke-primary", fill: "fill-primary", parts: [data?.map(([day, v]) => [day, v * 100]) ?? []], format: (v) => `${v < 0 ? "−" : ""}${Math.abs(Math.round(v))}` }],
    [data],
  );
  return (
    <section aria-label={`${name(a)} and ${name(b)}`} className="tile max-w-5xl">
      <div className="mb-1 flex items-baseline justify-between">
        <h2 className="font-semibold">{name(a)} and {name(b)}, over 60 days each</h2>
        <button type="button" onClick={onClose} className="underline underline-offset-4 hover:text-primary">Close</button>
      </div>
      {data ? <LineChart label={`Correlation of ${name(a)} and ${name(b)}`} lines={lines} height={200} range={[-100, 100]} mark={0} /> : <Waiting error={error}>Loading.</Waiting>}
    </section>
  );
}

// -------------------------------------------------------------- after a release
const IMPACT: Words = {
  english:
    "What prices did in the hour after an American result, on average, when it was above the forecast. After a result below it, the opposite is counted. " +
    "Pale numbers can be luck: a coin would often give the same. Even of the strong ones, about one in twenty is luck. The 15-minute prices of IC Markets " +
    "begin in March 2023, so there are only 30 to 45 monthly results.",
  urdu:
    "جب امریکہ کا کوئی نتیجہ forecast سے زیادہ آیا تو اگلے ایک گھنٹے میں قیمت اوسطاً کتنی ہلی۔ نتیجہ کم آیا ہو تو اس کا الٹ گنا گیا ہے۔ " +
    "ہلکے رنگ والے عدد محض اتفاق ہو سکتے ہیں، سکہ اچھالنے سے بھی اکثر یہی نکلتا۔ گہرے رنگ والوں میں سے بھی تقریباً بیس میں سے ایک اتفاق ہوتا ہے۔ " +
    "IC Markets کی 15 منٹ والی قیمتیں مارچ 2023 سے ہیں، اس لیے ماہانہ نتائج صرف 30 سے 45 ہیں۔",
};

function AfterResults({ version }: { version: number | undefined }) {
  const { data, error } = useLoaded(`${version}`, api.macroImpacts);
  const [open, setOpen] = useState<Impact | null>(null);
  if (!data) return <Waiting error={error}>Measuring the moves after each result.</Waiting>;
  if (!data.found.length) return <p>There are no results and prices to compare yet.</p>;
  const largest = (i: Impact) => Math.min(1, Math.abs(i.average) / (i.usual || i.typical || 1));
  return (
    <>
      <div className="overflow-x-auto">
        <table className="border-separate border-spacing-0.5 text-right">
          <thead>
            <tr>
              <th className={cn(HEAD, "pl-0 text-left")}>Result above forecast</th>
              {data.symbols.map((s) => <th key={s} className="px-2 font-normal">{short(s)}</th>)}
            </tr>
          </thead>
          <tbody>
            {data.releases.map((release) => (
              <tr key={release}>
                <th scope="row" className="pr-4 text-left font-normal whitespace-nowrap">{release}</th>
                {data.symbols.map((symbol) => {
                  const i = data.found.find((x) => x.symbol === symbol && x.release === release);
                  if (!i) return <td key={symbol} className="px-2 text-border">·</td>;
                  return (
                    <td key={symbol} className="p-0">
                      <button
                        type="button"
                        aria-pressed={i === open}
                        onClick={() => setOpen(i)}
                        className={cn("relative h-8 w-full rounded-none px-2 hover:outline hover:outline-primary", i.chance ? "text-muted-foreground opacity-60" : "font-semibold", i === open && "outline-2 outline-primary")}
                      >
                        {!i.chance && <span aria-hidden className={cn("absolute inset-0", i.average > 0 ? "bg-positive" : "bg-destructive")} style={{ opacity: 0.15 + largest(i) * 0.4 }} />}
                        <span className="relative">{formatPercent(i.average)}</span>
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p role="status" className="min-h-10 max-w-[90ch]">
        {open ? (
          <>
            <span className="font-semibold">{short(open.symbol)} after {open.release}:</span>{" "}
            {open.average > 0 ? "up" : "down"} in {open.average > 0 ? open.up : open.count - open.up} of {open.count} cases, seen as a result above the forecast.
            The usual size of the move was {open.typical.toFixed(2)}%{open.usual !== null && `, against ${open.usual.toFixed(2)}% in the same hour of other days`}.
            {open.chance && " This can be luck."}
          </>
        ) : <span className="text-muted-foreground">Click a number to see how often it was so.</span>}
      </p>
      <Say words={IMPACT} />
    </>
  );
}

// ---------------------------------------------------------------------- months
const SEASON: Words = {
  english:
    "What this market did in each month of the year, on average. Pale bars can be luck. Such habits are weak: use them only as a small extra reason, never alone. " +
    "Some months rose only because of one or two extreme years, so look at how many years went up as well.",
  urdu:
    "یہ market سال کے ہر مہینے میں اوسطاً کتنی بڑھی یا گری۔ ہلکے رنگ والے مہینے محض اتفاق ہو سکتے ہیں۔ ایسی عادتیں کمزور ہوتی ہیں: " +
    "انہیں صرف ایک چھوٹی اضافی وجہ سمجھیں، اکیلی وجہ کبھی نہیں۔ کچھ مہینے صرف ایک دو غیر معمولی سالوں کی وجہ سے اوپر نظر آتے ہیں، اس لیے یہ بھی دیکھیں کہ کتنے سال اوپر گئے۔",
};
const TALL = 90;

function Months({ instruments }: { instruments: Instrument[] }) {
  const [symbol, setSymbol] = useState(instruments[0]?.symbol ?? "GOLD");
  const { data, error } = useLoaded(symbol, () => api.macroSeason(symbol));
  const most = Math.max(...(data?.months.map((m) => Math.abs(m.average)) ?? [1]), 0.01);
  const month = new Date().getMonth() + 1;
  return (
    <>
      <Select aria-label="Instrument" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-44">
        {instruments.map((i) => <option key={i.symbol} value={i.symbol}>{i.symbol}</option>)}
      </Select>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {data && (
        <>
          <p>
            {data.symbol} since {data.first}, from {data.source}.
            {data.now !== null && <> This month until now: <span className="font-semibold">{formatPercent(data.now)}</span>.</>}
            {data.source.includes("futures") && <span className="text-muted-foreground"> The change from one contract to the next is included, which matters most for oil and gas.</span>}
          </p>
          <div className="overflow-x-auto">
            <table className="text-center">
              <thead><tr><td />{data.months.map((m) => <th key={m.month} className={cn("w-24 min-w-22 py-1 font-normal", m.month === month && "font-semibold text-primary")}>{MONTHS[m.month - 1]}</th>)}</tr></thead>
              <tbody>
                <tr aria-hidden>
                  <td />
                  {data.months.map((m) => {
                    const size = (Math.abs(m.average) / most) * TALL;
                    return (
                      <td key={m.month} className="p-0">
                        <div className="relative mx-1.5" style={{ height: TALL * 2 }}>
                          <div className="absolute inset-x-0 top-1/2 h-px bg-border" />
                          <div
                            className={cn("absolute inset-x-1", m.average > 0 ? "bg-positive" : "bg-destructive", m.chance && "opacity-35")}
                            style={m.average > 0 ? { bottom: "50%", height: size } : { top: "50%", height: size }}
                          />
                        </div>
                      </td>
                    );
                  })}
                </tr>
                {([
                  ["Average", (m) => formatPercent(m.average)],
                  ["Middle year", (m) => formatPercent(m.middle)],
                  ["Years up", (m) => `${m.up} of ${m.count}`],
                ] as [string, (m: Season["months"][number]) => string][]).map(([name, show]) => (
                  <tr key={name} className="border-t">
                    <th scope="row" className={cn(HEAD, "pl-0 text-left")}>{name}</th>
                    {data.months.map((m) => <td key={m.month} className={cn(CELL, "px-1", m.chance && "text-muted-foreground")}>{show(m)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <Say words={SEASON} />
    </>
  );
}

