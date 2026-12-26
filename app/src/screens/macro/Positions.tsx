import { useMemo, useState } from "react";
import { Explain } from "@/components/AnalystReport";
import type { Line } from "@/components/LineChart";
import { api, type Instrument } from "@/lib/api";
import { changeText, dayText, type Position, useLoaded, wholeText, type Words } from "@/lib/macro";
import { cn } from "@/lib/utils";
import { CELL, ChartWithPrice, HEAD, Rank, Say } from "./parts";
import { Column, ORDER, TraderName, WHO } from "./traders";

const ABOUT: Words = {
  english:
    "The CFTC in the US reports how many futures the big traders hold. “Net” is what they bought less what they sold: above zero they bet on rising prices. " +
    "“3 years” compares it with the reports of three years: 100 means that they were never so bullish, 0 never so bearish. At an extreme, few are left " +
    "to join, and the price can turn fast when they leave. But an extreme can last for months, so it is a warning and not a signal.",
  urdu:
    "امریکہ کا ادارہ CFTC بتاتا ہے کہ بڑے traders کے پاس کتنے futures ہیں۔ “Net” کا مطلب ہے خریدے ہوئے میں سے بیچے ہوئے نکال کر: صفر سے اوپر ہو تو وہ قیمت بڑھنے کی امید رکھتے ہیں۔ " +
    "“3 years” اسے پچھلے تین سال کی رپورٹوں سے ملاتا ہے: 100 کا مطلب ہے کہ وہ کبھی اتنے bullish نہیں تھے، اور 0 کا مطلب کہ کبھی اتنے bearish نہیں تھے۔ " +
    "جب سب ایک طرف ہو جائیں تو نئے لوگ کم رہ جاتے ہیں، اور ان کے نکلنے پر قیمت تیزی سے پلٹ سکتی ہے۔ مگر ایسی حالت مہینوں رہ سکتی ہے، اس لیے یہ خبردار کرتی ہے، signal نہیں ہے۔",
};

type Props = { positions: Position[]; version: number | undefined; instruments: Instrument[] };

export function Positions({ positions, version, instruments }: Props) {
  const [open, setOpen] = useState("");
  const shown = positions.find((p) => p.code === open) ?? positions[0];
  if (!shown) return <p className="surface p-4">The reports about big traders are being loaded.</p>;
  return (
    <div className="flex flex-col gap-2 lg:h-full lg:flex-row">
      <div className="surface overflow-x-auto lg:min-h-0 lg:overflow-y-auto lg:w-[38rem] lg:shrink-0">
        <div className="flex items-center justify-between gap-3 px-3 py-2">
          <p className="text-muted-foreground">COT report of {dayText(shown.day)}</p>
          <Explain topic="positions" title={`COT report of ${dayText(shown.day)}`}>Explain this report</Explain>
        </div>
        <table className="w-full text-right">
          <thead className="sticky top-0 z-10 bg-card">
            <tr>
              <th className={cn(HEAD, "text-left")}>Market</th>
              <th className={HEAD}><Column id="net" /></th>
              <th className={HEAD}><Column id="share" /></th>
              <th className={HEAD}><Column id="week" /></th>
              <th className={HEAD}><Column id="rank" /></th>
            </tr>
          </thead>
          <tbody>
            {positions.map((p) => (
              <tr key={p.code} className={cn("border-t hover:bg-muted", p.code === shown.code && "bg-selected hover:bg-selected")}>
                <th scope="row" className="p-0 text-left font-normal">
                  <button type="button" aria-pressed={p.code === shown.code} onClick={() => setOpen(p.code)} className={cn("w-full px-3 py-1.5 text-left", p.code === shown.code && "font-semibold text-primary")}>{p.name}</button>
                </th>
                <td className={cn(CELL, p.net < 0 ? "text-destructive" : "text-positive")}>{wholeText(p.net)}</td>
                <td className={CELL}>{Math.round(p.share * 100)}%</td>
                <td className={CELL}>{changeText(p.week, "", 0)}</td>
                <td className={CELL}><Rank rank={p.rank} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <Say words={ABOUT} className="p-3" />
      </div>
      <Details key={shown.code} position={shown} version={version} instruments={instruments} />
    </div>
  );
}

function Details({ position, version, instruments }: { position: Position; version: number | undefined; instruments: Instrument[] }) {
  const { data, error } = useLoaded(`${position.code} ${version}`, () => api.macroPosition(position.code));
  const line: Line = useMemo(
    () => ({
      name: "Net contracts of big traders", stroke: "stroke-primary", fill: "fill-primary", steps: true, format: wholeText,
      parts: [data?.past.map(([day, net]) => [day, net]) ?? []],
    }),
    [data],
  );
  const known = instruments.some((i) => i.symbol === position.symbol);
  return (
    <section aria-label={position.name} className="surface min-w-0 flex-1 p-4 lg:min-h-0 lg:overflow-y-auto">
      <h2 className="font-semibold">{position.name}</h2>
      <p className="mb-3 text-muted-foreground">
        Positions of {dayText(position.day)}. {wholeText(position.open_interest)} contracts are open.
        {position.against && ` ${position.symbol} falls when this future rises, so its price is drawn upside down.`}
      </p>
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {data && (
        <ChartWithPrice
          label={`Net contracts of big traders in ${position.name}`}
          line={line}
          points={line.parts[0]!}
          instruments={instruments}
          symbol={known ? position.symbol : ""}
          turned={position.against}
          mark={0}
        >
          <Explain topic={`position/${position.code}`} title={`${position.name}: big traders and the price`} className="ml-auto">Explain to me</Explain>
        </ChartWithPrice>
      )}
      <div className="mt-6 overflow-x-auto">
        <table className="text-right">
          <thead>
            <tr>
              <th className={cn(HEAD, "pl-0 text-left")}>Who</th>
              <th className={HEAD}><Column id="bought" /></th>
              <th className={HEAD}><Column id="sold" /></th>
              <th className={HEAD}><Column id="net" /></th>
              <th className={HEAD}><Column id="week" /></th>
            </tr>
          </thead>
          <tbody>
            {position.sides.toSorted((a, b) => ORDER.indexOf(a.who) - ORDER.indexOf(b.who)).map((s) => (
              <tr key={s.who} className="border-t align-top">
                <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                  <TraderName who={s.who} market={position.name} habit={data?.habits.find((h) => h.who === s.who)} />
                  <span className="block text-muted-foreground">{WHO[s.who]?.about}</span>
                </th>
                <td className={CELL}>{wholeText(s.long)}</td>
                <td className={CELL}>{wholeText(s.short)}</td>
                <td className={cn(CELL, s.net < 0 ? "text-destructive" : "text-positive")}>{wholeText(s.net)}</td>
                <td className={CELL}>{changeText(s.week, "", 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
