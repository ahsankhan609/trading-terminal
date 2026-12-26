import { invoke, isTauri } from "@tauri-apps/api/core";
import { useMemo, useState } from "react";

const TO = "translate-to"; // the language that was used last
const MOST = 4800; // characters: Google Translate takes 5,000 at a time
const LONGEST = 7500; // the same, as it is written in an address

const CODES = (
  "af sq am ar hy az eu be bn bs bg ca zh-CN zh-TW hr cs da nl en et fil fi fr ka de el gu ha iw hi hu is id ga it ja kn kk " +
  "km ko ku ky lo lv lt mk ms ml mt mr mn my ne no ps fa pl pt pa ro ru sr sd si sk sl so es sw sv tg ta te th tr tk uk ur uz vi yo zu"
).split(" ");
const names = new Intl.DisplayNames("en", { type: "language" });
const LANGUAGES = CODES.map((code) => ({ code, name: names.of(code) ?? code })).sort((a, b) => a.name.localeCompare(b.name));

/** The text in parts that fit, cut between paragraphs, or else between sentences or words. */
export function partsOf(text: string): string[] {
  let parts = [""];
  // Paragraphs first. Only one that is too long alone is cut further.
  for (const cut of [/(?<=\n\n)/u, /(?<=[.!?۔]\s|[。！？])/u, /(?<=\s)/u]) {
    const pieces = (parts[0] ? parts : [text]).flatMap((part) => (fits(part) ? [part] : part.split(cut)));
    parts = [];
    let [length, encoded] = [MOST, LONGEST];
    for (const piece of pieces) {
      const more = encodeURIComponent(piece).length;
      if (length + piece.length <= MOST && encoded + more <= LONGEST) parts[parts.length - 1] += piece;
      else {
        parts.push(piece);
        [length, encoded] = [0, 0];
      }
      length += piece.length;
      encoded += more;
    }
  }
  return parts.map((part) => part.trim()).filter(Boolean);
}

const fits = (text: string) => text.length <= MOST && encodeURIComponent(text).length <= LONGEST;

async function translate(text: string, to: string) {
  if (isTauri()) return invoke("open_translation", { text, to });
  window.open(`https://translate.google.com/?${new URLSearchParams({ sl: "auto", tl: to, op: "translate", text })}`, "translate", "noreferrer");
}

/** Opens Google Translate with the text in it. It finds the language of the text itself. */
export function Translate({ title, body }: { title: string; body: string | null }) {
  const [to, setTo] = useState(() => localStorage.getItem(TO) ?? "");
  const [error, setError] = useState("");
  const parts = useMemo(() => partsOf(body ? `${title}\n\n${body}` : title), [title, body]);
  const show = (language: string, part = 0) =>
    translate(parts[part]!, language).then(() => setError(""), (e) => setError(`Google Translate did not open. ${String(e)}`));
  const button = "h-8 border border-input bg-popover px-3 hover:border-strong disabled:opacity-40 disabled:hover:border-input";
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 pr-8">
      <label className="flex items-center gap-2 text-muted-foreground">
        Translate to
        <select
          value={to}
          onChange={(event) => {
            const language = event.target.value;
            localStorage.setItem(TO, language);
            setTo(language);
            void show(language);
          }}
          className="h-8 border border-input bg-background px-2 text-foreground"
        >
          <option value="" disabled>Choose a language</option>
          {LANGUAGES.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
        </select>
      </label>
      {parts.length === 1 && (
        <button type="button" disabled={!to} onClick={() => void show(to)} className={button}>Google Translate</button>
      )}
      {parts.length > 1 && parts.map((_, n) => (
        <button key={n} type="button" disabled={!to} title="The text is too long for one translation" onClick={() => void show(to, n)} className={button}>
          Part {n + 1}
        </button>
      ))}
      {error && <p role="alert" className="w-full text-destructive">{error}</p>}
    </div>
  );
}
