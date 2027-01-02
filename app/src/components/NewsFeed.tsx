import { isTauri } from "@tauri-apps/api/core";
import { openUrl } from "@tauri-apps/plugin-opener";
import { Fragment, type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { Hint } from "@/components/Hint";
import { Named } from "@/components/InstrumentCard";
import { hasEffect, Mood, MoodSymbol, Read, WrittenBy } from "@/components/Mood";
import { NewsMeaning } from "@/components/NewsMeaning";
import { NewsMoods } from "@/components/NewsMoods";
import { panel, useClosing } from "@/components/panel";
import { Shapes } from "@/components/Shapes";
import { QuotesContext, Way } from "@/components/Since";
import { TickPrice } from "@/components/TickPrice";
import { Translate } from "@/components/Translate";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { api, type Headline, type Instrument, type Live, type Mark, type NewsFilter, type NewsSource, openChart, type RatingRecord, type Story, type Talked } from "@/lib/api";
import { CLEAR } from "@/lib/meaning";
import { ago, type Asked, readingTime, type Tab, useNewNews, useNews, useNow } from "@/lib/news";
import { changeToday, changeTone, formatPercent, formatPoints, formatPrice, stateText } from "@/lib/quotes";
import { formatTime } from "@/lib/time";
import { verdict } from "@/screens/Models";
import { cn, mixed } from "@/lib/utils";

const READING = 1500; // milliseconds: who only looks through the list needs no explanation
const AGAIN = 30_000; // looks again whether it is written now
const MOST = 6; // times
const BOLT = "M7 0 1 9h4l-1 7 7-10H7z";

export function Flash() {
  return (
    <svg viewBox="0 0 12 16" role="img" aria-label="Urgent" className="inline-block h-3.5 w-2.5 shrink-0 fill-urgent">
      <path d={BOLT} />
    </svg>
  );
}

/** The same sign as `Flash`, where it only stands for news. */
export function Bolt({ className }: { className: string }) {
  return (
    <svg viewBox="0 0 12 16" aria-hidden className={className}>
      <path d={BOLT} />
    </svg>
  );
}

const SCOPES: { id: Tab; label: string; about: string }[] = [
  { id: "watchlist", label: "Watchlist", about: "Only news about the instruments in your watchlist" },
  { id: "all", label: "All news", about: "News of all sources, about all instruments of IC Markets and the world" },
  { id: "crypto", label: "Crypto", about: "All crypto news, whether the coin is in your watchlist or not" },
];
const FIELD = "h-8 border-transparent bg-card"; // a field on the window, not in a panel
const WORKERS = new Set(["articles", "sentiment", "comments"]); // listed with the sources, but without news of their own
const SCOPE = "news:scope";
const MOVES = "news:moves";
const MOST_COUNTED = 100; // as in news.py
const PAGE = 50;
// All of the 24 hours at once: prices change this list, and a page that stays from before would keep items that left it.
const WHOLE_DAY = 500;

const KINDS = [
  { id: "", label: "All kinds" },
  { id: "known", label: "All except general" },
  { id: "shares", label: "Shares" },
  { id: "currencies", label: "Currencies" },
  { id: "metals", label: "Metals" },
  { id: "energy", label: "Energy" },
  { id: "indices", label: "Indices" },
  { id: "others", label: "Bonds and farm goods" },
  { id: "crypto", label: "Crypto" },
  { id: "general", label: "Only general" },
];

type Props = {
  instruments: Instrument[];
  live: Live | null;
  timezone: string;
  /** News sources that are switched off. */
  off: string[];
  onOff: (off: string[]) => Promise<void>;
  /** Puts an instrument of IC Markets in the watchlist. */
  onAdd: (symbol: string) => Promise<void>;
  /** What to open first. */
  asked?: Asked | null;
};

/** All news with its filters, and beside it the item that was clicked. */
export function NewsFeed({ instruments, live, timezone, off, onOff, onAdd, asked }: Props) {
  const [scope, setScope] = useState<Tab>(() => SCOPES.find((s) => s.id === localStorage.getItem(SCOPE))?.id ?? "watchlist");
  const [symbol, setSymbol] = useState(asked?.symbol ?? "");
  const [moves, setMoves] = useState(() => localStorage.getItem(MOVES) === "yes");
  const [about, setAbout] = useState(""); // an instrument outside the watchlist
  const [kind, setKind] = useState("");
  const [source, setSource] = useState("");
  const [urgent, setUrgent] = useState(false);
  const [whole, setWhole] = useState(false); // only with the full text
  const [against, setAgainst] = useState(false); // only news that the price did not follow
  const [saved, setSaved] = useState(false);
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<number | null>(asked?.id ?? null);
  const sources = useSources(live?.news);
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const one = Boolean(symbol || about || saved); // then the tabs do not matter
  const ownNews = Boolean(symbol) || (scope === "watchlist" && !about && !saved);
  const filter: NewsFilter = {
    watchlist: scope === "watchlist" && !one,
    crypto: scope === "crypto" && !one,
    kind: scope === "all" && !one ? kind : "",
    moves: ownNews ? moves : undefined,
    symbol, about, source, urgent, search, saved, against,
    full_text: whole,
  };
  const filtered = Boolean(one || filter.kind || source || urgent || whole || against || text);
  // What is in the watchlist also decides what is shown.
  const version = `${live?.news} ${instruments.map((i) => i.symbol).join()}`;
  const minute = useNow(60_000);
  // Prices decide what went the other way, so that list is also asked for again without new news.
  const feed = useNews(filter, against ? `${version} ${minute}` : version, against ? WHOLE_DAY : PAGE);
  const quotes = useMemo(() => new Map(live?.quotes.map((q) => [q.symbol, q])), [live?.quotes]);
  const news = useNewNews(scope, moves, version);
  return (
    <div className="flex h-full flex-col gap-2 px-2">
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <div role="group" aria-label="Which news" className="segmented">
          {SCOPES.map(({ id, label, about: tip }) => {
            const active = id === scope && !one;
            const count = news?.[id] ?? 0;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={active}
                title={tip}
                onClick={() => {
                  localStorage.setItem(SCOPE, id);
                  setScope(id);
                  setSymbol("");
                  setAbout("");
                  setSaved(false);
                }}
              >
                {label}
                {count > 0 && (
                  <span title={`${count >= MOST_COUNTED ? "Many" : count} new since you last looked`} className="ml-2 rounded-full bg-selected px-1.5 text-sm font-normal text-primary">
                    {count >= MOST_COUNTED ? "99+" : count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
        {ownNews && (
          <label title="Also news that is not about your instruments but moves them, such as a decision of the Fed for gold" className="chip cursor-pointer">
            <input
              type="checkbox"
              checked={moves}
              onChange={(e) => {
                localStorage.setItem(MOVES, e.target.checked ? "yes" : "no");
                setMoves(e.target.checked);
              }}
              className="size-4 accent-primary"
            />
            Also what moves {symbol || "them"}
          </label>
        )}
        {scope === "all" && !one && (
          <Select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)} className={cn(FIELD, "w-44")}>
            {KINDS.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
          </Select>
        )}
        {about && (
          <span className="chip chip-on">
            {about}
            <button type="button" aria-label={`Show other news than about ${about}`} onClick={() => setAbout("")} className="hover:text-primary">×</button>
          </span>
        )}
        <Select
          aria-label="Instrument"
          value={symbol}
          onChange={(e) => {
            setSymbol(e.target.value);
            setAbout("");
          }}
          className={cn(FIELD, "w-40")}
        >
          <option value="">Any instrument</option>
          {instruments.map((i) => <option key={i.symbol} value={i.symbol}>{i.symbol}</option>)}
        </Select>
        <Select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)} className={cn(FIELD, "w-40")}>
          <option value="">Any source</option>
          {sources.filter((s) => !WORKERS.has(s.id)).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </Select>
        <button
          type="button"
          aria-pressed={urgent}
          onClick={() => setUrgent(!urgent)}
          className={cn("chip", urgent && "chip-on")}
        >
          <Flash /> Urgent
        </button>
        <button
          type="button"
          aria-pressed={whole}
          title="Only news with its whole text here"
          onClick={() => setWhole(!whole)}
          className={cn("chip", whole && "chip-on")}
        >
          Full text
        </button>
        <button
          type="button"
          aria-pressed={against}
          title="Only news of the last 24 hours with a clear rating, after which the price of an instrument it is about moved the other way by at least 0.05 %"
          onClick={() => setAgainst(!against)}
          className={cn("chip", against && "chip-on")}
        >
          Price went the other way
        </button>
        <button
          type="button"
          aria-pressed={saved}
          title="What you saved for later, from all tabs"
          onClick={() => setSaved(!saved)}
          className={cn("chip", saved && "chip-on")}
        >
          <Star full={saved} /> Saved
        </button>
        <Input
          type="search"
          aria-label="Search the headlines"
          placeholder="Search the headlines"
          value={text}
          onChange={(e) => setText(e.target.value)}
          className={cn(FIELD, "w-52")}
        />
        {filtered && (
          <button
            type="button"
            onClick={() => {
              setSymbol("");
              setAbout("");
              setKind("");
              setSource("");
              setUrgent(false);
              setWhole(false);
              setAgainst(false);
              setSaved(false);
              setText("");
            }}
            className="h-8 px-2 underline underline-offset-4 hover:text-primary"
          >
            Clear
          </button>
        )}
        <SourceMenu sources={sources} off={off} onOff={onOff} timezone={timezone} />
      </div>
      {scope === "all" && !filtered && <MostTalked version={instruments.length} onAdd={onAdd} onChoose={setAbout} />}
      {ownNews && <NewsMoods instruments={instruments} live={live} chosen={symbol} onChoose={setSymbol} />}
      <QuotesContext value={quotes}>
      <div className="flex min-h-0 flex-1 gap-2">
        <List feed={feed} open={open} onOpen={setOpen} filtered={filtered} moves={ownNews && moves} onAdd={onAdd} />
        {open !== null && <Details key={open} id={open} {...{ instruments, live, timezone, onAdd }} onClose={() => setOpen(null)} />}
      </div>
      </QuotesContext>
    </div>
  );
}

function Star({ full }: { full: boolean }) {
  return (
    <svg viewBox="0 0 16 16" aria-hidden className={cn("size-4 shrink-0 stroke-primary", full ? "fill-primary" : "fill-none")}>
      <path d="m8 1.5 2 4.2 4.6.6-3.4 3.2.9 4.6L8 11.8l-4.1 2.3.9-4.6L1.4 6.3 6 5.7z" strokeWidth={1.2} strokeLinejoin="round" />
    </svg>
  );
}

const REFRESH = 300_000; // milliseconds

/** Instruments outside the watchlist with much more news than usual. */
function MostTalked({ version, onAdd, onChoose }: { version: unknown; onAdd: Props["onAdd"]; onChoose: (symbol: string) => void }) {
  const [found, setFound] = useState<Talked[]>([]);
  useEffect(() => {
    let stale = false;
    const load = () => api.mostTalked().then((all) => !stale && setFound(all), () => undefined);
    void load();
    const timer = window.setInterval(load, REFRESH);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [version]);
  if (!found.length) return null;
  return (
    <section aria-label="Most talked about" className="surface flex shrink-0 flex-wrap items-center gap-2 px-3 py-2">
      <Hint className="text-muted-foreground" tip={() => "Instruments that are not in your watchlist and have at least twice as much news today as on a usual day. A click on the name shows this news."}>
        Most talked about
      </Hint>
      {found.map((t) => (
        <span key={t.symbol} className="rounded-full bg-popover py-0.5 pr-1.5 pl-3 whitespace-nowrap">
          <button
            type="button"
            title={`${t.name}: ${t.today} stories in 24 hours, usually ${t.usual < 1 ? "less than 1" : Math.round(t.usual)} a day. Click to read them`}
            onClick={() => onChoose(t.symbol)}
            className="hover:text-primary"
          >
            <span className="font-semibold">{t.symbol}</span> {t.today}
            {t.mood !== null && Math.abs(t.mood) >= CLEAR && (
              <span role="img" aria-label={t.mood > 0 ? "Mostly good news" : "Mostly bad news"} className={cn("ml-1", t.mood > 0 ? "text-positive" : "text-destructive")}>
                {t.mood > 0 ? "▲" : "▼"}
              </span>
            )}
          </button>
          <Add symbol={t.symbol} name={t.name} onAdd={onAdd} />
        </span>
      ))}
    </section>
  );
}

/** Puts an instrument in the watchlist. It then leaves the place where this button was. */
function Add({ symbol, name, onAdd }: { symbol: string; name: string; onAdd: Props["onAdd"] }) {
  const [state, setState] = useState<"" | "adding" | "failed">("");
  return (
    <button
      type="button"
      aria-label={`Add ${symbol} to the watchlist`}
      title={state === "failed" ? "It could not be added. IC Markets may not be connected yet. Click to try again" : `Add ${name} to your watchlist`}
      disabled={state === "adding"}
      onClick={(event) => {
        event.stopPropagation(); // the row is not opened
        setState("adding");
        onAdd(symbol).then(() => setState(""), () => setState("failed"));
      }}
      className={cn("ml-1 rounded-full px-1.5 font-semibold text-positive hover:bg-positive hover:text-background", state === "failed" && "text-destructive")}
    >
      {state === "adding" ? "…" : state === "failed" ? "!" : "+"}
    </button>
  );
}

/** Instruments that are not in the watchlist, in grey. */
function Others({ item, most, onAdd }: { item: Headline; most: number; onAdd: Props["onAdd"] }) {
  const more = item.others.length - most;
  return (
    <>
      {item.others.slice(0, most).map((symbol, n) => (
        <span key={symbol} className="ml-3 whitespace-nowrap text-muted-foreground">
          <span title={`${item.other_names[n]}. Not in your watchlist`}>{symbol}</span>
          <Add symbol={symbol} name={item.other_names[n]!} onAdd={onAdd} />
        </span>
      ))}
      {more > 0 && ` +${more}`}
    </>
  );
}

/** What the news is about, and what it only moves. */
function parted({ symbols, direct }: Headline) {
  return { about: symbols.filter((_, n) => direct[n]), moved: symbols.filter((_, n) => !direct[n]) };
}

type ListProps = {
  feed: ReturnType<typeof useNews>;
  open: number | null;
  onOpen: (id: number) => void;
  filtered: boolean;
  /** Also shows what the news only moves. */
  moves: boolean;
  onAdd: Props["onAdd"];
};

function List({ feed: { items, ended, error, more }, open, onOpen, filtered, moves, onAdd }: ListProps) {
  const now = useNow();
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!end.current || ended) return;
    const observer = new IntersectionObserver(([entry]) => entry?.isIntersecting && void more(), { rootMargin: "600px" });
    observer.observe(end.current);
    return () => observer.disconnect();
  }, [ended, more, items?.length]);

  function move(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const row = (event.target as HTMLElement).closest("li");
    const next = event.key === "ArrowDown" ? row?.nextElementSibling : row?.previousElementSibling;
    if (!next) return;
    event.preventDefault();
    const button = next.querySelector<HTMLButtonElement>("button[data-headline]");
    button?.focus();
    if (open !== null) button?.click(); // the details follow while they are open
  }

  return (
    <section
      aria-label="Headlines"
      onKeyDown={move}
      className={cn("surface min-w-0 overflow-y-auto p-1.5", open === null ? "flex-1" : "w-[42%] shrink-0")}
    >
      {error && <p role="alert" className="p-3 text-destructive">{error}</p>}
      {!items && !error && <Shapes kind="rows" count={8} className="p-3" />}
      {items?.length === 0 && (
        <p className="p-3 text-muted-foreground">
          {filtered ? "Nothing was found with these filters." : "No news yet. The first items come within a minute."}
        </p>
      )}
      <ul>
        {items?.map((item) => (
          <li key={item.id} className="border-b py-px last:border-0">
            <Row item={item} now={now} active={item.id === open} moves={moves} onAdd={onAdd} onOpen={() => onOpen(item.id)} />
          </li>
        ))}
      </ul>
      <div ref={end} className="h-px" />
    </section>
  );
}

const LESS = {
  article: "The whole article is here",
  summary: "Only a short summary is here. The website does not let programs read its articles",
  headline: "Only the headline is here. The website does not let programs read its articles",
};
const SHOWN = 4; // instruments in a row of the list

type RowProps = { item: Headline; now: number; active: boolean; onOpen: () => void } & Pick<ListProps, "moves" | "onAdd">;

function Row({ item, now, active, moves, onAdd, onOpen }: RowProps) {
  const { about, moved } = parted(item);
  const also = moves || !about.length ? moved : [];
  const more = about.length - SHOWN;
  return (
    // The headline is the button for the keyboard. The mouse can click anywhere in the row.
    <div
      onClick={onOpen}
      className={cn("cursor-pointer rounded-md px-3 py-2 hover:bg-muted", active && "bg-selected shadow-[inset_3px_0_0_var(--accent-hue)] hover:bg-selected")}
    >
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm text-muted-foreground">
        <span className="w-24 shrink-0 whitespace-nowrap">{ago(item.published_at, now)}</span>
        <span className="min-w-0 flex-1 basis-24 truncate">
          {item.publisher}
          {item.told_by > 0 && <span title="Other websites have the same story. Open it to see them"> · +{item.told_by} {item.told_by === 1 ? "source" : "sources"}</span>}
          {item.text !== "article" && <span title={LESS[item.text]}> · {item.text === "summary" ? "summary" : "headline only"}</span>}
        </span>
        {item.saved && <span role="img" aria-label="Saved" className="self-center"><Star full /></span>}
        <span className="ml-auto max-w-full text-right">
          {about.slice(0, SHOWN).map((symbol) => (
            <span key={symbol} className="ml-3 whitespace-nowrap"><MoodSymbol item={item} symbol={symbol} /><Way item={item} symbol={symbol} /></span>
          ))}
          {more > 0 && ` +${more}`}
          {also.length > 0 && <span className="ml-3 italic" title="Not about these instruments, but it moves their price">moves</span>}
          {also.slice(0, SHOWN).map((symbol) => (
            <span key={symbol} className="ml-2 whitespace-nowrap"><MoodSymbol item={item} symbol={symbol} /><Way item={item} symbol={symbol} /></span>
          ))}
          {also.length > SHOWN && ` +${also.length - SHOWN}`}
          <Others item={item} most={about.length ? 2 : SHOWN} onAdd={onAdd} />
          {item.crypto && !item.symbols.length && !item.others.length && <span className="ml-3">Crypto <Mood item={item} /></span>}
          {item.general && <span className="ml-3">General <Mood item={item} /></span>}
        </span>
      </div>
      <button type="button" data-headline aria-current={active || undefined} className="mt-0.5 flex w-full items-baseline gap-2 text-left">
        {item.urgent && <Flash />}
        <span className={cn(!item.read && "font-semibold", item.read && "text-muted-foreground")}>{item.title}</span>
        {!item.read && <span role="img" aria-label="Not opened yet" className="ml-auto size-1.5 shrink-0 self-center rounded-full bg-primary" />}
      </button>
    </div>
  );
}

type DetailsProps = { id: number; onClose: () => void } & Pick<Props, "instruments" | "live" | "timezone" | "onAdd">;

function Details({ id, instruments, live, timezone, onAdd, onClose }: DetailsProps) {
  const [story, setStory] = useState<Story | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    let stale = false;
    api.story(id).then(
      (found) => {
        if (stale) return;
        setStory(found);
        if (!found.read) api.markRead(id).catch(() => undefined); // it only stays bold
      },
      (e: Error) => !stale && setError(e.message),
    );
    return () => {
      stale = true;
    };
  }, [id, instruments.length, live?.news]);
  const time = readingTime(story?.body ?? null);
  const { about, moved } = story ? parted(story) : { about: [], moved: [] };
  return (
    <article aria-label="News item" className="surface pop @container min-w-0 flex-1 overflow-y-auto p-5">
      <button type="button" aria-label="Close" title="Close" onClick={onClose} className="float-right -mt-1 -mr-1 size-8 rounded-full text-xl leading-none text-muted-foreground hover:bg-muted hover:text-foreground">
        ×
      </button>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {story && (
        <>
          {/* The letters grow with the width of the article. */}
          <div className="mx-auto max-w-[48em] text-[clamp(1rem,0.5rem+1cqw,1.6rem)]">
          <div className="text-base">
            <Translate title={story.title} body={story.body} />
          </div>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-muted-foreground">
            <span>
              {story.publisher}
              {story.found_through && `, found through ${story.found_through}`}
            </span>
            {story.urgent && (
              <span className="flex items-center gap-1.5 rounded-full bg-urgent/15 px-2.5 font-semibold text-urgent">
                <Flash /> Urgent
              </span>
            )}
            <WhatIsHere story={story} />
          </p>
          <h1 className="mt-3 text-[1.55em] leading-snug font-semibold tracking-tight text-balance"><Marked text={story.title} marks={story.marks.filter((m) => m.paragraph === -1)} /></h1>
          <p className="mt-2 text-muted-foreground">
            {[formatTime(story.published_at, timezone), timezone, story.author && `by ${story.author}`, time].filter(Boolean).join(" · ")}
          </p>
          <Saving story={story} onError={setError} />
          {about.length + story.others.length > 0 && (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              {about.map((symbol) => <Chip key={symbol} {...{ symbol, instruments, live, timezone }} />)}
              {story.others.map((symbol, n) => (
                <span key={symbol} title={`${story.other_names[n]}. Not in your watchlist`} className="rounded-full border border-dashed border-strong px-3 py-0.5 text-muted-foreground">
                  <Named symbol={symbol} watched={false}>{symbol}</Named>
                  <Add symbol={symbol} name={story.other_names[n]!} onAdd={onAdd} />
                </span>
              ))}
            </div>
          )}
          {moved.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-muted-foreground">It moves</span>
              {moved.map((symbol) => <Chip key={symbol} {...{ symbol, instruments, live, timezone }} />)}
            </div>
          )}
          {story.general && <p className="mt-3 text-muted-foreground">General news: it names no instrument of IC Markets.</p>}
          <NewsMeaning story={story} instruments={instruments} timezone={timezone} />
          <Record name={story.publisher} records={story.site} />
          <Record name={story.author} records={story.by} />
          <Why key={story.id} story={story} onWritten={setStory} />
          {story.facts.length > 0 && (
            <section aria-label="Key numbers" className="mt-5 rounded-lg bg-background p-4">
              <h2 className="font-semibold text-muted-foreground">Key numbers</h2>
              <ul className="mt-1 list-disc space-y-1 pl-5">{story.facts.map((fact) => <li key={fact}>{fact}</li>)}</ul>
            </section>
          )}
          {story.text_from && story.body && (
            <p className="mt-5 text-muted-foreground">This website does not let programs read its articles. The text below is from {story.text_from}, which has the same story.</p>
          )}
          <div className="mt-5 space-y-4 leading-[1.7]">
            {story.body?.split(/\n{2,}/).filter(Boolean).map((part, n) => (
              <p key={n} className="whitespace-pre-line"><Marked text={part} marks={story.marks.filter((m) => m.paragraph === n)} /></p>
            ))}
            {story.text !== "article" && !story.readable && (
              <p className="text-muted-foreground">
                {isPart(story)
                  ? `${PART}. There may be more.`
                  : `${story.body ? "This is only a summary." : "Only the headline is here."} The full text is on the website: it does not let programs read it.`}
              </p>
            )}
          </div>
          {story.url && (
            <div className="mt-6 flex gap-2 text-base">
              <Button onClick={() => openLink(story.url!).catch((e) => setError(String(e)))}>Open the original</Button>
              <Button
                variant="outline"
                onClick={() => navigator.clipboard.writeText(story.url!).then(() => setCopied(true), () => setError("The link could not be copied."))}
              >
                {copied ? "Copied" : "Copy link"}
              </Button>
            </div>
          )}
          {story.tellers.length > 0 && (
            <section aria-label="The same story on other websites" className="mt-6 border-t pt-3 text-base">
              <h2 className="text-muted-foreground">The same story on other websites</h2>
              <ul className="mt-2 space-y-1">
                {story.tellers.map((t) => (
                  <li key={t.id}>
                    <button
                      type="button"
                      disabled={!t.url}
                      title={`${formatTime(t.published_at, timezone)}. ${t.url ? "Opens the website" : "Without a link"}`}
                      onClick={() => openLink(t.url!).catch((e) => setError(String(e)))}
                      className="-mx-2 grid w-[calc(100%+1rem)] grid-cols-[10rem_minmax(0,1fr)] gap-3 rounded-md px-2 py-0.5 text-left hover:bg-muted"
                    >
                      <span className="truncate text-muted-foreground">{t.publisher}</span>
                      <span className="truncate">{t.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          </div>
        </>
      )}
    </article>
  );
}

const PART = "The website shows the whole article only to its subscribers";
/** More than a summary, but the website says that it is not all. */
const isPart = (story: Story) => story.text === "summary" && story.body!.length > 1000;

/** Whether the models and you can read all of it here. */
function WhatIsHere({ story }: { story: Story }) {
  if (story.readable && story.text !== "article") return <span role="status">Reading the full text…</span>;
  if (isPart(story)) return <span title={PART} className="rounded-full bg-muted px-2.5 text-[0.85em]">Part of the text</span>;
  const [label, tone] = { article: ["Full text", "text-positive"], summary: ["Summary only", ""], headline: ["Headline only", ""] }[story.text] as [string, string];
  return <span title={LESS[story.text]} className={cn("rounded-full bg-muted px-2.5 text-[0.85em]", tone)}>{label}</span>;
}

/** A text with the names of instruments that can be clicked. */
function Marked({ text, marks }: { text: string; marks: Mark[] }) {
  let at = 0;
  return (
    <>
      {marks.map((m) => {
        const before = text.slice(at, m.start);
        at = m.end;
        return <Fragment key={m.start}>{before}<Named symbol={m.symbol} watched={m.watched}>{text.slice(m.start, m.end)}</Named></Fragment>;
      })}
      {text.slice(at)}
    </>
  );
}

const TYPING = 800; // milliseconds without a key before a note is saved

/** Keeps the item for later, with a note. */
function Saving({ story, onError }: { story: Story; onError: (message: string) => void }) {
  const [saved, setSaved] = useState(story.saved);
  const [note, setNote] = useState(story.note ?? "");
  const [state, setState] = useState("");
  const kept = useRef(story.note ?? "");
  const { id } = story;
  const keep = useRef<(saved: boolean, note: string) => void>(() => undefined);
  keep.current = (on, text) => {
    kept.current = text;
    api.keepNews(id, on, text || null).then(() => setState(on && text ? "Saved" : ""), (e: Error) => onError(e.message));
  };
  useEffect(() => {
    if (!saved || note === kept.current) return;
    const timer = window.setTimeout(() => keep.current(true, note), TYPING);
    return () => clearTimeout(timer);
  }, [saved, note]);
  return (
    <div className="mt-3 text-base">
      <button
        type="button"
        aria-pressed={saved}
        onClick={() => {
          setSaved(!saved);
          keep.current(!saved, note);
        }}
        className={cn("chip", saved && "chip-on")}
      >
        <Star full={saved} /> {saved ? "Saved" : "Save for later"}
      </button>
      {saved && (
        <label className="mt-2 block">
          <span className="text-muted-foreground">Your note {state && <span role="status">· {state}</span>}</span>
          <textarea
            value={note}
            maxLength={4000}
            rows={2}
            onChange={(e) => {
              setState("");
              setNote(e.target.value);
            }}
            onBlur={() => note !== kept.current && keep.current(true, note)}
            className="mt-1 block w-full resize-y border border-input bg-background px-2.5 py-1.5 focus:border-primary"
          />
        </label>
      )}
    </div>
  );
}

/** How often clear ratings of this website's or author's news came true. */
function Record({ name, records }: { name: string | null; records: RatingRecord[] }) {
  const day = records.find((r) => r.after === "day") ?? records[0];
  if (!name || !day) return null;
  return (
    <p className="mt-1 text-muted-foreground">
      <span title="Of its news that was rated clearly good or bad: how often the price went that way. News about the same price at the same time counts once">
        {name}: the price followed {day.right} of {day.calls} ratings after {day.after === "day" ? "a day" : "an hour"}.
      </span>{" "}
      {verdict(day)}.
    </p>
  );
}

/** Why it moves the prices. An item without a comment gets one now, before all other work. */
function Why({ story, onWritten }: { story: Story; onWritten: (story: Story) => void }) {
  const [busy, setBusy] = useState(false);
  const [tries, setTries] = useState(0);
  const gaveUp = tries >= MOST;
  // A comment that was written from the headline is written again when the whole text is here.
  const outdated = Boolean(story.comment) && story.text === "article" && story.comment_source !== "article";
  const missing = (!story.comment || outdated) && story.rating_model !== null && hasEffect(story);
  const { id } = story;
  useEffect(() => {
    if (!missing || gaveUp) return;
    let stale = false;
    let timer = window.setTimeout(() => {
      api.explainNews(id).then(
        (found) => !stale && onWritten(found),
        () => {
          if (stale) return;
          setBusy(true);
          timer = window.setTimeout(() => setTries((n) => n + 1), AGAIN);
        },
      );
    }, READING);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [id, missing, gaveUp, tries, onWritten]);
  if (!story.comment && !missing) return null;
  return (
    <section aria-label="Why it moves prices" className="mt-5 rounded-lg border-l-3 border-l-primary bg-background p-4">
      {story.comment ? (
        <>
          <p lang="ur" dir="rtl" className="font-urdu">{mixed(story.comment)}</p>
          <p className="mt-2 text-base text-muted-foreground"><Read source={story.comment_source} /> <WrittenBy item={story} /></p>
          {missing && !gaveUp && <p role="status" className="text-base text-muted-foreground">It is being written again from the whole article.</p>}
        </>
      ) : (
        <p role="status" className="text-muted-foreground">
          {gaveUp ? "No explanation could be written now." : busy ? "The free models are busy. The explanation comes by itself, also when you close this." : "The explanation is being written."}
        </p>
      )}
    </section>
  );
}

async function openLink(url: string) {
  if (isTauri()) await openUrl(url);
  else window.open(url, "_blank", "noreferrer");
}

/** An instrument with its live price and its change today. A click opens its chart. */
function Chip({ symbol, instruments, live, timezone }: { symbol: string } & Pick<Props, "instruments" | "live" | "timezone">) {
  const instrument = instruments.find((i) => i.symbol === symbol);
  const quote = live?.quotes.find((q) => q.symbol === symbol);
  const today = instrument && quote && changeToday(quote, instrument);
  return (
    <button
      type="button"
      title={`${instrument?.name ?? symbol}${quote ? `. ${stateText(quote, timezone)}` : ""}. A click opens the chart`}
      onClick={() => void openChart(symbol)}
      className="rounded-full border border-transparent bg-popover px-3 py-0.5 hover:border-primary"
    >
      <span className="font-semibold">{symbol}</span>
      {instrument && quote && (
        <span className="ml-3"><TickPrice value={quote.bid} text={formatPrice(quote.bid, instrument)} /></span>
      )}
      {instrument && today && (
        <span className={cn("ml-3", changeTone(today.points))}>
          {formatPoints(today.points, instrument)} ({formatPercent(today.percent)})
        </span>
      )}
      {quote?.closed && <span className="ml-3 text-muted-foreground">closed</span>}
    </button>
  );
}

function useSources(version: number | undefined) {
  const [sources, setSources] = useState<NewsSource[]>([]);
  useEffect(() => {
    let stale = false;
    const load = () => api.newsSources().then((found) => !stale && setSources(found), () => undefined);
    void load();
    const timer = window.setInterval(load, 10_000);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [version]);
  return sources;
}

function sourceState(s: NewsSource, timezone: string) {
  if (s.state === "waiting") return s.message || "Not asked yet";
  if (s.state === "ok") return s.checked_at ? `Checked ${formatTime(s.checked_at, timezone).split(", ").at(-1)}` : "";
  return s.message;
}

function SourceMenu({ sources, off, onOff, timezone }: { sources: NewsSource[] } & Pick<Props, "off" | "onOff" | "timezone">) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const box = useClosing(open, () => setOpen(false));
  const failing = sources.some((s) => !off.includes(s.id) && (s.state === "error" || s.state === "no_key"));
  return (
    <div ref={box} className="relative ml-auto">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={cn("chip", open && "bg-muted")}>
        Sources{failing && <span className="ml-2 text-destructive">!</span>}
      </button>
      {open && (
        <div className={cn(panel, "right-0 max-h-[75vh] w-[34rem] max-w-[calc(100vw-1rem)] overflow-y-auto p-2")}>
          {sources.map((s) => {
            const on = !off.includes(s.id);
            return (
              <label key={s.id} className="grid cursor-pointer grid-cols-[1rem_1fr_auto] items-baseline gap-x-3 rounded-md px-2 py-1 hover:bg-muted">
                <input
                  type="checkbox"
                  checked={on}
                  onChange={() => onOff(on ? [...off, s.id] : off.filter((id) => id !== s.id)).then(() => setError(""), (e: Error) => setError(e.message))}
                  className="size-4 self-center accent-primary"
                />
                <span>{s.name}</span>
                <span className={on && (s.state === "error" || s.state === "no_key") ? "text-destructive" : "text-muted-foreground"}>
                  {on ? sourceState(s, timezone) : "Off"}
                </span>
                <span className="col-start-2 col-end-4 text-muted-foreground">{s.about}</span>
              </label>
            );
          })}
          {error && <p role="alert" className="text-destructive">{error}</p>}
        </div>
      )}
    </div>
  );
}
