import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { openUrl } from "@tauri-apps/plugin-opener";
import { isTauri } from "@tauri-apps/api/core";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { testAlert } from "@/lib/alerts";
import { api, type Broker, type Health, type Provider, type Settings as SettingsData, type TestResult } from "@/lib/api";
import { photoKeyChanged } from "@/lib/scenery";
import { systemTimezone, timezones } from "@/lib/time";
import { cn } from "@/lib/utils";
import { Backup } from "@/components/Backup";
import { Log } from "@/screens/Log";
import { Models } from "@/screens/Models";
import { BackupPlace, StartWithWindows, Versions } from "@/screens/System";
import { Tasks } from "@/screens/Tasks";

export const TABS = [
  { id: "tasks", name: "Tasks" },
  { id: "connections", name: "Connections and keys" },
  { id: "models", name: "AI models" },
  { id: "alerts", name: "Alerts" },
  { id: "appearance", name: "Appearance" },
  { id: "system", name: "System and backup" },
  { id: "log", name: "Log" },
] as const;
export type Tab = (typeof TABS)[number]["id"];

type Save = (changes: Partial<SettingsData>) => Promise<void>;

const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="surface mb-2 p-4">
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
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
    <form onSubmit={save} className={cn("tile", !provider.enabled && "opacity-70")}>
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
    <div className="tile flex flex-wrap items-center gap-2">
      <h3 className="w-28 font-semibold">{name}</h3>
      <Button disabled={busy} onClick={check}>{busy ? "Checking…" : "Open and check"}</Button>
      <span role="status" className={result?.ok ? "text-positive" : "text-destructive"}>{result?.message}</span>
    </div>
  );
}

const EVENT_ALERTS = [
  { key: "alert_soon", text: "15 minutes before an important event" },
  { key: "alert_results", text: "When its result is out, with the forecast and what prices usually did" },
  { key: "alert_morning", text: "At 8:00: what comes until the next morning. If the laptop is off then, when the app starts, until noon" },
] as const;

