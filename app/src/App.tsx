import { useEffect, useState } from "react";
import { CommandBar } from "@/components/CommandBar";
import { StatusBar } from "@/components/StatusBar";
import { api, BackendUnreachable, type Health, type Instrument, type Offered, onOtherWindow, type Settings as SettingsData, useLive } from "@/lib/api";
import { useAlerts } from "@/lib/alerts";
import { SCREENS, type ScreenId } from "@/lib/screens";
import { systemTimezone } from "@/lib/time";
import { cn } from "@/lib/utils";
import { Markets } from "@/screens/Markets";
import { NewsFeed } from "@/components/NewsFeed";
import { Planned } from "@/screens/Planned";
import { Settings } from "@/screens/Settings";

const STARTING: Health = {
  state: "connecting",
  message: "Starting the backend.",
  postgres: null,
  timescaledb: null,
  pgvector: null,
};
/** Python takes a few seconds to start, or longer on a busy laptop. */
const STARTUP_GRACE_MS = 45_000;
const LAST_INSTRUMENT = "last-instrument";

function useHealth() {
  const [health, setHealth] = useState(STARTING);
  useEffect(() => {
    const started = Date.now();
    let reached = false;
    let timer: number;
    let stopped = false;
    async function poll() {
      let next: Health;
      try {
        next = await api.health();
        reached = true;
      } catch (error) {
        const waiting = error instanceof BackendUnreachable && !reached && Date.now() - started < STARTUP_GRACE_MS;
        next = waiting ? STARTING : { ...STARTING, state: "error", message: (error as Error).message };
      }
      if (stopped) return;
      setHealth(next);
      timer = window.setTimeout(poll, next.state === "connected" ? 5000 : 1000);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);
  return health;
}

export default function App() {
  const health = useHealth();
  const [screen, setScreen] = useState<ScreenId>("markets");
  const [selected, setSelected] = useState(() => localStorage.getItem(LAST_INSTRUMENT) ?? "GOLD");
  const live = useLive(selected);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [loadError, setLoadError] = useState("");
  const connected = health.state === "connected";
  useAlerts(live?.alerts ?? 0, settings?.alert_sound ?? true);

  useEffect(() => {
    if (!connected) return;
    let stale = false;
    async function load() {
      const [list, saved] = await Promise.all([api.instruments(), api.settings()]);
      const current = saved.timezone ? saved : await api.saveSettings({ timezone: systemTimezone });
      if (stale) return;
      setInstruments(list);
      // The remembered one may not be in the watchlist any more.
      setSelected((last) => (list.some((i) => i.symbol === last) ? last : (list[0]?.symbol ?? "")));
      setSettings(current);
      setLoadError("");
    }
    const reload = () => void load().catch((error: Error) => !stale && setLoadError(error.message));
    reload();
    const ignore = onOtherWindow(reload);
    return () => {
      stale = true;
      ignore();
    };
  }, [connected]);

  useEffect(() => localStorage.setItem(LAST_INSTRUMENT, selected), [selected]);

  useEffect(() => {
    if (!settings) return;
    document.documentElement.dataset.accent = settings.accent;
    document.documentElement.style.fontSize = `${settings.font_size}px`;
  }, [settings]);

  async function add(found: Offered) {
    const { symbol } = await api.addInstrument(found);
    setInstruments(await api.instruments());
    setSelected(symbol);
    setScreen("markets");
  }

  const current = SCREENS.find((s) => s.id === screen)!;
  return (
    <div className="flex h-full flex-col">
      <CommandBar
        instruments={instruments}
        onScreen={setScreen}
        onInstrument={(symbol) => {
          setSelected(symbol);
          setScreen("markets");
        }}
        onAdd={add}
      />
      <nav aria-label="Screens" className="flex shrink-0 overflow-x-auto border-b">
        {SCREENS.map((s) => (
          <button
            key={s.id}
            type="button"
            aria-current={s.id === screen ? "page" : undefined}
            onClick={() => setScreen(s.id)}
            className={cn(
              "h-8 shrink-0 border-r px-4 hover:bg-muted",
              s.id === screen && "bg-primary font-semibold text-primary-foreground hover:bg-primary",
            )}
          >
            {s.name}
          </button>
        ))}
      </nav>
      <main className="min-h-0 flex-1">
        {!settings ? (
          <div className="p-4">
            <p>{loadError || health.message}</p>
            {health.state === "error" && (
              <p className="mt-2 text-muted-foreground">This screen updates by itself when the connection returns.</p>
            )}
          </div>
        ) : "phase" in current ? (
          <Planned {...current} />
        ) : screen === "news" ? (
          <NewsFeed
            instruments={instruments}
            live={live}
            timezone={settings.timezone ?? systemTimezone}
            off={settings.news_off}
            onOff={async (news_off) => setSettings(await api.saveSettings({ news_off }))}
          />
        ) : screen === "settings" ? (
          <Settings
            settings={settings}
            health={health}
            onSave={async (changes) => setSettings(await api.saveSettings(changes))}
          />
        ) : (
          <Markets
            instruments={instruments}
            selected={selected}
            onSelect={setSelected}
            live={live}
            timezone={settings.timezone ?? systemTimezone}
            onAdd={add}
            onRemove={async (symbol) => {
              await api.removeInstrument(symbol);
              const left = await api.instruments();
              setInstruments(left);
              setSelected(left[0]?.symbol ?? "");
            }}
            onPause={async (history_paused) => setSettings(await api.saveSettings({ history_paused }))}
          />
        )}
      </main>
      <StatusBar health={health} live={live} timezone={settings?.timezone ?? systemTimezone} />
    </div>
  );
}
