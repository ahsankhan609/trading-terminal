import { HistogramSeries, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import type { Moment, View } from "@/chart/link";
import { api, type Bar, type Older, type Timeframe } from "@/lib/api";
import { after, clockFor, join, secondsOf, withPrice } from "@/lib/bars";

const PAGE = 1500;
const VISIBLE = 150; // candles on screen when a chart opens
const REFRESH_MS = 5000;
const MOST = 5000; // candles the backend gives at once
const FAR = 20_000; // candles that are loaded to follow another chart
const VOLUME_MARGINS = { top: 0.2, bottom: 0 };

/** A candle, and its time on the axis. */
export type Shown = { bar: Bar; at: number };

export type FeedState = { count: number; hasVolume: boolean; error: string };

type Listener = {
  /** Something on screen changed. */
  onChange: (state: FeedState) => void;
  /** All candles are new, older ones were added, or only the newest changed. */
  onBars: (change: "all" | "newest" | "older") => void;
};

/** The candles on screen, and everything that adds to them. */
export class Feed {
  bars: Shown[] = [];
  /** Where the source of the candles changes, newest first. */
  older: Older[] = [];
  hasVolume = false;
  private closing: number | null = null;
  /**
   * The volume of each source, newest first. They count different things: price changes, contracts
   * or billions of shares. So each has a scale of its own, or only the largest could be seen.
   */
  private readonly volumes: ISeriesApi<"Histogram">[];
  private onAxis = 0; // the source whose volume the axis shows
  private busy = false;
  private emptyUntil = 0; // when to ask again for older candles after there were none
  private timer = 0;
  private stopped = false;
  private sleeping = false;
  private refreshing = false;
  private wanted: View | null = null; // what another chart shows, while that is not loaded here
  private price: { value: number; time: number } | null = null;
  private readonly clock: (time: number) => number;
  private readonly seconds: number;

  constructor(
    private readonly chart: IChartApi,
    private readonly candles: ISeriesApi<"Candlestick">,
    volume: ISeriesApi<"Histogram">,
    private readonly colours: { up: string; down: string },
    readonly symbol: string,
    readonly timeframe: Timeframe,
    readonly timezone: string,
    private readonly listener: Listener,
  ) {
    this.volumes = [volume];
    this.clock = clockFor(timeframe, timezone);
    this.seconds = secondsOf(timeframe);
    volume.priceScale().applyOptions({ scaleMargins: VOLUME_MARGINS });
    chart.timeScale().subscribeVisibleLogicalRangeChange(this.loadOlder);
    chart.timeScale().subscribeVisibleLogicalRangeChange(this.chooseAxis);
    void this.refresh();
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.timer);
    this.chart.timeScale().unsubscribeVisibleLogicalRangeChange(this.loadOlder);
    this.chart.timeScale().unsubscribeVisibleLogicalRangeChange(this.chooseAxis);
  }

  /** Asks for nothing while its tab is not on screen. */
  sleep(sleeping: boolean) {
    if (sleeping === this.sleeping) return;
    this.sleeping = sleeping;
    clearTimeout(this.timer);
    if (!sleeping && !this.refreshing) void this.refresh();
  }

  /** The candle at a place on the time axis, or the newest one. With the one before it. */
  at(index = this.bars.length - 1) {
    const found = this.bars[index];
    return found ? { ...found, before: this.bars[index - 1]?.bar } : null;
  }

  /** The candle that starts at this time. */
  find(time: number): Shown | undefined {
    const found = this.bars[this.last(time)];
    return found?.bar[0] === time ? found : undefined;
  }

  /** The place of the last candle that starts at this time or before it, or -1. */
  private last(time: number, startOf = ({ bar }: Shown) => bar[0]) {
    let low = 0;
    let high = this.bars.length - 1;
    while (low <= high) {
      const middle = (low + high) >> 1;
      if (startOf(this.bars[middle]!) <= time) low = middle + 1;
      else high = middle - 1;
    }
    return high;
  }

  /** The place of a time on the axis, also before the first candle and after the newest one. */
  indexOf(time: number) {
    const [first, newest] = [this.bars[0], this.bars.at(-1)];
    if (!first || !newest) return 0;
    if (time < first.bar[0]) return Math.round((time - first.bar[0]) / this.spacing(0));
    const late = time - newest.bar[0];
    if (late < this.seconds) return this.last(time);
    return this.bars.length - 1 + Math.max(1, Math.round(late / this.spacing(-200)));
  }

  /** The time at a place on the axis. */
  timeAt(index: number) {
    const [first, newest] = [this.bars[0], this.bars.at(-1)];
    if (!first || !newest) return 0;
    if (index < 0) return Math.round(first.bar[0] + index * this.spacing(0));
    const late = index - this.bars.length + 1;
    return late > 0 ? Math.round(newest.bar[0] + late * this.spacing(-200)) : this.bars[index]!.bar[0];
  }

  /** What the axis says at a time, also where there are no candles. */
  labelOf(time: number) {
    const bar = this.bars[this.indexOf(time)];
    return this.seconds >= 86400 && bar ? bar.at : this.clock(time);
  }

  /** The start of the candle that the axis calls so. */
  timeOf(label: number) {
    const [first, newest] = [this.bars[0], this.bars.at(-1)];
    if (!first || !newest) return 0;
    if (label < first.at) return first.bar[0] + label - first.at;
    if (label >= newest.at + this.seconds) return newest.bar[0] + label - newest.at;
    return this.bars[this.last(label, (b) => b.at)]!.bar[0];
  }

  /** The usual time between two candles there, with nights and weekends in it. */
  private spacing(from: number) {
    const some = from < 0 ? this.bars.slice(from) : this.bars.slice(from, from + 200);
    if (some.length < 2) return this.seconds;
    return Math.max(this.seconds, (some.at(-1)!.bar[0] - some[0]!.bar[0]) / (some.length - 1));
  }

  /** The newest candles, in the size a chart opens with, and some room after them. */
  showNewest(room = 0) {
    const count = this.bars.length;
    if (!count) return;
    // A new instrument has few candles. The empty space beside them fills up as older ones load.
    const from = Math.min(Math.max(0, count - VISIBLE), count - 60);
    this.chart.timeScale().setVisibleLogicalRange({ from: from + room, to: count + Math.max(5, room + 2) });
  }

  momentAt(index: number): Moment {
    const long = this.seconds >= 86400;
    return { time: this.timeAt(index), date: long ? (this.bars[index]?.at ?? null) : null };
  }

  /** The place of a candle of another chart. */
  placeOf({ time, date }: Moment) {
    if (date === null || this.seconds < 86400 || !this.bars.length || date < this.bars[0]!.at) return this.indexOf(time);
    return this.last(date, (b) => b.at);
  }

  /** What is on screen, in times. */
  view(): View | null {
    const range = this.chart.timeScale().getVisibleLogicalRange();
    if (!range || !this.bars.length) return null;
    const newest = this.bars.length - 1;
    const [from, to] = [Math.round(range.from), Math.round(range.to)];
    return {
      timeframe: this.timeframe,
      from: this.momentAt(from),
      to: this.momentAt(to),
      part: range.to - to,
      count: range.to - range.from,
      room: range.to >= newest ? range.to - newest : null,
    };
  }

  /** Shows the same time as another chart, which can have other candles. Older ones are loaded first. */
  follow(view: View) {
    this.wanted = view;
    this.catchUp();
  }

  private catchUp() {
    const [view, first, scale] = [this.wanted, this.bars[0]?.bar[0], this.chart.timeScale()];
    const own = scale.getVisibleLogicalRange();
    if (!view || first === undefined || !own) return;
    if (view.room === null && view.to.time < first) {
      // Minutes of many years ago are not worth waiting for. This chart then stays where it is.
      if ((first - view.to.time) / this.spacing(0) > FAR) this.wanted = null;
      else void this.loadOlder(true);
      return;
    }
    this.wanted = null;
    const to = view.room === null ? this.placeOf(view.to) + view.part : this.bars.length - 1 + view.room;
    let count = view.count;
    if (view.timeframe !== this.timeframe) {
      count = this.placeOf(view.to) - this.placeOf(view.from);
      // The same days can be thousands of short candles, or only two long ones: then only the end is the same.
      if (count < 15 || count > scale.width() / 2) count = own.to - own.from;
    }
    scale.setVisibleLogicalRange({ from: to - count, to });
  }

  /** Places on the axis for lines that go on after the newest candle. */
  next(count: number): number[] {
    const last = this.bars.at(-1);
    return last ? Array.from({ length: count }, (_, i) => last.at + (i + 1) * this.seconds) : [];
  }

  /** When the newest candle is finished, in seconds since 1970. */
  closesAt(): number | null {
    const last = this.bars.at(-1);
    return last && this.seconds <= 3600 ? last.bar[0] + this.seconds : this.closing;
  }

  tick(value: number, time: number) {
    this.price = { value, time };
    const last = this.bars.at(-1);
    const bar = last && withPrice(last.bar, value, time, this.seconds);
    if (!bar) return;
    if (bar[0] === last.bar[0]) this.bars.pop();
    this.draw(this.add(bar));
    this.report();
  }

  private add(bar: Bar) {
    const added = { bar, at: after(this.bars.at(-1)?.at, this.clock(bar[0])) };
    this.bars.push(added);
    return added;
  }

  private point({ bar, at }: Shown) {
    const time = at as UTCTimestamp;
    const [, open, high, low, close, volume] = bar;
    return {
      candle: { time, open, high, low, close },
      volume: { time, value: volume ?? 0, color: (close >= open ? this.colours.up : this.colours.down) + "80" },
    };
  }

  private draw(changed: Shown, older = false) {
    const { candle, volume } = this.point(changed);
    this.candles.update(candle, older);
    this.volumeAt(this.sourceOf(changed.bar)).update(volume, older);
  }

  /** 0 for the main source, 1 for the one before it, and so on. */
  private sourceOf(bar: Bar) {
    return this.older.filter((o) => bar[0] < o.until).length;
  }

  private volumeAt(source: number) {
    const main = this.volumes[0]!;
    while (this.volumes.length <= source) {
      const options = { ...main.options(), priceScaleId: `volume-${this.volumes.length}` };
      const added = this.chart.addSeries(HistogramSeries, options, main.getPane().paneIndex());
      added.priceScale().applyOptions({ scaleMargins: VOLUME_MARGINS });
      this.volumes.push(added);
    }
    return this.volumes[source]!;
  }

  /** The axis shows the volume of the newest source on screen. */
  private chooseAxis = () => {
    const range = this.chart.timeScale().getVisibleLogicalRange();
    const last = range && this.bars[Math.min(this.bars.length - 1, Math.floor(range.to))];
    const source = last ? this.sourceOf(last.bar) : 0;
    if (source === this.onAxis || source >= this.volumes.length) return;
    this.onAxis = source;
    this.volumes.forEach((volume, i) => {
      volume.applyOptions({ priceScaleId: i === source ? "right" : `volume-${i}` });
      volume.priceScale().applyOptions({ scaleMargins: VOLUME_MARGINS });
    });
  };

  private replace(bars: Bar[]) {
    this.bars = [];
    const points = bars.map((bar) => this.point(this.add(bar)));
    this.candles.setData(points.map((p) => p.candle));
    const sources = bars.map((bar) => this.sourceOf(bar));
    for (let i = 0; i <= this.older.length; i++) {
      this.volumeAt(i).setData(points.filter((_, k) => sources[k] === i).map((p) => p.volume));
    }
    this.chooseAxis();
  }

  private report(error = "") {
    if (this.stopped) return;
    // Yahoo gives the reference rates a volume on a handful of days, which would mislead.
    const main = this.older[0]?.until ?? 0; // older sources may not have it either
    const newest = this.bars.slice(-500).filter(({ bar }) => bar[0] >= main);
    const hasVolume = newest.filter(({ bar }) => bar[5]).length > newest.length / 2;
    this.hasVolume = hasVolume;
    this.volumes[0]!.getPane().setVisible(hasVolume);
    this.listener.onChange({ count: this.bars.length, hasVolume, error });
  }

  private refresh = async () => {
    this.refreshing = true;
    try {
      const first = !this.bars.length;
      let page = await api.candles(this.symbol, this.timeframe, first ? PAGE : 10);
      if (this.stopped) return;
      const joined = first ? null : join(this.bars.map(({ bar }) => bar), page.bars);
      if (joined) {
        this.update(joined);
        this.listener.onBars("newest");
      } else {
        if (!first) page = await api.candles(this.symbol, this.timeframe, PAGE);
        if (this.stopped) return;
        this.older = page.older;
        this.replace(page.bars);
        if (first) this.showNewest();
        this.listener.onBars("all");
      }
      this.closing = page.closes_at;
      if (this.price) this.tick(this.price.value, this.price.time);
      this.report();
      this.catchUp();
      void this.loadOlder();
    } catch (error) {
      this.report((error as Error).message);
    }
    this.refreshing = false;
    if (!this.stopped && !this.sleeping) this.timer = window.setTimeout(this.refresh, this.bars.length ? REFRESH_MS : 1000);
  };

  /** Only the candles that changed, so that the view does not move. */
  private update(joined: Bar[]) {
    const count = this.bars.length;
    if (!this.bars.every(({ bar }, i) => bar[0] === joined[i]?.[0])) return this.replace(joined);
    joined.forEach((bar, i) => {
      const old = this.bars[i];
      if (!old) this.draw(this.add(bar));
      else if (bar.some((value, k) => value !== old.bar[k])) {
        old.bar = bar;
        this.draw(old, i < count - 1);
      }
    });
  }

  /** Called whenever the view moves. Loads the page before the first candle when that comes near. */
  private loadOlder = async (now?: unknown) => {
    const range = this.chart.timeScale().getVisibleLogicalRange();
    const first = this.bars[0]?.bar[0];
    if (this.busy || !range || first === undefined) return; // the page that is loading catches up
    if (Date.now() < this.emptyUntil) {
      this.wanted = null;
      return;
    }
    if (now !== true && range.from > PAGE / 5) return;
    const limit = now === true ? MOST : PAGE;
    this.busy = true;
    try {
      const { bars, older } = await api.candles(this.symbol, this.timeframe, limit, first);
      if (this.stopped || this.bars[0]?.bar[0] !== first) return;
      // None now, but a new instrument is still loading its history.
      if (bars.length < limit) this.emptyUntil = Date.now() + REFRESH_MS / 2;
      this.older = [...this.older, ...older.filter((o) => !this.older.some((known) => known.until === o.until))];
      if (bars.length) {
        this.replace([...bars, ...this.bars.map(({ bar }) => bar)]);
        this.listener.onBars("older");
      }
      this.report();
    } catch (error) {
      this.emptyUntil = Date.now() + REFRESH_MS / 2;
      this.report((error as Error).message);
    } finally {
      this.busy = false;
      if (!this.stopped) this.catchUp();
    }
  };
}
