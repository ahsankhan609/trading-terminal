import type { Settings } from "@/lib/api";

const KEPT = "look";

/** For what is drawn on a canvas, which does not take the font from the page. */
export const CHART_FONT = '"Inter Variable", "Segoe UI", sans-serif';

type Look = Pick<Settings, "accent" | "font_size" | "movement">;

function show({ accent, font_size, movement }: Partial<Look>) {
  const page = document.documentElement;
  if (accent) page.dataset.accent = accent;
  if (movement) page.dataset.movement = movement;
  if (font_size) page.style.fontSize = `${font_size}px`;
}

/** Colour, text size and movement as chosen in Settings. Every window uses it. */
export function applyLook({ accent, font_size, movement }: Look) {
  show({ accent, font_size, movement });
  localStorage.setItem(KEPT, JSON.stringify({ accent, font_size, movement }));
}

/**
 * The look of the last time, because the settings come only when the database answers.
 * It also stops all movement while the window is hidden.
 */
export function startLook() {
  try {
    show(JSON.parse(localStorage.getItem(KEPT) ?? "{}") as Partial<Look>);
  } catch {
    localStorage.removeItem(KEPT);
  }
  const hidden = () => document.documentElement.toggleAttribute("data-hidden", document.visibilityState !== "visible");
  document.addEventListener("visibilitychange", hidden);
  hidden();
}

/** Whether something may move now. */
export const moves = () => document.documentElement.dataset.movement !== "off" && !matchMedia("(prefers-reduced-motion: reduce)").matches;
