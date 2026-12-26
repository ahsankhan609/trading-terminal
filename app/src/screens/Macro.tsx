import { useState } from "react";
import { api, type Instrument } from "@/lib/api";
import { dayText, isExtreme, type MacroPage, type Position, useLoaded } from "@/lib/macro";
import { cn } from "@/lib/utils";
import { Countries } from "@/screens/macro/Countries";
import { Chances, Fed, rangeText } from "@/screens/macro/Fed";
import { FigureRow, Figures, GROUPS } from "@/screens/macro/Figures";
import { type Language, LanguageContext, Say, Segments } from "@/screens/macro/parts";
import { Positions } from "@/screens/macro/Positions";
import { Relations } from "@/screens/macro/Relations";
import { Report } from "@/screens/macro/Report";

const TABS = [
  { id: "overview", name: "Overview" },
  { id: "fed", name: "Fed" },
  { id: "figures", name: "Figures" },
  { id: "positions", name: "Big traders" },
  { id: "relations", name: "Relations" },
  { id: "countries", name: "Countries" },
  { id: "report", name: "Report" },
] as const;

type Props = {
  /** The tab, and in "figures/DGS10" what is open in it. */
  part: string;
  onPart: (part: string) => void;
  version: number | undefined;
  instruments: Instrument[];
  timezone: string;
};

/** The economy: what the Fed may do, key figures, big traders, and how markets hang together. */
export function Macro({ part, onPart, version, instruments, timezone }: Props) {
  const [language, setLanguage] = useState<Language>("urdu");
  const { data, error } = useLoaded(`${version}`, api.macro);
  const [tab, open = ""] = part.split("/") as [(typeof TABS)[number]["id"], string?];
  const loading = data && data.figures.every((f) => f.value === null);
  return (
    <LanguageContext value={language}>
      <div className="flex h-full flex-col">
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b px-2">
          <div role="tablist" aria-label="Macro" className="flex flex-wrap pt-2">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={t.id === tab}
                onClick={() => onPart(t.id)}
                className={cn("-mb-px h-8 rounded-none border-b-2 border-transparent px-3 text-muted-foreground hover:text-foreground", t.id === tab && "border-primary font-semibold text-primary hover:text-primary")}
              >
                {t.name}
              </button>
            ))}
          </div>
          <Segments label="Language of the explanations" value={language} onChange={setLanguage} choices={[{ id: "urdu", name: "Urdu" }, { id: "english", name: "English" }]} />
        </div>
        {error && <p role="alert" className="border-b px-3 py-1.5 text-destructive">{error}</p>}
        {data && !data.fred && <p className="border-b px-3 py-1.5">Most figures come from FRED. Add its free key in Settings, under Connections.</p>}
        <div role="tabpanel" className="min-h-0 flex-1 overflow-y-auto">
          {!data ? !error && <p className="p-4 text-muted-foreground">Loading the figures.</p>
            : tab === "fed" ? (data.fed ? <Fed fed={data.fed} /> : <p className="p-4">The prices of Fed futures are being loaded.</p>)
            : tab === "figures" ? <Figures figures={data.figures} open={open} onOpen={(id) => onPart(`figures/${id}`)} {...{ version, instruments }} />
            : tab === "positions" ? <Positions positions={data.positions} {...{ version, instruments }} />
            : tab === "relations" ? <Relations {...{ version, instruments }} />
            : tab === "countries" ? <Countries countries={data.countries} />
            : tab === "report" ? <Report {...{ instruments, timezone }} />
            : loading ? <p className="p-4">The figures are loaded for the first time. This takes about three minutes.</p>
            : <Overview data={data} onPart={onPart} />}
        </div>
      </div>
    </LanguageContext>
  );
}

const Card = ({ name, onOpen, children }: { name: string; onOpen?: () => void; children: React.ReactNode }) => (
  <section className="mb-3 break-inside-avoid border bg-card py-2">
    <h2 className="flex items-baseline justify-between px-3 pb-1 font-semibold">
      {name}
      {onOpen && <button type="button" onClick={onOpen} className="font-normal text-muted-foreground underline underline-offset-4 hover:text-primary">More</button>}
    </h2>
    {children}
  </section>
);

const extremeText = (p: Position) => ((p.rank ?? 0) > 0.5 ? "very bullish" : "very bearish");

function Overview({ data, onPart }: { data: MacroPage; onPart: (part: string) => void }) {
  const { fed, figures, positions } = data;
  const next = fed?.meetings[0];
  const unusual = figures.filter((f) => isExtreme(f.rank));
  const crowded = positions.filter((p) => isExtreme(p.rank));
  const { data: reports } = useLoaded("reports", api.macroReports);
  const newest = reports?.[0];
  return (
    <div className="gap-3 p-3 pb-0 lg:columns-2 2xl:columns-3">
      {fed && next && (
        <Card name={`Fed on ${dayText(next.day)}`} onOpen={() => onPart("fed")}>
          <div className="px-3 pb-1">
            <p className="mb-2 text-muted-foreground">The rate is {rangeText(fed.low, fed.high)} now</p>
            <Chances meeting={next} />
          </div>
        </Card>
      )}
      <Card name="Unusual now">
        <div className="space-y-2 px-3 pb-1">
          <p className="text-muted-foreground">Among the highest or lowest 5 of 100 values: of five years for figures, and of three for traders</p>
          {!unusual.length && !crowded.length && <p>Nothing.</p>}
          <ul className="flex flex-wrap gap-1.5">
            {unusual.map((f) => (
              <li key={f.id}><button type="button" onClick={() => onPart(`figures/${f.id}`)} className="border px-2 py-1 text-left hover:border-primary">{f.name} <span className="text-muted-foreground">{(f.rank ?? 0) > 0.5 ? "near its high" : "near its low"}</span></button></li>
            ))}
            {crowded.map((p) => (
              <li key={p.code}><button type="button" onClick={() => onPart("positions")} className="border px-2 py-1 text-left hover:border-primary">Traders in {p.name} <span className="text-muted-foreground">{extremeText(p)}</span></button></li>
            ))}
          </ul>
        </div>
      </Card>
      <Card name="Newest report" onOpen={() => onPart("report")}>
        <div className="px-3 pb-1">
          {newest ? <Say words={newest.headline} /> : <p className="text-muted-foreground">None yet. Under Report, one is written from all these numbers when you ask for it.</p>}
        </div>
      </Card>
      {GROUPS.map((group) => (
        <Card key={group.id} name={group.name}>
          {figures.filter((f) => f.group === group.id).map((f) => <FigureRow key={f.id} figure={f} onOpen={(id) => onPart(`figures/${id}`)} />)}
        </Card>
      ))}
    </div>
  );
}
