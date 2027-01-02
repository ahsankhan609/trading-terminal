import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Logo } from "@/components/Logo";
import { Bolt } from "@/components/NewsFeed";
import { Progress, Steps } from "@/components/Steps";
import { Wallpaper } from "@/components/Wallpaper";
import { Button } from "@/components/ui/button";
import { api, type Photo, type Saying, type StartupStep } from "@/lib/api";
import type { StartFacts } from "@/lib/facts";
import { dayOf } from "@/lib/calendar";
import { moves } from "@/lib/look";
import { ago } from "@/lib/news";
import { changeTone, formatPercent, formatPoints, formatPrice } from "@/lib/quotes";
import { formatShort } from "@/lib/time";
import { cn } from "@/lib/utils";

const LEAVING = 320; // milliseconds of the fade
const PATIENCE = 500; // milliseconds without this screen: mostly the app runs already, and a new tab only has to ask

/** Before the backend answers: it checks its own packages first. */
const FIRST: StartupStep = { id: "app", name: "Macro Terminal", state: "working", message: "Checking its own parts." };

type Props = {
  failure: string;
  /** The stored prices and news can be read, although not everything is ready yet. */
  canOpen: boolean;
  onReady: () => void;
  facts: StartFacts;
  /** The photo and the quote of the last time, when there are any. */
  scenery: { photo?: Photo; quote?: Saying };
  timezone: string;
};

