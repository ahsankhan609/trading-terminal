import type { StartupStep } from "@/lib/api";
import { cn } from "@/lib/utils";

const MARK = { waiting: "·", working: "›", ok: "✓", error: "✕" };
const TONE = { waiting: "text-muted-foreground", working: "text-primary", ok: "text-positive", error: "text-destructive" };

/** What the app does at its start and at its end, one step after the other. */
export function Steps({ steps, label }: { steps: StartupStep[]; label: string }) {
  return (
    <ol aria-label={label} className="surface pop w-full max-w-lg space-y-2 p-4">
      {steps.map((s) => (
        <li key={s.id} className="grid grid-cols-[1.5rem_1fr] gap-x-1">
          <span aria-hidden className={cn("font-semibold", TONE[s.state], s.state === "working" && "animate-pulse")}>{MARK[s.state]}</span>
          <span className={s.state === "waiting" ? "text-muted-foreground" : undefined}>{s.name}</span>
          {s.message && <span className={cn("col-start-2", s.state === "error" ? "text-destructive" : "text-muted-foreground")}>{s.message}</span>}
        </li>
      ))}
    </ol>
  );
}

/** How far the steps are. */
export function Progress({ done, of, label }: { done: number; of: number; label: string }) {
  return (
    <div role="progressbar" aria-valuemin={0} aria-valuemax={of} aria-valuenow={done} aria-label={label} className="h-1 w-full overflow-hidden rounded-full bg-muted">
      <div className="h-full w-full origin-left rounded-full bg-primary transition-transform duration-700 ease-out" style={{ transform: `scaleX(${done / of})` }} />
    </div>
  );
}
