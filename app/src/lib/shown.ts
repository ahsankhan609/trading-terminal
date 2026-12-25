import { useSyncExternalStore } from "react";

function subscribe(changed: () => void) {
  document.addEventListener("visibilitychange", changed);
  return () => document.removeEventListener("visibilitychange", changed);
}

/** Whether the window is on screen, or only its icon beside the clock. */
export const useShown = () => useSyncExternalStore(subscribe, () => document.visibilityState === "visible");
