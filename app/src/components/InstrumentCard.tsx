import { PageLink } from "@/components/PageLink";
import { instrumentPath } from "@/lib/address";
import { Hint } from "@/components/Hint";
import { signed } from "@/components/Mood";
import { type InstrumentCard as Card, openInstrument } from "@/lib/api";
import { closesOf, placeIn, priceText, short, useCard, type Which } from "@/lib/instrument";
import { CLEAR } from "@/lib/meaning";
import { changeTone, formatPercent, formatPoints } from "@/lib/quotes";
import { cn } from "@/lib/utils";

/** The name of an instrument in a text. The mouse shows its price, and a click opens its page. */
export function Named({ symbol, watched, children }: Which & { children: string }) {
  return (
    <Hint enter className="cursor-pointer" width={380} tip={() => <Shown symbol={symbol} watched={watched} />}>
      <PageLink
        to={instrumentPath({ symbol, watched })}
        aria-label={`${children}: open ${symbol}`}
        onOpen={() => void openInstrument({ symbol, watched })}
        className={cn(
          "cursor-pointer underline decoration-dotted decoration-2 underline-offset-4 hover:decoration-solid",
          watched ? "text-primary" : "decoration-muted-foreground hover:text-primary",
        )}
      >
        {children}
      </PageLink>
    </Hint>
  );
}

function Shown(which: Which) {
  const { card, error } = useCard(which);
  if (!card) return <p className="text-muted-foreground">{error || `Asking for ${which.symbol}.`}</p>;
  return (
    <div className="text-base">
      <p className="flex items-baseline justify-between gap-3">
        <span className="font-semibold">{card.symbol}</span>
        <span className="truncate text-muted-foreground">{card.name}</span>
      </p>
      <PriceLine card={card} />
      <DayChart card={card} />
      <Facts card={card} />
      <p className="mt-2 flex items-baseline justify-between gap-3">
        <span className="text-sm text-muted-foreground">{card.watched ? "In your watchlist" : "Not in your watchlist"}</span>
        <PageLink
          to={instrumentPath(which)}
          onOpen={() => void openInstrument(which)}
          className="-mx-2 -my-1 cursor-pointer rounded-md px-2 py-1 font-semibold text-primary hover:bg-muted"
        >
          Open its page <span aria-hidden>→</span>
        </PageLink>
      </p>
    </div>
  );
}

export function PriceLine({ card, large }: { card: Card; large?: boolean }) {
  return (
    <p className={cn("mt-1 flex flex-wrap items-baseline gap-x-3", large && "text-2xl")}>
      <span className="text-[1.3em] font-semibold">{priceText(card.price, card)}</span>
      {card.points !== null && card.percent !== null && (
        <span className={changeTone(card.points)}>{formatPoints(card.points, card)} ({formatPercent(card.percent)})</span>
      )}
    </p>
  );
}

const [WIDE, HIGH] = [350, 56];

/** The prices of today, with a dashed line at yesterday's close. */
function DayChart({ card }: { card: Card }) {
  const closes = closesOf(card.today);
  if (closes.length < 2) return null;
  const before = card.price !== null && card.points !== null ? card.price - card.points : closes[0]!;
  const [low, high] = [Math.min(before, ...closes), Math.max(before, ...closes)];
  const y = (value: number) => 3 + (HIGH - 6) * (1 - placeIn(value, low, high));
  const line = closes.map((value, n) => `${((n / (closes.length - 1)) * WIDE).toFixed(1)},${y(value).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${WIDE} ${HIGH}`} role="img" aria-label="Prices of today" className="mt-2 w-full">
      <line x1={0} x2={WIDE} y1={y(before)} y2={y(before)} strokeDasharray="3 4" className="stroke-input" />
      <polyline points={line} fill="none" strokeWidth={1.5} className={closes.at(-1)! >= before ? "stroke-positive" : "stroke-destructive"} />
    </svg>
  );
}

/** The figures of the day and the year. */
export function Facts({ card, wide }: { card: Card; wide?: boolean }) {
  const { next_earnings: next } = card;
  const facts: [string, string, string?][] = [
    ["Open", priceText(card.open, card)],
    ["High", priceText(card.high, card)],
    ["Low", priceText(card.low, card)],
    ["Volume", card.volume === null ? "–" : short(card.volume), "How often the price changed today at IC Markets. Shares that were traded are not known"],
  ];
  return (
    <>
      <dl className={cn("mt-2 grid grid-cols-[auto_1fr_auto_1fr] gap-x-3 gap-y-0.5", wide && "grid-cols-[repeat(4,auto_1fr)]")}>
        {facts.map(([name, value, tip]) => (
          <div key={name} title={tip} className="contents">
            <dt className="text-muted-foreground">{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <Year card={card} />
      <p className="mt-2 text-muted-foreground">
        Sentiment of 7 days{" "}
        {card.mood === null ? "is not known yet" : (
          <>
            <span className={cn(card.mood >= CLEAR ? "text-positive" : card.mood <= -CLEAR ? "text-destructive" : "text-foreground")}>
              {signed(card.mood)}
            </span>{" "}
            from {card.news} news
          </>
        )}
      </p>
      {next && (
        <p className="text-muted-foreground">
          Next results <span className="text-foreground">{dayText(next.day)}</span> {next.when}
        </p>
      )}
    </>
  );
}

/** Where the price stands between the lowest and the highest of 52 weeks, as a picture and in words. */
function Year({ card }: { card: Card }) {
  const { price, year_low: low, year_high: high } = card;
  if (low === null || high === null) return null;
  const place = price === null ? null : placeIn(price, low, high) * 100;
  return (
    <div className="mt-3">
      <p className="flex items-baseline justify-between gap-2">
        <span><span className="text-muted-foreground">Low</span> {priceText(low, card)}</span>
        <span className="text-sm text-muted-foreground">52 weeks</span>
        <span><span className="text-muted-foreground">High</span> {priceText(high, card)}</span>
      </p>
      <div aria-hidden className="relative mt-1.5 h-1 rounded-full bg-input">
        {place !== null && (
          <>
            <span style={{ width: `${place}%` }} className="absolute inset-y-0 left-0 rounded-full bg-primary/50" />
            <span style={{ left: `calc(${place}% - 5px)` }} className="absolute -top-[3px] size-2.5 rounded-full bg-primary ring-2 ring-popover" />
          </>
        )}
      </div>
      {price !== null && low > 0 && <p className="mt-1.5 text-sm text-muted-foreground">{yearText(price, low, high)}</p>}
    </div>
  );
}

function yearText(price: number, low: number, high: number) {
  const [up, down] = [(price / low - 1) * 100, (1 - price / high) * 100];
  if (down < 0.05) return `At the high of the year, ${up.toFixed(1)}% above the low`;
  if (up < 0.05) return `At the low of the year, ${down.toFixed(1)}% below the high`;
  return `Now ${up.toFixed(1)}% above the low and ${down.toFixed(1)}% below the high`;
}

export const dayText = (day: string, year = true) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: year ? "numeric" : undefined }).format(new Date(day));
