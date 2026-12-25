/** What can be set on each drawing, and what a new one starts with. */

import type { Shape, Tool } from "@/chart/tools";
import type { Timeframe } from "@/lib/api";
import { secondsOf } from "@/lib/bars";

export type Dash = "solid" | "dashed" | "dotted";

/** One row of the settings. Which parts it uses depends on the kind of field. */
export type Setting = { on?: boolean; colour?: string; width?: number; dash?: Dash; value?: number | string };
export type Looks = Record<string, Setting>;

export type Tab = "Inputs" | "Style" | "Colours" | "Lines" | "Analysis" | "Labels" | "Text";
export type Field = {
  id: string;
  tab: Tab;
  label: string;
  kind: "line" | "fill" | "number" | "choice" | "check" | "clock";
  start: Setting;
  /** It can be switched off, and "on" says whether it is. */
  optional?: boolean;
  /** For numbers. */
  min?: number;
  max?: number;
  whole?: boolean;
  options?: [value: string, label: string][];
  /** Only asked for when another setting is on, or has one of these values. */
  when?: [id: string, ...values: string[]];
};

const BLUE = "#4da3ff";
const line = (id: string, label: string, start: Setting, optional = false): Field => ({
  id, tab: "Style", label, kind: "line", optional, start: { on: true, width: 2, dash: "solid", ...start },
});
const fill = (id: string, label: string, colour: string, on = true): Field => ({
  id, tab: "Style", label, kind: "fill", optional: true, start: { on, colour },
});
const colour = (id: string, label: string, colour: string): Field => ({ id, tab: "Style", label, kind: "fill", start: { colour } });
const number = (id: string, tab: Tab, label: string, value: number, min: number, max: number, whole = true): Field => ({
  id, tab, label, kind: "number", start: { value }, min, max, whole,
});
const choice = (id: string, tab: Tab, label: string, options: [string, string][], value = options[0]![0]): Field => ({
  id, tab, label, kind: "choice", start: { value }, options,
});
const check = (id: string, tab: Tab, label: string, on: boolean): Field => ({ id, tab, label, kind: "check", start: { on } });
const multiplier = (n: number): Field => ({
  ...number(`multiplier${n}`, "Inputs", `Bands multiplier #${n}`, n, 0.1, 100, false), optional: true, start: { on: false, value: n },
});

const EXTEND = choice("extend", "Style", "Extend", [
  ["none", "Don't extend"],
  ["left", "Extend left"],
  ["right", "Extend right"],
  ["both", "Extend both"],
]);
const LINE = line("line", "Line", { colour: BLUE });
const TEXT: Field[] = [
  { id: "text", tab: "Text", label: "Text", kind: "number", start: { colour: "#ffffff", value: 14 }, min: 8, max: 60, whole: true },
  check("bold", "Text", "Bold", false),
  check("italic", "Text", "Italic", false),
];

const on = (field: Field, ...when: [string, ...string[]]): Field => ({ ...field, when });
const at = (tab: Tab, field: Field): Field => ({ ...field, tab });
const optional = (field: Field, on = false): Field => ({ ...field, optional: true, start: { ...field.start, on } });
const BOUGHT = "#12b41c";
const SOLD = "#6a1fb5";
const reach = (id: string, label: string) => choice(id, "Lines", label, [["none", "Not longer"], ["touch", "Until touched"], ["edge", "To the edge"]]);
const band = (n: number, value: number, shown: boolean): Field =>
  on(optional(number(`band${n}`, "Lines", `Band ${n} (deviations)`, value, 0.1, 10, false), shown), "developingVwap");

