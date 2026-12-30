import {
  CandlestickSeries,
  ColorType,
  createChart,
  CrosshairMode,
  HistogramSeries,
  type IChartApi,
  type IPaneApi,
  type Logical,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { memo, useEffect, useRef, useState } from "react";
import { Countdown, DayStarts, SourceChange } from "@/chart/drawings";
import { Feed, type FeedState } from "@/chart/feed";
import type { Link } from "@/chart/link";
import { Pen } from "@/chart/pen";
import { isShown, settingOf } from "@/chart/settings";
import { Studies, type Study } from "@/chart/studies";
import type { Cell } from "@/chart/tabs";
import { type Anchor, DAILY, type Shape, type Tool, TOOLS, type XY } from "@/chart/tools";
import { lookOf, useDrawings, useTemplates } from "@/chart/useDrawings";
import { zoomPrices } from "@/chart/wheel";
import { type CallChoice, CallsLegend, ChartCalls, useCalls } from "@/components/ChartCalls";
import { ChartEvents } from "@/components/ChartEvents";
import { ChartNews } from "@/components/ChartNews";
import { IconButton, ViewButtons } from "@/components/ChartTools";
import { DrawingBar } from "@/components/DrawingBar";
import { DrawingWindow } from "@/components/DrawingWindow";
import { Shapes } from "@/components/Shapes";
import { StudyLegend } from "@/components/StudyList";
import type { Bar, Indicator, Instrument, Quote, Timeframe } from "@/lib/api";
import { secondsOf, TIMEFRAMES } from "@/lib/bars";
import { CHART_FONT } from "@/lib/look";
import { changeTone, formatPercent, formatPoints, formatPrice } from "@/lib/quotes";
import { cn } from "@/lib/utils";

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });

function timeLabel(shown: number, timeframe: Timeframe) {
  const long = secondsOf(timeframe) >= 86400;
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC", // the time is already moved to the right zone
    weekday: long && timeframe !== "1d" ? undefined : "short",
    day: secondsOf(timeframe) >= secondsOf("1mo") ? undefined : "2-digit",
    month: "short",
    year: "numeric",
    ...(!long && { hour: "2-digit", minute: "2-digit" }),
  }).format(shown * 1000);
}

/** What the drawing toolbar says. It is the same for all charts. */
export type Drawing = { tool: Tool | null; magnet: boolean; hidden: boolean };

type Props = {
  cell: Cell;
  instrument: Instrument;
  quote?: Quote;
  timezone: string;
  indicators: Indicator[];
  link: Link;
  /** The keyboard works on this chart. */
  active: boolean;
  /** False while another tab is on screen. Nothing is loaded or drawn then. */
  visible: boolean;
  /** There are more charts beside it, so it says which one it is. */
  several: boolean;
  /** Says which one it is also when it is alone. */
  named?: boolean;
  drawing: Drawing;
  /** The news is shown on the chart. */
  news: boolean;
  /** Goes up when there is news to show. */
  newsVersion?: number;
  /** The important events of the calendar are shown on the chart. */
  events: boolean;
  eventsVersion?: number;
  /** What the models predicted, as triangles. */
  calls: CallChoice;
  callsVersion?: number;
  onTool: (tool: Tool | null) => void;
  onStudies: (cell: string, studies: Study[]) => void;
};

type Parts = { chart: IChartApi; feed: Feed; studies: Studies; countdown: Countdown; pen: Pen; volume: () => IPaneApi<Time> };

/** Text that is being written on the chart. */
type Writing = { at: Anchor; place: XY };

