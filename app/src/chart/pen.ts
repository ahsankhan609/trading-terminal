import type { IPrimitivePaneView, ISeriesPrimitiveAxisView, Logical } from "lightweight-charts";
import { type Attached, Drawing, type Target } from "@/chart/drawings";
import type { Feed } from "@/chart/feed";
import { isShown, settingOf } from "@/chart/settings";
import { type Anchor, type Bar, distanceToLine, type Figure, figure, infoOf, isInside, type Look as Place, type Shape, type Tool, type XY } from "@/chart/tools";
import { Volumes } from "@/chart/volume";

const NEAR = 6; // pixels
const HANDLE = 5;
const MAGNET = 40;
const HANDLES = "#4da3ff";
const DASHES = { solid: [], dashed: [6, 5], dotted: [2, 3] };

/** What the user has chosen beside the chart. */
export type PenState = { shapes: Shape[]; selected: string | null; tool: Tool | null; magnet: boolean; hidden: boolean };

type Listener = {
  onShapes: (shapes: Shape[]) => void;
  onSelect: (key: string | null) => void;
  /** The tool was used, or put away. */
  onDone: () => void;
  /** A new text must be written there. */
  onWrite: (at: Anchor, place: XY) => void;
  /** The settings of a shape are wanted. */
  onOpen: (shape: Shape) => void;
  /** What a new one looks like. */
  onNew: (tool: Tool) => Pick<Shape, "settings" | "frames">;
};

type Look = {
  up: string;
  down: string;
  muted: string;
  fontFamily: string;
  fontSize: number;
  textHeight: number;
  background: string;
  price: (value: number) => string;
  decimals: number;
};

/** The user's own lines and texts on the price: drawing them, and the mouse that moves them. */
export class Pen extends Drawing {
  private state: PenState = { shapes: [], selected: null, tool: null, magnet: false, hidden: false };
  private draft: Shape | null = null; // still missing its last point, which follows the mouse
  private pressed: XY | null = null; // where the mouse went down for the newest point of the draft
  private measured: Shape | null = null; // disappears with the next click
  private moved: Shape | null = null; // a shape while it is dragged
  private drag: { shape: Shape; handle: number; from: Anchor } | null = null;
  private mouse: XY | null = null;
  private axis: ISeriesPrimitiveAxisView[] = [];
  /** What is on screen now. The layer behind the candles is drawn first, and then only with changes. */
  private frame: { shape: Shape; found: Figure }[] = [];
  private readonly layers: IPrimitivePaneView[] = [
    { zOrder: () => "bottom", renderer: () => ({ draw: (target) => this.draw(target) }) },
    { zOrder: () => "top", renderer: () => ({ draw: (target) => this.drawTop(target) }) },
  ];
  private readonly volumes: Volumes;
  private readonly measure = document.createElement("canvas").getContext("2d")!;

  constructor(
    private readonly feed: Feed,
    private readonly box: HTMLElement,
    private readonly style: Look,
    private readonly listener: Listener,
  ) {
    super();
    this.volumes = new Volumes(feed, () => this.redraw());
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
    this.volumes.stop();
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
    return { time: this.feed.timeAt(Math.round(index)), price: Number(price.toFixed(this.style.decimals)) };
  }

  /** The mouse on the pane with the prices, or null when it is somewhere else. */
  private inside(event: MouseEvent): XY | null {
    if (!this.on) return null;
    const box = this.box.getBoundingClientRect();
    const { width, height } = this.on.chart.paneSize(0);
    const [x, y] = [event.clientX - box.left, event.clientY - box.top];
    return x >= 0 && y >= 0 && x < width && y < height ? { x, y } : null;
  }

  private look(): Place {
    const { chart, series } = this.on!;
    const { width, height } = chart.paneSize(0);
    const scale = chart.timeScale();
    const range = scale.getVisibleLogicalRange();
    return {
      ...this.style,
      width,
      height,
      range: [Math.floor(range?.from ?? 0), Math.ceil(range?.to ?? 0)],
      x: (index) => scale.logicalToCoordinate(index as Logical),
      y: (price) => series.priceToCoordinate(price),
      indexOf: (time) => this.feed.indexOf(time),
      distance: (from, to) => {
        const bars = this.feed.indexOf(to.time) - this.feed.indexOf(from.time);
        const minutes = Math.round(Math.abs(to.time - from.time) / 60);
        const [days, hours] = [Math.floor(minutes / 1440), Math.floor((minutes % 1440) / 60)];
        const time = days ? `${days}d${hours ? ` ${hours}h` : ""}` : `${hours ? `${hours}h ` : ""}${minutes % 60}m`;
        return `${bars} candles, ${time}`;
      },
      widthOf: ({ lines, ...font }) => {
        const context = this.measure;
        context.font = this.font(font);
        return Math.max(...lines.map((line) => context.measureText(line).width));
      },
      average: (shape) => this.volumes.average(shape),
      profile: (shape) => this.volumes.profile(shape, this.ticksOf(shape)),
      days: (shape) => this.volumes.days(shape, this.ticksOf(shape)),
      tick: 10 ** -this.style.decimals,
    };
  }

