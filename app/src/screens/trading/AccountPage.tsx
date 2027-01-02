import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { type ReactNode, useState } from "react";
import { Legend, type Line } from "@/components/LineChart";
import { Shapes } from "@/components/Shapes";
import { TickPrice } from "@/components/TickPrice";
import { Button } from "@/components/ui/button";
import { api, type Instrument } from "@/lib/api";
import { MONTHS } from "@/lib/macro";
import { formatShort, formatSpan } from "@/lib/time";
import { type Account, type Analysis, type Group, growthText, marketsText, money, percent, priceOf, rText, tone, type Trade, type TradePage, usePolled, SESSIONS, sessionsText } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Segments } from "@/screens/macro/parts";
import { AccountForm } from "./AccountForm";
import { EquityChart } from "./charts";
import { Guide } from "./Guide";
import { MarketName, Outcome, Problem, SessionMark, SideMark, Tile, TILES } from "./parts";

type Props = {
  id: number;
  onBack: () => void;
  onCopy: (account: Account) => void;
  onSignal: (part: string) => void;
  version: number | undefined;
  instruments: Instrument[];
  timezone: string;
};
const right = cn(CELL, "text-right");
const legend = (name: string, stroke: string): Line => ({ name, stroke, fill: "", parts: [], format: String });
const [BALANCE, EQUITY] = [legend("Balance", "stroke-primary"), legend("Equity", "stroke-second")];

