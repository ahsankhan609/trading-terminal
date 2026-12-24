import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { SymbolList, useSymbolSearch } from "@/components/SymbolSearch";
import type { Offered } from "@/lib/api";

/** The last line of the watchlist: click it, type a name, and choose what to add. */
export function AddInstrument({ onAdd }: { onAdd: (found: Offered) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const { found, active, setActive, message, setMessage, onArrowKey } = useSymbolSearch(text);
  const box = useRef<HTMLDivElement>(null);
  const listId = useId();

  // The line is at the bottom of the list, so the results would open below the visible part.
  useEffect(() => {
    if (open) box.current?.scrollIntoView({ block: "nearest" });
  }, [open, found, message]);

  function close() {
    setOpen(false);
    setText("");
  }

  async function choose(choice: Offered | undefined) {
    if (!choice || busy) return;
    setBusy(true);
    try {
      await onAdd(choice);
      close();
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    if (onArrowKey(event)) return;
    if (event.key === "Escape") close();
    else if (event.key === "Enter") void choose(found[active]);
    else return;
    event.preventDefault();
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex w-full gap-2 px-3 py-1 text-left text-muted-foreground hover:bg-muted hover:text-foreground"
      >
        <span aria-hidden className="text-positive">+</span> Click to add…
      </button>
    );
  }
  return (
    <div
      ref={box}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) close();
      }}
    >
      <div className="flex items-center gap-2 border-b px-3">
        <span aria-hidden className="text-positive">+</span>
        <input
          autoFocus
          role="combobox"
          aria-label="Add an instrument"
          aria-expanded={found.length > 0}
          aria-controls={listId}
          aria-activedescendant={found.length ? `${listId}-${active}` : undefined}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Symbol or name, such as AUDUSD"
          autoComplete="off"
          spellCheck={false}
          className="h-8 min-w-0 flex-1 bg-transparent text-primary outline-none [caret-shape:block] placeholder:text-muted-foreground"
        />
      </div>
      {message && <p role="status" className="px-3 py-2 text-muted-foreground">{message}</p>}
      <SymbolList
        id={listId}
        found={found}
        active={active}
        onActive={setActive}
        onChoose={(f) => void choose(f)}
        className="max-h-72"
      />
    </div>
  );
}
