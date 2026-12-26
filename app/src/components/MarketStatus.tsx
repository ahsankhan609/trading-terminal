import { useEffect, useState } from "react";
import { sessionsAt } from "@/lib/sessions";
import { formatSpan } from "@/lib/time";
import { cn } from "@/lib/utils";

/** Which trading sessions are open now, and when each one changes. */
export function MarketStatus() {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="surface @container shrink-0 px-4 py-1.5 text-sm">
      <ul
        aria-label="Trading sessions"
        title="The usual hours of the currency market in each city. Holidays are not counted."
        className="grid grid-cols-2 gap-x-4 gap-y-0.5 @4xl:flex @4xl:justify-between"
      >
        {sessionsAt(now).map(({ name, open, until }) => (
          <li key={name} className="flex min-w-0 items-center gap-2 whitespace-nowrap">
            <span aria-hidden className={cn("size-2 shrink-0 rounded-full", open ? "bg-positive" : "bg-strong")} />
            <span className={cn(open ? "font-semibold" : "text-muted-foreground")}>{name}</span>
            <span className="truncate text-muted-foreground">
              {open ? "closes" : "opens"} in {formatSpan((until - now) / 1000)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
