import { CandlestickSeries, ColorType, createChart, LineSeries, LineStyle } from "lightweight-charts";
import { useEffect, useRef } from "react";
import { CHART_FONT } from "@/lib/look";
import { nextDays, type OpenedPrediction, type Said } from "@/lib/predictions";

const SHOWN = 60; // days before the prediction

/** The candles that the models saw, where the price was likely to go, and where it went. */
export function PathChart({ opened: { bars, row }, ranges }: { opened: OpenedPrediction; ranges: Said[] }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const theme = getComputedStyle(document.documentElement);
    const colour = (name: string) => theme.getPropertyValue(name).trim();
    const chart = createChart(box.current!, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colour("--card") },
        textColor: colour("--muted-foreground"),
        fontFamily: CHART_FONT,
        fontSize: Math.round(parseFloat(theme.fontSize) * 0.8),
      },
      grid: { vertLines: { color: colour("--grid") }, horzLines: { color: colour("--grid") } },
      rightPriceScale: { borderColor: colour("--border") },
      timeScale: { borderColor: colour("--border") },
      localization: { locale: "en-GB" },
      handleScroll: { mouseWheel: false }, // the wheel moves the page
      handleScale: { mouseWheel: false },
    });
    const [up, down] = [colour("--candle-up"), colour("--candle-down")];
    const candles = chart.addSeries(CandlestickSeries, { upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false });
    candles.setData(bars.map(({ day, ...prices }) => ({ time: day, ...prices })));
    const at = bars.findIndex((b) => b.day === row.day);
    const close = bars[at]?.close;
    if (close !== undefined) {
      const after = bars.slice(at + 1).map((b) => b.day);
      const days = [...after, ...nextDays(after.at(-1) ?? row.day, 3)];
      for (const side of ["low", "high"] as const) {
        const line = chart.addSeries(LineSeries, {
          color: colour("--second"), lineWidth: 2, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        });
        line.setData([{ time: row.day, value: close }, ...ranges.map((r) => ({ time: days[r.ahead - 1]!, value: close * Math.exp(r[side]) }))]);
      }
    }
    chart.timeScale().setVisibleLogicalRange({ from: at - SHOWN, to: at + 7 });
    return () => chart.remove();
  }, [bars, row, ranges]);
  return <div ref={box} role="img" aria-label={`Daily candles of ${row.symbol} with the likely range`} className="h-80" />;
}
