import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { openUrl } from "@tauri-apps/plugin-opener";
import { isTauri } from "@tauri-apps/api/core";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { testAlert } from "@/lib/alerts";
import { api, type Broker, type Health, type Provider, type Settings as SettingsData, type TestResult } from "@/lib/api";
import { systemTimezone, timezones } from "@/lib/time";
import { cn } from "@/lib/utils";

type Save = (changes: Partial<SettingsData>) => Promise<void>;

const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-b py-5">
      <h2 className="mb-3 font-semibold text-primary">{title}</h2>
      {children}
    </section>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

function ProviderRow({ provider, onChange }: { provider: Provider; onChange: (provider: Provider) => void }) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<"save" | "test" | "remove" | null>(null);
  const [result, setResult] = useState<TestResult | null>(null);

  async function run(kind: "save" | "test" | "remove", action: () => Promise<TestResult | null>) {
    setBusy(kind);
    setResult(null);
    try {
      setResult(await action());
    } catch (error) {
      setResult({ ok: false, message: errorText(error) });
    } finally {
      setBusy(null);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void run("save", async () => {
      onChange(await api.saveKey(provider.id, values));
      setValues({});
      return { ok: true, message: "Saved to Windows Credential Manager." };
    });
  }

  const typed = provider.fields.some((f) => values[f.id]?.trim());
  const noun = provider.broker ? "login" : "key";
  const status = !provider.enabled ? "Not available yet" : provider.configured ? `Saved ${noun}` : `No ${noun} saved`;
  return (
    <form onSubmit={save} className={cn("border bg-card p-3", !provider.enabled && "opacity-70")}>
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h3 className="font-semibold">{provider.name}</h3>
        <span className={provider.configured ? "text-positive" : "text-muted-foreground"}>{status}</span>
        {provider.enabled && !provider.broker && (
          <a
            href={provider.signup_url}
            target="_blank"
            rel="noreferrer"
            className="ml-auto text-primary underline underline-offset-2"
            onClick={(event) => {
              if (!isTauri()) return;
              event.preventDefault();
              void openUrl(provider.signup_url);
            }}
          >
            Get a key
          </a>
        )}
      </div>
      <p className="mb-3 text-muted-foreground">{provider.purpose}</p>
      {provider.enabled && (
        <>
          <div className="grid gap-3 sm:grid-cols-[repeat(auto-fit,minmax(13rem,1fr))]">
            {provider.fields.map((f) => (
              <Field key={f.id} label={f.label}>
                <Input
                  type={f.secret ? "password" : "text"}
                  value={values[f.id] ?? ""}
                  onChange={(e) => setValues({ ...values, [f.id]: e.target.value })}
                  placeholder={provider.configured ? "Saved. Type to replace" : ""}
                  autoComplete="off"
                  spellCheck={false}
                />
              </Field>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button type="submit" disabled={!typed || busy !== null}>{busy === "save" ? "Saving…" : `Save ${noun}`}</Button>
            <Button
              variant="outline"
              disabled={!provider.configured || typed || busy !== null}
              onClick={() => run("test", () => api.testKey(provider.id))}
            >
              {busy === "test" ? "Testing…" : provider.broker ? "Log in now" : "Test connection"}
            </Button>
            {provider.configured && (
              <Button
                variant="destructive"
                disabled={busy !== null}
                onClick={() =>
                  run("remove", async () => {
                    onChange(await api.deleteKey(provider.id));
                    return { ok: true, message: `The ${noun} was removed.` };
                  })
                }
              >
                Remove {noun}
              </Button>
            )}
            <span role="status" className={result?.ok ? "text-positive" : "text-destructive"}>{result?.message}</span>
          </div>
        </>
      )}
    </form>
  );
}

function BrokerRow({ id, name }: Pick<Broker, "id" | "name">) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<TestResult | null>(null);

  async function check() {
    setBusy(true);
    setResult(null);
    try {
      setResult(await api.checkBroker(id));
    } catch (error) {
      setResult({ ok: false, message: errorText(error) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2 border bg-card p-3">
      <h3 className="w-28 font-semibold">{name}</h3>
      <Button disabled={busy} onClick={check}>{busy ? "Checking…" : "Open and check"}</Button>
      <span role="status" className={result?.ok ? "text-positive" : "text-destructive"}>{result?.message}</span>
    </div>
  );
}

export function Settings({ settings, health, onSave }: { settings: SettingsData; health: Health; onSave: Save }) {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.providers().then(setProviders, (e) => setError(errorText(e)));
  }, []);

  const update = (next: Provider) => setProviders((all) => all.map((x) => (x.id === next.id ? next : x)));

  const save = (changes: Partial<SettingsData>) => {
    setError("");
    onSave(changes).catch((e) => setError(errorText(e)));
  };

  return (
    <div className="h-full overflow-y-auto px-4 pb-8">
      <div className="max-w-4xl">
        <h1 className="pt-4 text-xl font-semibold text-primary">Settings</h1>
        <p role="alert" className="text-destructive">{error}</p>

        <Section title="Prices">
          <p className="mb-3 max-w-[70ch] text-muted-foreground">
            Prices come from the MetaTrader 5 of IC Markets. Log in there: no password is needed here. This app only reads
            prices and never places orders. For a live account, use its investor password, which cannot trade. The app opens
            MetaTrader 5 when it starts and closes it when you leave, unless you opened it yourself.
          </p>
          <div className="space-y-2">
            <BrokerRow id="icmarkets" name="IC Markets" />
            {providers.filter((p) => p.broker).map((p) => (
              <ProviderRow key={p.id} provider={p} onChange={update} />
            ))}
          </div>
          <p className="mt-3 max-w-[70ch] text-muted-foreground">
            Saving a login is optional, because MetaTrader 5 remembers its own. It stays in Windows Credential Manager on this
            laptop. “Log in now” makes that MetaTrader 5 read only: to trade there, log in again with your main password.
          </p>
        </Section>

        <Section title="API keys">
          <p className="mb-3 max-w-[70ch] text-muted-foreground">
            Keys are kept in Windows Credential Manager on this laptop, never in the database or on GitHub. A saved key is
            never shown again.
          </p>
          <div className="space-y-2">
            {providers.filter((p) => !p.broker).map((p) => (
              <ProviderRow key={p.id} provider={p} onChange={update} />
            ))}
          </div>
        </Section>

        <Section title="Alerts">
          <label className="flex items-center gap-3">
            <input type="checkbox" checked={settings.alerts} onChange={(e) => save({ alerts: e.target.checked })} className="size-4 accent-primary" />
            Let Windows show urgent news, such as a central bank decision
          </label>
          <label className="mt-2 flex items-center gap-3">
            <input
              type="checkbox"
              checked={settings.alert_sound}
              disabled={!settings.alerts}
              onChange={(e) => save({ alert_sound: e.target.checked })}
              className="size-4 accent-primary"
            />
            With sound
          </label>
          <Button
            variant="outline"
            className="mt-3"
            onClick={() => testAlert(settings.alert_sound).catch((e) => setError(`Windows did not show the alert. ${String(e)}`))}
          >
            Show a test alert
          </Button>
          <p className="mt-3 max-w-[70ch] text-muted-foreground">
            A click on an alert opens the news. There is at most one a minute. “Do not disturb” in Windows hides them.
          </p>
        </Section>

        <Section title="Time">
          <div className="max-w-sm">
            <Field label="Display timezone">
              <Select value={settings.timezone ?? systemTimezone} onChange={(e) => save({ timezone: e.target.value })}>
                {timezones.map((zone) => (
                  <option key={zone} value={zone}>
                    {zone === systemTimezone ? `${zone} (this laptop)` : zone}
                  </option>
                ))}
              </Select>
            </Field>
            <p className="mt-2 text-muted-foreground">Data is always stored in UTC.</p>
          </div>
        </Section>

        <Section title="Appearance">
          <div className="grid max-w-sm grid-cols-2 gap-3">
            <Field label="Accent colour">
              <Select value={settings.accent} onChange={(e) => save({ accent: e.target.value as SettingsData["accent"] })}>
                <option value="amber">Amber</option>
                <option value="orange">Orange</option>
                <option value="green">Green</option>
              </Select>
            </Field>
            <Field label="Text size">
              <Select value={settings.font_size} onChange={(e) => save({ font_size: Number(e.target.value) })}>
                {[11, 12, 13, 14, 15, 16, 17].map((size) => (
                  <option key={size} value={size}>{size} px</option>
                ))}
              </Select>
            </Field>
          </div>
        </Section>

        <Section title="Database">
          <dl className="grid max-w-sm grid-cols-2 gap-y-1">
            <dt className="text-muted-foreground">PostgreSQL</dt><dd>{health.postgres ?? "–"}</dd>
            <dt className="text-muted-foreground">TimescaleDB</dt><dd>{health.timescaledb ?? "–"}</dd>
            <dt className="text-muted-foreground">pgvector</dt><dd>{health.pgvector ?? "–"}</dd>
          </dl>
        </Section>
      </div>
    </div>
  );
}
