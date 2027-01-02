import { useSyncExternalStore } from "react";

function subscribe(changed: () => void) {
  document.addEventListener("visibilitychange", changed);
  return () => document.removeEventListener("visibilitychange", changed);
}

/** Whether the window is on screen, or only its icon beside the clock. */
export const useShown = () => useSyncExternalStore(subscribe, () => document.visibilityState === "visible");

/**
 * Loads now and then again and again, but not while nobody can see the page. The first time does not wait for that: a link
 * that is opened in a new tab starts behind the others. What is too old is loaded as soon as the page is seen again.
 * `load` handles its own errors. Returns what ends it.
 */
export function repeat(load: () => Promise<void>, every: number) {
  let timer: number | undefined;
  let ended = false;
  let busy = false;
  let due = 0;
  async function run() {
    clearTimeout(timer);
    busy = true;
    await load();
    busy = false;
    if (ended) return;
    due = Date.now() + every;
    timer = window.setTimeout(next, every);
  }
  const next = () => void (!document.hidden && !busy && run());
  const leave = subscribe(() => Date.now() >= due && next());
  void run();
  return () => {
    ended = true;
    clearTimeout(timer);
    leave();
  };
}
