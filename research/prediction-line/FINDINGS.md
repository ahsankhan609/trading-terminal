# Prediction line: findings of 30 December 2026

A trial on past prices. Not investment advice. Nothing in the app was changed.

**In short:** the line can be drawn for every market the models cover, and it works as a trailing stop. As a "long above, short below" rule it passed the test in no market. Buy triangles win less than half of the time, and the winners are larger than the losers.

## What was tested

- The three models (Logistic, LightGBM + Logistic, LightGBM), each for 1, 2 and 3 days, averaged into one chance of a rise.
- **Guard line:** the edge of the models' 3-day range. Under the price it only moves up, above the price it only moves down. A close beyond it flips it. The level for a close is fixed one close earlier.
- **Balance line:** EMA 20, pushed below the price when the models lean up and above it when they lean down.
- 2013 to 2026. Each year was predicted by models that had learned only from the years before.
- The rules for judging were written before the results: see `rules.md`.

## Long above, short below

Return per year after trading costs. Groups hold equal money in each instrument.

| Market | Guard line, long and short | Guard line, long only | Always long | Shuffled chances as good | Passed |
| --- | --- | --- | --- | --- | --- |
| US100 | -6.6% | 5.9% | 18.0% | 65% | No |
| US500 | -1.5% | 5.8% | 12.3% | 14% | No |
| US30 and US2000 | -5.5% | 2.3% | 9.4% | 80% | No |
| 17 indices outside the US | 2.1% | 5.6% | 8.4% | under 1% | No |
| Gold and silver | 9.1% | 7.8% | 4.4% | 1% | No, the lead can be luck (57%) |
| WTI, Brent, natural gas | -4.4% | 0.6% | 0.4% | 84% | No |
| Nasdaq 100 shares (174) | -9.5% | 2.8% | 15.3% | 100% | No |

"Shuffled chances as good": how often the line did as well with the models' chances in a random order. A low number means that the chances helped.

Gold alone: 3.2% long and short, 5.7% always long. Silver alone: 13.5% and 2.3%; the lead can be luck in 31 of 100 cases.

## Buy at the triangle, trail the stop on the line

US100 and US500, all finished buys since 2013.

| | US100, exit at a close below | US100, stop order | US500, exit at a close below | US500, stop order |
| --- | --- | --- | --- | --- |
| Buys | 163 | 163 | 154 | 154 |
| Won | 43% | 45% | 47% | 47% |
| Average trade | +0.64% | +0.52% | +0.56% | +0.34% |
| Average win | +5.27% | +4.25% | +3.78% | +2.92% |
| Average loss | -2.84% | -2.59% | -2.35% | -1.92% |
| Worst trade | -13.3% | -11.0% | -14.0% | -9.1% |
| Typical length (trading days) | 12 | 8 | 13 | 8 |
| Per year, long only | 5.9% | 4.9% | 5.3% | 3.2% |
| Won since 2024 | 39% of 33 | 39% of 33 | 36% of 36 | 36% of 36 |

- The stop rose above the entry before the exit in 51% (US100) and 56% (US500) of the buys, typically after 5 trading days.
- A stop does not cap the loss at its level: the price can open or close far below it.

### The example: US500, 17 December 2026

Buy at 7,196.6. The stop began at 6,967.5 (-3.2%) and stands at 7,286.1 for the next close, 1.24% above the entry. The close of 29 December is 7,393.4 (+2.73%).
The seven US500 buys before it, from 27 August to 23 November 2026, all lost, between 1.5% and 4.4%.

## On IC Markets prices, June 2023 to 29 December 2026

Finished daily candles, which close at 17:00 in New York. Buys only, exit at a close below the line, after trading costs (a round trip: indices 0.02%, gold 0.04%, silver 0.10%).

| | US100 | US500 | Gold | Silver |
| --- | --- | --- | --- | --- |
| Finished buys | 35 | 38 | 41 | 49 |
| Won | 37% | 42% | 51% | 49% |
| Average win | +7.3% | +4.4% | +4.2% | +7.2% |
| Average loss | -2.7% | -2.0% | -2.0% | -3.9% |
| Longer test since 2013: won | 43% of 163 | 47% of 154 | 44% of 164 | 40% of 183 |
| Long only, per year | 9.6% | 7.3% | 11.8% | 16.5% |
| Always long, per year | 18.6% | 15.5% | 18.0% | 16.5% |
| The line without any model, long only | 5.9% | 6.3% | 15.6% | 9.7% |
| Same side as on the older prices | 95% of days | 93% | 99% | 98% |

- Three and a half years are too few to prove anything, and gold and silver rose strongly in most of them.
- For gold, the line was better without the models.
- After the close of 29 December: US500 in a buy from 7,179.7 with the stop at 7,281.7 (locked 1.42%); US100 in a buy from 27,250.4 with the stop at 27,207.1 (at risk 0.16%); gold and silver are out, with buy levels of 3,679.38 and 43.540.
- US100 and US500 had 27 daily candles without a prediction, all American holidays. The last prediction is used there.
- Indices: chances from the cash index at 16:00 in New York. Metals: models that learned only from older history, asked about IC Markets prices since 19 March 2024 and about MetaQuotes prices before. They match the predictions saved in the app on all but the 2 newest days.

## What was learned

1. **The range is the useful part of the models, not the direction.** The line is a sensible place for a stop.
2. **Going short below the line hurts** where prices mostly rise. For shares and US indices, "below" fits "out" better than "sell short".
3. **The line must let winners run.** With under half of the trades won, a few large winners pay for the rest. Taking profit early would remove them.
4. **A higher combined chance may mean a better buy.** On 3,376 buys of 21 indices: above the middle chance 47% won, +0.61% on average; below it 40%, +0.25%. Not proven: the difference is between -0.04% and +0.80%.
5. **The 200-day average is no useful filter for these buys.** Above it 41% won, below it 47%, and the difference is not proven either.
6. **Metals deserve a live trial.** Energy does not: the line was better there without the models.
7. **LightGBM is sensitive.** With 1.4% more rows to learn from, its chances for AAPL and NVDA moved by 0.02 on average and by up to 0.16. Logistic hardly moved.
8. **A losing streak is no forecast.** After three or more lost buys in a row, the next one won 57% on US100 (21 cases) and 42% on US500 (19 cases), against 41% and 48% otherwise. Too few cases to prove anything. The longest streaks were 8 and 7.

## Limits

- The long tests use the prices that the models learned from (Yahoo, MetaQuotes for metals). Only the section about IC Markets, and the page, use the prices of IC Markets.
- Overnight financing and dividends are left out. Financing costs money on long CFDs.
- Old shares that left the Nasdaq 100 are partly missing, which flatters "always long" for shares.
- The replay matches the saved predictions of 2025 and 2026 exactly for US100 and US500, and on 501 of 503 days for DE40. For shares both LightGBM models differ a little (point 7), because more prices were loaded since.

## Files

`prototype.html` (the page, with Buy and Exit marks, a stop in two colours, the win rate known at each buy, and a streak warning), `prototype_yahoo.html` (the same on Yahoo prices), `build_ic.py` (makes the page), `rules.md` (rules written before), `line.py` (the line), `test.py`, `markets.py`, `trail.py`, `streak.py` (the tests), `res_*.json` (all numbers for the other markets).
This folder is not on GitHub.
