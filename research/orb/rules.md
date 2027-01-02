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

# One program for the backtest of the app, and shares without nights (31 December 2026)

`backtest.py` takes entries and exits from the code of the app and replaces `half.py` as the source of its figures. It found three faults: no entries at 15:50 for shares, trades that ran until the end of the session closed on the next morning, and a wrong scale of CMCSA. Asia and London are the same to the last trade.
The live signals use other symbols of the shares, which trade around the clock (`load24.py`, since April 2026 or later). **Result** (`result_app.txt`), on the same days and shares: in regular hours -0.011R on these symbols and -0.007R in the backtest, but -0.145R with their nights, because the spread is often 50 times wider then. The user decided the same day that shares are only followed in regular hours.

**1.5R on a later day.** The user's idea: when 1.5R comes only after the session, do not close the rest, but let the stop follow the price until the next end of that session. The test (`result_nextday.txt`): +0.002R for each trade until March 2026 (t 1.9 by week), and +0.002R from April (t 0.8). In New York it is slightly worse on the six markets. Not proven.

# The box of shares from the exchange (31 December 2026)

The user showed that CCEP had another box at the Nasdaq than in the app: its 09:30 candle at IC Markets began with an old quote. `open5.py` and `open5test.py` compare both on the symbols of the live signals, 7,055 share days since October 2026. **Result:** the box of IC Markets was wrong by more than a fifth of its height on 17.5% of them. With the box and the 09:30 candle of the exchange 52.2% of 10,471 trades won, +0.045R on average, against 52.1% and +0.040R. This is a repair, no better strategy: the long backtest used the box of the exchange already.

# Only 3 ATR after 1.5R (1 January 2027)

The user decided that from 1.5R on only the stop at 3 ATR ends a trade, without the touch of 1R, and that a trade which reaches 1.5R on a later day is followed too. **Test before** (without later days): -0.0648R against -0.0646R until March 2026, and -0.0284R against -0.0269R from April, so no difference (t -0.5 and -0.8 by week). **With both rules** (`result_app.txt`): Asia +0.111R (was +0.093R), London -0.055R (-0.050R), New York +0.003R on the six markets (+0.002R) and -0.057R on shares (-0.056R).

# The 3 ATR stop on the prices of the chart (2 January 2027)

The user asked to check that only a close beyond the stop ends a trade. It did, but in two cases not as the chart shows it: a sell was compared at the price to buy, which is higher by the spread, and the stop was moved by a candle before the same candle was compared with it. Of 199 live trades past 1.5R this changed 12 and 8. Now the price of the chart counts, and where the stop was before the candle.

# Ten currency pairs (2 January 2027, written before the results)

EURUSD, GBPUSD, AUDUSD, USDCHF, USDCAD, EURJPY, GBPJPY, AUDJPY, CHFJPY and CADJPY in all three sessions, with the rules of all other instruments. New York has two entries and only days of the American share market, like there.
**Prices.** IC Markets has 5-minute candles only since the end of August 2025. Before that: the 1-minute candles of FXCM since 2012 (`fxcm.py`), which does not have CHFJPY. Both are never in one series. In the last days of August 2025, where both exist, they differ by less than 0.3 basis points in the middle, without a shift in time.
**Costs.** The spread of IC Markets (recorded, or the average of its ticks where it is missing), the nights, and no commission, as the user decided. A spread of 0.06 pips for EURUSD is that of an account with a commission, so the usual 3.50 dollars a lot and side, and the wider spread of FXCM, are printed beside it.
**Learn and test** (`forex.py`). ORB has nothing to train: its rules are fixed. What can be learned is where it works. Learned on FXCM until August 2025: each pair and session with an average above zero and t (by week) above 2. Tested on IC Markets since September 2025, once. Good enough: above +0.05R for each trade there, with t above 2. Nothing of this changes the live signals without a decision of the user.

# Breakeven needs a close too (2 January 2027)

The user showed a sell of AVGO whose rest was closed at breakeven by a touch, although the candle closed on the good side. The rule now: after 1R only a candle that closes at the entry or beyond it ends the rest, at the price of its close, on the prices of the chart. This holds after 1.5R too.
**The last limit.** With a close alone a rest could fall far beyond the first stop within one candle. Tried on the six markets and on the currencies since September 2025: the middle of the box kept as a stop by touch gives -0.0320R and -0.0133R, without it -0.0338R and -0.0158R, and the worst trade is -4.5R instead of -7.1R. So it stays. A rest that goes back to it makes 0R together with the first half, and does not count as won.
**Result** (`result_app.txt`, by touch before): gold in Asia +0.117R (+0.111R), six markets in London -0.059R (-0.055R) and in New York -0.004R (+0.003R), shares -0.057R (-0.057R), currencies -0.050R (-0.047R), of these since September 2025 -0.013R (-0.013R). The win rate falls by 1 to 3 points, because some trades now end at 0R. It is the decision of the user, not a variant that was chosen for its result.
`store.py` puts every trade into the database of the app.

