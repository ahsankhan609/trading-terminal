import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  ISeriesPrimitiveAxisView,
  SeriesAttachedParameter,
  Logical,
  Time,
  UTCTimestamp,
} from "lightweight-charts";
import type { Feed } from "@/chart/feed";
import { tradingDay } from "@/lib/bars";

export type Attached = SeriesAttachedParameter<Time>;
export type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

/** Anything drawn on the chart that is not a candle, a line or a bar. */
export abstract class Drawing implements ISeriesPrimitive<Time> {
  protected on: Attached | null = null;
  protected readonly layer: "bottom" | "top" = "bottom";
  private readonly views: IPrimitivePaneView[] = [
    { zOrder: () => this.layer, renderer: () => ({ draw: (target) => this.on && this.draw(target, this.on) }) },
  ];

  attached(on: Attached) {
    this.on = on;
  }

  detached() {
    this.on = null;
  }

  redraw() {
    this.on?.requestUpdate();
  }

  paneViews() {
    return this.views;
  }

  protected abstract draw(target: Target, on: Attached): void;
}

/** A line at each place where the candles of an older source end and those of a newer one begin. */
export class SourceChange extends Drawing {
  constructor(
    private readonly feed: Feed,
    private readonly main: string,
    private readonly look: { colour: string; background: string; font: string; height: number },
  ) {
    super();
  }

  protected draw(target: Target, { chart }: Attached) {
    const half = chart.timeScale().options().barSpacing / 2;
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.strokeStyle = this.look.colour;
      context.font = this.look.font;
      context.textBaseline = "bottom";
      context.setLineDash([4, 4]);
      const labels: { text: string; x: number; y: number; align: CanvasTextAlign }[] = [];
      this.feed.older.forEach(({ source, until }, i) => {
        const first = this.feed.find(until);
        const middle = first && chart.timeScale().timeToCoordinate(first.at as UTCTimestamp);
        if (middle === null || middle === undefined) return;
        const x = Math.round(middle - half) + 0.5;
        const y = mediaSize.height - 8 - i * this.look.height; // two lines can be close together
        context.beginPath();
        context.moveTo(x, 0);
        context.lineTo(x, mediaSize.height);
        context.stroke();
        labels.push({ text: `${source} ←`, x: x - 8, y, align: "right" });
        labels.push({ text: `→ ${this.feed.older[i - 1]?.source ?? this.main}`, x: x + 8, y, align: "left" });
      });
      for (const { text, x, y, align } of labels) {
        const width = context.measureText(text).width;
        context.fillStyle = this.look.background;
        context.fillRect(align === "right" ? x - width : x, y - this.look.height, width, this.look.height);
        context.fillStyle = this.look.colour;
        context.textAlign = align;
        context.fillText(text, x, y);
      }
    });
  }
}

const LEAST_DAY = 24; // pixels. Narrower days would fill the chart with lines

/** A dotted line where each trading day begins, on candles that are shorter than a day. One for each pane. */
export class DayStarts extends Drawing {
  private readonly colour = getComputedStyle(document.documentElement).getPropertyValue("--strong").trim();

  constructor(private readonly feed: Feed) {
    super();
  }

  protected draw(target: Target, { chart }: Attached) {
    const scale = chart.timeScale();
    const range = scale.getVisibleLogicalRange();
    if (!range || this.feed.seconds >= 86400) return;
    const { bars } = this.feed;
    const half = scale.options().barSpacing / 2;
    const starts: number[] = [];
    const last = Math.min(bars.length - 1, Math.ceil(range.to));
    for (let i = Math.max(1, Math.floor(range.from)); i <= last; i++) {
      if (tradingDay(bars[i]!.bar[0]) === tradingDay(bars[i - 1]!.bar[0])) continue;
      const middle = scale.logicalToCoordinate(i as Logical);
      if (middle !== null) starts.push(Math.round(middle - half) + 0.5);
    }
    if (starts.length > 1 && (starts.at(-1)! - starts[0]!) / (starts.length - 1) < LEAST_DAY) return;
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.strokeStyle = this.colour;
      context.lineWidth = 1;
      context.setLineDash([2, 3]);
      context.beginPath();
      for (const x of starts) {
        context.moveTo(x, 0);
        context.lineTo(x, mediaSize.height);
      }
      context.stroke();
    });
  }
}

