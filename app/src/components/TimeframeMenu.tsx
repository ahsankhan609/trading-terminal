import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { panel, useClosing } from "@/components/panel";
import type { Timeframe } from "@/lib/api";
import { findTimeframes, TIMEFRAMES } from "@/lib/bars";
import { cn } from "@/lib/utils";

const FAVOURITES = "chart-favourites";
const FIRST: Timeframe[] = ["5m", "15m", "30m", "1d", "1w"];
const GROUPS = [
  { name: "Minutes", from: 0, below: 3600 },
  { name: "Hours", from: 3600, below: 86400 },
  { name: "Days", from: 86400, below: Infinity },
];
const CHOSEN = "bg-selected font-semibold text-primary hover:bg-selected";

/** The saved list in the order of length, without what is not a timeframe. */
function savedFavourites(): Timeframe[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(FAVOURITES) ?? "null");
    if (Array.isArray(saved)) return TIMEFRAMES.filter((t) => saved.includes(t.id)).map((t) => t.id);
  } catch {
    // Not a list. The first one is used.
  }
  return FIRST;
}

/** The favourites, the same in all windows. */
function useFavourites() {
  const [favourites, setFavourites] = useState(savedFavourites);
  useEffect(() => {
    const take = () => setFavourites(savedFavourites());
    window.addEventListener("storage", take);
    return () => window.removeEventListener("storage", take);
  }, []);
  const toggle = (id: Timeframe) => {
    const next = TIMEFRAMES.filter((t) => (t.id === id) !== favourites.includes(t.id)).map((t) => t.id);
    localStorage.setItem(FAVOURITES, JSON.stringify(next));
    setFavourites(next);
  };
  return [favourites, toggle] as const;
}

/** The favourite timeframes as buttons, and a menu with all of them. */
export function TimeframeMenu({ value, onPick }: { value: Timeframe; onPick: (timeframe: Timeframe) => void }) {
  const [favourites, toggle] = useFavourites();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const box = useClosing(open, () => setOpen(false));
  const opener = useRef<HTMLButtonElement>(null);
  const found = findTimeframes(query);
  const other = favourites.includes(value) ? undefined : TIMEFRAMES.find((t) => t.id === value)?.label;

  function close() {
    setOpen(false);
    opener.current?.focus();
  }
  function pick(timeframe: Timeframe) {
    onPick(timeframe);
    close();
  }
  function escape(event: KeyboardEvent) {
    if (!open || event.key !== "Escape") return;
    event.stopPropagation();
    close();
  }

  return (
    <div ref={box} onKeyDown={escape} className="relative flex min-w-0 items-center gap-0.5">
      <div role="group" aria-label="Timeframe" className="flex min-w-0 gap-0.5 overflow-x-auto">
        {TIMEFRAMES.filter((t) => favourites.includes(t.id)).map((t) => (
          <button
            key={t.id}
            type="button"
            aria-pressed={t.id === value}
            onClick={() => onPick(t.id)}
            className={cn("h-8 min-w-8 shrink-0 px-1.5 hover:bg-muted", t.id === value && CHOSEN)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <button
        ref={opener}
        type="button"
        aria-expanded={open}
        aria-label={other ? `All timeframes, ${other} is shown` : "All timeframes"}
        title="All timeframes"
        onClick={() => {
          setQuery("");
          setOpen(!open);
        }}
        className={cn("flex h-8 min-w-7 shrink-0 items-center justify-center gap-1 px-1.5 hover:bg-muted", open && "bg-muted", other && CHOSEN)}
      >
        {other}
        <svg aria-hidden viewBox="0 0 10 6" className="h-1.5 w-2.5 fill-none stroke-current" strokeWidth="1.5">
          <path d="M1 1l4 4 4-4" />
        </svg>
      </button>
      {open && (
        <div role="dialog" aria-label="Chart interval" className={cn(panel, "left-0 max-h-[75vh] w-80 space-y-3 overflow-y-auto p-3")}>
          <h2 className="font-semibold">Chart interval</h2>
          <input
            autoFocus
            type="search"
            aria-label="Search for a timeframe"
            placeholder="Such as 45m, 2h or 1M"
            autoComplete="off"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && found[0]) {
                e.preventDefault();
                pick(found[0].id);
              }
            }}
            className="h-9 w-full border border-input bg-background px-2 outline-none focus:border-primary"
          />
          {found.length === 0 && <p role="status">There is no such timeframe.</p>}
          {GROUPS.map(({ name, from, below }) => {
            const own = TIMEFRAMES.filter((t) => found.includes(t) && t.seconds >= from && t.seconds < below);
            if (!own.length) return null;
            return (
              <section key={name} aria-label={name}>
                <h3 className="mb-1 text-muted-foreground">{name}</h3>
                <div className="grid grid-cols-4 gap-1">
                  {own.map((t) => {
                    const favourite = favourites.includes(t.id);
                    return (
                      <div key={t.id} className="group flex min-w-0">
                        <button
                          type="button"
                          aria-pressed={t.id === value}
                          onClick={() => pick(t.id)}
                          className={cn("h-8 min-w-0 flex-1 hover:bg-muted", t.id === value && CHOSEN)}
                        >
                          {t.label}
                        </button>
                        <button
                          type="button"
                          aria-pressed={favourite}
                          aria-label={favourite ? `Remove ${t.label} from favourites` : `Add ${t.label} to favourites`}
                          title={favourite ? "Remove from favourites" : "Add to favourites"}
                          onClick={() => toggle(t.id)}
                          className={cn(
                            "flex h-8 w-5 shrink-0 items-center justify-center hover:bg-muted",
                            favourite ? "text-primary" : "text-muted-foreground opacity-0 group-hover:opacity-100 focus-visible:opacity-100",
                          )}
                        >
                          <svg aria-hidden viewBox="0 0 24 24" className={cn("size-3.5 stroke-current", favourite ? "fill-current" : "fill-none")} strokeWidth="2" strokeLinejoin="round">
                            <path d="M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3l-5.6 2.9 1.1-6.2L3 9.6l6.2-.9z" />
                          </svg>
                        </button>
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
