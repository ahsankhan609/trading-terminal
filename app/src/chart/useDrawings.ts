import { useEffect, useSyncExternalStore } from "react";
import { isShown, startOf, upgraded } from "@/chart/settings";
import type { Shape, Tool } from "@/chart/tools";
import { api, type DrawingTemplate, type Timeframe } from "@/lib/api";

type Drawings = { now: Shape[]; past: Shape[][] };

/**
 * This window's own copy is there at once, and keeps what the database does not have yet. Without
 * the mark "in the database" it is sent there, also when the app was closed before that.
 */
const PREFIX = "drawings:";
const inDatabase = (symbol: string) => `drawings-saved:${symbol}`;
const WAIT_MS = 500; // a colour that is being chosen changes many times
const AGAIN_MS = 10_000;

const all = new Map<string, Drawings>();
const asked = new Set<string>();
const timers = new Map<string, number>();
const listeners = new Set<() => void>();
const changed = () => listeners.forEach((listener) => listener());

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function read(symbol: string): Drawings {
  let found = all.get(symbol);
  if (!found) {
    let now: Shape[] = [];
    try {
      now = (JSON.parse(localStorage.getItem(PREFIX + symbol) ?? "[]") as Shape[]).map(upgraded);
    } catch {
      // Unreadable, so it starts without any.
    }
    found = { now, past: [] };
    all.set(symbol, found);
  }
  return found;
}

function store(symbol: string, now: Shape[], past: Shape[][]) {
  localStorage.setItem(PREFIX + symbol, JSON.stringify(now));
  localStorage.removeItem(inDatabase(symbol));
  all.set(symbol, { now, past });
  changed();
  send(symbol, WAIT_MS);
}

function send(symbol: string, wait: number) {
  clearTimeout(timers.get(symbol));
  timers.set(symbol, window.setTimeout(() => void save(symbol), wait));
}

/** The windows of the app take turns, so that an older copy never comes after a newer one. */
function save(symbol: string) {
  return navigator.locks.request(PREFIX + symbol, async () => {
    const text = localStorage.getItem(PREFIX + symbol);
    if (text === null || localStorage.getItem(inDatabase(symbol))) return;
    try {
      await api.saveDrawings(symbol, (JSON.parse(text) as Shape[]).map(upgraded));
      if (localStorage.getItem(PREFIX + symbol) === text) localStorage.setItem(inDatabase(symbol), "yes");
    } catch {
      send(symbol, AGAIN_MS);
    }
  });
}

/**
 * Sends what the database does not have yet, such as the drawings from before it kept them,
 * also what another window has not sent yet. True when it has all of them.
 */
export async function saveDrawings() {
  const symbols = Object.keys(localStorage).filter((key) => key.startsWith(PREFIX)).map((key) => key.slice(PREFIX.length));
  await Promise.all(symbols.map(save));
  return symbols.every((symbol) => localStorage.getItem(inDatabase(symbol)) !== null);
}

/** The database can know more: after a backup was brought back, or on a new laptop. */
async function load(symbol: string) {
  if (asked.has(symbol)) return;
  asked.add(symbol);
  try {
    const shapes = await api.drawings(symbol);
    const [own, saved] = [localStorage.getItem(PREFIX + symbol), localStorage.getItem(inDatabase(symbol))];
    if (own !== null && (!saved || !shapes)) {
      localStorage.removeItem(inDatabase(symbol));
      return void save(symbol);
    }
    if (!shapes || JSON.stringify(shapes) === own) return;
    localStorage.setItem(PREFIX + symbol, JSON.stringify(shapes));
    localStorage.setItem(inDatabase(symbol), "yes");
    all.set(symbol, { now: shapes.map(upgraded), past: [] });
    changed();
  } catch {
    asked.delete(symbol);
    window.setTimeout(() => void load(symbol), AGAIN_MS);
  }
}

/**
 * The drawings of one instrument, the same in all its charts. They are saved with every change,
 * and changes can be undone.
 */
export function useDrawings(symbol: string) {
  const { now, past } = useSyncExternalStore(subscribe, () => read(symbol));
  useEffect(() => void load(symbol), [symbol]);
  const last = past.at(-1);
  return {
    shapes: now,
    change: (next: Shape[]) => store(symbol, next, [...past.slice(-49), now]),
    undo: last && (() => store(symbol, last, past.slice(0, -1))),
  };
}

// ---------------------------------------------------------------- templates
let templates: DrawingTemplate[] | null = null;

async function loadTemplates() {
  templates = await api.drawingTemplates();
  changed();
}

/** The looks that the user saved. */
export function useTemplates() {
  const known = useSyncExternalStore(subscribe, () => templates);
  useEffect(() => {
    if (templates) return;
    let timer = 0;
    const load = () => void loadTemplates().catch(() => (timer = window.setTimeout(load, AGAIN_MS)));
    load();
    return () => clearTimeout(timer);
  }, []);
  return {
    templates: known ?? [],
    save: (template: DrawingTemplate) => api.saveDrawingTemplate(template).then(loadTemplates),
    remove: ({ tool, name }: DrawingTemplate) => api.deleteDrawingTemplate(tool, name).then(loadTemplates),
  };
}

/** What a new drawing looks like: the user's own standard, or else ours. */
export function lookOf(tool: Tool, timeframe?: Timeframe): Pick<Shape, "settings" | "frames"> {
  const own = templates?.find((t) => t.tool === tool && !t.name)?.content;
  // One that is not on this timeframe would disappear while it is drawn.
  const frames = own?.frames && (!timeframe || isShown(own, timeframe)) ? own.frames : undefined;
  return { settings: { ...startOf(tool), ...own?.settings }, ...(frames && { frames }) };
}
