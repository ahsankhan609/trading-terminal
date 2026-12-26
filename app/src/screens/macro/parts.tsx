import { createContext, type ReactNode, useContext, useMemo, useState } from "react";
import { Legend, type Line, LineChart } from "@/components/LineChart";
import { Select } from "@/components/ui/input";
import { api, type Instrument } from "@/lib/api";
import { addDays } from "@/lib/calendar";
import { isExtreme, type Point, useLoaded, valueText, type Words } from "@/lib/macro";
import { cn, mixed, paragraphs } from "@/lib/utils";

export type Language = "urdu" | "english";
export const LanguageContext = createContext<Language>("urdu");

const LANGUAGE = "explain-language";

/** The language of the explanations, the same on all pages, also after a restart. */
export function useLanguage() {
  const [language, setLanguage] = useState<Language>(() => (localStorage.getItem(LANGUAGE) === "english" ? "english" : "urdu"));
  const change = (next: Language) => {
    setLanguage(next);
    localStorage.setItem(LANGUAGE, next);
  };
  return [language, change] as const;
}

/** A text in the language that is chosen above, in paragraphs when it is long. */
export function Say({ words, className }: { words: Words; className?: string }) {
  const english = useContext(LanguageContext) === "english";
  const texts = paragraphs(english ? words.english : words.urdu);
  return (
    <div lang={english ? "en" : "ur"} dir={english ? undefined : "rtl"} className={cn("max-w-[80ch] space-y-4", english ? "leading-relaxed" : "font-urdu text-lg leading-loose", className)}>
      {texts.map((text, n) => <p key={n}>{english ? text : mixed(text)}</p>)}
    </div>
  );
}

/** As many of them side by side as the window has room for. */
export const SIDE_BY_SIDE = "grid gap-x-12 gap-y-8 grid-cols-[repeat(auto-fit,minmax(min(100%,36rem),1fr))]";

type Choice<T> = { id: T; name: string };

type SegmentsProps<T> = { label: string; choices: Choice<T>[]; value: T; onChange: (value: T) => void; className?: string };

/** Its track is that of a panel. On the window itself, give it "bg-card". */
export function Segments<T extends string | number>({ label, choices, value, onChange, className }: SegmentsProps<T>) {
  return (
    <div role="group" aria-label={label} className={cn("segmented w-fit bg-background", className)}>
      {choices.map(({ id, name }) => (
        <button
          key={id}
          type="button"
          aria-pressed={id === value}
          onClick={() => onChange(id)}
          className="whitespace-nowrap"
        >
          {name}
        </button>
      ))}
    </div>
  );
}

/** Where a value stands among older ones: left the lowest, right the highest. */
export function Rank({ rank, className }: { rank: number | null; className?: string }) {
  if (rank === null) return <span className="text-muted-foreground">–</span>;
  const extreme = isExtreme(rank);
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <span aria-hidden className="relative h-1 w-12 rounded-full bg-input">
        <span className={cn("absolute -top-1 h-3 w-1", extreme ? "bg-primary" : "bg-foreground")} style={{ left: `calc(${rank * 100}% - 2px)` }} />
      </span>
      <span className={cn("w-8 text-right", extreme && "font-semibold text-primary")}>{Math.round(rank * 100)}</span>
    </span>
  );
}

export function Spark({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2) return <span className={className} />;
  const [low, high] = [Math.min(...values), Math.max(...values)];
  const y = (v: number) => 26 - (24 * (v - low)) / (high - low || 1);
  return (
    <svg viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden className={className}>
      <polyline points={values.map((v, n) => `${(100 * n) / (values.length - 1)},${y(v)}`).join(" ")} fill="none" vectorEffect="non-scaling-stroke" strokeWidth="1.5" className="stroke-primary" />
    </svg>
  );
}

const SPANS = [
  { id: 1, name: "1 year" },
  { id: 3, name: "3 years" },
  { id: 10, name: "10 years" },
  { id: 0, name: "All" },
];

type OverProps = {
  label: string;
  line: Line;
  points: Point[];
  instruments: Instrument[];
  /** The instrument that is drawn at first, or none. */
  symbol?: string;
  turned?: boolean;
  years?: number;
  bands?: [string, string][];
  mark?: number | null;
  daily?: boolean;
  children?: ReactNode;
};

/** A figure over the years, and the price of an instrument on it. */
export function ChartWithPrice({ label, line, points, instruments, symbol = "", turned: atFirst = false, years = 3, bands, mark, daily, children }: OverProps) {
  const [chosen, setChosen] = useState(symbol);
  const [turned, setTurned] = useState(atFirst);
  const [span, setSpan] = useState(years);
  const { data, key, error } = useLoaded(chosen, async () => (chosen ? api.macroPrice(chosen) : []));
  const lines = useMemo(() => {
    const over = key === chosen && data?.length ? data : null;
    const digits = Math.max(...(over?.[0]?.points.slice(-5).map(([, v]) => (v > 1000 ? 0 : v > 20 ? 2 : 4)) ?? [2]));
    return [line, ...(over ? [{
      name: chosen,
      stroke: "stroke-second",
      fill: "fill-second",
      parts: over.map((p) => p.points),
      format: (v: number) => valueText(v, "", digits),
      left: true,
      turned,
    }] : [])];
  }, [line, data, key, chosen, turned]);
  const last = points.at(-1)?.[0];
  const since = span && last ? addDays(last, -365 * span) : undefined;
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Segments label="How far back" choices={SPANS} value={span} onChange={setSpan} />
        <Select aria-label="Price to draw on it" value={chosen} onChange={(e) => setChosen(e.target.value)} className="w-44">
          <option value="">No price on it</option>
          {instruments.map((i) => <option key={i.symbol} value={i.symbol}>{i.symbol}</option>)}
        </Select>
        {chosen && (
          <label className="flex h-8 items-center gap-2 px-1">
            <input type="checkbox" checked={turned} onChange={(e) => setTurned(e.target.checked)} className="size-4 accent-primary" />
            Turn the price upside down
          </label>
        )}
        {children}
      </div>
      <Legend lines={lines} />
      <LineChart {...{ label, lines, since, bands, mark, daily }} height={320} />
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {chosen && data && data.length > 1 && key === chosen && (
        <p className="text-muted-foreground">
          The price is from {data.map((p) => p.source).join(", before that ")}. Different sources are not joined.
        </p>
      )}
    </div>
  );
}

export const DIRECTIONS = {
  up: { text: "▲ Up", colour: "text-positive" },
  down: { text: "▼ Down", colour: "text-destructive" },
  unclear: { text: "◆ Unclear", colour: "text-foreground" },
};

export const HEAD = "px-3 py-1.5 font-normal whitespace-nowrap text-muted-foreground";
export const CELL = "px-3 py-1.5 whitespace-nowrap";
