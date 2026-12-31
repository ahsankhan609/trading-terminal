import { type ReactNode, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { api, type Instrument } from "@/lib/api";
import { dayText } from "@/lib/macro";
import { percent, rText, SESSION_KEYS, type SessionKey, SESSIONS, type Strategy, tone, usePolled, winRate } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { closed, Compared, mean } from "./Compared";
import { MarketName, Problem } from "./parts";

const RULES: { title: string; steps: string[] }[] = [
  {
    title: "The box",
    steps: [
      "Its high and low are those of the first 30 minutes of a session. Each session has a box of its own.",
      "For shares they are the prices of the exchange, read one minute after the box ends. All later prices are those of IC Markets.",
      "Asia and London have one from Monday to Friday. New York has one only on days on which American shares are traded.",
    ],
  },
  {
    title: "Buy: all of these",
    steps: [
      "The box is complete.",
      "A 5-minute candle closes above the high of the box. A wick above it does not count.",
      "That candle closes before the signals of the session end.",
      "In New York, it is the first or second entry of the day.",
    ],
  },
  {
    title: "Sell: all of these",
    steps: [
      "The box is complete.",
      "A 5-minute candle closes below the low of the box. A wick below it does not count.",
      "That candle closes before the signals of the session end.",
      "In New York, it is the first or second entry of the day.",
    ],
  },
  {
    title: "Next entry",
    steps: [
      "The price closed inside the box again, or on its other side.",
      "Then a candle closes outside the box again, on either side.",
      "It is a trade of its own, with its own risk. The one before may still be open.",
      "New York allows two entries, and the second only before the first has reached 1.5R. Asia and London have no limit.",
    ],
  },
  {
    title: "Exit",
    steps: [
      "Stop: the middle of the box (50%). A touch closes the whole trade.",
      "At 1R, when the price has gone as far as the risk, a half is closed, and the stop of the rest moves to the entry. The trade counts as won: +0.5R when the rest is stopped at the entry, or a little less when the price jumps past it.",
      "From 1.5R on the rest has no target and no fixed stop at 1R. A stop follows the best price at a distance of three times the average range of the last 14 candles (3 ATR), and never goes back.",
      "Only a 5-minute candle that closes beyond the 3 ATR stop ends the trade, a touch does not. So the rest can end far above 1R, but also a little below it.",
      "The stop at the entry stays too, and there a touch is enough.",
      "A trade past 1.5R is closed at the end of the session at the latest. If it reaches 1.5R only on a later day, it is followed in the same way until that session ends.",
      "A trade that has not reached 1.5R goes on after the session, also over a weekend or company results.",
      "All of this holds for every instrument and session. Shares are only checked while the American share market is open: a quote of the night does not end a trade.",
    ],
  },
  {
    title: "Size, and risk to reward",
    steps: [
      "Units = balance × 0.25% ÷ distance to the stop, rounded down to what IC Markets trades. An account can use another percentage.",
      "A trade that cannot be split into two halves is skipped.",
      "A win with 1R only earns half of the risk, one past 1.5R usually more than that, sometimes much more, and a loss costs all of it.",
      "Even prices that move by chance reach 1R before the stop in about half of the trades. So a win rate near 50% proves nothing: the average has to be above zero.",
      "All open trades of an account together may risk 5%, unless the account says otherwise. A trade whose stop is at its entry counts as no risk.",
    ],
  },
];

/** What the strategy is, exactly, and how it did: live, and before that in the test. */
export function StrategyPage({ version, instruments }: { version: number | undefined; instruments: Instrument[] }) {
  const { data, error } = usePolled(`orb ${version}`, api.strategy, 60_000);
  return (
    <div className="space-y-2">
      <section className="surface space-y-3 p-4">
        <h2 className="text-lg font-semibold">Opening Range Breakout (ORB)</h2>
        <p className="max-w-[80ch] leading-relaxed">
          In the first 30 minutes after a market opens, buyers and sellers look for a price for the day. The high and low of that time make a box.
          The idea is that a 5-minute candle that closes outside this box shows who won, and that the price goes on in that direction. The strategy
          trades with the breakout, and says it was wrong when the price is back in the middle of the box. It is one
          strategy, traded in three sessions: Asia, London and New York.
        </p>
        <p className="max-w-[80ch] leading-relaxed">
          <strong>Not proven.</strong> On older prices the results in New York were close to zero after costs for the six markets and the first 35 shares, and below zero for the other shares of the Nasdaq 100. London was below zero too. Gold in Asia did
          best, but it was the best of many versions, which can be luck. That is why it only trades on paper. If a candle reaches both the stop and 1R or 1.5R, the stop counts.
        </p>
      </section>
      <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
        {RULES.map(({ title, steps }) => (
          <section key={title} className="surface p-4">
            <h3 className="mb-2 font-semibold">{title}</h3>
            <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">{steps.map((s) => <li key={s}>{s}</li>)}</ul>
          </section>
        ))}
      </div>
      <Problem>{error}</Problem>
      {!data ? !error && <div className="surface p-4"><Shapes label="Loading the results." /></div> : <><Compared data={data} /><Results data={data} instruments={instruments} /></>}
    </div>
  );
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
          Live counts all signals since 30 December 2026, after the spread, also those that no account traded. The backtest is the same rules on older prices, after the spread, a commission and
          the nights.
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
