import {
  CandlestickSeries, ColorType, createChart, createSeriesMarkers, type IChartApi, type ISeriesApi, LineSeries, LineStyle, type LogicalRange, type SeriesMarker, TickMarkType, type Time, type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";
import { type Attached, Drawing, type Target } from "@/chart/drawings";
import { CHART_FONT } from "@/lib/look";
import { formatShort } from "@/lib/time";
import { oneR, SHORT_ENDINGS, type OpenedSignal, SESSION_KEYS, SESSIONS, type SignalRow } from "@/lib/trading";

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

type Zone = { from: number; to: number; low: number; high: number; fill: string; name?: string };

/** Areas between two times and two prices, behind the candles. */
class Zones extends Drawing {
  constructor(private readonly zones: Zone[], private readonly font: string, private readonly ink: string) {
    super();
  }

  protected draw(target: Target, { chart, series }: Attached) {
    const scale = chart.timeScale();
    target.useMediaCoordinateSpace(({ context }) => {
      for (const { from, to, low, high, fill, name } of this.zones) {
        const [x1, x2] = [scale.timeToCoordinate(from as UTCTimestamp), scale.timeToCoordinate(to as UTCTimestamp)];
        const [y1, y2] = [series.priceToCoordinate(high), series.priceToCoordinate(low)];
        if (x1 === null || x2 === null || y1 === null || y2 === null) continue;
        context.fillStyle = fill;
        context.fillRect(x1, y1, Math.max(2, x2 - x1), y2 - y1);
        if (!name) continue;
        context.fillStyle = this.ink;
        context.font = this.font;
        context.fillText(name, x1, y1 - 6);
      }
    });
  }
}

type Way = { from: number; to: number; entry: number; exit: number; hue: string };

/** Other trades: a line from the entry to where each was closed. */
class Ways extends Drawing {
  protected readonly layer = "top";

  constructor(private readonly ways: Way[]) {
    super();
  }

  protected draw(target: Target, { chart, series }: Attached) {
    const scale = chart.timeScale();
    target.useMediaCoordinateSpace(({ context }) => {
      for (const { from, to, entry, exit, hue } of this.ways) {
        const [x1, x2] = [scale.timeToCoordinate(from as UTCTimestamp), scale.timeToCoordinate(to as UTCTimestamp)];
        const [y1, y2] = [series.priceToCoordinate(entry), series.priceToCoordinate(exit)];
        if (x1 === null || x2 === null || y1 === null || y2 === null) continue;
        context.strokeStyle = hue;
        context.lineWidth = 1.5;
        context.setLineDash([4, 3]);
        context.beginPath();
        context.moveTo(x1, y1);
        context.lineTo(x2, y2);
        context.stroke();
      }
    });
  }
}

/** The day of a signal: the box, the entry, the stop, 1R, 1.5R, and the stop that follows. With the other trades of that day. */
export function SignalChart({ signal: { row, day, candles, opens }, timezone }: { signal: OpenedSignal; timezone: string }) {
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
    const entered = near(seconds(row.at) - STEP);
    const ended = near(row.closed_at ? seconds(row.closed_at) - STEP : times.at(-1)!);
    const line = (name: string, value: number, from: number, to: number, hue: string, style = LineStyle.Solid) => {
      const added = chart.addSeries(LineSeries, { color: hue, lineWidth: 2, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: format });
      added.setData((from < to ? [from, to] : [from]).map((time) => ({ time: time as UTCTimestamp, value })));
      // Its price stands at the right, with its name.
      if (name) series.createPriceLine({ price: value, color: hue, lineVisible: false, axisLabelVisible: true, title: name, axisLabelTextColor: card });
    };
    const range = colour("--second");
    const boxes = SESSION_KEYS.flatMap((key): Zone[] => {
      const first = day.find((r) => r.session === key);
      const at = opens[key];
      if (!first || !at) return [];
      const start = seconds(at);
      const { box_high, box_low } = first;
      const [boxed, last] = [near(start), near(start + SESSIONS[key].hours * 3600 - STEP)];
      const hue = key === row.session ? range : `${range}80`;
      line("", box_high, boxed, last, hue);
      line("", box_low, boxed, last, hue);
      line("", (box_high + box_low) / 2, boxed, last, hue, LineStyle.Dashed);
      return [{ from: boxed, to: near(start + BOX - STEP), low: box_low, high: box_high, fill: `${range}33`, name: SESSIONS[key].name }];
    });
    line("Entry", row.entry, entered, ended, colour("--foreground"));
    line("Stop", row.stop, entered, ended, colour("--destructive"));
    line("Emergency", row.emergency, entered, ended, colour("--destructive"), LineStyle.Dotted);
    line("1R", oneR(row), entered, ended, colour("--positive"), LineStyle.Dashed);
    line("1.5R", row.target, entered, ended, colour("--positive"));
    // Only its newest place is known, so it is drawn at the last candles and not since 1.5R.
    if (row.ran_at && row.trail !== null) line(row.closed_at ? "Last stop" : "Stop now", row.trail, Math.max(near(seconds(row.ran_at) - STEP), near(ended - 3 * STEP)), ended, colour("--destructive"), LineStyle.Dashed);
    const between = (a: number, b: number, fill: string) => ({ from: entered, to: ended, low: Math.min(a, b), high: Math.max(a, b), fill });
    const font = `600 ${Math.round(parseFloat(getComputedStyle(document.documentElement).fontSize) * 0.75)}px ${CHART_FONT}`;
    series.attachPrimitive(new Zones([
      ...boxes,
      between(row.entry, row.stop, `${colour("--destructive")}26`),
      between(row.entry, row.target, `${colour("--positive")}26`),
    ], font, range));
    const hueOf = (r: SignalRow) => colour(r.r === null ? "--accent-hue" : r.r > 0 ? "--positive" : "--destructive");
    // A trade that ended after this chart goes to its last candle.
    const isOver = (r: SignalRow) => r.closed_at !== null && seconds(r.closed_at) - STEP <= times.at(-1)!;
    series.attachPrimitive(new Ways(day.filter((r) => r.id !== row.id).map((r) => ({
      from: near(seconds(r.at) - STEP),
      to: isOver(r) ? near(seconds(r.closed_at!) - STEP) : times.at(-1)!,
      entry: r.entry,
      exit: isOver(r) ? r.exit! : candles.at(-1)![4],
      hue: hueOf(r),
    }))));
    const marks: SeriesMarker<UTCTimestamp>[] = day.map((r) => ({
      time: near(seconds(r.at) - STEP) as UTCTimestamp,
      position: r.side > 0 ? "belowBar" : "aboveBar",
      shape: r.side > 0 ? "arrowUp" : "arrowDown",
      color: r.id === row.id ? colour("--foreground") : hueOf(r),
      text: `${SESSIONS[r.session].name[0]}${r.number}`,
    }));
    // Where and why this trade ended.
    if (row.ended_by && row.exit !== null && isOver(row)) {
      marks.push({ time: ended as UTCTimestamp, position: "atPriceMiddle", price: row.exit, shape: "circle", color: hueOf(row), text: SHORT_ENDINGS[row.ended_by] });
    }
    createSeriesMarkers(series, marks.sort((a, b) => a.time - b.time));
    if (view.current) chart.timeScale().setVisibleLogicalRange(view.current);
    else chart.timeScale().fitContent();
    return () => {
      view.current = chart.timeScale().getVisibleLogicalRange();
      chart.remove();
    };
  }, [row, day, candles, opens, timezone]);
  if (!candles.length) return <p className="py-8 text-center text-muted-foreground">There are no candles for this day.</p>;
  return <div ref={box} role="img" aria-label={`Candles of ${row.symbol} with the opening range, entry, stop, 1R and 1.5R, and the other trades of that day`} className="h-[28rem]" />;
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
