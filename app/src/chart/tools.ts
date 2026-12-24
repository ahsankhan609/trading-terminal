/** The drawing tools: what each one looks like, and where it can be grabbed. */

export type Tool = "trend" | "ray" | "horizontal" | "vertical" | "channel" | "rectangle" | "fib" | "text" | "measure";

/** A place on the chart that is the same in every timeframe: seconds since 1970, and a price. */
export type Anchor = { time: number; price: number };

export type Shape = { key: string; tool: Tool; points: Anchor[]; colour: string; width: number; text?: string };

export const TOOLS: { id: Tool; label: string; points: number; key?: string }[] = [
  { id: "trend", label: "Trend line", points: 2, key: "T" },
  { id: "ray", label: "Ray", points: 2 },
  { id: "horizontal", label: "Horizontal line", points: 1, key: "H" },
  { id: "vertical", label: "Vertical line", points: 1, key: "V" },
  { id: "channel", label: "Parallel channel", points: 3 },
  { id: "rectangle", label: "Rectangle", points: 2 },
  { id: "fib", label: "Fibonacci retracement", points: 2, key: "F" },
  { id: "text", label: "Text", points: 1 },
  { id: "measure", label: "Measure", points: 2 },
];

const LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

export type XY = { x: number; y: number };
export type Figure = {
  lines: [XY, XY][];
  fills: { points: XY[]; colour: string }[];
  texts: { at: XY; text: string; align: CanvasTextAlign; box?: string }[];
};

type Look = {
  width: number; // of the pane
  height: number;
  up: string;
  down: string;
  price: (value: number) => string;
  /** The number of candles and the time between two places. */
  distance: (from: Anchor, to: Anchor) => string;
};

/** What to draw for a shape whose points are at these places. It may not have all of them yet. */
export function figure({ tool, points, colour, text }: Shape, at: XY[], look: Look): Figure {
  const [a, b, c] = at;
  const found: Figure = { lines: [], fills: [], texts: [] };
  const [from, to] = points;
  if (!a || !from) return found;
  if (tool === "horizontal") found.lines.push([{ x: 0, y: a.y }, { x: look.width, y: a.y }]);
  if (tool === "vertical") found.lines.push([{ x: a.x, y: 0 }, { x: a.x, y: look.height }]);
  if (tool === "text") found.texts.push({ at: a, text: text ?? "", align: "left" });
  if (!b || !to) return found;

  const corners = [a, { x: b.x, y: a.y }, b, { x: a.x, y: b.y }];
  if (tool === "trend") found.lines.push([a, b]);
  if (tool === "ray") {
    const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const far = (Math.abs(a.x) + Math.abs(a.y) + look.width + look.height) / length + 1;
    found.lines.push([a, { x: a.x + (b.x - a.x) * far, y: a.y + (b.y - a.y) * far }]);
  }
  if (tool === "channel") {
    found.lines.push([a, b]);
    if (c) {
      const slope = b.x === a.x ? 0 : (b.y - a.y) / (b.x - a.x);
      const away = c.y - (a.y + (c.x - a.x) * slope);
      const [a2, b2] = [{ x: a.x, y: a.y + away }, { x: b.x, y: b.y + away }];
      found.lines.push([a2, b2]);
      found.fills.push({ points: [a, b, b2, a2], colour: colour + "1f" });
    }
  }
  if (tool === "rectangle") {
    corners.forEach((corner, i) => found.lines.push([corner, corners[(i + 1) % 4]!]));
    found.fills.push({ points: corners, colour: colour + "1f" });
  }
  if (tool === "fib") {
    const [left, right] = [Math.min(a.x, b.x), Math.max(a.x, b.x)];
    // The move ends at the second point, and the levels measure how much of it is taken back.
    const ys = LEVELS.map((level) => b.y + (a.y - b.y) * level);
    LEVELS.forEach((level, i) => {
      const y = ys[i]!;
      found.lines.push([{ x: left, y }, { x: right, y }]);
      const price = look.price(to.price + (from.price - to.price) * level);
      found.texts.push({ at: { x: left - 6, y }, text: `${level} (${price})`, align: "right" });
      const next = ys[i + 1];
      if (next !== undefined && i % 2 === 0) {
        const band = [{ x: left, y }, { x: right, y }, { x: right, y: next }, { x: left, y: next }];
        found.fills.push({ points: band, colour: colour + "1f" });
      }
    });
  }
  if (tool === "measure") {
    const change = to.price - from.price;
    const tone = change >= 0 ? look.up : look.down;
    const sign = change >= 0 ? "+" : "-";
    const percent = Math.abs((change / from.price) * 100).toFixed(2);
    const middle = (a.x + b.x) / 2;
    found.fills.push({ points: corners, colour: tone + "33" });
    found.lines.push([{ x: middle, y: a.y }, { x: middle, y: b.y }]);
    found.texts.push({
      at: { x: middle, y: b.y + (b.y <= a.y ? -18 : 18) },
      text: `${sign}${look.price(Math.abs(change))} (${sign}${percent}%) · ${look.distance(from, to)}`,
      align: "center",
      box: tone,
    });
  }
  return found;
}

export function distanceToLine({ x, y }: XY, [a, b]: [XY, XY]) {
  const [dx, dy] = [b.x - a.x, b.y - a.y];
  const length = dx * dx + dy * dy;
  const part = length ? Math.min(1, Math.max(0, ((x - a.x) * dx + (y - a.y) * dy) / length)) : 0;
  return Math.hypot(x - a.x - part * dx, y - a.y - part * dy);
}