/** After Deepcharts, with the names and rules of TradingView where both have the same. */
const PROFILE: Field[] = [
  choice("layout", "Inputs", "Rows", [["zoom", "By zoom"], ["rows", "Number of rows"], ["ticks", "Ticks per row"]]),
  on(number("rowHeight", "Inputs", "Height of a row (pixels)", 4, 1, 60), "layout", "zoom"),
  on(number("size", "Inputs", "Row size", 200, 1, 100_000), "layout", "rows", "ticks"),
  check("grouped", "Inputs", "POC, value area and peaks from these rows", false),
  choice("volume", "Inputs", "Volume", [["total", "Total"], ["split", "Up/Down"], ["delta", "Delta"], ["percent", "Delta %"]]),
  number("share", "Inputs", "Value area volume (%)", 68, 1, 100, false),
  check("delta", "Inputs", "Delta beside the profile", true),
  on(choice("deltaSide", "Inputs", "Side of the delta", [["opposite", "Opposite side"], ["same", "Same side"]]), "delta"),
  choice("hours", "Inputs", "Hours that count", [
    ["all", "All hours"],
    ["newyork", "New York 9:30–16:00"],
    ["london", "London 8:00–16:30"],
    ["tokyo", "Tokyo 9:00–15:00"],
    ["own", "My own hours"],
  ]),
  on({ id: "from", tab: "Inputs", label: "From (your time)", kind: "clock", start: { value: "09:00" } }, "hours", "own"),
  on({ id: "to", tab: "Inputs", label: "To (your time)", kind: "clock", start: { value: "17:00" } }, "hours", "own"),

  check("histogram", "Style", "Volume profile", true),
  choice("look", "Style", "Drawn as", [["solid", "Solid"], ["hollow", "Hollow"], ["line", "Line"], ["combined", "Solid with outline"]]),
  on(line("outline", "Outline", { colour: "#b2b5be", width: 1 }), "look", "hollow", "line", "combined"),
  number("width", "Style", "Width (% of the box)", 40, 1, 100),
  on(number("deltaWidth", "Style", "Delta width (% of the box)", 25, 1, 100), "delta"),
  choice("placement", "Style", "Placement", [["left", "Left"], ["right", "Right"]]),
  number("rowFade", "Style", "Rows fade to the tip (%)", 0, 0, 100),
  check("above", "Style", "In front of the candles", false),
  fill("strip", "Strip at the base", "#b2b5be80", false),
  fill("areaStrip", "Value area at the base", "#5f9ea0", false),
  fill("background", "Background", "#2962ff14", false),

  choice("colours", "Colours", "Colours", [
    ["palette", "Palette"],
    ["fading", "Fading colour"],
    ["ranges", "One for each range"],
    ["fixed", "One colour"],
    ["sides", "Up and down"],
  ]),
  on(choice("palette", "Colours", "Palette", [
    ["thermal", "Thermal"],
    ["cyan", "Cyan – amber"],
    ["indigo", "Indigo – violet – gold"],
    ["heat", "Heatmap (blue – red)"],
  ]), "colours", "palette"),
  on(choice("colourBy", "Colours", "Colour follows", [["volume", "Volume"], ["delta", "Delta"], ["percent", "Delta %"]]), "colours", "palette", "fading", "ranges"),
  on(choice("fading", "Colours", "Fades in", [["intensity", "Intensity"], ["opacity", "Opacity"]]), "colours", "fading"),
  on(at("Colours", colour("fixed", "Colour", "#2f8fc4")), "colours", "fading", "fixed"),
  ...(["#17405c", "#2380b8", "#8fb7c4", "#d9a032"] as const).map((c, i) => on(at("Colours", fill(`range${i + 1}`, `Range ${i + 1}`, c)), "colours", "ranges")),
  on(choice("rangesBy", "Colours", "Ranges start at", [["auto", "25, 50 and 75% of the most"], ["own", "My own numbers"]]), "colours", "ranges"),
  ...[60, 120, 180].map((n, i) => on(number(`start${i + 2}`, "Colours", `Range ${i + 2} from`, n, 0, 1e12, false), "rangesBy", "own")),
  ...([["up", "Up volume", "#b2b5be80"], ["down", "Down volume", "#b2b5be80"], ["areaUp", "Value area up", "#b2b5be"], ["areaDown", "Value area down", "#b2b5be"]] as const)
    .map(([id, label, c]) => on(at("Colours", colour(id, label, c)), "colours", "sides")),
  at("Colours", fill("outside", "Outside the value area", "#8c7f45")),
  on(number("outsideShown", "Colours", "Outside: visible (%)", 60, 15, 100), "outside"),
  at("Colours", colour("deltaUp", "Delta: more bought", BOUGHT)),
  at("Colours", colour("deltaDown", "Delta: more sold", SOLD)),
  check("deltaFade", "Colours", "Weak delta is darker", true),

  at("Lines", line("poc", "POC", { colour: "#e815d8", width: 1, dash: "dashed" }, true)),
  at("Lines", fill("pocRow", "Row of the POC", "#e815d8")),
  reach("pocExtend", "POC goes on"),
  at("Lines", line("developingPoc", "Developing POC", { on: false, colour: "#e815d8", width: 1 }, true)),
  at("Lines", fill("shift", "Places where the POC stood", "#e815d859", false)),
  on(number("shiftTicks", "Lines", "A shift is more than (ticks)", 4, 1, 100_000), "shift"),
  at("Lines", line("vah", "VAH", { colour: "#5f9ea0", width: 1, dash: "dashed" }, true)),
  at("Lines", line("val", "VAL", { colour: "#5f9ea0", width: 1, dash: "dashed" }, true)),
  reach("areaExtend", "VAH and VAL go on"),
  at("Lines", line("developingArea", "Developing VA", { on: false, colour: "#5f9ea0", width: 1 }, true)),
  at("Lines", line("vwap", "VWAP", { colour: "#ffe600", width: 1, dash: "dashed" }, true)),
  at("Lines", fill("vwapRow", "Row of the VWAP", "#ffe600")),
  reach("vwapExtend", "VWAP goes on"),
  at("Lines", line("developingVwap", "Developing VWAP", { on: false, colour: "#ffe600" }, true)),
  band(1, 1, true),
  band(2, 1.5, false),
  band(3, 2, true),
  band(4, 2.5, false),
  band(5, 3, true),
  on(at("Lines", line("bandUpper", "Upper bands", { colour: "#a678c8", width: 1 }, true)), "developingVwap"),
  on(at("Lines", line("bandLower", "Lower bands", { colour: "#5fe05f", width: 1 }, true)), "developingVwap"),
  number("developingAfter", "Lines", "Developing begins after (minutes)", 0, 0, 100_000),

  at("Analysis", line("curve", "Curve along the edge", { colour: "#d0d0d8" }, true)),
  at("Analysis", line("thin", "Little volume (LVN)", { colour: "#d96a00", width: 3 }, true)),
  choice("smoothBy", "Analysis", "Smoothing is", [["one", "The same everywhere"], ["two", "By the volume"]]),
  on(number("smooth", "Analysis", "Smoothing (rows)", 4, 0, 12), "smoothBy", "one"),
  on(number("smoothHigh", "Analysis", "With much volume (rows)", 8, 0, 12), "smoothBy", "two"),
  on(number("smoothLow", "Analysis", "With little volume (rows)", 1, 0, 12), "smoothBy", "two"),
  at("Analysis", line("peaks", "Peaks", { on: false, colour: "#e815d8", dash: "dashed" }, true)),
  at("Analysis", line("valleys", "Valleys", { on: false, colour: "#1fa396", dash: "dashed" }, true)),
  number("sensitivity", "Analysis", "Sensitivity (more: fewer of them)", 12, 1, 100),
  number("leastPeak", "Analysis", "Volume of a peak at least", 0, 0, 1e12),
  number("mostValley", "Analysis", "Volume of a valley at most (0: any)", 0, 0, 1e12),
  check("nodesOutside", "Analysis", "Only outside the value area", false),
  check("nodeLines", "Analysis", "Lines at peaks and valleys", true),

  check("names", "Labels", "Names on the lines", true),
  check("namesPrice", "Labels", "With their prices", false),
  number("namesSize", "Labels", "Size of the names", 13, 8, 40),
  at("Labels", fill("namesBox", "Behind the names", "#10141ccc")),
  number("namesAway", "Labels", "Distance from the end (pixels)", 6, 0, 200),
  check("label", "Labels", "Prices of the lines on the axis", false),
  at("Labels", fill("values", "Numbers on the rows", "#d0d0d8", false)),
  on(choice("valuesSize", "Labels", "Size of the numbers", [["fixed", "Fixed"], ["dynamic", "Fits the row"]]), "values"),
  on(number("textSize", "Labels", "Fixed size", 10, 6, 40), "values"),
  on(number("textLeast", "Labels", "Smallest size", 7, 4, 40), "values"),
  on(number("textMost", "Labels", "Largest size", 12, 4, 40), "values"),
  at("Labels", fill("summary", "Totals below the profile", "#a8a296")),
];
const DAILY: Field[] = [
  number("days", "Inputs", "Days shown", 10, 1, 60),
  ...PROFILE.map((f) => (f.id === "summary" ? { ...f, start: { ...f.start, on: false } } : f.id === "width" ? { ...f, start: { value: 60 } } : f)),
  check("numbers", "Labels", "Number of the day (POC -1)", true),
  check("across", "Colours", "Colours compare all days", true),
];

