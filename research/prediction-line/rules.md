# Prediction line: rules written before any result was seen (30 Dec 2026)
Instruments: USTEC, US500. Daily closes (Yahoo cash index), walk-forward chances 2013-2026.
Combining: equal weight, no fitting. chance = mean over 3 models x 3 horizons. tilt = clip((chance-0.5)/0.10,-1,1).
Range = mean of the 3 models' 3-day 80% range edges (low, high).
PRIMARY - "Guard line" (ratchet): while long, line = max(old line, close*exp(low*(1+0.5*tilt)));
 while short, line = min(old line, close*exp(high*(1-0.5*tilt))). A close beyond the line flips it.
 The line compared with a close is fixed at the PREVIOUS close.
SECOND - "Balance line": EMA20 of closes * exp(-tilt * 3-day half range). Same timing.
Trading: position from the close that crosses, to the next closes. 0.01% cost per side (a flip = 2 sides). Also entry at next open. No overnight financing.
Compared with: always long; EMA20, SMA50, SMA200 cross; guard line without tilt; guard line with plain 60-day volatility instead of the models' range; guard line with tilt shuffled in blocks of 20 days, 1000 times.
It has PROVEN direction only if, on both instruments, long/short beats always-long in Sharpe AND beats the plain-volatility line, with luck < 5%. Otherwise it is a display and exit aid only.
Widths 0.5-3x are reported as sensitivity, never used to choose the primary (1x).

# Other markets: written before any result was seen (30 Dec 2026)
Same Guard line (1x) and Balance line, same combining, nothing tuned. 2013-2026, walk-forward.
Groups: other US indices (US30, US2000), indices outside the US (17), metals (gold, silver), energy (WTI, Brent, gas), Nasdaq 100 shares (only on days in the index).
Prices: the series the models learned from (Yahoo; MetaQuotes for metals). Costs per side: indices 0.02%, gold 0.02%, silver and energy 0.05%, shares 0.05%.
Judged per GROUP, equal money in each instrument each day (single instruments are shown, but with ~150 of them some look good by luck).
A group passes only if Guard long/short beats always-long in Sharpe AND beats the line without any model, both with luck < 1% (5% / 5 groups).
Also reported: long only; long only against always long; tilt shuffled in blocks of 20 days (200 times).

# Buy triangle with a trailing stop: written before any result was seen (30 Dec 2026)
US100 and US500, 2013-2026. Buy at the close with the triangle; the stop is the Guard line, moved up once a day.
Two exits: (a) the first CLOSE below the line; (b) a real stop order, hit when the day's low touches the line, filled at the line or at the open if that is lower. After (b) wait for the next buy triangle.
Two questions only, on trades of all 21 indices: do buys with a higher combined chance end better, and do buys above the 200-day average end better? Explorations, not proof.

# On IC Markets prices: written before any result was seen (30 Dec 2026)
US100, US500, GOLD, SILVER. Daily candles of IC Markets (close 17:00 New York), finished ones only, first 60 days left out. Same Guard line, 1x, nothing tuned.
Chances: indices as before (made at 16:00 from the cash index, so known at 17:00). Metals: models that learned only from older history are asked about IC Markets prices from 19 March 2024; before that, about MetaQuotes prices, because 250 days of history are needed.
Days with a candle but without a prediction use the last prediction. Cost of a round trip: indices 0.02%, gold 0.04%, silver 0.10%.
About 3.5 years are too few to pass or fail anything: the longer tests since 2013 stay the judgement.
