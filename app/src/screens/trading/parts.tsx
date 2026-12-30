import type { ReactNode } from "react";
import type { Instrument } from "@/lib/api";
import { type Market, openMarket, RESULTS, rText, type SignalRow, tone } from "@/lib/trading";
import { cn } from "@/lib/utils";

export function SideMark({ side }: { side: 1 | -1 }) {
  return <span className={cn("font-semibold", side > 0 ? "text-positive" : "text-destructive")}>{side > 0 ? "▲ Buy" : "▼ Sell"}</span>;
}

/** The name of a market. A click opens its own page. */
export function MarketName({ market, instruments }: { market: Market; instruments: Instrument[] }) {
  return (
    <button type="button" title={`${market.name}: open its page`} className="font-semibold hover:text-primary" onClick={(e) => { e.stopPropagation(); openMarket(market, instruments); }}>
      {market.symbol}
    </button>
  );
}

export function Outcome({ row: { result, r, late, moved_at } }: { row: Pick<SignalRow, "result" | "r" | "late" | "moved_at"> }) {
  return (
    <>
      {result === null ? <span className="text-primary">{moved_at ? "Open, stop at entry" : "Open"}</span> : <>{RESULTS[result]} <span className={tone(result === "even" ? 0 : r)}>{result !== "void" && rText(r)}</span></>}
      {late && <span className="ml-2 text-urgent" title="The app was not running when it came, so no account traded it.">Missed</span>}
    </>
  );
}

export function Tile({ name, children, className }: { name: string; children: ReactNode; className?: string }) {
  return (
    <div className="surface min-w-0 px-4 py-3">
      <p className="text-muted-foreground">{name}</p>
      <p className={cn("truncate text-lg font-semibold", className)}>{children}</p>
    </div>
  );
}
export const TILES = "grid grid-cols-[repeat(auto-fit,minmax(10rem,1fr))] gap-2";

export function Problem({ children }: { children: string }) {
  return children ? <p role="alert" className="surface px-3 py-1.5 text-destructive">{children}</p> : null;
}

/** 2nd, 3rd, 11th, 21st */
export const nth = (n: number) => `${n}${(n % 100 > 10 && n % 100 < 14) ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
