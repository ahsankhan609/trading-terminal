import { type FormEvent, useEffect, useId, useState } from "react";
import type { Sync } from "@/chart/link";
import { contentOf, type Content, type Grid, GRIDS, gridOf, type Tab } from "@/chart/tabs";
import { panel, useClosing } from "@/components/panel";
import { Input } from "@/components/ui/input";
import { api, type SavedLayout } from "@/lib/api";
import { cn } from "@/lib/utils";

const SYNC: { id: keyof Sync; label: string }[] = [
  { id: "symbol", label: "Instrument" },
  { id: "timeframe", label: "Timeframe" },
  { id: "crosshair", label: "Crosshair" },
  { id: "range", label: "Time range" },
];

function GridIcon({ id }: { id: Grid }) {
  const { areas, columns, count } = gridOf(id);
  return (
    <span
      aria-hidden
      className="grid h-5 w-7 gap-px"
      style={{ gridTemplateAreas: areas.map((row) => `"${[...row].join(" ")}"`).join(" "), gridTemplateColumns: columns }}
    >
      {[..."abcd"].slice(0, count).map((area) => (
        <span key={area} className="border border-current" style={{ gridArea: area }} />
      ))}
    </span>
  );
}

type Props = {
  tab: Tab;
  onGrid: (grid: Grid) => void;
  onSync: (sync: Sync) => void;
  onOpen: (name: string, content: Content) => void;
  onSaved: (name: string) => void;
  onDeleted: (name: string) => void;
};

/** How many charts the tab has, what they share, and the layouts saved under a name. */
export function LayoutMenu(props: Props) {
  const [open, setOpen] = useState(false);
  const box = useClosing(open, () => setOpen(false));
  return (
    <div ref={box} className="relative shrink-0">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={cn("flex h-8 items-center gap-2 rounded-none border-r px-3 hover:bg-muted", open && "bg-muted")}
      >
        <GridIcon id={props.tab.grid} /> Layout
      </button>
      {open && (
        <div className={cn(panel, "right-0 max-h-[80vh] w-80 space-y-4 overflow-y-auto p-3")}>
          <section aria-label="Charts in this tab" className="flex justify-between">
            {GRIDS.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                aria-label={label}
                title={label}
                aria-pressed={id === props.tab.grid}
                onClick={() => props.onGrid(id)}
                className={cn("p-2 hover:bg-muted", id === props.tab.grid && "bg-primary text-primary-foreground hover:bg-primary")}
              >
                <GridIcon id={id} />
              </button>
            ))}
          </section>
          <fieldset>
            <legend className="mb-1 text-muted-foreground">Same in all charts of this tab</legend>
            <div className="grid grid-cols-2">
              {SYNC.map(({ id, label }) => (
                <label key={id} className="flex cursor-pointer items-center gap-2 py-1 hover:text-primary">
                  <input
                    type="checkbox"
                    checked={props.tab.sync[id]}
                    onChange={(e) => props.onSync({ ...props.tab.sync, [id]: e.target.checked })}
                    className="size-4 accent-primary"
                  />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <Saved {...props} onClose={() => setOpen(false)} />
        </div>
      )}
    </div>
  );
}

function Saved({ tab, onOpen, onSaved, onDeleted, onClose }: Props & { onClose: () => void }) {
  const [layouts, setLayouts] = useState<SavedLayout[] | null>(null);
  const [name, setName] = useState(tab.name ?? "");
  const [asked, setAsked] = useState<number | null>(null); // the one to delete, after one more click
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const field = useId();
  const known = layouts?.some((l) => l.name.toLowerCase() === name.trim().toLowerCase());

  async function run(action?: () => Promise<string>) {
    setError("");
    setMessage("");
    try {
      const done = action && (await action());
      setLayouts(await api.layouts());
      if (done) setMessage(done);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => void run(), []);

  function save(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const saved = await api.saveLayout({ name: name.trim(), ...contentOf(tab) });
      onSaved(saved.name);
      return `Saved as “${saved.name}”.`;
    });
  }

  return (
    <section aria-label="Saved layouts">
      <h2 className="mb-1 text-muted-foreground">Saved layouts</h2>
      {layouts?.length === 0 && <p>None yet. Give this tab a name to save it.</p>}
      <ul>
        {layouts?.map(({ id, name, ...content }) => (
          <li key={id} className="flex items-center hover:bg-muted">
            <button
              type="button"
              title={content.cells.map((c) => c.symbol).join(", ")}
              onClick={() => {
                onOpen(name, content);
                onClose();
              }}
              className="min-w-0 flex-1 truncate px-2 py-1 text-left hover:text-primary"
            >
              {name}
            </button>
            <button
              type="button"
              aria-label={asked === id ? `Delete ${name} now` : `Delete ${name}`}
              title="Delete"
              onBlur={() => setAsked(null)}
              onClick={() => {
                if (asked !== id) return setAsked(id);
                void run(async () => {
                  await api.deleteLayout(id);
                  onDeleted(name);
                  return `“${name}” is deleted.`;
                });
              }}
              className={cn("px-2 py-1 hover:text-destructive", asked === id ? "text-destructive" : "text-muted-foreground")}
            >
              {asked === id ? "Delete?" : "×"}
            </button>
          </li>
        ))}
      </ul>
      <form onSubmit={save} className="mt-2 flex gap-2">
        <label htmlFor={field} className="sr-only">Name of this layout</label>
        <Input
          id={field}
          value={name}
          maxLength={40}
          autoComplete="off"
          placeholder="Name, such as Gold macro"
          onChange={(e) => {
            setName(e.target.value);
            setMessage("");
          }}
        />
        <button type="submit" disabled={!name.trim()} className="h-8 shrink-0 border px-3 hover:bg-muted disabled:opacity-50">
          {known ? "Replace" : "Save"}
        </button>
      </form>
      {message && <p role="status" className="mt-1 text-positive">{message}</p>}
      {error && <p role="alert" className="mt-1 text-destructive">{error}</p>}
    </section>
  );
}
