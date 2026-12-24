import {
  CandlestickSeries,
  ColorType,
  createChart,
  CrosshairMode,
  HistogramSeries,
  type IChartApi,
  type IPaneApi,
  type Time,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { Countdown, SourceChange } from "@/chart/drawings";
import { Feed, type FeedState } from "@/chart/feed";
import { Pen } from "@/chart/pen";
import { Studies, type Study } from "@/chart/studies";
import { type Anchor, type Shape, type Tool, TOOLS, type XY } from "@/chart/tools";
import { useDrawings } from "@/chart/useDrawings";
import { IconButton, ShapeBar, Toolbar, ViewButtons } from "@/components/ChartTools";
import { StudyLegend } from "@/components/StudyList";
import type { Bar, Indicator, Instrument, Quote, Timeframe } from "@/lib/api";
import { secondsOf } from "@/lib/bars";
import { changeTone, formatPercent, formatPoints, formatPrice } from "@/lib/quotes";
import { cn } from "@/lib/utils";

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });

function timeLabel(shown: number, timeframe: Timeframe) {
  const long = secondsOf(timeframe) >= 86400;
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC", // the time is already moved to the right zone
    weekday: long && timeframe !== "1d" ? undefined : "short",
    day: timeframe === "1mo" ? undefined : "2-digit",
    month: "short",
    year: "numeric",
    ...(!long && { hour: "2-digit", minute: "2-digit" }),
  }).format(shown * 1000);
}

type Props = {
  instrument: Instrument;
  quote?: Quote;
  timeframe: Timeframe;
  timezone: string;
  indicators: Indicator[];
  studies: Study[];
  onStudies: (studies: Study[]) => void;
};

type Parts = { chart: IChartApi; feed: Feed; studies: Studies; countdown: Countdown; pen: Pen; volume: () => IPaneApi<Time> };

/** Text that is being written on the chart. */
type Writing = { at: Anchor; place: XY; shape?: Shape };

const NEW_COLOUR = "#4da3ff";

