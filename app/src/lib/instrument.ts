import { useEffect, useState } from "react";
import type { Bar, InstrumentCard } from "@/lib/api";
import { api } from "@/lib/api";
import { formatPrice } from "@/lib/quotes";

/** `watched` is false for an instrument of IC Markets by its name there: its GOLD is a share. */
export type Which = { symbol: string; watched: boolean };

const ASKED = "instrument:open";
const AGAIN = 2000; // milliseconds between two prices

/** Asks the instrument window for an instrument. It may still have to open. */
export const askForInstrument = (which: Which) => localStorage.setItem(ASKED, JSON.stringify({ ...which, at: Date.now() }));

export function askedInstrument(): Which | null {
  try {
    const { symbol, watched } = JSON.parse(localStorage.getItem(ASKED) ?? "null") as Which;
    return { symbol, watched };
  } catch {
    return null;
  }
}

export function onAskedInstrument(run: () => void) {
  const changed = (event: StorageEvent) => event.key === ASKED && run();
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

/** The price and the figures of today, renewed while the window can be seen. */
export function useCard({ symbol, watched }: Which) {
  const [card, setCard] = useState<InstrumentCard | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let stale = false;
    let timer: number;
    async function load() {
      if (!document.hidden) {
        try {
          const found = await api.instrumentCard({ symbol, watched });
          if (stale) return;
          setCard(found);
          setError("");
        } catch (e) {
          if (stale) return;
          setError((e as Error).message);
        }
      }
      timer = window.setTimeout(load, AGAIN);
    }
    void load();
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [symbol, watched]);
  return { card, error };
}

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });
export const short = (value: number) => compact.format(value);

type Decimals = Pick<InstrumentCard, "price_decimals">;
export const priceText = (value: number | null, card: Decimals) => (value === null ? "–" : formatPrice(value, card));

/** Where a price stands between the lowest and the highest one, from 0 to 1. */
export const placeIn = (value: number, low: number, high: number) => (high > low ? Math.min(1, Math.max(0, (value - low) / (high - low))) : 0.5);

export const closesOf = (bars: Bar[]) => bars.map((bar) => bar[4]);
