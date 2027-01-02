import { type Backtest, type Count, GROUP_KEYS, groupOf, GROUPS, percent, rText, SESSION_KEYS, SESSIONS, type Strategy, tone, winRate } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD } from "@/screens/macro/parts";

export const closed = (c: Count) => c.buys_won + c.buys_lost + c.sells_won + c.sells_lost;
export const mean = (r: number, n: number) => (n ? r / n : null);

const sum = <T,>(rows: T[], pick: (row: T) => number) => rows.reduce((n, row) => n + pick(row), 0);

/** Trades, win rate and average of many instruments together. */
function Together({ tests }: { tests: Backtest[] }) {
  const sides = tests.flatMap(({ buy, sell }) => [buy, sell]);
  const [wins, losses] = [sum(sides, (s) => s.wins), sum(sides, (s) => s.losses)];
  return <Figures n={wins + losses} rate={winRate(wins, losses)} average={mean(sum(sides, (s) => s.r), wins + losses)} />;
}

function Figures({ n, rate, average }: { n: number; rate: number | null; average: number | null }) {
  const right = cn(CELL, "text-right");
  return (
    <>
      <td className={cn(right, "border-l border-border")}>{n ? n.toLocaleString("en-US") : "–"}</td>
      <td className={right}>{percent(rate, 1)}</td>
      <td className={cn(right, tone(average))}>{rText(average)}</td>
    </>
  );
}

/** The sessions side by side, live and on older prices, with a row for each group of instruments. */
export function Compared({ data }: { data: Strategy }) {
  const kinds = new Map(data.markets.map((m) => [m.symbol, m.kind]));
  const rows = SESSION_KEYS.flatMap((key) => {
    const { live, backtest } = data.sessions[key];
    return GROUP_KEYS.map((group) => {
      const mine = (symbol: string) => groupOf(kinds.get(symbol)) === group;
      const tests = (all: Record<string, Backtest>) => Object.entries(all).filter(([symbol]) => mine(symbol)).map(([, test]) => test);
      return { key, group, live: live.filter((c) => mine(c.symbol)), backtest: tests(backtest) };
    }).filter((row) => row.live.length);
  });
  return (
    <section className="surface py-3">
      <h2 className="px-4 font-semibold">The three sessions: live and on older prices</h2>
      <p className="mb-2 max-w-[90ch] px-4 text-muted-foreground">
        The backtest is the same rules on older prices, after the spread, the nights and a commission (none for Forex). Forex goes back to 2012, the others for 1 to 4 years. Live is after the spread, and still has too few days to say more than the backtest does.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr>
              <th colSpan={3} className={HEAD} />
              {["Live", "Backtest"].map((h) => <th key={h} colSpan={3} className={cn(HEAD, "border-l border-border text-foreground")}>{h}</th>)}
            </tr>
            <tr className="text-left">
              {["Session", "Box, then signals", "Instruments"].map((h) => <th key={h} className={HEAD}>{h}</th>)}
              {["Signals", "Win rate", "Average", "Trades", "Win rate", "Average"].map((h, n) => <th key={n} className={cn(HEAD, "text-right", n % 3 === 0 && "border-l border-border")}>{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ key, group, live, backtest }) => {
              const { name, place, box, signals, entries, markets } = SESSIONS[key];
              const [won, lost] = [sum(live, (c) => c.buys_won + c.sells_won), sum(live, (c) => c.buys_lost + c.sells_lost)];
              return (
                <tr key={`${key} ${group}`} className="border-t border-border/60">
                  <td className={cn(CELL, "font-semibold")}>{name}</td>
                  <td className={CELL}>{box} <span className="text-muted-foreground">{place}</span><br />{signals}</td>
                  <td className={cn(CELL, "whitespace-normal")}>{group === "share" ? `${live.length} shares` : group === "fx" ? `${GROUPS.fx}: ${live.length} pairs` : key === "new-york" ? GROUPS.other : markets}<br /><span className="text-muted-foreground">Entries: {entries.toLowerCase()}</span></td>
                  <Figures n={sum(live, (c) => c.buys + c.sells)} rate={winRate(won, lost)} average={mean(sum(live, (c) => c.r), won + lost)} />
                  <Together tests={backtest} />
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
