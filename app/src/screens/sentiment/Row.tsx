import { memo, useState } from "react";
import { Hint } from "@/components/Hint";
import { hasEffect, Mood, MoodSymbol, moodOf, signed } from "@/components/Mood";
import { Flash } from "@/components/NewsFeed";
import { api, type Instrument, type Rated, type Story } from "@/lib/api";
import { EVENT, eventOf } from "@/lib/meaning";
import { formatTime } from "@/lib/time";
import { cn, mixed } from "@/lib/utils";
import { Price } from "@/screens/sentiment/Price";

const SHOWN = 4; // instruments of an item before "+3 more"
const CELL = "border-t px-3 py-1.5 align-top";

type Props = {
  item: Rated;
  /** Such as "12 min ago". */
  age: string;
  /** The day of today in the timezone, so that other days are named. */
  today: string;
  timezone: string;
  instruments: Instrument[];
  opened: boolean;
  onOpen: (id: number) => void;
};

/** One item. It is only drawn again when something of it changes, not with every price. */
export const Row = memo(function Row({ item, age, today, timezone, instruments, opened, onOpen }: Props) {
  const [day, time] = formatTime(item.published_at, timezone).split(", ");
  const read = item.read || opened;
  return (
    <tr className="hover:bg-muted/40">
      <td className={cn(CELL, "whitespace-nowrap")}>
        <div>{day !== today && `${day!.replace(/ \d{4}$/, "")}, `}{time}</div>
        <div className="text-sm text-muted-foreground">{formatTime(item.published_at, "UTC").split(", ")[1]} UTC</div>
        <div className="text-sm text-muted-foreground">{age}</div>
      </td>
      <td className={CELL}>
        <button type="button" data-item={item.id} onClick={() => onOpen(item.id)} className="flex w-full items-baseline gap-2 text-left hover:text-primary">
          {item.urgent && <Flash />}
          <span className={read ? "text-muted-foreground" : "font-semibold"}>{item.title}</span>
        </button>
        <p className="text-sm text-muted-foreground">
          {item.publisher}
          {item.told_by > 0 && ` · +${item.told_by} ${item.told_by === 1 ? "source" : "sources"}`}
        </p>
      </td>
      <td className={CELL}>
        <Score item={item} />
      </td>
      <td className={CELL}>
        <Instruments item={item} instruments={instruments} timezone={timezone} />
      </td>
    </tr>
  );
});

/** How good or bad the event is, and why it may move prices. */
function Score({ item }: { item: Rated }) {
  const [written, setWritten] = useState<Story | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const event = eventOf(item.event_mood);
  const comment = item.comment ?? written?.comment;

  // Each call uses some of the free limit of a day, so only a click starts it.
  function explain() {
    setBusy(true);
    setProblem("");
    api.explainNews(item.id).then(
      (story) => {
        setWritten(story);
        setBusy(false);
        if (!story.comment) setProblem("No explanation was written. Please try again later.");
      },
      (e: Error) => {
        setProblem(e.message);
        setBusy(false);
      },
    );
  }

  return (
    <>
      <p>
        {event ? <><span className={EVENT[event].tone}>{EVENT[event].name}</span> {signed(item.event_mood!)}</> : <span className="text-muted-foreground">not read yet</span>}
      </p>
      {comment ? (
        <Hint focusable className="block no-underline hover:text-foreground" tip={() => <p lang="ur" dir="rtl" className="font-urdu">{mixed(comment)}</p>}>
          <span lang="ur" dir="rtl" className="line-clamp-3 font-urdu">{mixed(comment)}</span>
        </Hint>
      ) : (
        // Only news with an effect gets one, so the button would do nothing for the rest.
        item.rating_model !== null && hasEffect(item) && (
          <>
            <button type="button" disabled={busy} onClick={explain} className="mt-1 h-8 bg-popover px-3 hover:bg-muted disabled:cursor-wait disabled:opacity-60">
              {busy ? "Writing…" : "Explain"}
            </button>
            {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
          </>
        )
      )}
    </>
  );
}

/** A line for each instrument: its rating, its price and what the price did since the news. */
function Instruments({ item, instruments, timezone }: Pick<Props, "item" | "instruments" | "timezone">) {
  const [all, setAll] = useState(false);
  const { symbols } = item; // those the news is directly about come first
  if (!symbols.length) {
    if (item.others.length) {
      return (
        <p className="text-muted-foreground">
          {item.others.slice(0, SHOWN).map((symbol, n) => (
            <span key={symbol} title={`${item.other_names[n]}. Not in your watchlist`} className="mr-3 whitespace-nowrap">{symbol}</span>
          ))}
        </p>
      );
    }
    return item.general || item.crypto
      ? <p>{item.crypto ? "Crypto" : "General"} <Mood item={item} /></p>
      : <p className="text-muted-foreground">–</p>;
  }
  return (
    <>
      {symbols.slice(0, all ? undefined : SHOWN).map((symbol, n) => (
        <div key={symbol} className="grid grid-cols-[7.5rem_5.5rem_4.5rem_1rem] items-baseline gap-x-2 whitespace-nowrap">
          <span><MoodSymbol item={item} symbol={symbol} /></span>
          <Price
            symbol={symbol}
            instrument={instruments.find((i) => i.symbol === symbol)}
            mood={moodOf(item, symbol)}
            published={item.published_at}
            price={item.prices[n] ?? null}
            priceTime={item.price_times[n] ?? null}
            timezone={timezone}
          />
        </div>
      ))}
      {symbols.length > SHOWN && (
        <button type="button" aria-expanded={all} onClick={() => setAll(!all)} className="text-sm text-muted-foreground underline underline-offset-4 hover:text-primary">
          {all ? "Show less" : `+${symbols.length - SHOWN} more`}
        </button>
      )}
    </>
  );
}
