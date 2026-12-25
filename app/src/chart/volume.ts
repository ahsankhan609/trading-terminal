/** The numbers behind the anchored average and the volume profile. */

import type { Feed } from "@/chart/feed";
import { settingOf } from "@/chart/settings";
import type { Shape } from "@/chart/tools";
import { api, type Bar, type DayProfile, type VolumeProfile, type VolumeSums } from "@/lib/api";

type Value = { index: number; average: number; deviation: number };
/** Its anchor on the axis, the price there, and the line after it. */
export type Average = { index: number; start: number | null; values: Value[]; error: string };
export type Profile = { data: VolumeProfile | null; error: string };
/** Oldest first. */
export type Days = { data: DayProfile[]; error: string };

type Asked<T> = { key: string; data: T | null; error: string; at: number };

const WAIT_MS = 200; // while something is moved, only its last place is asked for
const AGAIN_MS = 15_000; // after an error
const PAST_MS = 3_600_000; // the days before change once a day
const NEWEST_MS = 60_000; // how often a profile that reaches the newest candle is calculated again

const SOURCES: Record<string, (bar: Bar) => number> = {
  open: ([, o]) => o,
  high: ([, , h]) => h,
  low: ([, , , l]) => l,
  close: ([, , , , c]) => c,
  hl2: ([, , h, l]) => (h + l) / 2,
  hlc3: ([, , h, l, c]) => (h + l + c) / 3,
  ohlc4: ([, o, h, l, c]) => (o + h + l + c) / 4,
};

/** Where they are, and from and to in minutes after midnight there. */
const HOURS: Record<string, [zone: string, opens: number, closes: number]> = {
  newyork: ["America/New_York", 570, 960],
  london: ["Europe/London", 480, 990],
  tokyo: ["Asia/Tokyo", 540, 900],
};

/** Asks the backend for each drawing, and keeps the last answer until the next one is there. */
class Answers<T> {
  private readonly shown = new Map<string, Asked<T>>();
  private readonly wanted = new Map<string, { key: string; timer: number }>();

  constructor(private readonly onChange: () => void) {}

  get(shape: string, key: string, ask: () => Promise<T>): Asked<T> | undefined {
    const shown = this.shown.get(shape);
    const wanted = this.wanted.get(shape);
    const failed = shown?.error && Date.now() - shown.at > AGAIN_MS;
    if ((shown?.key === key && !failed) || wanted?.key === key) return shown;
    clearTimeout(wanted?.timer);
    const run = async () => {
      let answer: Asked<T>;
      try {
        answer = { key, data: await ask(), error: "", at: Date.now() };
      } catch (error) {
        answer = { key, data: null, error: (error as Error).message, at: Date.now() };
      }
      if (this.wanted.get(shape)?.key !== key) return; // something else is asked for by now
      this.wanted.delete(shape);
      this.shown.set(shape, answer);
      this.onChange();
    };
    this.wanted.set(shape, { key, timer: window.setTimeout(run, shown ? WAIT_MS : 0) });
    return shown;
  }

  stop() {
    this.wanted.forEach(({ timer }) => clearTimeout(timer));
    this.wanted.clear();
  }
}

export class Volumes {
  private readonly sums: Answers<{ until: number; sums: VolumeSums }>;
  private readonly profiles: Answers<VolumeProfile>;
  private readonly daily: Answers<DayProfile[]>;
  private known: Days & { from: unknown[] } = { data: [], error: "", from: [] };
  private readonly averages = new Map<string, { key: string; average: Average }>();

  constructor(
    private readonly feed: Feed,
    onChange: () => void,
  ) {
    this.sums = new Answers(onChange);
    this.profiles = new Answers(onChange);
    this.daily = new Answers(onChange);
  }

  stop() {
    this.sums.stop();
    this.profiles.stop();
    this.daily.stop();
  }

