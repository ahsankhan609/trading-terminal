import { useState } from "react";
import { formatTime } from "@/lib/time";
import { percent, rText, SESSION_KEYS, type SessionKey, SESSIONS, type StrategyVersion, tone } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { mean } from "./Compared";

const RIGHT = cn(CELL, "text-right");

/** Every version of the rules, the newest first, so that one can see what each change did. */
export function Versions({ versions, timezone }: { versions: StrategyVersion[]; timezone: string }) {
  const [session, setSession] = useState<SessionKey>("new-york");
  const newest = versions[0]?.version;
  return (
    <section className="surface py-3">
      <div className="mb-2 flex flex-wrap items-center gap-4 px-4">
        <h3 className="font-semibold">Every version of the rules, on older prices</h3>
        <Segments<SessionKey> label="Session" value={session} onChange={setSession} choices={SESSION_KEYS.map((key) => ({ id: key, name: SESSIONS[key].name }))} />
      </div>
      <p className="mb-2 max-w-[90ch] px-4 text-muted-foreground">
        Compare the versions by “Same instruments”: those that this session began with, so they are in every row. “All instruments” grew from version to version. Versions 1 and 2 come from an older test, which missed some trades of shares. In version 1 a trade won only at 1.5R, since then at 1R, so its win rate means something else.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr>
              <th colSpan={2} className={HEAD} />
              <th colSpan={3} className={cn(HEAD, "border-l border-border text-foreground")}>Same instruments</th>
              <th colSpan={4} className={cn(HEAD, "border-l border-border text-foreground")}>All instruments</th>
            </tr>
            <tr className="text-right">
              <th className={cn(HEAD, "text-left")}>Version</th>
              <th className={cn(HEAD, "text-left")}>What changed</th>
              {["Trades", "Win rate", "Average", "Trades", "Win rate", "Average", "Worst trade"].map((h, n) => <th key={n} className={cn(HEAD, n % 3 === 0 && n < 6 && "border-l border-border")}>{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {versions.map(({ version, decided_at, name, results }) => {
              const mine = results.filter((r) => r.session === session);
              const worst = mine.flatMap((r) => r.worst ?? []);
              return (
                <tr key={version} className="border-t border-border/60">
                  <td className={cn(CELL, "whitespace-nowrap")}>
                    <span className="font-semibold">{version}</span>{version === newest && " · in use"}
                    <time dateTime={decided_at} className="block text-muted-foreground">{formatTime(decided_at, timezone)}</time>
                  </td>
                  <td className={cn(CELL, "min-w-64 max-w-[48ch] whitespace-normal")}>{name}</td>
                  {mine.length ? (
                    <>
                      <Sums of={mine.filter((r) => r.first)} />
                      <Sums of={mine} />
                      <td className={RIGHT}>{worst.length ? rText(Math.min(...worst)) : "–"}</td>
                    </>
                  ) : <td colSpan={7} className={cn(CELL, "border-l border-border text-muted-foreground")}>This session was not traded yet</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Sums({ of }: { of: StrategyVersion["results"] }) {
  const sum = (key: "trades" | "won" | "r") => of.reduce((n, r) => n + r[key], 0);
  const trades = sum("trades");
  const average = mean(sum("r"), trades);
  return (
    <>
      <td className={cn(RIGHT, "border-l border-border")}>{trades.toLocaleString("en-US")}</td>
      <td className={RIGHT}>{percent(mean(sum("won"), trades), 1)}</td>
      <td className={cn(RIGHT, tone(average))}>{rText(average, 3)}</td>
    </>
  );
}
