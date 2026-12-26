export function Planned({ name, phase, summary }: { name: string; phase: number; summary: string }) {
  return (
    <section className="surface mx-2 p-4">
      <h1 className="text-xl font-semibold text-primary">{name}</h1>
      <p className="mt-2 max-w-[60ch]">{summary}</p>
      <p className="mt-2 text-muted-foreground">Arrives in Phase {phase}.</p>
    </section>
  );
}
