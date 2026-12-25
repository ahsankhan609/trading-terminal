import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Keeps English words and numbers inside Urdu in their own order: "10-year yield" and "-0.5%"
 *  would otherwise be shown as "year yield-10" and "%0.5-". */
export function mixed(urdu: string): string {
  return urdu.replace(/[+\-−]?[$€£]?[A-Za-z0-9][A-Za-z0-9%]*(?:(?: [+\-−]?[$€£]?|[.,:/&'’+\-])[A-Za-z0-9][A-Za-z0-9%]*)*/g, "\u2066$&\u2069");
}

const SENTENCE = /(?<=۔|؟|[a-z0-9%)"”]{2}[.!?])\s+/; // and not after "U.S."
const TOGETHER = 3; // sentences

/** The paragraphs of a text. One without empty lines is parted after every third sentence. */
export function paragraphs(text: string): string[] {
  const own = text.split(/\n+/).map((t) => t.trim()).filter(Boolean);
  if (own.length > 1) return own;
  const sentences = text.trim().split(SENTENCE);
  if (sentences.length <= TOGETHER + 1) return [text];
  const found: string[] = [];
  for (let n = 0; n < sentences.length; n += TOGETHER) found.push(sentences.slice(n, n + TOGETHER).join(" "));
  // No single sentence at the end.
  if (sentences.length % TOGETHER === 1) found.push(`${found.splice(-2).join(" ")}`);
  return found;
}
