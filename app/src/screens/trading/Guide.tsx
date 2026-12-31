import { type ReactNode, useRef } from "react";

const PARTS: { title: string; points: [string, ReactNode][] }[] = [
  {
    title: "Start here",
    points: [
      ["What this is", "The app looks for trades by fixed rules, and accounts with play money trade them by themselves. Nothing is ever sent to a broker."],
      ["1. Keep it running", "Leave the small window \"Start Macro Terminal\" and MetaTrader 5 open. Signals come on American trading days, from 10:05 to 15:55 in New York, for six markets also from 08:35 to 15:55 in London, and for gold from 09:35 to 15:30 in Tokyo."],
      ["2. Make an account", "Open Paper and click New account, or use \"playground\", which is already there: $100,000, all instruments, $1 for each order."],
      ["3. Wait for signals", "The account trades every new signal of its instruments. You do not have to click anything."],
      ["4. Look at the results", "Click the account. After some weeks you see whether the strategy works for you. A few days prove nothing."],
    ],
  },
  {
    title: "The strategy: Opening Range Breakout (ORB)",
    points: [
      ["Box", "The highest and lowest price from 09:30 to 10:00 in New York."],
      ["Buy or sell", "Buy when a 5-minute candle closes above the box, sell when one closes below it."],
      ["Stop and first half", "The stop is the middle of the box. When the price has gone as far as the risk (1R), a half is closed there, and the stop of the rest moves to the entry."],
      ["The second half", "It has no fixed target. At 1.5R its stop goes to 1R, and then follows the best price at a distance of three usual candles (3 ATR). It is closed there, or at the end of the session. If 1.5R comes only after the session, it is closed at 1.5R."],
      ["Second entry", "Allowed after the price closed back inside the box, or on its other side, before the first trade reached 1.5R. There is no third."],
      ["End of a trade", "The end of the session closes only a trade that has reached 1.5R. Any other goes on until its stop or 1.5R, also at night or days later."],
      ["Instruments", "US100, US500, gold, silver, WTI, Brent and 35 American shares."],
      ["ORB Asia", "The same on gold in the first 30 minutes of the Asian session, 09:00 to 09:30 in Tokyo, with any number of entries. Only the account Gold Asia trades it, and nothing else. To try other settings, copy that account."],
      ["ORB London", "The same on US100, US500, gold, silver, WTI and Brent, with the box from 08:00 to 08:30 in London, signals until 15:55, and any number of entries. The account London trades it."],
      ["All details", "Signals, then ORB strategy. It also compares live results with those on older prices. The strategy is not proven: on older prices it ended close to zero after costs."],
    ],
  },
  {
    title: "Signals screen",
    points: [
      ["List", "Every signal, the newest first, in your time and in UTC. The columns on the right count all signals of that instrument, not only this one."],
      ["Filters", "By instrument, by buys or sells, and by result."],
      ["Click a row", "Opens the signal on its chart. A click on the name of the instrument opens its own page."],
      ["Results", "1.5R or more: it won, usually +1R or more for both halves together. Only 1R: it won too, usually +0.5R, because a half was closed at 1R before the rest was stopped at the entry. Stop: it lost. Open: it is still running. Missed: the app was not running when it came, so no account traded it."],
      ["Alerts", "New signals are in the bell at the top, without a sound."],
    ],
  },
  {
    title: "A trade on its chart",
    points: [
      ["How to open it", "Paper, an account, Trades, then Chart. It works for open trades and for those in History."],
      ["What you see", "The blue area is the box, and its dashed line the middle. White is the entry, red the stop, dashed green 1R, where a half is closed, and green 1.5R. The short dashed red line is where the stop that follows the price is now, or was at the end. The coloured areas last from the entry to the end of the trade."],
      ["Move the chart", "Drag it to move. Drag the time below it to zoom."],
      ["Below the chart", "All prices and times, and what each of your accounts did with the signal."],
    ],
  },
  {
    title: "Settings of an account",
    points: [
      ["Instruments", "All 41, or only those you choose. For example one account with only US100 and another with only GOLD, to compare them."],
      ["Risk of a trade", "The part of the balance that is lost at the stop. The rule is 0.25%. The app works out the size from it."],
      ["Risk of all open trades", "A new signal that would go above this limit is skipped. A trade whose stop is at its entry counts as no risk."],
      ["Commission", "For each order, each unit, or as a percentage of the value, for buying and selling apart."],
      ["Slippage", "How much worse entries and stops are filled, as a percentage of the spread. The spread itself is always paid."],
      ["Overnight costs", "What a broker takes, or sometimes pays, for each night."],
      ["Changing it later", "After the first trade only the name and notes can change, so that results are never mixed. Use Copy to try other settings. Delete removes the account and its trades for good."],
    ],
  },
  {
    title: "Results of an account",
    points: [
      ["Balance and equity", "Balance counts closed trades, and halves that were closed at 1R. Equity adds what the open ones are worth now."],
      ["Win rate", "Won trades as a part of all closed ones. A trade is won when it reaches 1R. Prices that move by chance do that in about half of the trades, so look at the average too: it has to be above zero."],
      ["Profit factor", "All profits divided by all losses. Above 1 the account earns money."],
      ["R", "The risk of a trade. A half at 1R and a half at 3R make +2R. +0.5R is a win with 1R only, −1R a full loss."],
      ["Deepest fall", "The largest fall of the equity from its highest point."],
      ["Open risk and leverage", "What is lost if all open trades are stopped, and how many times the balance they are worth."],
      ["Tables", "Growth by month, and results by instrument, side, first or second entry, weekday and hour."],
      ["Not traded", "Signals that were skipped or missed, each with the reason."],
    ],
  },
  {
    title: "Good to know",
    points: [
      ["When the computer is off", "New signals are missed. Open trades are safe: at the next start the app reads the missing prices and works out whether they reached the stop, 1R or 1.5R."],
      ["How exact it is", "Trades are checked with 5-minute candles. If one candle reaches both the stop and 1R or 1.5R, the stop counts."],
      ["Not advice", "Good results with play money do not promise results with real money."],
    ],
  },
];

