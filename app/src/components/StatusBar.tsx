import { useEffect, useState } from "react";
import type { Health } from "@/lib/api";
import { formatClock } from "@/lib/time";
import { cn } from "@/lib/utils";

export function StatusBar({ health, timezone }: { health: Health; timezone: string }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const tone = { connected: "text-positive", connecting: "text-primary", error: "text-destructive" }[health.state];
  return (
    <footer className="flex h-7 shrink-0 items-center gap-6 border-t bg-card px-3 text-muted-foreground">
      <span className={cn("truncate", tone)} role="status">
        {health.state === "connected" ? `Database connected · PostgreSQL ${health.postgres}` : health.message}
      </span>
      <span className={cn("ml-auto shrink-0", timezone !== "UTC" && "max-lg:hidden")}>{formatClock(now, "UTC")} UTC</span>
      {timezone !== "UTC" && (
        <span className="shrink-0 text-foreground max-lg:ml-auto">{formatClock(now, timezone)} {timezone}</span>
      )}
    </footer>
  );
}
