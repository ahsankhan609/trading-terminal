import { type PointerEvent, type ReactNode, type RefObject, useState } from "react";
import { BUILT_IN, FIELDS, mainField, settingOf, startOf } from "@/chart/settings";
import { infoOf, type Shape } from "@/chart/tools";
import { lookOf, useTemplates } from "@/chart/useDrawings";
import { IconButton } from "@/components/ChartTools";
import { panel, useClosing } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const PLACE = "drawing-bar"; // where the user moved it, as parts of the chart

type Props = {
  shape: Shape;
  /** The chart it is on. */
  box: RefObject<HTMLDivElement | null>;
  onChange: (shape: Shape) => void;
  onRemove: () => void;
  onSettings: () => void;
  onCopy: () => void;
  onOrder: (front: boolean) => void;
};

function savedPlace(): { x: number; y: number } {
  try {
    const { x, y } = JSON.parse(localStorage.getItem(PLACE) ?? "") as { x: number; y: number };
    if (x >= 0 && x <= 1 && y >= 0 && y <= 1) return { x, y };
  } catch {
    // It was never moved.
  }
  return { x: 0.5, y: 0.02 };
}

/** What can be done with the selected drawing. It can be moved out of the way. */
export function DrawingBar({ shape, box, onChange, onRemove, onSettings, onCopy, onOrder }: Props) {
  const [place, setPlace] = useState(savedPlace);
  const main = mainField(shape.tool);
  const look = main && settingOf(shape, main);
  const isLine = FIELDS[shape.tool].find((f) => f.id === main)?.kind === "line";
  const setMain = (change: object) => onChange({ ...shape, settings: { ...shape.settings, [main!]: { ...look, on: true, ...change } } });

  function drag(event: PointerEvent<HTMLButtonElement>) {
    const chart = box.current?.getBoundingClientRect();
    if (!chart || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const part = (value: number) => Math.min(1, Math.max(0, value));
    setPlace({ x: part((event.clientX - chart.left) / chart.width), y: part((event.clientY - chart.top - 16) / chart.height) });
  }

  return (
    <div
      role="toolbar"
      aria-label={`Selected drawing: ${infoOf(shape.tool).label}`}
      className="absolute z-20 flex items-center rounded-lg border border-input bg-popover shadow-float"
      // Its own width is taken off in the same part, so that it never leaves the chart.
      style={{ left: `${place.x * 100}%`, top: `min(${place.y * 100}%, 100% - 5rem)`, transform: `translateX(-${place.x * 100}%)` }}
    >
      <button
        type="button"
        aria-label="Move this bar"
        title="Move this bar"
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={drag}
        onPointerUp={() => localStorage.setItem(PLACE, JSON.stringify(place))}
        className="flex h-8 w-6 cursor-move touch-none items-center justify-center text-muted-foreground hover:text-foreground"
      >
        <svg viewBox="0 0 8 14" className="h-3.5 w-2" fill="currentColor" aria-hidden>
          {[1, 6, 11].map((y) => <path key={y} d={`M0 ${y}h2v2h-2z M5 ${y}h2v2h-2z`} />)}
        </svg>
      </button>
      <TemplateMenu shape={shape} onChange={onChange} trigger={(toggle, open) => <IconButton icon="templates" label="Templates" on={open} onClick={toggle} />} />
      {look && (
        <input
          type="color"
          aria-label="Colour"
          title="Colour"
          value={look.colour!.slice(0, 7)}
          onChange={(e) => setMain({ colour: e.target.value + look.colour!.slice(7) })}
          className="mx-1 h-6 w-8 cursor-pointer bg-transparent"
        />
      )}
      {look && isLine && (
        <select
          aria-label="Line width"
          title="Line width"
          value={look.width}
          onChange={(e) => setMain({ width: Number(e.target.value) })}
          className="h-8 cursor-pointer bg-popover px-1 hover:bg-muted"
        >
          {[1, 2, 3, 4].map((width) => <option key={width} value={width}>{width}px</option>)}
        </select>
      )}
      <IconButton icon="settings" label="Settings" keys="double-click" onClick={onSettings} />
      {shape.points.length > 0 && (
        <IconButton
          icon={shape.locked ? "locked" : "unlocked"}
          label={shape.locked ? "Unlock" : "Lock: the mouse cannot move it"}
          on={Boolean(shape.locked)}
          onClick={() => onChange({ ...shape, locked: !shape.locked })}
        />
      )}
      <IconButton icon="remove" label="Remove" keys="Delete" onClick={onRemove} />
      <Menu trigger={(toggle, open) => <IconButton icon="more" label="More" on={open} onClick={toggle} />} right>
        {(close) =>
          (
            [
              ...(shape.points.length ? [["Make a copy", onCopy] as const] : []),
              ["Bring to front", () => onOrder(true)],
              ["Send to back", () => onOrder(false)],
            ] as const
          ).map(([label, run]) => (
            <MenuItem key={label} onClick={() => { run(); close(); }}>{label}</MenuItem>
          ))
        }
      </Menu>
    </div>
  );
}

type MenuProps = {
  trigger: (toggle: () => void, open: boolean) => ReactNode;
  children: (close: () => void) => ReactNode;
  right?: boolean;
  up?: boolean;
};

function Menu({ trigger, children, right, up }: MenuProps) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  return (
    <div ref={box} className="relative">
      {trigger(() => setOpen(!open), open)}
      {open && <div className={cn(panel, "w-60 p-1", right && "right-0", up && "top-auto bottom-full mb-1")}>{children(() => setOpen(false))}</div>}
    </div>
  );
}

