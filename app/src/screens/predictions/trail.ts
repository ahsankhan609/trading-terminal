import type { AutoscaleInfo, IChartApi, Logical } from "lightweight-charts";
import { type Attached, Drawing, type Target } from "@/chart/drawings";
import { nextDays, type Said, type Step } from "@/lib/predictions";

const MARKS = 12; // pixels from the top to the middle of the marks. TradingView's logo is at the bottom.
const TEST = 0.45; // a test is paler than a live prediction

/** The range that was said for one day, and whether the price was in it. */
export type Mark = { step: Step; range: Said; ends: string; inside: boolean | null; late: boolean };
export type Colours = { range: string; inside: string; outside: string; open: string; late: string; card: string; chosen: string };

/** The days on which 1, 2 and 3 trading days after a prediction are over. `days` are those of the chart. */
export function endsOf(step: Step, days: string[]): string[] {
  const ends: string[] = [];
  for (const ahead of [1, 2, 3]) {
    const before = ends.at(-1) ?? step.day;
    ends.push(step.results.find((r) => r.ahead === ahead)?.day ?? days.find((d) => d > before) ?? nextDays(before, 1)[0]!);
  }
  return ends;
}

export function marksOf(trail: Step[], days: string[], ahead: number): Mark[] {
  return trail.flatMap((step) => {
    const range = step.said.find((s) => s.ahead === ahead);
    if (!range) return [];
    const came = step.results.find((r) => r.ahead === ahead);
    const inside = came ? came.move >= range.low && came.move <= range.high : null;
    return [{ step, range, ends: endsOf(step, days)[ahead - 1]!, inside, late: step.results.some((r) => r.late) }];
  });
}

/** All predictions of the days on screen: a dash at both ends of each range, and a mark at the day it was made. */
export class Trail extends Drawing {
  protected override readonly layer = "top";
  private marks: Mark[] = [];
  private places = new Map<string, number>();
  private chosen: number | null = null;
  private shown = { lines: true, marks: true };

  constructor(private readonly colours: Colours) {
    super();
  }

  /** `days` are all places on the time axis. */
  set(marks: Mark[], days: string[]) {
    this.marks = marks;
    this.places = new Map(days.map((day, i) => [day, i]));
    this.redraw();
  }

  show(shown: { lines: boolean; marks: boolean }, chosen: number) {
    this.shown = shown;
    this.chosen = chosen;
    this.redraw();
  }

  autoscaleInfo(from: Logical, to: Logical): AutoscaleInfo | null {
    if (!this.shown.lines) return null;
    const prices = this.marks.flatMap(({ step, range, ends }) => {
      const place = this.places.get(ends);
      return place === undefined || place < from || place > to ? [] : [step.close * Math.exp(range.low), step.close * Math.exp(range.high)];
    });
    return prices.length ? { priceRange: { minValue: Math.min(...prices), maxValue: Math.max(...prices) } } : null;
  }

  private x(chart: IChartApi, day: string) {
    const place = this.places.get(day);
    return place === undefined ? null : chart.timeScale().logicalToCoordinate(place as Logical);
  }

  protected draw(target: Target, { chart, series }: Attached) {
    const spacing = chart.timeScale().options().barSpacing;
    target.useMediaCoordinateSpace(({ context, mediaSize: { width } }) => {
      const half = Math.max(1, spacing * 0.35);
      for (const { step, range, ends, inside, late } of this.marks) {
        context.globalAlpha = step.live ? 1 : TEST;
        const end = this.x(chart, ends);
        if (this.shown.lines && end !== null && end > -spacing && end < width + spacing) {
          context.fillStyle = this.colours.range;
          for (const move of [range.low, range.high]) {
            const y = series.priceToCoordinate(step.close * Math.exp(move));
            if (y !== null) context.fillRect(end - half, y - 1, 2 * half, 2);
          }
        }
        const x = this.x(chart, step.day);
        if (!this.shown.marks || x === null || x < -spacing || x > width + spacing) continue;
        const [y, size] = [MARKS, Math.max(1.5, Math.min(4.5, spacing * 0.35))];
        const colour = late ? this.colours.late : inside === null ? this.colours.open : inside ? this.colours.inside : this.colours.outside;
        context.beginPath();
        context.arc(x, y, size, 0, 2 * Math.PI);
        context.lineWidth = 2;
        context.strokeStyle = colour;
        context.fillStyle = inside === null || late ? this.colours.card : colour;
        context.fill();
        context.stroke();
        if (step.id !== this.chosen) continue;
        context.globalAlpha = 1;
        context.beginPath();
        context.arc(x, y, size + 4, 0, 2 * Math.PI);
        context.lineWidth = 1.5;
        context.strokeStyle = this.colours.chosen;
        context.stroke();
      }
      context.globalAlpha = 1;
    });
  }
}
