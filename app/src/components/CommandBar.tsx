import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { SymbolList, useSymbolSearch } from "@/components/SymbolSearch";
import { api, type Instrument, type Offered } from "@/lib/api";
import { SCREENS, type ScreenId } from "@/lib/screens";

type Props = {
  instruments: Instrument[];
  onScreen: (id: ScreenId) => void;
  onInstrument: (symbol: string) => void;
  onAdd: (found: Offered) => Promise<void>;
};

const same = (a: string, b: string) => a.toUpperCase() === b.toUpperCase();

/** Opens a screen or an instrument. An instrument that is not in the watchlist yet is added to it. */
export function CommandBar({ instruments, onScreen, onInstrument, onAdd }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const typed = text.trim();
  const screen = SCREENS.find((s) => same(s.code, typed) || same(s.name, typed));
  // A screen's name, such as NEWS, is a command and not a search.
  const { found, active, setActive, message, onArrowKey } = useSymbolSearch(screen ? "" : text);
  const listId = useId();
  const showList = open && !!typed && !screen;

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.ctrlKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        input.current?.focus();
        input.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function finish() {
    setText("");
    setError("");
    setOpen(false);
  }

  async function choose(choice: Offered) {
    if (busy) return;
    setBusy(true);
    try {
      if (choice.added_as) onInstrument(choice.added_as);
      else await onAdd(choice);
      finish();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function run(event: FormEvent) {
    event.preventDefault();
    if (!typed) return;
    if (screen) {
      onScreen(screen.id);
      return finish();
    }
    // With the arrow keys something else than the first result was chosen.
    if (active > 0 && found[active]) return choose(found[active]);
    const known = instruments.find((i) => same(i.symbol, typed) || i.aliases.some((a) => same(a, typed)));
    if (known) {
      onInstrument(known.symbol);
      return finish();
    }
    try {
      // Enter can come before the results do, so ask for what is typed now.
      const [first] = await api.searchSymbols(typed);
      if (first) await choose(first);
      else setError(`Nothing found for “${typed}”.`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape") finish();
    else if (showList) onArrowKey(event);
  }

  return (
    <form
      onSubmit={run}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      className="relative flex h-9 shrink-0 items-center gap-2 border-b bg-card px-3"
    >
      <span aria-hidden className="font-semibold text-primary">&gt;</span>
      <input
        ref={input}
        role="combobox"
        aria-label="Command"
        aria-expanded={showList && found.length > 0}
        aria-controls={listId}
        aria-activedescendant={showList && found.length ? `${listId}-${active}` : undefined}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setError("");
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        placeholder="Type GOLD, NVIDIA, NEWS or SET, then Enter"
        autoComplete="off"
        spellCheck={false}
        className="h-full min-w-0 flex-1 bg-transparent uppercase text-primary outline-none [caret-shape:block] placeholder:normal-case placeholder:text-muted-foreground"
      />
      <span role="status" className="truncate text-destructive">{error}</span>
      <kbd className="shrink-0 text-muted-foreground">Ctrl+K</kbd>
      {showList && (found.length > 0 || message) && (
        <div className="absolute top-full left-0 z-10 w-[28rem] max-w-full border bg-card">
          {message && <p className="px-3 py-2 text-muted-foreground">{message}</p>}
          <SymbolList
            id={listId}
            found={found}
            active={active}
            onActive={setActive}
            onChoose={(f) => void choose(f)}
            className="max-h-96"
          />
        </div>
      )}
    </form>
  );
}
