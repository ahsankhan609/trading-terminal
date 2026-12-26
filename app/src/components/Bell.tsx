import { isTauri } from "@tauri-apps/api/core";
import { useEffect, useState } from "react";
import { panel, useClosing } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { api, type Notification as Note } from "@/lib/api";
import { permission } from "@/lib/alerts";
import { formatShort } from "@/lib/time";
import { cn } from "@/lib/utils";

const MOST = 99;
const TOAST_MS = 20_000;

function BellIcon() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden className="size-4.5 fill-none stroke-current" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
      <path d="M5 13.5V9a5 5 0 0 1 10 0v4.5l1.5 1.5h-13zM8.3 17.5h3.4" />
    </svg>
  );
}

const Text = ({ note }: { note: Note }) => (
  <>
    <span className="block font-semibold break-words">{note.title}</span>
    {note.lines.map((line, n) => (
      <span key={n} className="block break-words whitespace-pre-wrap text-muted-foreground">{line}</span>
    ))}
  </>
);

/** Asks the browser, which allows this only after a click. */
function Allow({ onChange }: { onChange: () => void }) {
  const state = permission();
  if (isTauri() || state === "granted") return null;
  return (
    <div className="border-b border-border px-3 py-2.5">
      {state === "default" ? (
        <>
          <p className="text-muted-foreground">Alerts can also appear over your other programs.</p>
          <Button className="mt-2" onClick={() => void Notification.requestPermission().then(onChange)}>Allow alerts</Button>
        </>
      ) : (
        <p className="text-muted-foreground">
          {state === "denied"
            ? "This browser blocks alerts from the app. To allow them, click the icon to the left of the address, then Notifications."
            : "This browser cannot show alerts over other programs. They appear in this page."}
        </p>
      )}
    </div>
  );
}

type Props = { newest: number; unseen: number; timezone: string; onOpen: (about: string) => void };

/** All alerts, also those that came while no page was open. */
export function Bell({ newest, unseen, timezone, onOpen }: Props) {
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [error, setError] = useState("");
  const [, look] = useState(0);
  const box = useClosing(open, () => setOpen(false));

  useEffect(() => {
    if (!open) return;
    let stale = false;
    api.notifications().then((all) => {
      if (stale) return;
      // Those that were new when the list opened keep their mark until it is closed.
      setNotes((before) => all.map((n) => ({ ...n, seen: n.seen && before?.find((b) => b.id === n.id)?.seen !== false })));
      setError("");
      if (all.some((n) => !n.seen)) void api.markNotificationsSeen(all[0]!.id).catch(() => undefined);
    }, (e: Error) => !stale && setError(e.message));
    return () => void (stale = true);
  }, [open, newest]);

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-label={unseen ? `Alerts, ${unseen} new` : "Alerts"}
        aria-expanded={open}
        title="Alerts"
        onClick={() => {
          if (!open) setNotes(null);
          setOpen(!open);
        }}
        className={cn("bar-button relative text-muted-foreground hover:text-foreground", open && "bg-muted text-foreground")}
      >
        <BellIcon />
        {unseen > 0 && (
          <span aria-hidden className="rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground tabular-nums">{unseen > MOST ? `${MOST}+` : unseen}</span>
        )}
      </button>
      {open && (
        <section aria-label="Alerts" className={cn(panel, "right-0 flex max-h-[70vh] w-[26rem] max-w-[calc(100vw-1rem)] flex-col overflow-hidden")}>
          <h2 className="px-3 pt-3 pb-2 font-semibold">Alerts</h2>
          <Allow onChange={() => look((n) => n + 1)} />
          <div className="min-h-0 overflow-y-auto p-1">
            {error ? <p role="alert" className="px-2 py-3 text-destructive">{error}</p>
              : !notes ? <p className="px-2 py-3 text-muted-foreground">Loading…</p>
              : !notes.length ? <p className="px-2 py-3 text-muted-foreground">No alerts yet. Urgent news, important events and problems will be listed here for 90 days.</p>
              : notes.map((note) => (
                <button
                  key={note.id}
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    onOpen(note.about);
                  }}
                  className="grid w-full grid-cols-[0.5rem_1fr_auto] gap-x-2 rounded-md px-2 py-2 text-left hover:bg-muted"
                >
                  <span className={cn("mt-[0.45em] size-2 rounded-full", !note.seen && "bg-primary")}>{!note.seen && <span className="sr-only">New</span>}</span>
                  <span className="min-w-0"><Text note={note} /></span>
                  <time dateTime={note.at} className="text-[0.85rem] whitespace-nowrap text-muted-foreground">{formatShort(note.at, timezone)}</time>
                </button>
              ))}
          </div>
        </section>
      )}
    </div>
  );
}

function Toast({ note, onOpen, onClose }: { note: Note; onOpen: (about: string) => void; onClose: (id: number) => void }) {
  useEffect(() => {
    const timer = window.setTimeout(() => onClose(note.id), TOAST_MS);
    return () => clearTimeout(timer);
  }, [note.id, onClose]);
  return (
    <div className="pop flex items-start gap-1 rounded-lg border border-input bg-popover p-1 shadow-float">
      <button
        type="button"
        onClick={() => {
          onClose(note.id);
          onOpen(note.about);
        }}
        className="min-w-0 flex-1 rounded-md px-2 py-1.5 text-left hover:bg-muted"
      >
        <Text note={note} />
      </button>
      <button type="button" aria-label="Close" onClick={() => onClose(note.id)} className="grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground">✕</button>
    </div>
  );
}

/** New alerts at the corner of the page, when the browser may not show them itself. */
export function Toasts({ notes, onOpen, onClose }: { notes: Note[]; onOpen: (about: string) => void; onClose: (id: number) => void }) {
  return (
    <div role="status" className="pointer-events-none fixed right-4 bottom-10 z-40 flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-2 *:pointer-events-auto">
      {notes.map((note) => <Toast key={note.id} note={note} onOpen={onOpen} onClose={onClose} />)}
    </div>
  );
}
