import { useEffect, useRef } from "react";

/** A price that flashes green when it rises and red when it falls. */
export function TickPrice({ value, text, active }: { value: number; text: string; active: boolean }) {
  const element = useRef<HTMLSpanElement>(null);
  const previous = useRef(value);
  useEffect(() => {
    const before = previous.current;
    previous.current = value;
    if (value === before) return;
    const colour = value > before ? "var(--positive)" : "var(--destructive)";
    // The selected row is already bright, so only the full colour shows on it.
    const flash = `color-mix(in srgb, ${colour} ${active ? 100 : 50}%, transparent)`;
    element.current?.animate(
      [{ backgroundColor: flash }, { backgroundColor: flash, offset: 0.3 }, { backgroundColor: "transparent" }],
      700,
    );
    // Selecting a row must not flash it, so `active` is left out on purpose.
  }, [value]);
  return <span ref={element} className="-mx-1 px-1">{text}</span>;
}
