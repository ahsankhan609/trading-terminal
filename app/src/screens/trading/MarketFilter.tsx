import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { panel, useClosing } from "@/components/panel";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Market } from "@/lib/trading";
import { cn } from "@/lib/utils";

type Choice = Pick<Market, "symbol" | "name" | "broker_symbol">;
const ALL: Choice = { symbol: "", name: "All instruments", broker_symbol: "" };
const LIST = "market-filter";

/** Those that fit the text, the best first: the ticker begins with it, then a word of the name, then the rest. */
function search(choices: Choice[], text: string): Choice[] {
  const wanted = text.trim().toLowerCase();
  if (!wanted) return [ALL, ...choices];
  const rank = (c: Choice) => {
    const [symbol, name] = [c.symbol.toLowerCase(), c.name.toLowerCase()];
    if (symbol === wanted) return 0;
    if (symbol.startsWith(wanted) || c.broker_symbol.toLowerCase().startsWith(wanted)) return 1;
    if (` ${name}`.includes(` ${wanted}`)) return 2;
    return symbol.includes(wanted) || name.includes(wanted) ? 3 : 4;
  };
  return choices.filter((c) => rank(c) < 4).sort((a, b) => rank(a) - rank(b));
}

type Props = { symbols: string[]; value: string; onChange: (symbol: string) => void };

/** Chooses one instrument or all, with a search by ticker or name. */
export function MarketFilter({ symbols, value, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const [markets, setMarkets] = useState<Market[]>([]);
  const box = useClosing(open, () => setOpen(false));
  const opener = useRef<HTMLButtonElement>(null);
  // Without the names, the search still finds the tickers.
  useEffect(() => void api.strategy().then((s) => setMarkets(s.markets), () => {}), []);
  useEffect(() => {
    if (open) document.getElementById(`${LIST}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active]);

  const choices = symbols.map((symbol): Choice => markets.find((m) => m.symbol === symbol) ?? { symbol, name: "", broker_symbol: "" });
  const found = search(choices, text);

  function toggle() {
    setText("");
    setActive(value ? symbols.indexOf(value) + 1 : 0);
    setOpen(!open);
  }
  function close() {
    setOpen(false);
    opener.current?.focus();
  }
  function pick(choice: Choice) {
    onChange(choice.symbol);
    close();
  }
  function onKey(event: KeyboardEvent) {
    if (event.key === "ArrowDown") setActive(Math.max(0, Math.min(active + 1, found.length - 1)));
    else if (event.key === "ArrowUp") setActive(Math.max(active - 1, 0));
    else if (event.key === "Enter") found[active] && pick(found[active]);
    else if (event.key === "Escape") {
      event.stopPropagation();
      close();
    } else return;
    event.preventDefault();
  }

  return (
    <div ref={box} className="relative">
      <button
        ref={opener}
        type="button"
        aria-label={`Instrument: ${value || ALL.name}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={toggle}
        className="flex h-9 w-44 items-center justify-between gap-2 rounded-md border border-input bg-card px-2.5 hover:border-strong"
      >
        <span className="truncate">{value || ALL.name}</span>
        <svg aria-hidden viewBox="0 0 10 6" className="h-1.5 w-2.5 shrink-0 fill-none stroke-current" strokeWidth="1.5">
          <path d="M1 1l4 4 4-4" />
        </svg>
      </button>
      {open && (
        <div className={cn(panel, "left-0 w-80 max-w-[80vw] p-2")}>
          <Input
            autoFocus
            role="combobox"
            aria-label="Search for an instrument by ticker or name"
            aria-expanded
            aria-controls={LIST}
            aria-activedescendant={found.length ? `${LIST}-${active}` : undefined}
            autoComplete="off"
            spellCheck={false}
            placeholder="Ticker or name"
            value={text}
            onChange={(e) => { setText(e.target.value); setActive(0); }}
            onKeyDown={onKey}
          />
          {!found.length && <p role="status" className="px-3 pt-3 pb-1.5">No instrument fits “{text.trim()}”.</p>}
          {/* Keeps the focus in the text field. */}
          <ul id={LIST} role="listbox" aria-label="Instruments" onMouseDown={(e) => e.preventDefault()} className="mt-2 max-h-[min(24rem,50vh)] overflow-y-auto empty:hidden">
            {found.map((c, i) => (
              <li
                key={c.symbol}
                id={`${LIST}-${i}`}
                role="option"
                aria-selected={c.symbol === value}
                title={c.name}
                onClick={() => pick(c)}
                onMouseMove={() => setActive(i)}
                className={cn("flex cursor-pointer gap-3 rounded-md px-3 py-1.5", i === active && "bg-muted", c.symbol === value && "text-primary")}
              >
                {c.symbol && <span className="w-16 shrink-0 font-semibold">{c.symbol}</span>}
                <span className={cn("truncate", c.symbol && c.symbol !== value && "text-muted-foreground")}>{c.name}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
