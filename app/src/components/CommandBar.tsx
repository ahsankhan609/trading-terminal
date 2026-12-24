import { type FormEvent, useEffect, useRef, useState } from "react";
import type { Instrument } from "@/lib/api";
import { SCREENS, type ScreenId } from "@/lib/screens";

type Props = {
  instruments: Instrument[];
  onScreen: (id: ScreenId) => void;
  onInstrument: (symbol: string) => void;
};

export function CommandBar({ instruments, onScreen, onInstrument }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        input.current?.focus();
        input.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function run(event: FormEvent) {
    event.preventDefault();
    const command = text.trim().toUpperCase();
    if (!command) return;
    const instrument = instruments.find((i) => i.symbol === command || i.aliases.includes(command));
    const screen = SCREENS.find((s) => s.code === command || s.name.toUpperCase() === command);
    if (instrument) onInstrument(instrument.symbol);
    else if (screen) onScreen(screen.id);
    else {
      setError(`No instrument or screen called “${text.trim()}”. Try GOLD or SET.`);
      return;
    }
    setText("");
    setError("");
  }

  return (
    <form onSubmit={run} className="flex h-9 shrink-0 items-center gap-2 border-b bg-card px-3">
      <span aria-hidden className="font-semibold text-primary">&gt;</span>
      <input
        ref={input}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setError("");
        }}
        aria-label="Command"
        placeholder="Type GOLD, EURUSD, NEWS or SET, then Enter"
        autoComplete="off"
        spellCheck={false}
        className="h-full min-w-0 flex-1 bg-transparent uppercase text-primary outline-none placeholder:normal-case placeholder:text-muted-foreground"
      />
      <span role="status" className="truncate text-destructive">{error}</span>
      <kbd className="shrink-0 text-muted-foreground">Ctrl+K</kbd>
    </form>
  );
}
