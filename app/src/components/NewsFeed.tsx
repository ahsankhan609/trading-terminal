import { isTauri } from "@tauri-apps/api/core";
import { openUrl } from "@tauri-apps/plugin-opener";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { hasEffect, Mood, MoodSymbol, Read, signed, WrittenBy } from "@/components/Mood";
import { panel, useClosing } from "@/components/panel";
import { TickPrice } from "@/components/TickPrice";
import { Translate } from "@/components/Translate";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { api, type Headline, type Instrument, type Live, type NewsFilter, type NewsSource, openChart, type Story } from "@/lib/api";
import { modelName } from "@/lib/models";
import { ago, type Asked, readingTime, useNews, useNow } from "@/lib/news";
import { changeToday, changeTone, formatPercent, formatPoints, formatPrice, stateText } from "@/lib/quotes";
import { formatTime } from "@/lib/time";
import { cn, mixed } from "@/lib/utils";

const READING = 1500; // milliseconds: who only looks through the list needs no explanation
const AGAIN = 30_000; // looks again whether it is written now
const MOST = 6; // times
const BOLT = "M7 0 1 9h4l-1 7 7-10H7z";

export function Flash() {
  return (
    <svg viewBox="0 0 12 16" role="img" aria-label="Urgent" className="inline-block h-3.5 w-2.5 shrink-0 fill-[#ff8533]">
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

const SCOPES = [
  { id: "watchlist", label: "Watchlist" },
  { id: "all", label: "All news" },
  { id: "crypto", label: "Crypto" },
] as const;

type Scope = (typeof SCOPES)[number]["id"];
const SCOPE = "news:scope";

type Props = {
  instruments: Instrument[];
  live: Live | null;
  timezone: string;
  /** News sources that are switched off. */
  off: string[];
  onOff: (off: string[]) => Promise<void>;
  /** What to open first. */
  asked?: Asked | null;
};

/** All news with its filters, and beside it the item that was clicked. */
export function NewsFeed({ instruments, live, timezone, off, onOff, asked }: Props) {
  const [scope, setScope] = useState<Scope>(() => SCOPES.find((s) => s.id === localStorage.getItem(SCOPE))?.id ?? "watchlist");
  const [symbol, setSymbol] = useState(asked?.symbol ?? "");
  const [source, setSource] = useState("");
  const [urgent, setUrgent] = useState(false);
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<number | null>(asked?.id ?? null);
  const sources = useSources(live?.news);
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const filter: NewsFilter = { watchlist: scope === "watchlist" && !symbol, crypto: scope === "crypto" && !symbol, symbol, source, urgent, search };
  const filtered = Boolean(symbol || source || urgent || text);
  const feed = useNews(filter, live?.news);
  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b p-2">
        <div role="group" aria-label="Which news" className="flex border">
          {SCOPES.map(({ id, label }) => {
            const active = id === scope && !symbol;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  localStorage.setItem(SCOPE, id);
                  setScope(id);
                  setSymbol("");
                }}
                className={cn("h-8 px-3 hover:bg-muted", active && "bg-primary font-semibold text-primary-foreground hover:bg-primary")}
              >
                {label}
              </button>
            );
          })}
        </div>
        <Select aria-label="Instrument" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-44">
          <option value="">Any instrument</option>
          {instruments.map((i) => <option key={i.symbol} value={i.symbol}>{i.symbol}</option>)}
        </Select>
        <Select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)} className="w-52">
          <option value="">Any source</option>
          {sources.filter((s) => s.id !== "sentiment").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </Select>
        <button
          type="button"
          aria-pressed={urgent}
          onClick={() => setUrgent(!urgent)}
          className={cn("flex h-8 items-center gap-2 border px-3 hover:bg-muted", urgent && "border-primary text-primary")}
        >
          <Flash /> Urgent
        </button>
        <Input
          type="search"
          aria-label="Search the headlines"
          placeholder="Search the headlines"
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="w-60"
        />
        {filtered && (
          <button
            type="button"
            onClick={() => {
              setSymbol("");
              setSource("");
              setUrgent(false);
              setText("");
            }}
            className="h-8 px-2 underline underline-offset-4 hover:text-primary"
          >
            Clear
          </button>
        )}
        <SourceMenu sources={sources} off={off} onOff={onOff} timezone={timezone} />
      </div>
      <div className="flex min-h-0 flex-1">
        <List feed={feed} open={open} onOpen={setOpen} filtered={filtered} />
        {open !== null && <Details key={open} id={open} {...{ instruments, live, timezone }} onClose={() => setOpen(null)} />}
      </div>
    </div>
  );
}