  /** How many ticks make a row of the height that is wanted on screen, as a round number. */
  private ticksOf(shape: Shape) {
    const { series } = this.on!;
    const [top, bottom] = [series.coordinateToPrice(0), series.coordinateToPrice(100)];
    if (top === null || bottom === null) return 1;
    const wanted = (Math.abs(top - bottom) / 100) * Number(settingOf(shape, "rowHeight").value) * 10 ** this.style.decimals;
    const size = 10 ** Math.floor(Math.log10(Math.max(1, wanted)));
    return Math.min(100_000, [1, 2, 5, 10].map((n) => n * size).find((n) => n >= wanted) ?? 1);
  }

  private font({ size, bold, italic }: { size?: number; bold?: boolean; italic?: boolean }) {
    return `${italic ? "italic " : ""}${bold ? "bold " : ""}${size ?? this.style.fontSize}px ${this.style.fontFamily}`;
  }

  private figure(shape: Shape): Figure | null {
    const at = shape.points.map((p) => this.place(p));
    return !this.on || at.some((p) => !p) ? null : figure(shape, at as XY[], this.look());
  }

  /** The drawing at this place, the newest first, and which of its points. */
  private find(mouse: XY): { shape: Shape; handle: number } | null {
    if (this.state.hidden) return null;
    const { shapes, selected } = this.state;
    const drawn = this.frame.filter((f) => shapes.includes(f.shape));
    for (const { shape, found } of [...drawn.filter((f) => f.shape.key === selected), ...drawn.toReversed()]) {
      const handle = found.handles.findIndex((p) => Math.hypot(p.x - mouse.x, p.y - mouse.y) <= HANDLE + 3);
      if (handle >= 0 && (shape.key === selected || shape.tool !== "text")) return { shape, handle };
      const onLine = found.lines.some(({ points }) => points.some((p, i) => i > 0 && distanceToLine(mouse, points[i - 1]!, p) <= NEAR));
      if (onLine || found.areas.some((area) => isInside(mouse, area))) return { shape, handle: -1 };
    }
    return null;
  }

  hitTest(x: number, y: number) {
    const item = (cursorStyle: string, externalId: string) => ({ cursorStyle, externalId, zOrder: "top" as const });
    if (this.state.tool) return item("crosshair", "tool");
    const found = this.find({ x, y });
    return found && item(found.handle >= 0 && !found.shape.locked ? "grab" : "pointer", found.shape.key);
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
    if (found && !found.shape.locked && found.shape.points.length) {
      event.stopPropagation();
      event.preventDefault();
      this.drag = { ...found, from: at };
    }
  };

