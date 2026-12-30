import {
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  LineSeries,
  LineStyle,
  type UTCTimestamp,
} from "lightweight-charts";
import { Band, type BandPoint, DayStarts } from "@/chart/drawings";
import type { Feed } from "@/chart/feed";
import { api, type Indicator } from "@/lib/api";
import { secondsOf } from "@/lib/bars";

/** An indicator on a chart, with its own inputs and one colour for each line. */
export type Study = { key: string; id: string; inputs: Record<string, number>; colours: string[] };

const PALETTE = ["#4da3ff", "#ffb000", "#c77dff", "#2dd4bf", "#ff8ad1", "#e2ddd2"];
export const RISING = "#3ecf6a";
export const FALLING = "#ff6257";

/** Colours that are not used by the ones already there, as long as there are any left. */
export function newStudy(indicator: Indicator, others: Study[]): Study {
  const used = others.flatMap((s) => s.colours);
  const free = PALETTE.filter((c) => !used.includes(c));
  const next = [...free, ...PALETTE];
  return {
    key: crypto.randomUUID(),
    id: indicator.id,
    inputs: Object.fromEntries(indicator.inputs.map((i) => [i.id, i.default])),
    colours: indicator.lines.map((l) => (l.tone === "up" ? RISING : l.tone === "down" ? FALLING : next.shift()!)),
  };
}

const PAGE = 5000; // the most the backend gives at once
const NEWEST = 300; // values that can still change: some lines are drawn many candles back
type Line = ISeriesApi<"Line"> | ISeriesApi<"Histogram">;

class Drawn {
  readonly values = new Map<number, (number | null)[]>();
  error = "";
  private future: (number | null)[][] = [];
  private lines: Line[];
  private band: Band | null = null;
  private bandLines: [number, number] | null = null;
  private points: BandPoint[] = [];
  private filling = false;
  private futureShown = false;
  private last = 0; // the end of what is drawn
  private version = 0; // answers to older questions are dropped

  constructor(
    private readonly chart: IChartApi,
    private readonly feed: Feed,
    readonly indicator: Indicator,
    public study: Study,
    decimals: number,
    private readonly onChange: () => void,
  ) {
    const pane = indicator.overlay ? 0 : chart.panes().length;
    const precision = indicator.decimals ?? decimals + (indicator.overlay ? 0 : 1);
    const options = {
      priceFormat: { type: "price" as const, precision, minMove: 10 ** -precision },
      priceLineVisible: false,
      lastValueVisible: true,
      autoscaleInfoProvider: (original: () => { priceRange: { minValue: number; maxValue: number } | null } | null) => {
        const info = original();
        if (!info?.priceRange || !indicator.levels.length) return info;
        const { minValue, maxValue } = info.priceRange;
        const priceRange = {
          minValue: Math.min(minValue, ...indicator.levels),
          maxValue: Math.max(maxValue, ...indicator.levels),
        };
        return { ...info, priceRange };
      },
    };
    this.lines = indicator.lines.map((line, i) =>
      line.style === "histogram"
        ? chart.addSeries(HistogramSeries, options, pane)
        : chart.addSeries(
            LineSeries,
            { ...options, color: study.colours[i], lineWidth: indicator.overlay ? 2 : 1, crosshairMarkerVisible: false },
            pane,
          ),
    );
    const main = this.lines[0]!;
    if (!indicator.overlay) {
      main.getPane().setStretchFactor(1);
      main.attachPrimitive(new DayStarts(feed));
      for (const price of indicator.levels) {
        main.createPriceLine({ price, color: "#6b655a", lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false });
      }
    }
    if (indicator.band) {
      const [a, b] = indicator.band.map((id) => indicator.lines.findIndex((l) => l.id === id));
      const cloud = indicator.lines[a!]?.tone !== null;
      const colour = (i: number) => this.study.colours[i]!;
      this.band = new Band(
        () => this.points,
        () => ({ above: colour(a!), below: colour(cloud ? b! : a!) }),
      );
      main.attachPrimitive(this.band);
      this.bandLines = [a!, b!];
    }
    void this.fill();
  }

  /** Where its lines are drawn. */
  pane() {
    return this.lines[0]?.getPane();
  }

  /** How many places after the newest candle it uses. */
  room() {
    return Math.max(0, ...this.future.map((f) => f.length));
  }

  remove() {
    this.version++;
    for (const line of this.lines) this.chart.removeSeries(line);
  }

  change(study: Study) {
    const same = JSON.stringify(study.inputs) === JSON.stringify(this.study.inputs);
    this.study = study;
    this.lines.forEach((line, i) => {
      if (this.indicator.lines[i]?.style === "line") line.applyOptions({ color: study.colours[i] });
    });
    this.band?.redraw();
    if (!same) this.reload();
  }

  /** Starts again: other candles, or other inputs. */
  reload() {
    this.version++;
    this.values.clear();
    this.future = [];
    void this.fill();
  }

  /** Loads what is missing, from the newest candles to the oldest ones on screen. */
  private async fill() {
    if (this.filling) return;
    this.filling = true;
    let missing: number;
    while ((missing = this.missing()) > 0) {
      const version = this.version;
      const end = missing + NEWEST; // some lines still miss values where the last page ended
      await this.load(Math.min(PAGE, end), this.feed.bars[end]?.bar[0]);
      if (version === this.version && this.missing() >= missing) break;
    }
    this.filling = false;
  }

