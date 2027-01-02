import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Button } from "@/components/ui/button";
import { api, type Instrument } from "@/lib/api";
import { type Account, type AccountWanted, growthText, marketsText, money, percent, PLAYGROUND, tone, usePolled, sessionsText } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { CELL, HEAD } from "@/screens/macro/parts";
import { AccountForm } from "@/screens/trading/AccountForm";
import { AccountPage } from "@/screens/trading/AccountPage";
import { Guide } from "@/screens/trading/Guide";
import { Problem } from "@/screens/trading/parts";

type Props = {
  /** The number of the account that is open. */
  part: string;
  onPart: (part: string) => void;
  onSignal: (part: string) => void;
  version: number | undefined;
  instruments: Instrument[];
  timezone: string;
};

/** Accounts with play money that trade the signals. */
export function Paper({ part, onPart, onSignal, version, instruments, timezone }: Props) {
  /** What a new account begins with, while its form is open. */
  const [making, setMaking] = useState<AccountWanted | null>(null);
  const copy = ({ name, ...rest }: Account) => {
    setMaking({ ...wantedOf(rest), name: `${name} copy`.slice(0, 40) });
    onPart("");
  };
  return (
    <div className="h-full overflow-y-auto px-2 pb-2">
      {/^\d+$/.test(part) ? (
        <AccountPage key={part} id={Number(part)} onBack={() => onPart("")} onCopy={copy} {...{ onSignal, version, instruments, timezone }} />
      ) : making ? (
        <AccountForm
          title="New account" start={making} onCancel={() => setMaking(null)}
          onSave={async (wanted) => {
            const { id } = await api.makeAccount(wanted);
            setMaking(null);
            onPart(`${id}`);
          }}
        />
      ) : (
        <Accounts version={version} onOpen={(id) => onPart(`${id}`)} onNew={() => setMaking(PLAYGROUND)} />
      )}
    </div>
  );
}

const wantedOf = (from: Omit<Account, "name">): Omit<AccountWanted, "name"> => {
  const { notes, currency, start_balance, sessions, markets, risk, most_risk, commission, commission_buy, commission_sell, slippage, nights } = from;
  return { notes, currency, start_balance, sessions, markets, risk, most_risk, commission, commission_buy, commission_sell, slippage, nights };
};

function Accounts({ version, onOpen, onNew }: { version: number | undefined; onOpen: (id: number) => void; onNew: () => void }) {
  const { data, error } = usePolled("accounts", api.accounts, 3000, version);
  const [last, setLast] = useState<Account[] | null>(null); // stays while a new trade is loaded
  if (data && data !== last) setLast(data);
  const accounts = data ?? last;
  const right = cn(HEAD, "text-right");
  return (
    <div className="space-y-2">
      <Problem>{error}</Problem>
      <section className="surface py-4">
        <div className="mb-3 flex flex-wrap items-center gap-3 px-4">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold">Paper accounts</h2>
            <p className="text-muted-foreground">Play money, live prices of IC Markets. Nothing is ever sent to a broker.</p>
          </div>
          <Guide />
          <Button onClick={onNew}>New account</Button>
        </div>
        {!accounts ? !error && <div className="px-4"><Shapes label="Loading the accounts." /></div> : !accounts.length ? (
          <p className="px-4">There are no accounts. Make one, and it trades every new signal.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="text-left">
                  <th className={HEAD}>Account</th>
                  <th className={HEAD}>Sessions of ORB</th>
                  <th className={HEAD}>Instruments</th>
                  <th className={right}>Balance</th>
                  <th className={right}>Equity</th>
                  <th className={right}>Growth</th>
                  <th className={right}>Win rate</th>
                  <th className={right}>Closed</th>
                  <th className={right}>Open</th>
                  <th className={right} title="What would be lost if all open trades were stopped">Open risk</th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((a) => {
                  const growth = a.equity / a.start_balance - 1;
                  const cell = cn(CELL, "text-right");
                  return (
                    <tr key={a.id} onClick={() => onOpen(a.id)} className="relative cursor-pointer border-t border-border/60 hover:bg-muted/50">
                      <td className={CELL}><PageLink row to={screenPath("paper", `${a.id}`)} className="font-semibold hover:text-primary" onOpen={() => onOpen(a.id)}>{a.name}</PageLink></td>
                      <td className={CELL}>{sessionsText(a.sessions)}</td>
                      <td className={CELL}><span className="relative z-10" title={a.markets.join(", ")}>{marketsText(a.markets)}</span></td>
                      <td className={cell}>{money(a.balance, a.currency)}</td>
                      <td className={cell}>{money(a.equity, a.currency)}</td>
                      <td className={cn(cell, tone(growth))}>{growthText(growth)}</td>
                      <td className={cell}>{percent(a.win_rate, 1)}</td>
                      <td className={cell}>{a.closed_trades}</td>
                      <td className={cell}>{a.open_trades}</td>
                      <td className={cell}>{percent(a.balance > 0 ? a.open_risk / a.balance : null, 2)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
