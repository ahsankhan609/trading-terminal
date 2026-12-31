# ORB with a 50% stop: rules, written before the results (30 December 2026)

**The user's rules.** Range = high and low of 09:30 to 10:00 New York. A 5-minute candle that closes outside it is the entry, in its direction. Stop: the middle of the range. Target: 1.5 times the risk. Stop to the entry price once the price has moved 1 time the risk. Closed only by stop or target, also days later. No breakout, no trade.
Second entry: the price closed inside the range again, the first trade did not reach its target, and a candle closes outside again. No third. The second entry does not depend on whether the first is closed (confirmed by the user).

**My readings, to be confirmed.** The second entry may go either way. The last signal candle is the one of 15:50.

**Fills.** Candles are bid prices of IC Markets; the recorded spread is added. When one candle touches stop and target, the stop counts. The move of the stop to the entry works from the next candle on, or in the same candle if that closes beyond the entry. A gap through the stop fills at the open. 1 dollar commission a side at 250 dollars risk. Overnight: 5.98% a year for buys, sells get 0.98%.

**Variants, each with one change.** No move of the stop. First entry only. Closed at the end of the day. Target 1, 2 and 3. No entry later than 12:00. No entry when the candle closed more than half a range beyond the edge. Stop at the other side of the range. Only days with 1.5 times the usual opening volume of 14 days.
**Control.** The same moments and distances in the opposite direction.

**The box.** IC Markets has no share candle before 09:35. The box comes from Yahoo's 5-minute candles for the last 58 days (exact), from the first hour of Yahoo since January 2025 (typical error 3% of the box), and from the official day before that (6%). Measured on 1,613 days before any result.

**Periods.** Ideas are chosen on March 2023 to June 2025, and must hold on July 2025 to December 2026.
**Good enough:** average above +0.10R after costs in both periods, and t above 3 in the first (many variants are tried).

# US100, US500, gold, silver, WTI, Brent (written before their results)

The same rules, box 09:30 to 10:00 New York, signals until 15:55, only on days when the US share market was open. Stops and targets also work at night, because these trade almost 24 hours. Overnight cost of IC Markets on 30 December 2026, as a part of the price, for all years.
5-minute entries: since July 2025, all there is; the halves are compared at 1 April 2026. 15-minute entries since March 2023, as a longer look, with the same halves as the shares.
Other box times, only for the user's rules: 08:20 for gold and silver, 09:00 for oil (the opening of their futures in New York).

# Filters (written on 30 December 2026, before any of their results)

Entry, stop, target, breakeven and second entry stay the user's. A filter only decides whether a signal is taken, from what was known at the close of the signal candle.

1. With the trend: the last close above its 20-day average for a buy, below for a sell. The same with 50 days.
2. With the gap: the day opened above the last close for a buy, below for a sell. And against it.
3. Big gap: at least 0.5 of the usual day's range (14 days), in any direction. And big gap in the direction of the trade.
4. Small box: at most 0.35 of the usual day's range. Big box: at least 0.6.
5. The first 30 minutes went the same way: the box closed above its opening for a buy.
6. Opening volume at least 1.2 times the usual.
7. Early: signal until 10:30. Late: after 11:00.
8. Beyond the high (low) of the day before.
9. Strong candle: it closed at least 0.1 of the box beyond the edge.
10. Quiet day before: its range was at most 0.7 of the usual.
11. Cheap: the spread is at most 3% of the risk.
12. Shares only: the S&P 500 stands above its opening of the day for a buy, below for a sell. And by at least 0.3%.

**Choice**, on shares, March 2023 to June 2025 only: at least 10% of the trades are kept, and kept trades are better than dropped ones with t above 3 (weeks). The best three, ranked by t, of different numbers above are combined.
**A model** (LightGBM) sees all these facts at once. It learns on the same period, with settings that are not tuned, and takes the best fifth of the signals. It shows what filters could reach at most.
**Test**, once: July 2025 to December 2026 for shares, then the six markets.
**Passed:** above +0.10R after costs and t above 2 in the test period for shares. Useful: above zero in the test period of the shares and in both sets of the six markets.

**Correction, after the first run:** for shares, the opening, high, low and close of each day came from IC Markets, whose 09:30 candle is missing. A check against official prices found the direction of the gap wrong on 14 to 22% of trades. These four now come from the official daily prices. Filters, limits, choice and pass mark did not change. The test period was therefore looked at twice; the first results are in `result_filters_before_fix.txt`.

# A half closed at 1R (31 December 2026)

The user's rule, for the app: at 1R a half of the trade is closed, the stop of the rest goes to the entry, and the trade counts as won. The rest still ends at 1.5R or at its stop. It is not a variant that was chosen for its result.
`half.py` follows the same entries with the code of the app, with a third commission and half the nights after 1R. All ends were compared with the older test. Only 5 of 24,000 differ: there the price touched 1R exactly, which the older program missed by a rounding error.
**Result** (`result_half.txt`): the win rate rises from about 42% to 50%, because trades that came back to the entry now count as won. The average does not rise: 35 shares +0.023R (before +0.026R), six markets -0.003R (before +0.009R), gold in Asia +0.082R (before +0.075R). Prices that move by chance reach 1R before the stop in half of the trades, so 50% is what a rule without an edge gives.

# A stop that follows the price after 1.5R, and London (31 December 2026)

The user's rule: after 1.5R the rest is not closed. Its stop is protected and follows the price, so that a long move is kept until the session ends. How it follows was left open.
`trail.py` compares ten ways, with the half at 1R as above. Chosen by the average of all markets and sessions until 31 March 2026: **3 ATR behind the best price** (14 candles of 5 minutes), never below 1R.
**Result** (`result_trail.txt`): against closing at 1.5R it adds +0.010R for each trade in the period of the choice (t 2.8), and +0.001R from April to December 2026 (t 0.4). So the gain is not proven. All ten ways are close to each other.
`half.py` now follows the entries with the code of the app and this exit (`result_app.txt`). It writes the figures that the app shows: 35 shares +0.022R, six markets in New York +0.002R, gold in Asia +0.091R, six markets in London -0.049R (11,593 trades, 47% won). London was added because the user wants to see it on new prices, not because it passed. `result_half.txt` is from before this change.

# The 3 ATR stop needs a close, and 1R a touch (31 December 2026)

The user's rule: a wick through the stop that follows does not end the trade, only a 5-minute candle that closes beyond it. The stop at 1R still works by touch, so the profit stays protected.
`touch.py` compares this with the touch on about 42,000 trades. **Result** (`result_touch.txt`): no difference that can be told from chance: -0.0003R for each trade until March 2026 (t -0.4), and +0.0006R from April to December (t 0.4). A close for 1R as well is worse, by 0.002 to 0.003R.
`half.py` was run again (`result_app.txt`): 35 shares +0.021R, six markets in New York 0.000R, gold in Asia +0.093R, London -0.050R. `result_trail.txt` is from before this change.