/** What the app needs, one step after the other, until prices can be shown. */
export function Startup({ failure, canOpen, onReady, facts, scenery, timezone }: Props) {
  const [steps, setSteps] = useState<StartupStep[]>([]);
  const [seconds, setSeconds] = useState(0);
  const [trying, setTrying] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [waited, setWaited] = useState(false);
  /** Null until it is clicked: then it opens by itself when something fails. */
  const [asked, setAsked] = useState<boolean | null>(null);

  useEffect(() => {
    let stopped = false;
    let timer: number;
    const poll = async () => {
      const next = await api.startup().catch(() => null);
      if (stopped) return;
      if (next) setSteps(next);
      timer = window.setTimeout(poll, 500);
    };
    void poll();
    const clock = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    const patience = window.setTimeout(() => setWaited(true), PATIENCE);
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearInterval(clock);
      clearTimeout(patience);
    };
  }, []);

  const left = useRef(0);
  const leave = useCallback(() => {
    if (!moves()) return onReady();
    setLeaving(true);
    left.current = window.setTimeout(onReady, LEAVING);
  }, [onReady]);
  useEffect(() => () => clearTimeout(left.current), []);

  // News goes on loading in the background, so nobody has to wait for it.
  const ready = steps.length > 0 && steps.every((s) => s.state === "ok" || s.id === "news");
  useEffect(() => {
    if (!ready || !canOpen) return;
    if (!waited) return onReady();
    const timer = window.setTimeout(leave, 400); // so that the last tick can be seen
    return () => clearTimeout(timer);
  }, [ready, canOpen, leave, waited, onReady]);

  async function tryAgain() {
    setTrying(true);
    await api.retryStartup().catch(() => undefined);
    window.setTimeout(() => setTrying(false), 1500);
  }

  if (!waited) return null;
  const own: StartupStep = failure ? { ...FIRST, state: "error", message: failure } : steps.length ? { ...FIRST, state: "ok", message: "" } : FIRST;
  const all = [own, ...steps];
  const failed = Boolean(failure) || steps.some((s) => s.state === "error");
  const done = all.filter((s) => s.state === "ok").length;
  const present = all.find((s) => s.state === "error") ?? all.find((s) => s.state === "working") ?? all.find((s) => s.state === "waiting");
  const details = asked ?? failed;
  return (
    <div className={cn("relative h-full overflow-hidden transition-opacity duration-300", leaving && "opacity-0")}>
      <Wallpaper photo={scenery.photo} />
      <div className="relative h-full overflow-y-auto">
        <div className="mx-auto flex min-h-full max-w-5xl flex-col items-center justify-center px-6 py-6">
          <div className="relative isolate flex w-full flex-col items-center gap-5">
            {/* A soft dark layer behind the words, so that no picture disturbs reading. */}
            <div aria-hidden className="absolute -inset-x-4 -inset-y-8 -z-10 rounded-[6rem] bg-background opacity-85 blur-3xl" />
            <header className="flex flex-col items-center gap-3">
              <Logo className="h-14 w-14" />
              <h1 className="text-[1.9rem] leading-tight font-semibold tracking-tight">Macro Terminal</h1>
            </header>

            <section aria-label="Start" className="flex w-full max-w-lg flex-col items-center gap-3 text-center">
              <h2 className={failed ? "text-destructive" : "text-muted-foreground"}>
                {failed ? "Something needs a look" : "Getting everything ready"} · {seconds} s
              </h2>
              <Progress done={done} of={Math.max(all.length, 5)} label="Start" />
              <p aria-live="polite" className="min-h-[1.45em] text-balance">
                {present ? `${present.name}: ${present.message || "waiting."}` : "Everything is ready."}
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="outline" aria-expanded={details} onClick={() => setAsked(!details)}>
                  {details ? "Hide details" : "Details"}
                </Button>
                {steps.some((s) => s.state === "error") && (
                  <Button disabled={trying} onClick={tryAgain}>{trying ? "Trying…" : "Try again"}</Button>
                )}
                {canOpen && (failed || seconds > 8) && <Button variant="outline" onClick={leave}>Open now</Button>}
              </div>
            </section>

            {details ? (
              <Steps steps={all} label="Steps" />
            ) : (
              <Facts facts={facts} quote={scenery.quote} timezone={timezone} />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

/** Something to read while waiting. */
function Facts({ facts: { events, gold, news }, quote, timezone }: { facts: StartFacts; quote?: Saying; timezone: string }) {
  const now = Date.now();
  const today = events?.day === dayOf(now, timezone) ? events.list : null;
  // What still comes first, and else the last ones of the day.
  const coming = today?.filter((e) => e.whole_day || Date.parse(e.at) >= now) ?? [];
  const shown = coming.length ? coming.slice(0, 3) : (today?.slice(-3) ?? []);
  const hour = (iso: string) => formatShort(iso, timezone).split(", ")[1];
  return (
    <div className="stagger mt-2 grid w-full grid-cols-3 gap-3">
      <Card title="Today">
        {shown.length ? (
          <ul className="space-y-1">
            {shown.map((e) => (
              <li key={e.id} className="grid grid-cols-[3rem_2.5rem_minmax(0,1fr)] gap-2">
                <span className="text-muted-foreground">{e.whole_day ? "Day" : hour(e.at)}</span>
                <span className="font-semibold">{e.currency}</span>
                <span className="truncate" title={e.title}>{e.title}</span>
              </li>
            ))}
          </ul>
        ) : (
          <Nothing>{today ? "No important events today." : "Today's events appear here once the calendar is read."}</Nothing>
        )}
      </Card>
      <Card title="Gold">
        {gold ? (
          <>
            <p className="flex flex-wrap items-baseline gap-x-3">
              <span className="text-[1.85rem] leading-tight font-semibold tracking-tight">{formatPrice(gold.price, { price_decimals: gold.decimals })}</span>
              {gold.change && (
                <span className={changeTone(gold.change.points)}>
                  {formatPoints(gold.change.points, { price_decimals: gold.decimals })} ({formatPercent(gold.change.percent)})
                </span>
              )}
            </p>
            <p className="text-muted-foreground">Last price, {formatShort(gold.at, timezone)}</p>
          </>
        ) : (
          <Nothing>The last price of gold appears here after the first start.</Nothing>
        )}
      </Card>
      <Card title="In the news">
        {news ? (
          <>
            <p className="line-clamp-3" title={news.title}>
              {news.urgent && <><Bolt className="mr-1 inline-block h-3.5 w-2.5 fill-urgent" /><span className="sr-only">Urgent:</span></>}
              {news.title}
            </p>
            <p className="mt-1 truncate text-muted-foreground">{news.publisher} · {ago(news.published_at, now)}</p>
          </>
        ) : (
          <Nothing>The most important news appears here after the first start.</Nothing>
        )}
      </Card>
      {quote && (
        <figure className="col-span-3 px-6 pt-2 text-center">
          <blockquote className="text-[1.15rem] text-balance">“{quote.text}”</blockquote>
          <figcaption className="mt-1 text-muted-foreground">
            {quote.author} · {quote.source} · <span className="text-xs">Wikiquote</span>
          </figcaption>
        </figure>
      )}
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="surface min-w-0 p-4">
      <h3 className="mb-2 text-sm font-semibold text-muted-foreground">{title}</h3>
      {children}
    </section>
  );
}

const Nothing = ({ children }: { children: ReactNode }) => <p className="text-muted-foreground">{children}</p>;
