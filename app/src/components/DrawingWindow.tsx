import { type FormEvent, type KeyboardEvent, type PointerEvent, useEffect, useId, useRef, useState } from "react";
import type { Feed } from "@/chart/feed";
import { ALL_FRAMES, type Dash, type Field, FIELDS, type FrameId, isAsked, type Setting, settingOf } from "@/chart/settings";
import { infoOf, type Shape } from "@/chart/tools";
import { TemplateMenu } from "@/components/DrawingBar";
import { panel, useClosing } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { cn } from "@/lib/utils";

type Props = {
  shape: Shape;
  feed: Feed;
  decimals: number;
  /** The trading day is all that can be chosen on daily and longer candles. */
  daily: boolean;
  /** The side of the screen where it opens, which is not the one of the drawing. */
  side: "left" | "right";
  /** The chart shows every change at once. */
  onChange: (shape: Shape) => void;
  onOk: () => void;
  onCancel: () => void;
};

const check = "size-4 shrink-0 accent-primary";

/** All settings of one drawing. Cancel brings back how it was. */
export function DrawingWindow({ shape, feed, decimals, daily, side, onChange, onOk, onCancel }: Props) {
  const fields = FIELDS[shape.tool];
  const tabs = [...(["Inputs", "Style", "Colours", "Lines", "Analysis", "Labels", "Text"] as const).filter((t) => fields.some((f) => f.tab === t)), ...(infoOf(shape.tool).typed.length ? (["Coordinates"] as const) : []), "Visibility"] as const;
  const [tab, setTab] = useState<(typeof tabs)[number]>(tabs[0]!);
  const [moved, setMoved] = useState({ x: 0, y: 0 });
  const [wrong, setWrong] = useState<string[]>([]); // fields with something that cannot be used
  const [opened] = useState(side); // it stays there when the drawing moves
  const from = useRef<{ x: number; y: number } | null>(null);
  const box = useRef<HTMLFormElement>(null);
  const id = useId();
  useEffect(() => box.current?.focus(), []);
  useEffect(() => setWrong([]), [tab]); // what was wrong there is not used

  const set = (field: string, change: Setting) =>
    onChange({ ...shape, settings: { ...shape.settings, [field]: { ...settingOf(shape, field), ...change } } });
  const report = (field: string, bad: boolean) =>
    setWrong((all) => (all.includes(field) === bad ? all : bad ? [...all, field] : all.filter((f) => f !== field)));

  function press(event: KeyboardEvent) {
    event.stopPropagation(); // the chart has keys of its own
    if (event.key === "Escape") onCancel();
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!wrong.length) onOk();
  }
  function drag(event: PointerEvent) {
    if (from.current) setMoved({ x: event.clientX - from.current.x, y: event.clientY - from.current.y });
  }

  return (
    <div className={cn("pointer-events-none fixed inset-0 z-40 flex items-center p-4 pl-16", opened === "right" && "justify-end pr-28")}>
      <form
        ref={box}
        role="dialog"
        aria-labelledby={`${id}-title`}
        tabIndex={-1}
        onKeyDown={press}
        onSubmit={submit}
        className={cn("pointer-events-auto flex max-h-full max-w-full flex-col rounded-xl border border-input bg-card shadow-float outline-none", tabs.length > 5 ? "w-[40rem]" : "w-[27rem]")}
        style={{ translate: `${moved.x}px ${moved.y}px` }}
      >
        <header
          onPointerDown={(e) => {
            if ((e.target as Element).closest("button")) return;
            from.current = { x: e.clientX - moved.x, y: e.clientY - moved.y };
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={drag}
          onPointerUp={() => (from.current = null)}
          className="flex cursor-move touch-none items-center justify-between px-4 pt-3 select-none"
        >
          <h2 id={`${id}-title`} className="text-lg font-semibold">{infoOf(shape.tool).label}</h2>
          <button type="button" aria-label="Cancel" title="Cancel" onClick={onCancel} className="px-2 text-lg text-muted-foreground hover:text-foreground">×</button>
        </header>
        <div role="tablist" className="flex shrink-0 flex-wrap gap-x-5 border-b px-4">
          {tabs.map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={t === tab}
              onClick={() => setTab(t)}
              className={cn("-mb-px h-9 rounded-none border-b-2 border-transparent hover:text-primary", t === tab && "border-primary text-primary")}
            >
              {t}
            </button>
          ))}
        </div>
        <div role="tabpanel" className="min-h-40 space-y-2 overflow-y-auto p-4">
          {tab === "Coordinates" ? (
            <Coordinates {...{ shape, feed, decimals, daily, onChange, report }} />
          ) : tab === "Visibility" ? (
            <Visibility shape={shape} onChange={onChange} />
          ) : tab === "Text" ? (
            <TextFields shape={shape} set={set} onChange={onChange} report={report} />
          ) : (
            fields.filter((f) => f.tab === tab && isAsked(shape, f)).map((f) => (
              <Row key={f.id} field={f} setting={settingOf(shape, f.id)} onChange={(change) => set(f.id, change)} onWrong={(bad) => report(f.id, bad)} />
            ))
          )}
        </div>
        <footer className="flex shrink-0 items-center gap-2 border-t p-3">
          <TemplateMenu
            up
            shape={shape}
            onChange={onChange}
            trigger={(toggle, open) => <Button variant="outline" aria-expanded={open} onClick={toggle}>Template ▾</Button>}
          />
          <span className="flex-1" />
          <Button variant="outline" onClick={onCancel}>Cancel</Button>
          <Button type="submit" disabled={wrong.length > 0}>Ok</Button>
        </footer>
      </form>
    </div>
  );
}

