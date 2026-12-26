import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";

const WIDTH = 420;
const GAP = 6;
const EDGE = 8; // kept free at the edge of the window
const PATIENCE = 300; // milliseconds in which the mouse can go from the text into the box

let closeOpen: (() => void) | null = null; // of the box that is open, so that there is only one

type Props = {
  /** Made only when it is shown. */
  tip: () => ReactNode;
  children: ReactNode;
  className?: string;
  width?: number;
  /** Also shown with the keyboard and by a click. Not for something inside a button or a row that is clicked. */
  focusable?: boolean;
  /** The mouse can go into the box, because something in it can be clicked. */
  enter?: boolean;
};

/** Shows more about something while the mouse is on it. */
export function Hint({ tip, children, className, width, focusable, enter }: Props) {
  const [anchor, setAnchor] = useState<DOMRect | null>(null);
  const timer = useRef<number>(undefined);
  const close = useRef(() => {
    window.clearTimeout(timer.current);
    setAnchor(null);
  });
  const hide = close.current;
  const show = (element: Element) => {
    window.clearTimeout(timer.current);
    if (closeOpen !== hide) closeOpen?.();
    closeOpen = hide;
    setAnchor(element.getBoundingClientRect());
  };
  const leave = () => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(hide, PATIENCE);
  };
  useEffect(() => () => {
    window.clearTimeout(timer.current);
    if (closeOpen === hide) closeOpen = null;
  }, [hide]);
  return (
    <span
      tabIndex={focusable ? 0 : undefined}
      className={cn("cursor-help", focusable && "underline decoration-muted-foreground decoration-dotted underline-offset-4 hover:text-primary", className)}
      onPointerEnter={(e) => show(e.currentTarget)}
      onPointerLeave={enter ? leave : hide}
      // React also reports here what happens in the box. A click in it has to arrive first.
      onPointerDown={focusable ? undefined : (e) => e.currentTarget.contains(e.target as Node) && hide()}
      onWheel={hide}
      onFocus={focusable ? (e) => show(e.currentTarget) : undefined}
      onBlur={enter ? undefined : hide}
      onKeyDown={focusable ? (e) => e.key === "Escape" && hide() : undefined}
    >
      {children}
      {anchor && createPortal(<Box anchor={anchor} width={width} enter={enter}>{tip()}</Box>, document.body)}
    </span>
  );
}

function Box({ anchor, width: wanted = WIDTH, enter, children }: { anchor: DOMRect; width?: number; enter?: boolean; children: ReactNode }) {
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
      role={enter ? "group" : "tooltip"}
      style={{
        width,
        top: top ?? 0,
        left: Math.max(EDGE, Math.min(anchor.left, window.innerWidth - width - EDGE)),
        visibility: top === null ? "hidden" : "visible",
      }}
      className={cn(
        "pop fixed z-50 rounded-lg border border-input bg-popover p-3 text-left font-normal whitespace-normal text-foreground shadow-float",
        enter ? "cursor-default" : "pointer-events-none",
      )}
    >
      {children}
    </div>
  );
}
