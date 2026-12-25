/** The drawing tools: what each one looks like, and where it can be grabbed. */

import { addDays, addProfile } from "@/chart/profile";
import { type Dash, type Frames, type Setting, settingOf, type Looks } from "@/chart/settings";
import type { Average, Days, Profile } from "@/chart/volume";

export type Tool =
  | "trend" | "ray" | "horizontal" | "vertical" | "channel" | "rectangle" | "fib" | "text" | "measure" | "avwap" | "profile" | "daily";

/** A place on the chart that is the same in every timeframe: seconds since 1970, and a price. */
export type Anchor = { time: number; price: number };

export type Shape = {
  key: string;
  tool: Tool;
  points: Anchor[];
  settings: Looks;
  /** The timeframes it is on. Without it, all of them. */
  frames?: Frames;
  text?: string;
  /** It cannot be moved with the mouse. */
  locked?: boolean;
};

type ToolInfo = {
  id: Tool;
  label: string;
  points: number;
  key?: string;
  /** What of its points can be typed. */
  typed: ("price" | "time")[];
};

const BOTH: ToolInfo["typed"] = ["price", "time"];

export const TOOLS: (ToolInfo & { id: Exclude<Tool, "daily"> })[] = [
  { id: "trend", label: "Trend line", points: 2, key: "T", typed: BOTH },
  { id: "ray", label: "Ray", points: 2, typed: BOTH },
  { id: "horizontal", label: "Horizontal line", points: 1, key: "H", typed: ["price"] },
  { id: "vertical", label: "Vertical line", points: 1, key: "V", typed: ["time"] },
  { id: "channel", label: "Parallel channel", points: 3, typed: BOTH },
  { id: "rectangle", label: "Rectangle", points: 2, typed: BOTH },
  { id: "fib", label: "Fibonacci retracement", points: 2, key: "F", typed: BOTH },
  { id: "avwap", label: "Anchored VWAP", points: 1, key: "W", typed: ["time"] },
  { id: "profile", label: "Fixed range volume profile", points: 2, key: "P", typed: ["time"] },
  { id: "text", label: "Text", points: 1, typed: BOTH },
  { id: "measure", label: "Measure", points: 2, typed: BOTH },
];

/** It draws itself, so it is added like an indicator. */
export const DAILY: ToolInfo = { id: "daily", label: "Daily volume profile", points: 0, typed: [] };

export const infoOf = (tool: Tool) => (tool === "daily" ? DAILY : TOOLS.find((t) => t.id === tool)!);

const LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
export const LINE_HEIGHT = 1.3;
export const GAP = 6; // between a text and what it belongs to

export type XY = { x: number; y: number };
export type Box = { x: number; y: number; width: number; height: number };
type Stroke = { colour: string; width: number; dash: Dash };
type Words = {
  at: XY;
  lines: string[];
  align: CanvasTextAlign;
  colour: string;
  size?: number;
  bold?: boolean;
  italic?: boolean;
  /** The colour behind it. */
  box?: string;
};
/** A row of a profile. It can get weaker to its tip, on the side where it points to. */
export type Bar = Box & { colour: string; stroke?: string; fade?: number; toRight?: boolean };
export type Figure = {
  fills: { points: XY[]; colour: string }[];
  bars: Bar[];
  lines: { points: XY[]; stroke: Stroke }[];
  texts: Words[];
  /** The same behind the candles. */
  under: Pick<Figure, "fills" | "bars" | "lines">;
  /** Where it can be taken with the mouse, besides its lines. */
  areas: Box[];
  /** Where its points are shown. */
  handles: XY[];
};

export type Look = {
  width: number; // of the pane
  height: number;
  up: string;
  down: string;
  muted: string;
  background: string;
  textHeight: number;
  /** The smallest step of the price. */
  tick: number;
  price: (value: number) => string;
  /** The number of candles and the time between two places. */
  distance: (from: Anchor, to: Anchor) => string;
  x: (index: number) => number | null;
  y: (price: number) => number | null;
  /** The place on the time axis. */
  indexOf: (time: number) => number;
  /** The first and the last place on screen. */
  range: [number, number];
  widthOf: (words: Omit<Words, "at" | "align" | "colour">) => number;
  average: (shape: Shape) => Average;
  profile: (shape: Shape) => Profile;
  days: (shape: Shape) => Days;
};

