import { useEffect, useState } from "react";
import type { Health, Instrument, Live } from "@/lib/api";
import { allClosed, closedText } from "@/lib/quotes";
import { formatClock, formatSpan } from "@/lib/time";
import { cn } from "@/lib/utils";

const BROKER_TONE = {
  ok: "text-positive",
  connecting: "text-primary",
  downloading: "text-primary",
  busy: "text-primary",
  closed: "text-destructive",
  error: "text-destructive",
};

export function StatusBar({ health, live, instruments, timezone, onTasks }: {
  health: Health;
  instruments: Instrument[];
  live: Live | null;
  timezone: string;
  onTasks: () => void;
}) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const tone = { connected: "text-positive", connecting: "text-primary", error: "text-destructive" }[health.state];
  const closed = live && allClosed(live.quotes, instruments);
  return (
    <footer className="flex h-7 shrink-0 items-center gap-6 border-t bg-card px-3 text-muted-foreground">
      <span className={cn("truncate", tone)} role="status">
        {health.state === "connected" ? "Database connected" : health.message}
      </span>
      {live?.brokers.map((b) => (
        <span key={b.id} className={cn("truncate", BROKER_TONE[b.state])} role="status">
          {b.state === "ok" ? `${b.name} connected` : `${b.name}: ${b.message}`}
        </span>
      ))}
      {closed && (
        <span
          className="shrink-0 text-foreground"
          title={`${closedText(closed.closed!, closed.opens_at, timezone)}.\nNothing is wrong: prices move again then. Crypto is always open.`}
        >
          {closed.closed}, opens in {formatSpan(Math.max(0, (Date.parse(closed.opens_at!) - now.getTime()) / 1000))}
        </span>
      )}
      {live && live.yahoo.state === "error" && (
        <span className="truncate text-destructive" role="status">{live.yahoo.message}</span>
      )}
      {live?.work && (
        <button
          type="button"
          onClick={onTasks}
          title="Show the background tasks"
          className={cn("truncate hover:underline", live.problem ? "text-destructive" : "text-primary")}
        >
          {live.work}
        </button>
      )}
      <span className={cn("ml-auto shrink-0", timezone !== "UTC" && "max-lg:hidden")}>{formatClock(now, "UTC")} UTC</span>
      {timezone !== "UTC" && (
        <span className="shrink-0 text-foreground max-lg:ml-auto">{formatClock(now, timezone)} {timezone}</span>
      )}
    </footer>
  );
}