/** Everything about one account. */
export function AccountPage({ id, onBack, onCopy, onSignal, version, instruments, timezone }: Props) {
  const { data, error, again } = usePolled(`${id}`, () => api.account(id));
  const [doing, setDoing] = useState<"" | "edit" | "delete">("");
  const [failed, setFailed] = useState("");
  if (!data) {
    return error ? <div className="space-y-2"><Problem>{error}</Problem><Button variant="outline" onClick={onBack}>All accounts</Button></div>
      : <div className="surface p-4"><Shapes label="Loading the account." /></div>;
  }
  const { account, score, facts } = data;
  const cash = (value: number | null, signed = false) => money(value, account.currency, signed);
  if (doing === "edit") {
    return (
      <AccountForm
        title={`Change ${account.name}`} start={account} fixed={account.fixed} onCancel={() => setDoing("")}
        onSave={async (wanted) => {
          await api.changeAccount(id, wanted);
          again();
          setDoing("");
        }}
      />
    );
  }
  const growth = account.equity / account.start_balance - 1;
  const open = account.equity - account.balance;
  const details: [string, ReactNode][] = [
    ["Trades won, lost", `${score.wins}, ${score.losses}`],
    ["Won below 1.5R", score.halves],
    ["Average win", cash(facts.average_win, true)],
    ["Average loss", cash(facts.average_loss, true)],
    ["Best trade", cash(facts.best, true)],
    ["Worst trade", cash(facts.worst, true)],
    ["Longest row of wins", facts.wins_in_a_row],
    ["Longest row of losses", facts.losses_in_a_row],
    ["Average time in a trade", facts.held === null ? "–" : formatSpan(facts.held)],
    ["Commission paid", cash(facts.commission)],
    ["Overnight costs", cash(facts.nights)],
    ["Signals skipped", facts.skipped],
    ["Signals missed", facts.missed],
  ];
  const clock = account.sessions.length === 1 ? SESSIONS[account.sessions[0]!].place : "UTC";
  const rules: [string, ReactNode][] = [
    ["Started", formatShort(account.created_at, timezone)],
    ["Starting balance", cash(account.start_balance)],
    ["Sessions of ORB", account.sessions.map((key) => SESSIONS[key].name).join(", ")],
    ["Instruments", account.markets.join(", ") || "All"],
    ["Risk of a trade", percent(account.risk, 2)],
    ["Limit for all open trades", account.most_risk >= 1 ? "None" : percent(account.most_risk, 1)],
    ["Commission, buying and selling", `${account.commission_buy} and ${account.commission_sell} ${{ order: `${account.currency} an order`, unit: `${account.currency} a unit`, percent: "%" }[account.commission]}`],
    ["Slippage", account.slippage ? `${percent(account.slippage)} of the spread` : "None"],
    ["Overnight costs", account.nights ? "Yes" : "No"],
  ];
  return (
    <div className="space-y-2">
      <section className="surface flex flex-wrap items-center gap-2 p-4">
        <Button variant="outline" onClick={onBack}>All accounts</Button>
        <h2 className="min-w-0 flex-1 truncate px-2 text-lg font-semibold">{account.name} <span className="font-normal text-muted-foreground">ORB · {sessionsText(account.sessions) === "All" ? "all sessions" : sessionsText(account.sessions)} · {marketsText(account.markets) === "All" ? "all instruments" : marketsText(account.markets)}</span></h2>
        {doing === "delete" ? (
          <div role="alertdialog" aria-label="Delete this account" className="flex flex-wrap items-center gap-2">
            <span>Delete the account and its {account.closed_trades + account.open_trades} trades for good?</span>
            <Button variant="destructive" onClick={() => void api.deleteAccount(id).then(onBack, (e: Error) => { setFailed(e.message); setDoing(""); })}>Delete</Button>
            <Button variant="outline" autoFocus onClick={() => setDoing("")}>Keep</Button>
          </div>
        ) : (
          <>
            <Guide />
            <Button variant="outline" onClick={() => setDoing("edit")}>Change</Button>
            <Button variant="outline" onClick={() => onCopy(account)}>Copy</Button>
            <Button variant="destructive" onClick={() => setDoing("delete")}>Delete</Button>
          </>
        )}
        {account.notes && <p className="w-full max-w-[80ch] whitespace-pre-wrap text-muted-foreground">{account.notes}</p>}
      </section>
      <Problem>{failed || error}</Problem>
      <div className={TILES}>
        <Tile name="Balance">{cash(account.balance)}</Tile>
        <Tile name="Equity">{cash(account.equity)}</Tile>
        <Tile name="Open profit" className={tone(open)}>{cash(open, true)}</Tile>
        <Tile name="Growth" className={tone(growth)}>{growthText(growth)}</Tile>
        <Tile name="Win rate">{percent(score.win_rate, 1)}</Tile>
        <Tile name="Profit factor">{score.profit_factor?.toFixed(2) ?? "–"}</Tile>
        <Tile name="Average trade" className={tone(score.r)}>{rText(score.r)}</Tile>
        <Tile name="Deepest fall">{percent(facts.drawdown_part, 2)}</Tile>
        <Tile name="Open risk">{percent(account.balance > 0 ? account.open_risk / account.balance : null, 2)}{account.most_risk < 1 && ` of ${percent(account.most_risk, 1)}`}</Tile>
        <Tile name="Leverage used">{account.leverage.toFixed(1)}×</Tile>
      </div>
      <section className="surface p-4">
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1">
          <h3 className="font-semibold">Balance and equity</h3>
          <Legend lines={[BALANCE, EQUITY]} />
        </div>
        {data.curve.length > 1 ? <EquityChart curve={data.curve} timezone={timezone} /> : <p className="py-6 text-muted-foreground">The line begins with the first trade. Signals come {account.sessions.map((key) => `from ${SESSIONS[key].signals} in ${SESSIONS[key].place}`).join(", ")}.</p>}
      </section>
      <Trades id={id} account={account} version={version} {...{ onSignal, instruments, timezone }} />
      <Months months={data.months} />
      {score.trades > 0 && (
        <div className="grid gap-2 xl:grid-cols-2">
          <Groups title="By instrument" groups={data.markets} cash={cash} />
          <div className="space-y-2">
            {account.sessions.length > 1 && <Groups title="By session" groups={data.sessions} cash={cash} />}
            <Groups title="Buys and sells" groups={data.sides} cash={cash} />
            <Groups title="By entry of the session" groups={data.entries} cash={cash} />
            <Groups title="By weekday" groups={data.weekdays} cash={cash} />
            <Groups title={`By hour of the signal, ${clock}`} groups={data.hours} cash={cash} />
          </div>
        </div>
      )}
      <div className="grid gap-2 lg:grid-cols-2">
        <Facts title="Details" facts={details} />
        <Facts title="Rules of this account" facts={rules} />
      </div>
    </div>
  );
}

