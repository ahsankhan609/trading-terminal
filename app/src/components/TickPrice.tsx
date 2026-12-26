import { useEffect, useRef } from "react";

/** A price that flashes green when it rises and red when it falls. */
export function TickPrice({ value, text }: { value: number; text: string }) {
  const element = useRef<HTMLSpanElement>(null);
  const previous = useRef(value);
  useEffect(() => {
    const before = previous.current;
    previous.current = value;
    if (value === before) return;
    const colour = value > before ? "var(--positive)" : "var(--destructive)";
    const flash = `color-mix(in srgb, ${colour} 40%, transparent)`;
    element.current?.animate(
      [{ backgroundColor: flash }, { backgroundColor: flash, offset: 0.3 }, { backgroundColor: "transparent" }],
      700,
    );
  }, [value]);
  return <span ref={element} className="-mx-1 rounded-sm px-1">{text}</span>;
}
