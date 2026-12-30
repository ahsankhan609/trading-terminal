import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { useCallback, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { api, type Quote } from "@/lib/api";
import { useLoaded } from "@/lib/macro";
import { type Goal, KINDS, METHODS } from "@/lib/predictions";
import { LanguageContext, Segments, useLanguage } from "@/screens/macro/parts";
import { Contest } from "@/screens/predictions/Contest";
import { History } from "@/screens/predictions/History";
import { Opened } from "@/screens/predictions/Opened";
import { Patterns } from "@/screens/predictions/Patterns";
import { Today } from "@/screens/predictions/Today";

const TABS = [
  { id: "today", name: "Today" },
  { id: "history", name: "History" },
  { id: "contest", name: "Contest" },
  { id: "patterns", name: "Patterns" },
] as const;
type TabId = (typeof TABS)[number]["id"];

const GOAL = "prediction-goal";
const FIRST: Goal = { kind: "share", ahead: 1, against: true, method: 2 };

function savedGoal(): Goal {
  try {
    const saved = { ...FIRST, ...JSON.parse(localStorage.getItem(GOAL) ?? "{}") } as Goal;
    const known = [1, 2, 3].includes(saved.ahead) && METHODS.some((m) => m.id === saved.method) && KINDS.some((k) => k.id === saved.kind);
    return known ? { ...saved, against: saved.kind === "share" && Boolean(saved.against) } : FIRST;
  } catch {
    return FIRST;
  }
}

type Props = {
  /** The tab, or the number of the prediction that is open. */
  part: string;
  onPart: (part: string) => void;
  version: number | undefined;
  quotes: Quote[];
  timezone: string;
};

/** What three models say about the next days, and how often they were right. */
export function Predictions({ part, onPart, version, quotes, timezone }: Props) {
  const [language, setLanguage] = useLanguage();
  const [goal, setGoal] = useState(savedGoal);
  const [tests, setTests] = useState(false);
  const [from, setFrom] = useState<TabId>("today"); // where the open prediction was chosen
  const { data, error } = useLoaded(`${version}`, api.predictions);
  const open = /^\d+$/.test(part) ? Number(part) : null;
  const tab = open !== null ? from : (TABS.find((t) => t.id === part)?.id ?? "today");
  const change = useCallback((next: Goal) => {
    setGoal(next);
    localStorage.setItem(GOAL, JSON.stringify(next));
  }, []);
  const show = useCallback((id: number) => {
    setFrom(tab);
    onPart(`${id}`);
  }, [tab, onPart]);
  const shared = { goal, onGoal: change, version };
  return (
    <LanguageContext value={language}>
      <div className="flex h-full flex-col gap-2 px-2">
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
          <div role="tablist" aria-label="Predictions" className="segmented flex-wrap">
            {TABS.map((t) => (
              <PageLink key={t.id} to={screenPath("predictions", t.id === "today" ? "" : t.id)} role="tab" aria-selected={t.id === tab} onOpen={() => onPart(t.id)}>{t.name}</PageLink>
            ))}
          </div>
          <Segments label="Language of the explanations" className="bg-card" value={language} onChange={setLanguage} choices={[{ id: "urdu", name: "Urdu" }, { id: "english", name: "English" }]} />
        </div>
        {error && <p role="alert" className="surface px-3 py-1.5 text-destructive">{error}</p>}
        <div role="tabpanel" className="min-h-0 flex-1 overflow-y-auto rounded-lg pb-2">
          {open !== null ? <Opened id={open} {...shared} onBack={() => onPart(from)} onOpen={(id) => onPart(`${id}`)} quotes={quotes} timezone={timezone} />
            : !data ? !error && <div className="surface p-4"><Shapes label="Loading the predictions." /></div>
            : tab === "history" ? <History {...shared} onOpen={show} symbols={data.rows.map((r) => r.symbol)} tests={tests} onTests={setTests} />
            : tab === "contest" ? <Contest {...shared} testing={data.state.testing} />
            : tab === "patterns" ? <Patterns {...shared} tests={tests} onTests={setTests} />
            : <Today data={data} goal={goal} onGoal={change} onOpen={show} timezone={timezone} />}
        </div>
      </div>
    </LanguageContext>
  );
}
