import { CandlestickSeries, ColorType, createChart, type IChartApi, type ISeriesApi, LineSeries, LineStyle } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Quote } from "@/lib/api";
import { CHART_FONT } from "@/lib/look";
import { type DayBar, nextDays, type Step } from "@/lib/predictions";
import { endsOf, type Mark, Trail } from "./trail";

const SHOWN = 60; // days on screen
const ROOM = 5; // days after the newest candle
const LATER = 20; // days on screen after a prediction of long ago

/** The broker's clock is 7 hours ahead of New York, and a candle has the date of that clock. */
const BROKER_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
const brokerDay = (time: string) => BROKER_DAY.format(Date.parse(time) + 7 * 3600_000);

type Series = { chart: IChartApi; candles: ISeriesApi<"Candlestick">; sides: Record<"low" | "high", ISeriesApi<"Line">>; trail: Trail };

type Props = {
  name: string;
  bars: DayBar[];
  marks: Mark[];
  /** The day of the prediction whose page this is. */
  day: string;
  chosen: Step;
  onChoose: (step: Step) => void;
  shown: { lines: boolean; marks: boolean };
  /** Only when the candles are of the same source. */
  quote: Quote | undefined;
};

/** The daily candles until now, with every range that was predicted. The ranges stay when newer ones come. */
export function PathChart({ name, bars, marks, day, chosen, onChoose, shown, quote }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [on, setOn] = useState<Series | null>(null);
  const placed = useRef(false);
  const axis = useMemo(() => {
    const days = bars.map((b) => b.day);
    return [...days, ...nextDays(days.at(-1) ?? day, 3)];
  }, [bars, day]);

  useEffect(() => {
    const theme = getComputedStyle(document.documentElement);
    const colour = (variable: string) => theme.getPropertyValue(variable).trim();
    const chart = createChart(box.current!, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colour("--card") },
        textColor: colour("--muted-foreground"),
        fontFamily: CHART_FONT,
        fontSize: Math.round(parseFloat(theme.fontSize) * 0.8),
      },
      grid: { vertLines: { color: colour("--grid") }, horzLines: { color: colour("--grid") } },
      rightPriceScale: { borderColor: colour("--border"), scaleMargins: { top: 0.12, bottom: 0.06 } }, // the marks are above
      timeScale: { borderColor: colour("--border") },
      localization: { locale: "en-GB" },
      handleScroll: { mouseWheel: false }, // the wheel moves the page
      handleScale: { mouseWheel: false },
    });
    const [up, down] = [colour("--candle-up"), colour("--candle-down")];
    const candles = chart.addSeries(CandlestickSeries, { upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false });
    const side = () => chart.addSeries(LineSeries, {
      color: colour("--second"), lineWidth: 2, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
    const trail = new Trail({
      range: colour("--second"), inside: colour("--positive"), outside: colour("--destructive"), open: colour("--accent-hue"),
      late: colour("--muted-foreground"), card: colour("--card"), chosen: colour("--foreground"),
    });
    candles.attachPrimitive(trail);
    placed.current = false;
    setOn({ chart, candles, sides: { low: side(), high: side() }, trail });
    return () => {
      setOn(null);
      chart.remove();
    };
  }, []);

  // Before the candles: those then choose what is on screen first.
  useEffect(() => {
    if (!on) return;
    const ends = endsOf(chosen, axis);
    const view = on.chart.timeScale().getVisibleLogicalRange(); // it moves when the last day of the lines changes
    for (const side of ["low", "high"] as const) {
      on.sides[side].setData([
        { time: chosen.day, value: chosen.close },
        ...chosen.said.map((s) => ({ time: ends[s.ahead - 1]!, value: chosen.close * Math.exp(s[side]) })),
      ]);
    }
    if (view) on.chart.timeScale().setVisibleLogicalRange(view);
  }, [on, chosen, axis]);

  useEffect(() => {
    if (!on || !bars.length) return;
    // The empty days at the end are for the ranges of the days to come.
    on.candles.setData([...bars.map(({ day, ...prices }) => ({ time: day, ...prices })), ...axis.slice(bars.length).map((time) => ({ time }))]);
    if (placed.current) return;
    placed.current = true;
    const at = bars.findIndex((b) => b.day >= day);
    const last = at < 0 || bars.length - at < SHOWN - LATER ? bars.length + ROOM : at + LATER;
    on.chart.timeScale().setVisibleLogicalRange({ from: last - SHOWN - ROOM, to: last });
  }, [on, bars, axis, day]);

  useEffect(() => on?.trail.set(marks, axis), [on, marks, axis]);
  useEffect(() => on?.trail.show(shown, chosen.id), [on, shown, chosen.id]);

  // The newest candle moves with the price. One of a new day comes from the database.
  useEffect(() => {
    const last = bars.at(-1);
    if (!on || !last || !quote || brokerDay(quote.time) !== last.day) return;
    const { bid } = quote;
    on.candles.update({ time: last.day, open: last.open, high: Math.max(last.high, bid), low: Math.min(last.low, bid), close: bid }, true);
  }, [on, bars, quote]);

  useEffect(() => {
    if (!on) return;
    const choose = ({ time }: { time?: unknown }) => {
      const found = marks.find((m) => m.step.day === time);
      if (found) onChoose(found.step);
    };
    on.chart.subscribeClick(choose);
    return () => on.chart.unsubscribeClick(choose);
  }, [on, marks, onChoose]);

  return <div ref={box} role="img" aria-label={`Daily candles of ${name} with the ranges that were predicted`} className="h-96" />;
}
