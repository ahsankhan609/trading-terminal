import { useCallback, useEffect, useState } from "react";
import type { Sync } from "@/chart/link";
import type { Study } from "@/chart/studies";
import type { Timeframe } from "@/lib/api";
import { TIMEFRAMES } from "@/lib/bars";

export type Cell = { key: string; symbol: string; timeframe: Timeframe; studies: Study[] };

/** `areas` is a drawing of the layout: the same letter is the same chart. */
export const GRIDS = [
  { id: "1", label: "One chart", count: 1, areas: ["a"], columns: "1fr" },
  { id: "2h", label: "Two, side by side", count: 2, areas: ["ab"], columns: "1fr 1fr" },
  { id: "2v", label: "Two, one above the other", count: 2, areas: ["a", "b"], columns: "1fr" },
  { id: "3", label: "One large and two small", count: 3, areas: ["ab", "ac"], columns: "2fr 1fr" },
  { id: "4", label: "Four, two by two", count: 4, areas: ["ab", "cd"], columns: "1fr 1fr" },
  { id: "1+3", label: "One large and three small", count: 4, areas: ["ab", "ac", "ad"], columns: "2fr 1fr" },
] as const;

export type Grid = (typeof GRIDS)[number]["id"];

export const gridOf = (id: Grid) => GRIDS.find((g) => g.id === id)!;

/** What is saved under a name. */
export type Content = { grid: Grid; cells: Omit<Cell, "key">[]; sync: Sync };

export type Tab = {
  key: string;
  /** Of the saved layout it was opened from or saved as. */
  name?: string;
  grid: Grid;
  /** Charts that no longer fit stay here, and come back in a larger layout. */
  cells: Cell[];
  active: string;
  sync: Sync;
};

const TABS = "charts:tabs";
const ASKED = "charts:open";
const STUDIES = "indicators";
const TIMEFRAME = "chart-timeframe";
const NO_SYNC: Sync = { symbol: false, timeframe: false, crosshair: true, range: false };

export const shownCells = (tab: Tab) => tab.cells.slice(0, gridOf(tab.grid).count);
export const activeCell = (tab: Tab) => shownCells(tab).find((c) => c.key === tab.active) ?? tab.cells[0]!;
export const nameOf = (tab: Tab) => tab.name ?? [...new Set(shownCells(tab).map((c) => c.symbol))].join(", ");

export const contentOf = (tab: Tab): Content => ({
  grid: tab.grid,
  cells: shownCells(tab).map(({ symbol, timeframe, studies }) => ({ symbol, timeframe, studies })),
  sync: tab.sync,
});

/** The indicators this instrument had the last time, or else the ones that were used last. */
function savedStudies(symbol: string): Study[] {
  try {
    const saved = localStorage.getItem(`${STUDIES}:${symbol}`) ?? localStorage.getItem(STUDIES);
    return saved ? (JSON.parse(saved) as Study[]) : [];
  } catch {
    return [];
  }
}

/** The timeframe this instrument was shown in the last time. */
function savedTimeframe(symbol: string): Timeframe {
  const saved = localStorage.getItem(`${TIMEFRAME}:${symbol}`);
  return TIMEFRAMES.find((t) => t.id === saved)?.id ?? "1d";
}

const keepTimeframe = ({ symbol, timeframe }: Cell) => localStorage.setItem(`${TIMEFRAME}:${symbol}`, timeframe);

function newTab(content: Content, name?: string): Tab {
  const cells = content.cells.map((cell) => ({ ...cell, key: crypto.randomUUID() }));
  return { key: crypto.randomUUID(), name, grid: content.grid, sync: content.sync, cells, active: cells[0]!.key };
}

const newChart = (symbol: string) =>
  newTab({ grid: "1", sync: NO_SYNC, cells: [{ symbol, timeframe: savedTimeframe(symbol), studies: savedStudies(symbol) }] });

type State = { tabs: Tab[]; shown: string };

function savedTabs(): State {
  try {
    const { tabs, shown } = JSON.parse(localStorage.getItem(TABS) ?? "") as State;
    const usable = tabs.filter((t) => GRIDS.some((g) => g.id === t.grid) && t.cells.length > 0);
    return { tabs: usable, shown };
  } catch {
    return { tabs: [], shown: "" };
  }
}

/** Asks the chart window for a tab with this instrument. It may still have to open. */
export const askForChart = (symbol: string) => localStorage.setItem(ASKED, symbol);

const add = ({ tabs }: State, tab: Tab): State => ({ tabs: [...tabs, tab], shown: tab.key });