type RowProps = { field: Field; setting: Setting; onChange: (change: Setting) => void; onWrong: (bad: boolean) => void };

function Row({ field, setting, onChange, onWrong }: RowProps) {
  const id = useId();
  const { kind, label, optional } = field;
  const switched = optional || kind === "check";
  const off = optional && !setting.on;
  return (
    <div className="flex min-h-8 items-center justify-between gap-3">
      <label className="flex min-w-0 items-center gap-3" htmlFor={switched ? undefined : id}>
        {switched && <input type="checkbox" checked={Boolean(setting.on)} onChange={(e) => onChange({ on: e.target.checked })} className={check} />}
        {label}
      </label>
      <div className={cn("w-48 shrink-0", off && "opacity-50")}>
        {(kind === "line" || kind === "fill") && <ColourField id={id} label={label} line={kind === "line"} setting={setting} onChange={onChange} />}
        {kind === "number" && (
          <NumberInput id={id} label={label} min={field.min!} max={field.max!} whole={field.whole} value={Number(setting.value)} onChange={(value) => onChange({ value })} onWrong={onWrong} />
        )}
        {kind === "clock" && (
          <Input id={id} type="time" value={String(setting.value)} onChange={(e) => e.target.value && onChange({ value: e.target.value })} className="scheme-dark" />
        )}
        {kind === "choice" && <Choice id={id} field={field} setting={setting} onChange={onChange} />}
      </div>
    </div>
  );
}

