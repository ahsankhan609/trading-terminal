import type { Bar, Timeframe } from "@/lib/api";

export const TIMEFRAMES: { id: Timeframe; label: string; seconds: number }[] = [
  { id: "1m", label: "1m", seconds: 60 },
  { id: "2m", label: "2m", seconds: 120 },
  { id: "3m", label: "3m", seconds: 180 },
  { id: "5m", label: "5m", seconds: 300 },
  { id: "10m", label: "10m", seconds: 600 },
  { id: "15m", label: "15m", seconds: 900 },
  { id: "30m", label: "30m", seconds: 1800 },
  { id: "45m", label: "45m", seconds: 2700 },
  { id: "1h", label: "1h", seconds: 3600 },
  { id: "2h", label: "2h", seconds: 2 * 3600 },
  { id: "3h", label: "3h", seconds: 3 * 3600 },
  { id: "4h", label: "4h", seconds: 4 * 3600 },
  { id: "6h", label: "6h", seconds: 6 * 3600 },
  { id: "12h", label: "12h", seconds: 12 * 3600 },
  { id: "1d", label: "1D", seconds: 86400 },
  { id: "1w", label: "1W", seconds: 7 * 86400 },
  { id: "1mo", label: "1M", seconds: 31 * 86400 },
  { id: "3mo", label: "3M", seconds: 92 * 86400 },
  { id: "6mo", label: "6M", seconds: 184 * 86400 },
  { id: "12mo", label: "12M", seconds: 366 * 86400 },
];

export const secondsOf = (timeframe: Timeframe) => TIMEFRAMES.find((t) => t.id === timeframe)!.seconds;

/** How many months a candle has, or 0 when it is measured in time. */
const monthsOf = (timeframe: Timeframe) => (timeframe.endsWith("mo") ? parseInt(timeframe) : 0);

const UNITS: [RegExp, { seconds?: number; months?: number }][] = [
  [/^(m|min|mins|minute|minutes)$/i, { seconds: 60 }],
  [/^(h|hr|hrs|hour|hours)$/i, { seconds: 3600 }],
  [/^(d|day|days)$/i, { seconds: 86400 }],
  [/^(w|wk|week|weeks)$/i, { seconds: 7 * 86400 }],
  [/^(mo|mon|month|months)$/i, { months: 1 }],
  [/^(y|yr|year|years)$/i, { months: 12 }],
];

/**
 * The timeframes that a search means, the best one first. A number alone is in minutes, "1m" is a minute and
 * "1M" a month. A number alone also finds the labels that start with it.
 */
export function findTimeframes(query: string) {
  if (!query.trim()) return TIMEFRAMES;
  const [, digits = "", word = ""] = /^\s*(\d*)\s*([a-z]*)\s*$/i.exec(query) ?? [];
  if (!digits && !word) return [];
  const count = digits ? Number(digits) : 1;
  const unit = word === "M" ? { months: 1 } : word ? UNITS.find(([names]) => names.test(word))?.[1] : { seconds: 60 };
  if (!unit) return [];
  const exact = TIMEFRAMES.filter((t) =>
    unit.months ? monthsOf(t.id) === count * unit.months : !monthsOf(t.id) && t.seconds === count * unit.seconds!,
  );
  const starting = word ? [] : TIMEFRAMES.filter((t) => t.label.startsWith(digits) && !exact.includes(t));
  return [...exact, ...starting];
}

/**
 * Turns the start of a candle into the time written below it. The chart has no time zones: it reads
 * every time as UTC and puts its day, month and year marks there. So the times it gets are moved,
 * to the chosen time zone or, for a day and longer, to the date of the trading day.
 */
export function clockFor(timeframe: Timeframe, timezone: string) {
  if (secondsOf(timeframe) >= 86400) {
    // The day opens on the evening before in UTC, so the middle of it has the right date.
    return (time: number) => Math.floor((time + 43200) / 86400) * 86400;
  }
  const format = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
  });
  const offsets = new Map<number, number>(); // clocks only change on a quarter of an hour
  return (time: number) => {
    const quarter = Math.floor(time / 900) * 900;
    let offset = offsets.get(quarter);
    if (offset === undefined) {
      const parts = format.formatToParts(quarter * 1000);
      const part = (type: string) => Number(parts.find((p) => p.type === type)?.value);
      offset = Date.UTC(part("year"), part("month") - 1, part("day"), part("hour"), part("minute")) / 1000 - quarter;
      offsets.set(quarter, offset);
    }
    return time + offset;
  };
}

const newYork = clockFor("1m", "America/New_York");
/** Which trading day a time belongs to, as a number. The broker begins a day at 17:00 in New York. */
export const tradingDay = (time: number) => Math.floor((newYork(time) + 7 * 3600) / 86400);

/** The chart needs rising times, but an hour comes twice when the clocks go back. */
export const after = (previous: number | undefined, time: number) =>
  previous !== undefined && time <= previous ? previous + 1 : time;

/** The newest candle with a new price in it, or a new candle, or null when nothing changes. */
export function withPrice(last: Bar, price: number, time: number, seconds: number): Bar | null {
  const [start, open, high, low, close, volume] = last;
  if (time < start) return null;
  if (time < start + seconds) {
    if (price === close) return null;
    return [start, open, Math.max(high, price), Math.min(low, price), price, volume];
  }
  // Longer candles start on the broker's clock, so those wait for the database.
  if (seconds > 3600) return null;
  // Counted from the last candle: 45 minutes on the broker's clock do not fit the hours of UTC.
  return [start + Math.floor((time - start) / seconds) * seconds, price, price, price, price, null];
}

/**
 * Joins the newest candles from the database with the ones on screen. Null when there is a hole
 * between them, for example after the laptop has slept.
 */
export function join(shown: Bar[], fresh: Bar[]): Bar[] | null {
  const start = fresh[0]?.[0];
  const end = fresh.at(-1);
  if (start === undefined || !end) return shown;
  if ((shown.at(-1)?.[0] ?? start) < start) return null;
  const live = shown.find((b) => b[0] === end[0]);
  // Prices from the last few seconds are not in the database yet.
  if (live) fresh = [...fresh.slice(0, -1), [end[0], end[1], Math.max(end[2], live[2]), Math.min(end[3], live[3]), end[4], end[5]]];
  return [...shown.filter((b) => b[0] < start), ...fresh, ...shown.filter((b) => b[0] > end[0])];
}