const plain = (id: string) => ({ [id]: { on: false } });
/** Looks that come with the app. What is not named here is as in a new one. */
const TRADINGVIEW: Looks = {
  layout: { value: "rows" },
  size: { value: 200 },
  grouped: { on: true },
  volume: { value: "split" },
  colours: { value: "sides" },
  width: { value: 30 },
  delta: { on: false },
  poc: { on: true, colour: "#ffffff", width: 2, dash: "solid" },
  vah: { on: true, colour: "#f23645", width: 2, dash: "solid" },
  val: { on: true, colour: "#2962ff", width: 2, dash: "solid" },
  ...["outside", "pocRow", "vwap", "vwapRow", "curve", "thin", "names", "summary"].map(plain).reduce((all, one) => ({ ...all, ...one })),
};
const PROFILES = [
  { name: "Like Deepcharts", settings: {} },
  { name: "Like TradingView", settings: TRADINGVIEW },
];
export const BUILT_IN: Partial<Record<Tool, { name: string; settings: Looks }[]>> = { profile: PROFILES, daily: PROFILES };

/** The first colours and numbers of the rectangle, the average and the profile are the user's own from TradingView. */
export const FIELDS: Record<Tool, Field[]> = {
  trend: [LINE, EXTEND],
  ray: [LINE],
  horizontal: [LINE],
  vertical: [LINE],
  channel: [LINE, line("middle", "Middle line", { on: false, colour: BLUE, width: 1, dash: "dashed" }, true), fill("background", "Background", BLUE + "1f")],
  rectangle: [
    EXTEND,
    line("border", "Border", { on: false, colour: "#b2b5be", width: 1 }, true),
    line("middle", "Middle line", { colour: "#ffffff", dash: "dashed" }, true),
    fill("background", "Background", "#b2b5be33"),
    ...TEXT,
    choice("vertical", "Text", "Text alignment", [["inside", "Inside"], ["top", "Top"], ["bottom", "Bottom"]]),
    choice("horizontal", "Text", "Text alignment", [["center", "Center"], ["left", "Left"], ["right", "Right"]]),
  ],
  fib: [LINE, fill("background", "Background", BLUE + "1f"), check("labels", "Style", "Levels and prices", true)],
  text: TEXT.map((f) => (f.id === "text" ? { ...f, start: { ...f.start, colour: BLUE } } : f)),
  measure: [],
  avwap: [
    choice("mode", "Inputs", "Bands calculation mode", [["deviation", "Standard deviation"], ["percent", "Percentage"]]),
    multiplier(1),
    multiplier(2),
    multiplier(3),
    choice("source", "Inputs", "Source", [
      ["open", "Open"],
      ["high", "High"],
      ["low", "Low"],
      ["close", "Close"],
      ["hl2", "(H + L) / 2"],
      ["hlc3", "(H + L + C) / 3"],
      ["ohlc4", "(O + H + L + C) / 4"],
    ]),
    line("line", "VWAP", { colour: "#2962ff" }),
    line("lower1", "Lower band #1", { colour: "#00bcd4", width: 1 }, true),
    line("upper1", "Upper band #1", { colour: "#e91e63", width: 1 }, true),
    fill("background1", "Background #1", "#4caf5019", false),
    line("lower2", "Lower band #2", { colour: "#808000", width: 1 }, true),
    line("upper2", "Upper band #2", { colour: "#808000", width: 1 }, true),
    line("lower3", "Lower band #3", { colour: "#00897b", width: 1 }, true),
    line("upper3", "Upper band #3", { colour: "#00897b", width: 1 }, true),
    check("label", "Style", "Price label", true),
  ],
  profile: PROFILE,
  daily: DAILY,
};

