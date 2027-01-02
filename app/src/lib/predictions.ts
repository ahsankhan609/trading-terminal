import type { Words } from "@/lib/macro";

export type Kind = "share" | "index" | "metals" | "energy";
/** What is asked: which days ahead, up or down or against the Nasdaq 100, and which model answers. */
export type Goal = { kind: Kind; ahead: number; against: boolean; method: number };

export type Said = { ahead: number; against: boolean; method: number; chance: number; low: number; high: number };
export type Result = { ahead: number; day: string; move: number; other: number | null; late: boolean };
export type Prediction = {
  id: number;
  kind: Kind;
  symbol: string;
  name: string;
  /** The close that it starts from. */
  day: string;
  made_at: string;
  /** False: a test of a past year. */
  live: boolean;
  /** A missed day, predicted afterwards from what was known at its close. It counts. */
  later: boolean;
  close: number;
  said: Said[];
  results: Result[];
  noted: boolean;
  /** Hours from the close until it was made. */
  after: number;
  /** Made by the first models of the indices, which saw American data and not that of the home country. */
  borrowed: boolean;
};
export type Version = { kind: Kind; number: number; learned_until: string; learned_at: string; rows: number };
export type MissedDay = { kind: Kind; day: string; reason: string; symbols: string[] };
export type Honest = { kind: Kind; against: boolean; ahead: number; method: number; step: number; count: number; came_true: number };
export type NewestPredictions = {
  state: { doing: string; problem: string; paused: boolean; next: string | null; testing: string };
  versions: Version[];
  rows: Prediction[];
  missed: MissedDay[];
  too_new: string[];
  honest: Honest[];
};

export type Came = "" | "right" | "wrong" | "open";
export type HistoryFilters = Omit<Goal, "kind"> & { kind: Kind | ""; symbol: string; came: Came; since: string; until: string; tests: boolean; skip: number };
export type PredictionHistory = { count: number; rows: Prediction[]; missed: MissedDay[] };

export type Score = {
  method: number;
  rows: number;
  days: number;
  right: number;
  usual_right: number;
  lead: number;
  luck: number;
  error: number;
  usual_error: number;
  inside: number;
  spread: number | null;
};
export type YearScore = Pick<Score, "method" | "rows" | "days" | "right" | "usual_right" | "inside" | "spread"> & { year: number };
export type Contest = { scores: Score[]; days: number; enough_days: number; winner: number | null; since: string | null; /** Of the predictions, made for a missed day afterwards. */ later: number; years: YearScore[] };

type Pair = { old: number; new: number };
/** New models, compared with those in use on days that neither had seen. */
export type Renewed = {
  kind: Kind;
  number: number;
  learned_until: string;
  learned_at: string;
  proof: { days: number; since: string | null; until: string | null; error: Pair | null; width: Pair | null; inside: Pair | null; lead: number; luck: number };
  enough_days: number;
  passed: boolean;
};

export type PatternPart = { name: string; rows: number; days: number; right: number; usual_right: number; said: number; few: boolean };
export type Patterns = { rows: number; days: number; patterns: { id: string; parts: PatternPart[] }[] };

export type Reason = { label: Words; value: Words | null; points: number };
export type SeenFact = { name: string; group: string; label: Words; value: Words | null };
export type OpenedPrediction = {
  row: Prediction;
  version: Version;
  /** How often it went up before, in 1, 2 and 3 days. Then the same against the index. */
  usual: number[];
  why: { ahead: number; against: boolean; method: number; reasons: Reason[] }[];
  facts: SeenFact[];
  groups: Record<string, Words>;
  more: { news?: number; mood?: number; earnings?: string };
  note: string;
};
/** What one model said at the end of one day, for the chart of a prediction. */
export type Step = Pick<Prediction, "id" | "day" | "live" | "close" | "said" | "results">;
export type DayBar = { day: string; open: number; high: number; low: number; close: number };
/** The candles from before a prediction until now. With a symbol of the watchlist they are the broker's, and have live prices. */
export type PredictionPath = { symbol: string | null; bars: DayBar[]; trail: Step[] };
export type Similar = { of: "instrument" | "all"; rows: number; days: number; live: number; right: number | null; move: number | null };

/** What the models said at the end of one day, for the chart of the instrument. */
export type Call = { id: number; day: string; at: string; live: boolean; /** To rise, in the order of METHODS. */ chances: number[]; move: number | null; late: boolean; later: boolean };
export type TestScore = { method: number; right: number; usual_right: number; since: number; until: number };
export type Calls = { kind: Kind | null; calls: Call[]; scores: TestScore[] };

