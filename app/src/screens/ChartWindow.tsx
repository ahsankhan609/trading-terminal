import { type ComponentProps, memo, useCallback, useEffect, useRef, useState } from "react";
import { Link } from "@/chart/link";
import type { Study } from "@/chart/studies";
import { activeCell, type AskedChart, type Cell, gridOf, nameOf, shownCells, type Tab, useTabs } from "@/chart/tabs";
import type { Tool } from "@/chart/tools";
import { lookOf, useDrawings } from "@/chart/useDrawings";
import { Toolbar } from "@/components/ChartTools";
import { type CallChoice, CallsMenu, useCallChoice } from "@/components/ChartCalls";
import { CalendarIcon } from "@/components/ChartEvents";
import { Bolt } from "@/components/NewsFeed";
import { FocusIcon, FOCUS_KEYS, LeaveFocus, useFocusMode } from "@/components/Focus";
import { LayoutMenu } from "@/components/LayoutMenu";
import { type Drawing, PriceChart } from "@/components/PriceChart";
import { AddIndicator } from "@/components/StudyList";
import { SymbolPicker } from "@/components/SymbolPicker";
import { TickPrice } from "@/components/TickPrice";
import { Shapes } from "@/components/Shapes";
import { api, type Indicator, type Instrument, type Live, onOtherWindow, type Quote, type Settings, useLive } from "@/lib/api";
import { TIMEFRAMES } from "@/lib/bars";
import { chartPath, onBack, show } from "@/lib/address";
import { applyLook } from "@/lib/look";
import { changeToday, changeTone, formatPercent, formatPoints, formatPrice, SOURCE_TEXT, stateText } from "@/lib/quotes";
import { formatTime, systemTimezone } from "@/lib/time";
import { cn } from "@/lib/utils";

const NEWS = "chart-news"; // whether the news is shown on the charts
const EVENTS = "chart-events";
const OPENED = "charts:page"; // the page of the charts was opened before
const START = "NVDA.NAS";
const KEPT = 4; // tabs that stay as they were while another one is on screen

/** The same object while nothing in it changes, so that the charts are not made again. */
function useSame<T>(value: T): T {
  const kept = useRef(value);
  if (kept.current !== value && JSON.stringify(kept.current) !== JSON.stringify(value)) kept.current = value;
  return kept.current;
}

/** The charts in a window of their own. */
export function ChartWindow({ symbol: first }: { symbol: string | null }) {
  const [asked, setAsked] = useState<AskedChart | null>(first ? { symbol: first, address: true } : null);
  const [symbol, setSymbol] = useState("");
  const live = useLive(symbol);
  const [instruments, setInstruments] = useState<Instrument[]>();
  const [settings, setSettings] = useState<Settings>();
  const [error, setError] = useState("");
  const [focus, toggleFocus] = useFocusMode();
  useEffect(() => {
    document.title = symbol ? `${symbol} chart · Macro Terminal` : "Charts · Macro Terminal";
  }, [symbol]);
  const shows = useCallback((next: string) => {
    setSymbol(next);
    show(next ? chartPath(next) : "/chart", "replace");
  }, []);
  useEffect(() => onBack((page) => page.kind === "chart" && page.symbol && setAsked({ symbol: page.symbol, address: true })), []);

  useEffect(() => {
    let timer: number;
    let stopped = false;
    async function load() {
      clearTimeout(timer);
      try {
        const [list, saved] = await Promise.all([api.instruments(), api.settings()]);
        if (stopped) return;
        applyLook(saved);
        setInstruments(list);
        setSettings(saved);
        setError("");
      } catch (e) {
        if (stopped) return;
        setError((e as Error).message);
        timer = window.setTimeout(load, 1000);
      }
    }
    void load();
    const ignore = onOtherWindow(() => void load());
    return () => {
      stopped = true;
      clearTimeout(timer);
      ignore();
    };
  }, []);

  if (!instruments || !settings) return error ? <p className="p-4">{error}</p> : <Shapes kind="cards" className="p-2" />;
  return (
    <main className="relative h-full p-1.5">
      {focus && <LeaveFocus onClick={toggleFocus} />}
      <ChartTabs
        {...{ live, instruments, focus, asked }} timezone={settings.timezone ?? systemTimezone} onFocus={toggleFocus} onAsked={() => setAsked(null)}
        onSymbol={shows} onAdded={async () => setInstruments(await api.instruments())}
      />
    </main>
  );
}