  private add(tool: Tool, at: Anchor, mouse: XY) {
    // The last point of a draft follows the mouse. A click puts it down.
    const points = [...(this.draft?.points.slice(0, -1) ?? []), at];
    const shape = this.draft ?? { key: crypto.randomUUID(), tool, points, ...this.listener.onNew(tool) };
    if (points.length < infoOf(tool).points) {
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
        const price = Number((p.price + at.price - from.price).toFixed(this.style.decimals));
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
    const shape = mouse && !this.state.tool && this.find(mouse)?.shape;
    if (!shape) return;
    event.stopPropagation();
    this.listener.onOpen(shape);
  };

  // ---------------------------------------------------------------- the picture
  private shown() {
    const shapes = this.state.hidden
      ? []
      : this.state.shapes.map((s) => (s.key === this.moved?.key ? this.moved : s)).filter((s) => isShown(s, this.feed.timeframe));
    return [...shapes, ...[this.draft, this.measured].filter((s) => s !== null)];
  }

  protected draw(target: Target) {
    this.frame = this.shown().flatMap((shape) => {
      const found = this.figure(shape);
      return found ? [{ shape, found }] : [];
    });
    target.useMediaCoordinateSpace(({ context }) => {
      for (const { found } of this.frame) paint(context, found.under);
    });
  }

  private drawTop(target: Target) {
    target.useMediaCoordinateSpace(({ context }) => {
      context.textBaseline = "middle";
      for (const { shape, found } of this.frame) {
        paint(context, found);
        for (const { at, lines, align, box, colour, ...font } of found.texts) {
          context.font = this.font(font);
          context.textAlign = align;
          const height = (font.size ?? this.style.fontSize) * 1.3;
          if (box) {
            const width = context.measureText(lines[0]!).width + (align === "center" ? 16 : 8);
            const x = at.x - (align === "center" ? width / 2 : align === "right" ? width - 4 : 4);
            context.fillStyle = box;
            context.fillRect(x, at.y - height / 2 - 1, width, height + 2);
          }
          context.fillStyle = colour;
          lines.forEach((line, i) => context.fillText(line, at.x, at.y + (i - (lines.length - 1) / 2) * height));
        }
        if (shape.key !== this.state.selected && shape !== this.draft) continue;
        for (const { x, y } of found.handles) {
          context.beginPath();
          context.arc(x, y, HANDLE, 0, 2 * Math.PI);
          context.fillStyle = this.style.background;
          context.fill();
          context.lineWidth = 2;
          context.strokeStyle = HANDLES;
          context.stroke();
        }
      }
    });
  }

  /** What the axis says for a shape: a price, which can still change, and its colour. */
  private pricesOf(shape: Shape): { price: () => number | undefined; colour: string }[] {
    const colourOf = (id: string) => settingOf(shape, id).colour!.slice(0, 7);
    if (shape.tool === "horizontal") return [{ price: () => shape.points[0]!.price, colour: colourOf("line") }];
    if (!settingOf(shape, "label").on) return [];
    if (shape.tool === "avwap") return [{ price: () => this.volumes.average(shape).values.at(-1)?.average, colour: colourOf("line") }];
    if (shape.tool !== "profile" && shape.tool !== "daily") return [];
    return (["poc", "vah", "val", "vwap"] as const)
      .filter((id) => settingOf(shape, id).on)
      .map((id) => ({ price: () => this.frameOf(shape)?.[id], colour: colourOf(id) }));
  }

  /** The profile that is drawn, or that of the newest day. */
  private frameOf(shape: Shape) {
    if (!this.on) return null;
    return shape.tool === "daily" ? this.volumes.days(shape, this.ticksOf(shape)).data.at(-1) : this.volumes.profile(shape, this.ticksOf(shape)).data;
  }

  private labels() {
    this.axis = this.shown()
      .flatMap((s) => this.pricesOf(s))
      .map(({ price, colour }) => ({
        coordinate: () => this.on?.series.priceToCoordinate(price() ?? NaN) ?? -1000,
        text: () => price()?.toFixed(this.style.decimals) ?? "", // like the other prices there
        textColor: () => (isLight(colour) ? "#000000" : "#ffffff"),
        backColor: () => colour,
        visible: () => price() !== undefined,
        tickVisible: () => price() !== undefined,
      }));
  }

  override paneViews() {
    return this.layers;
  }

  priceAxisViews() {
    return this.axis;
  }
}

function isLight(colour: string) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(colour.slice(i, i + 2), 16));
  return r! * 0.3 + g! * 0.59 + b! * 0.11 > 140;
}

function paint(context: CanvasRenderingContext2D, { fills, bars, lines }: Figure["under"]) {
  context.lineJoin = "round";
  for (const { points, colour } of fills) {
    context.fillStyle = colour;
    context.beginPath();
    points.forEach(({ x, y }) => context.lineTo(x, y));
    context.fill();
  }
  for (const bar of bars) paintBar(context, bar);
  for (const { points, stroke } of lines) {
    context.strokeStyle = stroke.colour;
    context.lineWidth = stroke.width;
    context.setLineDash(DASHES[stroke.dash]);
    context.beginPath();
    points.forEach(({ x, y }) => context.lineTo(x, y));
    context.stroke();
  }
  context.setLineDash([]);
}

function paintBar(context: CanvasRenderingContext2D, { x, y, width, height, colour, stroke, fade, toRight }: Bar) {
  if (stroke) {
    context.strokeStyle = stroke;
    context.lineWidth = 1;
    return context.strokeRect(x + 0.5, y + 0.5, Math.max(0, width - 1), Math.max(0, height - 1));
  }
  context.fillStyle = colour;
  if (fade) {
    const strength = colour.length > 7 ? parseInt(colour.slice(7), 16) : 255;
    const tip = colour.slice(0, 7) + Math.round(strength * (1 - fade)).toString(16).padStart(2, "0");
    const shade = toRight ? context.createLinearGradient(x, 0, x + width, 0) : context.createLinearGradient(x + width, 0, x, 0);
    shade.addColorStop(0, colour);
    shade.addColorStop(1, tip);
    context.fillStyle = shade;
  }
  context.fillRect(x, y, width, height);
}
