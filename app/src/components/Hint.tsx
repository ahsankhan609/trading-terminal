import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";

const WIDTH = 420;
const GAP = 6;
const EDGE = 8; // kept free at the edge of the window

type Props = {
  /** Made only when it is shown. */
  tip: () => ReactNode;
  children: ReactNode;
  className?: string;
  width?: number;
  /** Also shown with the keyboard and by a click. Not for something inside a button or a row that is clicked. */
  focusable?: boolean;
};

/** Shows more about something while the mouse is on it. */
export function Hint({ tip, children, className, width, focusable }: Props) {
  const [anchor, setAnchor] = useState<DOMRect | null>(null);
  const hide = () => setAnchor(null);
  const show = (element: Element) => setAnchor(element.getBoundingClientRect());
  return (
    <span
      tabIndex={focusable ? 0 : undefined}
      className={cn("cursor-help", focusable && "underline decoration-muted-foreground decoration-dotted underline-offset-4 hover:text-primary", className)}
      onPointerEnter={(e) => show(e.currentTarget)}
      onPointerLeave={hide}
      onPointerDown={focusable ? undefined : hide}
      onWheel={hide}
      onFocus={focusable ? (e) => show(e.currentTarget) : undefined}
      onBlur={hide}
      onKeyDown={focusable ? (e) => e.key === "Escape" && hide() : undefined}
    >
      {children}
      {anchor && createPortal(<Box anchor={anchor} width={width}>{tip()}</Box>, document.body)}
    </span>
  );
}

function Box({ anchor, width: wanted = WIDTH, children }: { anchor: DOMRect; width?: number; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState<number | null>(null);

  useLayoutEffect(() => {
    const height = box.current!.offsetHeight;
    const below = anchor.bottom + GAP;
    const fits = below + height <= window.innerHeight - EDGE;
    const above = anchor.top - GAP - height;
    // Where neither side has room, as low as it goes without losing its end.
    setTop(fits ? below : above >= EDGE ? above : Math.max(EDGE, window.innerHeight - EDGE - height));
  }, [anchor, children]);

  const width = Math.min(wanted, window.innerWidth - 2 * EDGE);
  return (
    <div
      ref={box}
      role="tooltip"
      style={{
        width,
        top: top ?? 0,
        left: Math.max(EDGE, Math.min(anchor.left, window.innerWidth - width - EDGE)),
        visibility: top === null ? "hidden" : "visible",
      }}
      className="pop pointer-events-none fixed z-50 rounded-lg border border-input bg-popover p-3 text-left font-normal whitespace-normal text-foreground shadow-float"
    >
      {children}
    </div>
  );
}
