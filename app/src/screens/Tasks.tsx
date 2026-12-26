import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, type Prepared, type Settings, type Task, type TaskHistory } from "@/lib/api";
import { formatSpan } from "@/lib/time";
import { cn } from "@/lib/utils";

const STATE: Record<Task["state"], { name: string; tone: string }> = {
  working: { name: "Working", tone: "text-primary" },
  idle: { name: "Up to date", tone: "text-positive" },
  waiting: { name: "Waiting", tone: "text-primary" },
  paused: { name: "Paused", tone: "text-muted-foreground" },
  off: { name: "Not set up", tone: "text-muted-foreground" },
  error: { name: "Problem", tone: "text-destructive" },
};
const number = new Intl.NumberFormat("en-US");

function clock(iso: string, timezone: string) {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: timezone, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

function TaskRow({ task, now, busy, onPause, onRun }: {
  task: Task;
  now: number;
  busy: boolean;
  onPause: (paused: boolean) => void;
  onRun: () => void;
}) {
  const { name, tone } = STATE[task.state];
  const share = task.total ? Math.min(1, (task.done ?? 0) / task.total) : null;
  const facts = [
    share !== null && `${number.format(task.done ?? 0)} of ${number.format(task.total!)} ${task.unit}`,
    task.state === "working" && task.per_minute ? `${task.per_minute} a minute` : "",
    task.seconds_left !== null && `about ${formatSpan(task.seconds_left)} left`,
    task.last && `last ${formatSpan((now - Date.parse(task.last)) / 1000)} ago`,
    task.next && Date.parse(task.next) > now && `next in ${formatSpan((Date.parse(task.next) - now) / 1000)}`,
  ].filter(Boolean);
  return (
    <li className="surface p-3">
      <div className="flex items-center gap-x-3">
        <h3 className="shrink-0 font-semibold">{task.name}</h3>
        <span className={cn("shrink-0", tone)}>{name}</span>
        <span className="min-w-0 flex-1 truncate text-muted-foreground max-md:hidden" title={task.about}>{task.about}</span>
        <span className="ml-auto flex shrink-0 gap-2">
          {task.can_run && <Button variant="outline" disabled={busy} onClick={onRun} aria-label={`Run ${task.name} now`}>Run now</Button>}
          {task.can_pause && task.state !== "off" && (
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => onPause(task.state !== "paused")}
              aria-label={`${task.state === "paused" ? "Continue" : "Pause"} ${task.name}`}
            >
              {task.state === "paused" ? "Continue" : "Pause"}
            </Button>
          )}
        </span>
      </div>
      {share !== null && (
        <div role="progressbar" aria-label={task.name} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.floor(share * 100)} className="mt-2 flex items-center gap-3">
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
            <div className={cn("h-full transition-[width] duration-500", share === 1 ? "bg-positive" : "bg-primary")} style={{ width: `${share * 100}%` }} />
          </div>
          <span className="w-10 text-right tabular-nums">{Math.floor(share * 100)}%</span>
        </div>
      )}
      {task.message && <p className={cn("mt-1", task.state === "error" && "text-destructive")}>{task.message}</p>}
      <p className="mt-1 text-muted-foreground tabular-nums">{facts.join(" · ")}</p>
    </li>
  );
}

/** The day columns, and what the numbers count. */
const COUNTED = [
  { id: "history", name: "Candles added" },
  { id: "news", name: "Stories loaded" },
  { id: "sentiment", name: "Stories rated" },
  { id: "comments", name: "Stories explained" },
];

