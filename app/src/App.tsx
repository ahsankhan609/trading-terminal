import { useCallback, useEffect, useState } from "react";
import { Closing, useClosing } from "@/components/Closing";
import { CommandBar } from "@/components/CommandBar";
import { SideMenu } from "@/components/SideMenu";
import { StatusBar } from "@/components/StatusBar";
import { api, BackendUnreachable, HIDDEN, type Health, type Instrument, type Offered, onOtherWindow, type Settings as SettingsData, useLive } from "@/lib/api";
import { useShown } from "@/lib/shown";
import { useStartFacts } from "@/lib/facts";
import { useScenery } from "@/lib/scenery";
import { applyLook } from "@/lib/look";
import { saveDrawings } from "@/chart/useDrawings";
import { useAlerts } from "@/lib/alerts";
import { type AskedEvent, onAskedEvent } from "@/lib/calendar";
import { SCREENS, type ScreenId } from "@/lib/screens";
import { systemTimezone } from "@/lib/time";
import { Calendar } from "@/screens/Calendar";
import { Macro } from "@/screens/Macro";
import { Markets } from "@/screens/Markets";
import { NewsFeed } from "@/components/NewsFeed";
import { Planned } from "@/screens/Planned";
import { Settings, type Tab } from "@/screens/Settings";
import { Startup } from "@/screens/Startup";

const STARTING: Health = {
  state: "connecting",
  message: "Starting the backend.",
  postgres: null,
  timescaledb: null,
  pgvector: null,
};
/** Python takes a few seconds to start, or longer on a busy laptop or when packages are repaired. */
const STARTUP_GRACE_MS = 180_000;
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
  const quitting = useClosing();
  const [screen, setScreen] = useState<ScreenId>("markets");
  const [selected, setSelected] = useState(() => localStorage.getItem(LAST_INSTRUMENT) ?? "GOLD");
  const shown = useShown();
  const live = useLive(shown ? selected : HIDDEN);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [loadError, setLoadError] = useState("");
  const connected = health.state === "connected";
  const facts = useStartFacts(connected && settings !== null, instruments, live, settings?.timezone ?? systemTimezone);
  const scenery = useScenery(connected);
  /** The checklist is only for the start. Later problems are shown in the bar at the bottom. */
  const [started, setStarted] = useState(false);
  const start = useCallback(() => setStarted(true), []);
  const backendFailed = health.state === "error" && !health.docker;
  const [tab, setTab] = useState<Tab>("tasks");
  const showTasks = useCallback(() => {
    setTab("tasks");
    setScreen("settings");
  }, []);
  const [asked, setAsked] = useState<AskedEvent | null>(null);
  const showEvent = useCallback((next: AskedEvent) => {
    setAsked(next);
    setScreen("calendar");
  }, []);
  const eventShown = useCallback(() => setAsked(null), []);
  useEffect(() => onAskedEvent(showEvent), [showEvent]);
  useEffect(() => {
    if (connected) void saveDrawings();
  }, [connected]);
  const [part, setPart] = useState("overview");
  const showMacro = useCallback((next: string) => {
    setPart(next || "overview");
    setScreen("macro");
  }, []);
  useAlerts(live, settings?.alert_sound ?? true, showTasks, showEvent, showMacro);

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
    let timer: number;
    const reload = () => {
      clearTimeout(timer);
      load().catch((error: Error) => {
        if (stale) return;
        setLoadError(error.message);
        timer = window.setTimeout(reload, 2000);
      });
    };
    reload();
    const ignore = onOtherWindow(reload);
    return () => {
      stale = true;
      clearTimeout(timer);
      ignore();
    };
  }, [connected]);

  useEffect(() => localStorage.setItem(LAST_INSTRUMENT, selected), [selected]);

  useEffect(() => {
    if (settings) applyLook(settings);
  }, [settings]);

  async function add(found: Offered) {
    const { symbol } = await api.addInstrument(found);
    setInstruments(await api.instruments());
    setSelected(symbol);
    setScreen("markets");
  }

  // Quit: the saving screen has the whole window.
  if (quitting) return <Closing />;

  // The start screen has the whole window.
  if (!started) {
    return (
      <Startup
        failure={backendFailed ? health.message : ""}
        canOpen={settings !== null}
        onReady={start}
        facts={facts}
        scenery={scenery}
        timezone={settings?.timezone ?? systemTimezone}
      />
    );
  }

  const current = SCREENS.find((s) => s.id === screen)!;
  return (
    <div className="enter flex h-full">
      <SideMenu screen={screen} onScreen={setScreen} />
      <div className="flex min-w-0 flex-1 flex-col">
        <CommandBar
          instruments={instruments}
          onScreen={setScreen}
          onInstrument={(symbol) => {
            setSelected(symbol);
            setScreen("markets");
          }}
          onAdd={add}
        />
        <main className="min-h-0 flex-1">
          <div key={screen} className="enter h-full">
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
                onAdd={async (symbol) => {
                  await api.addInstrument({ symbol, source: "icmarkets" });
                  setInstruments(await api.instruments());
                }}
              />
            ) : screen === "calendar" ? (
              <Calendar version={live?.calendar} timezone={settings.timezone ?? systemTimezone} asked={asked} onShown={eventShown} />
            ) : screen === "macro" ? (
              <Macro part={part} onPart={setPart} version={live?.macro} instruments={instruments} timezone={settings.timezone ?? systemTimezone} />
            ) : screen === "settings" ? (
              <Settings
                settings={settings}
                health={health}
                tab={tab}
                onTab={setTab}
                onSettings={setSettings}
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
                onEvent={(event) => showEvent({ event })}
                onPause={async (history_paused) => setSettings(await api.saveSettings({ history_paused }))}
              />
            )}
          </div>
        </main>
        <StatusBar health={health} live={live} instruments={instruments} timezone={settings?.timezone ?? systemTimezone} onTasks={showTasks} />
      </div>
    </div>
  );
}
