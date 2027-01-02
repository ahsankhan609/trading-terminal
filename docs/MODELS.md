# How the predictions work

Everything about the models on the Predictions screen: what they learn from, how they are tested, what they can do and what they cannot. It is an experiment on one computer, and not investment advice.

**In short:** three models look at 50 facts about each share of the Nasdaq 100, 61 about each of 21 stock indices, and 53 or 54 about gold, silver, oil and natural gas, after each close. They say how likely a rise is in 1, 2 and 3 trading days, and between which prices the result should be. In tests on 14 years, the price range worked, and the direction did not: no model beat the simple rule "always the usual direction".

- [What is predicted](#what-is-predicted)
- [What they learn from](#what-they-learn-from)
- [The 50 facts of a share](#the-50-facts-of-a-share)
- [The 61 facts of an index](#the-61-facts-of-an-index)
- [Gold, silver, oil and gas](#gold-silver-oil-and-gas)
- [The three models](#the-three-models)
- [How they are tested](#how-they-are-tested)
- [Guards against fooling ourselves](#guards-against-fooling-ourselves)
- [What the tests found](#what-the-tests-found)
- [Weak points](#weak-points)
- [Where the models are kept](#where-the-models-are-kept)

## What is predicted

For 1, 2 and 3 trading days ahead, each from the close of the exchange:

1. The chance that the price rises.
2. For shares, the chance to do better than the Nasdaq 100.
3. A range that should hold 8 of 10 results.

A prediction is made once a day after each market has closed, only while the next session has not begun. It is saved with all numbers that the models saw, and the database refuses to change it afterwards. If the computer was off for too long, the day is marked as missed, and made later.

**Missed days are filled later.** As soon as the app runs again, it loads the prices of all days in between from IC Markets and Yahoo, and then makes the predictions that are missing, marked "Made later". They count in the Contest like the others, because they say what would have been said in time:

- They see only what was known at the close of that day, not what came afterwards. News and sentiment of that evening are not known any more, and are left empty. No model uses them.
- One small difference stays: sources correct their numbers, and report some volumes a few hours late. Such corrections are in the predictions that are made later. To check this, all live predictions until 31 December 2026 were calculated again on 2 January 2027. Shares, metals and energy came out nearly the same (chances and ranges within 0.02, and for 99 % of the numbers of shares within 0.001). Indices differed by up to 2.3 points, only because of corrected prices, late volumes and dates that were added to the calendar.
- They are made by the models that were in use before the next session began, and only if these had not learned from that day.
- The time at which each one was really made is kept, and the Contest says how many were made later.

A day stays missed when the instrument has no price for it, or when no models were in use yet.

## What they learn from

| | Shares | Indices |
| --- | --- | --- |
| Instruments | Every company that was in the Nasdaq 100, on the days that it was in it | 21, such as US500, DE40 and JP225 |
| Period | 2007 until the last close | 2007 until the last close |
| Rows (one instrument on one day) | about 390,000 | about 104,000 |
| Source | Yahoo Finance, daily open, high, low, close, volume and dividends | the same, and yields and fear indices from the Riksbank, the ECB, the Bank of Canada and STOXX |

All shares are learned **together, by one model**, and not one model for each. That is why a company with little history can be predicted too: it needs only 61 days of its own, and the rest is learned from the others. To make a calm and a wild share comparable, moves are logarithmic returns with dividends, divided by the usual daily move of that share.

Prices of IC Markets are stored beside them but are not used for learning, because the server has nothing before March 2023, and because two sources must never be mixed in one series.

## The 50 facts of a share

Each uses only what was known at that close.

| Group | Facts | Why |
| --- | --- | --- |
| Trend (10) | Move of the last day, 5, 20 and 60 days, and of the last year without its last month. Distance to the averages of 20, 50 and 200 days. Place between the low and high of the year, distance to that high | Prices that ran for months often go on, and those that jumped in a few days often turn back |
| The last day (4) | Gap at the opening, move from the opening to the close, close between the low and high of the day, best day of the last 20 | Shows who was in control at the end of the day, and shares that people buy like a lottery ticket |
| Calm or wild (5) | Usual daily move, the last 5 and 20 days against it, daily range of 5 days, days since the last shock | How far a price moves is far easier to predict than where. The range is built from this |
| Volume (2) | Volume of the last day and of 5 days, against the usual | A move with much volume means more |
| Strength (5) | Against the index in 5, 20 and 60 days, beta, and how closely it moves with the index (correlation) | Separates the share itself from the whole market |
| Market (10) | Nasdaq 100 in 1, 5 and 20 days, its distance to the average of 200 days, its usual move, how many shares are above their 50-day average, chip shares against the index, VIX, its change in 5 days, and VIX against real movement | The mood and the state of the market: calm, nervous or in panic |
| Rates, dollar, gold, oil (9) | US 10-year yield in 1, 5 and 20 days, 10 years minus 3 months, government bonds, bonds of risky companies, dollar, gold and oil in 5 days | Money moves between markets |
| Dates (5) | Weekday, turn of the month, days to the next Fed decision, US jobs report and US inflation | Prices are often calm before a big date and wild after it |

Not used yet, but saved with each prediction: the sentiment and number of news of 7 days, and the next earnings date. The app has rated news only since November 2026, and that is too little to learn from.

## The 61 facts of an index

Trend, the last day, calm or wild, and volume are the same 21 facts as for a share. The others come **from the home country of the index**:

| Group | Facts | UK100, as an example |
| --- | --- | --- |
| Strength (5) | Against the wider market around it | STOXX 600 |
| The market at home (12) | That market in 1, 5 and 20 days, its distance to the average of 200 days and its usual move, how many branches are above their 50-day average, banks, the branch that matters most, smaller companies, and the fear index in 3 ways | European banks, oil and gas companies, FTSE 250, VSTOXX |
| Yields, currency, gold, oil, copper (12) | The 10-year yield in 1, 5 and 20 days, less the 5-year one, against that of a safer neighbour, government bonds, company bonds, the currency in 1 and 5 days | UK yields, British government and company bonds, the pound |
| Dates at home (5) | Weekday, turn of the month, days to the next decision of the central bank, jobs report and inflation | Bank of England, UK jobs, UK inflation |
| America (6) | S&P 500 in 1 and 5 days, VIX and its change, change of the US yield, days to the next Fed decision | Because New York moves the next day everywhere. Empty for the American indices, whose home it is |

- **When a country has no free source,** the nearest region stands in under its real name: the fear index of the UK is VSTOXX, that of Europe. Otherwise the fact is missing, and the screen says "no free source". America never takes its place, only that Hong Kong's yields are those of the US, because its dollar is tied to the US dollar.
- **Missing:** a fear index for Japan, Hong Kong and South Africa, a yield for Australia and South Africa, and all dates of South Africa. Sweden, Norway and the Netherlands use the dates of the euro area or the ECB.
- **Opening prices:** Yahoo repeats the last close as the opening price of some indices (UK100 and SA40 on nearly every day). There, the gap and the move from the opening count as unknown.

Until version 0.5.3, all indices were predicted from the 50 facts of the shares, so half of what the models saw of UK100 or DE40 was American. Those predictions stay as they are, with a note.

## Gold, silver, oil and gas

One set of models for gold and silver, and one for WTI, Brent and natural gas (NYMEX futures, XNGUSD).

| | Gold and silver | Oil and gas |
| --- | --- | --- |
| They learn from | MetaQuotes, spot prices since 2006 and 2008 | Yahoo Finance, futures since 2006, joined without the jumps between contracts |
| They are asked about, and judged on | IC Markets, at the close of 17:00 in New York | the same |
| Facts | 53 | 54 |

IC Markets has no prices before March 2023, which is too short to learn from. The two sources stay in series of their own.

| Group | Facts |
| --- | --- |
| Trend, the last day, calm or wild (19) | The same as for a share |
| Shares, fear, copper and credit (5) | S&P 500, VIX and its change, copper, bonds of risky companies |
| Dollar and yields (7) | The dollar and the US 10-year yield in 1, 5 and 20 days, 10 years minus 3 months |
| What the large funds hold (3) | Their net bets on a rise from the weekly COT report, the change in 4 weeks, and the place within 3 years |
| Only gold and silver (8) | Yields after inflation, expected inflation, gold against silver, and the fear index of gold (GVZ) |
| Only oil and gas (10) | The weekly US stocks against what is usual in that season, days to the next report, Brent against WTI, the other oil, the season, and the fear index of oil (OVX) |
| Technical indicators (5 or 6) | ADX 14, ATR 14, RSI 14, distance to the average of 100 days, EMA 50 against EMA 200, and for gold and silver the close against the average price of the day (VWAP) |
| Dates (5) | As for a share |

- **When.** They trade nearly all day, so there is no quiet time between two sessions. A prediction may be made until 08:00 UTC of the next trading day (13:00 in Pakistan). The models see only what was known at 17:00 in New York, and the page shows how many hours later it was made. After that the day is missed. Christmas, New Year and Good Friday are no trading days: after the close of 31 December 2026, a Thursday, there was time until Monday 4 January.
- **Only finished days.** A daily candle counts when the last quarter of an hour before 17:00 is there and ends at the same price. Before some holidays a market closes earlier. Then the day counts when IC Markets was asked again 90 minutes after 17:00 or later, and the last quarter of an hour that it has ends at the same price.
- **The technical indicators** stayed because they made the range a little better: 0.4% for gold and silver and 0.7% for oil and gas. They made the direction no better. The other averages, EMA instead of SMA and MACD were left out: they say nearly the same as the facts of the trend.
- **A model of its own for each instrument** was tested too, and its chances were worse for all five.
- **OPEC meetings** are missing: the calendar has no dates of them.

## The three models

| Model | What it is | Settings |
| --- | --- | --- |
| **Logistic** | A logistic regression: each fact gets one weight, and all are added. Simple and hard to fool | Small weights are preferred (ridge), extreme values are cut at 1% and 99% |
| **LightGBM** | 300 small decision trees, each correcting the ones before. Finds rules such as "only when the VIX is high" | 15 leaves, learning rate 0.03, each tree sees half of the facts and half of the rows, at least 0.5% of all rows in a leaf, L2 of 10 |
| **LightGBM + Logistic** | The same trees, which also see what Logistic said, and why | As above. It learns only from what Logistic said about years that Logistic had not seen |
| **Usual direction** | The rule to beat: always the direction that was more frequent before | |

The range comes from a second model of each kind that predicts how much the price will move. Its width is then measured on the newest 10% of the days, which that model has not seen.

LightGBM is the library of that name. The logistic regression, the scaling, the splitting and the statistics are written in this project with numpy, in about 200 lines, and tested. scikit-learn and statsmodels are not used.

The settings were chosen before the first test and were not changed after seeing results.

## How they are tested

By **walking forward**. Each year is predicted by models that learned only from the years before it:

```text
learn 2007 ... 2012 | 7 days of nothing | predict 2013
learn 2007 ... 2013 | 7 days of nothing | predict 2014
...
learn 2007 ... 2025 | 7 days of nothing | predict 2026
```

That is 14 separate tests, on about 304,000 rows and 3,516 days, instead of one. When models get other facts, they are tested again in the same way, and take over only if they are better than the old ones. The rows are never shuffled: a random split would put Tuesday into learning and Monday into testing, and the result would look wonderful and be false.

The live models then learn from everything until the last close. Their test is what comes next.

A lead counts only when luck explains it in less than 5 of 100 cases. Because all shares move together, days are counted and not rows, and days near each other are corrected for (Newey and West).

## Guards against fooling ourselves

| Danger | What is done |
| --- | --- |
| **Seeing the future** (data leakage) | Every fact uses only prices up to that close. A test cuts all data off at a day, calculates again, and must get exactly the same numbers. 7 days are left out between learning and testing. For each source and each index, the app compares when both close: for Asia and Europe, New York counts only from the day before. Currencies, gold, oil and copper trade on after the close, and yields are published on the next day, so they count from the day before too. Fed decisions that nobody expected are not known in advance |
| **Only the winners** (survivorship) | A share counts only on the days on which it was in the index, also those that left it. Prices of many former members are not available any more: they are there for 58% of the members of 2010, 66% of 2015, 89% of 2020 and 98% of 2026. So the older tests look at companies that did rather well |
| **Learning by heart** (overfitting) | Small trees, large leaves, half of the facts and rows for each tree, small weights, no tuning after the test, and a simple rule as rival |
| **A changing market** (regime change) | The facts describe the state of the market, such as VIX, trend and breadth. Results are shown for each year apart. There is no automatic alarm yet that says "the market is different now" |
| **Changing the past** | The database refuses changes to live predictions. Missed days are never filled in |

## What the tests found

Direction, for the next day. Percent of all cases that were right:

| | Usual direction | Logistic | LightGBM + Logistic | LightGBM |
| --- | --- | --- | --- | --- |
| Shares, up or down | **52.0** | 51.5 | 50.5 | 50.4 |
| Shares, better than the Nasdaq 100 | **51.2** | 51.0 | 51.1 | 51.0 |
| Indices, up or down, with American facts (before) | **53.4** | 52.1 | 51.3 | 51.4 |
| Indices, up or down, with the facts of the home country | **53.4** | 52.1 | 51.7 | 52.1 |

- For 2 and 3 days, no model has a lead over the usual direction either.
- **Gold, silver and gas:** no model found the direction better than the usual one.
- **Oil, and why we do not trust it:** on Yahoo's futures since 2013, LightGBM was right in 53.0% for WTI on the next day, where the usual direction has 49.1%, and luck explains that in less than 1 of 1,000 cases. But asked about the prices of IC Markets since March 2024, it was right in 50.6%, and the usual direction in 50.7%. On Yahoo's prices of the same days it was 54.2%. The likely reason is that Yahoo's day ends with the settlement at 14:30, and that of IC Markets at 17:00.
- **Their range** was better than a plain one from the usual daily move: with Logistic for the next day by 1.3% (silver) to 4.6% (WTI). On the prices of IC Markets it held about 79 to 82% for oil, 78 to 81% for gold, 77% for gas, and only 71 to 75% for silver.
- The home facts made the chances of both LightGBM models clearly better, for 1, 2 and 3 days, and also for the 17 indices outside the US alone. Luck explains it in less than 2 of 100 cases. Logistic stayed the same, and so did the range. The chances are still worse than those of the usual direction. The facts and the rule for judging were written down before this test.
- The range held 78 to 79% of the results, where 80% is right. In wild years it is too narrow: 72% with LightGBM in 2020.
- LightGBM is too sure of itself. When it said about 69%, it came true in about 55%. The screen shows this as "True in tests".
- The order of the shares, best fifth against worst fifth, had a small lead with LightGBM + Logistic: 0.10% a day before costs, and half of it is gone when one can only buy at the next opening. More than half of the shares would change every day, so the costs would eat the rest.
- A first try of an ARIMA kind of model (each share alone, from its own last 1 or 5 returns) was right in 51.7 and 51.4% of the cases for shares, and in 51.1 and 50.5% for indices, where the usual direction has 53.4%.
- The mood of the news from FinBERT is not one of the facts. On 122,905 old headlines about 171 shares (2,102 days from 2010 to 2020), it fitted the move of the same day (rank correlation 0.13), but said nothing about the next one: 0.008, and luck explains that in 15 of 100 cases. The rule for judging was written down before.

This is normal for daily prices of the most watched companies in the world: what is easy to see is already in the price. It is also why the screen says TRIAL.

## Weak points

1. **Both LightGBM models have not learned from the crash of 2008.** They learn only from the years that Logistic had already predicted without seeing them, and those begin in 2010. Logistic itself has seen 2008. LightGBM knows March 2020 and 2022.
2. **The results of economic reports are not used,** only their dates. The app has the results of US reports since 2007, and the forecasts since 2017, so this can be added.
3. **Costs are not part of the tests:** no spread, commission or slippage.
4. **Relations between single shares are not used,** only those with the index.
5. News and company figures are too new.
6. New models learn once a month, but are used only after their proof and your click (see below).

## New models every month

The models do not learn from each new day, but once a month. The task "Renewal of the models" does this by itself:

1. **Learn.** In each new month, new models learn from all days until now. For gold, silver, oil and gas these are also the prices of IC Markets: the older history until June 2023, and from then on the days of IC Markets instead. Until January 2027 the goods had learned from the older history only.
2. **Prove.** The old models stay in use. Each day both are asked about the same days, which neither had learned from, and their chances and ranges are compared. Both count the same.
3. **Decide.** After 20 trading days with results, new models that were worse are refused, and the next ones learn in the next month. If they did at least as well, the bell tells you, and the page Contest shows the numbers with two buttons: use the new ones, or keep the old ones. Nothing changes without your click.

Twenty days are few: they find models that are broken or clearly worse, and do not prove that the new ones are better. That is why the page also says how often chance alone gives such a difference. Earlier predictions never change, and keep the number of the models that made them. In the Contest, models with the same facts count together.

**Does it help to learn from IC Markets?** Tested on 2025 and 2026, with models that knew only the years before: the direction was neither better nor worse than chance explains, and the ranges were the same or up to 1 % better. So the reason is that the models learn from the prices on which they are asked, and not a proven gain. The tests from the past on the page still learn from the older history only.

## Where the models are kept

In the database, table `study_versions`: one row for each set of models, with the day until which it learned, the facts it knows and the models themselves, packed as text (about 7 MB for all). Text and not pickle, because a pickle file can run a program when it is opened.

| | Has the code | Has the models |
| --- | --- | --- |
| GitHub | Yes | No. The repository is public, and the models come from Yahoo's data |
| Backup of the app (this computer and the cloud folder) | No | Yes, with all predictions, results and notes |

With the code from GitHub and one backup, everything is back. Even without a backup the models could learn again from Yahoo in about 15 minutes, but the live predictions and their results could not be made again. They are the valuable part.
