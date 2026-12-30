import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { useMemo } from "react";
import { Explain } from "@/components/AnalystReport";
import type { Line } from "@/components/LineChart";
import { api, type Instrument } from "@/lib/api";
import { changeText, dayText, type Figure, type Group, useLoaded, valueText } from "@/lib/macro";
import { cn } from "@/lib/utils";
import { CELL, ChartWithPrice, HEAD, Rank, Say, Spark } from "./parts";

export const GROUPS: { id: Group; name: string }[] = [
  { id: "rates", name: "Interest rates and the dollar" },
  { id: "inflation", name: "Inflation" },
  { id: "jobs", name: "Jobs" },
  { id: "growth", name: "Growth" },
  { id: "stress", name: "Stress in the markets" },
  { id: "money", name: "Money in the system" },
];

type Props = { figures: Figure[]; version: number | undefined; instruments: Instrument[]; open: string; onOpen: (id: string) => void };

/** All key figures, and the one that was clicked over the years. */
export function Figures({ figures, version, instruments, open, onOpen }: Props) {
  const shown = figures.find((f) => f.id === open) ?? figures.find((f) => f.id === "DGS10") ?? figures[0]!;
  return (
    <div className="flex flex-col gap-2 lg:h-full lg:flex-row">
      <div className="surface overflow-x-auto lg:min-h-0 lg:overflow-y-auto lg:w-[34rem] lg:shrink-0">
        <table className="w-full text-right">
          <thead className="sticky top-0 z-10 bg-card">
            <tr>
              <th className={cn(HEAD, "text-left")}>Figure</th>
              <th className={HEAD}>Now</th>
              <th className={HEAD}>Change</th>
              <th className={HEAD} title="How many of 100 values of the last five years were lower">5 years</th>
            </tr>
          </thead>
          {GROUPS.map((group) => (
            <tbody key={group.id}>
              <tr><th colSpan={4} className="border-t bg-muted/40 px-3 py-1.5 text-left font-semibold">{group.name}</th></tr>
              {figures.filter((f) => f.group === group.id).map((f) => (
                <tr key={f.id} className={cn("border-t hover:bg-muted", f.id === shown.id && "bg-selected hover:bg-selected")}>
                  <th scope="row" className="p-0 text-left font-normal">
                    <button type="button" aria-pressed={f.id === shown.id} onClick={() => onOpen(f.id)} className={cn("w-full px-3 py-1.5 text-left", f.id === shown.id && "font-semibold text-primary")}>{f.name}</button>
                  </th>
                  <td className={cn(CELL, "font-semibold")}>{valueText(f.value, f.unit, f.digits)}</td>
                  <td className={CELL} title={f.daily ? "In a month" : "From the one before"}>{changeText(changeOf(f), f.unit, f.digits)}</td>
                  <td className={CELL}><Rank rank={f.rank} /></td>
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
      <Details key={shown.id} figure={shown} version={version} instruments={instruments} />
    </div>
  );
}

/** Daily figures against a month before, and the others against the last one. */
export const changeOf = (f: Figure) => (f.daily ? f.month : f.value === null || f.before === null ? null : f.value - f.before);

function Details({ figure, version, instruments }: { figure: Figure; version: number | undefined; instruments: Instrument[] }) {
  const { data, error } = useLoaded(`${figure.id} ${version}`, () => api.macroFigure(figure.id));
  const line: Line = useMemo(
    () => ({ name: figure.name, stroke: "stroke-primary", fill: "fill-primary", parts: [data?.points ?? []], format: (v) => valueText(v, figure.unit, figure.digits) }),
    [figure, data],
  );
  const facts = [
    { name: "Before", text: valueText(figure.before, figure.unit, figure.digits) },
    ...(figure.week !== null && figure.daily ? [{ name: "In a week", text: changeText(figure.week, figure.unit, figure.digits) }] : []),
    ...(figure.daily ? [{ name: "In a month", text: changeText(figure.month, figure.unit, figure.digits) }] : []),
    { name: "In a year", text: changeText(figure.year, figure.unit, figure.digits) },
  ];
  return (
    <section aria-label={figure.name} className="surface min-w-0 flex-1 p-4 lg:min-h-0 lg:overflow-y-auto">
      <div className="flex items-start justify-between gap-3">
        <h2 className="font-semibold">{figure.name}</h2>
        {figure.value !== null && <Explain topic={`figure/${figure.id}`} title={figure.name}>Explain this figure</Explain>}
      </div>
      <p className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <span className="text-2xl font-semibold text-primary">{valueText(figure.value, figure.unit, figure.digits)}</span>
        {facts.map(({ name, text }) => <span key={name}><span className="text-muted-foreground">{name}</span> {text}</span>)}
      </p>
      {figure.day && (
        <p className="text-muted-foreground">
          {figure.daily ? "Of" : "About"} {dayText(figure.day, figure.daily)}{!figure.daily && figure.released && `, last changed on ${dayText(figure.released)}`}
        </p>
      )}
      <Say words={figure} className="my-3" />
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {data && (
        <ChartWithPrice
          label={figure.name}
          line={line}
          points={data.points}
          instruments={instruments}
          years={figure.daily ? 3 : 10}
          bands={data.recessions}
          mark={figure.mark}
          daily={figure.daily}
        />
      )}
      <p className="mt-1 text-muted-foreground">Grey areas are recessions in the US.{figure.mark !== null && ` The dashed line is at ${valueText(figure.mark, figure.unit, figure.mark % 1 ? 1 : 0)}.`}</p>
    </section>
  );
}

/** Some figures of a group, as they stand in the overview. */
export function FigureRow({ figure, onOpen }: { figure: Figure; onOpen: (id: string) => void }) {
  return (
    <PageLink to={screenPath("macro", `figures/${figure.id}`)} onOpen={() => onOpen(figure.id)} className="grid w-full grid-cols-[1fr_5rem_auto] items-center gap-x-4 px-3 py-1.5 text-left hover:bg-muted">
      <span className="min-w-0 truncate">{figure.name}</span>
      <Spark values={figure.spark} className="h-6 w-20" />
      <span className="w-40 text-right">
        <span className="font-semibold">{valueText(figure.value, figure.unit, figure.digits)}</span>{" "}
        <span className="inline-block w-16 text-muted-foreground" title={figure.daily ? "In a month" : "From the one before"}>{changeText(changeOf(figure), figure.unit === "T$" || figure.unit === "K" || figure.unit === "M" ? "" : figure.unit, figure.digits)}</span>
      </span>
    </PageLink>
  );
}
