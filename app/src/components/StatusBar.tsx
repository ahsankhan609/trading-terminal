import { useEffect, useState } from "react";
import type { Health, Live } from "@/lib/api";
import { formatClock } from "@/lib/time";
import { cn } from "@/lib/utils";

const BROKER_TONE = {
  ok: "text-positive",
  connecting: "text-primary",
  downloading: "text-primary",
  busy: "text-primary",
  closed: "text-destructive",
  error: "text-destructive",
};

export function StatusBar({ health, live, timezone }: { health: Health; live: Live | null; timezone: string }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const tone = { connected: "text-positive", connecting: "text-primary", error: "text-destructive" }[health.state];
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
      {live && live.yahoo.state === "error" && (
        <span className="truncate text-destructive" role="status">{live.yahoo.message}</span>
      )}
      <span className={cn("ml-auto shrink-0", timezone !== "UTC" && "max-lg:hidden")}>{formatClock(now, "UTC")} UTC</span>
      {timezone !== "UTC" && (
        <span className="shrink-0 text-foreground max-lg:ml-auto">{formatClock(now, timezone)} {timezone}</span>
      )}
    </footer>
  );
}
