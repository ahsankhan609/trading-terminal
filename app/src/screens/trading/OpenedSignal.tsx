import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { api, type Instrument } from "@/lib/api";
import { formatShort } from "@/lib/time";
import { useState } from "react";
import { DOUBTS, ENDINGS, money, oneR, percent, priceOf, rateOf, SESSION_KEYS, type SessionKey, SESSIONS, type SignalRow, tone, usePolled } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { MarketName, nth, Outcome, Problem, SessionMark, SideMark } from "./parts";
import { SignalChart } from "./charts";
import { Judge } from "./Judge";

type Props = { id: number; back: string; onBack: () => void; onSignal: (id: number) => void; version: number | undefined; onAccount: (id: number) => void; instruments: Instrument[]; timezone: string };

/** One signal on the chart of its day, what the accounts did with it, and all other trades of the instrument. */
export function OpenedSignalPage({ id, back, onBack, onSignal, version, onAccount, instruments, timezone }: Props) {
  const { data, error } = usePolled(`${id}`, () => api.signal(id), 15_000, version);
  if (!data) return error ? <Problem>{error}</Problem> : <div className="surface p-4"><Shapes label="Loading the signal." /></div>;
  const { row, taken, now } = data;
  const facts: [string, string][] = [
    ["Signal", formatShort(row.at, timezone)],
    ["Entry", priceOf(row.entry, row)],
    ["Stop: middle of the box, by close", priceOf(row.stop, row)],
    ["Emergency stop, by touch", priceOf(row.emergency, row)],
    ["1R: a half is closed", priceOf(oneR(row), row)],
    ["1.5R: the stop begins to follow", priceOf(row.target, row)],
    ["Box", `${priceOf(row.box_low, row)} to ${priceOf(row.box_high, row)}`],
    ...(now === null ? [] : [["Price now", priceOf(now, row)] as [string, string]]),
    ["Half closed, stop to the entry", row.moved_at ? `${formatShort(row.moved_at, timezone)} at ${priceOf(row.half, row)}` : "–"],
    ["1.5R reached", row.ran_at ? formatShort(row.ran_at, timezone) : "–"],
    ...(row.trail === null ? [] : [[row.closed_at ? "Last 3 ATR stop, by close" : "3 ATR stop now, by close", priceOf(row.trail, row)] as [string, string]]),
    [row.moved_at ? "Rest closed" : "Closed", row.closed_at ? `${formatShort(row.closed_at, timezone)} at ${priceOf(row.exit, row)}` : "–"],
    ...(row.ended_by === null ? [] : [["Why it ended", ENDINGS[row.ended_by]] as [string, string]]),
    ...(row.doubts.length ? [["Worth a check", row.doubts.map((d) => DOUBTS[d].name).join(", ")] as [string, string]] : []),
  ];
  return (
    <div className="space-y-2">
      <Problem>{error}</Problem>
      <section className="surface space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button variant="outline" onClick={onBack}>{back}</Button>
          <h2 className="text-lg"><MarketName market={row} instruments={instruments} /> <span className="text-muted-foreground">{row.name}</span></h2>
          <SideMark side={row.side} />
          <span className="text-muted-foreground">ORB · {SESSIONS[row.session].name} session · entry {row.number}</span>
          <span><Outcome row={row} /></span>
        </div>
        <SignalChart signal={data} timezone={timezone} />
        {data.day.length > 1 && (
          <p className="text-muted-foreground">
            Also on this chart: the {data.day.length - 1} other {data.day.length === 2 ? "trade" : "trades"} of the day, with a line from entry to end. A stands for Asia, L for London and N
            for New York, with the number of the entry. Green won, red lost, blue is open, white is this trade.
          </p>
        )}
      </section>
      <div className="grid gap-2 lg:grid-cols-2">
        <section className="surface p-4">
          <h3 className="mb-2 font-semibold">The trade</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
            {facts.map(([name, value]) => <div key={name} className="contents"><dt className="text-muted-foreground">{name}</dt><dd>{value}</dd></div>)}
          </dl>
          {row.ended_by && (
            <div className="mt-4 space-y-2 border-t border-border/60 pt-3">
              {row.doubts.map((d) => <p key={d} className="max-w-[70ch] text-muted-foreground"><span className="text-foreground">{DOUBTS[d].name}:</span> {DOUBTS[d].about}</p>)}
              <Judge key={row.id} trade={{ source: "live", symbol: row.symbol, session: row.session, at: row.at }} verdict={data.review?.changed ? null : data.review?.verdict ?? null} note={data.review?.note ?? ""} changed={data.review?.changed ?? false} />
            </div>
          )}
        </section>
        <section className="surface p-4">
          <h3 className="mb-2 font-semibold">Your accounts</h3>
          {!taken.length ? <p className="text-muted-foreground">No account traded this instrument when the signal came.</p> : (
            <ul className="space-y-1">
              {taken.map((t) => (
                <li key={t.id}>
                  <PageLink to={screenPath("paper", `${t.id}`)} className="font-semibold hover:text-primary" onOpen={() => onAccount(t.id)}>{t.name}</PageLink>{" "}
                  {t.state === "closed" ? <span className={tone(t.profit)}>{money(t.profit, t.currency, true)}</span>
                    : t.state === "open" ? <span className="text-primary">Open, {t.units?.toLocaleString("en-US")} units</span>
                    : <span className="text-muted-foreground">{t.state === "missed" ? "Missed" : "Skipped"}: {t.reason}</span>}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      <History row={row} onSignal={onSignal} version={version} timezone={timezone} />
    </div>
  );
}

/** Every trade of the instrument, the newest first, by session. */
function History({ row, onSignal, version, timezone }: Pick<Props, "onSignal" | "version" | "timezone"> & { row: SignalRow }) {
  const [session, setSession] = useState<SessionKey | "all">("all");
  const [skip, setSkip] = useState(0);
  const { symbol } = row;
  const { data, error } = usePolled(`${symbol} ${session} ${skip}`, () => api.signals({ symbol, session: session === "all" ? "" : session, side: "", result: "", skip }), 15_000, version);
  const [last, setLast] = useState(data); // stays while the next page loads
  if (data && data !== last) setLast(data);
  const page = data ?? last;
  const counts = page?.markets.filter((m) => m.symbol === symbol) ?? [];
  const names = ["Your time", "Session", "Side", "Entry", "Stop", "Exit", "Closed", "Result"];
  return (
    <section className="surface py-4">
      <div className="mb-2 flex flex-wrap items-center gap-x-6 gap-y-2 px-4">
        <h3 className="font-semibold">All trades of {symbol}</h3>
        <Segments<SessionKey | "all"> label="Session" value={session} onChange={(next) => { setSession(next); setSkip(0); }} choices={[{ id: "all", name: "All" }, ...SESSION_KEYS.filter((key) => counts.some((c) => c.session === key)).map((key) => ({ id: key, name: SESSIONS[key].name }))]} />
        {SESSION_KEYS.map((key) => {
          const count = counts.find((c) => c.session === key);
          return count && <span key={key} className="text-muted-foreground">{SESSIONS[key].name}: {count.buys + count.sells} · {percent(rateOf(count))} won</span>;
        })}
      </div>
      <Problem>{error}</Problem>
      {!page ? !error && <div className="px-4"><Shapes label="Loading the trades." /></div> : !page.rows.length ? <p className="px-4 text-muted-foreground">No trade in this session yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead><tr className="text-left">{names.map((name) => <th key={name} className={HEAD}>{name}</th>)}</tr></thead>
            <tbody>
              {page.rows.map((r) => (
                <tr key={r.id} aria-current={r.id === row.id || undefined} onClick={() => onSignal(r.id)} className={cn("relative cursor-pointer border-t border-border/60 hover:bg-muted/50", r.id === row.id && "bg-selected")}>
                  <td className={CELL}><PageLink row to={screenPath("signals", `${r.id}`)} className="hover:text-primary" onOpen={() => onSignal(r.id)}>{formatShort(r.at, timezone)}</PageLink></td>
                  <td className={CELL}><SessionMark session={r.session} /></td>
                  <td className={CELL}><SideMark side={r.side} /> <span className="ml-1 text-muted-foreground">{nth(r.number)} entry</span></td>
                  <td className={CELL}>{priceOf(r.entry, r)}</td>
                  <td className={CELL}>{priceOf(r.stop, r)}</td>
                  <td className={CELL}>{priceOf(r.exit, r)}</td>
                  <td className={CELL}>{r.closed_at ? formatShort(r.closed_at, timezone) : "–"}</td>
                  <td className={CELL}><Outcome row={r} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {page && page.count > 100 && (
        <div className="mt-3 flex items-center gap-3 px-4 text-muted-foreground">
          {skip + 1} to {skip + page.rows.length} of {page.count.toLocaleString("en-US")}
          <Button variant="outline" disabled={!skip} onClick={() => setSkip(Math.max(0, skip - 100))}>Newer</Button>
          <Button variant="outline" disabled={skip + page.rows.length >= page.count} onClick={() => setSkip(skip + 100)}>Older</Button>
        </div>
      )}
    </section>
  );
}