  average(shape: Shape): Average {
    const { bars, older, symbol, timeframe } = this.feed;
    const [first, newest] = [bars[0], bars.at(-1)];
    const source = String(settingOf(shape, "source").value);
    const priceOf = SOURCES[source]!;
    const index = this.feed.indexOf(shape.points[0]!.time);
    const own = bars[index];
    const nothing = { index, start: own ? priceOf(own.bar) : null, values: [], error: "" };
    if (!first || !newest || index >= bars.length) return nothing;
    if (!this.feed.hasVolume) return { ...nothing, error: `${symbol} has no volume` };

    // The candle that the anchor is in counts as a whole.
    const anchor = own ? own.bar[0] : shape.points[0]!.time;
    let from = Math.max(0, index);
    let before: { until: number; sums: VolumeSums } | undefined;
    if (!own || older.some((o) => o.until > anchor)) {
      const until = Math.max(anchor, first.bar[0]);
      const answer = this.sums.get(shape.key, `${anchor} ${until} ${source}`, async () => ({
        until,
        sums: await api.volumeSums(symbol, timeframe, anchor, until, source),
      }));
      // An answer for another anchor would be a wrong line.
      if (!answer?.key.startsWith(`${anchor} `) || !answer.key.endsWith(` ${source}`)) return nothing;
      if (!answer.data) return { ...nothing, error: answer.error };
      before = answer.data;
      from = Math.max(0, this.feed.indexOf(before.until));
    }

    const key = [anchor, source, before?.until, from, first.bar[0], bars.length, newest.bar.join()].join();
    const known = this.averages.get(shape.key);
    if (known?.key === key) return known.average;
    let { volume, money, squares } = before?.sums ?? { volume: 0, money: 0, squares: 0 };
    const values: Value[] = [];
    for (let i = from; i < bars.length; i++) {
      const { bar } = bars[i]!;
      const price = priceOf(bar);
      let traded = bar[5] ?? 0;
      // The newest change of source is first, so the last one that fits is the right one.
      for (const { until, factor } of before?.sums.factors ?? []) if (bar[0] < until) traded = (bar[5] ?? 0) * factor;
      volume += traded;
      money += price * traded;
      squares += price * price * traded;
      if (!volume) continue;
      const average = money / volume;
      values.push({ index: i, average, deviation: Math.sqrt(Math.max(0, squares / volume - average * average)) });
    }
    const average = { ...nothing, values };
    this.averages.set(shape.key, { key, average });
    return average;
  }

  /** `ticks` is how many of them make a row of the wanted height. */
  profile(shape: Shape, ticks: number): Profile {
    const { feed } = this;
    const [a, b] = shape.points.map((p) => feed.indexOf(p.time)).toSorted((x, y) => x - y) as [number, number];
    if (!feed.bars.length || a >= feed.bars.length) return { data: null, error: "" };
    // Both candles belong to it as a whole. The end is where the next one starts, or now.
    const start = feed.timeAt(a);
    const end = b + 1 < feed.bars.length ? feed.timeAt(b + 1) : null;
    const query = this.queryOf(shape, ticks);
    const key = [start, end ?? `now ${Math.floor(Date.now() / NEWEST_MS)}`, ...Object.values(query)].join();
    const answer = this.profiles.get(shape.key, key, () => api.volumeProfile(feed.symbol, start, end, query));
    return { data: answer?.data ?? null, error: answer?.error ?? "" };
  }

  days(shape: Shape, ticks: number): Days {
    const { symbol, bars } = this.feed;
    if (!bars.length) return { data: [], error: "" };
    const query = this.queryOf(shape, ticks);
    const days = Number(settingOf(shape, "days").value);
    const ask = (newest: boolean, count: number, each: number) =>
      this.daily.get(`${shape.key} ${newest}`, [count, Math.floor(Date.now() / each), ...Object.values(query)].join(), () =>
        api.volumeDays(symbol, count, newest, query),
      );
    const past = days > 1 ? ask(false, days - 1, PAST_MS) : undefined;
    const newest = ask(true, 1, NEWEST_MS);
    if (this.known.from[0] === past && this.known.from[1] === newest) return this.known;
    const today = newest?.data ?? [];
    // After 17:00 in New York the last answer about the days before still lacks one.
    const before = (past?.data ?? []).filter((d) => d.start !== today[0]?.start);
    this.known = { data: [...before, ...today], error: newest?.error || past?.error || "", from: [past, newest] };
    return this.known;
  }

  private queryOf(shape: Shape, ticks: number) {
    const set = (id: string) => settingOf(shape, id);
    const value = (id: string) => Number(set(id).value);
    const is = (id: string) => Boolean(set(id).on);
    const byZoom = set("layout").value === "zoom";
    const two = set("smoothBy").value === "two";
    const minutes = (id: string) => String(set(id).value).split(":").reduce((sum, part) => sum * 60 + Number(part), 0);
    const [zone, opens, closes] =
      set("hours").value === "own" ? [this.feed.timezone, minutes("from"), minutes("to")] : (HOURS[String(set("hours").value)] ?? ["", 0, 1440]);
    return {
      layout: byZoom ? "least" : String(set("layout").value),
      size: byZoom ? ticks : value("size"),
      share: value("share"),
      grouped: is("grouped"),
      developing: is("developingPoc") || is("developingArea") || is("developingVwap") || is("shift"),
      touched: ["pocExtend", "areaExtend", "vwapExtend"].some((id) => set(id).value === "touch"),
      smooth_high: value(two ? "smoothHigh" : "smooth"),
      smooth_low: value(two ? "smoothLow" : "smooth"),
      ...((is("peaks") || is("valleys")) && { sensitivity: value("sensitivity") }),
      zone,
      opens,
      closes,
    };
  }
}
