import { FocusIcon, FOCUS_KEYS } from "@/components/Focus";
import { type FormEvent, type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { panel } from "@/components/panel";
import { SymbolList, useSymbolSearch } from "@/components/SymbolSearch";
import { api, type Instrument, type Offered } from "@/lib/api";
import { SCREENS, type ScreenId } from "@/lib/screens";
import { cn } from "@/lib/utils";

type Props = {
  instruments: Instrument[];
  onScreen: (id: ScreenId) => void;
  onInstrument: (symbol: string) => void;
  onAdd: (found: Offered) => Promise<void>;
  onFocusMode: () => void;
  /** In focus mode it lies over the screen, and only while it is typed into. */
  over: boolean;
  bell: ReactNode;
};

const same = (a: string, b: string) => a.toUpperCase() === b.toUpperCase();

/** Opens a screen or an instrument. An instrument that is not in the watchlist yet is added to it. */
export function CommandBar({ instruments, onScreen, onInstrument, onAdd, onFocusMode, over, bell }: Props) {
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
    if (over) input.current?.blur(); // it goes away again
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
      className="flex shrink-0 items-center gap-3 px-2 pt-2 pb-2"
    >
      <div className="relative flex h-10 w-full max-w-2xl items-center gap-2.5 rounded-lg border border-transparent bg-card px-3 focus-within:border-primary">
        <svg viewBox="0 0 20 20" aria-hidden className="size-4.5 shrink-0 fill-none stroke-muted-foreground" strokeWidth={1.6} strokeLinecap="round">
          <path d="M9 3.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11zM13.2 13.2 17 17" />
        </svg>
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
          className="h-full min-w-0 flex-1 bg-transparent uppercase outline-none placeholder:normal-case placeholder:text-muted-foreground"
        />
        <kbd className="shrink-0 rounded-sm border border-input px-1.5 font-sans text-xs text-muted-foreground">Ctrl+K</kbd>
        {showList && (found.length > 0 || message) && (
          <div className={cn(panel, "left-0 w-[28rem] max-w-full overflow-hidden p-1")}>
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
      </div>
      <span role="status" className="truncate text-destructive">{error}</span>
      {!over && (
        <div className="ml-auto flex items-center gap-1">
          {bell}
          <button type="button" title={`Focus mode (${FOCUS_KEYS})`} onClick={onFocusMode} className="bar-button text-muted-foreground hover:text-foreground">
            <FocusIcon />
            Focus
          </button>
        </div>
      )}
    </form>
  );
}
