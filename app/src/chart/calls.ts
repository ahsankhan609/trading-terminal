import type { Logical } from "lightweight-charts";
import { type Attached, Drawing, type Target } from "@/chart/drawings";
import type { Feed } from "@/chart/feed";
import type { Side } from "@/lib/predictions";

const GAP = 7; // pixels between a candle and its mark
const REACH = 11; // so near the mouse has to be
const DAY = 86400;

export type CallMark = { id: number; time: number; side: Side; live: boolean };
type Spot = CallMark & { x: number; y: number };

/** What a model said, at the candle of its day: a triangle below it for Buy, above it for Sell, and a dot for Hold. */
export class CallMarks extends Drawing {
  protected override readonly layer = "top";
  private marks: CallMark[] = [];
  private open: number | null = null;
  private spots: Spot[] = [];

  constructor(
    private readonly feed: Feed,
    private readonly colours: { buy: string; sell: string; hold: string; background: string; ring: string },
  ) {
    super();
  }

  set(marks: CallMark[], open: number | null) {
    this.marks = marks;
    this.open = open;
    this.redraw();
  }

  /** The mark under the mouse, where it was drawn last. */
  near(x: number, y: number) {
    let best: Spot | null = null;
    let least = REACH;
    for (const spot of this.spots) {
      const far = Math.hypot(spot.x - x, spot.y - y);
      if (far < least) [best, least] = [spot, far];
    }
    return best;
  }

  spotOf(id: number | null) {
    return this.spots.find((s) => s.id === id);
  }

  protected draw(target: Target, { chart, series }: Attached) {
    const range = chart.timeScale().getVisibleLogicalRange();
    const { bars, seconds } = this.feed;
    this.spots = [];
    if (!range || !bars.length) return;
    // On a half day the short candles end some hours before the usual close.
    const end = bars.at(-1)!.bar[0] + (seconds < DAY ? DAY : seconds);
    const size = Math.max(3, Math.min(6.5, chart.timeScale().options().barSpacing * 0.55));
    target.useMediaCoordinateSpace(({ context }) => {
      context.lineWidth = 1.5;
      context.lineJoin = "round";
      for (const mark of this.marks) {
        // The candle that ends with the close, and not the next one.
        const index = Math.min(bars.length - 1, this.feed.indexOf(mark.time - 1));
        if (index < 0 || mark.time > end || index < range.from - 1 || index > range.to + 1) continue;
        const bar = bars[index]?.bar;
        const x = chart.timeScale().logicalToCoordinate(index as Logical);
        const edge = bar && series.priceToCoordinate(mark.side === "sell" ? bar[2] : bar[3]);
        if (x === null || edge === null || edge === undefined) continue;
        const down = mark.side === "sell";
        const y = edge + (down ? -1 : 1) * (GAP + size);
        this.spots.push({ ...mark, x, y });
        const colour = this.colours[mark.side];
        context.beginPath();
        if (mark.side === "hold") context.arc(x, y, Math.max(1.5, size / 3), 0, 2 * Math.PI);
        else {
          const tip = down ? size : -size;
          context.moveTo(x, y + tip);
          context.lineTo(x + size, y - tip * 0.8);
          context.lineTo(x - size, y - tip * 0.8);
          context.closePath();
        }
        context.fillStyle = mark.live ? colour : this.colours.background;
        context.strokeStyle = colour;
        context.fill();
        context.stroke();
        if (mark.id === this.open) {
          context.beginPath();
          context.arc(x, y, size + 5, 0, 2 * Math.PI);
          context.strokeStyle = this.colours.ring;
          context.stroke();
        }
      }
    });
  }
}
