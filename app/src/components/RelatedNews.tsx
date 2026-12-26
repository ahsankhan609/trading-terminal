import { type FormEvent, useEffect, useMemo, useState } from "react";
import { Mood } from "@/components/Mood";
import { Flash } from "@/components/NewsFeed";
import { SectionTitle } from "@/components/SectionTitle";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, type NewsNames, openNews } from "@/lib/api";
import { ago, useNews, useNow } from "@/lib/news";
import { formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const OPEN = "related-news-open";
const COUNT = 10;

/** Open until it is closed, and then as it was left the last time. */
export function RelatedNews(props: { symbol: string; version?: number; timezone: string }) {
  const [open, setOpen] = useState(() => localStorage.getItem(OPEN) !== "false");
  function toggle() {
    localStorage.setItem(OPEN, String(!open));
    setOpen(!open);
  }
  return (
    <section aria-label="News" className="surface p-4">
      <SectionTitle open={open} onToggle={toggle}>News</SectionTitle>
      {open && (
        <>
          <Newest {...props} />
          <SearchNames key={props.symbol} symbol={props.symbol} />
        </>
      )}
    </section>
  );
}

/** By which names the news is found. A name that is missing can be added. */
function SearchNames({ symbol }: { symbol: string }) {
  const [names, setNames] = useState<NewsNames | null>(null);
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let stale = false;
    api.newsNames(symbol).then((found) => !stale && setNames(found), () => undefined); // the list above says it
    return () => {
      stale = true;
    };
  }, [symbol]);
  if (!names) return null;

  const save = (own: string[]) =>
    api.saveNewsNames(symbol, own).then(
      (saved) => {
        setNames(saved);
        setText("");
        setAdding(false);
        setError("");
      },
      (e: Error) => setError(e.message),
    );
  function add(event: FormEvent) {
    event.preventDefault();
    if (text.trim().length < 2) return setError("A name needs at least 2 letters.");
    void save([...names!.own, text.trim()]);
  }

  return (
    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-muted-foreground">
      <span>
        {names.found_by.length || names.own.length ? "Found by:" : "No newspaper writes about this one."} {names.found_by.join(", ")}
      </span>
      {names.own.map((name) => (
        <span key={name} className="rounded-full border border-input px-2.5 text-foreground">
          {name}
          <button
            type="button"
            aria-label={`Do not look for ${name}`}
            title="Remove"
            onClick={() => void save(names.own.filter((n) => n !== name))}
            className="pl-2 hover:text-primary"
          >
            ×
          </button>
        </span>
      ))}
      {adding ? (
        <form onSubmit={add} className="flex items-center gap-2">
          <Input
            autoFocus
            aria-label="Another name"
            placeholder="Such as a brand or a boss"
            maxLength={60}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setAdding(false)}
            className="w-64"
          />
          <Button type="submit">Add</Button>
        </form>
      ) : (
        <button type="button" onClick={() => setAdding(true)} className="underline underline-offset-4 hover:text-primary">
          Add a name
        </button>
      )}
      {error && <span role="alert" className="text-destructive">{error}</span>}
    </div>
  );
}

/** The newest items about one instrument. A click opens the news window. */
function Newest({ symbol, version, timezone }: { symbol: string; version?: number; timezone: string }) {
  const filter = useMemo(() => ({ symbol }), [symbol]);
  const { items, error } = useNews(filter, version, COUNT);
  const [failed, setFailed] = useState("");
  const now = useNow();
  if (error || failed) return <p role="alert" className="mt-3 text-destructive">{error || `The news window did not open. ${failed}`}</p>;
  if (!items) return null;
  if (!items.length) return <p className="mt-3 text-muted-foreground">No news about {symbol} yet.</p>;
  return (
    <ul className="mt-2">
      {items.map((item) => (
        <li key={item.id}>
          <button
            type="button"
            onClick={() => openNews(item.id, symbol).catch((e) => setFailed(String(e)))}
            className="grid w-full grid-cols-[6.5rem_9rem_0.75rem_minmax(0,1fr)] items-baseline gap-3 rounded-md px-2 py-1 text-left hover:bg-muted max-[1100px]:grid-cols-[5.75rem_5.5rem_0.75rem_minmax(0,1fr)] max-[1100px]:gap-2"
          >
            <span title={formatTime(item.published_at, timezone)} className="whitespace-nowrap text-muted-foreground">{ago(item.published_at, now)}</span>
            <span className="truncate text-muted-foreground" title={item.publisher ?? undefined}>{item.publisher}</span>
            <span><Mood item={item} symbol={symbol} /></span>
            <span className={cn("truncate", item.read && "text-muted-foreground")} title={item.title}>
              {item.urgent && <><Flash /> </>}
              {item.title}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
