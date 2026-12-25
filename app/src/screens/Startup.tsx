import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, type StartupStep } from "@/lib/api";
import { cn } from "@/lib/utils";

const MARK = { waiting: "·", working: "›", ok: "✓", error: "✕" };
const TONE = { waiting: "text-muted-foreground", working: "text-primary", ok: "text-positive", error: "text-destructive" };

/** Before the backend answers: it checks its own packages first. */
const FIRST: StartupStep = { id: "app", name: "Macro Terminal", state: "working", message: "Checking its own parts." };

/**
 * What the app needs, one step after the other, until prices can be shown.
 * `canOpen`: the stored prices and news can be read, although not everything is ready yet.
 */
export function Startup({ failure, canOpen, onReady }: { failure: string; canOpen: boolean; onReady: () => void }) {
  const [steps, setSteps] = useState<StartupStep[]>([]);
  const [seconds, setSeconds] = useState(0);
  const [trying, setTrying] = useState(false);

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
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearInterval(clock);
    };
  }, []);

  // News goes on loading in the background, so nobody has to wait for it.
  const ready = steps.length > 0 && steps.every((s) => s.state === "ok" || s.id === "news");
  useEffect(() => {
    if (!ready || !canOpen) return;
    const timer = window.setTimeout(onReady, 400); // so that the last tick can be seen
    return () => clearTimeout(timer);
  }, [ready, canOpen, onReady]);

  async function tryAgain() {
    setTrying(true);
    await api.retryStartup().catch(() => undefined);
    window.setTimeout(() => setTrying(false), 1500);
  }

  const own: StartupStep = failure ? { ...FIRST, state: "error", message: failure } : steps.length ? { ...FIRST, state: "ok", message: "" } : FIRST;
  const all = [own, ...steps];
  const failed = steps.some((s) => s.state === "error");
  const done = all.filter((s) => s.state === "ok").length;
  return (
    <div className="grid h-full place-items-center overflow-y-auto p-6">
      <section aria-label="Start" className="w-full max-w-xl border bg-card p-6">
        <div className="flex items-baseline justify-between">
          <h1 className="text-lg font-semibold text-primary">{failed || failure ? "Something needs a look" : "Getting everything ready"}</h1>
          <span className="text-muted-foreground tabular-nums">{seconds} s</span>
        </div>
        <div role="progressbar" aria-valuemin={0} aria-valuemax={all.length} aria-valuenow={done} aria-label="Start" className="mt-3 h-1 bg-muted">
          <div className="h-full bg-primary transition-[width] duration-500" style={{ width: `${(done / Math.max(all.length, 5)) * 100}%` }} />
        </div>
        <ol className="mt-4 space-y-2" aria-live="polite">
          {all.map((s) => (
            <li key={s.id} className="grid grid-cols-[1.5rem_1fr] gap-x-1">
              <span aria-hidden className={cn("font-semibold", TONE[s.state], s.state === "working" && "animate-pulse")}>{MARK[s.state]}</span>
              <span className={s.state === "waiting" ? "text-muted-foreground" : undefined}>{s.name}</span>
              {s.message && <span className={cn("col-start-2", s.state === "error" ? "text-destructive" : "text-muted-foreground")}>{s.message}</span>}
            </li>
          ))}
        </ol>
        {(failed || (canOpen && seconds > 8)) && (
          <div className="mt-5 flex gap-2">
            {failed && <Button disabled={trying} onClick={tryAgain}>{trying ? "Trying…" : "Try again"}</Button>}
            {canOpen && <Button variant="outline" onClick={onReady}>Open now</Button>}
          </div>
        )}
      </section>
    </div>
  );
}
