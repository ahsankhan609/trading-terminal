import { useEffect, useState } from "react";
import { api, type CalendarEvent, type Headline, type Instrument, type Live, openNews } from "@/lib/api";
import type { LastLook } from "@/lib/away";
import { changeTone, formatPercent } from "@/lib/quotes";
import { formatShort, formatSpan } from "@/lib/time";

const MOST = 3; // of each kind

type Props = {
  before: LastLook;
  instruments: Instrument[];
  live: Live | null;
  /** Today's important events. */
  events: CalendarEvent[];
  timezone: string;
  onInstrument: (symbol: string) => void;
  onEvent: (event: CalendarEvent) => void;
  onClose: () => void;
};

/** What happened while the user was away. It lies over the screen until it is closed. */
export function WelcomeBack({ before, instruments, live, events, timezone, onInstrument, onEvent, onClose }: Props) {
  const [news, setNews] = useState<Headline[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let stale = false;
    api.news({ watchlist: true, urgent: true }, 20).then(
      (found) => !stale && setNews(found.filter((n) => Date.parse(n.published_at) > before.at)),
      () => !stale && setFailed(true),
    );
    return () => {
      stale = true;
    };
  }, [before]);
  useEffect(() => {
    const escape = (event: KeyboardEvent) => event.key === "Escape" && !event.defaultPrevented && onClose();
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [onClose]);

  const known = new Set(instruments.map((i) => i.symbol));
  const moves = (live?.quotes ?? [])
    .filter((q) => known.has(q.symbol) && before.prices[q.symbol])
    .map((q) => ({ symbol: q.symbol, percent: (q.bid / before.prices[q.symbol]! - 1) * 100 }))
    .filter((m) => Math.abs(m.percent) >= 0.005)
    .sort((a, b) => Math.abs(b.percent) - Math.abs(a.percent))
    .slice(0, MOST);
  const now = Date.now();
  const coming = events.filter((e) => !e.whole_day && Date.parse(e.at) > now).slice(0, MOST);
  const row = "flex w-full items-baseline gap-3 rounded-md px-2 py-1 text-left hover:bg-muted";
  return (
    <section
      role="dialog"
      aria-label="Welcome back"
      className="pop absolute top-2 right-3 z-20 max-h-[calc(100%-1rem)] w-96 max-w-[calc(100%-1.5rem)] overflow-y-auto rounded-xl border border-input bg-popover p-4 shadow-popover"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Welcome back</h2>
          <p className="text-muted-foreground">
            You last looked {formatSpan((now - before.at) / 1000)} ago, {formatShort(new Date(before.at).toISOString(), timezone)}.
          </p>
        </div>
        <button type="button" aria-label="Close" title="Close (Esc)" onClick={onClose} className="h-8 w-8 shrink-0 hover:bg-muted">
          ×
        </button>
      </div>

      {moves.length > 0 && (
        <>
          <h3 className="mt-3 mb-1 text-sm font-semibold text-muted-foreground">Moved most since then</h3>
          <ul>
            {moves.map((m) => (
              <li key={m.symbol}>
                <button type="button" className={row} onClick={() => onInstrument(m.symbol)}>
                  <span className="font-semibold">{m.symbol}</span>
                  <span className={`ml-auto ${changeTone(m.percent)}`}>{formatPercent(m.percent)}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      <h3 className="mt-3 mb-1 text-sm font-semibold text-muted-foreground">
        {news?.length ? `Urgent news about your watchlist (${news.length >= 20 ? "20 or more" : news.length})` : "News"}
      </h3>
      {news?.length ? (
        <ul>
          {news.slice(0, MOST).map((n) => (
            <li key={n.id}>
              <button type="button" className={row} onClick={() => void openNews(n.id, "")}>
                <span className="line-clamp-2">{n.title}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="px-2 text-muted-foreground">
          {news ? "No urgent news about your watchlist since then." : failed ? "The news could not be read." : "Looking."}
        </p>
      )}

      {coming.length > 0 && (
        <>
          <h3 className="mt-3 mb-1 text-sm font-semibold text-muted-foreground">Still to come today</h3>
          <ul>
            {coming.map((e) => (
              <li key={e.id}>
                <button type="button" className={row} onClick={() => onEvent(e)}>
                  <span className="shrink-0 text-muted-foreground">{formatShort(e.at, timezone).split(", ")[1]}</span>
                  <span className="shrink-0 font-semibold">{e.currency}</span>
                  <span className="truncate">{e.title}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