export function PriceChart({ instrument, quote, timeframe, timezone, indicators, studies, onStudies }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const parts = useRef<Parts>(null);
  const [state, setState] = useState<FeedState | null>(null);
  const [pointed, setPointed] = useState<number | undefined>();
  const [, setDrawn] = useState(0);
  const { symbol, price_decimals: decimals } = instrument;
  const drawings = useDrawings(symbol);
  const [tool, setTool] = useState<Tool | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [magnet, setMagnet] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [writing, setWriting] = useState<Writing | null>(null);
  const written = useRef<Writing>(null);
  const [away, setAway] = useState(false); // the newest candle is not on screen
  const [low, setLow] = useState(false); // the mouse is near the bottom
  // The chart lives longer than one render, and always needs the newest of these.
  const change = useRef(drawings.change);
  change.current = drawings.change;

  useEffect(() => {
    const theme = getComputedStyle(document.documentElement);
    const colour = (name: string) => theme.getPropertyValue(name).trim();
    const colours = { up: colour("--positive"), down: colour("--destructive") };
    const fontFamily = '"JetBrains Mono", Consolas, monospace';
    const fontSize = Math.round(parseFloat(theme.fontSize) * 0.85);
    const chart = createChart(box.current!, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colour("--background") },
        textColor: colour("--muted-foreground"),
        fontFamily,
        fontSize,
        panes: { separatorColor: colour("--border") },
      },
      grid: { vertLines: { color: colour("--muted") }, horzLines: { color: colour("--muted") } },
      crosshair: { mode: CrosshairMode.Normal },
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
    chart.subscribeCrosshairMove((move) => setPointed(move.point && move.logical !== undefined ? move.logical : undefined));
    const feed = new Feed(chart, candles, volume, colours, symbol, timeframe, timezone, {
      onChange: setState,
      onBars: (change) => drawn.onBars(change),
    });
    const drawn = new Studies(chart, feed, indicators, decimals, () => setDrawn((n) => n + 1));
    const countdown = new Countdown(feed, colours);
    candles.attachPrimitive(countdown);
    const font = `${fontSize}px ${fontFamily}`;
    const height = fontSize + 6;
    candles.attachPrimitive(new SourceChange(feed, "IC Markets", { colour: colour("--muted-foreground"), background: colour("--background"), font, height }));
    const pen = new Pen(
      feed,
      box.current!,
      {
        ...colours,
        font,
        textHeight: height,
        background: colour("--background"),
        colour: NEW_COLOUR,
        decimals,
        price: (value) => value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }),
      },
      {
        onShapes: (shapes) => change.current(shapes),
        onSelect: setSelected,
        onDone: () => setTool(null),
        onWrite: (at, place, shape) => setWriting({ at, place, shape }),
      },
    );
    candles.attachPrimitive(pen);
    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => setAway(Boolean(range) && range!.to < feed.bars.length - 1));
    parts.current = { chart, feed, studies: drawn, countdown, pen, volume: () => volume.getPane() };
    return () => {
      parts.current = null;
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
  }, [symbol, decimals, timeframe, timezone, indicators]);

  useEffect(() => parts.current?.studies.show(studies), [studies, symbol, decimals, timeframe, timezone, indicators]);

  const { shapes, undo } = drawings;
  useEffect(
    () => parts.current?.pen.set({ shapes, selected, tool, magnet, hidden }),
    [shapes, selected, tool, magnet, hidden, symbol, decimals, timeframe, timezone, indicators],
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

  function reset() {
    const now = parts.current;
    if (!now) return;
    now.feed.showNewest(now.studies.room());
    for (const pane of now.chart.panes()) pane.priceScale("right").setAutoScale(true);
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
  }

  function write(text: string) {
    // Enter closes the field, and a field that closes also loses the focus.
    if (!writing || written.current === writing) return;
    written.current = writing;
    const { at, shape } = writing;
    setWriting(null);
    setTool(null);
    if (!text.trim()) return shape ? remove(shape.key) : undefined;
    if (shape) return drawings.change(shapes.map((s) => (s.key === shape.key ? { ...s, text } : s)));
    drawings.change([...shapes, { key: crypto.randomUUID(), tool: "text", points: [at], colour: NEW_COLOUR, width: 1, text }]);
  }

  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLInputElement) return;
      const letter = event.code.replace("Key", "");
      const chosen = event.altKey && !event.ctrlKey && TOOLS.find((t) => t.key === letter);
      if (event.altKey && !event.ctrlKey && letter === "R") reset();
      else if (chosen) setTool(chosen.id);
      else if (event.ctrlKey && !event.altKey && letter === "Z") undo?.();
      else if (event.key === "Escape") {
        if (!parts.current?.pen.cancel()) setTool(null);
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
    <div className="flex h-full flex-col">
      <div className="flex min-h-8 shrink-0 flex-wrap items-center gap-x-5 border-b px-3">
        {shown && <Values instrument={instrument} timeframe={timeframe} hasVolume={state.hasVolume} {...shown} />}
        {state?.error && <span role="alert" className="text-destructive">{state.error}</span>}
        {!state && <span className="text-muted-foreground">Loading.</span>}
        {state && !state.count && !state.error && (
          <span className="text-muted-foreground">No candles are stored yet. They appear here as they load.</span>
        )}
      </div>
      <div className="flex min-h-0 flex-1">
        <Toolbar
          tool={tool}
          onTool={(next) => {
            setTool(next);
            setSelected(null);
            if (next) setHidden(false);
          }}
          magnet={magnet}
          onMagnet={() => setMagnet(!magnet)}
          hidden={hidden}
          onHidden={() => setHidden(!hidden)}
          count={shapes.length}
          onUndo={undo}
          onRemoveAll={() => {
            drawings.change([]);
            setSelected(null);
          }}
        />
        <div
          className="relative min-w-0 flex-1 overflow-hidden"
          onMouseMove={(e) => setLow(e.clientY > e.currentTarget.getBoundingClientRect().bottom - 140)}
          onMouseLeave={() => setLow(false)}
        >
          <div ref={box} className="absolute inset-0" />
          <div className="pointer-events-none absolute top-1 left-2 z-10">{legends(false)}</div>
          {state?.hasVolume && parts.current && shown && (
            <div className="pointer-events-none absolute left-2 z-10 bg-background/70" style={{ top: topOf(parts.current.volume()) }}>
              Volume <span className="text-muted-foreground">{shown.bar[5] == null ? "–" : compact.format(shown.bar[5])}</span>
            </div>
          )}
          {legends(true)}
          {selectedShape && !hidden && (
            <ShapeBar
              shape={selectedShape}
              onChange={(next) => drawings.change(shapes.map((s) => (s.key === next.key ? next : s)))}
              onRemove={() => remove(selectedShape.key)}
            />
          )}
          {writing && (
            <input
              key={writing.shape?.key}
              autoFocus
              aria-label="Text on the chart"
              placeholder="Text, then Enter"
              defaultValue={writing.shape?.text}
              onKeyDown={(e) => {
                if (e.key === "Enter") write(e.currentTarget.value);
                if (e.key === "Escape") write(writing.shape?.text ?? "");
              }}
              onBlur={(e) => write(e.currentTarget.value)}
              className="absolute z-10 h-8 w-64 -translate-y-1/2 border border-primary bg-background px-2 outline-none"
              style={{ left: writing.place.x, top: writing.place.y }}
            />
          )}
          <ViewButtons shown={low} onZoom={zoom} onScroll={scroll} onReset={reset} />
          {away && (
            <IconButton
              icon="newest"
              label="Go to the newest candle"
              keys="Alt+R"
              onClick={reset}
              className="absolute right-24 bottom-10 z-10 border bg-card"
            />
          )}
        </div>
      </div>
    </div>
  );
}

type ValuesProps = { instrument: Instrument; timeframe: Timeframe; hasVolume: boolean; bar: Bar; before?: Bar; at: number };

/** The numbers of the candle below the mouse, or else of the newest one. */
function Values({ instrument: i, timeframe, hasVolume, bar, before, at }: ValuesProps) {
  const [, open, high, low, close] = bar;
  const change = before && { points: close - before[4], percent: (close / before[4] - 1) * 100 };
  const values = [
    ["Open", formatPrice(open, i)],
    ["High", formatPrice(high, i)],
    ["Low", formatPrice(low, i)],
    ["Close", formatPrice(close, i)],
    ...(hasVolume ? [] : [["Volume", "not available"]]),
  ];
  return (
    <>
      <span>{timeLabel(at, timeframe)}</span>
      {values.map(([name, value]) => (
        <span key={name}>
          <span className="text-muted-foreground">{name} </span>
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
