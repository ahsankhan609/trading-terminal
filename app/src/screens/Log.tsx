import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { api, type LogEntry } from "@/lib/api";
import { formatTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const AREAS = [
  { id: "", name: "Everything" },
  { id: "app", name: "Start, end and errors" },
  { id: "action", name: "What I did" },
  { id: "task", name: "Background tasks" },
  { id: "prices", name: "Prices and MetaTrader" },
  { id: "database", name: "Database" },
  { id: "usage", name: "Speed and memory" },
  { id: "page", name: "Errors of the windows" },
];
const TIMES = [
  { hours: 1, name: "The last hour" },
  { hours: 24, name: "The last day" },
  { hours: 168, name: "The last week" },
  { hours: 0, name: "All" },
];
const TONE = { info: "text-muted-foreground", warning: "text-primary", error: "text-destructive" };
const PAGE = 200; // as many as the backend sends at once

function Line({ entry, timezone }: { entry: LogEntry; timezone: string }) {
  const { traceback, ...rest } = entry.details ?? {};
  const more = [Object.keys(rest).length > 0 && JSON.stringify(rest, null, 1), traceback].filter(Boolean).join("\n");
  const text = (
    <>
      <span className="text-muted-foreground tabular-nums">{formatTime(entry.at, timezone, true)}</span>
      <span className={TONE[entry.level]}>{entry.level}</span>
      <span className="truncate text-muted-foreground">{entry.area}</span>
      <span className="min-w-0 break-words">{entry.message}</span>
    </>
  );
  const grid = "grid grid-cols-[13rem_4.5rem_7rem_minmax(0,1fr)] gap-3 py-0.5";
  if (!more) return <li className={cn("border-b", grid)}>{text}</li>;
  return (
    <li className="border-b">
      <details>
        <summary className={cn("cursor-pointer hover:bg-muted", grid)}>{text}</summary>
        <pre className="tile mb-1 overflow-x-auto p-2 whitespace-pre-wrap text-muted-foreground">{more}</pre>
      </details>
    </li>
  );
}

export function Log({ timezone }: { timezone: string }) {
  const [area, setArea] = useState("");
  const [problems, setProblems] = useState(false);
  const [hours, setHours] = useState(24);
  const [search, setSearch] = useState("");
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [more, setMore] = useState(false);
  const [message, setMessage] = useState("");

  const load = useCallback(
    (before?: number) =>
      api.log({
        area,
        problems,
        search: search.trim(),
        after: hours ? new Date(Date.now() - hours * 3600_000).toISOString() : undefined,
      }, before),
    [area, problems, search, hours],
  );

  useEffect(() => {
    let stale = false;
    const timer = window.setTimeout(() => {
      load().then(
        (list) => {
          if (stale) return;
          setEntries(list);
          setMore(list.length === PAGE);
          setMessage("");
        },
        (e: Error) => !stale && setMessage(e.message),
      );
    }, 200);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [load]);

  async function older() {
    try {
      const list = await load(entries.at(-1)!.id);
      setEntries([...entries, ...list]);
      setMore(list.length === PAGE);
    } catch (e) {
      setMessage((e as Error).message);
    }
  }

  async function copy() {
    try {
      // Windows allows it only right after the click, so the text may follow later.
      const text = api.logReport().then((report) => new Blob([report.text], { type: "text/plain" }));
      await navigator.clipboard.write([new ClipboardItem({ "text/plain": text })]);
      setMessage("Copied. Paste it into the chat with Claude.");
    } catch (e) {
      setMessage(`The report could not be copied. ${(e as Error).message}`);
    }
  }

  return (
    <div className="surface p-4">
      <p className="mb-3 max-w-[90ch] text-muted-foreground">
        What the app did, from each start to its end. It is kept for 30 days, and errors for 90. Keys, passwords, account
        numbers and what you type are never in it.
      </p>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <Select aria-label="What" value={area} onChange={(e) => setArea(e.target.value)} className="w-56">
          {AREAS.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
        <Select aria-label="When" value={hours} onChange={(e) => setHours(Number(e.target.value))} className="w-40">
          {TIMES.map((t) => <option key={t.hours} value={t.hours}>{t.name}</option>)}
        </Select>
        <Input aria-label="Search the log" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} className="w-52" />
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={problems} onChange={(e) => setProblems(e.target.checked)} className="size-4 accent-primary" />
          Only problems
        </label>
        <Button variant="outline" className="ml-auto" onClick={() => void copy()} title="A text about the last days, without private details">
          Copy a report
        </Button>
      </div>
      <p role="status" className="text-primary">{message}</p>
      <ul>{entries.map((e) => <Line key={e.id} entry={e} timezone={timezone} />)}</ul>
      {!entries.length && !message && <p className="text-muted-foreground">Nothing was noted.</p>}
      {more && <Button variant="outline" className="mt-3" onClick={() => void older()}>Show older ones</Button>}
    </div>
  );
}
