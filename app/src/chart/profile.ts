/** What a volume profile looks like. */

import { type Setting, settingOf } from "@/chart/settings";
import { type Box, cornersOf, type Figure, GAP, type Look, note, type Shape, strokeOf, type XY } from "@/chart/tools";
import type { DayProfile, VolumeProfile } from "@/lib/api";

type Rgb = [number, number, number];
type Extra = { name?: string; most?: Most };
/** The largest numbers, of one profile or of all days. */
type Most = { total: number; delta: number };

const PALETTES: Record<string, string[]> = {
  thermal: ["#13334a", "#1b6594", "#3ba0d0", "#a5b8ae", "#d9a032"],
  cyan: ["#0d3b40", "#14838c", "#3cc8d0", "#c9bf85", "#ffb000"],
  indigo: ["#241a5e", "#4b35b8", "#8a4fd0", "#c480a8", "#e8b830"],
  heat: ["#1a2f9c", "#1e88e5", "#26bfa0", "#f5cf35", "#e53935"],
};
const WEAKEST = 0.25; // how much of its colour the weakest row keeps
const STRIP = 3; // pixels
const LEVELS = ["poc", "vah", "val", "vwap"] as const;

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const signed = (value: number, format = (v: number) => compact.format(v)) => `${value >= 0 ? "+" : "-"}${format(Math.abs(value))}`;
const greatest = (values: number[]) => values.reduce((most, v) => Math.max(most, Math.abs(v)), 0) || 1;
/** Also of a short one like "#000", as the build writes the background. */
const rgbOf = (colour: string) => {
  const full = colour.length < 6 ? colour.replace(/[0-9a-f]/gi, "$&$&") : colour;
  return [1, 3, 5].map((i) => parseInt(full.slice(i, i + 2), 16)) as Rgb;
};
const alphaOf = (colour: string) => (colour.length > 7 ? parseInt(colour.slice(7, 9), 16) / 255 : 1);
const hex = (value: number) => Math.round(Math.min(255, Math.max(0, value))).toString(16).padStart(2, "0");
const faded = (colour: string, part: number) => colour.slice(0, 7) + hex(alphaOf(colour) * part * 255);

function mix(from: string, to: string, part: number) {
  const [a, b] = [rgbOf(from), rgbOf(to)];
  return `#${a.map((v, i) => hex(v + (b[i]! - v) * part)).join("")}`;
}

function inPalette(palette: string[], part: number) {
  const at = Math.min(1, Math.max(0, part)) * (palette.length - 1);
  const first = Math.min(palette.length - 2, Math.floor(at));
  return mix(palette[first]!, palette[first + 1]!, at - first);
}

const mostOf = (data: VolumeProfile): Most => ({
  total: greatest(data.up.map((up, i) => up + data.down[i]!)),
  delta: greatest(data.up.map((up, i) => up - data.down[i]!)),
});

/** Which colour a row has, before the value area and the levels change it. */
function painter(set: (id: string) => Setting, background: string, most: Most) {
  const [mode, by, fixed] = [set("colours").value, set("colourBy").value, set("fixed").colour!];
  const [up, down] = [set("deltaUp").colour!, set("deltaDown").colour!];
  const palette = PALETTES[String(set("palette").value)]!;
  const own = set("rangesBy").value === "own";
  const starts = [0, ...[2, 3, 4].map((n) => (own ? Number(set(`start${n}`).value) : (n - 1) / 4))];
  const ranges = [1, 2, 3, 4].map((n) => set(`range${n}`));
  return (total: number, delta: number): string | null => {
    const strength = by === "volume" ? total / most.total : by === "delta" ? Math.abs(delta) / most.delta : Math.abs(delta) / (total || 1);
    if (mode === "palette") {
      // For delta the middle of the palette is none, and its ends are only sold and only bought.
      return inPalette(palette, by === "volume" ? strength : (1 + Math.sign(delta) * strength) / 2);
    }
    if (mode === "fading") {
      const colour = by === "volume" ? fixed : delta >= 0 ? up : down;
      const part = WEAKEST + (1 - WEAKEST) * strength;
      return set("fading").value === "opacity" ? faded(colour, part) : mix(background, colour, part);
    }
    if (mode === "ranges") {
      const value = !own ? strength : by === "volume" ? total : by === "delta" ? Math.abs(delta) : strength * 100;
      const range = ranges[starts.findLastIndex((start) => value >= start)];
      return range?.on ? range.colour! : null;
    }
    return fixed;
  };
}

