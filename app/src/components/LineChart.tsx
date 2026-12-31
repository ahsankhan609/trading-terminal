import { type KeyboardEvent, type PointerEvent, useLayoutEffect, useMemo, useRef, useState } from "react";
import { dayText, type Point } from "@/lib/macro";
import { cn } from "@/lib/utils";

const DAY = 86400_000;
const [TOP, BOTTOM] = [12, 26];
const LETTER = 8; // pixels, of the labels on the axes

export type Line = {
  name: string;
  /** A Tailwind class with the colour of the line, such as "stroke-primary". */
  stroke: string;
  fill: string;
  /** More than one when the source changes. They are not joined. */
  parts: Point[][];
  format: (value: number) => string;
  /** Another scale, written on the left. */
  left?: boolean;
  /** Up is down. */
  turned?: boolean;
  steps?: boolean;
};

type Props = {
  lines: Line[];
  label: string;
  height?: number;
  /** Days since when to draw; the whole past without it. */
  since?: string;
  /** Grey areas, such as recessions. */
  bands?: [string, string][];
  mark?: number | null;
  daily?: boolean;
  range?: [number, number];
};

type Drawn = { at: number; value: number }[];

const timeOf = (day: string) => Date.parse(day);

/** Round values between two others, for an axis. */
export function nice(low: number, high: number, most: number) {
  const rough = (high - low) / most || 1;
  const size = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * size).find((s) => s >= rough)!;
  const found = [];
  for (let n = Math.ceil(low / step - 1e-9); n * step <= high + step * 1e-9; n++) found.push(n * step);
  return found;
}

function datesBetween(from: number, to: number, most: number) {
  const months = (to - from) / DAY / 30.4;
  const step = [1, 2, 3, 6, 12, 24, 60, 120, 240].find((s) => months / s <= most) ?? 240;
  const start = new Date(from);
  const found: { at: number; text: string }[] = [];
  for (let n = Math.ceil((start.getUTCFullYear() * 12 + start.getUTCMonth()) / step) * step; ; n += step) {
    const at = Date.UTC(Math.floor(n / 12), n % 12, 1);
    if (at > to) return found;
    const text = step >= 12 ? String(Math.floor(n / 12)) : dayText(new Date(at).toISOString(), false);
    if (at >= from) found.push({ at, text });
  }
}

/** The lowest and highest point of each pixel is enough: more cannot be seen. */
function thinned(points: Drawn, x: (at: number) => number): Drawn {
  if (points.length < 2000) return points;
  const found: Drawn = [];
  let [low, high, column] = [points[0]!, points[0]!, Math.round(x(points[0]!.at))];
  const add = () => found.push(...(low.at < high.at ? [low, high] : low === high ? [low] : [high, low]));
  for (const p of points) {
    const at = Math.round(x(p.at));
    if (at !== column) {
      add();
      [low, high, column] = [p, p, at];
    }
    if (p.value < low.value) low = p;
    if (p.value > high.value) high = p;
  }
  add();
  return found;
}

/** The last one that is not after a time. */
function lastBefore(points: Drawn, at: number) {
  let [from, to] = [0, points.length];
  while (from < to) {
    const middle = (from + to) >> 1;
    if (points[middle]!.at <= at) from = middle + 1;
    else to = middle;
  }
  return points[from - 1];
}

