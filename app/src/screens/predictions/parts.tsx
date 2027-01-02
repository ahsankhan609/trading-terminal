import { useContext } from "react";
import { Hint } from "@/components/Hint";
import { Select } from "@/components/ui/input";
import type { Words } from "@/lib/macro";
import { type Goal, KINDS, METHODS } from "@/lib/predictions";
import { cn, mixed } from "@/lib/utils";
import { LanguageContext, Say, Segments } from "@/screens/macro/parts";

/** A few words in the chosen language, inside a line. */
export function Text({ words, className }: { words: Words; className?: string }) {
  const english = useContext(LanguageContext) === "english";
  if (english || words.english === words.urdu) return <span className={className}>{words.english}</span>;
  return <span lang="ur" dir="rtl" className={cn("font-urdu text-[1.1em]", className)}>{mixed(words.urdu)}</span>;
}

const AMERICAN: Words = {
  english:
    "Predictions made by the first models use American data. For indices outside the US, they saw the American market, yields, dollar and dates, and not those of the home country. The new models use home data, from the next close on.",
  urdu:
    "پہلے models کی predictions امریکی data سے بنی ہیں۔ امریکہ سے باہر کے indices کے لیے بھی انہوں نے امریکی market، yields، dollar اور تاریخیں دیکھیں، اپنے ملک کی نہیں۔ نئے models اگلے close سے اپنے ملک کا data استعمال کرتے ہیں۔",
};

export function AmericanData() {
  return <section aria-label="American data" className="surface border-l-4 border-urgent p-4"><Say words={AMERICAN} /></section>;
}

const DAYS = [
  { id: 1, name: "1 day" },
  { id: 2, name: "2 days" },
  { id: 3, name: "3 days" },
];

type Props = {
  goal: Goal;
  onGoal: (goal: Goal) => void;
  /** Without them, both kinds are shown, or the page is about one of them. */
  kinds?: boolean;
  children?: React.ReactNode;
};

/** What is asked of which model. The same choice counts for all tabs. */
export function GoalBar({ goal, onGoal, kinds = true, children }: Props) {
  const change = (part: Partial<Goal>) => onGoal({ ...goal, ...part });
  return (
    <div className="flex flex-wrap items-center gap-2">
      {kinds && (
        <Segments
          label="What is predicted" className="bg-card" choices={KINDS} value={goal.kind}
          onChange={(kind) => change({ kind, against: kind === "share" })}
        />
      )}
      <Segments label="How many trading days ahead" className="bg-card" choices={DAYS} value={goal.ahead} onChange={(ahead) => change({ ahead })} />
      {goal.kind === "share" && (
        <Segments
          label="Question" className="bg-card" value={goal.against ? "against" : "up"} onChange={(id) => change({ against: id === "against" })}
          choices={[{ id: "against", name: "Better than the Nasdaq 100" }, { id: "up", name: "Up or down" }]}
        />
      )}
      <Select aria-label="Model" value={goal.method} onChange={(e) => change({ method: Number(e.target.value) })} className="h-9 w-52 bg-card">
        {METHODS.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </Select>
      {children}
    </div>
  );
}

/** A missed day that was predicted afterwards. */
export function Later() {
  return (
    <Hint focusable tip={() => "The day was missed, so it was predicted afterwards, by the models of that time and from what was known at that close. It counts."}>
      <span className="rounded-full border border-input px-2 py-0.5 text-[0.8rem] whitespace-nowrap text-muted-foreground">Made later</span>
    </Hint>
  );
}

export function Mark({ live }: { live: boolean }) {
  return (
    <span className="rounded-full border border-input px-2 py-0.5 text-[0.8rem] font-semibold whitespace-nowrap text-muted-foreground">
      {live ? "TRIAL" : "TEST"}
    </span>
  );
}

/** Right or wrong, also without colours. */
export function Verdict({ right }: { right: boolean }) {
  return <span role="img" aria-label={right ? "right" : "wrong"} className={right ? "text-positive" : "text-destructive"}>{right ? "✓" : "✗"}</span>;
}

/** From the lower to the upper end of the likely range. The middle line is the last close. */
export function RangeBar({ low, high, most, result }: { low: number; high: number; most: number; result?: number | null }) {
  const place = (value: number) => 50 + 50 * Math.max(-1, Math.min(1, value / most));
  return (
    <span aria-hidden className="relative block h-2 w-32">
      <span className="absolute inset-y-0.5 rounded-full bg-primary/45" style={{ left: `${place(low)}%`, right: `${100 - place(high)}%` }} />
      <span className="absolute inset-y-0 left-1/2 w-px bg-strong" />
      {result != null && <span className="absolute -inset-y-0.5 w-0.5 bg-foreground" style={{ left: `calc(${place(result)}% - 1px)` }} />}
    </span>
  );
}
