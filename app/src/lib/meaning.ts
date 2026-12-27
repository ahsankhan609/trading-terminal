import type { Words } from "@/lib/macro";
import type { Language } from "@/screens/macro/parts";

export const CLEAR = 0.2; // less than this says nothing
const VERY = 0.6;
const LANGUAGE = "news-language";

/** English at first, as the user chose. The comments of the news are in Urdu anyway. */
export const newsLanguage = (): Language => (localStorage.getItem(LANGUAGE) === "urdu" ? "urdu" : "english");
export const keepNewsLanguage = (language: Language) => localStorage.setItem(LANGUAGE, language);

export const EVENT = {
  very_bad: { name: "very bad", tone: "text-destructive" },
  bad: { name: "bad", tone: "text-destructive" },
  neutral: { name: "neutral", tone: "text-muted-foreground" },
  good: { name: "good", tone: "text-positive" },
  very_good: { name: "very good", tone: "text-positive" },
};

/** How good or bad the event in the news is, whatever prices do. */
export function eventOf(mood: number | null): keyof typeof EVENT | null {
  if (mood === null) return null;
  if (Math.abs(mood) < CLEAR) return "neutral";
  if (mood < 0) return mood <= -VERY ? "very_bad" : "bad";
  return mood >= VERY ? "very_good" : "good";
}

const side = (mood: number) => (Math.abs(mood) < CLEAR ? 0 : Math.sign(mood));

/**
 * FinBERT and the rating of the price in one sentence. Attacks on oil tankers are bad news, and the oil price may rise.
 * Rules and no AI model, so it is there at once. Null while one of them is missing.
 */
export function meaningOf(event: number | null, price: number | null, symbol?: string): Words | null {
  if (event === null || price === null) return null;
  const [news, way] = [side(event), side(price)];
  const yields = /^[A-Z]{2}\d+Y$/.test(symbol ?? "");
  const what = yields ? "yield" : "price";
  if (!news && !way) return { english: "Neutral news, without a clear effect.", urdu: "خبر neutral ہے، اور اس کا اثر واضح نہیں۔" };
  const start = { "-1": ["Bad news", "خبر بری ہے"], "0": ["Neutral news", "خبر neutral ہے"], "1": ["Good news", "خبر اچھی ہے"] }[String(news) as "-1" | "0" | "1"];
  if (!way) return { english: `${start[0]}, but its effect on the ${what} is not clear.`, urdu: `${start[1]}، لیکن ${what} پر اثر واضح نہیں۔` };
  const same = news === way;
  const goes = way > 0 ? ["rise", "اوپر جا سکتی ہے"] : ["fall", "نیچے جا سکتی ہے"];
  return {
    english: `${start[0]}, ${same ? "and" : "but"} the ${what} may ${goes[0]}.`,
    urdu: `${start[1]}، ${same ? "اور" : "لیکن"} ${what} ${goes[1]}۔`,
  };
}