# The first stop needs a close too (2 January 2027)

The user showed a sell of EURUSD of 29 December 2026 whose candle went above the middle of the box and closed below it. By touch it was a loss of 1R, and the trade would have made more than 3R. The rule now, in place of the last limit above: every stop works by close, at the price of that close, also that in the middle of the box. 1R and 1.5R still work by touch, so a candle that reaches 1R and closes beyond the stop closes a half at 1R first.
**Result** (`result_app.txt`, by touch before): the win rate of all trades rises from 46.1% to 52.3%, and the average falls from -0.051R to -0.060R, because a loss is 1.28R on average and not 1R. Gold in Asia +0.122R (+0.117R), six markets in London -0.077R (-0.059R) and in New York +0.004R (-0.004R), shares -0.047R (-0.057R), currencies -0.065R (-0.050R). About 2% of all trades lose more than 2R. It is the decision of the user, not a variant that was chosen for its result.
**An emergency stop by touch** beside it, tried on the six markets and on the currencies since September 2025, not in the app: at 1.5R -0.035R and -0.019R, at 2R -0.039R and -0.020R, without it -0.042R and -0.021R.

# An emergency stop by touch at 1.5R (2 January 2027)

Chosen by the user after the test above. A touch of 1.5 times the risk against the trade, on the price of the chart, ends all that is left of it, also after 1R. In one candle it counts before 1R. An open beyond it is the price of the exit.
**Result** (`result_app.txt`, without it before): all trades -0.057R (-0.060R), won 51.7% (52.3%), an average loss 1.24R (1.28R), and 0.5% of the trades lose more than 2R (1.9%). Gold in Asia +0.108R (+0.122R), six markets in London -0.064R (-0.077R) and in New York -0.001R (+0.004R), shares -0.054R (-0.047R), currencies -0.059R (-0.065R). The first test had no shares in it, and they are the ones that lose by it. The largest losses are jumps over a night or a weekend, which no stop can prevent: FTNT lost 22.6R after company results.

# Shares close with their day (2 January 2027)

The user found FANG, which opened on 31 December 2026 at 177.39 with an emergency stop at 175.90, and lost 3.34R. In the backtest 40% of the emergency exits of shares were more than 0.1R beyond the level, 1.09R on average, because of the nights. What is still open of a share is now closed at the end of its day, 16:00 in New York, or 13:00 on short days. When the last candle is missing, the last known price of the day counts. A signal that comes only when a short day ends is left out.
**Result** (`result_app.txt`, kept over the night before): shares -0.052R (-0.054R), won 49.5% (51.3%), worst trade -2.2R (-22.6R), and 2 trades lost more than 2R (2,197). The first 35 shares got worse (0.00R instead of +0.02R), the others better (-0.06R instead of -0.07R). No other market changed. All trades -0.056R, won 51.3%. The user chose it to limit the losses, not for its average.

# The end of the day is no exit by itself (2 January 2027)

The user marked 13 trades of shares as wrong that were closed at 16:00 although no stop was hit, and, but for one, 1R was not reached: the market should decide, and not the clock. A share is now closed at the end of the day on which it reaches 1R, and goes on over the night before that. Other instruments did not change: there it is 1.5R.
**Result** (`result_app.txt`, all closed with their day before): shares -0.052R (-0.052R), won 52.2% (49.5%), worst -22.6R (-2.2R), best +22.6R (+7.9R), 2,145 trades below -2R (2) and 1,242 above +3R (243). 40,913 trades were kept over a night. Against closing them at 16:00 the night made half of them better, by 1.28R, and half of them worse, by 1.30R: -0.002R +- 0.008R on average, which is nothing. 4,175 ended at the emergency stop beyond -1.6R. Trades with a profit at 16:00 did worse by the night (+0.301R instead of +0.340R), and those with a loss a little better (-0.358R instead of -0.386R). That was found afterwards on the same prices, so it proves nothing yet. The user chose the rule for its logic, not for its average.