type ListProps = {
  feed: ReturnType<typeof useNews>;
  open: number | null;
  onOpen: (id: number) => void;
  filtered: boolean;
};

function List({ feed: { items, ended, error, more }, open, onOpen, filtered }: ListProps) {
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
    const button = next.querySelector("button");
    button?.focus();
    if (open !== null) button?.click(); // the details follow while they are open
  }

  return (
    <section
      aria-label="Headlines"
      onKeyDown={move}
      className={cn("min-w-0 overflow-y-auto", open === null ? "flex-1" : "w-[42%] shrink-0 border-r")}
    >
      {error && <p role="alert" className="p-3 text-destructive">{error}</p>}
      {!items && !error && <p className="p-3 text-muted-foreground">Loading.</p>}
      {items?.length === 0 && (
        <p className="p-3 text-muted-foreground">
          {filtered ? "Nothing was found with these filters." : "No news yet. The first items come within a minute."}
        </p>
      )}
      <ul>
        {items?.map((item) => (
          <li key={item.id}>
            <Row item={item} now={now} active={item.id === open} onOpen={() => onOpen(item.id)} />
          </li>
        ))}
      </ul>
      <div ref={end} className="h-px" />
    </section>
  );
}

const SHOWN = 4; // instruments in a row of the list

function Row({ item, now, active, onOpen }: { item: Headline; now: number; active: boolean; onOpen: () => void }) {
  const more = item.symbols.length - SHOWN;
  return (
    <button
      type="button"
      aria-current={active || undefined}
      onClick={onOpen}
      className={cn("block w-full border-b border-l-2 border-l-transparent px-3 py-2 text-left hover:bg-muted", active && "border-l-primary bg-muted")}
    >
      <span className="flex items-baseline gap-3 text-muted-foreground">
        <span className="flex w-24 shrink-0 items-center gap-2 whitespace-nowrap">{ago(item.published_at, now)}</span>
        <span className="truncate">{item.publisher}</span>
        <span className="ml-auto shrink-0">
          {item.symbols.slice(0, SHOWN).map((symbol) => (
            <span key={symbol} className="ml-3"><MoodSymbol item={item} symbol={symbol} /></span>
          ))}
          {!item.symbols.length && item.crypto && <>Crypto <Mood item={item} /></>}
          {more > 0 && ` +${more}`}
        </span>
      </span>
      <span className="mt-0.5 flex items-baseline gap-2">
        {item.urgent && <Flash />}
        <span className={cn(!item.read && "font-semibold", item.read && "text-muted-foreground")}>{item.title}</span>
        {!item.read && <span role="img" aria-label="Not opened yet" className="ml-auto size-1.5 shrink-0 self-center rounded-full bg-primary" />}
      </span>
    </button>
  );
}

type DetailsProps = { id: number; onClose: () => void } & Pick<Props, "instruments" | "live" | "timezone">;

