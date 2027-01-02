import { type ReactNode, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { api, type Instrument } from "@/lib/api";
import { dayText } from "@/lib/macro";
import { formatTime } from "@/lib/time";
import { percent, rText, SESSION_KEYS, type SessionKey, SESSIONS, type Strategy, type StrategyLine, tone, usePolled, winRate } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { closed, Compared, mean } from "./Compared";
import { MarketName, Problem } from "./parts";
import { Versions } from "./Versions";

/** What the strategy is, exactly, and how it did: live, and before that in the test. */
export function StrategyPage({ version, instruments, timezone }: { version: number | undefined; instruments: Instrument[]; timezone: string }) {
  const { data, error } = usePolled("orb", api.strategy, 60_000, version);
  if (!data) return error ? <Problem>{error}</Problem> : <div className="surface p-4"><Shapes label="Loading the strategy." /></div>;
  const sections = [...new Set(data.lines.map((line) => line.section))];
  const of = (section: string) => data.lines.filter((line) => line.section === section);
  return (
    <div className="space-y-2">
      <Problem>{error}</Problem>
      <section className="surface space-y-3 p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
          <h2 className="text-lg font-semibold">Opening Range Breakout (ORB)</h2>
          <p className="text-muted-foreground">
            Last updated <time dateTime={data.changed_at} className="font-semibold text-foreground">{formatTime(data.changed_at, timezone)}</time>{" "}
            {timezone !== "UTC" && <>({formatTime(data.changed_at, "UTC")} UTC) </>}· Backtest of {formatTime(data.tested_at, timezone)}
          </p>
        </div>
        {data.lines.some((line) => line.fresh) && (
          <p className="text-muted-foreground"><NewMark /> marks what the last update added. Crossed out is what it replaced.</p>
        )}
        {sections.slice(0, INTRO).map((section) => (
          <div key={section}>
            <h3 className="mb-1 font-semibold">{section}</h3>
            {of(section).map((line) => <p key={line.text} className={cn("max-w-[80ch] leading-relaxed", look(line))}><Line line={line} /></p>)}
          </div>
        ))}
      </section>
      <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
        {sections.slice(INTRO).map((section) => (
          <section key={section} className="surface p-4">
            <h3 className="mb-2 font-semibold">{section}</h3>
            <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">{of(section).map((line) => <li key={line.text} className={look(line)}><Line line={line} /></li>)}</ul>
          </section>
        ))}
      </div>
      <Compared data={data} />
      <Versions versions={data.versions} timezone={timezone} />
      <Results data={data} instruments={instruments} />
    </div>
  );
}

const INTRO = 2; // the first sections are text, and the others lists of rules

const look = ({ fresh, removed }: StrategyLine) => cn(fresh && !removed && "rounded-sm bg-primary/15 px-2 py-1 ring-1 ring-primary/40", removed && "text-muted-foreground");

const NewMark = () => <span className="mr-1 rounded-sm bg-primary px-1.5 text-sm font-semibold text-primary-foreground">New</span>;

function Line({ line: { text, fresh, removed } }: { line: StrategyLine }) {
  if (removed) return <><span className="sr-only">Replaced: </span><del>{text}</del></>;
  return <>{fresh && <NewMark />}{text}</>;
}

function Results({ data: { markets: known, sessions }, instruments }: { data: Strategy; instruments: Instrument[] }) {
  const [session, setSession] = useState<SessionKey>("new-york");
  const { live, backtest } = sessions[session];
  const lives = new Map(live.map((l) => [l.symbol, l]));
  const markets = known.filter((m) => lives.has(m.symbol));
  const tested = (side: { wins: number; losses: number; r: number }) => ({ n: side.wins + side.losses, rate: winRate(side.wins, side.losses), r: side.r });
  const r = (value: number | null): ReactNode => <td className={cn(CELL, "text-right", tone(value))}>{rText(value)}</td>;
  const plain = (value: ReactNode, edge = false) => <td className={cn(CELL, "text-right", edge && "border-l border-border")}>{value}</td>;
  return (
    <>
      <section className="surface py-3">
        <div className="mb-2 flex flex-wrap items-center gap-4 px-4">
          <h3 className="font-semibold">By instrument: live and backtest</h3>
          <Segments<SessionKey> label="Session" value={session} onChange={setSession} choices={SESSION_KEYS.map((key) => ({ id: key, name: SESSIONS[key].name }))} />
        </div>
        <p className="mb-2 max-w-[80ch] px-4 text-muted-foreground">
          Live counts all signals since 30 December 2026, after the spread, also those that no account traded. The backtest is the same rules on older prices, after the spread, the nights and a commission (none for Forex).
          Shares trade only in regular hours, 09:30 to 16:00 in New York, in both.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr>
                <th className={HEAD} />
                <th colSpan={3} className={cn(HEAD, "border-l border-border text-foreground")}>Live</th>
                <th colSpan={7} className={cn(HEAD, "border-l border-border text-foreground")}>Backtest</th>
              </tr>
              <tr className="text-right">
                <th className={cn(HEAD, "text-left")}>Instrument</th>
                {["Signals", "Win rate", "Average"].map((h, n) => <th key={h} className={cn(HEAD, !n && "border-l border-border")}>{h}</th>)}
                {["Since", "Buys", "Win rate", "Average", "Sells", "Win rate", "Average"].map((h, n) => <th key={n} className={cn(HEAD, !n && "border-l border-border")}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {markets.map((m) => {
                const now = lives.get(m.symbol)!;
                const old = backtest[m.symbol];
                const [buy, sell] = old ? [tested(old.buy), tested(old.sell)] : [];
                return (
                  <tr key={m.symbol} className="border-t border-border/60">
                    <td className={CELL}><MarketName market={m} instruments={instruments} /> <span className="text-muted-foreground">{m.name}</span></td>
                    {plain(now.buys + now.sells, true)}
                    {plain(percent(winRate(now.buys_won + now.sells_won, now.buys_lost + now.sells_lost)))}
                    {r(mean(now.r, closed(now)))}
                    {!(old && buy && sell) ? <td colSpan={7} className={cn(CELL, "border-l border-border text-muted-foreground")}>Not tested on older prices</td> : (
                      <>
                        {plain(dayText(old.since), true)}
                        {plain(buy.n)}{plain(percent(buy.rate))}{r(mean(buy.r, buy.n))}
                        {plain(sell.n)}{plain(percent(sell.rate))}{r(mean(sell.r, sell.n))}
                      </>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
