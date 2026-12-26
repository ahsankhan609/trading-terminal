import { type KeyboardEvent, useId, useState } from "react";
import { SymbolList, useSymbolSearch } from "@/components/SymbolSearch";
import type { Offered } from "@/lib/api";

type Props = {
  label: string;
  /** Shown before anything is typed. */
  first?: Offered[];
  onChoose: (choice: Offered) => Promise<void> | void;
  /** After a choice, or Escape. */
  onClose: () => void;
};

/** A text field that finds instruments, with the results below it. */
export function SymbolField({ label, first, onChoose, onClose }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const { found, active, setActive, message, setMessage, onArrowKey } = useSymbolSearch(text, first);
  const listId = useId();

  async function choose(choice: Offered | undefined) {
    if (!choice || busy) return;
    setBusy(true);
    try {
      await onChoose(choice);
      onClose();
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    if (onArrowKey(event)) return;
    if (event.key === "Escape") onClose();
    else if (event.key === "Enter") void choose(found[active]);
    else return;
    event.preventDefault();
  }

  return (
    <>
      <div className="flex items-center gap-2 rounded-md border border-input bg-background px-2.5 focus-within:border-primary">
        <span aria-hidden className="text-positive">+</span>
        <input
          autoFocus
          role="combobox"
          aria-label={label}
          aria-expanded={found.length > 0}
          aria-controls={listId}
          aria-activedescendant={found.length ? `${listId}-${active}` : undefined}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Symbol or name, such as AUDUSD"
          autoComplete="off"
          spellCheck={false}
          className="h-8 min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted-foreground"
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
    </>
  );
}
