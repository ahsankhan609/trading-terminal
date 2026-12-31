import {
  CandlestickSeries, ColorType, createChart, type IChartApi, type ISeriesApi, LineSeries, LineStyle, type LogicalRange, TickMarkType, type Time, type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";
import { type Attached, Drawing, type Target } from "@/chart/drawings";
import { CHART_FONT } from "@/lib/look";
import { formatShort } from "@/lib/time";
import { oneR, type OpenedSignal, STRATEGY_TIMES } from "@/lib/trading";

const STEP = 300; // seconds of a candle
const BOX = 1800; // and of the opening range

const colour = (variable: string) => getComputedStyle(document.documentElement).getPropertyValue(variable).trim();
const seconds = (iso: string) => Math.floor(Date.parse(iso) / 1000);

function newChart(box: HTMLElement, timezone: string) {
  const theme = getComputedStyle(document.documentElement);
  const text = (time: Time, options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", { timeZone: timezone, ...options }).format(Number(time) * 1000);
  return createChart(box, {
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: colour("--card") },
      textColor: colour("--muted-foreground"),
      fontFamily: CHART_FONT,
      fontSize: Math.round(parseFloat(theme.fontSize) * 0.8),
    },
    grid: { vertLines: { color: colour("--grid") }, horzLines: { color: colour("--grid") } },
    rightPriceScale: { borderColor: colour("--border") },
    timeScale: {
      borderColor: colour("--border"),
      timeVisible: true,
      tickMarkFormatter: (time: Time, type: TickMarkType) =>
        type >= TickMarkType.Time ? text(time, { hour: "2-digit", minute: "2-digit" }) : text(time, { day: "numeric", month: "short" }),
    },
    localization: { locale: "en-GB", timeFormatter: (time: Time) => formatShort(new Date(Number(time) * 1000).toISOString(), timezone) },
    handleScroll: { mouseWheel: false }, // the wheel moves the page
    handleScale: { mouseWheel: false },
  });
}

type Zone = { from: number; to: number; low: number; high: number; fill: string };

/** Areas between two times and two prices, behind the candles. */
class Zones extends Drawing {
  constructor(private readonly zones: Zone[]) {
    super();
  }

  protected draw(target: Target, { chart, series }: Attached) {
    const scale = chart.timeScale();
    target.useMediaCoordinateSpace(({ context }) => {
      for (const { from, to, low, high, fill } of this.zones) {
        const [x1, x2] = [scale.timeToCoordinate(from as UTCTimestamp), scale.timeToCoordinate(to as UTCTimestamp)];
        const [y1, y2] = [series.priceToCoordinate(high), series.priceToCoordinate(low)];
        if (x1 === null || x2 === null || y1 === null || y2 === null) continue;
        context.fillStyle = fill;
        context.fillRect(x1, y1, Math.max(2, x2 - x1), y2 - y1);
      }
    });
  }
}

