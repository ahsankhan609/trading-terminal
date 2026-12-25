import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import type { Headline } from "@/lib/api";
import { cn } from "@/lib/utils";

export const CLEAR = 0.2; // less than this says nothing

/** What the news means for one instrument, from −1 to +1. */
export const moodOf = (item: Headline, symbol: string) => item.moods[item.symbols.indexOf(symbol)] ?? null;

const toneOf = (mood: number | null) =>
  mood === null || Math.abs(mood) < CLEAR ? "" : mood > 0 ? "text-positive" : "text-destructive";

export const signed = (mood: number) => `${mood > 0 ? "+" : mood < 0 ? "−" : ""}${Math.abs(mood).toFixed(2)}`;

/** An arrow for a clear effect, a dash for none, and dots while it is not rated. */
function Mark({ mood }: { mood: number | null }) {
  if (mood === null) return <span role="img" aria-label="Not rated yet" className="text-muted-foreground">…</span>;
  if (!toneOf(mood)) return <span role="img" aria-label="No clear effect" className="text-muted-foreground">–</span>;
  return (
    <span role="img" aria-label={mood > 0 ? "Good for the price" : "Bad for the price"} className={toneOf(mood)}>
      {mood > 0 ? "▲" : "▼"}
    </span>
  );
}

type About = {
  item: Headline;
  /** Without it, the sentiment of the item itself. */
  symbol?: string;
};

const ratingOf = ({ item, symbol }: About) => (symbol ? moodOf(item, symbol) : item.sentiment);

/** The mark with its explanation. */
export function Mood(about: About) {
  return <Explained {...about}><Mark mood={ratingOf(about)} /></Explained>;
}

/** The instrument in the colour of its sentiment, with the number if there is room. */
export function MoodSymbol({ item, symbol, number }: { item: Headline; symbol: string; number?: boolean }) {
  const mood = moodOf(item, symbol);
  return (
    <Explained item={item} symbol={symbol}>
      <span className={toneOf(mood)}>
        {symbol} <Mark mood={mood} />
      </span>
      {number && mood !== null && ` ${signed(mood)}`}
    </Explained>
  );
}

/** A comment that is not from the whole article is marked. */
function Read({ source }: { source: Headline["comment_source"] }) {
  if (source === "article") return <>From the whole article.</>;
  return <span className="text-primary">{source === "summary" ? "Only a short summary was read." : "Only the headline was read."}</span>;
}

const WIDTH = 420;
const GAP = 6;
const EDGE = 8; // kept free at the edge of the window

/** Shows why the news moves the price while the mouse is on it. */
function Explained({ item, symbol, children }: About & { children: ReactNode }) {
  const [anchor, setAnchor] = useState<DOMRect | null>(null);
  return (
    <span
      className="cursor-help whitespace-nowrap"
      onPointerEnter={(e) => setAnchor(e.currentTarget.getBoundingClientRect())}
      onPointerLeave={() => setAnchor(null)}
      onPointerDown={() => setAnchor(null)}
      onWheel={() => setAnchor(null)}
    >
      {children}
      {anchor && createPortal(<Tip item={item} symbol={symbol} anchor={anchor} />, document.body)}
    </span>
  );
}

function Tip({ item, symbol, anchor }: About & { anchor: DOMRect }) {
  const box = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState<number | null>(null);
  const mood = ratingOf({ item, symbol });
  const own = symbol ? item.comments[item.symbols.indexOf(symbol)] : null;

  useLayoutEffect(() => {
    const height = box.current!.offsetHeight;
    const below = anchor.bottom + GAP;
    const fits = below + height <= window.innerHeight - EDGE;
    setTop(Math.max(EDGE, fits ? below : anchor.top - GAP - height));
  }, [anchor, item]);

  const width = Math.min(WIDTH, window.innerWidth - 2 * EDGE);
  return (
    <div
      ref={box}
      role="tooltip"
      style={{
        width,
        top: top ?? 0,
        left: Math.max(EDGE, Math.min(anchor.left, window.innerWidth - width - EDGE)),
        visibility: top === null ? "hidden" : "visible",
      }}
      className="pointer-events-none fixed z-50 border bg-card p-3 text-left font-normal whitespace-normal text-foreground shadow-lg shadow-black"
    >
      <p className="text-muted-foreground">
        {symbol ?? "Sentiment"} <Mark mood={mood} /> {mood !== null && signed(mood)}
      </p>
      {own && <p lang="ur" dir="rtl" className="mt-2 font-urdu font-semibold">{own}</p>}
      {item.comment && <p lang="ur" dir="rtl" className={cn("mt-2 font-urdu", own && "border-t pt-2")}>{item.comment}</p>}
      <p className="mt-2 text-sm text-muted-foreground">
        {item.comment
          ? <><Read source={item.comment_source} /> Written by an AI model. It can be wrong.</>
          : mood === null
            ? "Not rated yet. This follows by itself."
            : toneOf(mood)
              ? "No comment yet."
              : "Rated: no clear effect on the price."}
      </p>
    </div>
  );
}