/** A setting with everything in it, also what was added after the drawing was saved. */
export function settingOf({ tool, settings }: Pick<Shape, "tool" | "settings">, id: string): Setting {
  return { ...FIELDS[tool].find((f) => f.id === id)?.start, ...settings[id] };
}

export const startOf = (tool: Tool): Looks => Object.fromEntries(FIELDS[tool].map((f) => [f.id, f.start]));

/** Whether a setting does anything now. */
export function isAsked(shape: Pick<Shape, "tool" | "settings">, { when }: Field): boolean {
  if (!when) return true;
  const [id, ...values] = when;
  const other = FIELDS[shape.tool].find((f) => f.id === id);
  const { on, value } = settingOf(shape, id);
  return (values.length ? values.includes(String(value)) : Boolean(on)) && (!other || isAsked(shape, other));
}

/** What the colour beside the drawing changes. A profile has too many for that. */
export function mainField(tool: Tool) {
  if (tool === "profile" || tool === "daily") return undefined;
  if (tool === "rectangle") return "background";
  return FIELDS[tool].find((f) => f.kind === "line" || f.id === "text")?.id;
}

// ---------------------------------------------------------------- on which timeframes
export type FrameId = "minutes" | "hours" | "days" | "weeks" | "months";
export type Frame = { on: boolean; from: number; to: number };
/** Without one, a drawing is on all timeframes. */
export type Frames = Record<FrameId, Frame>;

