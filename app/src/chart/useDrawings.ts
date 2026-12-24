import { useState } from "react";
import type { Shape } from "@/chart/tools";

const saved = (symbol: string) => `drawings:${symbol}`;

function read(symbol: string): Shape[] {
  try {
    return JSON.parse(localStorage.getItem(saved(symbol)) ?? "[]") as Shape[];
  } catch {
    return [];
  }
}

/** The drawings of one instrument. They are saved with every change, and changes can be undone. */
export function useDrawings(symbol: string) {
  const [{ now, past }, setAll] = useState(() => ({ now: read(symbol), past: [] as Shape[][] }));
  function store(next: Shape[], before: Shape[][]) {
    localStorage.setItem(saved(symbol), JSON.stringify(next));
    setAll({ now: next, past: before });
  }
  const last = past.at(-1);
  return {
    shapes: now,
    change: (next: Shape[]) => store(next, [...past.slice(-49), now]),
    undo: last && (() => store(last, past.slice(0, -1))),
  };
}
