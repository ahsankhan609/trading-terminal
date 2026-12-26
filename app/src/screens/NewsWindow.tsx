import { useEffect, useRef, useState } from "react";
import { NewsFeed } from "@/components/NewsFeed";
import { api, type Instrument, onOtherWindow, type Settings, useLive } from "@/lib/api";
import { askedNews, onAskedNews } from "@/lib/news";
import { systemTimezone } from "@/lib/time";

/** The news in a window of its own, opened from an instrument. */
export function NewsWindow() {
  const [asked, setAsked] = useState(askedNews);
  const live = useLive(asked?.symbol ?? "");
  const [known, setKnown] = useState<{ instruments: Instrument[]; settings: Settings } | null>(null);
  const [error, setError] = useState("");
  const reload = useRef<() => Promise<void>>(async () => undefined);
  useEffect(() => onAskedNews(() => setAsked(askedNews())), []);
  useEffect(() => {
    let timer: number;
    let stopped = false;
    async function load() {
      clearTimeout(timer);
      try {
        const [instruments, settings] = await Promise.all([api.instruments(), api.settings()]);
        if (stopped) return;
        document.documentElement.dataset.accent = settings.accent;
        document.documentElement.style.fontSize = `${settings.font_size}px`;
        setKnown({ instruments, settings });
      } catch (e) {
        if (stopped) return;
        setError((e as Error).message);
        timer = window.setTimeout(load, 1000);
      }
    }
    reload.current = load;
    void load();
    const ignore = onOtherWindow(() => void load());
    return () => {
      stopped = true;
      clearTimeout(timer);
      ignore();
    };
  }, []);
  if (!known) return <p className="p-4">{error || "Loading."}</p>;
  const { instruments, settings } = known;
  return (
    <NewsFeed
      key={JSON.stringify(asked)}
      asked={asked}
      instruments={instruments}
      live={live}
      timezone={settings.timezone ?? systemTimezone}
      off={settings.news_off}
      onAdd={async (symbol) => {
        await api.addInstrument({ symbol, source: "icmarkets" });
        await reload.current();
      }}
      onOff={async (news_off) => setKnown({ instruments, settings: await api.saveSettings({ news_off }) })}
    />
  );
}
