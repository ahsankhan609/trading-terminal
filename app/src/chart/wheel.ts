import type { IChartApi, IPaneApi, ISeriesApi, Time } from "lightweight-charts";

const STEP = 0.1; // of the range for one click of the wheel, the same as the chart does with the time

/**
 * The chart itself only zooms the time with the mouse wheel. This adds the price: alone when the
 * mouse is on the prices at the right, and together with the time when it is on the candles.
 */
export function zoomPrices(
  chart: IChartApi,
  box: HTMLElement,
  candles: ISeriesApi<"Candlestick">,
  volume: () => IPaneApi<Time>,
  onZoom: () => void,
) {
  const turn = (event: WheelEvent) => {
    if (!event.deltaY) return;
    const panes = chart.panes();
    const at = panes.findIndex((pane) => {
      const place = pane.getHTMLElement()?.getBoundingClientRect();
      return place && event.clientY >= place.top && event.clientY < place.bottom;
    });
    const pane = panes[at];
    if (!pane) return; // the dates below the chart: the chart zooms the time
    const area = box.getBoundingClientRect();
    const onAxis = event.clientX - area.left >= chart.paneSize(0).width;
    if (onAxis) {
      event.preventDefault();
      event.stopPropagation();
    } else if (at > 0 || event.ctrlKey) return;
    const scale = pane.priceScale("right");
    const range = scale.getVisibleRange();
    if (!range) return;
    const { from, to } = range;
    // On the candles, what is below the mouse stays there. Volume always starts at zero.
    const middle = pane === volume() ? from : (from + to) / 2;
    const fixed = onAxis ? middle : (candles.coordinateToPrice(event.clientY - area.top) ?? middle);
    const factor = 1 - STEP * Math.sign(event.deltaY) * Math.min(1, Math.abs(event.deltaY) / 100);
    if ((to - from) / factor < Math.abs(fixed) * 1e-6) return;
    scale.setVisibleRange({ from: fixed - (fixed - from) / factor, to: fixed + (to - fixed) / factor });
    onZoom();
  };
  // Before the chart gets it, which would zoom the time on the prices too.
  box.addEventListener("wheel", turn, { capture: true, passive: false });
  return () => box.removeEventListener("wheel", turn, { capture: true });
}