export const strokeOf = ({ colour = "#ffffff", width = 1, dash = "solid" }: Setting): Stroke => ({ colour, width, dash });
const boxOf = (a: XY, b: XY): Box => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(a.x - b.x), height: Math.abs(a.y - b.y) });
export const cornersOf = ({ x, y, width, height }: Box): XY[] => [
  { x, y },
  { x: x + width, y },
  { x: x + width, y: y + height },
  { x, y: y + height },
];
export const isInside = ({ x, y }: XY, b: Box) => x >= b.x && x <= b.x + b.width && y >= b.y && y <= b.y + b.height;

/** What to draw for a shape whose points are at these places. It may not have all of them yet. */
export function figure(shape: Shape, at: XY[], look: Look): Figure {
  const { tool, points, text } = shape;
  const [a, b, c] = at;
  const [from, to] = points;
  const found: Figure = { lines: [], fills: [], bars: [], texts: [], areas: [], handles: at, under: { lines: [], fills: [], bars: [] } };
  if (tool === "daily") addDays(found, shape, look);
  if (!a || !from) return found;
  const set = (id: string) => settingOf(shape, id);
  const draw = (setting: Setting, ...points: XY[]) => {
    if (setting.on !== false) found.lines.push({ points, stroke: strokeOf(setting) });
  };
  const paint = (setting: Setting, points: XY[]) => {
    if (setting.on !== false) found.fills.push({ points, colour: setting.colour! });
  };
  const words = () => {
    const { colour = "#ffffff", value } = set("text");
    return { lines: (text ?? "").split("\n"), colour, size: Number(value), bold: set("bold").on, italic: set("italic").on };
  };

  if (tool === "horizontal") draw(set("line"), { x: 0, y: a.y }, { x: look.width, y: a.y });
  if (tool === "vertical") draw(set("line"), { x: a.x, y: 0 }, { x: a.x, y: look.height });
  if (tool === "text") {
    const own = words();
    const height = own.lines.length * own.size * LINE_HEIGHT;
    found.texts.push({ at: a, align: "left", ...own });
    found.areas.push({ x: a.x - 4, y: a.y - height / 2, width: look.widthOf(own) + 8, height });
  }
  if (tool === "avwap") addAverage(found, shape, look);
  if (!b || !to) return found;

  if (tool === "profile") {
    const { data, error } = look.profile(shape);
    if (error) note(found, a, error, look);
    if (data) {
      const [top, bottom] = [data.low + data.up.length * data.step, data.low].map((price) => look.y(price) ?? 0) as [number, number];
      found.handles = [{ x: a.x, y: a.x <= b.x ? top : bottom }, { x: b.x, y: a.x <= b.x ? bottom : top }];
      addProfile(found, shape, data, Math.min(a.x, b.x), Math.max(a.x, b.x), look);
    }
  }
  const extend = set("extend").value;
  const [toLeft, toRight] = [extend === "left" || extend === "both", extend === "right" || extend === "both"];
  if (tool === "trend" || tool === "ray") {
    const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const far = (Math.abs(a.x) + Math.abs(a.y) + look.width + look.height) / length + 1;
    const beyond = (p: XY, q: XY) => ({ x: p.x + (q.x - p.x) * far, y: p.y + (q.y - p.y) * far });
    const [left, right] = a.x <= b.x ? [toLeft, toRight] : [toRight, toLeft];
    draw(set("line"), left && tool === "trend" ? beyond(b, a) : a, right || tool === "ray" ? beyond(a, b) : b);
  }
  if (tool === "channel") {
    draw(set("line"), a, b);
    if (c) {
      const slope = b.x === a.x ? 0 : (b.y - a.y) / (b.x - a.x);
      const away = c.y - (a.y + (c.x - a.x) * slope);
      const beside = (part: number) => [a, b].map(({ x, y }) => ({ x, y: y + away * part }));
      const [a2, b2] = beside(1);
      paint(set("background"), [a, b, b2!, a2!]);
      draw(set("middle"), ...beside(0.5));
      draw(set("line"), a2!, b2!);
    }
  }
  if (tool === "rectangle") {
    const own = boxOf(a, b);
    const left = toLeft ? 0 : own.x;
    const right = toRight ? Math.max(look.width, own.x + own.width) : own.x + own.width;
    const box = { ...own, x: Math.min(left, own.x), width: right - Math.min(left, own.x) };
    const corners = cornersOf(box);
    const middle = box.y + box.height / 2;
    paint(set("background"), corners);
    if (set("background").on) found.areas.push(box);
    draw(set("middle"), { x: box.x, y: middle }, { x: box.x + box.width, y: middle });
    const border = set("border");
    // Without a border it can still be taken at its edges.
    draw({ ...border, on: true, colour: border.on ? border.colour : "#00000000" }, ...corners, corners[0]!);
    if (text) addText(found, words(), box, String(set("vertical").value), String(set("horizontal").value));
  }
  if (tool === "fib") {
    const { x: left, width } = boxOf(a, b);
    const line = set("line");
    // The move ends at the second point, and the levels measure how much of it is taken back.
    const ys = LEVELS.map((level) => b.y + (a.y - b.y) * level);
    LEVELS.forEach((level, i) => {
      const y = ys[i]!;
      draw(line, { x: left, y }, { x: left + width, y });
      const price = look.price(to.price + (from.price - to.price) * level);
      if (set("labels").on) found.texts.push({ at: { x: left - GAP, y }, lines: [`${level} (${price})`], align: "right", colour: line.colour! });
      const next = ys[i + 1];
      if (next !== undefined && i % 2 === 0) paint(set("background"), cornersOf(boxOf({ x: left, y }, { x: left + width, y: next })));
    });
  }
  if (tool === "measure") {
    const change = to.price - from.price;
    const tone = change >= 0 ? look.up : look.down;
    const sign = change >= 0 ? "+" : "-";
    const percent = Math.abs((change / from.price) * 100).toFixed(2);
    const middle = (a.x + b.x) / 2;
    found.fills.push({ points: cornersOf(boxOf(a, b)), colour: tone + "33" });
    draw({ colour: tone, width: 2 }, { x: middle, y: a.y }, { x: middle, y: b.y });
    found.texts.push({
      at: { x: middle, y: b.y + (b.y <= a.y ? -18 : 18) },
      lines: [`${sign}${look.price(Math.abs(change))} (${sign}${percent}%) · ${look.distance(from, to)}`],
      align: "center",
      colour: look.background,
      box: tone,
    });
  }
  return found;
}

