import { useMemo } from "react";
import { Explain } from "@/components/AnalystReport";
import { Legend, type Line, LineChart } from "@/components/LineChart";
import { useNow } from "@/lib/news";
import { changeText, dayText, type Fed as FedData, type Meeting, percentText, valueText, type Words } from "@/lib/macro";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say } from "./parts";

const ABOUT: Words = {
  english:
    "Fed funds futures are bets on the Fed’s rate. From their prices one can work out how likely traders think each decision is. " +
    "Prices usually move most when the Fed surprises them, not when it does what they expect. The chances change each day.",
  urdu:
    "Fed funds futures میں traders یہ شرط لگاتے ہیں کہ Fed کی شرح سود کتنی ہوگی۔ ان کی قیمتوں سے حساب لگایا جاتا ہے کہ ہر فیصلے کا امکان کتنا ہے۔ " +
    "جب Fed توقع کے مطابق فیصلہ کرے تو قیمتیں کم ہلتی ہیں، اور جب وہ حیران کر دے تو سب سے زیادہ ہلتی ہیں۔ یہ امکانات روز بدلتے ہیں۔",
};

const SIDES = [
  { id: "lower", name: "Lower", bar: "bg-second", stroke: "stroke-second", fill: "fill-second" },
  { id: "same", name: "Same as now", bar: "bg-muted-foreground", stroke: "stroke-muted-foreground", fill: "fill-muted-foreground" },
  { id: "higher", name: "Higher", bar: "bg-primary", stroke: "stroke-primary", fill: "fill-primary" },
] as const;

/** The three chances as one bar, with their numbers. */
export function Chances({ meeting }: { meeting: Meeting }) {
  return (
    <div>
      <div aria-hidden className="flex h-3 gap-0.5">
        {SIDES.map(({ id, bar }) => meeting[id] >= 0.005 && <span key={id} className={bar} style={{ flexGrow: meeting[id], flexBasis: 0 }} />)}
      </div>
      <p className="mt-1.5 flex flex-wrap gap-x-5">
        {SIDES.map(({ id, name, bar }) => (
          <span key={id} className="flex items-center gap-2">
            <span aria-hidden className={cn("size-2", bar)} />
            {name} <span className="font-semibold">{percentText(meeting[id])}</span>
          </span>
        ))}
      </p>
    </div>
  );
}

export const rangeText = (low: number, high: number) => `${low.toFixed(2)}–${high.toFixed(2)}%`;

export function Fed({ fed }: { fed: FedData }) {
  const now = useNow(60_000);
  const next = fed.meetings[0];
  const lines: Line[] = useMemo(
    () => SIDES.map(({ id, name, stroke, fill }) => ({
      name, stroke, fill, format: (v) => `${Math.round(v)}%`, parts: [fed.past.map((m) => [m.day, m[id] * 100])],
    })),
    [fed],
  );
  const ranges = [...new Map(fed.meetings.flatMap((m) => m.chances).map((c) => [c.low.toFixed(2), c])).values()].toSorted((a, b) => a.low - b.low);
  if (!next) return <p className="surface p-4">There are no prices of futures for the coming meetings.</p>;
  const days = Math.max(0, Math.ceil((Date.parse(next.day) - now) / 86400_000));
  return (
    <div className="space-y-2">
      <section className="surface p-4">
        <div className="flex items-start justify-between gap-3">
          <h2 className="font-semibold">
            Next decision: {dayText(next.day)}, in {days} {days === 1 ? "day" : "days"}
          </h2>
          <Explain topic="fed" title="The Fed and its next decisions">Explain this</Explain>
        </div>
        <p className="mb-3 text-muted-foreground">
          The rate is {rangeText(fed.low, fed.high)} now. Chances from futures of {dayText(fed.day)}.
        </p>
        <div className="max-w-3xl"><Chances meeting={next} /></div>
        <Say words={ABOUT} className="mt-4" />
      </section>

      <section className="surface p-4">
        <h2 className="mb-2 font-semibold">How the chances for {dayText(next.day)} changed</h2>
        <Legend lines={lines} />
        <LineChart label="Chances for the next meeting" lines={lines} height={220} range={[0, 100]} />
      </section>

      <section className="surface p-4">
        <h2 className="mb-2 font-semibold">All meetings with prices</h2>
        <div className="overflow-x-auto">
          <table className="text-right">
            <thead>
              <tr>
                <th className={cn(HEAD, "pl-0 text-left")}>Meeting</th>
                <th className={HEAD}>Expected rate</th>
                <th className={HEAD}>Change at it</th>
                {ranges.map((r) => (
                  <th key={r.low} className={cn(HEAD, Math.abs(r.low - fed.low) < 0.01 && "font-semibold text-foreground")}>
                    {rangeText(r.low, r.high)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {fed.meetings.map((m) => (
                <tr key={m.day} className="border-t">
                  <th scope="row" className={cn(CELL, "pl-0 text-left font-normal")}>{dayText(m.day)}</th>
                  <td className={CELL}>{valueText(m.rate, "%", 2)}</td>
                  <td className={CELL}>{changeText(m.change, "%", 2)}</td>
                  {ranges.map((r) => {
                    const chance = m.chances.find((c) => Math.abs(c.low - r.low) < 0.01)?.chance ?? 0;
                    const best = chance > 0 && chance === Math.max(...m.chances.map((c) => c.chance));
                    return (
                      <td key={r.low} className={cn(CELL, "relative", best ? "font-semibold" : "text-muted-foreground")}>
                        <span aria-hidden className="absolute inset-y-0.5 right-0 left-0.5 bg-primary" style={{ opacity: chance * 0.55 }} />
                        <span className="relative">{chance ? percentText(chance) : "·"}</span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-muted-foreground">
          The range of now is in bold at the top. Later meetings have fewer trades, so their chances are less sure.
        </p>
      </section>
    </div>
  );
}
