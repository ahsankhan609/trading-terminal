import { useState } from "react";
import { PageLink } from "@/components/PageLink";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { screenPath } from "@/lib/address";
import { api, type Instrument } from "@/lib/api";
import { formatShort } from "@/lib/time";
import { DOUBT_KEYS, type DoubtFilters, type DoubtPage, DOUBTS, ENDINGS, percent, priceOf, rText, SHORT_ENDINGS, type Source, tone, usePolled } from "@/lib/trading";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { Judge } from "./Judge";
import { MarketName, nth, Pager, Problem, SessionMark, SideMark, Tile, TILES } from "./parts";

type Props = { version: number | undefined; onSignal: (id: number) => void; instruments: Instrument[]; timezone: string };

const PAGE = 50;
const SOURCES: { id: Source; name: string }[] = [{ id: "live", name: "Live" }, { id: "backtest", name: "Backtest" }];

/** The trades that the engine doubts. The user says of each if the rules were followed. */
export function ReviewPage({ version, onSignal, instruments, timezone }: Props) {
  const [filters, setFilters] = useState<DoubtFilters>({ source: "live", doubt: "", state: "open", symbol: "", skip: 0 });
  const [picked, setPicked] = useState(false); // the user chose a state, so it stays
  const [saved, setSaved] = useState(0);
  const { data, error } = usePolled(JSON.stringify([filters, saved]), () => api.doubts(filters), 60_000, filters.source === "live" ? version : undefined);
  const [last, setLast] = useState<DoubtPage | null>(null); // stays while the next page loads
  // With nothing left to check, an empty list would look as if the reviews were lost.
  const done = !picked && filters.state === "open" && data && data.doubted === data.right + data.wrong;
  if (done) setFilters({ ...filters, state: "" });
  else if (data && data !== last) setLast(data);
  const page = data ?? last;
  if (!page) return error ? <Problem>{error}</Problem> : <div className="surface p-4"><Shapes label="Loading the trades to check." /></div>;
  const change = (next: Partial<DoubtFilters>) => setFilters({ ...filters, skip: 0, ...next });
  // Trades on older prices go back to 2012, so they need the year.
  const when = (at: string, zone: string) => filters.source === "live" ? formatShort(at, zone)
    : formatShort(at, zone).replace(",", ` ${new Intl.DateTimeFormat("en-GB", { timeZone: zone, year: "numeric" }).format(new Date(at))},`);
  const number = (n: number) => n.toLocaleString("en-US");
  const pager = <Pager skip={filters.skip} shown={page.rows.length} count={page.count} size={PAGE} onSkip={(skip) => change({ skip })} />;
  return (
    <div className="space-y-2">
      <Problem>{error}</Problem>
      <div className={TILES}>
        <Tile name="Worth a check">{number(page.doubted)} · {percent(page.trades ? page.doubted / page.trades : null, 1)}</Tile>
        <Tile name="Still to check">{number(page.doubted - page.right - page.wrong)}</Tile>
        <Tile name="Right">{number(page.right)}</Tile>
        <Tile name="Wrong" className={page.wrong ? "text-destructive" : undefined}>{number(page.wrong)}</Tile>
        {page.reopened > 0 && <Tile name="Open again">{number(page.reopened)}</Tile>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Segments<Source> label="Trades" choices={SOURCES} value={filters.source} onChange={(source) => change({ source, ...(!picked && { state: "open" }) })} className="bg-card" />
        <Select aria-label="Reason" value={filters.doubt} onChange={(e) => change({ doubt: e.target.value as DoubtFilters["doubt"] })} className="w-56 bg-card">
          <option value="">All reasons</option>
          {DOUBT_KEYS.map((d) => <option key={d} value={d}>{DOUBTS[d].name} ({number(page.kinds[d] ?? 0)})</option>)}
        </Select>
        <Select aria-label="State" value={filters.state} onChange={(e) => {
          setPicked(true);
          change({ state: e.target.value as DoubtFilters["state"] });
        }} className="w-40 bg-card">
          <option value="open">Still to check</option>
          <option value="right">Right</option>
          <option value="wrong">Wrong</option>
          {filters.source === "live" && <option value="reopened">Open again</option>}
          <option value="">All</option>
        </Select>
        {filters.symbol && <Button variant="outline" onClick={() => change({ symbol: "" })}>Only {filters.symbol} ×</Button>}
        <span className="max-w-[90ch] text-muted-foreground">
          {filters.doubt ? DOUBTS[filters.doubt].about : "The engine doubts these trades. Compare them with your chart: Right means that the rules were followed, and Wrong that they were not. A review changes no result."}
          {page.reopened > 0 && " “Open again” are trades that you reviewed, and that a later rule keeps open. They come back to “Still to check” when they end."}
        </span>
      </div>
      {pager}
      <section className="surface overflow-x-auto py-2">
        {!page.rows.length ? <p className="px-4 py-2">{page.doubted ? "No trade fits these filters." : "No trade is in doubt."}</p> : (
          <table className="w-full">
            <thead>
              <tr className="text-left">{["Your time", "UTC", "Instrument", "Side", "Session", "Entry", "Stop", "Exit", "Closed", "Result", "Why to check", "Your review"].map((name) => <th key={name} className={HEAD}>{name}</th>)}</tr>
            </thead>
            <tbody>
              {page.rows.map((t) => (
                <tr key={`${t.symbol} ${t.session} ${t.at}`} className="border-t border-border/60 hover:bg-muted/50">
                  <td className={CELL}>{t.id === null ? when(t.at, timezone) : <PageLink to={screenPath("signals", `${t.id}`)} className="text-primary hover:underline" onOpen={() => onSignal(t.id!)}>{when(t.at, timezone)}</PageLink>}</td>
                  <td className={`${CELL} text-muted-foreground`}>{when(t.at, "UTC")}</td>
                  <td className={CELL}><MarketName market={t} instruments={instruments} /></td>
                  <td className={CELL}><SideMark side={t.side} /> <span className="ml-1 text-muted-foreground">{nth(t.number)}</span></td>
                  <td className={CELL}><SessionMark session={t.session} /></td>
                  <td className={CELL}>{priceOf(t.entry, t)}</td>
                  <td className={CELL} title={`Emergency stop: ${priceOf(t.emergency, t)}`}>{priceOf(t.stop, t)}</td>
                  <td className={CELL}>{t.exit === null ? "–" : priceOf(t.exit, t)}</td>
                  <td className={CELL}>{t.closed_at === null ? "–" : when(t.closed_at, timezone)}</td>
                  {t.ended_by === null ? <td className={`${CELL} text-primary`}>Open again</td>
                    : <td className={CELL} title={ENDINGS[t.ended_by]}>{SHORT_ENDINGS[t.ended_by]} <span className={tone(t.r)}>{rText(t.r)}</span></td>}
                  <td className={CELL}>{t.doubts.map((d) => <span key={d} title={DOUBTS[d].about} className="mr-1 rounded-md border border-border bg-muted/40 px-2 py-0.5">{DOUBTS[d].name}</span>)}</td>
                  <td className="min-w-[24rem] px-3 py-1.5">
                    {t.reopened ? (
                      <p className="max-w-[48ch] whitespace-normal">
                        <span className={t.judged === "wrong" ? "text-destructive" : "text-positive"}>{t.judged === "wrong" ? "Wrong" : "Right"}</span>
                        <span className="text-muted-foreground"> before the rule changed{t.note && `: ${t.note}`}</span>
                      </p>
                    ) : <Judge trade={{ source: filters.source, symbol: t.symbol, session: t.session, at: t.at }} verdict={t.verdict} note={t.note} changed={t.changed} onSaved={() => setSaved((n) => n + 1)} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {pager}
    </div>
  );
}
