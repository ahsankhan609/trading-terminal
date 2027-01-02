import { useCallback, useEffect, useState } from "react";
import { Bell, Toasts } from "@/components/Bell";
import { Closing, useClosing } from "@/components/Closing";
import { CommandBar } from "@/components/CommandBar";
import { LeaveFocus, useFocusMode } from "@/components/Focus";
import { SideMenu } from "@/components/SideMenu";
import { StatusBar } from "@/components/StatusBar";
import { WelcomeBack } from "@/components/WelcomeBack";
import { api, BackendUnreachable, HIDDEN, type Health, type Instrument, type Offered, onOtherWindow, type Quote, type Settings as SettingsData, useLive } from "@/lib/api";
import { useShown } from "@/lib/shown";
import { useStartFacts } from "@/lib/facts";
import { useScenery } from "@/lib/scenery";
import { applyLook } from "@/lib/look";
import { saveDrawings } from "@/chart/useDrawings";
import { useAlerts, useOpenAlert } from "@/lib/alerts";
import { onBack, type Page, screenPath, show } from "@/lib/address";
import { useAway } from "@/lib/away";
import { type AskedEvent, onAskedEvent } from "@/lib/calendar";
import { SCREENS, type ScreenId } from "@/lib/screens";
import { systemTimezone } from "@/lib/time";
import { cn } from "@/lib/utils";
import { Calendar } from "@/screens/Calendar";
import { Macro } from "@/screens/Macro";
import { Markets } from "@/screens/Markets";
import { NewsFeed } from "@/components/NewsFeed";
import type { AskedChart } from "@/chart/tabs";
import { ChartTabs } from "@/screens/ChartWindow";
import { Paper } from "@/screens/Paper";
import { Predictions } from "@/screens/Predictions";
import { Signals } from "@/screens/Signals";
import { Planned } from "@/screens/Planned";
import { Settings, type Tab, TABS } from "@/screens/Settings";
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

const NO_QUOTES: Quote[] = [];
const settingsTab = (part: string): Tab => TABS.find((t) => t.id === part)?.id ?? "tasks";