/** The (i) button, and the guide to signals and paper accounts that it opens. */
export function Guide() {
  const box = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button type="button" aria-label="How signals and paper trading work" title="How this works" aria-haspopup="dialog" onClick={() => box.current?.showModal()} className="flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground">
        <svg viewBox="0 0 20 20" aria-hidden className="size-5 fill-none stroke-current" strokeWidth={1.6} strokeLinecap="round"><circle cx="10" cy="10" r="7.5" /><path d="M10 9.2v4.3M10 6.4v.1" /></svg>
      </button>
      {/* A click beside the text is a click on the dialog itself. */}
      <dialog ref={box} aria-labelledby="trading-guide" onClick={(e) => e.target === e.currentTarget && box.current?.close()} className="m-auto max-h-[85vh] w-[min(56rem,92vw)] overflow-hidden rounded-lg border border-input bg-popover p-0 text-foreground shadow-float backdrop:bg-black/60">
        <div className="flex max-h-[85vh] flex-col">
          <header className="flex shrink-0 items-center justify-between border-b border-border px-5 py-3">
            <h2 id="trading-guide" className="text-lg font-semibold">How signals and paper trading work</h2>
            <button type="button" aria-label="Close" title="Close" onClick={() => box.current?.close()} className="px-2 text-lg text-muted-foreground hover:text-foreground">×</button>
          </header>
          <div tabIndex={0} className="space-y-6 overflow-y-auto px-5 py-4">
            {PARTS.map(({ title, points }) => (
              <section key={title}>
                <h3 className="mb-2 font-semibold text-primary">{title}</h3>
                <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-[12rem_1fr]">
                  {points.map(([name, text]) => <div key={name} className="contents"><dt className="font-semibold">{name}</dt><dd className="max-w-[70ch] leading-relaxed text-muted-foreground">{text}</dd></div>)}
                </dl>
              </section>
            ))}
          </div>
        </div>
      </dialog>
    </>
  );
}
