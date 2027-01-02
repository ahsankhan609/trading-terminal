import { Shapes } from "@/components/Shapes";
import { Progress } from "@/components/Steps";
import { Hint } from "@/components/Hint";
import { api } from "@/lib/api";
import { dayText, useLoaded, type Words } from "@/lib/macro";
import { changeText, type Contest as ContestData, chanceText, type Goal, isGood, METHODS, methodName, pointsText, USUAL, type YearScore } from "@/lib/predictions";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say } from "@/screens/macro/parts";
import { GoalBar } from "./parts";
import { Renewed } from "./Renewed";

const ABOUT: Words = {
  english:
    "Only live predictions count here, also those of missed days that were made later: they use only what was known at that close, and models that had not learned from that day. A model wins when its chances were better than those of all others on at least 60 trading days, and luck explains such a lead in less than 5 of 100 cases. " +
    "All shares move together, so we count days and not rows.",
  urdu:
    "یہاں صرف live predictions گنی جاتی ہیں، چھوٹے ہوئے دنوں کی وہ بھی جو بعد میں بنیں: وہ صرف وہی دیکھتی ہیں جو اُس close پر معلوم تھا، اور ایسے models سے بنتی ہیں جنہوں نے اُس دن سے نہیں سیکھا تھا۔ کوئی model تب جیتتا ہے جب کم از کم 60 trading days میں اس کے chances باقی سب سے بہتر رہے ہوں، اور ایسی برتری 100 میں سے 5 سے کم بار محض اتفاق سے ملتی ہو۔ " +
    "سارے shares ایک ساتھ چلتے ہیں، اس لیے ہم دن گنتے ہیں، rows نہیں۔",
};
const PAST: Words = {
  english:
    "Each year was predicted by models that had learned only from the years before it. Prices of many companies that left the index are missing, so these numbers look a little too good. They never count in the contest.",
  urdu:
    "ہر سال کی prediction ایسے models نے کی جنہوں نے صرف اس سے پہلے کے سالوں سے سیکھا تھا۔ index سے نکل جانے والی بہت سی companies کی prices موجود نہیں، اس لیے یہ نمبر تھوڑے زیادہ اچھے لگتے ہیں۔ یہ مقابلے میں کبھی نہیں گنے جاتے۔",
};

const PAST_GOODS: Words = {
  english:
    "Each year was predicted by models that had learned only from the years before it. Until 2024 the prices are older ones: MetaQuotes for gold and silver, futures from Yahoo for oil and gas. From 2025 on they are those of IC Markets, on which the live predictions are made too. In the older years, the direction of oil looks better than chance. On the prices of IC Markets this lead was gone.",
  urdu:
    "ہر سال کی prediction ایسے models نے کی جنہوں نے صرف اس سے پہلے کے سالوں سے سیکھا تھا۔ 2024 تک prices پرانی ہیں: gold اور silver کے لیے MetaQuotes، oil اور gas کے لیے Yahoo کے futures۔ 2025 سے یہ IC Markets کی prices ہیں، جن پر live predictions بھی بنتی ہیں۔ پرانے سالوں میں oil کی direction اتفاق سے بہتر نظر آتی ہے۔ IC Markets کی prices پر یہ برتری نہیں رہی۔",
};

type Props = { goal: Goal; onGoal: (goal: Goal) => void; version: number | undefined; testing: string };

export function Contest({ goal, onGoal, version, testing }: Props) {
  const { kind, ahead, against } = goal;
  const { data, error } = useLoaded(`${kind}${ahead}${against}${version}`, () => api.predictionContest(kind, ahead, against));
  return (
    <div className="space-y-2">
      <GoalBar {...{ goal, onGoal }} />
      {error && <p role="alert" className="surface px-3 py-1.5 text-destructive">{error}</p>}
      {!data ? !error && <div className="surface p-4"><Shapes label="Loading the contest." /></div> : (
        <>
          <section aria-label="Live contest" className="surface space-y-3 py-4">
            <div className="space-y-2 px-4">
              <h2 className="text-[1.077rem] font-semibold">{verdict(data)}</h2>
              {data.days < data.enough_days && <div className="max-w-md"><Progress done={data.days} of={data.enough_days} label="Trading days with results" /></div>}
            </div>
            {data.scores.length > 0 && <Scores data={data} />}
            {data.later > 0 && <p className="px-4 text-muted-foreground">{data.later.toLocaleString("en-US")} of these predictions were made later, for days that were missed.</p>}
            <div className="px-4"><Say words={ABOUT} /></div>
          </section>
          <Renewed {...{ kind, version }} />
          <section aria-label="Tests from the past" className="surface space-y-3 py-4">
            <h2 className="px-4 text-[1.077rem] font-semibold">Tests from the past</h2>
            {data.years.length ? <Years years={data.years} ranked={kind === "share"} /> : <p className="px-4 text-muted-foreground">{testing ? `${testing}.` : "The past years are not tested yet."}</p>}
            <div className="px-4"><Say words={isGood(kind) ? PAST_GOODS : PAST} /></div>
          </section>
        </>
      )}
    </div>
  );
}

function verdict({ days, enough_days, winner }: ContestData) {
  if (days < enough_days) return `Too early to say: ${days} of ${enough_days} trading days have results`;
  if (winner === null) return "No winner: the leads can be luck";
  return winner === 0 ? `${USUAL} wins: no model is better than this simple rule` : `${methodName(winner)} is ahead of all others`;
}

