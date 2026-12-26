/**
 * Focus mode: the menus and bars go away, and the screen or the charts have the whole window.
 * Ctrl+Shift+F switches it on and off.
 */
import { useCallback, useEffect, useState } from "react";

export const FOCUS_KEYS = "Ctrl+Shift+F";

export function useFocusMode() {
  const [focus, setFocus] = useState(false);
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (!(event.ctrlKey && event.shiftKey && event.code === "KeyF")) return;
      event.preventDefault();
      setFocus((on) => !on);
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, []);
  const toggle = useCallback(() => setFocus((on) => !on), []);
  return [focus, toggle] as const;
}

export function FocusIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden className="size-4 shrink-0 fill-none stroke-current" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4" />
    </svg>
  );
}

/** The way out, in the bottom corner, faint until the pointer or the keyboard is on it. */
export function LeaveFocus({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Leave focus mode"
      title={`Leave focus mode (${FOCUS_KEYS})`}
      className="absolute right-1.5 bottom-1.5 z-30 flex size-7 items-center justify-center rounded-md border border-input bg-popover opacity-60 shadow-panel hover:opacity-100 focus-visible:opacity-100"
    >
      <FocusIcon />
    </button>
  );
}