const Choice = ({ id, field, setting, onChange }: { id?: string; field: Field; setting: Setting; onChange: (change: Setting) => void }) => (
  <Select id={id} aria-label={id ? undefined : field.label} value={setting.value} onChange={(e) => onChange({ value: e.target.value })}>
    {field.options!.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
  </Select>
);

type NumberProps = {
  id?: string;
  label: string;
  min: number;
  max: number;
  whole?: boolean;
  value: number;
  /** How the number is written while it is not being typed. */
  text?: string;
  disabled?: boolean;
  onChange: (value: number) => void;
  onWrong?: (bad: boolean) => void;
  className?: string;
};

/** Every number that is allowed is used at once. */
function NumberInput({ id, label, min, max, whole, value, text = String(value), disabled, onChange, onWrong, className }: NumberProps) {
  const [typed, setTyped] = useState<string | null>(null);
  const allowed = (given: string) => {
    const number = Number(given);
    return given.trim() !== "" && number >= min && number <= max && (!whole || Number.isInteger(number));
  };
  const bad = typed !== null && !allowed(typed);
  return (
    <Input
      id={id}
      aria-label={id ? undefined : label}
      inputMode="decimal"
      autoComplete="off"
      disabled={disabled}
      aria-invalid={bad}
      title={bad ? `${whole ? "A whole number" : "A number"} from ${min} to ${max}` : undefined}
      value={typed ?? text}
      onFocus={(e) => e.target.select()}
      onChange={(e) => {
        const next = e.target.value.replace(",", ".");
        setTyped(next);
        onWrong?.(!allowed(next));
        if (allowed(next)) onChange(Number(next));
      }}
      onBlur={() => {
        setTyped(null);
        onWrong?.(false);
      }}
      className={cn(bad && "border-destructive", className)}
    />
  );
}

const DASHES: [Dash, string][] = [["solid", "Solid"], ["dashed", "Dashed"], ["dotted", "Dotted"]];

type ColourProps = { id?: string; label: string; line: boolean; setting: Setting; onChange: (change: Setting) => void; className?: string };

/** A colour with its strength, and for lines the width and the kind. */
function ColourField({ id, label, line, setting, onChange, className }: ColourProps) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  const { colour = "#ffffff", width = 1, dash = "solid" } = setting;
  const [plain, strength] = [colour.slice(0, 7), colour.length > 7 ? parseInt(colour.slice(7), 16) / 255 : 1];
  const write = (plain: string, strength: number) =>
    onChange({ colour: plain + (strength < 1 ? Math.round(strength * 255).toString(16).padStart(2, "0") : "") });
  return (
    <div ref={box} className="relative w-fit">
      <button
        id={id}
        type="button"
        aria-label={`${label}: change the colour${line ? " and the line" : ""}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={cn("flex h-8 items-center gap-2 rounded-md border border-input bg-background px-1.5 hover:border-primary", className)}
      >
        <span className="size-5 border border-input" style={{ background: colour }} />
        {line && <span className="w-9" style={{ borderTop: `${width}px ${dash} ${colour}` }} />}
      </button>
      {open && (
        // It stays in the list, which scrolls, so that it is never cut off.
        <div className={cn(panel, "relative top-0 w-48 space-y-2 p-3")}>
          <label className="flex items-center justify-between gap-3">
            Colour
            <input type="color" value={plain} onChange={(e) => write(e.target.value, strength)} className="h-8 w-14 cursor-pointer border border-input bg-background p-1" />
          </label>
          <label className="block">
            Strength {Math.round(strength * 100)}%
            <input type="range" min={0} max={100} value={Math.round(strength * 100)} onChange={(e) => write(plain, Number(e.target.value) / 100)} className="w-full accent-primary" />
          </label>
          {line && (
            <>
              <Select aria-label="Width" value={width} onChange={(e) => onChange({ width: Number(e.target.value) })}>
                {[1, 2, 3, 4].map((w) => <option key={w} value={w}>{w} px</option>)}
              </Select>
              <Select aria-label="Kind of line" value={dash} onChange={(e) => onChange({ dash: e.target.value as Dash })}>
                {DASHES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </Select>
            </>
          )}
        </div>
      )}
    </div>
  );
}

type TextProps = {
  shape: Shape;
  set: (field: string, change: Setting) => void;
  onChange: (shape: Shape) => void;
  report: (field: string, bad: boolean) => void;
};

function TextFields({ shape, set, onChange, report }: TextProps) {
  const field = (id: string) => FIELDS[shape.tool].find((f) => f.id === id);
  const toggle = (id: string, look: string) => (
    <button
      type="button"
      aria-label={field(id)!.label}
      title={field(id)!.label}
      aria-pressed={Boolean(settingOf(shape, id).on)}
      onClick={() => set(id, { on: !settingOf(shape, id).on })}
      className={cn("size-8 rounded-md border border-input hover:border-primary", look, settingOf(shape, id).on && "bg-primary text-primary-foreground")}
    >
      {field(id)!.label[0]}
    </button>
  );
  const text = field("text")!;
  return (
    <>
      <div className="flex items-start gap-2">
        <ColourField label="Text" line={false} setting={settingOf(shape, "text")} onChange={(change) => set("text", change)} />
        <NumberInput label="Size" min={text.min!} max={text.max!} whole value={Number(settingOf(shape, "text").value)} onChange={(value) => set("text", { value })} onWrong={(bad) => report("text", bad)} className="w-20" />
        {toggle("bold", "font-bold")}
        {toggle("italic", "italic")}
      </div>
      <textarea
        aria-label="Text"
        placeholder="Add text"
        rows={4}
        maxLength={500}
        value={shape.text ?? ""}
        onChange={(e) => onChange({ ...shape, text: e.target.value })}
        className="block w-full resize-y rounded-md border border-input bg-background p-2 placeholder:text-muted-foreground"
      />
      {field("vertical") && (
        <div className="flex items-center gap-2">
          <span className="shrink-0">Text alignment</span>
          {["vertical", "horizontal"].map((id) => (
            <Choice key={id} field={{ ...field(id)!, label: id === "vertical" ? "Up or down" : "Left or right" }} setting={settingOf(shape, id)} onChange={(change) => set(id, change)} />
          ))}
        </div>
      )}
    </>
  );
}

type CoordinateProps = Pick<Props, "shape" | "feed" | "decimals" | "daily" | "onChange"> & { report: (field: string, bad: boolean) => void };

/** Its points in numbers. A time goes to the candle that it is in. */
function Coordinates({ shape, feed, decimals, daily, onChange, report }: CoordinateProps) {
  const { typed } = infoOf(shape.tool);
  const change = (i: number, point: Partial<Shape["points"][number]>) =>
    onChange({ ...shape, points: shape.points.map((p, k) => (k === i ? { ...p, ...point } : p)) });
  const names = { price: "price", time: daily ? "date" : "date and time" };
  return (
    <>
      {shape.points.map((point, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <span className="w-full text-muted-foreground">#{i + 1} ({typed.map((t) => names[t]).join(", ")})</span>
          {typed.includes("price") && (
            <NumberInput label={`Price ${i + 1}`} min={-1e6} max={1e9} value={point.price} text={point.price.toFixed(decimals)} onChange={(price) => change(i, { price })} onWrong={(bad) => report(`price${i}`, bad)} className="w-36" />
          )}
          {typed.includes("time") && (
            <TimeInput label={`Time ${i + 1}`} daily={daily} value={feed.labelOf(point.time)} onChange={(label) => change(i, { time: feed.timeOf(label) })} />
          )}
        </div>
      ))}
    </>
  );
}

/** The chart moves all times to the user's time zone and then calls them UTC. So does this. */
function TimeInput({ label, daily, value, onChange }: { label: string; daily: boolean; value: number; onChange: (value: number) => void }) {
  const [typed, setTyped] = useState<string | null>(null);
  const text = new Date(value * 1000).toISOString().slice(0, daily ? 10 : 16);
  return (
    <Input
      type={daily ? "date" : "datetime-local"}
      aria-label={label}
      value={typed ?? text}
      min={daily ? "1970-01-02" : "1970-01-02T00:00"}
      onChange={(e) => {
        setTyped(e.target.value);
        const time = Date.parse(`${e.target.value}${daily ? "" : "Z"}`) / 1000;
        if (time > 86400 && time < 5e9) onChange(time);
      }}
      onBlur={() => setTyped(null)}
      className="w-56 scheme-dark"
    />
  );
}

const FRAMES: { id: FrameId; label: string }[] = [
  { id: "minutes", label: "Minutes" },
  { id: "hours", label: "Hours" },
  { id: "days", label: "Days" },
  { id: "weeks", label: "Weeks" },
  { id: "months", label: "Months" },
];

/** On which timeframes it is shown. There is only one of days, weeks and months. */
function Visibility({ shape, onChange }: Pick<Props, "shape" | "onChange">) {
  const frames = shape.frames ?? ALL_FRAMES;
  const change = (id: FrameId, part: object) => onChange({ ...shape, frames: { ...frames, [id]: { ...frames[id], ...part } } });
  return (
    <>
      {FRAMES.map(({ id, label }) => {
        const { on, from, to } = frames[id];
        const most = ALL_FRAMES[id].to;
        return (
          <div key={id} className="flex min-h-8 items-center gap-3">
            <label className="flex w-24 shrink-0 items-center gap-3">
              <input type="checkbox" checked={on} onChange={(e) => change(id, { on: e.target.checked })} className={check} />
              {label}
            </label>
            {most > 1 && (
              <>
                <NumberInput label={`${label} from`} min={1} max={to} whole disabled={!on} value={from} onChange={(from) => change(id, { from })} className="w-16" />
                <Range label={label} most={most} disabled={!on} from={from} to={to} onChange={(part) => change(id, part)} />
                <NumberInput label={`${label} to`} min={from} max={most} whole disabled={!on} value={to} onChange={(to) => change(id, { to })} className="w-16" />
              </>
            )}
          </div>
        );
      })}
    </>
  );
}

type RangeProps = { label: string; most: number; disabled: boolean; from: number; to: number; onChange: (part: { from: number } | { to: number }) => void };

/** Two sliders on one line. Only their knobs take the mouse. */
function Range({ label, most, disabled, from, to, onChange }: RangeProps) {
  const place = (value: number) => `${((value - 1) / (most - 1)) * 100}%`;
  const slider =
    "pointer-events-none absolute inset-0 w-full appearance-none bg-transparent [&::-webkit-slider-thumb]:pointer-events-auto [&::-webkit-slider-thumb]:size-3.5 [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-primary [&::-webkit-slider-thumb]:bg-background";
  return (
    <div className={cn("relative h-5 min-w-0 flex-1", disabled && "opacity-50")}>
      <div className="absolute inset-x-0 top-2 h-1 bg-muted" />
      <div className="absolute top-2 h-1 bg-primary" style={{ left: place(from), right: `calc(100% - ${place(to)})` }} />
      <input type="range" aria-label={`${label}: from`} min={1} max={most} value={from} disabled={disabled} onChange={(e) => onChange({ from: Math.min(to, Number(e.target.value)) })} className={slider} />
      <input type="range" aria-label={`${label}: to`} min={1} max={most} value={to} disabled={disabled} onChange={(e) => onChange({ to: Math.max(from, Number(e.target.value)) })} className={slider} />
    </div>
  );
}
