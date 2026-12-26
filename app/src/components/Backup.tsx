import { isTauri } from "@tauri-apps/api/core";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, type BackupContents, type BackupFile, type BackupFolder, type RestoreStatus } from "@/lib/api";
import { forgetChoices } from "@/lib/choices";
import { cn } from "@/lib/utils";

type Props = { timezone: string; onError: (message: string) => void };

const wait = (milliseconds: number) => new Promise((done) => setTimeout(done, milliseconds));
const count = (value = 0) => value.toLocaleString("en-US");
const size = (bytes: number) => (bytes >= 2 ** 30 ? `${(bytes / 2 ** 30).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 2 ** 20))} MB`);
const timeOf = (iso: string, timezone: string) =>
  new Date(iso).toLocaleString("en-GB", { timeZone: timezone, day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** What is in a backup, in a few numbers that can be compared with the app. */
function Inside({ contents, timezone }: { contents: BackupContents; timezone: string }) {
  const { rows } = contents;
  const parts = [
    ["Candles", count(rows.candles)],
    ["News", count(rows.news)],
    ["Calendar events", count(rows.calendar_events)],
    ["Charts with drawings", count(rows.chart_drawings)],
    ["Saved chart layouts", count(rows.chart_layouts)],
    ["Newest news", contents.newest_news ? timeOf(contents.newest_news, timezone) : "–"],
  ];
  return (
    <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
      {parts.map(([name, value]) => (
        <div key={name}><dt className="text-sm text-muted-foreground">{name}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}

/** The browser saves the file into its Downloads folder, as any other download. */
async function download(file: BackupFile) {
  const link = document.createElement("a");
  link.href = await api.backupAddress(file.name);
  link.download = file.name;
  link.click();
}

export function Backup({ timezone, onError }: Props) {
  const [place, setPlace] = useState<BackupFolder | null>(null);
  const [making, setMaking] = useState(false);
  const [given, setGiven] = useState<BackupFile | null>(null);
  const gone = useRef(false);
  const look = useCallback(async () => {
    const next = await api.backups();
    if (!gone.current) setPlace(next);
    return next;
  }, []);
  const running = making || !!place?.running;
  useEffect(() => {
    gone.current = false;
    void look().catch(() => undefined);
    const timer = window.setInterval(() => void look().catch(() => undefined), running ? 1000 : 4000);
    return () => {
      gone.current = true;
      clearInterval(timer);
    };
  }, [look, running]);

  /** Always a new one, so that nothing newer than the last backup is missing. */
  async function make() {
    setMaking(true);
    setGiven(null);
    try {
      const before = (await look()).files[0]?.made_at;
      await api.runTask("backup");
      let now = await look();
      while (now.running) {
        await wait(1000);
        now = await look().catch(() => now);
      }
      const newest = now.files[0];
      if (!newest || newest.made_at === before) throw new Error(now.error || "The backup could not be made.");
      await download(newest);
      setGiven(newest);
    } catch (e) {
      onError((e as Error).message);
    }
    setMaking(false);
  }

  if (!place) return null;
  return (
    <>
      <div className="tile mb-2">
        <h3 className="mb-1 font-semibold">Save everything in one file</h3>
        <p className="mb-3 max-w-[70ch] text-muted-foreground">
          All prices, news, ratings, comments, drawings, charts, settings and the log, as they are at this moment. The file goes to your
          Downloads folder. Upload it to Google Drive, or keep it where you like. Your API keys and logins are not in it.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={running} onClick={() => void make()}>{running ? "Making the backup…" : "Download a new backup"}</Button>
          <span role="status" className="text-muted-foreground">
            {running && `${place.doing || "Starting"}. This takes about a minute.`}
          </span>
        </div>
        {given && !running && (
          <div className="mt-3">
            <p>
              <span className="font-semibold text-positive">Complete and checked.</span> {given.name} ({size(given.bytes)}) has everything
              up to {timeOf(given.made_at, timezone)}. Once it is uploaded, you can delete the older copies there.
            </p>
            {given.contents && <Inside contents={given.contents} timezone={timezone} />}
          </div>
        )}
      </div>
      {!isTauri() && <BringBack timezone={timezone} onError={onError} />}
      <div className="tile mb-4">
        <h3 className="mb-1 font-semibold">Copies on this laptop</h3>
        <p className="mb-3 max-w-[70ch] text-muted-foreground">
          The app also makes one by itself every Sunday at noon, or at the next start, and keeps the last 2.
        </p>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <Button variant="outline" onClick={() => void api.openBackups().catch((e: Error) => onError(e.message))}>Open folder</Button>
          <span className="min-w-0 select-all break-all text-muted-foreground">{place.folder}</span>
        </div>
        {place.error && !running && <p role="status" className="mb-2 text-destructive">{place.error}</p>}
        {place.files.length > 0 ? (
          <ul aria-label="Backup files" className="max-w-[100ch] divide-y border-y">
            {place.files.map((f, n) => (
              <li key={f.name} className="flex flex-wrap items-center gap-x-4 py-1.5">
                <span className="min-w-0 flex-1 basis-48">{timeOf(f.made_at, timezone)}</span>
                <span className="w-20 text-right">{size(f.bytes)}</span>
                <span className={cn("w-32", n === 0 ? "text-positive" : "text-muted-foreground")}>{n === 0 ? "Newest" : f.before_update ? "Before an update" : ""}</span>
                <Button variant="outline" aria-label={`Download the backup of ${timeOf(f.made_at, timezone)}`} onClick={() => void download(f).catch((e: Error) => onError(e.message))}>Download</Button>
              </li>
            ))}
          </ul>
        ) : <p className="text-muted-foreground">There is no backup yet.</p>}
      </div>
    </>
  );
}

function BringBack({ timezone, onError }: Props) {
  const [status, setStatus] = useState<RestoreStatus | null>(null);
  const [sent, setSent] = useState<number | null>(null); // from 0 to 1, while the file is sent
  const [asked, setAsked] = useState<string | null>(null); // what the user has to confirm
  const [leaving, setLeaving] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const working = sent !== null || status?.state === "working";
  const look = useCallback(() => api.restore().then(setStatus, () => undefined), []);
  useEffect(() => {
    void look();
    const timer = window.setInterval(() => void look(), working ? 2000 : 15_000);
    return () => clearInterval(timer);
  }, [look, working]);

  async function choose(file: File | undefined) {
    if (!file) return;
    setSent(0);
    try {
      await api.bringBack(file, setSent);
      await look();
    } catch (e) {
      onError((e as Error).message);
    }
    setSent(null);
  }
  /** The app starts again with the other data, and this page is loaded again when it answers. */
  async function change(run: () => Promise<unknown>) {
    setAsked(null);
    setLeaving(true);
    try {
      await run();
    } catch (e) {
      setLeaving(false);
      onError((e as Error).message);
      return;
    }
    await wait(3000);
    while (!(await fetch("/", { cache: "no-store" }).then((r) => r.ok, () => false))) await wait(1000);
    forgetChoices();
    location.reload();
  }
  const act = (run: () => Promise<unknown>) => void run().then(look, (e: Error) => onError(e.message));

  if (!status) return null;
  const { state, contents, kept } = status;
  return (
    <div className="tile mb-2">
      <h3 className="mb-1 font-semibold">Bring back a backup</h3>
      <p className="mb-3 max-w-[70ch] text-muted-foreground">
        For a new computer, or when something went wrong. Choose the file that you downloaded here before. Nothing changes until you have seen what is in it.
      </p>
      <input ref={input} type="file" accept=".zip,.dump" className="hidden" aria-label="Backup file" onChange={(e) => {
        void choose(e.target.files?.[0]);
        e.target.value = "";
      }} />
      {leaving ? <p role="status">The app starts again with the other data. This page comes back by itself.</p>
        : state === "ready" && contents ? (
          <div>
            <p><span className="font-semibold text-positive">The backup is complete.</span> It was made on {timeOf(contents.made_at, timezone)}. What came later is not in it.</p>
            <Inside contents={contents} timezone={timezone} />
            <div className="mt-3 flex flex-wrap gap-2">
              <Button onClick={() => void change(api.useBackup)}>Use this data now</Button>
              <Button variant="outline" onClick={() => act(api.forgetBackup)}>Do not use it</Button>
            </div>
            <p className="mt-2 text-muted-foreground">Your present data is put aside, not deleted. You can go back to it here.</p>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" disabled={working} onClick={() => input.current?.click()}>{working ? "Working…" : "Choose the file…"}</Button>
            <span role="status" className={state === "failed" ? "text-destructive" : "text-muted-foreground"}>
              {sent !== null ? `Receiving the file, ${Math.round(sent * 100)}%` : state === "working" ? `${status.message}. This takes about 3 minutes. The app goes on meanwhile.` : status.message}
            </span>
          </div>
        )}
      {!leaving && kept.length > 0 && (
        <ul aria-label="Data from before" className="mt-3 max-w-[100ch] divide-y border-y">
          {kept.map((k) => (
            <li key={k.name} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-1.5">
              <span className="min-w-0 flex-1 basis-64">Your data from before, put aside on {timeOf(k.until, timezone)}</span>
              <span className="w-20 text-right">{size(k.bytes)}</span>
              {asked === k.name ? (
                <>
                  <span>Delete it for ever?</span>
                  <Button variant="destructive" onClick={() => { setAsked(null); act(() => api.deleteKept(k.name)); }}>Yes, delete</Button>
                  <Button variant="outline" onClick={() => setAsked(null)}>No</Button>
                </>
              ) : (
                <>
                  <Button variant="outline" disabled={working} onClick={() => void change(() => api.goBackTo(k.name))}>Go back to it</Button>
                  <Button variant="destructive" onClick={() => setAsked(k.name)}>Delete</Button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
