import { type ReactNode, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { type AccountWanted, CURRENCIES, type Market, type MarketKind, SESSION_KEYS, type SessionKey, SESSIONS, type Strategy } from "@/lib/trading";
import { cn } from "@/lib/utils";
import { Problem } from "./parts";

type Props = {
  title: string;
  start: AccountWanted;
  /** The account has traded: only its name and notes can change. */
  fixed?: boolean;
  onSave: (wanted: AccountWanted) => Promise<void>;
  onCancel: () => void;
};

function Field({ name, help, children }: { name: string; help?: string; children: ReactNode }) {
  return (
    <label className="block min-w-0">
      <span className="mb-1 block font-semibold">{name}</span>
      {children}
      {help && <span className="mt-1 block text-muted-foreground">{help}</span>}
    </label>
  );
}

const KINDS: [MarketKind, string][] = [["index", "Indices"], ["metal", "Metals"], ["energy", "Energy"], ["fx", "Forex"], ["share", "Shares"]];

type MarketsProps = { markets: Market[]; chosen: string[]; some: boolean; disabled: boolean; onChange: (chosen: string[], some: boolean) => void };

/** All instruments of the chosen sessions, or only those that are switched on. */
function Markets({ markets, chosen, some, disabled, onChange }: MarketsProps) {
  const choice = (name: string, on: boolean) => (
    <label className="flex w-fit items-center gap-2">
      <input type="radio" name="which-markets" className="size-4 accent-primary" checked={some === on} disabled={disabled} onChange={() => onChange(chosen, on)} />
      {name}
    </label>
  );
  return (
    <fieldset className="space-y-3">
      <legend className="mb-2 font-semibold">Instruments</legend>
      <div className="flex flex-wrap gap-x-6 gap-y-2">
        {choice(`All ${markets.length || ""} instruments`, false)}
        {choice(`Only those I choose${some && chosen.length ? ` (${chosen.length})` : ""}`, true)}
      </div>
      {some && KINDS.filter(([kind]) => markets.some((m) => m.kind === kind)).map(([kind, title]) => (
        <div key={kind} role="group" aria-label={title} className="flex flex-wrap items-center gap-2">
          <span className="w-16 text-muted-foreground">{title}</span>
          {markets.filter((m) => m.kind === kind).map(({ symbol, name }) => {
            const on = chosen.includes(symbol);
            return (
              <button key={symbol} type="button" title={name} aria-pressed={on} disabled={disabled} className={cn("chip disabled:opacity-60", on && "chip-on")} onClick={() => onChange(on ? chosen.filter((s) => s !== symbol) : [...chosen, symbol], true)}>
                {symbol}
              </button>
            );
          })}
        </div>
      ))}
    </fieldset>
  );
}

/** 0.0025 as "0.25", without the crumbs of the computer. */
const hundred = (part: number) => `${+(part * 100).toFixed(6)}`;

/** Makes or changes an account. The server checks everything again. */
export function AccountForm({ title, start, fixed = false, onSave, onCancel }: Props) {
  const [texts, setTexts] = useState({
    name: start.name, notes: start.notes, currency: start.currency, commission: start.commission,
    start_balance: `${start.start_balance}`, risk: hundred(start.risk), most_risk: hundred(start.most_risk),
    commission_buy: `${start.commission_buy}`, commission_sell: `${start.commission_sell}`, slippage: hundred(start.slippage),
  });
  const [markets, setMarkets] = useState({ chosen: start.markets, some: start.markets.length > 0 });
  const [nights, setNights] = useState(start.nights);
  const [sessions, setSessions] = useState(start.sessions);
  const [strategy, setStrategy] = useState<Strategy | null>(null);
  useEffect(() => {
    api.strategy().then(setStrategy, (e: Error) => setError(e.message));
  }, []);
  /** Those that at least one of these sessions trades. */
  const inSessions = (keys: SessionKey[]) => strategy?.markets.filter((m) => keys.some((key) => strategy.sessions[key].live.some((c) => c.symbol === m.symbol))) ?? [];
  function changeSession(key: SessionKey, on: boolean) {
    const next = SESSION_KEYS.filter((k) => (k === key ? on : sessions.includes(k)));
    const left = inSessions(next);
    setSessions(next);
    setMarkets((old) => ({ ...old, chosen: old.chosen.filter((symbol) => left.some((m) => m.symbol === symbol)) }));
  }
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const field = (name: keyof typeof texts) => ({
    value: texts[name],
    onChange: (e: { target: { value: string } }) => setTexts((old) => ({ ...old, [name]: e.target.value })),
  });
  const number = (name: keyof typeof texts, min: number, max: number) => <Input type="number" required step="any" min={min} max={max} disabled={fixed} {...field(name)} />;
  const each = { order: `${texts.currency} for each order`, unit: `${texts.currency} for each share, ounce or barrel`, percent: "% of the value of the order" }[texts.commission];

  async function save() {
    if (!sessions.length) return setError("Choose at least one session.");
    if (markets.some && !markets.chosen.length) return setError("Choose at least one instrument, or all of them.");
    setSaving(true);
    setError("");
    try {
      const { name, notes, currency, commission } = texts;
      await onSave({
        // An account that has traded keeps its exact numbers.
        ...start,
        name: name.trim(),
        notes: notes.trim(),
        ...(!fixed && {
          currency, commission, nights, sessions, markets: markets.some ? markets.chosen : [],
          start_balance: Number(texts.start_balance), risk: Number(texts.risk) / 100, most_risk: Number(texts.most_risk) / 100,
          commission_buy: Number(texts.commission_buy), commission_sell: Number(texts.commission_sell), slippage: Number(texts.slippage) / 100,
        }),
      });
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  return (
    <form className="surface space-y-5 p-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <h2 className="text-lg font-semibold">{title}</h2>
      {fixed && <p className="max-w-[80ch] text-muted-foreground">This account has traded, so only its name and notes can change. Otherwise its results would mix two sets of rules. Make a copy to try other settings.</p>}
      <div className="grid max-w-5xl grid-cols-[repeat(auto-fit,minmax(min(100%,17rem),1fr))] gap-x-6 gap-y-4">
        <Field name="Name"><Input required maxLength={40} autoFocus {...field("name")} /></Field>
        <Field name="Currency">
          <Select disabled={fixed} {...field("currency")}>{CURRENCIES.map((c) => <option key={c}>{c}</option>)}</Select>
        </Field>
        <Field name="Starting balance">{number("start_balance", 100, 1e9)}</Field>
        <Field name="Risk of a trade, %" help="Of the balance at that time. Your rule is 0.25.">{number("risk", 0.01, 5)}</Field>
        <Field name="Risk of all open trades, %" help="A signal that goes above it is skipped.">{number("most_risk", 0.01, 100)}</Field>
        <Field name="Commission">
          <Select disabled={fixed} {...field("commission")}>
            <option value="order">For each order</option>
            <option value="unit">For each unit</option>
            <option value="percent">Percent of the value</option>
          </Select>
        </Field>
        <Field name="When buying" help={each}>{number("commission_buy", 0, 1000)}</Field>
        <Field name="When selling" help={each}>{number("commission_sell", 0, 1000)}</Field>
        <Field name="Slippage, % of the spread" help="Entries and stops get a price that is this much worse. The spread itself is always paid.">{number("slippage", 0, 500)}</Field>
      </div>
      <label className="flex w-fit items-center gap-2">
        <input type="checkbox" className="size-4 accent-primary" checked={nights} disabled={fixed} onChange={(e) => setNights(e.target.checked)} />
        Overnight costs, as at a broker
      </label>
      <fieldset>
        <legend className="mb-2 font-semibold">Sessions of ORB</legend>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {SESSION_KEYS.map((key) => (
            <label key={key} className="flex items-center gap-2">
              <input type="checkbox" className="size-4 accent-primary" checked={sessions.includes(key)} disabled={fixed || !strategy} onChange={(e) => changeSession(key, e.target.checked)} />
              {SESSIONS[key].name} <span className="text-muted-foreground">{SESSIONS[key].markets}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <Markets {...markets} markets={inSessions(sessions)} disabled={fixed} onChange={(chosen, some) => setMarkets({ chosen, some })} />
      <Field name="Notes"><textarea rows={3} maxLength={2000} className="w-full max-w-5xl rounded-md border border-input bg-background px-2.5 py-1.5" {...field("notes")} /></Field>
      <Problem>{error}</Problem>
      <div className="flex gap-2">
        <Button type="submit" disabled={saving}>{saving ? "Saving" : "Save"}</Button>
        <Button variant="outline" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