type Props = {
  /** A screen of the main window, and not a window of its own. */
  page?: boolean;
  live: Live | null;
  instruments: Instrument[];
  timezone: string;
  focus: boolean;
  onFocus: () => void;
  /** A chart to show, until `onAsked` says that it is there. */
  asked: AskedChart | null;
  onAsked: () => void;
  /** The active chart is of another instrument now. */
  onSymbol: (symbol: string) => void;
  /** Something came into the watchlist: the instruments have to be read again. */
  onAdded: () => Promise<void>;
};

/** Tabs with one to four charts each. The page and the window have the same ones. */
export function ChartTabs({ page = false, live, instruments: given, timezone, focus, onFocus, asked, onAsked, onSymbol, onAdded }: Props) {
  const instruments = useSame(given);
  const tabs = useTabs(!page);
  const { shown, changeCell, activate, openChart } = tabs;
  const cell = shown && activeCell(shown);
  const symbol = cell?.symbol;
  useEffect(() => onSymbol(symbol ?? ""), [onSymbol, symbol]);
  // Without an address, the page opens with this share the first time and when there is no tab. After that, with the last tabs.
  const [empty] = useState(page && !asked && (tabs.tabs.length === 0 || !localStorage.getItem(OPENED)));
  useEffect(() => {
    if (!empty) return;
    localStorage.setItem(OPENED, "true");
    const start = instruments.find((i) => i.symbol.startsWith(START)) ?? instruments[0];
    if (start) openChart({ symbol: start.symbol });
  }, [empty, openChart]);
  useEffect(() => {
    if (!asked) return;
    openChart(asked);
    onAsked();
  }, [asked, onAsked, openChart]);
  const [indicators, setIndicators] = useState<Indicator[]>();
  const [error, setError] = useState("");
  const [news, setNews] = useState(() => localStorage.getItem(NEWS) !== "false");
  const [events, setEvents] = useState(() => localStorage.getItem(EVENTS) !== "false");
  const [calls, setCalls] = useCallChoice();
  const [drawing, setDrawing] = useState<Drawing>({ tool: null, magnet: false, hidden: false });
  const onTool = useCallback((tool: Tool | null) => {
    setDrawing((d) => ({ ...d, tool, hidden: tool ? false : d.hidden }));
  }, []);

  useEffect(() => {
    let timer: number;
    let stopped = false;
    const load = () => api.indicators().then(
      (known) => !stopped && setIndicators(known),
      (e: Error) => {
        if (stopped) return;
        setError(e.message);
        timer = window.setTimeout(load, 1000);
      },
    );
    void load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  // An address typed by hand can have small letters.
  const typed = symbol && !instruments.some((i) => i.symbol === symbol)
    ? instruments.find((i) => i.symbol.toUpperCase() === symbol.toUpperCase())?.symbol : undefined;
  useEffect(() => {
    if (typed && shown && cell) changeCell(shown.key, cell.key, { symbol: typed });
  }, [typed, shown, cell, changeCell]);

  // Tabs that were on screen before keep their place and zoom. The oldest of them are let go.
  const recent = useRef<string[]>([]);
  if (shown && recent.current[0] !== shown.key) {
    recent.current = [shown.key, ...recent.current.filter((k) => k !== shown.key)].slice(0, KEPT);
  }

  if (!indicators) return error ? <p className="p-4">{error}</p> : <Shapes kind="cards" className="p-2" />;

  /** A new instrument is added to the watchlist first, and has to be known before its chart opens. */
  const known = (use: (symbol: string) => void) => async (symbol: string) => {
    if (!instruments.some((i) => i.symbol === symbol)) await onAdded();
    use(symbol);
  };
  const instrument = instruments.find((i) => i.symbol === cell?.symbol);
  return (
    <div className="flex h-full flex-col gap-1.5">
      {/* In focus mode the bars are only hidden, so that they keep what is open in them. */}
      <div className={cn("flex shrink-0 gap-1", focus && "hidden")}>
        <TabStrip tabs={tabs.tabs} shown={shown?.key} onShow={tabs.show} onClose={tabs.close} onMove={tabs.move} />
        <SymbolPicker label="Open a new tab" instruments={instruments} onPick={known(tabs.addTab)} className="h-8 rounded-md px-3 text-positive hover:bg-muted">
          +
        </SymbolPicker>
      </div>
      {shown && cell ? (
        <>
          <div className={cn("surface shrink-0", focus && "hidden")}>
          <Header symbol={cell.symbol} instrument={instrument} instruments={instruments} timezone={timezone}
            quote={live?.quotes.find((q) => q.symbol === cell.symbol)}
            onPick={known((symbol) => changeCell(shown.key, cell.key, { symbol }))}
          />
          <div className="flex shrink-0 items-center gap-1 px-1.5 pb-1.5">
            <div role="group" aria-label="Timeframe" className="flex min-w-0 gap-0.5 overflow-x-auto">
              {TIMEFRAMES.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  aria-pressed={t.id === cell.timeframe}
                  onClick={() => changeCell(shown.key, cell.key, { timeframe: t.id })}
                  className={cn(
                    "h-8 min-w-8 shrink-0 px-1.5 hover:bg-muted",
                    t.id === cell.timeframe && "bg-selected font-semibold text-primary hover:bg-selected",
                  )}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <span aria-hidden className="mx-1 h-5 w-px shrink-0 bg-border" />
            <Indicators symbol={cell.symbol} indicators={indicators} studies={cell.studies} onStudies={(studies) => changeCell(shown.key, cell.key, { studies })} />
            <button
              type="button"
              aria-pressed={news}
              title={news ? "Hide the news on the charts" : "Show the news on the charts"}
              onClick={() => {
                localStorage.setItem(NEWS, String(!news));
                setNews(!news);
              }}
              className="bar-button"
            >
              <Bolt className={cn("h-3.5 w-2.5", news ? "fill-news" : "fill-muted-foreground")} />
              <span className={cn(!news && "text-muted-foreground")}>News</span>
            </button>
            <button
              type="button"
              aria-pressed={events}
              title={`${events ? "Hide" : "Show"} important events of the calendar, on charts up to 1 day`}
              onClick={() => {
                localStorage.setItem(EVENTS, String(!events));
                setEvents(!events);
              }}
              className="bar-button"
            >
              <CalendarIcon className={events ? "text-primary" : "text-muted-foreground"} />
              <span className={cn(!events && "text-muted-foreground")}>Events</span>
            </button>
            <CallsMenu choice={calls} onChoice={setCalls} />
            <LayoutMenu
              key={shown.key}
              tab={shown}
              onGrid={(grid) => tabs.setGrid(shown.key, grid)}
              onSync={(sync) => tabs.setSync(shown.key, sync)}
              onOpen={tabs.openLayout}
              onSaved={(name) => tabs.rename(shown.key, name)}
              onDeleted={tabs.forget}
            />
            <button type="button" title={`Focus mode: only the charts (${FOCUS_KEYS})`} onClick={onFocus} className="bar-button">
              <FocusIcon />
              <span className="max-[1100px]:sr-only">Focus</span>
            </button>
          </div>
          </div>
          <div className="flex min-h-0 flex-1 gap-1.5">
            <div className={cn("flex min-h-0", focus && "hidden")}>
              <DrawingTools key={cell.symbol} symbol={cell.symbol} drawing={drawing} onDrawing={setDrawing} onTool={onTool} />
            </div>
            <div className="relative min-w-0 flex-1">
              {tabs.tabs
                .filter((t) => recent.current.includes(t.key))
                .map((t) => (
                  <Charts
                    key={t.key}
                    tab={t}
                    visible={t === shown}
                    quotes={t === shown ? live?.quotes : undefined}
                    newsVersion={t === shown ? live?.news : undefined}
                    eventsVersion={t === shown ? live?.calendar : undefined}
                    callsVersion={t === shown ? live?.predictions : undefined}
                    named={focus} // no bar above says which chart it is
                    {...{ instruments, indicators, timezone, drawing, news, events, calls, onTool, changeCell, activate }}
                  />
                ))}
            </div>
          </div>
        </>
      ) : (
        <p className="surface p-4">No chart is open. Click + to open one.</p>
      )}
    </div>
  );
}

type StripProps = {
  tabs: Tab[];
  shown?: string;
  onShow: (key: string) => void;
  onClose: (key: string) => void;
  onMove: (key: string, onto: string) => void;
};

function TabStrip({ tabs, shown, onShow, onClose, onMove }: StripProps) {
  const [dragged, setDragged] = useState<string | null>(null);
  return (
    <div role="group" aria-label="Tabs" className="flex min-w-0 gap-1 overflow-x-auto">
      {tabs.map((tab) => {
        const name = nameOf(tab);
        return (
          <div
            key={tab.key}
            draggable
            onDragStart={() => setDragged(tab.key)}
            onDragEnd={() => setDragged(null)}
            onDragOver={(e) => {
              if (!dragged) return;
              e.preventDefault();
              if (dragged !== tab.key) onMove(dragged, tab.key);
            }}
            onAuxClick={(e) => e.button === 1 && onClose(tab.key)}
            className={cn(
              "flex shrink-0 items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground",
              tab.key === shown && "bg-card font-semibold text-foreground shadow-panel hover:bg-card",
              tab.key === dragged && "opacity-50",
            )}
          >
            <button type="button" aria-current={tab.key === shown} title={name} onClick={() => onShow(tab.key)} className="h-8 max-w-56 truncate pl-3">
              {name}
            </button>
            <button type="button" aria-label={`Close ${name}`} title="Close" onClick={() => onClose(tab.key)} className="h-8 px-2 opacity-70 hover:opacity-100">
              ×
            </button>
          </div>
        );
      })}
    </div>
  );
}

type HeaderProps = {
  symbol: string;
  instrument?: Instrument;
  instruments: Instrument[];
  quote?: Quote;
  timezone: string;
  onPick: (symbol: string) => void;
};

/** The active chart: its instrument, which can be changed here, and the price. */
function Header({ symbol, instrument, instruments, quote, timezone, onPick }: HeaderProps) {
  const today = quote && instrument && changeToday(quote, instrument);
  return (
    <header className="flex shrink-0 flex-wrap items-baseline gap-x-5 gap-y-1 px-3 pt-2 pb-1.5">
      <SymbolPicker
        label="Show another instrument"
        instruments={instruments}
        onPick={onPick}
        className="text-xl font-semibold text-primary underline decoration-dotted underline-offset-4"
      >
        {symbol}
      </SymbolPicker>
      {quote && instrument && (
        <>
          <span className="text-xl font-semibold">
            <TickPrice key={symbol} value={quote.bid} text={formatPrice(quote.bid, instrument)} />
          </span>
          {today && (
            <span className={changeTone(today.points)}>
              {formatPoints(today.points, instrument)} ({formatPercent(today.percent)}) today
            </span>
          )}
          <span className="text-muted-foreground">
            {stateText(quote, timezone)} · {SOURCE_TEXT[quote.source]} · {formatTime(quote.time, timezone, true)}
          </span>
        </>
      )}
    </header>
  );
}

/** The daily profile has settings like a drawing, so it is kept with them. */
function Indicators({ symbol, ...menu }: { symbol: string } & ComponentProps<typeof AddIndicator>) {
  const { shapes, change } = useDrawings(symbol);
  const add = () => change([...shapes, { key: crypto.randomUUID(), tool: "daily", points: [], ...lookOf("daily") }]);
  return <AddIndicator {...menu} onDaily={shapes.some((s) => s.tool === "daily") ? undefined : add} />;
}

type ToolsProps = {
  symbol: string;
  drawing: Drawing;
  onDrawing: (drawing: Drawing) => void;
  onTool: (tool: Tool | null) => void;
};

function DrawingTools({ symbol, drawing, onDrawing, onTool }: ToolsProps) {
  const { shapes, change, undo } = useDrawings(symbol);
  return (
    <Toolbar
      tool={drawing.tool}
      onTool={onTool}
      magnet={drawing.magnet}
      onMagnet={() => onDrawing({ ...drawing, magnet: !drawing.magnet })}
      hidden={drawing.hidden}
      onHidden={() => onDrawing({ ...drawing, hidden: !drawing.hidden })}
      count={shapes.length}
      onUndo={undo}
      onRemoveAll={() => change([])}
    />
  );
}

type ChartsProps = {
  tab: Tab;
  visible: boolean;
  quotes?: Quote[];
  instruments: Instrument[];
  indicators: Indicator[];
  timezone: string;
  drawing: Drawing;
  /** Each chart says which one it is, also when it is alone. */
  named: boolean;
  news: boolean;
  newsVersion?: number;
  events: boolean;
  eventsVersion?: number;
  calls: CallChoice;
  callsVersion?: number;
  onTool: (tool: Tool | null) => void;
  changeCell: (tab: string, cell: string, next: Partial<Omit<Cell, "key">>) => void;
  activate: (tab: string, cell: string) => void;
};

/** The charts of one tab. */
const Charts = memo(function Charts({ tab, visible, quotes, instruments, changeCell, activate, ...rest }: ChartsProps) {
  const [link] = useState(() => new Link());
  const cells = shownCells(tab);
  const active = activeCell(tab).key;
  const { areas, columns } = gridOf(tab.grid);
  useEffect(() => {
    link.lead ||= active;
    link.set(tab.sync);
  }, [link, tab.sync, active]);
  const onStudies = useCallback((cell: string, studies: Study[]) => changeCell(tab.key, cell, { studies }), [changeCell, tab.key]);
  return (
    <div
      className={cn("absolute inset-0 grid auto-rows-fr gap-1.5", !visible && "invisible")}
      style={{ gridTemplateAreas: areas.map((row) => `"${[...row].join(" ")}"`).join(" "), gridTemplateColumns: columns }}
    >
      {cells.map((cell, i) => {
        const instrument = instruments.find((known) => known.symbol === cell.symbol);
        return (
          <section
            key={cell.key}
            aria-label={`${cell.symbol} chart`}
            style={{ gridArea: "abcd"[i] }}
            onPointerEnter={() => (link.lead = cell.key)}
            onPointerDownCapture={() => {
              link.lead = cell.key;
              activate(tab.key, cell.key);
            }}
            className="relative min-h-0 min-w-0 overflow-hidden rounded-lg bg-card"
          >
            {instrument ? (
              <PriceChart
                cell={cell}
                instrument={instrument}
                quote={quotes?.find((q) => q.symbol === cell.symbol)}
                link={link}
                active={cell.key === active}
                visible={visible}
                several={cells.length > 1}
                onStudies={onStudies}
                {...rest}
              />
            ) : (
              <p className="p-4">{cell.symbol} is not in the watchlist any more. Click its name above to choose another one.</p>
            )}
            {cells.length > 1 && cell.key === active && (
              <div aria-hidden className="pointer-events-none absolute inset-0 z-20 rounded-lg border border-primary/70" />
            )}
          </section>
        );
      })}
    </div>
  );
});