const luckText = (luck: number) => (luck < 0.01 ? "under 1%" : chanceText(luck, 0));

function Scores({ data }: { data: ContestData }) {
  const first = data.scores[0]!;
  return (
    <div className="overflow-x-auto">
      <table>
        <thead>
          <tr className="text-right">
            <th className={cn(HEAD, "pl-4 text-left")}>Since {dayText(data.since!)}</th>
            <th className={HEAD}>Direction right</th>
            <th className={HEAD}><Hint focusable tip={() => "Against the usual direction, as an average of the days."}>Lead</Hint></th>
            <th className={HEAD}><Hint focusable tip={() => "How often luck alone gives such a lead. Under 5% is a real sign."}>Can be luck</Hint></th>
            <th className={HEAD}><Hint focusable tip={() => "How far the chances were from what came true. 0.25 is what a coin gets. Lower is better."}>Error of the chances</Hint></th>
            <th className={HEAD}><Hint focusable tip={() => "How many results were inside the likely range. It should be 80%."}>In the range</Hint></th>
            {first.spread !== null && <th className={HEAD}><Hint focusable tip={() => "The best fifth of its list less the worst fifth, as an average of the days, before any costs."}>Top less bottom</Hint></th>}
            <th className={HEAD}>Predictions</th>
          </tr>
        </thead>
        <tbody className="text-right">
          {data.scores.map((s) => (
            <tr key={s.method} className="border-t border-border/60">
              <th scope="row" className={cn(CELL, "pl-4 text-left font-semibold")}>{methodName(s.method)}{data.winner === s.method && <span className="ml-2 text-primary">Ahead</span>}</th>
              <td className={CELL}>{chanceText(s.right)}</td>
              <td className={cn(CELL, s.lead > 0 ? "text-positive" : s.lead < 0 && "text-destructive")}>{pointsText(s.lead * 100)}</td>
              <td className={CELL}>{luckText(s.luck)}</td>
              <td className={CELL}>{s.error.toFixed(4)}</td>
              <td className={CELL}>{chanceText(s.inside)}</td>
              {first.spread !== null && <td className={CELL}>{s.spread === null ? "–" : changeText(s.spread)}</td>}
              <td className={CELL}>{s.rows.toLocaleString("en-US")}</td>
            </tr>
          ))}
          <tr className="border-t border-border/60">
            <th scope="row" className={cn(CELL, "pl-4 text-left font-normal")}>{USUAL}</th>
            <td className={CELL}>{chanceText(first.usual_right)}</td>
            <td className={CELL} /><td className={CELL} />
            <td className={CELL}>{first.usual_error.toFixed(4)}</td>
            <td className={CELL} colSpan={first.spread !== null ? 3 : 2} />
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** The same models in each past year. What beat the usual direction is green. */
function Years({ years, ranked }: { years: YearScore[]; ranked: boolean }) {
  const listed = [...new Set(years.map((y) => y.year))];
  const sum = (rows: YearScore[], value: (y: YearScore) => number, weight: (y: YearScore) => number = (y) => y.rows) =>
    rows.reduce((total, y) => total + value(y) * weight(y), 0) / rows.reduce((total, y) => total + weight(y), 0);
  const lines = [
    { name: listed.length > 1 ? `${listed.at(-1)} to ${listed[0]}` : "All", rows: years, strong: true },
    ...listed.map((year) => ({ name: `${year}`, rows: years.filter((y) => y.year === year), strong: false })),
  ];
  return (
    <div className="overflow-x-auto">
      <table>
        <thead>
          <tr>
            <td />
            <th className={cn(HEAD, "text-center")} colSpan={4}>Direction right</th>
            <th className={cn(HEAD, "text-center")} colSpan={3}>In the range (should be 80%)</th>
            {ranked && <th className={cn(HEAD, "text-center")} colSpan={3}>Best fifth less worst fifth, on average</th>}
          </tr>
          <tr className="text-right">
            <th className={cn(HEAD, "pl-4 text-left")}>Year</th>
            <th className={HEAD}>{USUAL}</th>
            {[0, 1, ...(ranked ? [2] : [])].flatMap((part) => METHODS.map((m) => <th key={`${part}${m.id}`} className={HEAD}>{m.name}</th>))}
          </tr>
        </thead>
        <tbody className="text-right">
          {lines.map((line) => {
            const of = (method: number) => line.rows.filter((y) => y.method === method);
            const usual = sum(of(1), (y) => y.usual_right);
            return (
              <tr key={line.name} className={cn("border-t border-border/60", line.strong && "font-semibold")}>
                <th scope="row" className={cn(CELL, "pl-4 text-left", !line.strong && "font-normal")}>{line.name}</th>
                <td className={CELL}>{chanceText(usual)}</td>
                {METHODS.map((m) => {
                  const right = sum(of(m.id), (y) => y.right);
                  return <td key={m.id} className={cn(CELL, right > usual && "text-positive")}>{chanceText(right)}</td>;
                })}
                {METHODS.map((m) => <td key={m.id} className={CELL}>{chanceText(sum(of(m.id), (y) => y.inside))}</td>)}
                {ranked && METHODS.map((m) => <td key={m.id} className={CELL}>{changeText(sum(of(m.id), (y) => y.spread ?? 0, (y) => y.days))}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