function Facts({ title, facts }: { title: string; facts: [string, ReactNode][] }) {
  return (
    <section className="surface p-4">
      <h3 className="mb-2 font-semibold">{title}</h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
        {facts.map(([name, value]) => <div key={name} className="contents"><dt className="text-muted-foreground">{name}</dt><dd>{value}</dd></div>)}
      </dl>
    </section>
  );
}

function Months({ months }: { months: Analysis["months"] }) {
  if (!months.length) return null;
  const by = new Map(months.map((m) => [m.month, m.growth]));
  const years = [...new Set(months.map((m) => m.month.slice(0, 4)))].reverse();
  return (
    <section className="surface py-4">
      <h3 className="mb-2 px-4 font-semibold">Growth by month</h3>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead><tr className="text-right"><th className={cn(HEAD, "text-left")}>Year</th>{MONTHS.map((m) => <th key={m} className={HEAD}>{m}</th>)}<th className={HEAD}>Total</th></tr></thead>
          <tbody>
            {years.map((year) => {
              const all = MONTHS.map((_, n) => by.get(`${year}-${`${n + 1}`.padStart(2, "0")}`));
              const total = all.reduce<number>((sum, g) => sum * (1 + (g ?? 0)), 1) - 1;
              return (
                <tr key={year} className="border-t border-border/60">
                  <td className={CELL}>{year}</td>
                  {all.map((g, n) => <td key={n} className={cn(right, tone(g ?? null))}>{g === undefined ? "" : growthText(g)}</td>)}
                  <td className={cn(right, "font-semibold", tone(total))}>{growthText(total)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Groups({ title, groups, cash }: { title: string; groups: Group[]; cash: (value: number, signed?: boolean) => string }) {
  const most = Math.max(...groups.map((g) => Math.abs(g.profit)), 1e-9);
  return (
    <section className="surface py-4">
      <h3 className="mb-2 px-4 font-semibold">{title}</h3>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead><tr className="text-right"><th className={HEAD} /><th className={HEAD}>Trades</th><th className={HEAD}>Win rate</th><th className={HEAD}>Average</th><th className={HEAD}>Profit</th><th className={cn(HEAD, "w-1/4")} /></tr></thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g.name} className="border-t border-border/60">
                <td className={cn(CELL, "font-semibold")}>{g.name}</td>
                <td className={right}>{g.trades}</td>
                <td className={right}>{percent(g.win_rate)}</td>
                <td className={cn(right, tone(g.r))}>{rText(g.r)}</td>
                <td className={cn(right, tone(g.profit))}>{cash(g.profit, true)}</td>
                <td className={CELL} aria-hidden>
                  {/* Losses go to the left of the middle, profits to the right. */}
                  <span className="flex h-2">
                    <span className="flex w-1/2 justify-end border-r border-strong">{g.profit < 0 && <span className="rounded-l-sm bg-destructive" style={{ width: `${(-g.profit / most) * 100}%` }} />}</span>
                    <span className="w-1/2">{g.profit > 0 && <span className="block h-full rounded-r-sm bg-positive" style={{ width: `${(g.profit / most) * 100}%` }} />}</span>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type Kind = "open" | "closed" | "left";
type TradesProps = Pick<Props, "id" | "onSignal" | "version" | "instruments" | "timezone"> & { account: Account };

function Trades({ id, account, version, onSignal, instruments, timezone }: TradesProps) {
  const [kind, setKind] = useState<Kind>("open");
  const [skip, setSkip] = useState(0);
  const { data, error } = usePolled(`${id} ${kind} ${skip} ${kind === "open" ? "" : version}`, () => api.accountTrades(id, kind, skip), kind === "open" ? 1000 : 30_000);
  const [last, setLast] = useState<{ kind: Kind; page: TradePage } | null>(null);
  if (data && data !== last?.page) setLast({ kind, page: data });
  const page = data ?? (last?.kind === kind ? last.page : null);
  const cash = (value: number | null, signed = false) => money(value, account.currency, signed);
  const empty = { open: "No trade is open.", closed: "No trade was closed yet.", left: "Every signal was traded." }[kind];
  const heads = kind === "left" ? ["Signal", "Instrument", "Session", "Side", "Why it was not traded", ""]
    : ["Signal", "Instrument", "Session", "Side", "Units", "Entry", ...(kind === "open" ? ["Now", "Stop", "1.5R", "Risk"] : ["Exit", "Closed", "Result", "Costs"]), "Profit", ""];
  const row = (t: Trade) => (
    <tr key={t.id} onClick={() => onSignal(`${t.id}`)} className="relative cursor-pointer border-t border-border/60 hover:bg-muted/50">
      <td className={CELL}><PageLink row to={screenPath("signals", `${t.id}`)} className="hover:text-primary" onOpen={() => onSignal(`${t.id}`)}>{formatShort(t.at, timezone)}</PageLink></td>
      <td className={CELL}><MarketName market={t} instruments={instruments} /></td>
      <td className={CELL}><SessionMark session={t.session} /></td>
      <td className={CELL}><SideMark side={t.side} /></td>
      {kind === "left" ? <td className={CELL}>{t.state === "missed" ? "Missed" : "Skipped"}: {t.reason}</td> : (
        <>
          <td className={CELL}>{kind === "open" && t.half_units ? <span className="relative z-10" title={`${t.half_units.toLocaleString("en-US")} were closed at 1R: ${cash(t.half_profit, true)}`}>{((t.units ?? 0) - t.half_units).toLocaleString("en-US")} of {t.units?.toLocaleString("en-US")}</span> : t.units?.toLocaleString("en-US")}</td>
          <td className={CELL}>{priceOf(t.price, t)}</td>
          {kind === "open" ? (
            <>
              <td className={CELL}>{t.now == null ? "–" : <TickPrice value={t.now} text={priceOf(t.now, t)} />}</td>
              <td className={CELL}>{t.trail !== null ? <span className="relative z-10" title="It follows the price. A candle has to close beyond it.">{priceOf(t.trail, t)} (follows)</span> : t.moved_at ? <span className="relative z-10" title="Moved to the entry">{priceOf(t.entry, t)} (entry)</span> : priceOf(t.stop, t)}</td>
              <td className={CELL}>{priceOf(t.target, t)}</td>
              <td className={CELL}>{t.moved_at ? "None" : cash(t.risked)}</td>
            </>
          ) : (
            <>
              <td className={CELL}>{t.half_exit !== null && <span className="relative z-10 text-muted-foreground" title={`${t.half_units?.toLocaleString("en-US")} units were closed at 1R`}>{priceOf(t.half_exit, t)}, </span>}{priceOf(t.exit, t)}</td>
              <td className={CELL}>{t.closed_at && formatShort(t.closed_at, timezone)}</td>
              <td className={CELL}><Outcome row={{ result: t.result, ended_by: t.ended_by, r: t.risked ? (t.profit ?? 0) / t.risked : null, late: false, skipped: null, moved_at: t.moved_at, ran_at: t.ran_at }} /></td>
              <td className={CELL}>{cash((t.commission ?? 0) + (t.nights ?? 0))}</td>
            </>
          )}
          <td className={cn(CELL, "font-semibold", tone(t.profit))}>{cash(t.profit, true)}</td>
        </>
      )}
      <td className={cn(CELL, "text-right")}>
        <PageLink to={screenPath("signals", `${t.id}`)} className="chip relative z-10 ml-auto w-fit" aria-label={`Show the trade of ${t.symbol} on its chart`} onOpen={() => onSignal(`${t.id}`)}>Chart</PageLink>
      </td>
    </tr>
  );
  return (
    <section className="surface py-4">
      <div className="mb-2 flex flex-wrap items-center gap-4 px-4">
        <h3 className="font-semibold">Trades</h3>
        <Segments<Kind> label="Which trades" value={kind} onChange={(next) => { setKind(next); setSkip(0); }} choices={[{ id: "open", name: `Open (${account.open_trades})` }, { id: "closed", name: `History (${account.closed_trades})` }, { id: "left", name: "Not traded" }]} />
      </div>
      <Problem>{error}</Problem>
      {!page ? !error && <div className="px-4"><Shapes label="Loading the trades." /></div> : !page.rows.length ? <p className="px-4 text-muted-foreground">{empty}</p> : (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead><tr className="text-left">{heads.map((h) => <th key={h || "chart"} className={HEAD}>{h}</th>)}</tr></thead>
            <tbody>{page.rows.map(row)}</tbody>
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
