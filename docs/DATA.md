# The data and its limits

Where each number in Macro Terminal comes from, and what it cannot do.

## Price data and its limits

| | IC Markets | Yahoo Finance |
| --- | --- | --- |
| Instruments | Everything in the watchlist except the US 10-year yield | US 10-year yield, and the history of DXY |
| Live price | Within about 0.1 second, bid and ask | About 10 minutes late, one price, asked every minute |
| 1-minute history | The newest 100,000 candles (about 3 months) | The last 30 days |
| 5 to 30 minutes | 100,000 candles each, but nothing before 20 March 2023 | The last 60 days |
| 1 and 4 hours | From 20 March 2023 | The last 2 years |
| Daily and weekly | From 20 March 2023 | All there is |

- The first load takes an hour or more, because MT5 downloads old years slowly. Live prices can pause for up to a minute at a time while it does. Loading can be paused in the app, and continues where it stopped.
- Older history that came from other sources stays in rows of its own, and charts continue with it where IC Markets begins. A line marks the place: MetaQuotes for the first 13 instruments (such as `GOLD.MQ`, from 2004), and before that daily and weekly candles from Yahoo (such as `US100.YAHOO`, from 1985). A new installation loads the ones from Yahoo, but not those from MetaQuotes. Two sources are never mixed in one series. Prices can jump at that line, most of all for oil and gas, where the older ones are futures.
- Some of those MetaQuotes candles have wrong times: silver is an hour late in the weeks between the American and European clock changes, and US100 and US500 from October 2024 to January 2025.
- Brent and WTI are the broker's spot prices (`XBRUSD`, `XTIUSD`). They can differ by a few dollars from the futures that other sites show.
- The live DXY is calculated from six currency pairs with the official ICE formula. IC Markets does not have the US 10-year yield, only the bond price.
- The instrument on screen loads first. A new one shows its newest candles within seconds to a minute, and older ones follow in the background.
- Removing an instrument from the watchlist keeps its candles. Adding it again continues from there.
- Holidays are the US ones, so shares and indices from other countries can show their own holidays as gaps.
- Data already stored is kept, so short timeframes grow longer than these limits while the app is used. If the app stays closed for longer than a limit, the time in between cannot be loaded any more.
- 2m and 3m candles are calculated from the 1-minute ones, 10m from 5m, 2h, 6h and 12h from 1h, and monthly candles from the daily ones.
- MT5 days start at midnight on the broker's clock, which for IC Markets is always 17:00 in New York.
- MT5 volume counts price changes, not traded contracts. Yahoo counts contracts, or shares for an index, so on a chart each source's volume has its own scale. DXY and the US 10-year yield have no volume.

## News and its limits

