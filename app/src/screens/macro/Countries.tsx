import { dayText, type Country, type Fact, valueText, type Words } from "@/lib/macro";
import { useNow } from "@/lib/news";
import { cn } from "@/lib/utils";
import { CELL, HEAD, Say } from "./parts";

const ABOUT: Words = {
  english:
    "Money likes to go where it earns more after inflation. When one central bank raises its rate while another cuts, the currency of the first often gets " +
    "stronger. “Real” is the rate less inflation. For a pair such as EURUSD, compare the two rows, and look at which way each rate is going.",
  urdu:
    "پیسہ وہاں جاتا ہے جہاں مہنگائی نکال کر زیادہ کمائی ہو۔ جب ایک central bank شرح سود بڑھائے اور دوسرا کم کرے تو اکثر پہلے کی کرنسی مضبوط ہوتی ہے۔ " +
    "“Real” کا مطلب ہے شرح سود میں سے مہنگائی نکال کر۔ EURUSD جیسے pair کے لیے دونوں قطاریں ملا کر دیکھیں، اور یہ بھی کہ ہر شرح کس طرف جا رہی ہے۔",
};
const OLD = 135 * 86400_000; // a figure for each quarter comes a few weeks after it

const COLUMNS = [
  { id: "rate", name: "Interest rate" },
  { id: "inflation", name: "Inflation" },
  { id: "core", name: "Core inflation" },
  { id: "unemployment", name: "Unemployment" },
  { id: "growth", name: "Growth in a year" },
] as const;

function Value({ fact, now, rate }: { fact: Fact | null; now: number; rate?: boolean }) {
  if (!fact) return <span className="text-muted-foreground">–</span>;
  const rose = fact.before === null ? 0 : fact.value - fact.before;
  const old = !rate && now - Date.parse(fact.day) > OLD;
  return (
    <span className={cn(old && "text-muted-foreground opacity-70")}>
      <span aria-label={rose > 0 ? "higher than before" : rose < 0 ? "lower than before" : undefined} className="mr-1.5 text-muted-foreground">{rose > 0 ? "▲" : rose < 0 ? "▼" : ""}</span>
      <span className="font-semibold">{valueText(fact.value, "%", rate ? 2 : 1)}</span>
      <span className="block text-muted-foreground">
        {fact.before !== null && `${valueText(fact.before, "%", rate ? 2 : 1)} before, `}{dayText(rate ? fact.since : fact.day, Boolean(rate))}
      </span>
    </span>
  );
}

/** The same figures of nine currencies side by side. */
export function Countries({ countries }: { countries: Country[] }) {
  const now = useNow(60_000);
  return (
    <div className="surface space-y-4 p-4">
      <div className="overflow-x-auto">
        <table className="text-right">
          <thead>
            <tr>
              <th className={cn(HEAD, "pl-0 text-left")}>Currency</th>
              {COLUMNS.slice(0, 2).map((c) => <th key={c.id} className={HEAD}>{c.name}</th>)}
              <th className={HEAD}>Real</th>
              {COLUMNS.slice(2).map((c) => <th key={c.id} className={HEAD}>{c.name}</th>)}
              <th className={HEAD}>Next decision</th>
            </tr>
          </thead>
          <tbody>
            {countries.map((c) => (
              <tr key={c.currency} className="border-t align-top">
                <th scope="row" className="py-1.5 pr-3 text-left">{c.currency}</th>
                <td className={CELL}><Value fact={c.rate} now={now} rate /></td>
                <td className={CELL}><Value fact={c.inflation} now={now} /></td>
                <td className={cn(CELL, "font-semibold", c.real !== null && (c.real < 0 ? "text-destructive" : "text-positive"))}>{valueText(c.real, "%", 2)}</td>
                {COLUMNS.slice(2).map(({ id }) => <td key={id} className={CELL}><Value fact={c[id]} now={now} /></td>)}
                <td className={CELL}>{c.next_decision ? dayText(c.next_decision.slice(0, 10)) : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-muted-foreground">
        Under each number stands the one before it, with the date. Pale numbers are old: the calendar of MetaTrader leaves some results empty.
      </p>
      <Say words={ABOUT} />
    </div>
  );
}