function History({ history, tasks, timezone }: { history: TaskHistory; tasks: Task[]; timezone: string }) {
  const days = [...new Set(history.days.map((d) => d.day))].slice(0, 7);
  const count = useMemo(() => new Map(history.days.map((d) => [`${d.task} ${d.day}`, d.done])), [history]);
  const nameOf = (id: string) => tasks.find((t) => t.id === id)?.name ?? id;
  return (
    <>
      <section className="surface mt-2 p-4">
      <h2 className="mb-2 text-lg font-semibold">Last 7 days</h2>
      <div className="overflow-x-auto">
        <table className="w-full text-right tabular-nums">
          <thead className="text-muted-foreground">
            <tr className="border-b">
              <th className="py-1 pr-4 text-left font-normal">Day</th>
              {COUNTED.map((c) => <th key={c.id} className="px-3 py-1 font-normal">{c.name}</th>)}
            </tr>
          </thead>
          <tbody>
            {days.map((day) => (
              <tr key={day} className="border-b">
                <th className="py-1 pr-4 text-left font-normal">
                  {new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "2-digit", month: "short", timeZone: "UTC" }).format(new Date(day))}
                </th>
                {COUNTED.map((c) => (
                  <td key={c.id} className="px-3 py-1">{number.format(count.get(`${c.id} ${day}`) ?? 0)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </section>
      <section className="surface mt-2 p-4">
      <h2 className="mb-2 text-lg font-semibold">Problems</h2>
      {history.problems.length === 0 ? (
        <p className="text-muted-foreground">No task had a problem for longer than a minute.</p>
      ) : (
        <ul className="space-y-1">
          {history.problems.map((p) => (
            <li key={`${p.task} ${p.started_at}`} className="grid grid-cols-[8rem_1fr] gap-3 border-b pb-1 last:border-b-0">
              <span className="text-muted-foreground tabular-nums">{clock(p.started_at, timezone)}</span>
              <span>
                <b className="font-semibold">{nameOf(p.task)}</b>: {p.message}{" "}
                {p.ended_at ? (
                  <span className="text-positive">Over after {formatSpan((Date.parse(p.ended_at) - Date.parse(p.started_at)) / 1000)}.</span>
                ) : (
                  <span className="text-destructive">Not solved yet.</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      </section>
    </>
  );
}

/** The instruments of the watchlist, and how much of each is loaded, rated and explained. */
function Preparation({ list, onFirst }: { list: Prepared[]; onFirst: (symbol: string) => void }) {
  const share = (done: number, total: number) => (
    <span className={done >= total ? "text-positive" : "text-primary"}>{number.format(done)} of {number.format(total)}</span>
  );
  return (
    <section className="surface mt-2 p-4">
      <h2 className="mb-1 text-lg font-semibold">Your instruments</h2>
      <p className="mb-2 text-muted-foreground">Only what is in your watchlist is loaded. A new one goes first. News is that of the last 30 days, explanations are for the important news of the last 7.</p>
      <div className="overflow-x-auto">
        <table className="w-full text-right tabular-nums">
          <thead className="text-muted-foreground">
            <tr className="border-b">
              {["Instrument", "Charts", "Candles", "News", "Rated", "Explained", ""].map((h) => (
                <th key={h} className={cn("px-3 py-1 font-normal", h === "Instrument" && "pl-0 text-left")}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.map((p) => (
              <tr key={p.symbol} className="border-b">
                <th className="py-1 pr-3 text-left font-semibold" title={p.name}>{p.symbol}</th>
                <td className="px-3">{share(p.charts, p.charts_total)}</td>
                <td className="px-3">{number.format(p.candles)}</td>
                <td className="px-3">{number.format(p.news)}</td>
                <td className="px-3">{p.news ? share(p.rated, p.news) : "–"}</td>
                <td className="px-3">{p.important ? share(p.explained, p.important) : "–"}</td>
                <td className="py-1 pl-3">
                  {p.first ? (
                    <span className="text-primary">First</span>
                  ) : p.charts < p.charts_total || p.rated < p.news || p.explained < p.important ? (
                    <Button variant="outline" onClick={() => onFirst(p.symbol)} aria-label={`Load ${p.symbol} first`}>Load first</Button>
                  ) : (
                    <span className="text-positive">Ready</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function Tasks({ timezone, onSettings }: { timezone: string; onSettings: (settings: Settings) => void }) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [history, setHistory] = useState<TaskHistory | null>(null);
  const [prepared, setPrepared] = useState<Prepared[]>([]);
  const [now, setNow] = useState(Date.now);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setTasks(await api.tasks());
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
    setNow(Date.now());
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 2000);
    const loadHistory = () => void api.taskHistory(timezone).then(setHistory, () => undefined);
    loadHistory();
    const slow = window.setInterval(loadHistory, 30_000);
    const loadPrepared = () => void api.preparation().then(setPrepared, () => undefined);
    loadPrepared();
    const often = window.setInterval(loadPrepared, 10_000);
    return () => {
      clearInterval(timer);
      clearInterval(slow);
      clearInterval(often);
    };
  }, [load, timezone]);

  async function act(id: string, action: () => Promise<unknown>) {
    setBusy(id);
    setError("");
    try {
      await action();
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div>
      <p className="mb-2 px-1 text-muted-foreground">What the app does in the background. It goes on when the window is closed, until you choose Quit beside the clock.</p>
      <p role="alert" className="px-1 text-destructive">{error}</p>
      <ul className="grid gap-2 xl:grid-cols-2">
        {tasks.map((task) => (
          <TaskRow
            key={task.id}
            task={task}
            now={now}
            busy={busy === task.id}
            onRun={() => void act(task.id, () => api.runTask(task.id))}
            onPause={(paused) => void act(task.id, async () => onSettings(await api.pauseTask(task.id, paused)))}
          />
        ))}
      </ul>
      {prepared.length > 0 && (
        <Preparation
          list={prepared}
          onFirst={(symbol) => void act(symbol, async () => {
            await api.prepareFirst(symbol);
            setPrepared(await api.preparation());
          })}
        />
      )}
      {history && <History history={history} tasks={tasks} timezone={timezone} />}
    </div>
  );
}