export function addDays(found: Figure, shape: Shape, look: Look) {
  const { data, error } = look.days(shape);
  found.handles = [];
  if (error) note(found, { x: 10, y: look.height / 3 }, error, look);
  const all = data.map(mostOf);
  const most = settingOf(shape, "across").on ? { total: Math.max(...all.map((m) => m.total)), delta: Math.max(...all.map((m) => m.delta)) } : undefined;
  data.forEach((day: DayProfile, i) => {
    const [left, right] = [day.start, day.end].map((time) => look.x(look.indexOf(time)));
    if (left == null || right == null || left > look.width) return;
    // Its levels can still reach the part that is on screen.
    const back = data.length - 1 - i;
    addProfile(found, shape, day, left, right, look, { most, name: back && settingOf(shape, "numbers").on ? ` -${back}` : "" });
  });
}

export function addProfile(found: Figure, shape: Shape, data: VolumeProfile, left: number, right: number, look: Look, extra: Extra = {}) {
  const set = (id: string) => settingOf(shape, id);
  const edge = (row: number) => look.y(data.low + row * data.step) ?? 0;
  const rows = data.up.length;
  const box: Box = { x: left, y: edge(rows), width: Math.max(1, right - left), height: edge(0) - edge(rows) };
  const under = set("above").on ? found : found.under;
  if (set("background").on) under.fills.push({ points: cornersOf(box), colour: set("background").colour! });
  const visible = right > 0 && left < look.width;
  if (visible) addRows(found, under, shape, data, box, look, extra.most ?? mostOf(data));
  const time = (at: number) => look.x(look.indexOf(at));
  addLevels(found, shape, data, left, right, look, time, extra.name ?? "");
  if (!visible) return;
  addDeveloping(found, under, shape, data, look, time);

  const summary = set("summary");
  if (summary.on) {
    const [bought, sold] = [data.up, data.down].map((side) => side.reduce((sum, v) => sum + v, 0)) as [number, number];
    const [volume, delta] = [bought + sold, bought - sold];
    const lines = [
      `Volume ${compact.format(volume)}`,
      `Delta ${signed(delta)} (${signed((delta / (volume || 1)) * 100, (v) => v.toFixed(1))}%)`,
      `Bought ${compact.format(bought)} · sold ${compact.format(sold)}`,
      `Range ${look.price(data.high - data.low)}`,
      `${data.candles.toLocaleString("en-US")} candles of ${data.timeframe}`,
    ];
    const height = (lines.length * look.textHeight) / 2;
    found.texts.push({ at: { x: left, y: box.y + box.height + GAP + height }, lines, align: "left", colour: summary.colour! });
  }
}

