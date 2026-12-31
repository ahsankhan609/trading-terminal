import type { ReactNode } from "react";
import { Shapes } from "@/components/Shapes";
import { api, type Instrument } from "@/lib/api";
import { dayText } from "@/lib/macro";
import { percent, rText, type Strategy, STRATEGY_NAMES, type StrategyKey, tone, usePolled, winRate } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD } from "@/screens/macro/parts";
import { MarketName, Problem, Tile, TILES } from "./parts";

const RULES: { title: string; steps: string[] }[] = [
  {
    title: "The box",
    steps: [
      "Its high and low are those of the first 30 minutes of the American session, 09:30 to 10:00 in New York.",
      "It is made only on days on which American shares are traded, for all instruments.",
    ],
  },
  {
    title: "Buy: all of these",
    steps: [
      "The box is complete.",
      "A 5-minute candle closes above the high of the box. A wick above it does not count.",
      "That candle closes by 15:55 in New York.",
      "It is the first or second entry of the day.",
    ],
  },
  {
    title: "Sell: all of these",
    steps: [
      "The box is complete.",
      "A 5-minute candle closes below the low of the box. A wick below it does not count.",
      "That candle closes by 15:55 in New York.",
      "It is the first or second entry of the day.",
    ],
  },
  {
    title: "Second entry",
    steps: [
      "The price closed inside the box again, or on its other side, before the first entry reached 1.5R.",
      "Then a candle closes outside the box again, on either side.",
      "It is a trade of its own, with its own risk. The first one may still be open. There is no third entry.",
    ],
  },
  {
    title: "Exit",
    steps: [
      "Stop: the middle of the box (50%).",
      "When the price has gone as far as the risk (1R), a half is closed there, and the stop of the rest moves to the entry.",
      "The trade is won from then on: +0.5R when the rest is stopped at the entry.",
      "At 1.5R the stop of the rest goes to 1R. After every candle it then follows the best price at a distance of three times the average range of the last 14 candles (3 ATR). It never goes back.",
      "The rest is closed at that stop, or at the end of the session. If 1.5R comes only after the session, it is closed at 1.5R.",
      "A trade that has not reached 1.5R goes on after the session, also over a weekend or company results.",
    ],
  },
  {
    title: "Size, and risk to reward",
    steps: [
      "Units = balance × 0.25% ÷ distance to the stop, rounded down to what IC Markets trades. An account can use another percentage.",
      "A trade that cannot be split into two halves is skipped.",
      "A win with 1R only earns half of the risk, one past 1.5R usually all of it or more, and a loss costs all of it.",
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
          In the first 30 minutes after New York opens, buyers and sellers look for a price for the day. The high and low of that time make a box.
          The idea is that a 5-minute candle that closes outside this box shows who won, and that the price goes on in that direction. The strategy
          trades with the breakout, and says it was wrong when the price is back in the middle of the box. It looks at 41 instruments: US100, US500, gold,
          silver, WTI, Brent, and the 35 American shares with the smallest costs.
        </p>
        <p className="max-w-[80ch] leading-relaxed">
          <strong>Not proven.</strong> On older prices the results of these instruments were close to zero after costs, and could be luck. That is why it only
          trades on paper. If a candle reaches both the stop and 1R or 1.5R, the stop counts.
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
      {!data ? !error && <div className="surface p-4"><Shapes label="Loading the results." /></div> : <><Results data={data} instruments={instruments} />{(Object.keys(OTHERS) as (keyof typeof OTHERS)[]).map((key) => <Other key={key} name={key} data={data} />)}</>}
    </div>
  );
}

const OTHERS: Record<Exclude<StrategyKey, "orb">, { title: string; text: string; proof: string }> = {
  "orb-asia": {
    title: "gold in the Asian session",
    text: "The box is that of 09:00 to 09:30 in Tokyo, and signals come until 15:30. It trades only gold, on the paper account Gold Asia.",
    proof: "It was the best of many versions on older prices, which can be luck, and it earned almost nothing until March 2026.",
  },
  "orb-london": {
    title: "six markets in the London session",
    text: "The box is that of 08:00 to 08:30 in London, and signals come until 15:55. It trades US100, US500, gold, silver, WTI and Brent, on the paper account London.",
    proof: "On older prices it lost money after costs. It runs on paper to see what new prices do.",
  },
};

/** The same breakout in another session. It is counted apart. */
function Other({ name, data }: { name: Exclude<StrategyKey, "orb">; data: Strategy }) {
  const found = data.others[name];
  if (!found) return null;
  const { live, backtest } = found;
  const { title, text, proof } = OTHERS[name];
  const ended = live.buys_won + live.buys_lost + live.sells_won + live.sells_lost;
  const sides = Object.values(backtest).flatMap(({ buy, sell }) => [buy, sell]);
  const sum = (pick: (side: (typeof sides)[number]) => number) => sides.reduce((n, side) => n + pick(side), 0);
  const [wins, losses] = [sum((s) => s.wins), sum((s) => s.losses)];
  const [now, old] = [ended ? live.r / ended : null, sum((s) => s.r) / (wins + losses)];
  const since = Object.values(backtest).map((b) => b.since).sort()[0]!;
  return (
    <section className="surface space-y-3 p-4">
      <h2 className="text-lg font-semibold">{STRATEGY_NAMES[name]}: {title}</h2>
      <p className="max-w-[80ch] leading-relaxed">
        {text} The stop and the exit are the same. There is no limit of entries, also after one has reached 1.5R: each needs a close back inside the box, or
        on its other side.
      </p>
      <p className="max-w-[80ch] leading-relaxed"><strong>Not proven.</strong> {proof}</p>
      <div className={TILES}>
        <Tile name="Live signals">{live.buys + live.sells}</Tile>
        <Tile name="Live win rate">{percent(winRate(live.buys_won + live.sells_won, live.buys_lost + live.sells_lost), 1)}</Tile>
        <Tile name="Average live signal" className={tone(now)}>{rText(now)}</Tile>
        <Tile name={`Backtest since ${dayText(since)}`}>{(wins + losses).toLocaleString("en-US")}</Tile>
        <Tile name="Backtest win rate">{percent(winRate(wins, losses), 1)}</Tile>
        <Tile name="Average in the backtest" className={tone(old)}>{rText(old)}</Tile>
      </div>
    </section>
  );
}

function Results({ data: { markets, live, total, backtest }, instruments }: { data: Awaited<ReturnType<typeof api.strategy>>; instruments: Instrument[] }) {
  const lives = new Map(live.map((l) => [l.symbol, l]));
  const closed = (c: typeof total) => c.buys_won + c.buys_lost + c.sells_won + c.sells_lost;
  const mean = (r: number, n: number) => (n ? r / n : null);
  const tested = (side: { wins: number; losses: number; r: number }) => ({ n: side.wins + side.losses, rate: winRate(side.wins, side.losses), r: side.r });
  const r = (value: number | null): ReactNode => <td className={cn(CELL, "text-right", tone(value))}>{rText(value)}</td>;
  const plain = (value: ReactNode, edge = false) => <td className={cn(CELL, "text-right", edge && "border-l border-border")}>{value}</td>;
  return (
    <>
      <div className={TILES}>
        <Tile name="Live signals">{total.buys + total.sells}</Tile>
        <Tile name="Live win rate">{percent(winRate(total.buys_won + total.sells_won, total.buys_lost + total.sells_lost), 1)}</Tile>
        <Tile name="Buys · win rate">{total.buys} · {percent(winRate(total.buys_won, total.buys_lost))}</Tile>
        <Tile name="Sells · win rate">{total.sells} · {percent(winRate(total.sells_won, total.sells_lost))}</Tile>
        <Tile name="Average live signal" className={tone(mean(total.r, closed(total)))}>{rText(mean(total.r, closed(total)))}</Tile>
      </div>
      <section className="surface py-3">
        <h3 className="px-4 font-semibold">By instrument: live and backtest</h3>
        <p className="mb-2 max-w-[80ch] px-4 text-muted-foreground">
          Live counts the signals since this page exists, after the spread. The backtest is the same rules on older prices, after the spread, a commission and
          the nights. It tested shares only in regular hours; live they can also reach the stop or 1.5R at night.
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
                    {old && buy && sell && (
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
