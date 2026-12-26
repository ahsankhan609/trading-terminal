import { useEffect, useRef, useState } from "react";
import { NewsFeed } from "@/components/NewsFeed";
import { Shapes } from "@/components/Shapes";
import { api, type Instrument, onOtherWindow, type Settings, useLive } from "@/lib/api";
import { newsPath, onBack, show } from "@/lib/address";
import { applyLook } from "@/lib/look";
import { type Asked, askedNews, onAskedNews } from "@/lib/news";
import { systemTimezone } from "@/lib/time";

/** The news in a window of its own, opened from an instrument. */
export function NewsWindow({ asked: first }: { asked: Asked | null }) {
  const [asked, setAsked] = useState(() => first ?? askedNews());
  const live = useLive(asked?.symbol ?? "");
  const [known, setKnown] = useState<{ instruments: Instrument[]; settings: Settings } | null>(null);
  const [error, setError] = useState("");
  const reload = useRef<() => Promise<void>>(async () => undefined);
  useEffect(() => onAskedNews(() => setAsked(askedNews())), []);
  useEffect(() => {
    document.title = `${asked?.symbol ? `News about ${asked.symbol}` : "News"} · Macro Terminal`;
    if (asked) show(newsPath(asked));
  }, [asked]);
  useEffect(() => onBack((page) => page.kind === "news" && setAsked(page.asked)), []);
  useEffect(() => {
    let timer: number;
    let stopped = false;
    async function load() {
      clearTimeout(timer);
      try {
        const [instruments, settings] = await Promise.all([api.instruments(), api.settings()]);
        if (stopped) return;
        applyLook(settings);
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
  if (!known) return error ? <p className="p-4">{error}</p> : <Shapes kind="rows" count={8} className="p-4" />;
  const { instruments, settings } = known;
  return (
    <div className="h-full py-2">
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
    </div>
  );
}