export function Settings({ settings, health, tab, onTab, onSave, onSettings }: {
  settings: SettingsData;
  health: Health;
  tab: Tab;
  onTab: (tab: Tab) => void;
  onSave: Save;
  /** They were saved already. */
  onSettings: (settings: SettingsData) => void;
}) {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.providers().then(setProviders, (e) => setError(errorText(e)));
  }, []);

  const update = (next: Provider) => {
    setProviders((all) => all.map((x) => (x.id === next.id ? next : x)));
    if (next.id === "unsplash") photoKeyChanged();
  };

  const save = (changes: Partial<SettingsData>) => {
    setError("");
    onSave(changes).catch((e) => setError(errorText(e)));
  };

  return (
    <div className="h-full overflow-y-auto px-2 pb-2">
      <div>
        <h1 className="sr-only">Settings</h1>
        <div className="sticky top-0 z-10 bg-background pb-2">
        <div role="tablist" aria-label="Settings" className="segmented w-fit max-w-full flex-wrap">
          {TABS.map((t) => (
            <PageLink key={t.id} to={screenPath("settings", t.id)} role="tab" aria-selected={t.id === tab} onOpen={() => onTab(t.id)}>
              {t.name}
            </PageLink>
          ))}
        </div>
        </div>
        <p role="alert" className="px-1 text-destructive">{error}</p>

        {tab === "tasks" && <Tasks timezone={settings.timezone ?? systemTimezone} onSettings={onSettings} />}

        {tab === "connections" && <>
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

        </>}

        {tab === "models" && <Models timezone={settings.timezone ?? systemTimezone} />}

        {tab === "alerts" && <>
        <Section title="Urgent news">
          <label className="flex items-center gap-3">
            <input type="checkbox" checked={settings.alerts} onChange={(e) => save({ alerts: e.target.checked })} className="size-4 accent-primary" />
            Show urgent news, such as a central bank decision
          </label>
          <label className="mt-2 flex items-center gap-3">
            <input
              type="checkbox"
              checked={settings.alerts && settings.alert_others}
              disabled={!settings.alerts}
              onChange={(e) => save({ alert_others: e.target.checked })}
              className="size-4 accent-primary"
            />
            Also very important news that is not about your watchlist, such as the start of a war
          </label>
          <p className="mt-3 max-w-[70ch] text-muted-foreground">A click on it opens the news. There is at most one a minute.</p>
        </Section>

        <Section title="Economic calendar">
          {EVENT_ALERTS.map(({ key, text }) => (
            <label key={key} className="mb-2 flex items-center gap-3">
              <input type="checkbox" checked={settings[key]} onChange={(e) => save({ [key]: e.target.checked })} className="size-4 accent-primary" />
              {text}
            </label>
          ))}
          <p className="mt-3 max-w-[70ch] text-muted-foreground">
            Only events of high importance that move something in your watchlist. A click opens the event.
          </p>
        </Section>

        <Section title="Economy">
          <label className="flex items-center gap-3">
            <input type="checkbox" checked={settings.alert_macro} onChange={(e) => save({ alert_macro: e.target.checked })} className="size-4 accent-primary" />
            Tell me when something unusual happens in the economy
          </label>
          <p className="mt-3 max-w-[70ch] text-muted-foreground">
            The chances of the Fed’s next decision change by 10 points in a day, big traders come to an extreme, or fear, credit or
            real interest rates move more than on 98 of 100 days. A click opens it in Macro.
          </p>
        </Section>

        <Section title="Sound">
          <label className="flex items-center gap-3">
            <input type="checkbox" checked={settings.alert_sound} onChange={(e) => save({ alert_sound: e.target.checked })} className="size-4 accent-primary" />
            All alerts with sound
          </label>
          <Button
            variant="outline"
            className="mt-3"
            onClick={() => testAlert(settings.alert_sound).then((shown) => setError(shown ? "" : "This browser does not allow alerts from the app. Click the icon to the left of the address, then Notifications."), (e) => setError(`The alert was not shown. ${String(e)}`))}
          >
            Show a test alert
          </Button>
          <p className="mt-3 max-w-[70ch] text-muted-foreground">
            The browser shows them while a page of the app is open, also behind other programs. “Do not disturb” in Windows hides them. The bell at the top keeps all alerts for 90 days, also those that came while no page was open.
          </p>
        </Section>

        <Section title="Background tasks">
          <label className="flex items-center gap-3">
            <input type="checkbox" checked={settings.alert_problems} onChange={(e) => save({ alert_problems: e.target.checked })} className="size-4 accent-primary" />
            Tell me when a task has stopped for long
          </label>
          <p className="mt-3 max-w-[70ch] text-muted-foreground">
            For live prices that is 10 minutes while the markets are open, and for the others 30 minutes. A free limit that is
            reached is no problem: the task goes on later by itself.
          </p>
        </Section>
        </>}

        {tab === "appearance" && <>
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
          <div className="grid max-w-lg grid-cols-3 gap-3">
            <Field label="Accent colour">
              <Select value={settings.accent} onChange={(e) => save({ accent: e.target.value as SettingsData["accent"] })}>
                <option value="blue">Blue</option>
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
            <Field label="Movement">
              <Select value={settings.movement} onChange={(e) => save({ movement: e.target.value as SettingsData["movement"] })}>
                <option value="off">Off</option>
                <option value="calm">Calm</option>
                <option value="lively">Lively</option>
              </Select>
            </Field>
          </div>
          <p className="mt-2 max-w-[70ch] text-muted-foreground">
            “Show animations” switched off in Windows stops all movement, whatever is chosen here.
          </p>
        </Section>

        </>}

        {tab === "system" && <>
        <Section title="Start">
          {isTauri() ? <>
            <StartWithWindows onError={setError} />
            <p className="mt-3 max-w-[70ch] text-muted-foreground">
              The app starts Docker, the database and MetaTrader 5 by itself. The X hides the window, and the work goes on. Quit,
              with a right click on the icon beside the clock, also closes what the app has started.
            </p>
          </> : (
            <p className="max-w-[70ch] text-muted-foreground">
              “Start Macro Terminal” in the folder of the app starts everything: Docker, the app and MetaTrader 5. Its small window has
              to stay open, but you can minimise it. Prices and news are then collected all the time, also when this page is closed. To
              start it together with Windows, put a shortcut to it into the Startup folder: press Windows + R, type shell:startup, press
              Enter, and drop the shortcut there. Delete the shortcut to stop that.
            </p>
          )}
        </Section>
        <Section title="Backup">
          <Backup timezone={settings.timezone ?? systemTimezone} onError={setError} />
          <BackupPlace chosen={settings.backup_cloud} onChoose={(backup_cloud) => save({ backup_cloud })} onError={setError} />
          <label className="mt-3 flex items-center gap-3">
            <input type="checkbox" checked={settings.alert_backup} onChange={(e) => save({ alert_backup: e.target.checked })} className="size-4 accent-primary" />
            Tell me when the weekly backup is ready to be copied
          </label>
        </Section>
        <Section title="Versions">
          <Versions health={health} />
        </Section>
        </>}

        {tab === "log" && <Log timezone={settings.timezone ?? systemTimezone} />}
      </div>
    </div>
  );
}
