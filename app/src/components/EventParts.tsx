import type { CalendarEvent } from "@/lib/api";
import { cn } from "@/lib/utils";

export const IMPACTS = [
  { id: "high", label: "High", bars: 3, tone: "bg-destructive" },
  { id: "medium", label: "Medium", bars: 2, tone: "bg-[#ff8533]" },
  { id: "low", label: "Low", bars: 1, tone: "bg-muted-foreground" },
] as const;

/** How important an event is: one to three bars. */
export function Bars({ importance }: { importance: CalendarEvent["importance"] }) {
  const found = IMPACTS.find((i) => i.id === importance);
  if (!found) return null;
  return (
    <span role="img" aria-label={`${found.label} importance`} title={`${found.label} importance`} className="inline-flex items-end gap-0.5">
      {[1, 2, 3].map((n) => (
        <span key={n} className={cn("w-1", n <= found.bars ? found.tone : "bg-border")} style={{ height: 3 + n * 3 }} />
      ))}
    </span>
  );
}

export const effectText = (event: CalendarEvent) =>
  event.effect && `${event.effect === "positive" ? "Good" : "Bad"} for ${event.currency}`;

/** The result, with an arrow for what it means for the currency. */
export function Actual({ event }: { event: CalendarEvent }) {
  if (!event.actual) return null;
  if (!event.effect) return <>{event.actual}</>;
  const good = event.effect === "positive";
  return (
    <span title={effectText(event)!} className={good ? "text-positive" : "text-destructive"}>
      <span role="img" aria-label={effectText(event)!} className="mr-1">{good ? "▲" : "▼"}</span>{event.actual}
    </span>
  );
}
