import { useEffect, useState } from "react";
import { PageLink } from "@/components/PageLink";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { screenPath } from "@/lib/address";
import { api, type Instrument } from "@/lib/api";
import { formatShort } from "@/lib/time";
import { averageOf, type Count, percent, rateOf, rText, SESSION_KEYS, type SessionKey, SESSIONS, type SignalFilters, type SignalPage, tone, usePolled, winRate } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD } from "@/screens/macro/parts";
import { Dashboard } from "@/screens/trading/Dashboard";
import { OpenedSignalPage } from "@/screens/trading/OpenedSignal";
import { Guide } from "@/screens/trading/Guide";
import { MarketFilter } from "@/screens/trading/MarketFilter";
import { MarketName, nth, Outcome, Problem, SessionMark, SideMark, Tile, TILES } from "@/screens/trading/parts";
import { ReviewPage } from "@/screens/trading/Review";
import { StrategyPage } from "@/screens/trading/Strategy";

type Props = {
  /** "orb", "dashboard", "review", or the number of the signal that is open. */
  part: string;
  onPart: (part: string) => void;
  onAccount: (id: number) => void;
  /** Back to the account from which a trade was opened. */
  onReturn: (() => void) | null;
  version: number | undefined;
  instruments: Instrument[];
  timezone: string;
};
const NONE: SignalFilters = { symbol: "", session: "", side: "", result: "", skip: 0 };

/** What ORB found in all its sessions, the newest first. */
export function Signals({ part, onPart, onAccount, onReturn, version, instruments, timezone }: Props) {
  const [filters, setFilters] = useState(NONE);
  const shared = { instruments, timezone };
  const id = /^\d+$/.test(part) ? Number(part) : null;
  return (
    <div className="flex h-full flex-col gap-2 px-2">
      <div className="flex shrink-0 items-center gap-2">
      <div role="tablist" aria-label="Signals" className="segmented w-fit">
        <PageLink to={screenPath("signals")} role="tab" aria-selected={part !== "orb" && part !== "dashboard" && part !== "review"} onOpen={() => onPart("")}>Signals</PageLink>
        <PageLink to={screenPath("signals", "dashboard")} role="tab" aria-selected={part === "dashboard"} onOpen={() => onPart("dashboard")}>Dashboard</PageLink>
        <PageLink to={screenPath("signals", "orb")} role="tab" aria-selected={part === "orb"} onOpen={() => onPart("orb")}>ORB strategy</PageLink>
        <PageLink to={screenPath("signals", "review")} role="tab" aria-selected={part === "review"} onOpen={() => onPart("review")}>Review</PageLink>
      </div>
      <Guide />
      </div>
      <div role="tabpanel" className="min-h-0 flex-1 overflow-y-auto rounded-lg pb-2">
        {part === "orb" ? <StrategyPage version={version} {...shared} />
          : part === "review" ? <ReviewPage version={version} onSignal={(next) => onPart(`${next}`)} {...shared} />
          : part === "dashboard" ? <Dashboard version={version} timezone={timezone} onInstrument={(symbol) => {
            setFilters({ ...NONE, symbol });
            onPart("");
          }} />
          : id !== null ? <OpenedSignalPage key={id} id={id} back={onReturn ? "Back to the account" : "All signals"} onBack={onReturn ?? (() => onPart(""))} onSignal={(next) => onPart(`${next}`)} version={version} onAccount={onAccount} {...shared} />
          : <List {...{ filters, version }} onFilters={setFilters} onPart={onPart} {...shared} />}
      </div>
    </div>
  );
}

type ListProps = Pick<Props, "onPart" | "version" | "instruments" | "timezone"> & { filters: SignalFilters; onFilters: (filters: SignalFilters) => void };

