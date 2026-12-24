import type { Instrument } from "@/lib/api";
import { cn } from "@/lib/utils";

const GROUPS = [
  { title: "Metals", match: (i: Instrument) => i.asset_class === "metal" },
  { title: "Energy", match: (i: Instrument) => i.asset_class === "energy" },
  { title: "Indices", match: (i: Instrument) => i.asset_class === "index" && !i.is_reference },
  { title: "Forex", match: (i: Instrument) => i.asset_class === "fx" },
  { title: "Reference", match: (i: Instrument) => i.is_reference },
];

type Props = { instruments: Instrument[]; selected: string; onSelect: (symbol: string) => void };

export function Markets({ instruments, selected, onSelect }: Props) {
  const current = instruments.find((i) => i.symbol === selected);
  return (
    <div className="flex h-full">
      <section aria-label="Watchlist" className="w-80 shrink-0 overflow-y-auto border-r">
        {GROUPS.map((group) => (
          <div key={group.title}>
            <h2 className="border-b bg-muted px-3 py-1 font-semibold text-muted-foreground">{group.title}</h2>
            {instruments.filter(group.match).map((i) => (
              <button
                key={i.symbol}
                type="button"
                aria-pressed={i.symbol === selected}
                onClick={() => onSelect(i.symbol)}
                className={cn(
                  "flex w-full gap-3 border-b px-3 py-1 text-left hover:bg-muted",
                  i.symbol === selected && "bg-primary text-primary-foreground hover:bg-primary",
                )}
              >
                <span className="w-16 shrink-0 font-semibold">{i.symbol}</span>
                <span className="truncate">{i.name}</span>
              </button>
            ))}
          </div>
        ))}
      </section>
      {current && (
        <section className="min-w-0 flex-1 p-4">
          <h1 className="text-xl font-semibold text-primary">{current.symbol}</h1>
          <p className="text-muted-foreground">{current.name}</p>
          <p className="mt-6 max-w-[60ch]">
            No prices yet. Phase 1 loads history and live quotes from MetaTrader 5, and Phase 2 puts the chart here.
          </p>
        </section>
      )}
    </div>
  );
}