function addRows(found: Figure, under: Figure["under"], shape: Shape, data: VolumeProfile, box: Box, look: Look, most: Most) {
  const set = (id: string) => settingOf(shape, id);
  const edge = (row: number) => look.y(data.low + row * data.step) ?? 0;
  const [mode, style] = [set("volume").value, set("look").value];
  const total = data.up.map((up, i) => up + data.down[i]!);
  const delta = data.up.map((up, i) => up - data.down[i]!);
  const length = mode === "delta" ? delta.map(Math.abs) : mode === "percent" ? delta.map((d, i) => Math.abs(d) / (total[i] || 1)) : total;
  const longest = greatest(length);
  const atLeft = set("placement").value === "left";
  const inward = atLeft ? 1 : -1;
  // Between days there is no room, so there the delta stays inside its own day.
  const room = shape.tool === "daily" && set("delta").on && set("deltaSide").value !== "same" ? (box.width * Number(set("deltaWidth").value)) / 100 : 0;
  const base = (atLeft ? box.x : box.x + box.width) + room * inward;
  const scale = (box.width * Number(set("width").value)) / 100 / longest;
  const beside = (box.width * Number(set("deltaWidth").value)) / 100 / greatest(delta);
  const deltaSide = set("deltaSide").value === "same" ? inward : -inward;
  const [shown, sides, showDelta] = [set("histogram").on, set("colours").value === "sides", set("delta").on];
  const colour = painter(set, look.background, most);
  const plain = Object.fromEntries(["up", "down", "areaUp", "areaDown", "deltaUp", "deltaDown"].map((id) => [id, set(id).colour!]));
  const [outside, visible] = [set("outside"), Number(set("outsideShown").value) / 100];
  const [fade, deltaFade] = [Number(set("rowFade").value) / 100, set("deltaFade").on];
  const outline = strokeOf(set("outline"));
  const [values, dynamic] = [set("values"), set("valuesSize").value === "dynamic"];
  const [fixedSize, least, largest] = ["textSize", "textLeast", "textMost"].map((id) => Number(set(id).value)) as [number, number, number];

  // The rows of the levels have a colour of their own. The most important one is last.
  const rowOf = (price: number) => Math.min(total.length - 1, Math.max(0, Math.floor((price - data.low) / data.step)));
  const special = new Map<number, string>();
  const nodes = nodesOf(shape, data, (price) => total[rowOf(price)]!);
  for (const { price, look } of nodes) special.set(rowOf(price), look.colour!);
  if (set("vwapRow").on) special.set(rowOf(data.vwap), set("vwapRow").colour!);
  if (set("pocRow").on) special.set(rowOf(data.poc), set("pocRow").colour!);

  const edgeOf: XY[] = [];
  for (let row = 0; row < total.length; row++) {
    const [y, end] = [Math.round(edge(row + 1)), Math.round(edge(row))];
    if (end < 0 || y > look.height) continue;
    const height = Math.max(1, end - y - (end - y > 3 ? 1 : 0));
    const size = length[row]! * scale;
    if (style === "line" || style === "combined") edgeOf.push({ x: base + size * inward, y: end }, { x: base + size * inward, y });
    if (!total[row]) continue;
    const add = (from: number, size: number, colour: string, more: { fade?: number; stroke?: string } = {}) => {
      if (size) under.bars.push({ x: Math.min(from, from + size), y, width: Math.abs(size), height, colour, toRight: size > 0, ...more });
    };
    // The middle of the row decides, like for the lines.
    const price = data.low + (row + 0.5) * data.step;
    const inArea = price < data.vah && price > data.val;
    const own = special.get(row);
    if (shown && style !== "line") {
      const [up, down] = inArea ? [plain.areaUp!, plain.areaDown!] : [plain.up!, plain.down!];
      const area = (c: string | null) => (c && !inArea && outside.on ? faded(mix(look.background, outside.colour!, 0.3 + (0.7 * length[row]!) / longest), visible) : c);
      const parts: [number, string | null][] =
        own ? [[size, own]]
        : !sides ? [[size, area(colour(total[row]!, delta[row]!))]]
        : mode === "total" ? [[size, area(up)]]
        : mode === "split" ? [[data.up[row]! * scale, area(up)], [data.down[row]! * scale, area(down)]]
        : [[size, area(delta[row]! >= 0 ? up : down)]];
      let reached = base;
      for (const [part, c] of parts) {
        if (c) add(reached, part * inward, style === "hollow" ? "#00000000" : c, style === "hollow" ? { stroke: c } : { fade });
        reached += part * inward;
      }
    }
    if (shown && values.on) {
      const letters = dynamic ? Math.min(largest, end - y - 1) : fixedSize;
      if (letters >= least && (dynamic || end - y >= letters - 1)) {
        const text =
          mode === "split" ? `${compact.format(data.up[row]!)} × ${compact.format(data.down[row]!)}`
          : mode === "percent" ? `${signed((delta[row]! / total[row]!) * 100, (v) => v.toFixed(0))}%`
          : mode === "delta" ? signed(delta[row]!)
          : compact.format(total[row]!);
        found.texts.push({ at: { x: base + size * inward + GAP * inward, y: (y + end) / 2 }, lines: [text], align: atLeft ? "left" : "right", colour: values.colour!, size: letters });
      }
    }
    if (showDelta) {
      const c = delta[row]! >= 0 ? plain.deltaUp! : plain.deltaDown!;
      const strength = Math.abs(delta[row]!) / most.delta;
      add(base, Math.abs(delta[row]!) * beside * deltaSide, deltaFade ? faded(c, WEAKEST + (1 - WEAKEST) * Math.min(1, strength * 1.5)) : c, { fade });
    }
  }
  found.areas.push(...under.bars.slice(-total.length * 3));
  if (shown && edgeOf.length) under.lines.push({ points: edgeOf, stroke: outline });
  const strip = (setting: Setting, y: number, bottom: number) => {
    if (setting.on) under.bars.push({ x: base - (atLeft ? 0 : STRIP), y, width: STRIP, height: bottom - y, colour: setting.colour! });
  };
  strip(set("strip"), box.y, box.y + box.height);
  strip(set("areaStrip"), look.y(data.vah) ?? 0, look.y(data.val) ?? 0);

  // The curve follows the volume, so there is none along a delta.
  if (mode === "delta" || mode === "percent") return;
  const along = (first: number, last: number) =>
    data.curve.slice(first, last + 1).map((value, i) => ({ x: base + value * scale * inward, y: (edge(first + i) + edge(first + i + 1)) / 2 }));
  if (set("curve").on) under.lines.push({ points: along(0, data.curve.length - 1), stroke: strokeOf(set("curve")) });
  if (set("thin").on) for (const [first, last] of data.thin) under.lines.push({ points: along(first, last), stroke: strokeOf(set("thin")) });
}

/** The peaks and valleys that are wanted. */
function nodesOf(shape: Shape, data: VolumeProfile, volumeAt: (price: number) => number) {
  const set = (id: string) => settingOf(shape, id);
  const [least, most, outside] = [Number(set("leastPeak").value), Number(set("mostValley").value), set("nodesOutside").on];
  return [
    ...data.valleys.filter((p) => !most || volumeAt(p) <= most).map((price) => ({ price, look: set("valleys") })),
    ...data.peaks.filter((p) => volumeAt(p) >= least).map((price) => ({ price, look: set("peaks") })),
  ].filter(({ price, look }) => look.on && !(outside && price < data.vah && price > data.val));
}

