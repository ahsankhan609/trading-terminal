import type { ReactNode } from "react";
import { PageLink } from "@/components/PageLink";
import { Button } from "@/components/ui/button";
import { instrumentPath } from "@/lib/address";
import type { Instrument } from "@/lib/api";
import { ENDINGS, type Market, openMarket, RESULTS, rText, type SessionKey, SESSIONS, SHORT_ENDINGS, type SignalRow, tone, whichOf } from "@/lib/trading";
import { cn } from "@/lib/utils";

export function SideMark({ side }: { side: 1 | -1 }) {
  return <span className={cn("font-semibold", side > 0 ? "text-positive" : "text-destructive")}>{side > 0 ? "▲ Buy" : "▼ Sell"}</span>;
}

/** In which session a trade was made. */
export function SessionMark({ session }: { session: SessionKey }) {
  const { name, place, box } = SESSIONS[session];
  return <span className="relative z-10 rounded-md border border-border bg-muted/40 px-2 py-0.5 whitespace-nowrap" title={`Its box is from ${box}, ${place} time`}>{name}</span>;
}

/** The name of a market. A click opens its own page. */
export function MarketName({ market, instruments }: { market: Market; instruments: Instrument[] }) {
  return (
    <PageLink to={instrumentPath(whichOf(market, instruments))} title={`${market.name}: open its page`} className="relative z-10 font-semibold hover:text-primary" onOpen={() => openMarket(market, instruments)}>
      {market.symbol}
    </PageLink>
  );
}

export function Outcome({ row: { result, ended_by, r, late, skipped, moved_at, ran_at } }: { row: Pick<SignalRow, "result" | "ended_by" | "r" | "late" | "skipped" | "moved_at" | "ran_at"> }) {
  return (
    <>
      {result === null ? <span className="text-primary">{ran_at ? "Following, past 1.5R" : moved_at ? "Open, half closed at 1R" : "Open"}</span> : <><span title={ended_by ? ENDINGS[ended_by] : undefined} className="relative z-10">{ended_by === "emergency" || (ended_by === "session" && result !== "win") ? SHORT_ENDINGS[ended_by] : RESULTS[result]}</span> <span className={tone(r)}>{result !== "void" && rText(r)}</span></>}
      {late && <span className="relative z-10 ml-2 text-urgent" title="It was found too late, so no account traded it: the app was not running, or the instrument was added afterwards.">Missed</span>}
      {skipped && <span className="relative z-10 ml-2 text-news" title={`Not traded, but counted here.\n${skipped}`}>Skipped</span>}
    </>
  );
}

export function Panel({ title, about, side, children, className }: { title: string; about?: ReactNode; side?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("surface min-w-0 p-4", className)}>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div>
          <h2 className="font-semibold">{title}</h2>
          {about && <p className="max-w-[90ch] text-muted-foreground">{about}</p>}
        </div>
        {side}
      </div>
      {children}
    </section>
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
/** Which rows are shown, and the way to the others. Nothing when all fit on one page. */
export function Pager({ skip, shown, count, size, onSkip }: { skip: number; shown: number; count: number; size: number; onSkip: (skip: number) => void }) {
  if (count <= size) return null;
  const number = (n: number) => n.toLocaleString("en-US");
  return (
    <div className="flex items-center gap-3 px-1 text-muted-foreground">
      {number(skip + 1)} to {number(Math.min(skip + shown, count))} of {number(count)}
      <Button variant="outline" disabled={!skip} onClick={() => onSkip(Math.max(0, skip - size))}>Newer</Button>
      <Button variant="outline" disabled={skip + shown >= count} onClick={() => onSkip(skip + size)}>Older</Button>
    </div>
  );
}

export const TILES = "grid grid-cols-[repeat(auto-fit,minmax(10rem,1fr))] gap-2";

export function Problem({ children }: { children: string }) {
  return children ? <p role="alert" className="surface px-3 py-1.5 text-destructive">{children}</p> : null;
}

/** 2nd, 3rd, 11th, 21st */
export const nth = (n: number) => `${n}${(n % 100 > 10 && n % 100 < 14) ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
