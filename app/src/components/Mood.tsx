import type { Headline } from "@/lib/api";
import { cn } from "@/lib/utils";

export const CLEAR = 0.2; // less than this says nothing

/** What the news means for one instrument, from −1 to +1. */
export const moodOf = (item: Headline, symbol: string) => item.moods[item.symbols.indexOf(symbol)] ?? null;

const toneOf = (mood: number | null) =>
  mood === null || Math.abs(mood) < CLEAR ? "" : mood > 0 ? "text-positive" : "text-destructive";

export const signed = (mood: number) => `${mood > 0 ? "+" : mood < 0 ? "−" : ""}${Math.abs(mood).toFixed(2)}`;

/** An arrow up or down, or nothing when the effect is not clear. */
export function Mood({ mood }: { mood: number | null }) {
  const tone = toneOf(mood);
  if (mood === null || !tone) return null;
  return (
    <span role="img" aria-label={mood > 0 ? "Good for the price" : "Bad for the price"} title={`Sentiment ${signed(mood)}`} className={tone}>
      {mood > 0 ? "▲" : "▼"}
    </span>
  );
}

/** The instrument in the colour of its sentiment. */
export function MoodSymbol({ symbol, mood }: { symbol: string; mood: number | null }) {
  return (
    <span className={cn("whitespace-nowrap", toneOf(mood))}>
      {symbol}
      {toneOf(mood) && <> <Mood mood={mood} /></>}
    </span>
  );
}
