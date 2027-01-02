import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { ReviewWanted, Verdict } from "@/lib/trading";
import { cn } from "@/lib/utils";

type Props = { trade: Omit<ReviewWanted, "verdict" | "note">; verdict: Verdict | null; note: string; changed: boolean; onSaved?: () => void };

const NAMES: Record<Verdict, string> = { right: "Right", wrong: "Wrong" };

/** Two buttons and a note: did the app treat this trade as the rules say? */
export function Judge({ trade, verdict, note, changed, onSaved }: Props) {
  const [chosen, setChosen] = useState(verdict);
  const [text, setText] = useState(note);
  const [saved, setSaved] = useState(note);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const save = async (next: Verdict | null) => {
    setBusy(true);
    setProblem("");
    try {
      await api.reviewTrade({ ...trade, verdict: next, note: text });
      setChosen(next);
      setSaved(text);
      onSaved?.();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "It could not be saved.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="relative z-10 flex flex-wrap items-center gap-2">
      {(["right", "wrong"] as const).map((v) => (
        <Button key={v} variant="outline" disabled={busy} aria-pressed={chosen === v} title={chosen === v ? "Press again to take it back" : undefined}
          className={cn(chosen === v && (v === "right" ? "border-positive text-positive" : "border-destructive text-destructive"))} onClick={() => save(chosen === v ? null : v)}>
          {NAMES[v]}
        </Button>
      ))}
      <Input aria-label="Note" placeholder="Note: what should have happened?" maxLength={500} value={text} onChange={(e) => setText(e.target.value)} className="w-64 flex-1" />
      {chosen && text !== saved && <Button disabled={busy} onClick={() => save(chosen)}>Save note</Button>}
      {changed && !chosen && <span className="text-urgent">A new rule changed its result: look again.</span>}
      {problem && <span role="alert" className="text-destructive">{problem}</span>}
    </div>
  );
}
