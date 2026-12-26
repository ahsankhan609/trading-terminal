import { useState } from "react";
import { SymbolField } from "@/components/SymbolField";
import type { Offered } from "@/lib/api";

/** Results open below the last line of the list, so it has to scroll to show them. */
const scrollTo = (box: HTMLDivElement | null) => {
  if (!box) return;
  const observer = new ResizeObserver(() => box.scrollIntoView({ block: "nearest" }));
  observer.observe(box);
  return () => observer.disconnect();
};

/** The last line of the watchlist: click it, type a name, and choose what to add. */
export function AddInstrument({ onAdd }: { onAdd: (found: Offered) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex w-full gap-2 rounded-md px-2.5 py-1.5 text-left text-muted-foreground hover:bg-muted hover:text-foreground"
      >
        <span aria-hidden className="text-positive">+</span> Click to add…
      </button>
    );
  }
  return (
    <div
      ref={scrollTo}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <SymbolField label="Add an instrument" onChoose={onAdd} onClose={() => setOpen(false)} />
    </div>
  );
}
