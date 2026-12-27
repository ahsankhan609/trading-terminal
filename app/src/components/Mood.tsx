import type { ReactNode } from "react";
import { Hint } from "@/components/Hint";
import type { Headline } from "@/lib/api";
import { CLEAR, EVENT, eventOf, meaningOf, newsLanguage } from "@/lib/meaning";
import { modelName } from "@/lib/models";
import { cn, mixed } from "@/lib/utils";

const READ = { article: "the whole article", summary: "a short summary", headline: "only the headline" };
const OLD = 2 * 86_400_000; // as in comments.py

/** It gets a comment only when somebody opens it. */
export const isOld = (item: Headline) => Date.now() - Date.parse(item.published_at) > OLD;
export const hasEffect = (item: Headline) =>
  item.urgent || (item.symbols.length ? item.moods : [item.sentiment]).some((mood) => mood !== null && Math.abs(mood) >= CLEAR);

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

/** The instrument in the colour of its sentiment. */
export function MoodSymbol({ item, symbol }: { item: Headline; symbol: string }) {
  const mood = moodOf(item, symbol);
  return (
    <Explained item={item} symbol={symbol}>
      <span className={toneOf(mood)}>
        {symbol} <Mark mood={mood} />
      </span>
    </Explained>
  );
}

/** A comment that is not from the whole article is marked. */
export function Read({ source }: { source: Headline["comment_source"] }) {
  if (source === "article") return <>From the whole article.</>;
  return <span className="text-primary">{source === "summary" ? "Only a short summary was read." : "Only the headline was read."}</span>;
}

/** Shows why the news moves the price while the mouse is on it. */
function Explained({ children, ...about }: About & { children: ReactNode }) {
  return <Hint className="whitespace-nowrap" tip={() => <Tip {...about} />}>{children}</Hint>;
}

function Tip({ item, symbol }: About) {
  const mood = ratingOf({ item, symbol });
  const own = symbol ? item.comments[item.symbols.indexOf(symbol)] : null;
  return (
    <>
      <p className="text-muted-foreground">
        {symbol ?? "Sentiment"} <Mark mood={mood} /> {mood !== null && signed(mood)}
      </p>
      <Meaning item={item} mood={mood} symbol={symbol} />
      {own && <p lang="ur" dir="rtl" className="mt-2 font-urdu font-semibold">{mixed(own)}</p>}
      {item.comment && <p lang="ur" dir="rtl" className={cn("mt-2 font-urdu", own && "border-t pt-2")}>{mixed(item.comment)}</p>}
      <p className="mt-2 text-sm text-muted-foreground">
        {item.comment
          ? <><Read source={item.comment_source} /> <WrittenBy item={item} /></>
          : mood === null
            ? "Not rated yet. This follows by itself."
            : toneOf(mood)
              ? !item.symbols.length ? "News outside your watchlist is explained when you open it." : isOld(item) ? "Older news is explained when you open it." : "No comment yet. This follows by itself."
              : "Rated: no clear effect on the price."}
      </p>
      {item.rating_model && mood !== null && <p className="text-sm text-muted-foreground">Rated by {modelName(item.rating_model)}{item.rated_from && `, from ${READ[item.rated_from]}`}.</p>}
    </>
  );
}

/** The event and the price in one sentence, because bad news can be good for a price. */
function Meaning({ item, mood, symbol }: About & { mood: number | null }) {
  const event = eventOf(item.event_mood);
  const words = meaningOf(item.event_mood, mood, symbol);
  if (!event || !words) return null;
  const urdu = newsLanguage() === "urdu";
  return (
    <>
      <p className="text-muted-foreground">News itself <span className={EVENT[event].tone}>{EVENT[event].name}</span> {signed(item.event_mood!)}</p>
      <p lang={urdu ? "ur" : "en"} dir={urdu ? "rtl" : undefined} className={cn("mt-1", urdu && "font-urdu")}>{urdu ? mixed(words.urdu) : words.english}</p>
    </>
  );
}

/** Which model wrote the comment, and for which website when several tell the same story. */
export function WrittenBy({ item }: { item: Headline }) {
  return (
    <>
      Written by {item.comment_model ? modelName(item.comment_model) : "an AI model"}
      {item.comment_from && ` for the same story at ${item.comment_from}`}. It can be wrong.
    </>
  );
}