function List({ filters, onFilters, onPart, version, instruments, timezone }: ListProps) {
  const { data, error } = usePolled(JSON.stringify([filters, version]), () => api.signals(filters), 15_000);
  const [last, setLast] = useState<SignalPage | null>(null); // stays while the next page loads
  useEffect(() => void (data && setLast(data)), [data]);
  const page = data ?? last;
  if (!page) return error ? <Problem>{error}</Problem> : <div className="surface p-4"><Shapes label="Loading the signals." /></div>;
  const { total, skipped } = page;
  const of = new Map(page.markets.map((m) => [`${m.session} ${m.symbol}`, m]));
  const half = total.buys_half + total.sells_half;
  const inSession = (key: SessionKey) => {
    const all = page.markets.filter((m) => m.session === key);
    const sum = (pick: (m: Count) => number) => all.reduce((n, m) => n + pick(m), 0);
    return { signals: sum((m) => m.buys + m.sells), rate: winRate(sum((m) => m.buys_won + m.sells_won), sum((m) => m.buys_lost + m.sells_lost)) };
  };
  const sessions = { asia: inSession("asia"), london: inSession("london"), "new-york": inSession("new-york") };
  const change = (next: Partial<SignalFilters>) => onFilters({ ...filters, skip: 0, ...next });
  return (
    <div className="space-y-2">
      <Problem>{error}</Problem>
      {page.message && <p role="status" className="surface px-3 py-1.5 text-urgent">{!page.ok && "No new signals now: "}{page.message}</p>}
      <div className={TILES}>
        <Tile name="ORB · win rate">{(total.buys + total.sells).toLocaleString("en-US")} · {percent(rateOf(total), 1)}</Tile>
        {SESSION_KEYS.map((key) => <Tile key={key} name={`${SESSIONS[key].name} · win rate`}>{sessions[key].signals.toLocaleString("en-US")} · {percent(sessions[key].rate, 1)}</Tile>)}
        <Tile name="Buys · win rate">{total.buys} · {percent(winRate(total.buys_won, total.buys_lost))}</Tile>
        <Tile name="Sells · win rate">{total.sells} · {percent(winRate(total.sells_won, total.sells_lost))}</Tile>
        <Tile name="Won below 1.5R">{half}</Tile>
        <Tile name="Average of a trade" className={tone(averageOf(total))}>{rText(averageOf(total))}</Tile>
        <Tile name="Skipped · win rate">{skipped.signals.toLocaleString("en-US")} · {percent(winRate(skipped.won, skipped.lost))}</Tile>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <MarketFilter symbols={page.markets.filter((m) => m.session === "new-york").map((m) => m.symbol)} value={filters.symbol} onChange={(symbol) => change({ symbol })} />
        <Select aria-label="Session" value={filters.session} onChange={(e) => change({ session: e.target.value as SignalFilters["session"] })} className="w-40 bg-card">
          <option value="">All sessions</option>
          {SESSION_KEYS.map((key) => <option key={key} value={key}>{SESSIONS[key].name}</option>)}
        </Select>
        <Select aria-label="Side" value={filters.side} onChange={(e) => change({ side: e.target.value as SignalFilters["side"] })} className="w-40 bg-card">
          <option value="">Buys and sells</option>
          <option value="buy">Only buys</option>
          <option value="sell">Only sells</option>
        </Select>
        <Select aria-label="Result" value={filters.result} onChange={(e) => change({ result: e.target.value as SignalFilters["result"] })} className="w-44 bg-card">
          <option value="">All results</option>
          <option value="open">Still open</option>
          <option value="won">Won, all</option>
          <option value="win">Won with 1.5R or more</option>
          <option value="half">Won below 1.5R</option>
          <option value="loss">Stopped</option>
          <option value="late">Missed</option>
          <option value="skipped">Skipped</option>
        </Select>
        <span className="text-muted-foreground">A signal is won when it reaches 1R, where a half is closed, and ends above zero. A win rate leaves out open signals, and counts missed and skipped ones.{page.read_until && ` Prices are read until ${formatShort(page.read_until, timezone)}.`}</span>
      </div>
      <section className="surface overflow-x-auto py-2">
        {!page.rows.length ? (
          <p className="px-4 py-2">
            {total.buys + total.sells ? "No signal fits these filters." : "There are no signals yet. They come on American trading days, from 10:05 to 15:55 in New York, for six markets also in the London session, and for gold in the Asian one, while this app and MetaTrader 5 are open."}
          </p>
        ) : (
          <table className="w-full">
            <thead>
              <tr className="text-left">
                <th className={HEAD}>Your time</th>
                <th className={HEAD}>UTC</th>
                <th className={HEAD}>Instrument</th>
                <th className={HEAD}>Side</th>
                <th className={HEAD}>Strategy</th>
                <th className={HEAD}>Session</th>
                <th className={HEAD}>Result</th>
                <th className={cn(HEAD, "text-right")} title="All signals of this instrument in this session until now">Signals</th>
                <th className={cn(HEAD, "text-right")}>Buys · win</th>
                <th className={cn(HEAD, "text-right")}>Sells · win</th>
                <th className={cn(HEAD, "text-right")} title="Won without reaching 1.5R: a half was closed at 1R and the rest near the entry, or a share closed with a profit at the end of the day. These are among the won ones.">Below 1.5R</th>
                <th className={cn(HEAD, "text-right")}>Session win rate</th>
              </tr>
            </thead>
            <tbody>
              {page.rows.map((row) => {
                const count = of.get(`${row.session} ${row.symbol}`)!;
                return (
                  <tr key={row.id} onClick={() => onPart(`${row.id}`)} className="relative cursor-pointer border-t border-border/60 hover:bg-muted/50">
                    <td className={CELL}>
                      <PageLink row to={screenPath("signals", `${row.id}`)} className="hover:text-primary" onOpen={() => onPart(`${row.id}`)}>{formatShort(row.at, timezone)}</PageLink>
                    </td>
                    <td className={cn(CELL, "text-muted-foreground")}>{formatShort(row.at, "UTC")}</td>
                    <td className={CELL}><MarketName market={row} instruments={instruments} /></td>
                    <td className={CELL}><SideMark side={row.side} />{row.number > 1 && <span className="ml-2 text-muted-foreground">{nth(row.number)} entry</span>}</td>
                    <td className={CELL}><PageLink to={screenPath("signals", "orb")} className="relative z-10 hover:text-primary" onOpen={() => onPart("orb")}>ORB</PageLink></td>
                    <td className={CELL}><SessionMark session={row.session} /></td>
                    <td className={CELL}><Outcome row={row} /></td>
                    <Counts count={count} />
                    <td className={cn(CELL, "text-right")}>{percent(sessions[row.session].rate, 1)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
      {page.count > page.rows.length && (
        <div className="flex items-center gap-3 px-1 text-muted-foreground">
          {(filters.skip + 1).toLocaleString("en-US")} to {(filters.skip + page.rows.length).toLocaleString("en-US")} of {page.count.toLocaleString("en-US")}
          <Button variant="outline" disabled={!filters.skip} onClick={() => change({ skip: Math.max(0, filters.skip - 100) })}>Newer</Button>
          <Button variant="outline" disabled={filters.skip + page.rows.length >= page.count} onClick={() => change({ skip: filters.skip + 100 })}>Older</Button>
        </div>
      )}
    </div>
  );
}

function Counts({ count }: { count: Count }) {
  const right = cn(CELL, "text-right");
  return (
    <>
      <td className={right}>{count.buys + count.sells}</td>
      <td className={right}>{count.buys} · {percent(winRate(count.buys_won, count.buys_lost))}</td>
      <td className={right}>{count.sells} · {percent(winRate(count.sells_won, count.sells_lost))}</td>
      <td className={right}>{count.buys_half + count.sells_half}</td>
    </>
  );
}
