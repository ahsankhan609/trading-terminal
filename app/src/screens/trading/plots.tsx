import { createContext, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, useCallback, useContext, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { nice } from "@/components/LineChart";
import { cn } from "@/lib/utils";

const EDGE = 8; // kept free at the edge of the window
const AWAY = 14; // from the mouse to the box

type Shown = { x: number; y: number; content: ReactNode };
const TipContext = createContext<(shown: Shown | null) => void>(() => {});

/** One box for all charts inside, that follows the mouse. The charts are not drawn again for it. */
export function Tips({ children }: { children: ReactNode }) {
  const [shown, setShown] = useState<Shown | null>(null);
  return (
    <TipContext value={setShown}>
      {children}
      {shown && createPortal(<TipBox {...shown} />, document.body)}
    </TipContext>
  );
}

function TipBox({ x, y, content }: Shown) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  useLayoutEffect(() => {
    const { offsetWidth: width, offsetHeight: height } = box.current!;
    setSize((old) => (old?.width === width && old.height === height ? old : { width, height }));
  }, [content]);
  const { width, height } = size ?? { width: 0, height: 0 };
  const left = x + AWAY + width <= window.innerWidth - EDGE ? x + AWAY : x - AWAY - width;
  return (
    <div
      ref={box}
      role="tooltip"
      style={{ left: Math.max(EDGE, left), top: Math.max(EDGE, Math.min(y + AWAY, window.innerHeight - EDGE - height)), visibility: size ? "visible" : "hidden" }}
      className="pointer-events-none fixed z-50 max-w-80 rounded-lg border border-input bg-popover px-3 py-2 shadow-float"
    >
      {content}
    </div>
  );
}

/** What a mark needs to show its figures, with the mouse and with the keyboard. */
export function useTip() {
  const show = useContext(TipContext);
  return useCallback((content: () => ReactNode) => ({
    onPointerMove: (e: PointerEvent) => show({ x: e.clientX, y: e.clientY, content: content() }),
    onPointerLeave: () => show(null),
    onFocus: (e: { currentTarget: Element }) => {
      if (!e.currentTarget.matches(":focus-visible")) return; // a click: the mouse shows it
      const { left, width, top, height } = e.currentTarget.getBoundingClientRect();
      show({ x: left + width / 2, y: top + height / 2, content: content() });
    },
    onBlur: () => show(null),
  }), [show]);
}

export function Swatch({ colour }: { colour: string }) {
  return <span aria-hidden className="inline-block size-2.5 shrink-0 rounded-sm" style={{ background: colour }} />;
}

export function Key({ items }: { items: { name: string; colour: string }[] }) {
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
      {items.map(({ name, colour }) => <span key={name} className="flex items-center gap-1.5"><Swatch colour={colour} />{name}</span>)}
    </p>
  );
}

/** The arrow keys go through the marks, so that Tab passes all of them in one step. */
function walk(event: KeyboardEvent) {
  const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key];
  const marks = [...event.currentTarget.querySelectorAll<HTMLElement>("[data-mark]")];
  const at = marks.indexOf(document.activeElement as HTMLElement);
  if (!step || at < 0) return;
  event.preventDefault();
  marks[Math.min(marks.length - 1, Math.max(0, at + step))]!.focus();
}

export type Part = { value: number; colour: string };
export type Column = {
  id: string;
  label: string;
  /** Read aloud, and the figures of the box. */
  text: string;
  tip: () => ReactNode;
  /** From the zero line up, or a single one below it. */
  parts: Part[];
  /** Written at its end. */
  cap?: string;
  onOpen?: () => void;
};

type ColumnsProps = {
  label: string;
  columns: Column[];
  format?: (value: number) => string;
  /** The names are written from the bottom to the top, so that many fit. */
  upright?: boolean;
  height?: number;
};

const UPRIGHT = 13; // pixels, at least, of one column with an upright name
const total = (parts: Part[]) => parts.reduce((sum, p) => sum + p.value, 0);