/** Lines over time with a cross that tells the values. The first line decides on which days. */
export function LineChart({ lines, label, height = 300, since, bands = [], mark = null, daily = true, range }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const drawn = useMemo(() => {
    const start = since ? timeOf(since) : -Infinity;
    return lines.map((line) => ({
      line,
      parts: line.parts.map((part) => part.map(([day, value]) => ({ at: timeOf(day), value })).filter((p) => p.at >= start)).filter((p) => p.length),
    }));
  }, [lines, since]);
  const main = drawn[0]?.parts.flat().toSorted((a, b) => a.at - b.at) ?? [];
  if (!main.length) return <div ref={box} className="py-8 text-center text-muted-foreground">There are no values for this time yet.</div>;

  // A second line, such as a price, is only drawn for the days of the first one.
  const [from, to] = [main[0]!.at, Math.max(main.at(-1)!.at, main[0]!.at + DAY)];
  const shown = drawn.map(({ line, parts }) => ({ line, parts: parts.map((p) => p.filter((q) => q.at >= from && q.at <= to + 7 * DAY)).filter((p) => p.length) }));

  function scaleOf(left: boolean) {
    const own = shown.filter(({ line }) => Boolean(line.left) === left);
    let [low, high] = range && !left ? range : [Infinity, -Infinity];
    if (!range || left) for (const { parts } of own) for (const part of parts) for (const { value } of part) [low, high] = [Math.min(low, value), Math.max(high, value)];
    if (!Number.isFinite(low)) return null;
    if (mark !== null && !left) [low, high] = [Math.min(low, mark), Math.max(high, mark)];
    const room = range && !left ? 0 : (high - low || Math.abs(high) || 1) * 0.06;
    [low, high] = [low - room, high + room];
    const turned = own.some(({ line }) => line.turned);
    const share = (value: number) => (turned ? value - low : high - value) / (high - low);
    const ticks = nice(low, high, Math.max(2, Math.floor((height - TOP - BOTTOM) / 44)));
    const format = own[0]!.line.format;
    return { y: (value: number) => TOP + (height - TOP - BOTTOM) * share(value), ticks, format, room: Math.max(...ticks.map((t) => format(t).length)) * LETTER + 14 };
  }
  const [right, left] = [scaleOf(false), scaleOf(true)];
  const [start, end] = [left ? left.room : 8, width - (right?.room ?? 8)];
  const x = (time: number) => start + ((end - start) * (time - from)) / (to - from);
  const chosen = at === null ? null : main[Math.min(at, main.length - 1)]!;

  function point(event: PointerEvent) {
    const time = from + ((event.clientX - box.current!.getBoundingClientRect().left - start) / (end - start)) * (to - from);
    const n = main.indexOf(lastBefore(main, time) ?? main[0]!);
    const after = main[n + 1];
    setAt(after && after.at - time < time - main[n]!.at ? n + 1 : n);
  }

  function key(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -20, PageDown: 20 }[event.key];
    if (!step) return;
    event.preventDefault();
    setAt((n) => Math.min(main.length - 1, Math.max(0, (n ?? main.length - 1) + (n === null ? 0 : step))));
  }

  const path = (points: Drawn, y: (value: number) => number, steps?: boolean) =>
    thinned(points, x).map((p, n) => `${n ? (steps ? `H${x(p.at).toFixed(1)}V` : `L${x(p.at).toFixed(1)} `) : `M${x(p.at).toFixed(1)} `}${y(p.value).toFixed(1)}`).join("");

  return (
    <div
      ref={box}
      tabIndex={0}
      role="group"
      aria-label={`${label}. The arrow keys go through the values`}
      onPointerMove={point}
      onPointerLeave={() => setAt(null)}
      onBlur={() => setAt(null)}
      onKeyDown={key}
      className="relative"
      style={{ height }}
    >
      {width > 0 && (
        <svg width={width} height={height} aria-hidden className="block">
          {bands.map(([a, b]) => [Math.max(from, timeOf(a)), Math.min(to, timeOf(b) + 30 * DAY)] as const).filter(([a, b]) => b > a).map(([a, b]) => (
            <rect key={a} x={x(a)} y={TOP} width={Math.max(1, x(b) - x(a))} height={height - TOP - BOTTOM} className="fill-muted" />
          ))}
          {right?.ticks.map((tick) => (
            <g key={tick}>
              <line x1={start} x2={end} y1={right.y(tick)} y2={right.y(tick)} className="stroke-border" strokeWidth="0.5" />
              <text x={end + 8} y={right.y(tick) + 4} className={cn("text-xs", left ? lines.find((l) => !l.left)!.fill : "fill-muted-foreground")}>{right.format(tick)}</text>
            </g>
          ))}
          {left?.ticks.map((tick) => (
            <text key={tick} x={start - 8} y={left.y(tick) + 4} textAnchor="end" className={cn("text-xs", lines.find((l) => l.left)!.fill)}>{left.format(tick)}</text>
          ))}
          {datesBetween(from, to, Math.max(2, Math.floor((end - start) / 90))).map(({ at: time, text }) => (
            <text key={time} x={x(time)} y={height - 7} textAnchor={x(time) < start + 30 ? "start" : x(time) > end - 30 ? "end" : "middle"} className="fill-muted-foreground text-xs">{text}</text>
          ))}
          <line x1={start} x2={end} y1={height - BOTTOM} y2={height - BOTTOM} className="stroke-border" />
          {mark !== null && right && <line x1={start} x2={end} y1={right.y(mark)} y2={right.y(mark)} strokeDasharray="4 4" className="stroke-muted-foreground" />}
          {chosen && <line x1={x(chosen.at)} x2={x(chosen.at)} y1={TOP} y2={height - BOTTOM} className="stroke-input" />}
          {shown.toReversed().map(({ line, parts }) => {
            const y = (line.left ? left : right)!.y;
            return parts.map((part, n) => (
              <path key={`${line.name}${n}`} d={path(part, y, line.steps)} fill="none" strokeWidth={line.left ? 1.25 : 1.75} strokeLinejoin="round" className={line.stroke} />
            ));
          })}
          {chosen && shown.map(({ line, parts }) => {
            const value = parts.map((p) => lastBefore(p, chosen.at)).filter((p) => p).toSorted((a, b) => b!.at - a!.at)[0];
            return value && <circle key={line.name} cx={x(chosen.at)} cy={(line.left ? left : right)!.y(value.value)} r="4" strokeWidth="2" className={cn("stroke-card", line.fill)} />;
          })}
        </svg>
      )}
      {chosen && (
        <div
          role="status"
          className="pointer-events-none absolute top-1 z-10 rounded-lg border border-input bg-popover px-3 py-1.5 whitespace-nowrap shadow-float"
          style={x(chosen.at) < (start + end) / 2 ? { left: x(chosen.at) + 12 } : { right: width - x(chosen.at) + 12 }}
        >
          <p className="text-muted-foreground">{dayText(new Date(chosen.at).toISOString().slice(0, 10), daily)}</p>
          {shown.map(({ line, parts }) => {
            const value = parts.map((p) => lastBefore(p, chosen.at)).filter((p) => p).toSorted((a, b) => b!.at - a!.at)[0];
            return value && (
              <p key={line.name} className="flex items-center gap-2">
                <svg width="10" height="10" aria-hidden><circle cx="5" cy="5" r="4" className={line.fill} /></svg>
                <span className="font-semibold">{line.format(value.value)}</span> {line.name}
              </p>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** What each colour is. */
export function Legend({ lines }: { lines: Line[] }) {
  return (
    <p className="flex flex-wrap gap-x-5">
      {lines.map((line) => (
        <span key={line.name} className="flex items-center gap-2 text-muted-foreground">
          <svg width="18" height="10" aria-hidden><path d="M0 5h18" className={line.stroke} strokeWidth="2" /></svg>
          {line.name}{line.turned && ", upside down"}
        </span>
      ))}
    </p>
  );
}
