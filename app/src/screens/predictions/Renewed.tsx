import { useState } from "react";
import { Hint } from "@/components/Hint";
import { Progress } from "@/components/Steps";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { dayText, useLoaded, type Words } from "@/lib/macro";
import { chanceText, type Kind, pointsText, type Renewed as RenewedData } from "@/lib/predictions";
import { CELL, HEAD, Say } from "@/screens/macro/parts";
import { cn } from "@/lib/utils";

const ABOUT: Words = {
  english:
    "New models learn every month, also from the newest days. Until they are used, both are asked about the same days, which neither had seen. Nothing changes without your click, and earlier predictions stay as they are.",
  urdu:
    "ہر مہینے نئے models سیکھتے ہیں، تازہ ترین دنوں سے بھی۔ استعمال ہونے سے پہلے پرانے اور نئے models سے ایک ہی دنوں کے بارے میں پوچھا جاتا ہے، جو دونوں نے نہیں دیکھے تھے۔ آپ کے click کے بغیر کچھ نہیں بدلتا، اور پرانی predictions ویسی ہی رہتی ہیں۔",
};

/** The new models of one kind, next to those in use, with the choice of the user. */
export function Renewed({ kind, version }: { kind: Kind; version: number | undefined }) {
  const [decided, setDecided] = useState(0);
  const { data, error } = useLoaded(`${decided}/${version}`, api.newModels);
  const found = data?.find((r) => r.kind === kind);
  if (error) return <p role="alert" className="surface px-3 py-1.5 text-destructive">{error}</p>;
  if (!found) return null;
  return (
    <section aria-label="New models" className="surface space-y-3 py-4">
      <div className="space-y-2 px-4">
        <h2 className="text-[1.077rem] font-semibold">{title(found)}</h2>
        <p className="text-muted-foreground">Models No. {found.number} learned until {dayText(found.learned_until)}.</p>
        {found.proof.days < found.enough_days && <div className="max-w-md"><Progress done={found.proof.days} of={found.enough_days} label="Trading days compared" /></div>}
      </div>
      {found.proof.error && <Numbers found={found} />}
      <div className="px-4"><Say words={ABOUT} /></div>
      {found.passed && <Choice key={found.number} found={found} onDone={() => setDecided((n) => n + 1)} />}
    </section>
  );
}

function title({ proof, enough_days, passed }: RenewedData) {
  if (passed) return "New models can be used: they did at least as well as the old ones";
  return `New models on trial: ${proof.days} of ${enough_days} trading days compared`;
}

function Numbers({ found: { proof } }: { found: RenewedData }) {
  const lines = [
    { name: "Error of the chances", tip: "How far the chances were from what came true. 0.25 is what a coin gets. Lower is better.", pair: proof.error, text: (v: number) => v.toFixed(4) },
    { name: "Width of the ranges", tip: "With a fine for each result outside of its range. Lower is better.", pair: proof.width, text: (v: number) => chanceText(v, 2) },
    { name: "In the range", tip: "How many results were inside the likely range. It should be 80%.", pair: proof.inside, text: (v: number) => chanceText(v) },
  ];
  return (
    <div className="overflow-x-auto">
      <table>
        <thead>
          <tr className="text-right">
            <th className={cn(HEAD, "pl-4 text-left")}>{dayText(proof.since!)} to {dayText(proof.until!)}</th>
            <th className={HEAD}>In use</th>
            <th className={HEAD}>New</th>
          </tr>
        </thead>
        <tbody className="text-right">
          {lines.map(({ name, tip, pair, text }) => pair && (
            <tr key={name} className="border-t border-border/60">
              <th scope="row" className={cn(CELL, "pl-4 text-left font-normal")}><Hint focusable tip={() => tip}>{name}</Hint></th>
              <td className={CELL}>{text(pair.old)}</td>
              <td className={CELL}>{text(pair.new)}</td>
            </tr>
          ))}
          <tr className="border-t border-border/60">
            <th scope="row" className={cn(CELL, "pl-4 text-left font-normal")}><Hint focusable tip={() => "Of the first two lines together, as an average of the days. Above 0, the new models were better."}>Lead of the new ones, %</Hint></th>
            <td className={CELL} />
            <td className={cn(CELL, proof.lead > 0 ? "text-positive" : proof.lead < 0 && "text-destructive")}>{pointsText(proof.lead * 100)}</td>
          </tr>
          <tr className="border-t border-border/60">
            <th scope="row" className={cn(CELL, "pl-4 text-left font-normal")}><Hint focusable tip={() => "How often chance alone gives such a difference. Under 5% is a real sign."}>Can be luck</Hint></th>
            <td className={CELL} />
            <td className={CELL}>{chanceText(proof.luck, 0)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function Choice({ found, onDone }: { found: RenewedData; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function decide(use: boolean) {
    setBusy(true);
    setProblem("");
    try {
      await api.decideAboutModels(found.kind, found.number, use);
      onDone();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : String(error));
      setBusy(false);
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 px-4">
      <Button disabled={busy} onClick={() => void decide(true)}>Use the new models</Button>
      <Button variant="outline" disabled={busy} onClick={() => void decide(false)}>Keep the old ones</Button>
      <p className="text-muted-foreground">The next predictions come from the models that you choose.</p>
      {problem && <p role="alert" className="text-destructive">{problem}</p>}
    </div>
  );
}
