import { Fragment, useState } from "react";
import { Mood, signed } from "@/components/Mood";
import { Since } from "@/components/Since";
import type { Headline, Instrument } from "@/lib/api";
import { EVENT, eventOf, keepNewsLanguage, meaningOf, newsLanguage } from "@/lib/meaning";
import { modelName } from "@/lib/models";
import { cn, mixed } from "@/lib/utils";
import { type Language, Segments } from "@/screens/macro/parts";

const LANGUAGES: { id: Language; name: string }[] = [{ id: "urdu", name: "Urdu" }, { id: "english", name: "English" }];
const READ_BACK = 30 * 86_400_000; // as in moods.py
const HEAD = "py-1 pr-4 text-left font-normal text-muted-foreground";

type Props = { story: Headline; instruments: Instrument[]; timezone: string };

/** Two models side by side, how good or bad the event is and what each price may do, and what the price did. */
export function NewsMeaning({ story, instruments, timezone }: Props) {
  const [language, setLanguage] = useState(newsLanguage);
  const { symbols, sentiment, event_mood } = story;
  if (event_mood === null && !symbols.length && sentiment === null) return null;
  const event = eventOf(event_mood);
  const rows = symbols.length ? symbols.map((symbol, n) => ({ symbol, price: story.moods[n] ?? null })) : [{ symbol: undefined, price: sentiment }];
  const urdu = language === "urdu";
  return (
    <section aria-label="What the news means" className="mt-5 rounded-lg bg-background p-4 text-base">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-muted-foreground">What the news means</h2>
        <Segments
          label="Language of the meaning"
          choices={LANGUAGES}
          value={language}
          onChange={(next) => {
            setLanguage(next);
            keepNewsLanguage(next);
          }}
          className="bg-card"
        />
      </div>
      {/* In a narrow window the sentence is a line of its own. */}
      <table className="mt-2 w-full">
        <thead>
          <tr>
            <th scope="col" className={HEAD}>Instrument</th>
            <th scope="col" className={HEAD}>News itself</th>
            <th scope="col" className={HEAD}>Expected</th>
            <th scope="col" className={HEAD}>Since the news</th>
            <th scope="col" className={cn(HEAD, "hidden pr-0 @3xl:table-cell", urdu && "text-right")}>Together</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ symbol, price }) => {
            const words = meaningOf(event_mood, price, symbol);
            const sentence = words && <span lang={urdu ? "ur" : "en"} dir={urdu ? "rtl" : undefined} className={cn("block", urdu && "font-urdu")}>{urdu ? mixed(words.urdu) : words.english}</span>;
            return (
              <Fragment key={symbol ?? ""}>
                <tr className="border-t align-baseline">
                  <th scope="row" className="py-1.5 pr-4 text-left font-medium whitespace-nowrap">{symbol ?? "In general"}</th>
                  <td className="py-1.5 pr-4 whitespace-nowrap tabular-nums">
                    {event ? <><span className={EVENT[event].tone}>{EVENT[event].name}</span> {signed(event_mood!)}</> : <span className="text-muted-foreground">{Date.now() - Date.parse(story.published_at) > READ_BACK ? "not read" : "not read yet"}</span>}
                  </td>
                  <td className="py-1.5 pr-4 whitespace-nowrap tabular-nums"><Mood item={story} symbol={symbol} /> {price !== null && signed(price)}</td>
                  <td className="py-1.5 pr-4 whitespace-nowrap tabular-nums">
                    {symbol ? <Since item={story} symbol={symbol} instrument={instruments.find((i) => i.symbol === symbol)} timezone={timezone} /> : <span className="text-muted-foreground">–</span>}
                  </td>
                  <td className="hidden py-1.5 @3xl:table-cell">{sentence}</td>
                </tr>
                {sentence && <tr className="@3xl:hidden"><td colSpan={4} className="pb-2">{sentence}</td></tr>}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      <p className="mt-2 text-sm text-muted-foreground">
        News itself: FinBERT, from the headline. It does not know the instrument. Expected: {story.rating_model ? modelName(story.rating_model) : "not rated yet"}. Both go from −1 to +1 and can be wrong. Since the news: from the last price before it until now, ✓ when it went as expected and ✗ when not. Something else can have moved it.
      </p>
    </section>
  );
}