export const ALL_FRAMES: Frames = {
  minutes: { on: true, from: 1, to: 59 },
  hours: { on: true, from: 1, to: 24 },
  days: { on: true, from: 1, to: 1 },
  weeks: { on: true, from: 1, to: 1 },
  months: { on: true, from: 1, to: 1 },
};

export function isShown({ frames, tool }: Pick<Shape, "frames"> & { tool?: Tool }, timeframe: Timeframe) {
  const seconds = secondsOf(timeframe);
  if (tool === "daily" && seconds >= 86400) return false; // a day would be one candle
  if (!frames) return true;
  const [id, count]: [FrameId, number] =
    seconds < 3600 ? ["minutes", seconds / 60]
    : seconds < 86400 ? ["hours", seconds / 3600]
    : [seconds === 86400 ? "days" : seconds === 7 * 86400 ? "weeks" : "months", 1];
  const { on, from, to } = frames[id];
  return on && count >= from && count <= to;
}

/** The first profiles were all grey, and one setting made all their lines longer. */
function plainProfile({ extend, ...settings }: Looks): Looks {
  const reach = { value: extend?.on ? "edge" : "none" };
  return { ...startOf("profile"), ...TRADINGVIEW, deltaFade: { on: false }, pocExtend: reach, areaExtend: reach, ...settings };
}

/** Drawings saved before there were settings had one colour and one width. */
export function upgraded(saved: Omit<Shape, "settings"> & { settings?: Looks; colour?: string; width?: number }): Shape {
  const { colour = BLUE, width = 2, ...shape } = saved;
  if (shape.settings) {
    const { tool, settings } = shape;
    const old = tool === "profile" && settings.areaUp && !settings.colours;
    return { ...shape, settings: old ? plainProfile(settings) : settings };
  }
  const settings = startOf(shape.tool);
  const look = { on: true, colour, width, dash: "solid" as const };
  if (settings.line) settings.line = look;
  if (settings.background) settings.background = { on: true, colour: colour + "1f" };
  if (shape.tool === "rectangle") Object.assign(settings, { border: look, middle: { ...look, on: false } });
  if (shape.tool === "text") settings.text = { ...settings.text, colour };
  return { ...shape, settings };
}
