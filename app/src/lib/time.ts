export const systemTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone;

export const timezones = [...new Set(["UTC", systemTimezone, ...Intl.supportedValuesOf("timeZone")])].sort();

export function formatClock(date: Date, timezone: string) {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: timezone,
    weekday: "short",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

export function formatTime(iso: string, timezone: string, seconds = false) {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: timezone,
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: seconds ? "2-digit" : undefined,
  }).format(new Date(iso));
}

/**
 * The trading day of a daily or weekly candle. It opens at the market's midnight, which is the
 * evening before in UTC, so the middle of the day is what names it.
 */
export function formatDay(iso: string) {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "2-digit", month: "short", year: "numeric" }).format(
    new Date(Date.parse(iso) + 12 * 3600_000),
  );
}