  /** How many of the oldest candles have no values yet. */
  private missing() {
    const first = this.feed.bars.findIndex(({ bar }) => this.values.has(bar[0]));
    return first < 0 ? this.feed.bars.length : first;
  }

  private async load(limit: number, before?: number, tail = false) {
    const version = this.version;
    try {
      const { symbol, timeframe } = this.feed;
      const { times, lines, after } = await api.indicatorValues(this.study.id, this.study.inputs, symbol, timeframe, limit, before);
      if (version !== this.version) return;
      const ids = this.indicator.lines.map((l) => l.id);
      const changed: number[] = [];
      times.forEach((time, i) => {
        const old = this.values.get(time);
        // The end of a page has no values yet for lines that are drawn further back.
        const next = ids.map((id, k) => lines[id]?.[i] ?? old?.[k] ?? null);
        if (old?.every((v, k) => v === next[k])) return;
        this.values.set(time, next);
        changed.push(time);
      });
      if (before === undefined) this.future = ids.map((id) => after[id] ?? []);
      this.error = "";
      if (tail && changed.length < 50 && !this.future.some((f) => f.length)) this.drawNewest(changed);
      else this.draw();
    } catch (error) {
      if (version !== this.version) return;
      this.error = (error as Error).message;
    }
    this.onChange();
  }

  private point(k: number, at: number, value: number | null | undefined) {
    const time = at as UTCTimestamp;
    if (value == null) return { time }; // keeps the place empty
    if (this.indicator.lines[k]?.style !== "histogram") return { time, value };
    return { time, value, color: (value >= 0 ? RISING : FALLING) + "99" };
  }

  private drawNewest(changed: number[]) {
    for (const time of changed) {
      const shown = this.feed.find(time);
      if (!shown) continue;
      this.lines.forEach((line, k) => line.update(this.point(k, shown.at, this.values.get(time)?.[k]), shown.at < this.last));
      this.last = Math.max(this.last, shown.at);
    }
  }

  draw() {
    const places = this.feed.next(this.room());
    const rows = this.feed.bars.map(({ bar, at }) => ({ at, row: this.values.get(bar[0]) }));
    places.forEach((at, i) => rows.push({ at, row: this.future.map((f) => f[i] ?? null) }));
    this.lines.forEach((line, k) => line.setData(rows.map(({ at, row }) => this.point(k, at, row?.[k]))));
    this.last = rows.at(-1)?.at ?? 0;
    this.showFuture(places.length);
    if (this.bandLines) {
      const [a, b] = this.bandLines;
      this.points = rows.map(({ at, row }) => ({ at, a: row?.[a] ?? null, b: row?.[b] ?? null }));
    }
  }

  /** Moves the view once, so that the part after the newest candle can be seen. */
  private showFuture(count: number) {
    const range = this.chart.timeScale().getVisibleLogicalRange();
    if (!count || this.futureShown || !range) return;
    this.futureShown = true;
    const end = this.feed.bars.length;
    const move = end + count + 2 - range.to;
    if (range.to >= end - 1 && move > 0) {
      this.chart.timeScale().setVisibleLogicalRange({ from: range.from + move, to: range.to + move });
    }
  }

  onBars(change: "all" | "newest" | "older") {
    if (change === "all") this.reload();
    else if (change === "older") {
      this.draw(); // the places of the candles have changed
      void this.fill();
    } else if (this.values.size) void this.load(NEWEST, undefined, true);
    else void this.fill();
  }
}

/** Every indicator on one chart. */
export class Studies {
  private readonly drawn = new Map<string, Drawn>();

  constructor(
    private readonly chart: IChartApi,
    private readonly feed: Feed,
    private readonly indicators: Indicator[],
    private readonly decimals: number,
    private readonly onChange: () => void,
  ) {}

  show(studies: Study[]) {
    for (const [key, drawn] of this.drawn) {
      if (studies.some((s) => s.key === key)) continue;
      drawn.remove();
      this.drawn.delete(key);
    }
    for (const study of studies) {
      const old = this.drawn.get(study.key);
      const indicator = this.indicators.find((i) => i.id === study.id);
      if (old) {
        if (old.study !== study) old.change(study);
      } else if (indicator && !(indicator.intraday && secondsOf(this.feed.timeframe) >= 86400)) {
        const drawn = new Drawn(this.chart, this.feed, indicator, study, this.decimals, this.onChange);
        this.drawn.set(study.key, drawn);
      }
    }
  }

  onBars(change: "all" | "newest" | "older") {
    for (const drawn of this.drawn.values()) drawn.onBars(change);
  }

  /** The values of an indicator at a candle, or why there are none. */
  at(key: string, time: number | undefined): { values: (number | null)[]; error: string } {
    const drawn = this.drawn.get(key);
    let values = time === undefined ? undefined : drawn?.values.get(time);
    // The newest candle can be a few seconds or, for a late source, minutes ahead of the values.
    if (!values && time === this.feed.at()?.bar[0]) {
      values = this.feed.bars.slice(-20).flatMap(({ bar }) => [drawn?.values.get(bar[0]) ?? []]).findLast((v) => v.length);
    }
    return { values: values ?? [], error: drawn?.error ?? "" };
  }

  /** The pane of an indicator that has one of its own. */
  pane(key: string) {
    const drawn = this.drawn.get(key);
    return drawn && !drawn.indicator.overlay ? drawn.pane() : undefined;
  }

  room() {
    return Math.max(0, ...[...this.drawn.values()].map((d) => d.room()));
  }

  stop() {
    for (const drawn of this.drawn.values()) drawn.remove();
    this.drawn.clear();
  }
}