/** Vertical bars, whole or in parts. It scrolls sideways when there are too many. */
export function Columns({ label, columns, format = (v) => v.toLocaleString("en-US"), upright, height = 220 }: ColumnsProps) {
  const tip = useTip();
  const values = columns.map((c) => total(c.parts));
  const [low, high] = [Math.min(0, ...values), Math.max(0, ...values)];
  const room = (high - low || 1) * (columns.some((c) => c.cap) ? 0.14 : 0.04);
  const [bottom, top] = [low && low - room, high || low === 0 ? high + room : 0];
  const y = (value: number) => ((top - value) / (top - bottom)) * height;
  const ticks = nice(bottom, top, Math.max(2, Math.floor(height / 44))).filter((t) => low < 0 || Number.isInteger(t)).map((t) => t || 0); // not "−0"
  return (
    <div className="flex">
      <div aria-hidden className="relative w-10 shrink-0 text-xs text-muted-foreground" style={{ height }}>
        {ticks.map((t) => <span key={t} className="absolute right-2 -translate-y-1/2" style={{ top: y(t) }}>{format(t)}</span>)}
      </div>
      <div className="min-w-0 flex-1 overflow-x-auto overflow-y-hidden pb-1">
        <div role="group" aria-label={`${label}. The arrow keys go through the bars`} onKeyDown={walk} className="relative flex" style={{ minWidth: upright ? columns.length * UPRIGHT : undefined }}>
          {ticks.map((t) => <span key={t} aria-hidden className={cn("absolute inset-x-0 h-px", t === 0 ? "bg-input" : "bg-border/70")} style={{ top: y(t) }} />)}
          {columns.map(({ id, label: name, text, tip: content, parts, cap, onOpen }, n) => {
            const sum = values[n]!;
            const drawn = parts.filter((p) => p.value);
            let at = 0;
            return (
              <button
                key={id} type="button" data-mark tabIndex={n ? -1 : 0} aria-label={text} onClick={onOpen} {...tip(content)}
                className={cn("group relative min-w-0 flex-1 rounded-sm hover:bg-muted/60", !onOpen && "cursor-default!")}
              >
                <span className="relative block" style={{ height }}>
                  {drawn.map((p, i) => {
                    const from = at;
                    at += p.value;
                    const [a, b] = [y(Math.max(from, at)), y(Math.min(from, at))];
                    const last = i === drawn.length - 1;
                    const style: CSSProperties = { top: a, height: Math.max(1.5, b - a - (i ? 1.5 : 0)), background: p.colour };
                    return <span key={i} className={cn("absolute left-1/2 w-[70%] max-w-6 -translate-x-1/2 group-hover:brightness-125", last && (sum < 0 ? "rounded-b-[3px]" : "rounded-t-[3px]"))} style={style} />;
                  })}
                  {cap && <span className="absolute inset-x-0 text-center text-xs whitespace-nowrap" style={{ top: sum < 0 ? y(sum) + 2 : y(sum) - 18 }}>{cap}</span>}
                </span>
                <span className={cn("mt-1.5 block text-xs text-muted-foreground group-hover:text-foreground", upright ? "mx-auto h-14 rotate-180 text-left leading-none [writing-mode:vertical-rl]" : "text-center leading-tight")}>{name}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export type Bar = {
  id: string;
  name: string;
  value: number | null;
  written: string;
  colour: string;
  /** Too few trades to judge. */
  faint?: boolean;
  text: string;
  tip: () => ReactNode;
  onOpen?: () => void;
};

/** Horizontal bars, to both sides of zero when some are below it. The mark is a dashed line through all of them. */
export function Bars({ label, bars, mark, narrow }: { label: string; bars: Bar[]; mark?: number | null; narrow?: boolean }) {
  const tip = useTip();
  const values = [...bars.map((b) => b.value ?? 0), mark ?? 0];
  const [low, high] = [Math.min(0, ...values), Math.max(0, ...values)];
  const share = (value: number) => (100 * (value - low)) / (high - low || 1);
  const NAME = narrow ? "5.5rem" : "8.5rem";
  return (
    <div role="group" aria-label={`${label}. The arrow keys go through the bars`} onKeyDown={walk} className="relative">
      {bars.map(({ id, name, value, written, colour, faint, text, tip: content, onOpen }, n) => {
        const [from, to] = [share(Math.min(0, value ?? 0)), share(Math.max(0, value ?? 0))];
        return (
          <button
            key={id} type="button" data-mark tabIndex={n ? -1 : 0} aria-label={text} onClick={onOpen} {...tip(content)}
            className={cn("group grid w-full items-center gap-3 rounded-md py-1 text-left hover:bg-muted/60", !onOpen && "cursor-default!")}
            style={{ gridTemplateColumns: `${NAME} 1fr 4rem` }}
          >
            <span className="truncate pl-1">{name}</span>
            <span className="relative block h-4">
              <span className="absolute inset-y-[-4px] w-px bg-input" style={{ left: `${share(0)}%` }} />
              <span
                className={cn("absolute inset-y-0 group-hover:brightness-125", (value ?? 0) < 0 ? "rounded-l-[4px]" : "rounded-r-[4px]", faint && "opacity-45")}
                style={{ left: `${from}%`, width: value ? `max(2px, ${to - from}%)` : 0, background: colour }}
              />
              {mark != null && <span className="absolute inset-y-[-4px] border-l-[1.5px] border-dashed border-muted-foreground" style={{ left: `${share(mark)}%` }} />}
            </span>
            <span className={cn("pr-1 text-right font-semibold", faint && "font-normal text-muted-foreground")}>{written}</span>
          </button>
        );
      })}
    </div>
  );
}

/** One whole in its parts. */
export function Whole({ label, parts }: { label: string; parts: { name: string; value: number; colour: string }[] }) {
  const tip = useTip();
  const all = parts.reduce((sum, p) => sum + p.value, 0);
  const share = (value: number) => `${((100 * value) / all).toFixed(1)}%`;
  return (
    <div role="group" aria-label={label} onKeyDown={walk} className="flex h-7 gap-0.5">
      {parts.filter((p) => p.value).map(({ name, value, colour }, n) => (
        <div
          key={name} role="img" data-mark tabIndex={n ? -1 : 0} aria-label={`${name}: ${value}, ${share(value)}`}
          className="flex min-w-1 items-center overflow-hidden rounded-[4px] text-sm font-semibold text-[#0c111d] hover:brightness-110"
          style={{ flex: `${value} 1 0`, background: colour }}
          {...tip(() => <p><span className="font-semibold">{value.toLocaleString("en-US")}</span> · {share(value)} <span className="text-muted-foreground">{name}</span></p>)}
        >
          {value / all > 0.08 && <span className="px-2">{share(value)}</span>}
        </div>
      ))}
    </div>
  );
}

export type Track = { name: string; colour: string; values: number[]; wide?: boolean };
const [ABOVE, BELOW, LEFT, RIGHT] = [10, 24, 44, 12];

/** Sums over time, in steps, with a cross that tells the values of all lines. */
export function Curves({ label, times, tracks, format, timeText, axisText, height = 280 }: {
  label: string;
  /** Seconds. */
  times: number[];
  tracks: Track[];
  format: (value: number) => string;
  timeText: (seconds: number) => string;
  axisText: (seconds: number) => string;
  height?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  const show = useContext(TipContext);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const [first, end] = [times[0]!, times.at(-1)!];
  const x = useCallback((time: number) => LEFT + ((width - LEFT - RIGHT) * (time - first)) / (end - first || 1), [width, first, end]);
  const { y, ticks } = useMemo(() => {
    let [low, high] = [0, 0];
    for (const { values } of tracks) for (const v of values) [low, high] = [Math.min(low, v), Math.max(high, v)];
    const room = (high - low || 1) * 0.06;
    [low, high] = [low - room, high + room];
    return {
      y: (value: number) => ABOVE + ((high - value) / (high - low)) * (height - ABOVE - BELOW),
      ticks: nice(low, high, Math.floor(height / 48)),
    };
  }, [tracks, height]);
  const paths = useMemo(
    () => tracks.map(({ values }) => values.map((v, n) => (n ? `H${x(times[n]!).toFixed(1)}V${y(v).toFixed(1)}` : `M${x(times[0]!).toFixed(1)} ${y(v).toFixed(1)}`)).join("")),
    [tracks, times, x, y],
  );
  const chosen = at === null ? null : Math.min(at, times.length - 1);

  function choose(n: number, spot: { x: number; y: number }) {
    setAt(n);
    show({
      ...spot,
      content: (
        <>
          <p className="mb-1 text-muted-foreground">{timeText(times[n]!)}</p>
          {tracks.map(({ name, colour, values }) => (
            <p key={name} className="flex items-center gap-2">
              <span aria-hidden className="h-0.5 w-3.5" style={{ background: colour }} />
              <span className="min-w-16 font-semibold">{format(values[n]!)}</span>
              <span className="text-muted-foreground">{name}</span>
            </p>
          ))}
        </>
      ),
    });
  }
  function point(event: PointerEvent) {
    const time = first + ((event.clientX - box.current!.getBoundingClientRect().left - LEFT) / (width - LEFT - RIGHT)) * (end - first);
    // The nearest one.
    let [low, high] = [0, times.length - 1];
    while (low < high) {
      const middle = (low + high) >> 1;
      if ((times[middle]! + times[middle + 1]!) / 2 < time) low = middle + 1;
      else high = middle;
    }
    choose(low, { x: event.clientX, y: event.clientY });
  }
  function key(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: -20, PageDown: 20 }[event.key];
    if (!step) return;
    event.preventDefault();
    const n = chosen === null ? times.length - 1 : Math.min(times.length - 1, Math.max(0, chosen + step));
    const { left, top } = box.current!.getBoundingClientRect();
    choose(n, { x: left + x(times[n]!), y: top + height / 3 });
  }
  const leave = () => {
    setAt(null);
    show(null);
  };
  const marks = Math.max(2, Math.min(7, Math.floor(width / 150)));
  return (
    <div ref={box} tabIndex={0} role="group" aria-label={`${label}. The arrow keys go through the values`} onPointerMove={point} onPointerLeave={leave} onBlur={leave} onKeyDown={key} style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} aria-hidden className="block">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={LEFT} x2={width - RIGHT} y1={y(t)} y2={y(t)} className={Math.abs(t) < 1e-9 ? "stroke-input" : "stroke-border"} />
              <text x={LEFT - 8} y={y(t) + 4} textAnchor="end" className="fill-muted-foreground text-xs">{t < 0 && "−"}{Number(Math.abs(t).toFixed(2))}</text>
            </g>
          ))}
          {end > first && Array.from({ length: marks }, (_, n) => first + ((end - first) * n) / (marks - 1)).map((time, n) => (
            <text key={n} x={x(time)} y={height - 6} textAnchor={n === 0 ? "start" : n === marks - 1 ? "end" : "middle"} className="fill-muted-foreground text-xs">{axisText(time)}</text>
          ))}
          {chosen !== null && <line x1={x(times[chosen]!)} x2={x(times[chosen]!)} y1={ABOVE} y2={height - BELOW} className="stroke-strong" />}
          {tracks.map(({ name, colour, wide }, n) => <path key={name} d={paths[n]} fill="none" stroke={colour} strokeWidth={wide ? 2.5 : 1.75} strokeLinejoin="round" />)}
          {chosen !== null && tracks.map(({ name, colour, values }) => <circle key={name} cx={x(times[chosen]!)} cy={y(values[chosen]!)} r="4" fill={colour} strokeWidth="2" className="stroke-card" />)}
        </svg>
      )}
    </div>
  );
}