export const PriceChart = memo(function PriceChart(props: Props) {
  const { cell, instrument, quote, timezone, indicators, link, active, visible, several, drawing, news, newsVersion, events, eventsVersion, calls, callsVersion, onTool } = props;
  const { key, timeframe, studies } = cell;
  const { tool, magnet, hidden } = drawing;
  const onStudies = (next: Study[]) => props.onStudies(key, next);
  const box = useRef<HTMLDivElement>(null);
  const parts = useRef<Parts>(null);
  const [state, setState] = useState<FeedState | null>(null);
  const [pointed, setPointed] = useState<number | undefined>();
  const [, setDrawn] = useState(0);
  const { symbol, price_decimals: decimals } = instrument;
  const drawings = useDrawings(symbol);
  // In a weekly candle there would be five of them.
  const found = useCalls(symbol, calls, calls.shown && visible && secondsOf(timeframe) <= 86400, callsVersion);
  const [selected, setSelected] = useState<string | null>(null);
  useTemplates(); // new drawings need them
  const [editing, setEditing] = useState<Shape | null>(null); // with the changes that are not confirmed yet
  const [writing, setWriting] = useState<Writing | null>(null);
  const written = useRef<Writing>(null);
  const [away, setAway] = useState(false); // the newest candle is not on screen
  const [fixed, setFixed] = useState(false); // the prices no longer fit themselves to the candles
  const [low, setLow] = useState(false); // the mouse is near the bottom
  // The chart lives longer than one render, and always needs the newest of these.
  const change = useRef(drawings.change);
  change.current = (next: Shape[]) => {
    const old = drawings.shapes.find((s) => s.key === editing?.key);
    if (!editing || !old) return drawings.change(next);
    // The one with open settings is only saved with Ok, also when it was moved.
    const moved = next.find((s) => s.key === editing.key);
    if (moved && moved !== editing) setEditing(moved);
    else drawings.change(next.map((s) => (s.key === editing.key ? old : s)));
  };

  useEffect(() => {
    const theme = getComputedStyle(document.documentElement);
    const colour = (name: string) => theme.getPropertyValue(name).trim();
    const colours = { up: colour("--candle-up"), down: colour("--candle-down") };
    const fontFamily = CHART_FONT;
    const fontSize = Math.round(parseFloat(theme.fontSize) * 0.85);
    const chart = createChart(box.current!, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colour("--card") },
        textColor: colour("--muted-foreground"),
        fontFamily,
        fontSize,
        panes: { separatorColor: colour("--border") },
      },
      grid: { vertLines: { color: colour("--grid") }, horzLines: { color: colour("--grid") } },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: colour("--strong"), labelBackgroundColor: colour("--muted") },
        horzLine: { color: colour("--strong"), labelBackgroundColor: colour("--muted") },
      },
      rightPriceScale: { borderColor: colour("--border") },
      timeScale: { borderColor: colour("--border"), timeVisible: secondsOf(timeframe) < 86400, secondsVisible: false },
      localization: { locale: "en-GB", timeFormatter: (time: number) => timeLabel(time, timeframe) },
    });
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: colours.up,
      downColor: colours.down,
      wickUpColor: colours.up,
      wickDownColor: colours.down,
      borderVisible: false,
      priceFormat: { type: "price", precision: decimals, minMove: 10 ** -decimals },
    });
    const volume = chart.addSeries(
      HistogramSeries,
      { priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false },
      1,
    );
    chart.panes().forEach((pane, i) => pane.setStretchFactor(i ? 1 : 4));
    chart.subscribeCrosshairMove(({ point, logical, paneIndex }) => {
      const on = point && logical !== undefined;
      setPointed(on ? logical : undefined);
      const price = on && paneIndex === 0 ? candles.coordinateToPrice(point.y) : null;
      link.point(key, on ? { moment: feed.momentAt(logical), price, symbol } : null);
    });
    const feed = new Feed(chart, candles, volume, colours, symbol, timeframe, timezone, {
      onChange: setState,
      onBars: (change) => {
        drawn.onBars(change);
        if (change === "all" && link.lead !== key) link.align();
      },
    });
    const drawn = new Studies(chart, feed, indicators, decimals, () => setDrawn((n) => n + 1));
    for (const series of [candles, volume]) series.attachPrimitive(new DayStarts(feed));
    const countdown = new Countdown(feed, colours);
    candles.attachPrimitive(countdown);
    const font = `${fontSize}px ${fontFamily}`;
    const height = fontSize + 6;
    candles.attachPrimitive(new SourceChange(feed, "IC Markets", { colour: colour("--muted-foreground"), background: colour("--card"), font, height }));
    const pen = new Pen(
      feed,
      box.current!,
      {
        up: colour("--positive"), // the measure writes in them
        down: colour("--destructive"),
        fontFamily,
        fontSize,
        textHeight: height,
        background: colour("--card"),
        muted: colour("--muted-foreground"),
        decimals,
        price: (value) => value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }),
      },
      {
        onShapes: (shapes) => change.current(shapes),
        onSelect: setSelected,
        onDone: () => onTool(null),
        onWrite: (at, place) => setWriting({ at, place }),
        onOpen: setEditing,
        onNew: (tool) => lookOf(tool, timeframe),
      },
    );
    candles.attachPrimitive(pen);
    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      setAway(Boolean(range) && range!.to < feed.bars.length - 1);
      link.view(key, feed.view());
    });
    const showLevel = (shown: boolean) => {
      if (chart.options().crosshair.horzLine.visible === shown) return;
      chart.applyOptions({ crosshair: { horzLine: { visible: shown, labelVisible: shown } } });
    };
    const lookAtPrices = () => setFixed(!chart.priceScale("right").options().autoScale);
    const stopZoom = zoomPrices(chart, box.current!, candles, () => volume.getPane(), lookAtPrices);
    // The chart changes this itself when the prices are dragged or double-clicked, and does not report it.
    const dragged = () => window.setTimeout(() => parts.current?.chart === chart && lookAtPrices());
    for (const event of ["mouseup", "dblclick"]) window.addEventListener(event, dragged);
    const leave = link.join(key, {
      view: () => feed.view(),
      follow: (view) => feed.follow(view),
      point: (point) => {
        const place = point ? feed.placeOf(point.moment) : -1;
        const range = chart.timeScale().getVisibleLogicalRange();
        // Outside the screen, the chart would put it on the candle at the edge.
        const there = range && place >= range.from && place <= range.to ? feed.at(place) : null;
        // The price of another instrument means nothing here, so then only the time is shown.
        const level = there && point?.symbol === symbol ? point.price : null;
        showLevel(!there || level !== null);
        if (there) chart.setCrosshairPosition(level ?? there.bar[4], there.at as UTCTimestamp, candles);
        else {
          chart.clearCrosshairPosition();
          setPointed(undefined); // the chart does not report this
        }
      },
    });
    parts.current = { chart, feed, studies: drawn, countdown, pen, volume: () => volume.getPane() };
    return () => {
      parts.current = null;
      leave();
      stopZoom();
      for (const event of ["mouseup", "dblclick"]) window.removeEventListener(event, dragged);
      setFixed(false);
      feed.stop();
      drawn.stop();
      // Removing the chart does not tell these, and they would keep their timer and mouse events.
      candles.detachPrimitive(countdown);
      candles.detachPrimitive(pen);
      chart.remove();
      setState(null);
      setPointed(undefined);
      setWriting(null);
    };
  }, [symbol, decimals, timeframe, timezone, indicators, link, key, onTool]);

  useEffect(() => parts.current?.feed.sleep(!visible), [visible, symbol, decimals, timeframe, timezone, indicators]);

  useEffect(() => {
    if (!active || tool) setSelected(null);
  }, [active, tool]);

  useEffect(() => parts.current?.studies.show(studies), [studies, symbol, decimals, timeframe, timezone, indicators]);

  useEffect(() => setEditing(null), [symbol]);

  const { shapes, undo } = drawings;
  useEffect(
    () => {
      const shown = editing ? shapes.map((s) => (s.key === editing.key ? editing : s)) : shapes;
      parts.current?.pen.set({ shapes: shown, selected, tool, magnet, hidden });
    },
    [shapes, editing, selected, tool, magnet, hidden, symbol, decimals, timeframe, timezone, indicators],
  );

  // The names of the indicators stand in their panes, which can be made higher and lower.
  const panes = state?.count ? studies.map((s) => s.key).join() : "";
  const [, setSized] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(() => setSized((n) => n + 1));
    // The chart makes its panes in the next picture it draws.
    const wait = window.setTimeout(() => {
      for (const pane of parts.current?.chart.panes() ?? []) {
        const element = pane.getHTMLElement();
        if (element) observer.observe(element);
      }
    }, 100);
    return () => {
      clearTimeout(wait);
      observer.disconnect();
    };
  }, [panes, symbol, timeframe, timezone, indicators]);

  function fitPrices() {
    for (const pane of parts.current?.chart.panes() ?? []) pane.priceScale("right").setAutoScale(true);
    setFixed(false);
  }

  function reset() {
    const now = parts.current;
    if (!now) return;
    link.lead = key; // with the keyboard, the mouse can be over another chart
    now.feed.showNewest(now.studies.room());
    fitPrices();
  }

  function changeView(move: (from: number, to: number) => { from: number; to: number }) {
    const scale = parts.current?.chart.timeScale();
    const range = scale?.getVisibleLogicalRange();
    if (scale && range) scale.setVisibleLogicalRange(move(range.from, range.to));
  }

  // Zooming keeps the newest candle in its place while it is on screen, and else the middle.
  const zoom = (factor: number) =>
    changeView((from, to) => {
      const fixed = away ? (from + to) / 2 : to;
      return { from: fixed - (fixed - from) * factor, to: fixed + (to - fixed) * factor };
    });
  const scroll = (part: number) => changeView((from, to) => ({ from: from + (to - from) * part, to: to + (to - from) * part }));

  function remove(key: string) {
    drawings.change(shapes.filter((s) => s.key !== key));
    setSelected(null);
    setEditing(null);
  }

  const replace = (next: Shape) => drawings.change(shapes.map((s) => (s.key === next.key ? next : s)));

  /** The half of the window without the drawing. */
  function sideOf({ points }: Shape) {
    if (!points.length) return "left";
    const { feed, chart } = parts.current!;
    const place = feed.indexOf(points[0]!.time) + feed.indexOf(points.at(-1)!.time);
    const x = chart.timeScale().logicalToCoordinate((place / 2) as Logical) ?? 0;
    return (box.current?.getBoundingClientRect().left ?? 0) + x > window.innerWidth / 2 ? "left" : "right";
  }

  /** A little beside the first one, so that both can be seen. */
  function copy(shape: Shape) {
    const feed = parts.current?.feed;
    const [top, bottom] = [0, 40].map((y) => parts.current?.chart.panes()[0]?.getSeries()[0]?.coordinateToPrice(y) ?? 0);
    const points = shape.points.map(({ time, price }) => ({
      time: feed ? feed.timeAt(feed.indexOf(time) + 3) : time,
      price: Number((price - (top! - bottom!) / 2).toFixed(decimals)),
    }));
    const made = { ...structuredClone(shape), key: crypto.randomUUID(), points, locked: false };
    drawings.change([...shapes, made]);
    setSelected(made.key);
  }

  function order(shape: Shape, front: boolean) {
    const others = shapes.filter((s) => s.key !== shape.key);
    drawings.change(front ? [...others, shape] : [shape, ...others]);
  }

  function write(text: string) {
    // Enter closes the field, and a field that closes also loses the focus.
    if (!writing || written.current === writing) return;
    written.current = writing;
    const { at } = writing;
    setWriting(null);
    onTool(null);
    if (!text.trim()) return;
    const made: Shape = { key: crypto.randomUUID(), tool: "text", points: [at], ...lookOf("text", timeframe), text };
    drawings.change([...shapes, made]);
    setSelected(made.key);
  }

  useEffect(() => {
    if (!active || !visible || editing) return;
    const press = (event: KeyboardEvent) => {
      if ((event.target as Element).closest?.("input, select, textarea")) return;
      const letter = event.code.replace("Key", "");
      const chosen = event.altKey && !event.ctrlKey && TOOLS.find((t) => t.key === letter);
      if (event.altKey && !event.ctrlKey && letter === "R") reset();
      else if (chosen) onTool(chosen.id);
      else if (event.ctrlKey && !event.altKey && letter === "Z") undo?.();
      else if (event.key === "Escape") {
        if (!parts.current?.pen.cancel()) onTool(null);
        setSelected(null);
      } else if ((event.key === "Delete" || event.key === "Backspace") && selected) remove(selected);
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });

  const moving = quote && (quote.state === "live" || quote.state === "delayed");
  const price = moving ? quote.bid : null;
  const time = moving ? quote.time : null;
  useEffect(() => {
    if (!parts.current) return;
    parts.current.countdown.running = price !== null;
    if (price !== null && time) parts.current.feed.tick(price, Math.floor(Date.parse(time) / 1000));
  }, [price, time, symbol, timeframe, timezone]);

  const shown = state && (parts.current?.feed.at(pointed) ?? parts.current?.feed.at());
  const daily = shapes.find((s) => s.tool === "daily");
  const selectedShape = shapes.find((s) => s.key === selected);
  const topOf = (pane?: IPaneApi<Time>) => {
    const element = pane?.getHTMLElement();
    return element && box.current ? element.getBoundingClientRect().top - box.current.getBoundingClientRect().top + 4 : 0;
  };

  function unusable(i: Indicator) {
    if (i.intraday && secondsOf(timeframe) >= 86400) return "only below 1 day";
    return i.volume && state && !state.hasVolume ? "needs volume" : "";
  }

  /** The indicators on the prices, below each other, or those in panes of their own. */
  function legends(own: boolean) {
    return studies.map((study) => {
      const indicator = indicators.find((i) => i.id === study.id);
      if (!indicator || indicator.overlay === own) return null;
      const top = own ? topOf(parts.current?.studies.pane(study.key)) : 0;
      if (own && !top) return null; // its pane is not there yet
      const legend = (
        <StudyLegend
          key={study.key}
          study={study}
          indicator={indicator}
          decimals={indicator.decimals ?? decimals + (own ? 1 : 0)}
          problem={unusable(indicator)}
          up={top > (box.current?.clientHeight ?? 0) / 2}
          onChange={(next) => onStudies(studies.map((s) => (s.key === study.key ? next : s)))}
          onRemove={() => onStudies(studies.filter((s) => s.key !== study.key))}
          {...(parts.current?.studies.at(study.key, shown?.bar[0]) ?? { values: [], error: "" })}
        />
      );
      if (!own) return legend;
      return (
        <div key={study.key} className="pointer-events-none absolute left-2 z-10" style={{ top }}>
          {legend}
        </div>
      );
    });
  }

  return (
    <div className="flex h-full flex-col bg-card">
      <div className={cn("flex min-h-8 shrink-0 items-center px-3", several ? "gap-x-3 overflow-hidden whitespace-nowrap" : "flex-wrap gap-x-5")}>
        {(several || props.named) && (
          <span className="font-semibold text-primary" title={instrument.name}>
            {symbol} {TIMEFRAMES.find((t) => t.id === timeframe)?.label}
          </span>
        )}
        {shown && <Values short={several} instrument={instrument} timeframe={timeframe} hasVolume={state.hasVolume} {...shown} />}
        {state?.error && <span role="alert" className="text-destructive">{state.error}</span>}
        {!state && <Shapes count={3} className="w-56 self-start" />}
        {state && !state.count && !state.error && (
          <span className="text-muted-foreground">No candles are stored yet. They appear here as they load.</span>
        )}
      </div>
      <div
        className="relative min-h-0 flex-1 overflow-hidden"
        onMouseMove={(e) => setLow(e.clientY > e.currentTarget.getBoundingClientRect().bottom - 140)}
        onMouseLeave={() => setLow(false)}
      >
        <div ref={box} className="absolute inset-0" />
        <div className="pointer-events-none absolute top-1 left-2 z-10">
          {daily && !hidden && (
            <div className="flex w-fit items-center gap-x-2 rounded-sm bg-card/80 pr-1">
              <button
                type="button"
                title="Change the settings"
                onClick={() => {
                  setSelected(daily.key);
                  setEditing(daily);
                }}
                className="pointer-events-auto underline decoration-dotted underline-offset-4 hover:text-primary"
              >
                {DAILY.label} {settingOf(daily, "days").value}
              </button>
              {!isShown(daily, timeframe) && <span className="text-muted-foreground">not on this timeframe</span>}
              <button
                type="button"
                aria-label={`Remove ${DAILY.label}`}
                title="Remove"
                onClick={() => remove(daily.key)}
                className="pointer-events-auto px-1 text-muted-foreground hover:text-destructive"
              >
                ×
              </button>
            </div>
          )}
          {legends(false)}
          {found && Boolean(found.calls.length) && <CallsLegend found={found} choice={calls} />}
        </div>
        {state?.hasVolume && parts.current && shown && (
          <div className="pointer-events-none absolute left-2 z-10 rounded-sm bg-card/80" style={{ top: topOf(parts.current.volume()) }}>
            Volume <span className="text-muted-foreground">{shown.bar[5] == null ? "–" : compact.format(shown.bar[5])}</span>
          </div>
        )}
        {legends(true)}
        {selectedShape && !hidden && !editing && isShown(selectedShape, timeframe) && (
          <DrawingBar
            box={box}
            shape={selectedShape}
            onChange={replace}
            onRemove={() => remove(selectedShape.key)}
            onSettings={() => setEditing(selectedShape)}
            onCopy={() => copy(selectedShape)}
            onOrder={(front) => order(selectedShape, front)}
          />
        )}
        {editing && visible && parts.current && (
          <DrawingWindow
            key={editing.key}
            shape={editing}
            feed={parts.current.feed}
            decimals={decimals}
            daily={secondsOf(timeframe) >= 86400}
            side={sideOf(editing)}
            onChange={setEditing}
            onOk={() => {
              // A text without letters could not be found again.
              if (editing.tool === "text" && !editing.text?.trim()) return remove(editing.key);
              replace(editing);
              setEditing(null);
            }}
            onCancel={() => setEditing(null)}
          />
        )}
        {writing && (
          <input
            autoFocus
            aria-label="Text on the chart"
            placeholder="Text, then Enter"
            onKeyDown={(e) => {
              if (e.key === "Enter") write(e.currentTarget.value);
              if (e.key === "Escape") write("");
            }}
            onBlur={(e) => write(e.currentTarget.value)}
            className="absolute z-10 h-8 w-64 -translate-y-1/2 rounded-md border border-primary bg-background px-2 outline-none"
            style={{ left: writing.place.x, top: writing.place.y }}
          />
        )}
        {news && visible && Boolean(state?.count) && parts.current && (
          <ChartNews chart={parts.current.chart} feed={parts.current.feed} box={box} symbol={symbol} version={newsVersion} timezone={timezone} />
        )}
        {/* In a weekly candle there is always something, so there the marks would say nothing. */}
        {events && visible && Boolean(state?.count) && parts.current && secondsOf(timeframe) <= 86400 && (
          <ChartEvents chart={parts.current.chart} feed={parts.current.feed} box={box} symbol={symbol} version={eventsVersion} timezone={timezone} />
        )}
        {found && Boolean(state?.count) && parts.current && (
          <ChartCalls chart={parts.current.chart} feed={parts.current.feed} box={box} found={found} choice={calls} busy={Boolean(drawing.tool)} />
        )}
        <ViewButtons shown={low} onZoom={zoom} onScroll={scroll} onReset={reset} />
        {fixed && (
          <button
            type="button"
            title="Fit the prices to the candles again (or double-click the prices)"
            onClick={fitPrices}
            className="absolute right-1 bottom-0.5 z-10 bg-popover px-2 text-primary shadow-float hover:bg-muted"
          >
            Auto
          </button>
        )}
        {away && (
          <IconButton
            icon="newest"
            label="Go to the newest candle"
            keys="Alt+R"
            onClick={reset}
            className="absolute right-24 bottom-10 z-10 bg-popover shadow-float"
          />
        )}
      </div>
    </div>
  );
});

type ValuesProps = { instrument: Instrument; timeframe: Timeframe; hasVolume: boolean; short: boolean; bar: Bar; before?: Bar; at: number };

/** The numbers of the candle below the mouse, or else of the newest one. */
function Values({ instrument: i, timeframe, hasVolume, short, bar, before, at }: ValuesProps) {
  const [, open, high, low, close] = bar;
  const change = before && { points: close - before[4], percent: (close / before[4] - 1) * 100 };
  const values = [
    ["Open", formatPrice(open, i)],
    ["High", formatPrice(high, i)],
    ["Low", formatPrice(low, i)],
    ["Close", formatPrice(close, i)],
    ...(hasVolume || short ? [] : [["Volume", "not available"]]),
  ];
  return (
    <>
      <span>{timeLabel(at, timeframe)}</span>
      {values.map(([name, value]) => (
        <span key={name} title={name}>
          <span className="text-muted-foreground">{short ? name![0] : name} </span>
          {value}
        </span>
      ))}
      {change && (
        <span className={cn(changeTone(change.points))}>
          {formatPoints(change.points, i)} ({formatPercent(change.percent)})
        </span>
      )}
    </>
  );
}
