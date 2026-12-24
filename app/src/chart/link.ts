import type { Timeframe } from "@/lib/api";

/** What the charts of one tab have in common. */
export type Sync = { symbol: boolean; timeframe: boolean; crosshair: boolean; range: boolean };

/**
 * The start of a candle. Sources start their day at different hours, so candles of a day and longer
 * have their date too, and are compared by that.
 */
export type Moment = { time: number; date: number | null };

/** A place below the mouse. There is no price outside the pane with the prices. */
export type Point = { moment: Moment; price: number | null; symbol: string };

/** The candles on screen, in times, so that a chart with other candles can show the same. */
export type View = {
  timeframe: Timeframe;
  from: Moment;
  to: Moment;
  /** The part of a candle after `to`, so that a slow scroll is smooth in both charts. */
  part: number;
  count: number;
  /** The empty candles after the newest one, or null when that is not on screen. */
  room: number | null;
};

export type Member = {
  point: (point: Point | null) => void;
  follow: (view: View) => void;
  view: () => View | null;
};

/** Passes the crosshair and the time range of the chart below the mouse on to the others in its tab. */
export class Link {
  /** The chart that the user is working with. The others follow, and never answer. */
  lead = "";
  private sync: Sync | null = null;
  private readonly members = new Map<string, Member>();

  join(key: string, member: Member) {
    this.members.set(key, member);
    return () => {
      if (this.members.get(key) === member) this.members.delete(key);
    };
  }

  set(sync: Sync) {
    const before = this.sync;
    this.sync = sync;
    if (before?.crosshair && !sync.crosshair) this.others().forEach((m) => m.point(null));
    if (before && !before.range) this.align();
  }

  point(from: string, point: Point | null) {
    if (this.sync?.crosshair && from === this.lead) this.others().forEach((m) => m.point(point));
  }

  view(from: string, view: View | null) {
    if (view && this.sync?.range && from === this.lead) this.others().forEach((m) => m.follow(view));
  }

  /** Shows the range of the leading chart in all of them, for example after one has loaded. */
  align() {
    this.view(this.lead, this.members.get(this.lead)?.view() ?? null);
  }

  private others() {
    return [...this.members].flatMap(([key, member]) => (key === this.lead ? [] : [member]));
  }
}
