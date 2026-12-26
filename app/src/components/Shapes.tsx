import { cn } from "@/lib/utils";

const bar = "rounded bg-muted";
/** Uneven, as text is. */
const WIDTHS = ["w-11/12", "w-3/4", "w-5/6", "w-2/3", "w-4/5"];

type Props = {
  /** Lines of text, rows of a list, or boxes beside each other. */
  kind?: "lines" | "rows" | "cards";
  count?: number;
  label?: string;
  className?: string;
};

/**
 * The shape of what is coming, while it is loaded. It waits a moment, so that what is quickly there
 * does not flash, and says "Loading" to those who do not see it.
 */
export function Shapes({ kind = "lines", count = 4, label = "Loading.", className }: Props) {
  return (
    <div role="status" className={cn("shapes", kind === "cards" ? "grid grid-cols-2 gap-2" : "space-y-3", className)}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, n) => (
        <div key={n} aria-hidden className="animate-pulse">
          {kind === "lines" && <div className={cn(bar, "h-3", WIDTHS[n % WIDTHS.length])} />}
          {kind === "rows" && (
            <div className="space-y-2">
              <div className={cn(bar, "h-3", WIDTHS[n % WIDTHS.length])} />
              <div className={cn(bar, "h-2.5 w-1/3 opacity-60")} />
            </div>
          )}
          {kind === "cards" && <div className={cn(bar, "h-24 rounded-lg opacity-60")} />}
        </div>
      ))}
    </div>
  );
}
