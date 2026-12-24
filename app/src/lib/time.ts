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