function addText(found: Figure, words: Omit<Words, "at" | "align">, box: Box, vertical: string, horizontal: string) {
  const half = (words.lines.length * words.size! * LINE_HEIGHT) / 2;
  const x = { left: box.x + GAP, center: box.x + box.width / 2, right: box.x + box.width - GAP }[horizontal]!;
  const y = { inside: box.y + box.height / 2, top: box.y - half - 2, bottom: box.y + box.height + half + 2 }[vertical]!;
  found.texts.push({ ...words, at: { x, y }, align: horizontal as CanvasTextAlign });
}

export const note = (found: Figure, at: XY, text: string, look: Look) =>
  found.texts.push({ at: { x: at.x + 10, y: at.y }, lines: [text], align: "left", colour: look.muted });

function addAverage(found: Figure, shape: Shape, look: Look) {
  const { index, start, values, error } = look.average(shape);
  const [a] = found.handles;
  const place = (at: number, price: number): XY | null => {
    const [x, y] = [look.x(at), look.y(price)];
    return x === null || y === null ? null : { x, y };
  };
  found.handles = [(start === null ? null : place(index, start)) ?? a!];
  if (error) return note(found, found.handles[0]!, error, look);
  const mode = settingOf(shape, "mode").value;
  const shown = values.slice(Math.max(0, look.range[0] - (values[0]?.index ?? 0) - 1), Math.max(0, look.range[1] - (values[0]?.index ?? 0) + 2));
  const path = (multiplier: number) =>
    shown.flatMap(({ index, average, deviation }) => place(index, average + multiplier * (mode === "percent" ? average / 100 : deviation)) ?? []);
  for (const n of [3, 2, 1]) {
    const { on, value } = settingOf(shape, `multiplier${n}`);
    if (!on) continue;
    const [lower, upper] = [path(-Number(value)), path(Number(value))];
    const background = settingOf(shape, `background${n}`);
    if (background.on) found.fills.push({ points: [...upper, ...lower.toReversed()], colour: background.colour! });
    for (const [id, points] of [[`lower${n}`, lower], [`upper${n}`, upper]] as const) {
      const band = settingOf(shape, id);
      if (band.on) found.lines.push({ points, stroke: strokeOf(band) });
    }
  }
  found.lines.push({ points: path(0), stroke: strokeOf(settingOf(shape, "line")) });
}

export function distanceToLine({ x, y }: XY, a: XY, b: XY) {
  const [dx, dy] = [b.x - a.x, b.y - a.y];
  const length = dx * dx + dy * dy;
  const part = length ? Math.min(1, Math.max(0, ((x - a.x) * dx + (y - a.y) * dy) / length)) : 0;
  return Math.hypot(x - a.x - part * dx, y - a.y - part * dy);
}
