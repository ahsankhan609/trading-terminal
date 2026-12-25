import type { IChartApi } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";

const LEAVING_MS = 250; // to move the mouse from a mark to its card

/** For marks below the candles: they are placed again when the chart moves, and one has its card open. */
export function useMarks<Key>(chart: IChartApi) {
  const [, setMoved] = useState(0);
  const [open, setOpen] = useState<Key | null>(null);
  const leaving = useRef(0);

  useEffect(() => {
    const moved = () => setMoved((n) => n + 1);
    const scale = chart.timeScale();
    scale.subscribeVisibleLogicalRangeChange(moved);
    scale.subscribeSizeChange(moved);
    return () => {
      scale.unsubscribeVisibleLogicalRangeChange(moved);
      scale.unsubscribeSizeChange(moved);
      clearTimeout(leaving.current);
    };
  }, [chart]);

  useEffect(() => {
    if (open === null) return;
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(null);
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open]);

  const enter = (key: Key) => {
    clearTimeout(leaving.current);
    setOpen(() => key);
  };
  const leave = () => {
    clearTimeout(leaving.current);
    leaving.current = window.setTimeout(() => setOpen(null), LEAVING_MS);
  };
  return { open, enter, leave };
}
