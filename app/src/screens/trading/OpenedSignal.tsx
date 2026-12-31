import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { api, type Instrument } from "@/lib/api";
import { formatShort } from "@/lib/time";
import { money, oneR, priceOf, STRATEGY_NAMES, tone, usePolled } from "@/lib/trading";
import { MarketName, Outcome, Problem, SideMark } from "./parts";
import { SignalChart } from "./charts";

type Props = { id: number; back: string; onBack: () => void; onAccount: (id: number) => void; instruments: Instrument[]; timezone: string };

/** One signal on its chart, and what the accounts did with it. */
export function OpenedSignalPage({ id, back, onBack, onAccount, instruments, timezone }: Props) {
  const { data, error } = usePolled(`${id}`, () => api.signal(id), 15_000);
  if (!data) return error ? <Problem>{error}</Problem> : <div className="surface p-4"><Shapes label="Loading the signal." /></div>;
  const { row, taken, now } = data;
  const facts: [string, string][] = [
    ["Signal", formatShort(row.at, timezone)],
    ["Entry", priceOf(row.entry, row)],
    ["Stop: middle of the box", priceOf(row.stop, row)],
    ["1R: a half is closed", priceOf(oneR(row), row)],
    ["1.5R: the stop begins to follow", priceOf(row.target, row)],
    ["Box", `${priceOf(row.box_low, row)} to ${priceOf(row.box_high, row)}`],
    ...(now === null ? [] : [["Price now", priceOf(now, row)] as [string, string]]),
    ["Half closed, stop to the entry", row.moved_at ? `${formatShort(row.moved_at, timezone)} at ${priceOf(row.half, row)}` : "–"],
    ["1.5R reached", row.ran_at ? formatShort(row.ran_at, timezone) : "–"],
    ...(row.trail === null ? [] : [[row.closed_at ? "Last stop of the rest" : "Stop of the rest now", priceOf(row.trail, row)] as [string, string]]),
    [row.moved_at ? "Rest closed" : "Closed", row.closed_at ? `${formatShort(row.closed_at, timezone)} at ${priceOf(row.exit, row)}` : "–"],
  ];
  return (
    <div className="space-y-2">
      <Problem>{error}</Problem>
      <section className="surface space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button variant="outline" onClick={onBack}>{back}</Button>
          <h2 className="text-lg"><MarketName market={row} instruments={instruments} /> <span className="text-muted-foreground">{row.name}</span></h2>
          <SideMark side={row.side} />
          <span className="text-muted-foreground">{STRATEGY_NAMES[row.strategy]} · entry {row.number} of the day</span>
          <span><Outcome row={row} /></span>
        </div>
        <SignalChart signal={data} timezone={timezone} />
      </section>
      <div className="grid gap-2 lg:grid-cols-2">
        <section className="surface p-4">
          <h3 className="mb-2 font-semibold">The trade</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
            {facts.map(([name, value]) => <div key={name} className="contents"><dt className="text-muted-foreground">{name}</dt><dd>{value}</dd></div>)}
          </dl>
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
    </div>
  );
}