/** The tabs of the chart window, with `first` on top. They are saved with every change. */
export function useTabs(first: string | null) {
  const [state, setState] = useState(savedTabs);
  useEffect(() => localStorage.setItem(TABS, JSON.stringify(state)), [state]);

  const change = useCallback((key: string, make: (tab: Tab) => Tab) => {
    setState((s) => ({ ...s, tabs: s.tabs.map((t) => (t.key === key ? make(t) : t)) }));
  }, []);

  /** Shows the tab that has only this instrument, or a new one. An address typed by hand can have small letters. */
  const openChart = useCallback((symbol: string) => {
    setState((s) => {
      const same = (t: Tab) => t.cells[0]!.symbol.toUpperCase() === symbol.toUpperCase();
      const open = s.tabs.find((t) => t.grid === "1" && !t.name && same(t));
      return open ? { ...s, shown: open.key } : add(s, newChart(symbol));
    });
  }, []);

  useEffect(() => {
    const take = () => {
      const symbol = localStorage.getItem(ASKED);
      if (!symbol) return;
      localStorage.removeItem(ASKED);
      openChart(symbol);
    };
    if (first) openChart(first);
    take();
    window.addEventListener("storage", take); // changes that another window made
    return () => window.removeEventListener("storage", take);
  }, [openChart, first]);

  /** Changes one chart, and the ones that go along with it. */
  const changeCell = useCallback(
    (tab: string, cell: string, next: Partial<Omit<Cell, "key">>) => {
      const { symbol, timeframe, studies } = next;
      change(tab, (t) => {
        if (studies) {
          const to = t.cells.find((c) => c.key === cell)?.symbol;
          for (const key of [`${STUDIES}:${to}`, STUDIES]) localStorage.setItem(key, JSON.stringify(studies));
        }
        const cells = t.cells.map((c) => {
          if (c.key === cell) return { ...c, ...next };
          return {
            ...c,
            ...(symbol && t.sync.symbol && { symbol }),
            ...(timeframe && t.sync.timeframe && { timeframe }),
          };
        });
        if (timeframe) keepTimeframe(cells.find((c) => c.key === cell)!);
        return { ...t, cells };
      });
    },
    [change],
  );

  return {
    tabs: state.tabs,
    shown: state.tabs.find((t) => t.key === state.shown) ?? state.tabs[0],
    changeCell,
    openChart,
    show: useCallback((key: string) => setState((s) => ({ ...s, shown: key })), []),
    activate: useCallback(
      (tab: string, cell: string) => change(tab, (t) => (t.active === cell ? t : { ...t, active: cell })),
      [change],
    ),
    addTab: (symbol: string) => setState((s) => add(s, newChart(symbol))),
    openLayout: (name: string, content: Content) =>
      setState((s) => {
        const open = s.tabs.find((t) => t.name === name);
        return open ? { ...s, shown: open.key } : add(s, newTab(content, name));
      }),
    rename: (key: string, name: string | undefined) => change(key, (t) => ({ ...t, name })),
    /** Removes the name of a deleted layout from its tabs. The charts stay. */
    forget: (name: string) =>
      setState((s) => ({ ...s, tabs: s.tabs.map((t) => (t.name === name ? { ...t, name: undefined } : t)) })),
    close: (key: string) =>
      setState((s) => {
        const at = s.tabs.findIndex((t) => t.key === key);
        if (s.tabs[at]) keepTimeframe(activeCell(s.tabs[at]));
        const tabs = s.tabs.filter((t) => t.key !== key);
        return { tabs, shown: s.shown === key ? (tabs[Math.min(at, tabs.length - 1)]?.key ?? "") : s.shown };
      }),
    /** Puts a tab in the place of another one. */
    move: (key: string, onto: string) =>
      setState((s) => {
        const [from, to] = [key, onto].map((k) => s.tabs.findIndex((t) => t.key === k));
        const moved = s.tabs[from!];
        if (!moved || to! < 0 || from === to) return s;
        const tabs = s.tabs.filter((t) => t !== moved);
        tabs.splice(to!, 0, moved);
        return { ...s, tabs };
      }),
    /** New charts are copies of the active one. */
    setGrid: (key: string, grid: Grid) =>
      change(key, (t) => {
        const copied = activeCell(t);
        const missing = Math.max(0, gridOf(grid).count - t.cells.length);
        const cells = [...t.cells, ...Array.from({ length: missing }, () => ({ ...copied, key: crypto.randomUUID() }))];
        const next = { ...t, grid, cells };
        return { ...next, active: activeCell(next).key };
      }),
    setSync: (key: string, sync: Sync) =>
      change(key, (t) => {
        const { symbol, timeframe } = activeCell(t);
        const cells = t.cells.map((c) => ({
          ...c,
          ...(sync.symbol && { symbol }),
          ...(sync.timeframe && { timeframe }),
        }));
        return { ...t, sync, cells };
      }),
  };
}
