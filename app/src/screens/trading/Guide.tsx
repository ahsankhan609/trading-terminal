import { type ReactNode, useRef } from "react";

const PARTS: { title: string; points: [string, ReactNode][] }[] = [
  {
    title: "Start here",
    points: [
      ["What this is", "The app looks for trades by fixed rules, and accounts with play money trade them by themselves. Nothing is ever sent to a broker."],
      ["1. Keep it running", "Leave the small window \"Start Macro Terminal\" and MetaTrader 5 open. Signals come in three sessions: Asia from 09:35 to 15:30 in Tokyo, London from 08:35 to 16:00 in London, and New York from 10:05 to 15:55 in New York."],
      ["2. Make an account", "Open Paper and click New account, or use those that are already there, with $100,000 each: \"Six markets\" trades all three sessions, \"Shares\" 35 American shares in New York, and \"Forex\" ten currency pairs in all three sessions."],
      ["3. Wait for signals", "The account trades every new signal of its instruments. You do not have to click anything."],
      ["4. Look at the results", "Click the account. After some weeks you see whether the strategy works for you. A few days prove nothing."],
    ],
  },
  {
    title: "The strategy: Opening Range Breakout (ORB)",
    points: [
      ["Three sessions", "ORB is one strategy. It is traded in the Asian, the London and the New York session, and each has a box of its own. The Session column shows where a trade was taken."],
      ["Box", "The highest and lowest price of the first 30 minutes: 09:00 to 09:30 in Tokyo, 08:00 to 08:30 in London, 09:30 to 10:00 in New York."],
      ["Buy or sell", "Buy when a 5-minute candle closes above the box, sell when one closes below it."],
      ["Stop and first half", "The stop is the middle of the box, and a 5-minute candle has to close there or beyond it: a touch does not end the trade. It is closed at the price of that close, so a loss is often more than 1R. An emergency stop limits it: a touch of 1.5R against the trade ends it at once. When the price has gone as far as the risk (1R), a half is closed there, and the stop of the rest moves to the entry."],
      ["The second half", "It has no fixed target. A 5-minute candle has to close at the entry or beyond it to end it there: a touch is not enough. From 1.5R on a stop follows the best price at a distance of three usual candles (3 ATR), on all instruments and in all sessions: only a candle that closes beyond it on the chart ends the trade, and a touch does not. This can be a little below 1R, or far above it. What is left is closed at the end of the session. If 1.5R comes only on a later day, it is followed until that session ends."],
      ["Next entry", "Allowed after the price closed back inside the box, or on its other side. New York allows two, and the second only before the first has reached 1.5R. Asia and London have no limit."],
      ["End of a trade", "The end of a session only closes a trade that has earned something in it: a share that has reached 1R, and any other instrument that has reached 1.5R. Shares end at 16:00 in New York, or at 13:00 on short days. A trade without any exit so far goes on in the next session, also days later. Over a night a share can open far beyond its emergency stop, and is then closed at that price: the loss can be many times the risk."],
      ["Instruments", "All three sessions: EURUSD, GBPUSD, AUDUSD, USDCHF, USDCAD, EURJPY, GBPJPY, AUDJPY, CHFJPY and CADJPY. Asia: also gold. London: also US100, US500, gold, silver, WTI and Brent. New York: also the same six, and 121 American shares: 98 of the Nasdaq 100, and 23 others."],
      ["All details", "Signals, then ORB strategy. It also compares live results with those on older prices. The strategy is not proven: on older prices it ended close to zero after costs, and below zero in London, on most shares of the Nasdaq 100, and on currency pairs."],
    ],
  },
  {
    title: "Signals screen",
    points: [
      ["List", "Every signal, the newest first, in your time and in UTC. The columns on the right count all signals of that instrument in that session, not only this one."],
      ["Filters", "By instrument, by session, by buys or sells, and by result."],
      ["Click a row", "Opens the signal on its chart. A click on the name of the instrument opens its own page."],
      ["Results", "1.5R or more: it won, usually around +1R or more for both halves together. Below 1.5R: it won too, up to +0.5R when a half was closed at 1R and a candle then closed the rest at the entry or beyond it. Session end: a share that was still open when the day ended, with a small win or loss. Stop: it lost, or a candle closed the rest at the middle of the box or beyond it after 1R, which makes 0R or less. Open: it is still running. Missed: it was found too late, so no account traded it, because the app was not running or the instrument was added afterwards. Skipped: an account did not trade it, mostly because of its limit for all open trades. Put the mouse on the word for the reason. Both count in all win rates and averages of this page, but not in those of an account."],
      ["Dashboard", "The results of all signals in charts, live or on older prices (Backtest): by instrument, session, side, time, size of the box and day. Point at a bar for its figures, and click an instrument for its signals."],
      ["Alerts", "New signals are in the bell at the top, without a sound."],
    ],
  },
  {
    title: "A trade on its chart",
    points: [
      ["How to open it", "Paper, an account, Trades, then Chart. It works for open trades and for those in History."],
      ["What you see", "The blue area is the box, and its dashed line the middle. White is the entry, red the stop, dotted red the emergency stop, dashed green 1R, where a half is closed, and green 1.5R. The short dashed red line is where the 3 ATR stop is now, or was at the end. A dot with a word shows where the trade ended and why, such as Emergency exit, and the details below say it in full. The other trades of that day have an arrow, such as L3 for the third entry in London, and a line to where they ended. The coloured areas last from the entry to the end of the trade."],
      ["Move the chart", "Drag it to move. Drag the time below it to zoom."],
      ["Below the chart", "All prices and times, what each of your accounts did with the signal, and every trade of the instrument, which you can filter by session."],
    ],
  },
  {
    title: "Settings of an account",
    points: [
      ["Sessions", "Asia, London, New York, or several of them. When London and New York give the same trade, an account with both takes it twice."],
      ["Instruments", "All of its sessions, or only those you choose. For example one account with only US100 and another with only GOLD, to compare them."],
      ["Risk of a trade", "The part of the balance that is lost at the stop. The rule is 0.25%. The app works out the size from it. A candle can close beyond the stop, and then the loss is larger: up to about 0.375%, where the emergency stop is, or more when the price jumps over it."],
      ["Risk of all open trades", "A new signal that would go above this limit is skipped. 100% means no limit. A trade with a half closed at 1R counts as no risk, because that half pays for most of what the rest can lose."],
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
      ["Win rate", "Won trades as a part of all closed ones. A trade is won when it reaches 1R and ends above zero. Prices that move by chance do that in almost half of the trades, so look at the average too: it has to be above zero."],
      ["Profit factor", "All profits divided by all losses. Above 1 the account earns money."],
      ["R", "The risk of a trade. A half at 1R and a half at 3R make +2R. Up to +0.5R is a win whose rest went back to the entry, −1R a loss at the stop, and more when the candle closed beyond it."],
      ["Deepest fall", "The largest fall of the equity from its highest point."],
      ["Open risk and leverage", "What is lost if all open trades are closed at their stops, and how many times the balance they are worth."],
      ["Tables", "Growth by month, and results by instrument, session, side, entry, weekday and hour."],
      ["Not traded", "Signals that were skipped or missed, each with the reason."],
    ],
  },
  {
    title: "Good to know",
    points: [
      ["When the computer is off", "New signals are missed. Open trades are safe: at the next start the app reads the missing prices and works out whether they reached the stop, 1R or 1.5R."],
      ["Trades to check", "The Review page lists finished trades that the engine doubts: decided by a hair, an unknown order inside one candle, missing candles, an unusual size, a wide spread, or an entry by a hair. Mark each as Right or Wrong, with a note. When a later rule changes the result of a trade that you marked, it comes back to the list. One that the new rule keeps open is shown as “Open again”, until it ends."],
      ["How exact it is", "Trades are checked with 5-minute candles. 1R and 1.5R count when a candle touches them, and a stop only when it closes there. The emergency stop counts at a touch. When one candle does several of these, the emergency stop counts first, then 1R, and the close last."],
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