export type Side = "buy" | "sell" | "hold";
export const BUY = 0.53;
export const SELL = 0.47;
/** The numbers in the database are rounded, so 53 % can be a little less. */
export const sideOf = (chance: number): Side => (chance >= BUY - 1e-6 ? "buy" : chance <= SELL + 1e-6 ? "sell" : "hold");

export const METHODS = [
  { id: 1, name: "Logistic" },
  { id: 2, name: "LightGBM + Logistic" },
  { id: 3, name: "LightGBM" },
];
export const USUAL = "Usual direction";
export const methodName = (id: number) => METHODS.find((m) => m.id === id)?.name ?? USUAL;
export const KINDS: { id: Kind; name: string }[] = [
  { id: "share", name: "Nasdaq 100 shares" },
  { id: "index", name: "Indices" },
  { id: "metals", name: "Gold and silver" },
  { id: "energy", name: "Oil and gas" },
];
/** Gold, silver, oil and gas: they trade nearly all day, and their prices are those of IC Markets. */
export const isGood = (kind: Kind) => kind === "metals" || kind === "energy";
const BREAK = 1; // hour without trading after their close
/** "7 h": how long after the close it was made, when trading had begun again. */
export const lateText = ({ kind, live, later, after }: Pick<Prediction, "kind" | "live" | "later" | "after">): string | null =>
  live && !later && isGood(kind) && after > BREAK ? `${Math.round(after)} h` : null;

type Asked = Pick<Goal, "ahead" | "against" | "method">;
export const saidOf = (row: Prediction, goal: Asked) =>
  row.said.find((s) => s.ahead === goal.ahead && s.against === goal.against && s.method === goal.method);

/** What came true for this goal, as a logarithm. */
export function moveOf(row: Prediction, goal: Pick<Goal, "ahead" | "against">): number | null {
  const result = row.results.find((r) => r.ahead === goal.ahead);
  if (!result) return null;
  if (!goal.against) return result.move;
  return result.other === null ? null : result.move - result.other;
}
export const wasRight = (chance: number, move: number) => chance > 0.5 === move > 0;

export const chanceText = (chance: number, digits = 1) => `${(chance * 100).toFixed(digits)}%`;
/** A logarithm as a change: "+1.25%" */
export function changeText(log: number, digits = 2) {
  const percent = (Math.exp(log) - 1) * 100;
  const clean = Number(percent.toFixed(digits)) === 0 ? 0 : percent;
  return `${clean < 0 ? "−" : "+"}${Math.abs(clean).toFixed(digits)}%`;
}
export function priceText(price: number, kind: Kind = "share") {
  const digits = price >= 10_000 ? 0 : price >= 2000 ? 1 : isGood(kind) && price < 10 ? 3 : 2;
  return price.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
/** The points of a chance, with their sign: "+2.1" */
export const pointsText = (points: number) => `${points < 0 ? "−" : "+"}${Math.abs(points).toFixed(1)}`;

const NEARLY_EVEN = 0.03; // a chance this near to 50 % says next to nothing
export const toneOf = (chance: number) =>
  Math.abs(chance - 0.5) < NEARLY_EVEN ? "text-muted-foreground" : chance > 0.5 ? "text-positive" : "text-destructive";

const STEPS = 20;
const ENOUGH_TESTS = 200;
/** How often the direction came true in the tests, when a model gave such a chance. */
export function honestChance(honest: Honest[], goal: Goal, chance: number): number | null {
  const step = Math.min(STEPS - 1, Math.floor(chance * STEPS));
  const found = honest.find((h) =>
    h.kind === goal.kind && h.against === goal.against && h.ahead === goal.ahead && h.method === goal.method && h.step === step);
  if (!found || found.count < ENOUGH_TESTS) return null;
  return chance > 0.5 ? found.came_true : 1 - found.came_true;
}

/** The next days on which shares are traded. Of the holidays it knows only the two that all exchanges have. */
export function nextDays(day: string, count: number): string[] {
  const found: string[] = [];
  const at = new Date(day);
  while (found.length < count) {
    at.setUTCDate(at.getUTCDate() + 1);
    const next = at.toISOString().slice(0, 10);
    if (at.getUTCDay() % 6 !== 0 && !/-(12-25|01-01)$/.test(next)) found.push(next);
  }
  return found;
}
