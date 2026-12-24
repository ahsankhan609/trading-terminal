import { useEffect, useId, useRef, useState } from "react";
import { FALLING, newStudy, RISING, type Study } from "@/chart/studies";
import { Input } from "@/components/ui/input";
import type { Indicator } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Closes when something else is clicked or gets the focus, or with Escape. */
function useClosing(open: boolean, close: () => void) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      if (!box.current?.contains(event.target as Node)) close();
    };
    const escape = (event: KeyboardEvent) => event.key === "Escape" && close();
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  });
  return box;
}

const panel = "absolute top-full z-20 mt-1 border bg-card shadow-lg shadow-black";

type MenuProps = { indicators: Indicator[]; studies: Study[]; onStudies: (studies: Study[]) => void };

export function AddIndicator({ indicators, studies, onStudies }: MenuProps) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={cn("h-8 border-r px-3 hover:bg-muted", open && "bg-muted")}
      >
        <span aria-hidden className="text-positive">+</span> Indicator
      </button>
      {open && (
        <ul className={cn(panel, "right-0 max-h-[70vh] w-96 overflow-y-auto")}>
          {indicators.map((i) => (
            <li key={i.id}>
              <button
                type="button"
                onClick={() => {
                  onStudies([...studies, newStudy(i, studies)]);
                  setOpen(false);
                }}
                className="w-full border-b px-3 py-2 text-left hover:bg-muted"
              >
                <span className="font-semibold">{i.name}</span>
                <span className="block text-muted-foreground">{i.description}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

type LegendProps = {
  study: Study;
  indicator: Indicator;
  decimals: number;
  problem: string;
  values: (number | null)[];
  error: string;
  /** Opens the settings above it, for a pane at the bottom of the window. */
  up: boolean;
  onChange: (study: Study) => void;
  onRemove: () => void;
};

/** One indicator: its name, its values at the candle below the mouse, and its settings. */
export function StudyLegend({ study, indicator, decimals, problem, values, error, up, onChange, onRemove }: LegendProps) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  const format = (value: number) =>
    value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  const colourOf = (i: number, value: number) =>
    indicator.lines[i]?.style === "histogram" ? (value >= 0 ? RISING : FALLING) : study.colours[i];
  return (
    <div className="flex w-fit items-center gap-x-2 bg-background/70 pr-1">
      <div ref={box} className="pointer-events-auto relative">
        <button
          type="button"
          aria-expanded={open}
          title="Change the settings"
          onClick={() => setOpen(!open)}
          className="underline decoration-dotted underline-offset-4 hover:text-primary"
        >
          {[indicator.name, ...indicator.inputs.map((i) => study.inputs[i.id])].join(" ")}
        </button>
        {open && <Settings study={study} indicator={indicator} up={up} onChange={onChange} />}
      </div>
      {problem || error ? (
        <span className={error ? "text-destructive" : "text-muted-foreground"}>{problem || error}</span>
      ) : (
        indicator.lines.map((line, i) => {
          const value = values[i];
          return (
            <span key={line.id} title={line.label} style={{ color: value == null ? undefined : colourOf(i, value) }}>
              {value == null ? "–" : format(value)}
            </span>
          );
        })
      )}
      <button
        type="button"
        aria-label={`Remove ${indicator.name}`}
        title="Remove"
        onClick={onRemove}
        className="pointer-events-auto px-1 text-muted-foreground hover:text-destructive"
      >
        ×
      </button>
    </div>
  );
}

function Settings({ study, indicator, up, onChange }: Pick<LegendProps, "study" | "indicator" | "up" | "onChange">) {
  const id = useId();
  return (
    <div className={cn(panel, "left-0 w-64 space-y-2 p-3", up && "top-auto bottom-full mb-1")}>
      {indicator.inputs.map((input) => (
        <NumberField
          key={input.id}
          {...input}
          id={`${id}-${input.id}`}
          value={study.inputs[input.id] ?? input.default}
          onChange={(value) => onChange({ ...study, inputs: { ...study.inputs, [input.id]: value } })}
        />
      ))}
      {indicator.lines.map(
        (line, i) =>
          line.style === "line" && (
            <label key={line.id} className="flex items-center justify-between gap-3">
              {line.label}
              <input
                type="color"
                value={study.colours[i]}
                onChange={(e) => onChange({ ...study, colours: study.colours.map((c, k) => (k === i ? e.target.value : c)) })}
                className="h-8 w-14 cursor-pointer border border-input bg-background p-1"
              />
            </label>
          ),
      )}
    </div>
  );
}

type FieldProps = Indicator["inputs"][number] & { value: number; onChange: (value: number) => void };

/** Changes the chart with every number that is allowed, and says so when one is not. */
function NumberField({ id, label, min, max, whole, value, onChange }: FieldProps) {
  const [text, setText] = useState(String(value));
  const allowed = (given: string) => {
    const number = Number(given);
    return given.trim() !== "" && number >= min && number <= max && (!whole || Number.isInteger(number));
  };
  const wrong = !allowed(text);
  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={id}>{label}</label>
        <Input
          id={id}
          inputMode="decimal"
          autoComplete="off"
          aria-invalid={wrong}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            if (allowed(e.target.value)) onChange(Number(e.target.value));
          }}
          className={cn("w-24 text-right", wrong && "border-destructive")}
        />
      </div>
      {wrong && (
        <p role="alert" className="mt-1 text-destructive">
          {whole ? "A whole number" : "A number"} from {min} to {max}
        </p>
      )}
    </div>
  );
}
