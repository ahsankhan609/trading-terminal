import { type KeyboardEvent, useEffect, useState } from "react";
import { api, type Offered } from "@/lib/api";
import { cn } from "@/lib/utils";

const CLASS_NAME: Record<Offered["asset_class"], string> = {
  metal: "Metal",
  energy: "Energy",
  index: "Index",
  fx: "Forex",
  rate: "Rate",
  stock: "Stock",
  fund: "Fund",
  crypto: "Crypto",
  other: "Other",
};

const NONE: Offered[] = [];

/** Everything that can be watched and matches `text`, or `first` while there is no text. */
export function useSymbolSearch(text: string, first = NONE) {
  const search = text.trim();
  const [results, setFound] = useState<Offered[]>([]);
  const found = search ? results : first;
  const [active, setActive] = useState(0);
  const [message, setMessage] = useState("");

  useEffect(() => {
    setActive(0);
    if (!search) {
      setFound([]);
      setMessage("");
      return;
    }
    let stale = false;
    async function run() {
      try {
        const list = await api.searchSymbols(search);
        if (stale) return;
        setFound(list);
        setMessage(list.length ? "" : `Nothing found for “${search}”.`);
      } catch (error) {
        if (stale) return;
        setFound([]);
        setMessage((error as Error).message);
        timer = window.setTimeout(run, 2000); // MT5 may still be starting
      }
    }
    let timer = window.setTimeout(run, 120);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [search]);

  /** Moves through the results. Returns false for any other key. */
  function onArrowKey(event: KeyboardEvent) {
    if (event.key === "ArrowDown") setActive((i) => Math.max(0, Math.min(i + 1, found.length - 1)));
    else if (event.key === "ArrowUp") setActive((i) => Math.max(i - 1, 0));
    else return false;
    event.preventDefault();
    return true;
  }

  return { found, active, setActive, message, setMessage, onArrowKey };
}

type ListProps = {
  id: string;
  found: Offered[];
  active: number;
  onActive: (index: number) => void;
  onChoose: (choice: Offered) => void;
  className?: string;
};

export function SymbolList({ id, found, active, onActive, onChoose, className }: ListProps) {
  useEffect(() => {
    document.getElementById(`${id}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active, id]);
  return (
    <ul
      id={id}
      role="listbox"
      aria-label="Instruments found"
      // Keeps the focus in the text field, so that the list does not close before the click.
      onMouseDown={(e) => e.preventDefault()}
      className={cn("overflow-y-auto", className)}
    >
      {found.map((f, i) => (
        <li
          key={`${f.source} ${f.symbol}`}
          id={`${id}-${i}`}
          role="option"
          aria-selected={i === active}
          title={f.name}
          onClick={() => onChoose(f)}
          onMouseMove={() => onActive(i)}
          className={cn("cursor-pointer rounded-md px-3 py-1.5", i === active && "bg-muted")}
        >
          <span className="flex justify-between gap-2">
            <span className="truncate font-semibold">
              {f.added_as ?? f.label}
              {f.added_as && f.added_as !== f.label && (
                <span className="font-normal text-muted-foreground"> {f.label}</span>
              )}
            </span>
            <span className="shrink-0 text-muted-foreground">
              {f.loaded !== null && (
                <span className={cn("mr-2", f.loaded === 100 ? "text-positive" : "text-primary")} title="How much of its price history is on this laptop">
                  {f.loaded === 100 ? "ready" : `${f.loaded}% loaded`}
                </span>
              )}
              {f.added_as ? "In the list" : CLASS_NAME[f.asset_class]}
            </span>
          </span>
          <span className="block truncate text-muted-foreground">{f.name}</span>
        </li>
      ))}
    </ul>
  );
}
