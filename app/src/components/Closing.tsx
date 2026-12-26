/**
 * Closing. The X only fades the window out, and Quit shows the saving screen first. The desktop app
 * ends after a few seconds even when nothing here answers (closing.rs).
 */
import { invoke, isTauri } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { useEffect, useState } from "react";
import { saveDrawings } from "@/chart/useDrawings";
import { Backdrop } from "@/components/Backdrop";
import { Logo } from "@/components/Logo";
import { Progress, Steps } from "@/components/Steps";
import { api, type StartupStep, written } from "@/lib/api";
import { moves } from "@/lib/look";
import { cn } from "@/lib/utils";

/** Listens for the X and for Quit, in the main window. True once the app is being ended. */
export function useClosing() {
  const [quitting, setQuitting] = useState(false);
  useEffect(() => {
    if (!isTauri()) return;
    let timer = 0;
    const faded = listen("closing", () => {
      const page = document.documentElement;
      page.toggleAttribute("data-closing", true);
      clearTimeout(timer);
      // The window is hidden by then, so the page is there again when it is opened.
      timer = window.setTimeout(() => page.removeAttribute("data-closing"), 600);
    });
    const ended = listen("quitting", () => {
      document.documentElement.removeAttribute("data-closing");
      setQuitting(true);
    });
    return () => {
      clearTimeout(timer);
      void faded.then((end) => end());
      void ended.then((end) => end());
    };
  }, []);
  return quitting;
}

/** Shorter than the limit of the desktop app, so that the fade is still seen. */
const LIMIT = 4500;
/** So that each step can be seen. */
const SHOWN = 250;
const FADE = 320;

type Work = { id: string; name: string; run: () => Promise<{ ok: boolean; message: string }> };

const WORK: Work[] = [
  {
    id: "drawings",
    name: "Drawings",
    run: async () => ((await saveDrawings()) ? { ok: true, message: "Saved." } : { ok: false, message: "Kept on this laptop, and saved at the next start." }),
  },
  {
    id: "settings",
    name: "Settings",
    run: async () => {
      await written();
      return { ok: true, message: "Your last changes are stored." };
    },
  },
  { id: "database", name: "Database", run: () => api.finishWriting() },
  { id: "metatrader", name: "MetaTrader 5", run: () => api.closeMetatrader() },
];

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

export function Closing() {
  const [steps, setSteps] = useState<StartupStep[]>(() => WORK.map((w) => ({ id: w.id, name: w.name, state: "waiting", message: "" })));
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    let stopped = false;
    let ended = 0;
    const end = () => {
      if (stopped || ended) return;
      setLeaving(true);
      ended = window.setTimeout(() => isTauri() && void invoke("finish_quit"), moves() ? FADE : 0);
    };
    const limit = window.setTimeout(end, LIMIT);
    const put = (id: string, state: StartupStep["state"], message: string) =>
      !stopped && setSteps((all) => all.map((s) => (s.id === id ? { ...s, state, message } : s)));
    async function run() {
      for (const { id, name, run } of WORK) {
        if (stopped || ended) return;
        put(id, "working", "");
        const [answer] = await Promise.all([
          run().catch(() => ({ ok: false, message: `${name} did not answer.` })),
          wait(moves() ? SHOWN : 0),
        ]);
        put(id, answer.ok ? "ok" : "error", answer.message);
      }
      await wait(moves() ? 500 : 200);
      end();
    }
    void run();
    return () => {
      stopped = true;
      clearTimeout(limit);
      clearTimeout(ended);
    };
  }, []);

  const done = steps.filter((s) => s.state === "ok" || s.state === "error").length;
  return (
    <div className={cn("enter relative h-full overflow-hidden transition-opacity duration-300", leaving && "opacity-0")}>
      <Backdrop />
      <div className="relative flex h-full flex-col items-center justify-center gap-4 overflow-y-auto px-6 py-4">
        <Logo className="h-12 w-12 shrink-0" />
        <h1 className="text-[1.5rem] font-semibold tracking-tight">Saving your work</h1>
        <div className="w-full max-w-lg">
          <Progress done={done} of={steps.length} label="Saving" />
        </div>
        <Steps steps={steps} label="Saving" />
      </div>
    </div>
  );
}