export default function App({ first }: { first: Extract<Page, { kind: "main" }> }) {
  const health = useHealth();
  const quitting = useClosing();
  const [focus, toggleFocus] = useFocusMode();
  const [screen, setScreen] = useState<ScreenId>(first.screen);
  const [selected, setSelected] = useState(() => localStorage.getItem(LAST_INSTRUMENT) ?? "GOLD");
  const shown = useShown();
  /** The instrument of the active chart on the Charts screen, and one that is to be opened there. */
  const [charted, setCharted] = useState((first.screen === "charts" && first.part) || "");
  const [askedChart, setAskedChart] = useState<AskedChart | null>(charted ? { symbol: charted, address: true } : null);
  const chartShown = useCallback(() => setAskedChart(null), []);
  const live = useLive(!shown ? HIDDEN : (screen === "charts" && charted) || selected);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [loadError, setLoadError] = useState("");
  const connected = health.state === "connected";
  const facts = useStartFacts(connected && settings !== null, instruments, live, settings?.timezone ?? systemTimezone);
  const scenery = useScenery(connected);
  const away = useAway(live);
  /** The checklist is only for the start. Later problems are shown in the bar at the bottom. */
  const [started, setStarted] = useState(false);
  const start = useCallback(() => setStarted(true), []);
  const backendFailed = health.state === "error" && !health.docker;
  const [tab, setTab] = useState(() => settingsTab(first.screen === "settings" ? first.part : ""));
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
  const [part, setPart] = useState((first.screen === "macro" && first.part) || "overview");
  const showMacro = useCallback((next: string) => {
    setPart(next || "overview");
    setScreen("macro");
  }, []);
  const [predicted, setPredicted] = useState((first.screen === "predictions" && first.part) || "today");
  const [signal, setSignal] = useState(first.screen === "signals" ? first.part : "");
  const [account, setAccount] = useState(first.screen === "paper" ? first.part : "");
  /** The trade on the Signals screen was opened from an account. */
  const [fromAccount, setFromAccount] = useState(false);
  const showSignal = useCallback((next: string) => {
    setFromAccount(next !== "");
    setSignal(next);
    setScreen("signals");
  }, []);
  const showSignals = useCallback(() => showSignal(""), [showSignal]);
  /** The menu opens the whole list of signals or accounts, also when one of them is open. */
  const openScreen = useCallback((id: ScreenId) => {
    if (id === "signals") return showSignals();
    if (id === "paper") setAccount("");
    setScreen(id);
  }, [showSignals]);
  useEffect(() => {
    const now = SCREENS.find((s) => s.id === screen)!;
    document.title = screen === "markets" ? "Macro Terminal" : `${now.name} · Macro Terminal`;
    const inside = screen === "macro" && part !== "overview" ? part : screen === "predictions" && predicted !== "today" ? predicted : screen === "settings" ? tab : screen === "charts" ? charted : screen === "signals" ? signal : screen === "paper" ? account : "";
    // The old address of a screen that is a part of the news now. Back would only come here again.
    const moved = location.pathname.startsWith("/sentiment");
    // Back leaves the charts, and does not go through all instruments that were on them.
    show(screenPath(screen, inside), moved || (screen === "charts" && location.pathname.startsWith("/charts")) ? "replace" : "push");
  }, [screen, part, predicted, tab, charted, signal, account]);
  useEffect(() => onBack((page) => {
    if (page.kind !== "main") return;
    setScreen(page.screen);
    if (page.screen === "charts" && page.part) setAskedChart({ symbol: page.part, address: true });
    if (page.screen === "macro") setPart(page.part || "overview");
    if (page.screen === "predictions") setPredicted(page.part || "today");
    if (page.screen === "signals") setSignal(page.part);
    if (page.screen === "paper") setAccount(page.part);
    if (page.screen === "settings") setTab(settingsTab(page.part));
  }), []);
  const showModels = useCallback(() => {
    setPredicted("contest");
    setScreen("predictions");
  }, []);
  const showNews = useCallback(() => setScreen("news"), []);
  const openAlert = useOpenAlert({ onTasks: showTasks, onNews: showNews, onEvent: showEvent, onMacro: showMacro, onSignals: showSignals, onModels: showModels });
  const alerts = useAlerts(live, settings?.alert_sound ?? true, openAlert);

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
    showInstrument(symbol);
  }

  /** Puts an instrument of IC Markets in the watchlist, from the news. */
  async function addBrokers(symbol: string) {
    await api.addInstrument({ symbol, source: "icmarkets" });
    setInstruments(await api.instruments());
  }

  /** From the bar at the top: on the Charts screen as a chart, and everywhere else on Markets. */
  function showInstrument(symbol: string) {
    if (screen === "charts") return setAskedChart({ symbol });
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
    <div className="enter relative flex h-full">
      {!focus && <SideMenu screen={screen} onScreen={openScreen} />}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Kept in focus mode, so that Ctrl+K still works. */}
        <div className={cn(focus && "pointer-events-none absolute inset-x-0 top-0 z-30 bg-background opacity-0 focus-within:pointer-events-auto focus-within:opacity-100")}>
        <CommandBar
          over={focus}
          onFocusMode={toggleFocus}
          instruments={instruments}
          onScreen={setScreen}
          onInstrument={showInstrument}
          onAdd={add}
          bell={<Bell newest={live?.bell ?? 0} unseen={live?.unseen ?? 0} timezone={settings?.timezone ?? systemTimezone} onOpen={openAlert} />}
        />
        </div>
        <main className={cn("relative min-h-0 flex-1", focus && "py-2")}>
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
            ) : screen === "charts" ? (
              <div className="h-full px-2">
                <ChartTabs
                  page live={live} instruments={instruments} timezone={settings.timezone ?? systemTimezone} focus={focus} onFocus={toggleFocus}
                  asked={askedChart} onAsked={chartShown} onSymbol={setCharted} onAdded={async () => setInstruments(await api.instruments())}
                />
              </div>
            ) : screen === "news" ? (
              <NewsFeed
                instruments={instruments}
                live={live}
                timezone={settings.timezone ?? systemTimezone}
                off={settings.news_off}
                onOff={async (news_off) => setSettings(await api.saveSettings({ news_off }))}
                onAdd={addBrokers}
              />
            ) : screen === "calendar" ? (
              <Calendar version={live?.calendar} timezone={settings.timezone ?? systemTimezone} asked={asked} onShown={eventShown} />
            ) : screen === "macro" ? (
              <Macro part={part} onPart={setPart} version={live?.macro} instruments={instruments} timezone={settings.timezone ?? systemTimezone} />
            ) : screen === "predictions" ? (
              <Predictions part={predicted} onPart={setPredicted} version={live?.predictions} quotes={live?.quotes ?? NO_QUOTES} timezone={settings.timezone ?? systemTimezone} />
            ) : screen === "signals" ? (
              <Signals
                part={signal} onReturn={fromAccount ? () => setScreen("paper") : null} version={live?.trading} instruments={instruments} timezone={settings.timezone ?? systemTimezone}
                onPart={(next) => {
                  setFromAccount(false);
                  setSignal(next);
                }}
                onAccount={(id) => {
                  setAccount(`${id}`);
                  setScreen("paper");
                }}
              />
            ) : screen === "paper" ? (
              <Paper part={account} onPart={setAccount} onSignal={showSignal} version={live?.trading} instruments={instruments} timezone={settings.timezone ?? systemTimezone} />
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
          {away.before && settings && (
            <WelcomeBack
              before={away.before}
              instruments={instruments}
              live={live}
              events={facts.events?.list ?? []}
              timezone={settings.timezone ?? systemTimezone}
              onInstrument={(symbol) => {
                setSelected(symbol);
                setScreen("markets");
                away.dismiss();
              }}
              onEvent={(event) => {
                showEvent({ event });
                away.dismiss();
              }}
              onClose={away.dismiss}
            />
          )}
        </main>
        <Toasts notes={alerts.toasts} onOpen={openAlert} onClose={alerts.close} />
        {focus && <LeaveFocus onClick={toggleFocus} />}
        {!focus && <StatusBar health={health} live={live} instruments={instruments} timezone={settings?.timezone ?? systemTimezone} onTasks={showTasks} />}
      </div>
    </div>
  );
}
