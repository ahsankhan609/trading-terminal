/**
 * The four trading sessions of the currency market, by their usual hours on a weekday of each city.
 * Holidays are not counted. The market as a whole is closed from Friday 17:00 to Sunday 17:00 in
 * New York.
 */
const SESSIONS = [
  { name: "Sydney", zone: "Australia/Sydney", opens: 7, closes: 16 },
  { name: "Tokyo", zone: "Asia/Tokyo", opens: 9, closes: 18 },
  { name: "London", zone: "Europe/London", opens: 8, closes: 17 },
  { name: "New York", zone: "America/New_York", opens: 8, closes: 17 },
];

const formats = new Map<string, Intl.DateTimeFormat>();

/** The weekday (0 is Sunday) and the hour in a city. */
function local(at: number, zone: string) {
  let format = formats.get(zone);
  if (!format) {
    format = new Intl.DateTimeFormat("en-US", { timeZone: zone, weekday: "short", hour: "2-digit", hourCycle: "h23" });
    formats.set(zone, format);
  }
  const parts = format.formatToParts(at);
  const get = (type: string) => parts.find((p) => p.type === type)!.value;
  return { day: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(get("weekday")), hour: Number(get("hour")) };
}

function weekend(at: number) {
  const { day, hour } = local(at, "America/New_York");
  return day === 6 || (day === 5 && hour >= 17) || (day === 0 && hour < 17);
}

function isOpen(at: number, { zone, opens, closes }: (typeof SESSIONS)[number]) {
  const { day, hour } = local(at, zone);
  return day >= 1 && day <= 5 && hour >= opens && hour < closes && !weekend(at);
}

const STEP = 15 * 60_000; // every change falls on a quarter of an hour
const FAR = 4 * 24 * 3600_000; // longer than a weekend

export type Session = { name: string; open: boolean; /** When that changes. */ until: number };

export function sessionsAt(now: number): Session[] {
  return SESSIONS.map((session) => {
    const open = isOpen(now, session);
    let until = Math.floor(now / STEP) * STEP + STEP;
    while (until - now < FAR && isOpen(until, session) === open) until += STEP;
    return { name: session.name, open, until };
  });
}