function Details({ id, instruments, live, timezone, onClose }: DetailsProps) {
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
  }, [id]);
  const time = readingTime(story?.body ?? null);
  return (
    <article aria-label="News item" className="@container min-w-0 flex-1 overflow-y-auto p-5">
      <button type="button" aria-label="Close" title="Close" onClick={onClose} className="float-right -mt-2 px-2 text-xl hover:text-primary">
        ×
      </button>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {story && (
        <>
          <Translate title={story.title} body={story.body} />
          {/* The letters grow with the width of the article. */}
          <div className="mt-4 text-[clamp(1rem,0.5rem+1cqw,1.6rem)]">
          <p className="flex items-center gap-3 text-muted-foreground">
            {story.publisher}
            {story.urgent && (
              <span className="flex items-center gap-1.5 border border-[#ff8533] px-1.5 font-semibold text-[#ff8533]">
                <Flash /> URGENT
              </span>
            )}
          </p>
          <h1 className="mt-2 text-[1.5em] leading-snug font-semibold">{story.title}</h1>
          <p className="mt-2 text-muted-foreground">
            {[formatTime(story.published_at, timezone), timezone, story.author && `by ${story.author}`, time].filter(Boolean).join(" · ")}
          </p>
          {story.symbols.length > 0 && (
            <div className="mt-4 flex flex-wrap gap-2">
              {story.symbols.map((symbol) => <Chip key={symbol} {...{ symbol, instruments, live, timezone }} />)}
            </div>
          )}
          <Sentiment story={story} />
          <Why key={story.id} story={story} onWritten={setStory} />
          <div className="mt-5 space-y-3 leading-relaxed">
            {story.body?.split(/\n{2,}/).map((part, n) => <p key={n} className="whitespace-pre-line">{part}</p>)}
            {!story.body && <p className="text-muted-foreground">This source gives only the headline. The full text is on its website.</p>}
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
          </div>
        </>
      )}
    </article>
  );
}

/** What a model thinks it means for each price. */
function Sentiment({ story }: { story: Story }) {
  if (!story.symbols.length && story.sentiment === null) return null;
  return (
    <p className="mt-3 flex flex-wrap items-baseline gap-x-4 text-muted-foreground">
      <span title={`Rated by ${story.rating_model ? modelName(story.rating_model) : "an AI model"}, from −1 to +1. It can be wrong.`}>Sentiment</span>
      {story.symbols.map((symbol) => <MoodSymbol key={symbol} item={story} symbol={symbol} number />)}
      {!story.symbols.length && <span><Mood item={story} /> {signed(story.sentiment!)}</span>}
    </p>
  );
}

/** Why it moves the prices. An item without a comment gets one now, before all other work. */
function Why({ story, onWritten }: { story: Story; onWritten: (story: Story) => void }) {
  const [busy, setBusy] = useState(false);
  const [tries, setTries] = useState(0);
  const gaveUp = tries >= MOST;
  const missing = !story.comment && story.rating_model !== null && hasEffect(story);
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
    <section aria-label="Why it moves prices" className="mt-5 border-l-2 border-l-primary pl-4">
      {story.comment ? (
        <>
          <p lang="ur" dir="rtl" className="font-urdu">{mixed(story.comment)}</p>
          <p className="mt-2 text-base text-muted-foreground"><Read source={story.comment_source} /> <WrittenBy item={story} /></p>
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
      className="rounded-full border border-input px-3 py-0.5 hover:border-primary"
    >
      <span className="font-semibold">{symbol}</span>
      {instrument && quote && (
        <span className="ml-3"><TickPrice value={quote.bid} text={formatPrice(quote.bid, instrument)} active={false} /></span>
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
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={cn("h-8 border px-3 hover:bg-muted", open && "bg-muted")}>
        Sources{failing && <span className="ml-2 text-destructive">!</span>}
      </button>
      {open && (
        <div className={cn(panel, "right-0 max-h-[75vh] w-[34rem] overflow-y-auto p-3")}>
          {sources.map((s) => {
            const on = !off.includes(s.id);
            return (
              <label key={s.id} className="grid cursor-pointer grid-cols-[1rem_1fr_auto] items-baseline gap-x-3 py-1 hover:text-primary">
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
