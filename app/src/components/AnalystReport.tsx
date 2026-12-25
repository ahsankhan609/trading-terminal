import { type FormEvent, useCallback, useContext, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Waiting } from "@/components/Waiting";
import { api } from "@/lib/api";
import type { Analysis, AnalystQuestion, AnalystReport as Written, How } from "@/lib/macro";
import { modelName } from "@/lib/models";
import { ago, useNow } from "@/lib/news";
import { cn } from "@/lib/utils";
import { DIRECTIONS, LanguageContext, Say, Segments, SIDE_BY_SIDE } from "@/screens/macro/parts";

type Props = {
  /** What it is about: "positions", "position/088691", "fed", "figure/DGS10" or "event/v123". */
  topic: string;
  title: string;
  /** What the button says. */
  children: string;
  className?: string;
};

/** Opens a report that explains what is on the screen. It is written at the first click. */
export function Explain({ topic, title, children, className }: Props) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => {
    setOpen(false);
    button.current?.focus();
  }, []);
  return (
    <>
      <Button ref={button} aria-expanded={open} onClick={() => (open ? close() : setOpen(true))} className={className}>{children}</Button>
      {open && createPortal(<Window topic={topic} title={title} onClose={close} />, document.body)}
    </>
  );
}

/** Beside what it explains, so that both can be read together. */
function Window({ topic, title, onClose }: { topic: string; title: string; onClose: () => void }) {
  const [language, setLanguage] = useState(useContext(LanguageContext));
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState("");
  const box = useRef<HTMLElement>(null);
  const unfinished = analysis?.status === "writing" || analysis?.status === "waiting";
  const waiting = unfinished || analysis?.questions.some((q) => !q.answer && !q.error);

  const write = useCallback((how: How = "strong") => {
    setError("");
    api.writeAnalysis(topic, title, how).then(setAnalysis, (e: Error) => setError(e.message));
  }, [topic, title]);
  const stop = () => void api.stopAnalysis(topic).then(onClose, (e: Error) => setError(e.message));

  useEffect(() => box.current?.focus(), []);
  useEffect(() => {
    let stale = false;
    api.analysis(topic).then(
      (found) => {
        if (stale) return;
        setAnalysis(found);
        if (found.status === "none" && !found.error) write();
      },
      (e: Error) => !stale && setError(e.message),
    );
    return () => void (stale = true);
  }, [topic, write]);
  useEffect(() => {
    if (!waiting) return;
    let stale = false;
    const timer = window.setInterval(() => api.analysis(topic).then((found) => !stale && setAnalysis(found), () => undefined), 1000);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [topic, waiting]);

  const report = analysis?.report;
  const problem = error || (analysis?.status === "none" ? analysis.error : "");
  return (
    <LanguageContext value={language}>
      <aside
        ref={box}
        tabIndex={-1}
        aria-label={`Report: ${title}`}
        onKeyDown={(e) => e.key === "Escape" && onClose()}
        className="fixed inset-y-0 right-0 z-40 flex w-full flex-col border-l border-primary bg-background shadow-lg shadow-black outline-none lg:w-1/2"
      >
        <header className="flex shrink-0 items-center gap-3 border-b py-2 pr-2 pl-5">
          <h1 className="min-w-0 flex-1 truncate font-semibold" title={title}>{title}</h1>
          <Segments label="Language of the report" value={language} onChange={setLanguage} choices={[{ id: "urdu", name: "Urdu" }, { id: "english", name: "English" }]} />
          <button type="button" aria-label="Close" title="Close" onClick={onClose} className="h-8 px-3 text-xl hover:text-primary">×</button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          <div role="status">
            {analysis?.status === "writing" && (
              <p className="text-primary">The numbers are collected and the report is written. This takes one to three minutes. You can close this window and go on: it stays here.</p>
            )}
          </div>
          {analysis?.status === "waiting" && <Waiting againAt={analysis.again_at} onSmall={() => write("small")} onStop={stop} />}
          {problem && (
            <p role="alert" className="text-destructive">
              {problem} <button type="button" onClick={() => write()} className="underline underline-offset-4 hover:text-primary">Try again</button>
            </p>
          )}
          {report && <Body analysis={analysis} report={report} onAgain={() => write()} />}
        </div>
        {report && <Asking topic={topic} busy={!!waiting} onAsked={setAnalysis} />}
      </aside>
    </LanguageContext>
  );
}

function Body({ analysis, report, onAgain }: { analysis: Analysis; report: Written; onAgain: () => void }) {
  const now = useNow(30_000);
  const newest = useRef<HTMLDivElement>(null);
  const count = analysis.questions.length;
  const first = useRef(count);
  useEffect(() => {
    if (count > first.current) newest.current?.scrollIntoView({ block: "start" });
  }, [count]);
  const again = <button type="button" onClick={onAgain} className="underline underline-offset-4 hover:text-primary">Write it again</button>;
  return (
    <article className="space-y-9">
      {analysis.outdated && <p className="border-l-2 border-l-primary pl-3 text-primary">There are newer numbers since this was written. {again}</p>}
      <header>
        <Say words={report.headline} className="max-w-none text-xl leading-loose font-semibold" />
        <ul className="mt-4 space-y-3 border bg-card p-4">
          {report.summary.map((point) => <li key={point.english} className="border-l-2 border-l-primary pl-3"><Say words={point} className="max-w-none" /></li>)}
        </ul>
        <p className="mt-3 text-muted-foreground">
          Written {ago(analysis.written_at!, now)} by {modelName(analysis.model)} from the numbers of this app. A model can be wrong, and nobody knows the future.
          {report.unknown.length > 0 && ` These numbers in the text are not in our data, so do not trust them: ${report.unknown.join(", ")}.`}
          {analysis.small && " This is a small model: it is simpler and more often wrong."}
          {" "}It is not saved and is gone when the app closes. {!analysis.outdated && again}
        </p>
      </header>
      <div className={SIDE_BY_SIDE}>
        {report.sections.map((s) => (
          <section key={s.id}>
            <h2 className="mb-3 border-b pb-2 font-semibold text-primary">{s.name}</h2>
            <Say words={s.text} className="max-w-none" />
          </section>
        ))}
      </div>
      {report.views.length > 0 && (
        <section>
          <h2 className="font-semibold text-primary">What it may mean for each market</h2>
          <p className="text-muted-foreground">Where these numbers alone push the price. News and the trend can be stronger.</p>
          <ul>
            {report.views.map((view) => (
              <li key={view.market} className="border-b py-4 last:border-b-0">
                <h3 className="mb-1 font-semibold">{view.market} <span className={cn("ml-2", DIRECTIONS[view.leaning].colour)}>{DIRECTIONS[view.leaning].text}</span></h3>
                <Say words={view.text} className="max-w-none" />
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2 className="mb-2 font-semibold text-primary">Words in this report</h2>
        <dl className="space-y-3">
          {report.terms.map(({ term, meaning }) => (
            <div key={term} className="border-l-2 pl-3">
              <dt className="font-semibold">{term}</dt>
              <dd><Say words={meaning} className="max-w-none" /></dd>
            </div>
          ))}
        </dl>
      </section>
      {count > 0 && (
        <section aria-label="Your questions">
          <h2 className="mb-2 font-semibold text-primary">Your questions</h2>
          <div className="space-y-5">
            {analysis.questions.map((q, n) => <div key={n} ref={n === count - 1 ? newest : undefined}><Answered question={q} /></div>)}
          </div>
        </section>
      )}
    </article>
  );
}

function Answered({ question }: { question: AnalystQuestion }) {
  return (
    <>
      <p dir="auto" className="font-semibold">{question.question}</p>
      <div role="status">
        {question.answer ? <Say words={question.answer} className="mt-1 max-w-none" /> : !question.error && <p className="text-primary">The answer is being written.</p>}
      </div>
      {question.answer && <p className="mt-1 text-sm text-muted-foreground">Written by {modelName(question.model)}. It can be wrong.</p>}
      {question.error && <p role="alert" className="text-destructive">{question.error}</p>}
      {question.unknown.length > 0 && <p className="text-muted-foreground">Not in our data, so do not trust: {question.unknown.join(", ")}.</p>}
    </>
  );
}

function Asking({ topic, busy, onAsked }: { topic: string; busy: boolean; onAsked: (analysis: Analysis) => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  async function ask(event: FormEvent) {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    try {
      onAsked(await api.askAnalyst(topic, question));
      setText("");
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <form onSubmit={ask} className="shrink-0 border-t px-5 py-3">
      {error && <p role="alert" className="mb-2 text-destructive">{error}</p>}
      <div className="flex gap-2">
        <Input aria-label="Your question about this report" dir="auto" maxLength={500} value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about this report, in Urdu or English" className="min-w-0 flex-1" />
        <Button type="submit" disabled={busy || !text.trim()}>Ask</Button>
      </div>
    </form>
  );
}
