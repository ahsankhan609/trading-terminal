import { invoke, isTauri } from "@tauri-apps/api/core";
import { openUrl } from "@tauri-apps/plugin-opener";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { api, type Cloud, type Health, type ProgramUpdate, type Settings, type Update } from "@/lib/api";

const GET_GOOGLE_DRIVE = "https://www.google.com/drive/download/";

export function StartWithWindows({ onError }: { onError: (message: string) => void }) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (isTauri()) void invoke<boolean>("starts_with_windows").then(setOn);
  }, []);
  async function change(next: boolean) {
    try {
      await invoke("set_starts_with_windows", { on: next });
      setOn(next);
    } catch (e) {
      onError(`Windows did not accept it. ${String(e)}`);
    }
  }
  return (
    <label className="flex items-center gap-3">
      <input type="checkbox" checked={on} disabled={!isTauri()} onChange={(e) => void change(e.target.checked)} className="size-4 accent-primary" />
      Start with Windows, hidden beside the clock
    </label>
  );
}

/** Where the backups go. The user signs in to the cloud in its own program, never here. */
export function BackupPlace({ chosen, onChoose, onError }: {
  chosen: Settings["backup_cloud"];
  onChoose: (cloud: Settings["backup_cloud"]) => void;
  onError: (message: string) => void;
}) {
  const [clouds, setClouds] = useState<Cloud[]>([]);
  const look = useCallback(() => void api.clouds().then(setClouds, () => undefined), []);
  useEffect(() => {
    look();
    const timer = window.setInterval(look, 4000); // it changes when the user signs in there
    return () => clearInterval(timer);
  }, [look]);

  const now = clouds.find((c) => c.id === chosen);
  const google = chosen === "google" && now && !now.folder;
  return (
    <>
      <div role="radiogroup" aria-label="Where the backups go" className="space-y-1">
        <label className="flex items-center gap-3">
          <input type="radio" name="cloud" checked={chosen === null} onChange={() => onChoose(null)} className="size-4 accent-primary" />
          Only on this laptop
        </label>
        {clouds.map((c) => (
          <label key={c.id} className="flex items-center gap-3">
            <input
              type="radio"
              name="cloud"
              checked={chosen === c.id}
              disabled={!c.installed && c.id !== "google"}
              onChange={() => onChoose(c.id)}
              className="size-4 accent-primary"
            />
            On this laptop and in {c.name}
            <span className={c.folder ? "text-positive" : "text-muted-foreground"}>
              {c.folder ? "Ready" : c.installed ? "Not signed in" : "Not installed"}
            </span>
          </label>
        ))}
      </div>
      {google && (
        <div className="mt-3 border border-primary p-3">
          <p className="mb-2">
            {now.installed
              ? "One step is left: sign in to Google Drive in Google's own program. This app never sees your password. It continues here by itself afterwards."
              : "Install Google Drive for desktop from Google first, then sign in there. This app never sees your password."}
          </p>
          <Button
            onClick={() =>
              now.installed
                ? void api.openGoogleDrive().catch((e: Error) => onError(e.message))
                : void openUrl(GET_GOOGLE_DRIVE)
            }
          >
            {now.installed ? "Open Google Drive to sign in" : "Get Google Drive"}
          </Button>
        </div>
      )}
      <p className="mt-3 max-w-[70ch] text-muted-foreground">
        Everything in the database is saved every Sunday at noon, or at the next start: prices, news, ratings, comments,
        drawings, settings and the log (about 400 MB). The last 2 copies are kept. The program itself is on GitHub, so it is
        not in them. A text file beside them says how to bring everything back. The files have no password. API keys and
        logins are never in them.
      </p>
    </>
  );
}

/** Takes the newest release from GitHub. The app goes on while it is built. */
function UpdateProgram({ update }: { update: Update }) {
  const [status, setStatus] = useState<ProgramUpdate>({ state: "none", message: "" });
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    let timer: number;
    let stopped = false;
    async function look() {
      const next = await api.programUpdate().catch(() => null);
      if (stopped) return;
      if (next) setStatus(next);
      if (!next || next.state === "working") timer = window.setTimeout(look, 2000);
    }
    void look();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [asked]);
  async function start() {
    setStatus({ state: "working", message: "Starting" });
    try {
      await api.updateProgram();
      setAsked((n) => n + 1);
    } catch (e) {
      setStatus({ state: "failed", message: (e as Error).message });
    }
  }
  return (
    <div className="mt-4 border border-primary p-3">
      <p className="mb-2">Macro Terminal {update.newest} is on GitHub. This is {update.installed}.</p>
      <Button disabled={status.state === "working" || status.state === "done"} onClick={() => void start()}>
        {status.state === "working" ? "Updating…" : "Update now"}
      </Button>
      <p role="status" className={cn("mt-2", status.state === "failed" ? "text-destructive" : "text-muted-foreground")}>
        {status.message || "It takes a few minutes, and the app goes on meanwhile. If it fails, everything stays as it is."}
      </p>
    </div>
  );
}

export function Versions({ health }: { health: Health }) {
  const [updates, setUpdates] = useState<Update[]>([]);
  useEffect(() => void api.updates().then(setUpdates, () => undefined), []);
  const program = updates.find((u) => u.name === "Macro Terminal");
  const others = updates.filter((u) => u !== program);
  return (
    <>
      <dl className="grid max-w-sm grid-cols-2 gap-y-1">
        <dt className="text-muted-foreground">PostgreSQL</dt><dd>{health.postgres ?? "–"}</dd>
        <dt className="text-muted-foreground">TimescaleDB</dt><dd>{health.timescaledb ?? "–"}</dd>
        <dt className="text-muted-foreground">pgvector</dt><dd>{health.pgvector ?? "–"}</dd>
      </dl>
      {program && <UpdateProgram update={program} />}
      {others.length > 0 && (
        <>
          <h3 className="mt-4 mb-1 font-semibold">Newer versions exist</h3>
          <ul>
            {others.map((u) => (
              <li key={u.name}>{u.name}: <span className="text-muted-foreground">{u.installed} →</span> {u.newest}</li>
            ))}
          </ul>
          <p className="mt-2 max-w-[70ch] text-muted-foreground">Nothing is wrong. They are not installed by themselves, because a new version can also break something. They are tested first.</p>
        </>
      )}
    </>
  );
}
