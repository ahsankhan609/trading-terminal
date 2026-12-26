import { useEffect, useState } from "react";
import { Shapes } from "@/components/Shapes";
import { Select } from "@/components/ui/input";
import { type AiJob, type AiModel, type AiPage, api, type RatingRecord } from "@/lib/api";
import { modelName } from "@/lib/models";
import { ago, useNow } from "@/lib/news";
import { formatShort, formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const HEAD = "py-1.5 pr-4 font-normal";
const CELL = "py-2 pr-4 align-top";
const EVERY = 10_000;
const PLACES = ["First", "Then", "Then"];
const number = new Intl.NumberFormat("en-US");

function stateOf(model: AiModel, timezone: string) {
  if (model.limit_reached) return { text: "Done for today", tone: "text-primary" };
  if (model.rests_until) return { text: `Busy, again at ${formatTime(model.rests_until, timezone).split(", ").at(-1)}`, tone: "text-primary" };
  switch (model.last) {
    case "error": return { text: "Problem", tone: "text-destructive" };
    case null: return { text: "Not asked yet", tone: "text-muted-foreground" };
    default: return { text: "Works", tone: "text-positive" };
  }
}

/** What each AI model does and how much of its free limit is used. */
export function Models({ timezone }: { timezone: string }) {
  const [page, setPage] = useState<AiPage | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(0);
  const now = useNow(10_000);
  useEffect(() => {
    let stale = false;
    const load = () => api.ai().then((found) => { if (!stale) { setPage(found); setError(""); } }, (e: Error) => !stale && setError(e.message));
    void load();
    const timer = window.setInterval(load, EVERY);
    return () => { stale = true; clearInterval(timer); };
  }, [saved]);

  async function choose(jobs: AiJob[]) {
    if (!page) return;
    setPage({ ...page, jobs });
    try {
      await api.saveSettings({ ai_models: Object.fromEntries(jobs.map((j) => [j.id, j.models])) });
    } catch (e) {
      setError((e as Error).message);
    }
    setSaved((n) => n + 1);
  }

  if (!page) return error ? <p role="alert" className="text-destructive">{error}</p> : <Shapes kind="cards" />;
  const changed = page.jobs.some((j) => j.models.join() !== j.ours.join());
  return (
    <>
      <section className="surface mb-2 p-4">
        <h2 className="mb-1 text-lg font-semibold">Who does what</h2>
        <p className="mb-3 max-w-[90ch] text-muted-foreground">
          The first model does the work. The next one helps when the first is busy or has done its requests of the day. Strong
          models have few requests, so keep them for reports.
        </p>
        {error && <p role="alert" className="mb-3 text-destructive">{error}</p>}
        <ul>
          {page.jobs.map((job) => (
            <li key={job.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b py-2.5 last:border-b-0">
              <div className="min-w-60 flex-1">
                <p className="font-semibold">{job.name}</p>
                <p className="text-muted-foreground">{job.about}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                {PLACES.slice(0, job.kind === "rating" ? 2 : 3).map((place, n) => (
                  <Choice
                    key={n}
                    label={`${job.name}: ${n === 0 ? "first model" : `model ${n + 1}`}`}
                    place={place}
                    value={job.models[n] ?? ""}
                    models={page.models.filter((m) => m.kind === job.kind && (m.model === job.models[n] || !job.models.includes(m.model)))}
                    disabled={n > job.models.length}
                    onChoose={(model) => {
                      const models = [...job.models];
                      if (model) models[n] = model;
                      else models.splice(n, 1);
                      void choose(page.jobs.map((j) => (j.id === job.id ? { ...j, models } : j)));
                    }}
                    needed={n === 0}
                  />
                ))}
              </div>
            </li>
          ))}
        </ul>
        {changed && (
          <button type="button" onClick={() => void choose(page.jobs.map((j) => ({ ...j, models: j.ours })))} className="mt-3 underline underline-offset-4 hover:text-primary">
            Back to the plan of the app
          </button>
        )}
      </section>
      <section className="surface mb-2 p-4">
        <h2 className="mb-1 text-lg font-semibold">Use of today</h2>
        <p className="mb-3 max-w-[90ch] text-muted-foreground">
          All of them are free. The app stays below their limits by itself: what is too much waits for its turn, first your
          clicks, then new news, then old news. The next day of the limits starts on {formatShort(page.new_day_at, timezone)}.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[54rem]">
            <thead>
              <tr className="border-b text-left text-muted-foreground">
                <th className={HEAD}>Model</th><th className={HEAD}>Work</th><th className={cn(HEAD, "text-right")}>Used today</th>
                <th className={cn(HEAD, "text-right")}>No answer</th><th className={cn(HEAD, "text-right")}>Limit a minute</th><th className={HEAD}>Now</th>
              </tr>
            </thead>
            <tbody>
              {page.models.map((model) => {
                const { text, tone } = stateOf(model, timezone);
                return (
                  <tr key={model.model} className="border-b">
                    <th scope="row" className={cn(CELL, "text-left font-semibold whitespace-nowrap")}>{model.name}</th>
                    <td className={CELL}>
                      {model.jobs.length ? model.jobs.join(". ") : "No job"}
                      <span className="block text-muted-foreground">{model.about}</span>
                    </td>
                    <td className={cn(CELL, "text-right whitespace-nowrap")}>
                      {number.format(model.used)}{model.a_day ? ` of ${number.format(model.a_day)}` : ""}
                      {model.a_day && (
                        <span aria-hidden className="mt-1 ml-auto block h-1 w-24 overflow-hidden rounded-full bg-muted">
                          <span className="block h-full bg-primary" style={{ width: `${Math.min(100, (model.used / model.a_day) * 100)}%` }} />
                        </span>
                      )}
                    </td>
                    <td className={cn(CELL, "text-right")}>{number.format(model.refused)}</td>
                    <td className={cn(CELL, "text-right")}>{model.a_minute}</td>
                    <td className={cn(CELL, "whitespace-nowrap", tone)}>{text}{model.last_at && <span className="block text-muted-foreground">asked {ago(model.last_at, now)}</span>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-3 max-w-[90ch] text-muted-foreground">
          “No answer” means that the model was busy or that something went wrong. Google counts these too. Only requests of this
          app are counted, not those of other programs with the same key.
        </p>
      </section>
      <section className="surface p-4">
        <h2 className="mb-1 text-lg font-semibold">Are the news ratings right?</h2>
        <p className="mb-3 max-w-[90ch] text-muted-foreground">
          The price just before each rated item is compared with the price an hour and a day later. Only ratings with an arrow
          count. Items about the same instrument in the same hour (or on the same day) count once, because they share one move of the price.
        </p>
        <Ratings records={page.ratings} />
      </section>
    </>
  );
}

type ChoiceProps = {
  label: string;
  place: string;
  value: string;
  models: AiModel[];
  disabled: boolean;
  /** There is no job without a first model. */
  needed: boolean;
  onChoose: (model: string) => void;
};

function Choice({ label, place, value, models, disabled, needed, onChoose }: ChoiceProps) {
  return (
    <label className="block">
      <span aria-hidden className="block text-sm text-muted-foreground">{place}</span>
      <Select aria-label={label} value={value} disabled={disabled} onChange={(e) => onChoose(e.target.value)} className="w-60">
        {!needed && <option value="">Nobody</option>}
        {models.map((m) => <option key={m.model} value={m.model}>{m.name}</option>)}
      </Select>
    </label>
  );
}

export function verdict({ few, luck, right, calls, days }: RatingRecord) {
  if (few) return `Too early: only ${days} ${days === 1 ? "day" : "days"} so far`;
  if (luck) return "Could be luck";
  return right * 2 > calls ? "Better than luck" : "Worse than luck";
}

function Ratings({ records }: { records: RatingRecord[] }) {
  if (!records.length) return <p className="text-muted-foreground">Nothing is compared yet. The first check runs some minutes after the start.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[46rem]">
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            <th className={HEAD}>Model</th><th className={HEAD}>After</th><th className={cn(HEAD, "text-right")}>Right</th>
            <th className={cn(HEAD, "text-right")}>Average move its way</th><th className={HEAD}>What it says</th>
          </tr>
        </thead>
        <tbody>
          {records.map((r) => (
            <tr key={r.model + r.after} className="border-b">
              <th scope="row" className={cn(CELL, "text-left font-semibold whitespace-nowrap")}>{modelName(r.model)}</th>
              <td className={CELL}>{r.after === "hour" ? "1 hour" : "1 day"}</td>
              <td className={cn(CELL, "text-right whitespace-nowrap")}>{number.format(r.right)} of {number.format(r.calls)} ({Math.round((r.right / r.calls) * 100)}%)</td>
              <td className={cn(CELL, "text-right", r.average > 0 ? "text-positive" : "text-destructive")}>{r.average > 0 ? "+" : "−"}{Math.abs(r.average).toFixed(3)}%</td>
              <td className={cn(CELL, "text-muted-foreground")}>{verdict(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
