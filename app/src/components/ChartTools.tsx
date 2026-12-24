import type { ReactNode } from "react";
import { type Shape, type Tool, TOOLS } from "@/chart/tools";
import { cn } from "@/lib/utils";

/** Simple line drawings on a grid of 20 by 20. */
const ICONS = {
  cursor: "M5 3l10 7-4.5 1L8 16z",
  trend: "M4.5 15.5l11-11M3 17a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0M14 3a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0",
  ray: "M4 16L18 2M2.5 17.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0M8.5 10a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0",
  horizontal: "M2 10h6M12 10h6M8 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  vertical: "M10 2v6M10 12v6M8 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  channel: "M2 12L13 3M7 17L18 8",
  rectangle: "M3 5h14v10H3z",
  fib: "M3 3h14M3 8h14M3 12h14M3 17h14",
  text: "M4 4h12M10 4v13",
  measure: "M2 13L13 2l5 5L7 18zM6 9l2 2M9 6l2 2",
  magnet: "M4 3v7a6 6 0 0 0 12 0V3h-4v7a2 2 0 0 1-4 0V3zM4 6h4M12 6h4",
  hide: "M2 10s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5zM8 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  undo: "M7 4L3 8l4 4M3 8h9a5 5 0 0 1 0 10H8",
  remove: "M3 5h14M8 5V3h4v2M5 5l1 12h8l1-12",
  out: "M4 10h12",
  in: "M4 10h12M10 4v12",
  left: "M12 4l-6 6 6 6",
  right: "M8 4l6 6-6 6",
  newest: "M5 4l6 6-6 6M15 4v12",
  reset: "M4 10a6 6 0 1 0 2-4.5M7 2L6 6l4 1",
};

type ButtonProps = {
  icon: keyof typeof ICONS;
  label: string;
  keys?: string;
  on?: boolean;
  disabled?: boolean;
  onClick: () => void;
  className?: string;
};

export function IconButton({ icon, label, keys, on, disabled, onClick, className }: ButtonProps) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={on}
      title={keys ? `${label} (${keys})` : label}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "flex size-8 shrink-0 items-center justify-center hover:bg-muted disabled:opacity-40 disabled:hover:bg-transparent",
        on && "bg-primary text-primary-foreground hover:bg-primary",
        className,
      )}
    >
      <svg viewBox="0 0 20 20" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
        <path d={ICONS[icon]} />
      </svg>
    </button>
  );
}

type ToolbarProps = {
  tool: Tool | null;
  onTool: (tool: Tool | null) => void;
  magnet: boolean;
  onMagnet: () => void;
  hidden: boolean;
  onHidden: () => void;
  count: number;
  onUndo?: () => void;
  onRemoveAll: () => void;
};

/** The drawing tools, on the left of the chart. */
export function Toolbar(p: ToolbarProps) {
  return (
    <div role="toolbar" aria-label="Drawing tools" aria-orientation="vertical" className="flex w-10 shrink-0 flex-col items-center gap-0.5 overflow-y-auto border-r py-1">
      <IconButton icon="cursor" label="Move and select" keys="Esc" on={!p.tool} onClick={() => p.onTool(null)} />
      {TOOLS.map(({ id, label, key }) => (
        <IconButton key={id} icon={id} label={label} keys={key && `Alt+${key}`} on={p.tool === id} onClick={() => p.onTool(id)} />
      ))}
      <hr className="my-1 w-6" />
      <IconButton icon="magnet" label="Magnet: snap to open, high, low and close" on={p.magnet} onClick={p.onMagnet} />
      <IconButton icon="hide" label={p.hidden ? "Show the drawings" : "Hide the drawings"} on={p.hidden} disabled={!p.count} onClick={p.onHidden} />
      <IconButton icon="undo" label="Undo" keys="Ctrl+Z" disabled={!p.onUndo} onClick={() => p.onUndo?.()} />
      <IconButton icon="remove" label="Remove all drawings" disabled={!p.count} onClick={p.onRemoveAll} />
    </div>
  );
}

type ShapeBarProps = { shape: Shape; onChange: (shape: Shape) => void; onRemove: () => void };

/** The look of the selected drawing. */
export function ShapeBar({ shape, onChange, onRemove }: ShapeBarProps) {
  return (
    <div role="group" aria-label="Selected drawing" className="absolute top-2 left-1/2 z-10 flex -translate-x-1/2 items-center gap-2 border bg-card px-2 shadow-lg shadow-black">
      <span>{TOOLS.find((t) => t.id === shape.tool)?.label}</span>
      <input
        type="color"
        aria-label="Colour"
        title="Colour"
        value={shape.colour}
        onChange={(e) => onChange({ ...shape, colour: e.target.value })}
        className="h-6 w-8 cursor-pointer bg-transparent"
      />
      {shape.tool !== "text" &&
        [1, 2, 3, 4].map((width) => (
          <button
            key={width}
            type="button"
            aria-label={`Line width ${width}`}
            title={`Line width ${width}`}
            aria-pressed={shape.width === width}
            onClick={() => onChange({ ...shape, width })}
            className={cn("flex h-6 w-6 items-center justify-center hover:bg-muted", shape.width === width && "bg-primary text-primary-foreground")}
          >
            <span className="w-4 bg-current" style={{ height: width }} />
          </button>
        ))}
      <IconButton icon="remove" label="Remove" keys="Delete" onClick={onRemove} />
    </div>
  );
}

type ViewProps = { shown: boolean; onZoom: (factor: number) => void; onScroll: (part: number) => void; onReset: () => void };

/** Zoom, scroll and reset, at the bottom of the chart while the mouse is near them. */
export function ViewButtons({ shown, onZoom, onScroll, onReset }: ViewProps) {
  const group = (children: ReactNode) => <div className="flex gap-1">{children}</div>;
  const look = "border bg-card";
  return (
    <div
      role="group"
      aria-label="View"
      className={cn(
        "absolute bottom-10 left-1/2 z-10 flex -translate-x-1/2 gap-4 transition-opacity focus-within:opacity-100",
        shown ? "opacity-100" : "pointer-events-none opacity-0",
      )}
    >
      {group(
        <>
          <IconButton icon="out" label="Zoom out" className={look} onClick={() => onZoom(1.25)} />
          <IconButton icon="in" label="Zoom in" className={look} onClick={() => onZoom(0.8)} />
        </>,
      )}
      {group(
        <>
          <IconButton icon="left" label="Scroll to the left" className={look} onClick={() => onScroll(-0.2)} />
          <IconButton icon="right" label="Scroll to the right" className={look} onClick={() => onScroll(0.2)} />
        </>,
      )}
      <IconButton icon="reset" label="Reset chart view" keys="Alt+R" className={look} onClick={onReset} />
    </div>
  );
}
