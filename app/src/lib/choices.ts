import { api } from "@/lib/api";

/**
 * Open charts, their indicators and other choices of the pages are kept in the browser, where they are there at once.
 * This keeps a copy in the database, so that they are in the backups, and another browser shows the same.
 */
const NAMES = new Set([
  "last-instrument", "chart-favourites", "prediction-goal", "explain-language", "news-language", "charts:tabs", "charts:page", "indicators", "drawing-bar", "chart-news", "chart-events", "chart-predictions", "news:scope", "news:moves", "news:seen", "sentiment:scope",
  "related-news-open", "translate-to", "calendar:impacts", "macro:report-symbols", "price-history-open",
]);
const GROUPS = ["indicators:"];
const SEEN = "choices:at"; // the newest change in the database that this browser knows
const EVERY = 3000;
const LATEST = 1500; // the pages do not wait longer for them

const ours = (key: string) => NAMES.has(key) || GROUPS.some((g) => key.startsWith(g));
const kept = () => Object.fromEntries(Object.entries({ ...localStorage } as Record<string, string>).filter(([key]) => ours(key)));

let sent: Record<string, string> | null = null; // what the database has. Null until it has answered
let loading = false;

/** Takes over what another browser has changed. True when something is different now. */
async function load() {
  const { at, values } = await api.choices();
  const newer = at !== null && at > (localStorage.getItem(SEEN) ?? "");
  let changed = false;
  if (newer) {
    for (const [key, value] of Object.entries(values)) {
      if (!ours(key) || localStorage.getItem(key) === value) continue;
      localStorage.setItem(key, value);
      changed = true;
    }
    localStorage.setItem(SEEN, at);
  }
  sent = values;
  return changed;
}

async function save() {
  if (loading || document.hidden) return;
  loading = true;
  try {
    if (sent === null) {
      if (await load()) location.reload(); // the page was drawn without them
      return;
    }
    const before = sent;
    const values = Object.fromEntries(Object.entries(kept()).filter(([key, value]) => before[key] !== value));
    if (Object.keys(values).length === 0) return;
    const at = await api.saveChoices(values);
    sent = { ...before, ...values };
    if (at > (localStorage.getItem(SEEN) ?? "")) localStorage.setItem(SEEN, at);
  } catch {
    // The database is not there at this moment. It is tried again.
  } finally {
    loading = false;
  }
}

/** The next page takes over what is in the database: a backup was brought back. */
export function forgetChoices() {
  loading = true; // nothing of this page is saved any more
  localStorage.removeItem(SEEN);
}

/** Before the first page is drawn. Without an answer it is drawn with what this browser has. */
export async function startChoices() {
  loading = true;
  const first = load().then(() => undefined, () => undefined).finally(() => (loading = false));
  await Promise.race([first, new Promise((done) => setTimeout(done, LATEST))]);
  window.setInterval(() => void save(), EVERY);
}