export type BandPoint = { at: number; a: number | null; b: number | null };

/** Fills the space between two lines. With two colours, the higher line decides which one. */
export class Band extends Drawing {
  constructor(
    private readonly points: () => BandPoint[],
    private readonly colours: () => { above: string; below: string },
  ) {
    super();
  }

  protected draw(target: Target, { chart, series }: Attached) {
    const range = chart.timeScale().getVisibleLogicalRange();
    if (!range) return;
    const shown = this.points().slice(Math.max(0, Math.floor(range.from) - 1), Math.max(0, Math.ceil(range.to) + 2));
    const { above, below } = this.colours();
    target.useMediaCoordinateSpace(({ context }) => {
      let part: { x: number; a: number; b: number }[] = [];
      let up = true;
      const fill = () => {
        if (part.length > 1) {
          context.fillStyle = (up ? above : below) + "24";
          context.beginPath();
          part.forEach(({ x, a }) => context.lineTo(x, a));
          part.reverse().forEach(({ x, b }) => context.lineTo(x, b));
          context.fill();
        }
        part = [];
      };
      for (const { at, a, b } of shown) {
        const x = chart.timeScale().timeToCoordinate(at as UTCTimestamp);
        const ya = a === null ? null : series.priceToCoordinate(a);
        const yb = b === null ? null : series.priceToCoordinate(b);
        if (x === null || ya === null || yb === null) {
          fill();
          continue;
        }
        const point = { x, a: ya, b: yb };
        const rising = a! >= b!;
        if (part.length && rising !== up) {
          part.push(point);
          fill();
        }
        up = rising;
        part.push(point);
      }
      fill();
    });
  }
}

function timeLeft(seconds: number) {
  const two = (value: number) => String(Math.floor(value)).padStart(2, "0");
  const [days, hours, minutes] = [seconds / 86400, (seconds % 86400) / 3600, (seconds % 3600) / 60];
  if (days >= 1) return `${Math.floor(days)}d ${two(hours)}h`;
  return `${hours >= 1 ? `${two(hours)}:` : ""}${two(minutes)}:${two(seconds % 60)}`;
}

/** The time until the newest candle closes, below its price on the axis. */
export class Countdown implements ISeriesPrimitive<Time> {
  /** False while the market does not trade. */
  running = false;
  private on: Attached | null = null;
  private timer = 0;
  private readonly views: ISeriesPrimitiveAxisView[];

  constructor(
    private readonly feed: Feed,
    private readonly look: { up: string; down: string },
  ) {
    const rising = () => {
      const bar = this.feed.at()?.bar;
      return !bar || bar[4] >= bar[1];
    };
    this.views = [
      {
        coordinate: () => {
          const y = this.on?.series.priceToCoordinate(this.feed.at()?.bar[4] ?? 0);
          // Just after the price itself. The chart then moves it below that label, and others further.
          return y == null ? -1000 : y + 0.1;
        },
        text: () => timeLeft(this.left()),
        textColor: () => (rising() ? "#000000" : "#ffffff"),
        backColor: () => (rising() ? this.look.up : this.look.down),
        visible: () => this.running && this.left() > 0,
        tickVisible: () => false,
      },
    ];
  }

  private left() {
    return Math.ceil((this.feed.closesAt() ?? 0) - Date.now() / 1000);
  }

  attached(on: Attached) {
    this.on = on;
    this.timer = window.setInterval(() => on.requestUpdate(), 1000);
  }

  detached() {
    this.on = null;
    clearInterval(this.timer);
  }

  priceAxisViews() {
    return this.views;
  }
}
