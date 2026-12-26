import { isTauri } from "@tauri-apps/api/core";
import type { Which } from "@/lib/instrument";
import type { Asked } from "@/lib/news";
import { SCREENS, type ScreenId } from "@/lib/screens";

/** What an address of the web app shows. pages.py lists the same ones. */
export type Page =
  | { kind: "main"; screen: ScreenId; part: string }
  | { kind: "chart"; symbol: string | null }
  | { kind: "instrument"; which: Which | null }
  | { kind: "news"; asked: Asked | null };

const coded = (text: string) => text.split("/").map(encodeURIComponent).join("/");

/** A share of the broker can have the name of something in the watchlist, such as GOLD. */
export const chartPath = (symbol: string) => `/chart/${encodeURIComponent(symbol)}`;
export const instrumentPath = ({ symbol, watched }: Which) => `/instrument/${encodeURIComponent(symbol)}${watched ? "" : "?broker"}`;
export const newsPath = ({ id, symbol }: Asked) => `/news/${id ?? "latest"}${symbol ? `?about=${encodeURIComponent(symbol)}` : ""}`;
export const screenPath = (screen: ScreenId, part = "") => (screen === "markets" ? "/" : `/${screen}${part && `/${coded(part)}`}`);

function decoded(text: string) {
  try {
    return decodeURIComponent(text);
  } catch {
    return text; // typed by hand, with a lonely %
  }
}

export function pageOf({ pathname, search }: Pick<Location, "pathname" | "search">): Page {
  const [first = "", ...rest] = pathname.split("/").filter(Boolean).map(decoded);
  const given = new URLSearchParams(search);
  // The windows of the desktop app, and links from before there were addresses.
  if (given.has("charts") || first === "chart") return { kind: "chart", symbol: rest[0] ?? null };
  if (given.has("instrument") || first === "instrument") {
    return { kind: "instrument", which: rest[0] ? { symbol: rest[0], watched: !given.has("broker") } : null };
  }
  if (first === "news" && rest[0]) return { kind: "news", asked: { id: Number(rest[0]) || null, symbol: given.get("about") ?? "" } };
  if (given.has("news")) return { kind: "news", asked: null };
  const screen = SCREENS.find((s) => s.id === first)?.id ?? "markets";
  return { kind: "main", screen, part: rest.join("/") };
}

/** Writes the address of what is on screen. The desktop app has none. */
export function show(path: string, how: "push" | "replace" = "push") {
  if (isTauri() || path === location.pathname + location.search) return;
  history[how === "push" ? "pushState" : "replaceState"](null, "", path);
}

/** Runs after Back and Forward. Returns how to stop it. */
export function onBack(run: (page: Page) => void) {
  const changed = () => run(pageOf(location));
  window.addEventListener("popstate", changed);
  return () => window.removeEventListener("popstate", changed);
}

/** Brings the browser tab with this name to the front, or opens it. One that is there keeps its state:
 *  it was already asked through the storage of the browser. */
export function openTab(name: "charts" | "instrument" | "news", path: string) {
  const tab = window.open("", name);
  if (!tab) throw new Error("The browser did not allow a new tab. Allow pop-ups for this page, and try again.");
  let there = false;
  try {
    there = pageOf(tab.location).kind === pageOf(new URL(path, location.origin)).kind && tab.location.href !== "about:blank";
  } catch {
    // It shows another website now.
  }
  if (!there) tab.location.href = path;
  tab.focus();
}
