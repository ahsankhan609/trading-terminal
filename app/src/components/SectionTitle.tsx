import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** The heading of a part that can be closed. */
export function SectionTitle({ open, onToggle, children }: { open: boolean; onToggle: () => void; children: ReactNode }) {
  return (
    <h2 className="text-[1.08rem] font-semibold">
      <button type="button" aria-expanded={open} onClick={onToggle} className="flex w-full items-center gap-2 text-left hover:text-primary">
        <svg viewBox="0 0 12 12" aria-hidden className={cn("size-3 shrink-0 fill-none stroke-muted-foreground", open && "rotate-90")} strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round">
          <path d="M4 2l4 4-4 4" />
        </svg>
        {children}
      </button>
    </h2>
  );
}
