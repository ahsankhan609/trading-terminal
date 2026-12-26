import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const control =
  "h-9 w-full min-w-0 rounded-md border border-input bg-background px-2.5 text-foreground placeholder:text-muted-foreground hover:border-strong disabled:cursor-not-allowed disabled:opacity-50";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(control, className)} {...props} />;
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(control, className)} {...props} />;
}
