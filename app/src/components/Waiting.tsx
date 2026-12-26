import { Button } from "@/components/ui/button";
import { formatShort, systemTimezone } from "@/lib/time";

type Props = {
  /** When the models are asked again. */
  againAt: string | null;
  /** What a model writes at the moment. */
  doing?: string;
  onSmall: () => void;
  onStop: () => void;
};

/** A report that waits until one of its models is free. */
export function Waiting({ againAt, doing, onSmall, onStop }: Props) {
  return (
    <div role="status" className="max-w-[80ch] rounded-lg border border-primary/60 bg-selected p-4">
      <p className="font-semibold text-primary">{doing ? "It is being written now" : "Waiting for a strong model"}</p>
      <p className="mt-1 text-muted-foreground">
        {doing
          ? `${doing}. An alert tells you when it is ready.`
          : `The strong models are busy or have done their work for today. ${againAt ? `The app asks again at ${formatShort(againAt, systemTimezone)}. ` : ""}The report is then written by itself, and an alert tells you. It also goes on after a restart. The small model can write now, but it is simpler and more often wrong.`}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="outline" onClick={onSmall}>Small model, now</Button>
        <Button variant="outline" onClick={onStop}>Stop waiting</Button>
      </div>
    </div>
  );
}
