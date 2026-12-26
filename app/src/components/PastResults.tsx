import { type KeyboardEvent, type PointerEvent, useLayoutEffect, useRef, useState } from "react";
import type { Past } from "@/lib/api";
import { dateOf } from "@/lib/calendar";

const HEIGHT = 150;
const [TOP, RIGHT, BOTTOM, LEFT] = [10, 14, 24, 14];

type Props = { past: Past[]; timezone: string };

/** The last results as a line, each with its forecast as a dash, or the same as a table. */
export function PastResults({ past, timezone }: Props) {
  const [table, setTable] = useState(false);
  return (
    <section aria-label="Past results" className="mt-6">
      <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1">
        <h2 className="font-semibold">Last {past.length} results</h2>
        <span className="flex items-center gap-2 text-muted-foreground">
          <svg width="18" height="10" aria-hidden><path d="M0 5h18" className="stroke-primary" strokeWidth="2" /><circle cx="9" cy="5" r="4" className="fill-primary" /></svg>
          Result
        </span>
        <span className="flex items-center gap-2 text-muted-foreground">
          <svg width="14" height="10" aria-hidden><path d="M0 5h14" className="stroke-foreground" strokeWidth="2" /></svg>
          Forecast
        </span>
        <button type="button" onClick={() => setTable(!table)} className="ml-auto underline underline-offset-4 hover:text-primary">
          {table ? "Show as chart" : "Show as table"}
        </button>
      </div>
      {table ? <Table past={past} timezone={timezone} /> : <Chart past={past} timezone={timezone} />}
    </section>
  );
}

function Table({ past, timezone }: Props) {
  return (
    <table className="mt-2 w-full max-w-lg text-right">
      <thead className="text-muted-foreground">
        <tr><th className="py-1 text-left font-normal">Date</th><th className="font-normal">Result</th><th className="font-normal">Forecast</th></tr>
      </thead>
      <tbody>
        {past.toReversed().map((p) => (
          <tr key={p.at} className="border-t"><td className="py-1 text-left">{dateOf(p.at, timezone)}</td><td>{p.text}</td><td>{p.forecast_text ?? "–"}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

function Chart({ past, timezone }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  const values = past.flatMap((p) => (p.forecast === null ? [p.actual] : [p.actual, p.forecast]));
  const [low, high] = [Math.min(...values), Math.max(...values)];
  const span = high - low || Math.abs(high) || 1;
  const x = (n: number) => LEFT + ((width - LEFT - RIGHT) * (n + 0.5)) / past.length;
  const y = (value: number) => TOP + ((HEIGHT - TOP - BOTTOM) * (high + span * 0.05 - value)) / (span * 1.1);
  const dash = Math.min(8, (width - LEFT - RIGHT) / past.length / 3);
  const shown = at === null ? null : past[at]!;

  function point(event: PointerEvent) {
    const left = event.clientX - box.current!.getBoundingClientRect().left;
    const n = Math.floor(((left - LEFT) / (width - LEFT - RIGHT)) * past.length);
    setAt(Math.min(past.length - 1, Math.max(0, n)));
  }

  function key(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    setAt((n) => Math.min(past.length - 1, Math.max(0, (n ?? past.length - 1) + (n === null ? 0 : step))));
  }

  return (
    <div
      ref={box}
      tabIndex={0}
      role="group"
      aria-label={`Chart of the last ${past.length} results. The arrow keys go through them`}
      onPointerMove={point}
      onPointerLeave={() => setAt(null)}
      onBlur={() => setAt(null)}
      onKeyDown={key}
      className="relative mt-2"
    >
      <svg width="100%" height={HEIGHT} aria-hidden className="block">
        {low < 0 && high > 0 && <line x1={LEFT} x2={width - RIGHT} y1={y(0)} y2={y(0)} className="stroke-border" />}
        <line x1={LEFT} x2={width - RIGHT} y1={HEIGHT - BOTTOM} y2={HEIGHT - BOTTOM} className="stroke-border" />
        {at !== null && <line x1={x(at)} x2={x(at)} y1={TOP} y2={HEIGHT - BOTTOM} className="stroke-input" />}
        <polyline points={past.map((p, n) => `${x(n)},${y(p.actual)}`).join(" ")} fill="none" strokeWidth="2" strokeLinejoin="round" className="stroke-primary" />
        {past.map((p, n) => (
          <g key={p.at}>
            <circle cx={x(n)} cy={y(p.actual)} r={n === at ? 5 : 4} strokeWidth="2" className="fill-primary stroke-background" />
            {p.forecast !== null && <line x1={x(n) - dash} x2={x(n) + dash} y1={y(p.forecast)} y2={y(p.forecast)} strokeWidth="2" className="stroke-foreground" />}
          </g>
        ))}
      </svg>
      <p className="absolute inset-x-3.5 bottom-0 flex justify-between text-muted-foreground">
        <span>{dateOf(past[0]!.at, timezone)}</span><span>{dateOf(past.at(-1)!.at, timezone)}</span>
      </p>
      {shown && (
        <div
          role="status"
          className="pointer-events-none absolute top-0 z-10 rounded-lg border border-input bg-popover px-3 py-1.5 whitespace-nowrap shadow-float"
          style={at! < past.length / 2 ? { left: x(at!) + 12 } : { right: width - x(at!) + 12 }}
        >
          <p className="text-muted-foreground">{dateOf(shown.at, timezone)}</p>
          <p><span className="font-semibold">{shown.text}</span> result</p>
          <p><span className="font-semibold">{shown.forecast_text ?? "–"}</span> forecast</p>
        </div>
      )}
    </div>
  );
}
