import type { ISeriesPrimitiveAxisView, Logical } from "lightweight-charts";
import { type Attached, Drawing, type Target } from "@/chart/drawings";
import type { Feed } from "@/chart/feed";
import { type Anchor, distanceToLine, type Figure, figure, type Shape, type Tool, TOOLS, type XY } from "@/chart/tools";

const NEAR = 6; // pixels
const HANDLE = 5;
const MAGNET = 40;

/** What the user has chosen beside the chart. */
export type PenState = { shapes: Shape[]; selected: string | null; tool: Tool | null; magnet: boolean; hidden: boolean };

type Listener = {
  onShapes: (shapes: Shape[]) => void;
  onSelect: (key: string | null) => void;
  /** The tool was used, or put away. */
  onDone: () => void;
  /** Text must be written there: a new one, or that of a shape. */
  onWrite: (at: Anchor, place: XY, shape?: Shape) => void;
};

type Look = {
  up: string;
  down: string;
  font: string;
  textHeight: number;
  background: string;
  colour: string; // of new drawings
  price: (value: number) => string;
  decimals: number;
};

/** The user's own lines and texts on the price: drawing them, and the mouse that moves them. */
export class Pen extends Drawing {
  protected override readonly layer = "top";
  private state: PenState = { shapes: [], selected: null, tool: null, magnet: false, hidden: false };
  private draft: Shape | null = null; // still missing its last point, which follows the mouse
  private pressed: XY | null = null; // where the mouse went down for the newest point of the draft
  private measured: Shape | null = null; // disappears with the next click
  private moved: Shape | null = null; // a shape while it is dragged
  private drag: { shape: Shape; handle: number; from: Anchor } | null = null;
  private mouse: XY | null = null;
  private axis: ISeriesPrimitiveAxisView[] = [];

  constructor(
    private readonly feed: Feed,
    private readonly box: HTMLElement,
    private readonly look: Look,
    private readonly listener: Listener,
  ) {
    super();
  }

  override attached(on: Attached) {
    super.attached(on);
    // Before the chart itself gets them, so that it does not move while something is drawn.
    this.box.addEventListener("mousedown", this.down, true);
    this.box.addEventListener("dblclick", this.double, true);
    window.addEventListener("mousemove", this.move);
    window.addEventListener("mouseup", this.up);
  }

  override detached() {
    super.detached();
    this.box.removeEventListener("mousedown", this.down, true);
    this.box.removeEventListener("dblclick", this.double, true);
    window.removeEventListener("mousemove", this.move);
    window.removeEventListener("mouseup", this.up);
  }

  set(state: PenState) {
    if (state.tool !== this.state.tool) this.draft = null;
    if (state.tool) this.measured = null;
    this.state = state;
    this.moved = null;
    this.labels();
    this.redraw();
  }

  /** Escape: leaves the drawing that is not finished. Returns false when there was nothing. */
  cancel() {
    const something = this.draft ?? this.measured;
    this.draft = this.measured = null;
    this.redraw();
    return Boolean(something);
  }

  // ---------------------------------------------------------------- places
  private place({ time, price }: Anchor): XY | null {
    if (!this.on) return null;
    const x = this.on.chart.timeScale().logicalToCoordinate(this.feed.indexOf(time) as Logical);
    const y = this.on.series.priceToCoordinate(price);
    return x === null || y === null ? null : { x, y };
  }

  private anchor({ x, y }: XY): Anchor | null {
    if (!this.on) return null;
    const index = this.on.chart.timeScale().coordinateToLogical(x);
    let price: number | null = this.on.series.coordinateToPrice(y);
    if (index === null || price === null) return null;
    if (this.state.magnet) {
      const bar = this.feed.bars[Math.round(index)]?.bar;
      const near = (bar?.slice(1, 5) as number[] | undefined)
        ?.map((value) => ({ value, away: Math.abs((this.on!.series.priceToCoordinate(value) ?? 1e9) - y) }))
        .sort((a, b) => a.away - b.away)[0];
      if (near && near.away <= MAGNET) price = near.value;
    }
    return { time: this.feed.timeAt(Math.round(index)), price: Number(price.toFixed(this.look.decimals)) };
  }

