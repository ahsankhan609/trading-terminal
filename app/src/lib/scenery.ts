/**
 * The photo and the quote of the start screen. It shows before anything answers, so both were kept on
 * this laptop the last time, and the screen does without them when there are none.
 */
import { useEffect, useState, useSyncExternalStore } from "react";
import { api, type Photo, type Saying } from "@/lib/api";

type Kept = {
  photo?: Photo;
  /** The day it was asked for: a new one is asked on another day. */
  day?: string;
  /** The photo that Unsplash still has to be told about, and the last one that it was told about. */
  shown?: string;
  told?: string;
  sayings?: Saying[];
  read?: number;
};

const KEPT = "start-scenery";
const READ_AGAIN = 30 * 24 * 3600_000; // the quotes change seldom

let kept: Kept | undefined;
const listeners = new Set<() => void>();

function read(): Kept {
  if (!kept) {
    try {
      kept = JSON.parse(localStorage.getItem(KEPT) ?? "{}") as Kept;
    } catch {
      kept = {};
    }
  }
  return kept;
}

function keep(part: Partial<Kept>) {
  kept = { ...read(), ...part };
  localStorage.setItem(KEPT, JSON.stringify(kept));
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

async function loadPhoto() {
  const today = new Date().toDateString();
  if (read().photo && read().day === today) return;
  const { key, photo } = await api.photo();
  if (!key) return keep({ photo: undefined, day: undefined });
  if (!photo) return; // the one of the last time stays
  new Image().src = photo.url; // into the browser's cache, for the next start
  keep({ photo, day: today });
}

async function tellUnsplash() {
  const { shown, told } = read();
  if (!shown || shown === told) return;
  await api.photoUsed(shown);
  keep({ told: shown });
}

/** The start screen says that the photo is on it. */
export function photoShown({ download }: Photo) {
  keep({ shown: download });
  tellUnsplash().catch(() => undefined); // told later, when the backend answers
}

/** The key of Unsplash was saved or removed. */
export function photoKeyChanged() {
  keep({ photo: undefined, day: undefined });
  loadPhoto().catch(() => undefined);
}

async function loadSayings() {
  const { sayings, read: at = 0 } = read();
  if (sayings?.length && Date.now() - at < READ_AGAIN) return;
  const found = await api.sayings();
  if (found.length) keep({ sayings: found, read: Date.now() });
}

export function useScenery(connected: boolean) {
  const { photo, sayings } = useSyncExternalStore(subscribe, read);
  const [pick] = useState(Math.random); // the same quote for as long as the app runs
  useEffect(() => {
    if (!connected) return;
    // What cannot be read now stays as it was.
    for (const load of [tellUnsplash, loadPhoto, loadSayings]) load().catch(() => undefined);
  }, [connected]);
  return { photo, quote: sayings?.[Math.floor(pick * sayings.length)] };
}