const MenuItem = ({ onClick, children }: { onClick: () => void; children: ReactNode }) => (
  <button type="button" onClick={onClick} className="block min-h-8 w-full px-3 py-1 text-left hover:bg-muted">{children}</button>
);

type TemplateProps = Pick<MenuProps, "trigger" | "up"> & { shape: Shape; onChange: (shape: Shape) => void };

/** Looks that the user saved for this tool, and what new drawings of it start with. */
export function TemplateMenu({ shape, onChange, trigger, up }: TemplateProps) {
  const { templates, save, remove } = useTemplates();
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  const { tool, settings, frames } = shape;
  const own = templates.filter((t) => t.tool === tool && t.name);
  const run = (work: Promise<unknown>, done: string) => work.then(() => setMessage(done), (e: Error) => setMessage(e.message));
  const keep = (name: string, done: string) => run(save({ tool, name, content: { settings, ...(frames && { frames }) } }), done);
  // The timeframes belong to the look, so they are replaced too.
  const use = (look: Pick<Shape, "settings" | "frames">) => onChange({ ...shape, frames: undefined, ...look });
  return (
    <Menu trigger={(toggle, open) => trigger(() => { setMessage(""); toggle(); }, open)} up={up}>
      {(close) => (
        <>
          {own.map((template) => (
            <div key={template.name} className="flex rounded-md hover:bg-muted">
              <button type="button" onClick={() => { use(template.content); close(); }} className="min-h-8 min-w-0 flex-1 truncate px-3 text-left">
                {template.name}
              </button>
              <button
                type="button"
                aria-label={`Remove the template ${template.name}`}
                title="Remove this template"
                onClick={() => void run(remove(template), "")}
                className="px-3 text-muted-foreground hover:text-destructive"
              >
                ×
              </button>
            </div>
          ))}
          {BUILT_IN[tool]?.map(({ name, settings }) => (
            <MenuItem key={name} onClick={() => { use({ settings: { ...startOf(tool), ...settings } }); close(); }}>{name}</MenuItem>
          ))}
          <form
            className="flex gap-2 border-t p-2 first:border-t-0"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) void keep(name.trim(), "Saved.").then(() => setName(""));
            }}
          >
            <Input aria-label="Name of a new template" placeholder="Save as…" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
            <Button type="submit" disabled={!name.trim()}>Save</Button>
          </form>
          <div className="border-t">
            <MenuItem onClick={() => void keep("", "New ones look like this now.")}>Use for new ones</MenuItem>
            <MenuItem onClick={() => { use(lookOf(tool)); close(); }}>Back to the standard look</MenuItem>
            {templates.some((t) => t.tool === tool && !t.name) && (
              <MenuItem onClick={() => void run(remove({ tool, name: "", content: { settings } }), "The standard look is the app’s again.")}>
                Forget my standard look
              </MenuItem>
            )}
          </div>
          {message && <p role="status" className="border-t px-3 py-1 text-muted-foreground">{message}</p>}
        </>
      )}
    </Menu>
  );
}