function addLevels(found: Figure, shape: Shape, data: VolumeProfile, left: number, right: number, look: Look, time: (at: number) => number | null, name: string) {
  const set = (id: string) => settingOf(shape, id);
  const [away, price, names, box] = [Number(set("namesAway").value), set("namesPrice").on, set("names").on, set("namesBox")];
  const draw = (at: number, setting: Setting, end: number) => {
    const y = look.y(at);
    if (y === null || end < 0) return null;
    found.lines.push({ points: [{ x: left, y }, { x: end, y }], stroke: strokeOf(setting) });
    return y;
  };
  if (set("nodeLines").on) {
    const volumeAt = (at: number) => {
      const row = Math.min(data.up.length - 1, Math.max(0, Math.floor((at - data.low) / data.step)));
      return data.up[row]! + data.down[row]!;
    };
    for (const { price, look } of nodesOf(shape, data, volumeAt)) draw(price, look, right);
  }
  const words: Figure["texts"] = [];
  const size = Number(set("namesSize").value);
  for (const id of LEVELS) {
    const setting = set(id);
    if (!setting.on) continue;
    const reach = set(id === "poc" ? "pocExtend" : id === "vwap" ? "vwapExtend" : "areaExtend").value;
    const touched = data.touched?.[id];
    // Without an answer the profile is not over yet, so nothing came back to it.
    const end = reach === "none" ? right : reach === "touch" && touched ? Math.max(right, time(touched) ?? right) : Math.max(look.width, right);
    const y = draw(data[id], setting, end);
    if (y === null || !names) continue;
    const text = `${id.toUpperCase()}${name}${price ? ` ${look.price(data[id])}` : ""}`;
    words.push({
      at: { x: Math.min(end, look.width) - away, y },
      lines: [text],
      align: "right",
      colour: setting.colour!,
      size,
      box: box.on ? box.colour : undefined,
    });
  }
  // Names of levels that are close together go below each other.
  words.sort((a, b) => a.at.y - b.at.y);
  words.forEach((word, i) => {
    const above = words[i - 1];
    if (above) word.at.y = Math.max(word.at.y, above.at.y + size * 1.3 + 2);
  });
  found.texts.push(...words);
}

/** How the levels moved while the profile grew. */
function addDeveloping(found: Figure, under: Figure["under"], shape: Shape, data: VolumeProfile, look: Look, time: (at: number) => number | null) {
  const set = (id: string) => settingOf(shape, id);
  const begin = (data.developing[0]?.[0] ?? 0) + Number(set("developingAfter").value) * 60;
  const steps = data.developing.filter(([at]) => at >= begin);
  const path = (setting: Setting, value: (step: (typeof steps)[number]) => number, stairs: boolean) => {
    if (!setting.on) return;
    const points: XY[] = [];
    for (const step of steps) {
      const [x, y] = [time(step[0]), look.y(value(step))];
      if (x === null || y === null) continue;
      const last = points.at(-1);
      if (stairs && last && last.y !== y) points.push({ x, y: last.y });
      points.push({ x, y });
    }
    if (points.length > 1) found.lines.push({ points, stroke: strokeOf(setting) });
  };
  path(set("developingPoc"), (s) => s[1], true);
  path(set("developingArea"), (s) => s[2], true);
  path(set("developingArea"), (s) => s[3], true);
  if (set("developingVwap").on) {
    path(set("developingVwap"), (s) => s[4], false);
    for (let n = 1; n <= 5; n++) {
      const { on, value } = set(`band${n}`);
      if (!on) continue;
      path(set("bandUpper"), (s) => s[4] + Number(value) * s[5], false);
      path(set("bandLower"), (s) => s[4] - Number(value) * s[5], false);
    }
  }

  // The POC stands until it is found farther away than the ticks allow. Then a new place begins.
  const shift = set("shift");
  if (!shift.on || !steps.length) return;
  const zone = Number(set("shiftTicks").value) * look.tick;
  let [since, stood] = [steps[0]![0], steps[0]![1]];
  const place = (until: number) => {
    const [x, end, y, bottom] = [time(since), time(until), look.y(stood + zone), look.y(stood - zone)];
    if (x === null || end === null || y === null || bottom === null) return;
    under.fills.push({ points: cornersOf({ x, y, width: Math.max(1, end - x), height: bottom - y }), colour: shift.colour! });
  };
  for (const [at, poc] of steps) {
    if (Math.abs(poc - stood) <= zone + look.tick / 2) continue;
    place(at);
    [since, stood] = [at, poc];
  }
  place(steps.at(-1)![0]);
}