  /** The mouse on the pane with the prices, or null when it is somewhere else. */
  private inside(event: MouseEvent): XY | null {
    if (!this.on) return null;
    const box = this.box.getBoundingClientRect();
    const { width, height } = this.on.chart.paneSize(0);
    const [x, y] = [event.clientX - box.left, event.clientY - box.top];
    return x >= 0 && y >= 0 && x < width && y < height ? { x, y } : null;
  }

  private figure(shape: Shape): { at: XY[]; figure: Figure } | null {
    const at = shape.points.map((p) => this.place(p));
    if (!this.on || at.some((p) => !p)) return null;
    const { width, height } = this.on.chart.paneSize(0);
    const distance = (from: Anchor, to: Anchor) => {
      const bars = this.feed.indexOf(to.time) - this.feed.indexOf(from.time);
      const minutes = Math.round(Math.abs(to.time - from.time) / 60);
      const [days, hours] = [Math.floor(minutes / 1440), Math.floor((minutes % 1440) / 60)];
      const time = days ? `${days}d${hours ? ` ${hours}h` : ""}` : `${hours ? `${hours}h ` : ""}${minutes % 60}m`;
      return `${bars} candles, ${time}`;
    };
    return { at: at as XY[], figure: figure(shape, at as XY[], { width, height, ...this.look, distance }) };
  }

  /** The drawing at this place, the newest first, and which of its points. */
  private find(mouse: XY): { shape: Shape; handle: number } | null {
    if (this.state.hidden) return null;
    const { shapes, selected } = this.state;
    const first = shapes.filter((s) => s.key === selected);
    for (const shape of [...first, ...shapes.toReversed()]) {
      const found = this.figure(shape);
      if (!found) continue;
      const handle = found.at.findIndex((p) => Math.hypot(p.x - mouse.x, p.y - mouse.y) <= HANDLE + 3);
      if (handle >= 0 && (shape.key === selected || shape.tool !== "text")) return { shape, handle };
      if (found.figure.lines.some((line) => distanceToLine(mouse, line) <= NEAR)) return { shape, handle: -1 };
      if (shape.tool === "text") {
        const { x, y } = found.at[0]!;
        const width = this.widthOf(shape.text ?? "");
        const inside = mouse.x >= x - 4 && mouse.x <= x + width + 4 && Math.abs(mouse.y - y) <= this.look.textHeight / 2 + 3;
        if (inside) return { shape, handle: -1 };
      }
    }
    return null;
  }

  private widthOf(text: string) {
    const context = document.createElement("canvas").getContext("2d")!;
    context.font = this.look.font;
    return context.measureText(text).width;
  }

  hitTest(x: number, y: number) {
    const item = (cursorStyle: string, externalId: string) => ({ cursorStyle, externalId, zOrder: "top" as const });
    if (this.state.tool) return item("crosshair", "tool");
    const found = this.find({ x, y });
    return found && item(found.handle >= 0 ? "grab" : "pointer", found.shape.key);
  }

  // ---------------------------------------------------------------- the mouse
  private down = (event: MouseEvent) => {
    const mouse = this.inside(event);
    if (!mouse || event.button !== 0) return;
    this.measured = null;
    this.redraw();
    const at = this.anchor(mouse);
    if (!at) return;
    const { tool } = this.state;
    if (tool) {
      event.stopPropagation();
      event.preventDefault();
      if (tool === "text") this.listener.onWrite(at, mouse);
      else this.add(tool, at, mouse);
      return;
    }
    const found = this.find(mouse);
    if ((found?.shape.key ?? null) !== this.state.selected) this.listener.onSelect(found?.shape.key ?? null);
    if (found) {
      event.stopPropagation();
      event.preventDefault();
      this.drag = { ...found, from: at };
    }
  };

  private add(tool: Tool, at: Anchor, mouse: XY) {
    // The last point of a draft follows the mouse. A click puts it down.
    const points = [...(this.draft?.points.slice(0, -1) ?? []), at];
    const shape = this.draft ?? { key: crypto.randomUUID(), tool, points, colour: this.look.colour, width: 2 };
    if (points.length < TOOLS.find((t) => t.id === tool)!.points) {
      this.pressed = mouse;
      this.draft = { ...shape, points: [...points, at] };
      this.redraw();
      return;
    }
    this.draft = this.pressed = null;
    const done = { ...shape, points };
    if (tool !== "measure") {
      this.listener.onShapes([...this.state.shapes, done]);
      this.listener.onSelect(done.key);
    }
    else this.measured = done;
    this.listener.onDone();
  }