/** The day of a signal: the box, the entry, the stop, 1R, 1.5R, and the stop that follows. */
export function SignalChart({ signal: { row, candles, opens }, timezone }: { signal: OpenedSignal; timezone: string }) {
  const box = useRef<HTMLDivElement>(null);
  /** What was on screen before the newest candle came. */
  const view = useRef<LogicalRange | null>(null);
  useEffect(() => {
    if (!candles.length) return;
    const chart = newChart(box.current!, timezone);
    const [up, down, card] = [colour("--candle-up"), colour("--candle-down"), colour("--card")];
    const format = { type: "price" as const, precision: row.decimals, minMove: 10 ** -row.decimals };
    const series = chart.addSeries(CandlestickSeries, { upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false, priceFormat: format, priceLineVisible: false });
    series.setData(candles.map(([time, open, high, low, close]) => ({ time: time as UTCTimestamp, open, high, low, close })));

    const times = candles.map((c) => c[0]);
    /** The candle at or before a time: the chart knows only the times of its candles. */
    const near = (at: number) => times.findLast((t) => t <= at) ?? times[0]!;
    const start = seconds(opens);
    const entered = near(seconds(row.at) - STEP);
    const ended = near(row.closed_at ? seconds(row.closed_at) - STEP : times.at(-1)!);
    const line = (name: string, value: number, from: number, to: number, hue: string, style = LineStyle.Solid) => {
      const added = chart.addSeries(LineSeries, { color: hue, lineWidth: 2, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: format });
      added.setData((from < to ? [from, to] : [from]).map((time) => ({ time: time as UTCTimestamp, value })));
      // Its price stands at the right, with its name.
      if (name) series.createPriceLine({ price: value, color: hue, lineVisible: false, axisLabelVisible: true, title: name, axisLabelTextColor: card });
    };
    const [boxed, last] = [near(start), near(start + STRATEGY_TIMES[row.strategy].hours * 3600 - STEP)];
    const range = colour("--second");
    line("", row.box_high, boxed, last, range);
    line("", row.box_low, boxed, last, range);
    line("", (row.box_high + row.box_low) / 2, boxed, last, range, LineStyle.Dashed);
    line("Entry", row.entry, entered, ended, colour("--foreground"));
    line("Stop", row.stop, entered, ended, colour("--destructive"));
    line("1R", oneR(row), entered, ended, colour("--positive"), LineStyle.Dashed);
    line("1.5R", row.target, entered, ended, colour("--positive"));
    // Only its newest place is known, so it is drawn at the last candles and not since 1.5R.
    if (row.ran_at && row.trail !== null) line(row.closed_at ? "Last stop" : "Stop now", row.trail, Math.max(near(seconds(row.ran_at) - STEP), near(ended - 3 * STEP)), ended, colour("--destructive"), LineStyle.Dashed);
    const between = (a: number, b: number, fill: string) => ({ from: entered, to: ended, low: Math.min(a, b), high: Math.max(a, b), fill });
    series.attachPrimitive(new Zones([
      { from: boxed, to: near(start + BOX - STEP), low: row.box_low, high: row.box_high, fill: `${range}33` },
      between(row.entry, row.stop, `${colour("--destructive")}26`),
      between(row.entry, row.target, `${colour("--positive")}26`),
    ]));
    if (view.current) chart.timeScale().setVisibleLogicalRange(view.current);
    else chart.timeScale().fitContent();
    return () => {
      view.current = chart.timeScale().getVisibleLogicalRange();
      chart.remove();
    };
  }, [row, candles, opens, timezone]);
  if (!candles.length) return <p className="py-8 text-center text-muted-foreground">There are no candles for this day.</p>;
  return <div ref={box} role="img" aria-label={`Candles of ${row.symbol} with the opening range, entry, stop, 1R and 1.5R`} className="h-[28rem]" />;
}

/** Balance and equity over time. */
export function EquityChart({ curve, timezone }: { curve: [number, number, number][]; timezone: string }) {
  const box = useRef<HTMLDivElement>(null);
  const on = useRef<{ chart: IChartApi; balance: ISeriesApi<"Line">; equity: ISeriesApi<"Line"> } | null>(null);
  const shown = useRef(0);
  useEffect(() => {
    const chart = newChart(box.current!, timezone);
    const line = (variable: string, width: 1 | 2) => chart.addSeries(LineSeries, { color: colour(variable), lineWidth: width, priceLineVisible: false });
    on.current = { chart, equity: line("--second", 1), balance: line("--accent-hue", 2) };
    shown.current = 0;
    return () => {
      on.current = null;
      chart.remove();
    };
  }, [timezone]);
  useEffect(() => {
    if (!on.current) return;
    const { chart, balance, equity } = on.current;
    // Two points of the same second: the later one counts.
    const points = curve.map(([at, b, e]) => [Math.floor(at) as UTCTimestamp, b, e] as const).filter(([at], n, all) => all[n + 1]?.[0] !== at);
    balance.setData(points.map(([time, value]) => ({ time, value })));
    equity.setData(points.map(([time, , value]) => ({ time, value })));
    if (points.length !== shown.current) chart.timeScale().fitContent();
    shown.current = points.length;
  }, [curve, timezone]);
  return <div ref={box} role="img" aria-label="Balance and equity over time" className="h-80" />;
}
