import { type ReactNode, useMemo, useState } from "react";
import { panel, useClosing } from "@/components/panel";
import { SymbolField } from "@/components/SymbolField";
import { api, type Instrument, type Offered } from "@/lib/api";
import { cn } from "@/lib/utils";

type Props = {
  label: string;
  children: ReactNode;
  instruments: Instrument[];
  onPick: (symbol: string) => void;
  className?: string;
};

/** A button that opens the watchlist and the search. What is not in the watchlist yet is added to it. */
export function SymbolPicker({ label, children, instruments, onPick, className }: Props) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  const atEnd = open && box.current!.getBoundingClientRect().left > window.innerWidth / 2;
  const first = useMemo(
    () => instruments.map((i): Offered => ({ ...i, label: i.symbol, source: "icmarkets", loaded: null, added_as: i.symbol })),
    [instruments],
  );
  return (
    <div ref={box} className="relative shrink-0">
      <button type="button" aria-label={label} title={label} aria-expanded={open} onClick={() => setOpen(!open)} className={className}>
        {children}
      </button>
      {open && (
        <div className={cn(panel, "w-96 max-w-[50vw] min-w-72 text-base", atEnd ? "right-0" : "left-0")}>
          <SymbolField
            label={label}
            first={first}
            onChoose={async (choice) => onPick(choice.added_as ?? (await api.addInstrument(choice)).symbol)}
            onClose={() => setOpen(false)}
          />
        </div>
      )}
    </div>
  );
}
