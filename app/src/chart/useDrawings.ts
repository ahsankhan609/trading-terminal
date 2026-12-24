import { useSyncExternalStore } from "react";
import type { Shape } from "@/chart/tools";

type Drawings = { now: Shape[]; past: Shape[][] };

const saved = (symbol: string) => `drawings:${symbol}`;
const all = new Map<string, Drawings>();
const listeners = new Set<() => void>();

function read(symbol: string): Drawings {
  let found = all.get(symbol);
  if (!found) {
    let now: Shape[] = [];
    try {
      now = JSON.parse(localStorage.getItem(saved(symbol)) ?? "[]") as Shape[];
    } catch {
      // Unreadable, so it starts without any.
    }
    found = { now, past: [] };
    all.set(symbol, found);
  }
  return found;
}

function store(symbol: string, now: Shape[], past: Shape[][]) {
  localStorage.setItem(saved(symbol), JSON.stringify(now));
  all.set(symbol, { now, past });
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * The drawings of one instrument, the same in all its charts. They are saved with every change,
 * and changes can be undone.
 */
export function useDrawings(symbol: string) {
  const { now, past } = useSyncExternalStore(subscribe, () => read(symbol));
  const last = past.at(-1);
  return {
    shapes: now,
    change: (next: Shape[]) => store(symbol, next, [...past.slice(-49), now]),
    undo: last && (() => store(symbol, last, past.slice(0, -1))),
  };
}