- Free sources are minutes behind paid terminals. Central banks are asked every 30 seconds to 5 minutes, most others every 1 to 5 minutes, and Google News about each instrument every few minutes.
- The full text comes with the feeds of investingLive, Benzinga, BeInCrypto, Cryptonews and Bitcoin Magazine. For the others the app reads the page of the article, one at a time for each website and only where its robots.txt allows it. Websites that refuse are left alone for a day.
- Yahoo Finance, Reuters, Bloomberg, Seeking Alpha, The Motley Fool and some others forbid programs or need a subscription, so they are never opened. Google News hides its links: articles are looked up by their headline in the lists that websites publish for programs, which finds about a quarter. The rest uses the text of the same story on another website, or stays "Headline only".
- The instruments come from rules about words in the headline and the text, so some are wrong.
- Finnhub and Marketaux need their free API key. The others need none. Any source can be switched off in the News screen.
- Crypto news is stored even while no coin is in the watchlist. The last 30 days are loaded once: from the sites that offer older pages, and from Google News up to 100 headlines a day.
- Sentiment and "urgent" come from Gemini Decision 2, a free AI model of Google AI Studio that needs your free API key. While it is not available, Jev takes over, a model that OpenCode Zen offers free for a limited time, with a key of its own. The headline, up to 12,000 letters of the text and the instruments are sent there. Both can be wrong. New items about the watchlist go first, and then the stored ones. Without a key there is no sentiment, and "urgent" comes from rules about words. It can be switched off under "Sources" in the News screen.
- "News itself" comes from [FinBERT](https://huggingface.co/ProsusAI/finbert), which runs on this computer and sends nothing out. It reads only the headline and judges the event, not a price: an attack on oil tankers is very bad, and the oil price may still rise. The sentence beside it is made by fixed rules from both numbers. Its files are loaded once from Hugging Face, always the same version, and are not a part of this project: their licence (CC BY-NC-SA 4.0) does not allow business use.
- The comments come from other free models of Google, with the same key, and each one names its model. Only news with a clear effect on the watchlist gets one, new items first, then slowly those of the last 2 days. Older ones are explained when they are opened. Websites with the same story share a comment. They read the whole article, from the database or from its link. Where there is no text, the comment is marked "Only the headline was read". Google may use what is sent to its free models to improve its products. Ratings and comments are kept in the database, so each item is asked about only once. They can be switched off under "Sources" too.
- "Translate to" sends the headline and text of that item to Google, only when it is clicked.
- News is collected while the app is running, also when its window is hidden. What was published while it was off is looked for at the next start, for up to 30 days: about each instrument in Google News (up to 100 headlines for three instruments a day), in the older pages of the crypto sites, and in Finnhub for American companies. The other feeds list only their newest items, so some of it is not found.

## Calendar, macro data and their limits

- The calendar comes from MetaTrader 5. Python cannot read it there, so a small service in `backend/macro_terminal/mql5` writes it into text files. It has to be compiled and added once in MetaTrader, needs no "Algo Trading", and has no trading function. Forex Factory, FRED and the American Treasury fill what is missing there.
- Reactions of prices are measured with the app's own candles, for most instruments since March 2023. That is 30 to 45 results of a monthly figure, so some of what they show can be luck. The app says so where it is likely.
- The key figures come from FRED, which needs its free API key, the Fed futures from Yahoo Finance, and the positions of big traders from the CFTC.
- A volume profile spreads the volume of short candles evenly over their prices, and its delta is an estimate, because no source here tells at which price or by whom was traded.
- Reports are written by free models of Google AI Studio from numbers of this app. Strong models allow about 20 requests a day, and can be busy, so a report may wait. Models can be wrong. Numbers that are not in the data are marked, but a wrong meaning is not found.
- Reports about the economy are kept in the database. Explanations of a single figure or result are gone when the app closes.

## Signals and paper accounts

- The Opening Range Breakout (ORB) is checked with every finished 5-minute candle of IC Markets, while the app and MetaTrader 5 are open. These candles are kept apart from those of the charts, and are loaded from the day of the first signal, also for an instrument that is added later.
- For shares it uses the symbols that trade around the clock, such as `NVDA.NAS-24`, because only those have a candle at 09:30. Their nights are left out: signals, stops and values of shares use only prices from 09:30 to 16:00 in New York, or until 13:00 on short days. At night the spread is often 50 times wider, and single quotes ended trades. The end of the day closes a share only when it has reached 1R, and when its last candle is missing, the last known price of the day counts. One without any exit so far is kept over the night, and can open far beyond its emergency stop on the next morning.
- The first candle of a share at 09:30 can begin with an old quote from before the opening. On about 1 of 6 days the box was then wrong by more than a fifth of its height. So the box and the 09:30 candle of shares come from the exchange, by way of Yahoo, one minute after the box ends (`openings.py`, `trade_openings`). All later candles, and so entries and exits, are those of IC Markets. When Yahoo does not answer, signals of shares wait for it and can come too late to be traded. Charts of other providers can still differ a little: some show only a part of all trades.
- It looks at 121 American shares: 98 of the Nasdaq 100, and 23 others. IC Markets does not offer FER, GOOGL and HONA around the clock. The list is that of 31 December 2026, and does not follow the index by itself.
- The Signals screen counts every signal in its win rates and averages, also those that no account traded. "Skipped" means that an account left it out, mostly because of its limit for all open trades.
- The Dashboard beside it counts the same signals in groups, with R after the spread and before commission. Its sum is that of all signals with the same risk, which no single account could hold at once.
- The grid of sessions and instruments on the Dashboard adds up the stored trades themselves (`signals`, `backtest_trades`). The time of each instrument is cut in the middle, the same for all its sessions. A box is marked when it is above zero in both halves, with at least 20 trading days and 20 closed trades in each half, and as too clear for luck when its average day is also 3 usual errors above zero. With about 45 boxes, one or two are beyond 2 by luck alone. Its deepest fall is measured by day, or by week for more than 120 days, so it is a little smaller than that by trade.
- When the computer was off, or the instrument was added afterwards, a signal is shown as "Missed" and is not traded. Open trades are not lost: whether they reached the stop, 1R or 1.5R is worked out from the candles afterwards.
- A trade is checked with whole 5-minute candles. 1R and 1.5R are reached by a touch. Every stop works by close: the middle of the box, the entry after 1R, and the one at 3 ATR. Only a candle that closes at the stop or beyond it ends the trade, at the price of that close, so a loss is about 1.2R on average. An emergency stop limits it: a touch of 1.5R against the trade, on the price of the chart, ends it at once, before 1R is looked at in the same candle. When the price opens beyond it, as shares can in the morning, the trade is closed at that open, and the loss can be many times the risk. A real broker can hold the emergency stop, but not the others: somebody, or a program, has to close the trade after the candle.
- At 1R a half of a trade is closed, and the stop of the rest goes to the entry. There only a candle that closes at the entry or beyond it ends the rest, at the price of that close, and a touch does not. Such a trade counts as won, with +0.5R or a little less. When that close is at the middle of the box or beyond it, the rest takes all that the first half earned, and the trade does not count as won.
- From 1.5R on the rest has no target. After every candle a stop follows the best price at a distance of three times the average range of the last 14 candles (3 ATR), until the session ends. Only a candle that closes beyond it ends the trade, so the end can also be below 1R. What counts is the price of the chart, also for a sell, and where the stop was before that candle. The entry stays a stop too, in the same way. If 1.5R comes only after the session, the rest is followed until the end of the next one. Shares are closed at the end of the session in which they reach 1R.
- The same breakout is also traded in two other sessions: gold in the Asian one, and US100, US500, gold, silver, WTI and Brent in that of London. Ten currency pairs are traded in all three sessions, on the paper account "Forex". On older prices London lost about 0.06R for each trade after costs.
- Prices include the spread. Overnight costs use the yearly rates of IC Markets of December 2026, which can change. Dividends are left out.
- MetaTrader 5 stores a spread of 0 in most candles of EURUSD, AUDUSD and USDCHF. For these the average spread of its ticks is used, read on 2 January 2027 (`trade_markets.usual_spread`).
- The account "Forex" has no commission. Spreads as small as those of these pairs, such as 0.06 pips for EURUSD, usually belong to an account with a commission of about 7 dollars a lot. That would cost about 0.14R for each trade, because the stops are close.
- Older prices of currency pairs are those of FXCM from 2012 to August 2025, without CHFJPY, and those of IC Markets after that. They are tested apart, and with the spread of IC Markets. ORB lost 0.064R for each of 330,672 trades in the first time, and 0.016R for each of 36,206 in the second.
- The page "Review" lists finished trades that deserve a second look. "By a hair" means that the trade would have ended more than 0.5R differently with its stops or targets 2% of the risk nearer or further. Other reasons are an entry less than 2% of the risk outside the box, the emergency stop and a target in the same candle, missing candles, a loss of more than 2R or a win of more than 10R, and a spread of more than a quarter of the risk. A review changes no result.
- The strategy is not proven. On older prices its results were close to zero after costs for the first 35 shares, which were chosen because they cost the least to trade. 78 other shares of the Nasdaq 100 lost about 0.06R for each of about 92,000 trades. The last 8 exist only as symbols that trade around the clock, so their test begins in June 2026 or later, and says little.
- The backtest uses the code of the live signals from the first candle to the result, and has to be run again when the rules change (`research/orb/backtest.py`). A test fails when that was forgotten.
- The results on older prices are in the database: the sums that the screens show in `backtest_results`, and every single trade with its entry, exit, times and R in `backtest_trades`. The app brings the sums with it and stores them by itself. The trades are only on the laptop that ran the backtest, and `research/orb/store.py` stores them. Live signals are in `signals`, and what the accounts did with them in `paper_trades`. After a change of the rules all of these are worked out again.
- The text of the strategy is in `strategy_lines`, with the time in UTC at which each line was added or replaced. The page shows that time in the timezone of the settings and marks the lines of the last change. A new rule is a new migration that changes the text too.

## Predictions and their limits

The full description is in [How the predictions work](MODELS.md).

- They are an experiment, and not investment advice. In the tests since 2013, no model found the direction more often than the rule "always the usual direction". The likely range was right in about 8 of 10 cases, as it should be.
- The models are a logistic regression, LightGBM, and LightGBM that also sees what the logistic regression says. They learn on this computer from daily prices of Yahoo Finance since 2007, and from the dates of big reports. The indices are predicted from data of their home countries. The yields come from the Riksbank, which also publishes those of other countries, the ECB and the Bank of Canada, and two fear indices from STOXX. Some countries have no free source for some of it, and the screen says so. The first learning and the tests of past years run once in the background, with a low priority.
- An index is predicted from the close of its home exchange. At a broker its price goes on moving after that, so its price there can already be somewhere else.
- Prices of many companies that left the Nasdaq 100 are not available any more, so the tests look a little better than they should.
- News, sentiment and company figures are saved with each prediction, but not used: the app has too little of their past to learn from.
- A prediction needs the computer between the close and the next opening. The app makes it as soon as it runs, or marks the day as missed. The prices of a missed day are loaded all the same.