  private move = (event: MouseEvent) => {
    if (!this.draft && !this.drag) return;
    const box = this.box.getBoundingClientRect();
    this.mouse = { x: event.clientX - box.left, y: event.clientY - box.top };
    const at = this.anchor(this.mouse);
    if (!at) return;
    if (this.draft) this.draft = { ...this.draft, points: [...this.draft.points.slice(0, -1), at] };
    else if (this.drag) {
      const { shape, handle, from } = this.drag;
      const steps = this.feed.indexOf(at.time) - this.feed.indexOf(from.time);
      const points = shape.points.map((p, i) => {
        if (handle >= 0) return i === handle ? at : p;
        const price = Number((p.price + at.price - from.price).toFixed(this.look.decimals));
        return { time: steps ? this.feed.timeAt(this.feed.indexOf(p.time) + steps) : p.time, price };
      });
      this.moved = { ...shape, points };
      this.labels();
    }
    this.redraw();
  };

  private up = (event: MouseEvent) => {
    if (this.drag) {
      const moved = this.moved;
      this.drag = null;
      if (moved) this.listener.onShapes(this.state.shapes.map((s) => (s.key === moved.key ? moved : s)));
    }
    // Press, drag and release draws a line too, not only two clicks.
    const mouse = this.inside(event);
    const from = this.pressed;
    this.pressed = null;
    if (!this.draft || !from || !mouse || Math.hypot(mouse.x - from.x, mouse.y - from.y) < 8) return;
    const at = this.anchor(mouse);
    if (at) this.add(this.draft.tool, at, mouse);
    this.pressed = null;
  };

  private double = (event: MouseEvent) => {
    const mouse = this.inside(event);
    const shape = mouse && this.find(mouse)?.shape;
    if (shape?.tool === "text") this.listener.onWrite(shape.points[0]!, this.place(shape.points[0]!)!, shape);
  };

  // ---------------------------------------------------------------- the picture
  private shown() {
    const shapes = this.state.hidden ? [] : this.state.shapes.map((s) => (s.key === this.moved?.key ? this.moved : s));
    return [...shapes, ...[this.draft, this.measured].filter((s) => s !== null)];
  }

  protected draw(target: Target) {
    target.useMediaCoordinateSpace(({ context }) => {
      context.font = this.look.font;
      context.textBaseline = "middle";
      for (const shape of this.shown()) {
        const found = this.figure(shape);
        if (!found) continue;
        for (const { points, colour } of found.figure.fills) {
          context.fillStyle = colour;
          context.beginPath();
          points.forEach(({ x, y }) => context.lineTo(x, y));
          context.fill();
        }
        context.strokeStyle = shape.colour;
        context.lineWidth = shape.width;
        for (const [a, b] of found.figure.lines) {
          context.beginPath();
          context.moveTo(a.x, a.y);
          context.lineTo(b.x, b.y);
          context.stroke();
        }
        for (const { at, text, align, box } of found.figure.texts) {
          context.textAlign = align;
          if (box) {
            const width = context.measureText(text).width + 16;
            context.fillStyle = box;
            context.fillRect(at.x - width / 2, at.y - this.look.textHeight / 2 - 2, width, this.look.textHeight + 4);
          }
          context.fillStyle = box ? this.look.background : shape.colour;
          context.fillText(text, at.x, at.y);
        }
        if (shape.key !== this.state.selected && shape !== this.draft) continue;
        for (const { x, y } of found.at) {
          context.beginPath();
          context.arc(x, y, HANDLE, 0, 2 * Math.PI);
          context.fillStyle = this.look.background;
          context.fill();
          context.lineWidth = 2;
          context.stroke();
        }
      }
    });
  }

  /** The price of every horizontal line, on the axis. */
  private labels() {
    this.axis = this.shown()
      .filter((s) => s.tool === "horizontal")
      .map(({ points, colour }) => ({
        coordinate: () => this.on?.series.priceToCoordinate(points[0]!.price) ?? -1000,
        text: () => points[0]!.price.toFixed(this.look.decimals), // like the other prices there
        textColor: () => this.look.background,
        backColor: () => colour,
      }));
  }

  priceAxisViews() {
    return this.axis;
  }
}
