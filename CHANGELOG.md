# Changelog

Versions follow [Semantic Versioning](https://semver.org). Each release that adds features raises the minor version; fixes raise the patch version.

## [Unreleased]

### Added

- "Which session suits which instrument?" on the Dashboard: a grid of all instruments in the three sessions, live or on older prices, with trades, R earned, R lost, net R, average and win rate. A click on a box shows its curve, both halves of its time, buys and sells. "What if" leaves out boxes and shows how the results would change. "Honest check" chooses sessions on the first half of the time and shows how they did in the second. It reads the stored trades, so it renews itself.
- Every version of the ORB rules with its results on older prices, in the database and on the page "ORB strategy": 10 versions since 30 December 2026, by session, with trades, win rate and average. A new rule adds a version and does not replace the older ones any more. The view `strategy_history` has them by instrument, session and side, to read and to export.
- Missed predictions are made later, marked "Made later": only from what was known at the close of that day, and by the models that were in use then. They count in the Contest, which says how many they are.
- New models learn every month, also from the newest days, and those for gold, silver, oil and gas also from the prices of IC Markets. They are compared with the old ones for 20 trading days that neither had seen. If they did at least as well, the bell tells you, and you choose on the page Contest.

### Changed

- The end of the day closes a share only when it has reached 1R, where a half was closed. One without any exit so far is kept over the night, until a stop ends it, or the end of the day on which it reaches 1R. All signals of shares and all paper trades were worked out again. On older prices 52.2% of the trades of shares won instead of 49.5%, and the average stayed the same (-0.052R), but 2,145 of 112,588 lost more than 2R instead of 2, and the worst one 22.6R, because a share can open far beyond every stop.
- The logic of the ORB signals and trades is only in the Rust engine now. The same logic in Python, which was there to compare it with, is gone. Both gave the same trades until the last comparison.

### Fixed

- Gold, silver, oil and gas were marked as missed after the last day before a holiday, and got no prediction, although the next session had not begun. The app recognized a holiday only by newer prices, which IC Markets does not have then. It knows Christmas, New Year and Good Friday now, and a day that was wrongly marked as missed gets its prediction while there is still time.
- A day on which a market closed early, as Brent did on 31 December, counted as finished only when the next session had begun. It counts now as soon as IC Markets was asked again after the end of the day.
- The Review page opens on "All" when nothing is left to check, and shows reviewed trades that a later rule keeps open as "Open again", with the note. Both seemed to be lost before. The buttons to older signals are above the list too.

## [0.7.0] - 2027-01-02

### Added

- The ORB engine: the rules of ORB in Rust, for the live signals and for the tests on older prices. It gives exactly the same trades as the Python code, compared on 496,223 of them, which stays as the reference, and works out the rules about 200 times faster. Docker builds it, so nothing has to be installed.
- A page "Review" under Signals: finished trades that the engine doubts, live and on older prices, with the reason. Each can be marked as right or wrong, with a note, and comes back when a new rule changes its result.
- The Dashboard shows the three sessions live and on older prices side by side, with the shares of New York apart from the indices, metals and oil.
- Results on older prices for the 8 shares that had none, for a shorter time.
- ORB on ten currency pairs (EURUSD, GBPUSD, AUDUSD, USDCHF, USDCAD, EURJPY, GBPJPY, AUDJPY, CHFJPY, CADJPY) in the Asian, London and New York sessions, and a paper account "Forex" for them, without a commission and without a limit for all open trades. Profits in yen, francs and Canadian dollars are converted.
- A switch between "Live" and "Backtest" on the Dashboard: the same charts for the trades on older prices, for all instruments, with Forex as a group of its own. On 367,000 trades since 2012, ORB lost about 0.06R a trade on currency pairs, and 0.02R on those since September 2025, before any commission.
- Results on older prices are stored in the database, with every single trade, so that reports can use them.
- The page "ORB strategy" shows when the rules were changed last, in your timezone and in UTC, marks what was added, and crosses out what it replaced. The text of the rules is stored in the database.

### Changed

- The Sentiment screen is a part of News now, because both listed the same items. An opened item shows what the price did since the news, beside what was expected, and the list marks with ✓ or ✗ whether it went that way. Above the watchlist is the mood of 24 hours, and a switch shows only news after which the price went the other way. A market that has not traded since the news says "market closed" and no longer "+0.00%". `/sentiment` and the command `SENT` open News.
- Shares are never kept over a night: what is still open is closed at 16:00 in New York, or at 13:00 on short days. Before, a share could open on the next morning far beyond its emergency stop, as FANG did with -3.34R. All signals of shares and all paper trades were worked out again. On older prices the worst trade of a share lost 2.2R instead of 22.6R, and the average went from -0.054R to -0.052R, but 49.5% of them won instead of 51.3%. "Only 1R" is called "Below 1.5R" now, because a share can also end the day with a smaller profit.
- Every stop of ORB works by close now: the middle of the box, and breakeven after 1R, as the one at 3 ATR did before. Only a 5-minute candle that closes at the stop or beyond it ends a trade, at the price of that close. A touch had ended it before. This holds for all instruments and sessions. All signals, paper trades and results on older prices were worked out again. On older prices the win rate rose by about 6 points, but the average of all trades fell by 0.01R, because a loss is usually more than 1R now.
- An emergency stop limits these losses: a touch of 1.5R against a trade ends it at once. It has a dotted line on the chart of a signal. The database keeps why every trade ended: stop, emergency exit, breakeven, 3 ATR stop, end of the session or share split. The chart marks that place, and the details of the trade say it in words. On older prices it made the average of all trades a little better (-0.057R and not -0.060R), but that of shares a little worse. A jump of the price, as over a night, can still cost more.
- Shares are only followed while the American share market is open, 09:30 to 16:00 in New York, and until 13:00 on short days. Quotes of the night with a very wide spread had stopped trades at prices that no exchange had. All signals and paper trades of shares were worked out again.
- The box and the first candle of a share come from the exchange now, by way of Yahoo. At IC Markets that candle can begin with an old quote, which made boxes too high on about 1 of 6 days, delayed or hid signals, and ended trades at wrong prices. All signals and paper trades of shares were worked out again.
- From 1.5R on only the stop that follows the price at 3 ATR ends a trade, and no longer a touch of 1R. A trade that reaches 1.5R on a later day is followed until that session ends, instead of being closed at 1.5R. Both hold for all instruments and sessions. All signals and paper trades were worked out again. On older prices gold in Asia got better by 0.02R, and the rest stayed about the same.
- The stop at 3 ATR is compared with the prices of the chart. A sell was ended by a close of the price to buy, which the chart does not show, and a candle could be ended by a stop that it had moved itself. All signals and paper trades were worked out again. Results on older prices stayed the same within 0.002R.
- An open trade past 1.5R is called "Following", because its stop follows the price.

### Fixed

- The results of ORB on older prices come from the code of the live signals now. Before, entries at 15:50 in New York were missing, a trade that ran until the end of the session was closed on the next morning, and the prices of CMCSA had a wrong scale. Asia and London did not change.
- A page that was opened in a new tab behind the others showed grey bars for up to 15 seconds after a look at it, and "Review" for up to a minute. It loads at once now, also behind other tabs, and what is too old is renewed as soon as the tab is seen. This holds for the signals, the Dashboard, Review, the paper accounts and the page of an instrument.
- The start screen no longer appears for a moment in every new tab when the app runs already, and the pages of Signals and Paper no longer ask twice for the same.
- "Review" on older prices opens in about 0.4 seconds instead of 2.7.

## [0.6.0] - 2026-12-31

### Added

- A Signals screen: every signal of the first technical strategy, Opening Range Breakout (ORB), on US100, US500, gold, silver, WTI, Brent and 121 American shares, among them 98 of the Nasdaq 100. Each opens on a chart with its box, entry, stop and target. A page explains the exact rules, and shows live results beside those on older prices. The strategy is not proven: on older prices it ended close to zero after costs, and clearly below zero on most shares of the Nasdaq 100.
- Signals that a paper account skipped are marked "Skipped" in the list, with the reason, and can be filtered. They count in the win rates and averages like all others. The page also shows the average result of a trade, and how the skipped ones did.
- A Dashboard beside the signals, with all results of ORB in charts: signals and R of every instrument, the three sessions compared, who earned and lost the most, all results added up, and what side, time, entry, size of the box and holding time change. Every chart shows its figures under the mouse or with the arrow keys, and can be filtered by time, session, side and kind of instrument.
- A Paper screen: as many accounts with play money as you like, each with its own instruments, currency, size, risk, commission, slippage and overnight costs. They trade new signals by themselves with the live prices of IC Markets, and nothing is ever sent to a broker. Each account shows balance and equity, the deepest fall, results by month, instrument, side, weekday and hour, and every trade, open or closed, on its chart. The prices of open trades flash green and red as they move. Two accounts are already there: "Six markets" trades all three sessions, and "Shares" 35 American shares in New York.
- At 1R a half of a trade is closed, and the stop of the rest goes to the entry. A trade that reached 1R counts as won. At 1.5R the stop goes to 1R, where a touch ends the trade. A second stop follows the price at a distance of 3 ATR until the session ends, and only a candle that closes beyond it ends the trade. Older signals and paper trades were worked out again by this rule. On older prices it raises the win rate from about 42% to 50%, but not the average result.
- ORB is traded in three sessions, each with a box of its own: gold in Asia, six markets in London, and all 127 instruments in New York. Every signal and trade shows its session, the list can be filtered by it, and the win rate is shown for each session and for all of ORB. On older prices gold in Asia did best among many versions, which can be luck, and London lost about 0.05R for each trade after costs. Both are tests on new prices.
- A signal opens on the chart of its whole day, with the boxes and the other trades of all sessions. Below it is every trade of that instrument, the newest first.
- An (i) button on both screens explains everything about signals and paper accounts.
- New signals are in the bell, without a sound.
- A Sentiment screen: how good or bad each news item is, what the price did after it, and the good and bad stories of 24 hours for each instrument. A switch shows only news after which the price went the other way.
- A "Chart interval" menu for the timeframes, with a search and favourites that stay above the chart. New are 45m, 3h, 3M, 6M and 12M.
- A Charts screen in the menu. It opens with Nvidia the first time, and after that with your last tabs. They are the same as in the chart window. What is typed into the bar at the top opens there as a chart.
- A click on the logo opens the home page.
- "What the news means": an opened news item shows how good or bad the event itself is, what each price may do, and both in one sentence, such as "Bad news, but the price may rise". In English or Urdu. The mouse on a sentiment arrow shows the same sentence.
- FinBERT, a free model for financial news, reads the headlines on this computer, new ones and those of the last 30 days. It needs no key. Its 438 MB are loaded once.
- The chart of a prediction goes on until now, and its newest candle moves with the live price when the instrument is in the watchlist. The ranges of all earlier predictions stay as dashed lines, with a green or red mark for each: did the price stay inside? A click on a day shows what was said, what came, or how it stands now.
- Predictions of gold, silver, WTI, Brent and natural gas, as a trial. The models learned from the older history since 2006, and predict from the prices of IC Markets at 17:00 in New York. They can be made until 08:00 UTC, and the page shows how long after the close it was. The range works better than a simple one, the direction is not proven.
- The app keeps the weather of 12 large American cities, because heating and cooling move natural gas: temperatures since 2006, forecasts since 2021, and twice a day the new forecasts of GFS and ECMWF. Weather data by Open-Meteo.com.

### Changed

- The README roadmap is final for this version. The work still to be done (instrument page, further signals and risk, article capture, more indicators and drawings, prediction models and their renewal) is listed under "Planned for Future".
- A chart always opens with daily candles, instead of the timeframe the instrument was seen in the last time. Open tabs and saved layouts keep theirs.
- The header of an instrument lists all important events of today for its own currencies, of high and medium importance, instead of one last and one next event. When a currency has nothing left today, its next event is shown. EURUSD shows EUR and USD, UK100 shows GBP, and DE40 shows Germany and the euro area. Indices and shares outside the US show only the American events of high importance.
- The indices are predicted from data of their own country: its market, branches, fear index, yields, bonds, currency, and the dates of its central bank, jobs and inflation, with a small group of American facts beside them. In the tests since 2013, the chances of both LightGBM models are clearly better than before, and those of Logistic the same. No model beats the usual direction.
- Older predictions of indices outside the US say that they were made from American data. The models compete anew.

### Fixed

- Shares outside the US, such as FER.MAD, and the indices MidDE50, TecDE30, SE30, NOR25 and SA40 are no longer taken for American ones: they have the events and holidays of their own country.
- Yahoo repeats the last close as the opening price of some indices, such as UK100. The models no longer take it for a real opening.

## [0.5.3] - 2026-12-27

Three models now predict the shares of the Nasdaq 100 and 21 stock indices for 1 to 3 trading days, on a page of their own and as triangles on the charts. It is a trial to look at, not something to trade on: in the tests, no model beat the simple rule "the usual direction".

### Added

- A Predictions screen, as a trial and without advice. After each market closes, three models say where the shares of the Nasdaq 100 and 21 stock indices may be after 1, 2 and 3 trading days: a likely range, the chance to rise, and for shares the chance to beat the Nasdaq 100. In the tests on past years, no model found the direction more often than the simple rule "the usual direction", and the page says so.
- Every prediction is kept with all numbers that the models saw, and can never be changed. When the computer was off until the next session began, it is marked as missed and not written afterwards.
- For each prediction: the strongest reasons in English or Urdu, the chart with the likely range and what came, how similar earlier ones ended, and a note of your own.
- A contest between the models. Only live predictions count, and nobody wins before 60 trading days, or when the lead can be luck.
- Tests of every year since 2013, each by models that learned only from the years before it. The predictions of 2025 and 2026 can be opened one by one.
- The predictions on the charts, as a trial: a green triangle for Buy, a red one for Sell and a grey dot for Hold, for the model and the days that you choose. Live ones are filled, tests are outlines. Point at one for the score, the chance and the main reason of each model, and for what really came.

### Changed

- The daily prices of each index are read soon after its own market closes, instead of all after New York.
- The card of an instrument names the low and the high of 52 weeks, and says how far the price is from each.
- A new README with a picture of each screen. The limits of the data moved to [docs/DATA.md](docs/DATA.md), and [docs/MODELS.md](docs/MODELS.md) describes the prediction models in full.

### Fixed

- The card of an instrument closed before the mouse could reach "Click for more". It stays now while the mouse is in it, and has a button that opens the page.

## [0.5.2] - 2026-12-26

The app is now a web page that runs in Docker on your own computer, with a new soft look, and a backup that can be downloaded and brought back with a button.

**Coming from the desktop app:** switch off its start with Windows, then double-click "Start Macro Terminal". It uses the same database, so everything is there. Only charts that were open, with their indicators, have to be opened again; saved layouts and drawings stay. Never run both at once. The desktop app is not developed any further.

### Added

- The app as a web page: it runs in Docker, at http://localhost:8420, and only this computer can open it. "Start Macro Terminal" opens a small window on Windows that sets everything up the first time, and connects the app to MetaTrader 5 and to the keys in Windows Credential Manager. The broker login never leaves Windows.
- An address for each screen, such as `/chart/GOLD` and `/instrument/GOLD`, so that Back, bookmarks and links work.
- "Download a new backup": one checked file with everything, also the open charts and their indicators.
- "Bring back a backup": the file is loaded and counted beside the present data, which is kept until you delete it.
- News of days on which the app was off, or the laptop slept, is looked for at the next start.
- A [set-up guide](docs/SET-UP.md) for a new computer.
- A bell with all alerts of the last 90 days, also those that came while no page was open. New ones are shown by the browser, or in the corner of the page if the browser may not.
- A narrow menu on the left with an icon and a name for each screen, instead of the tabs at the top.
- A Movement setting with Off, Calm and Lively. Windows' own "show animations: off" is followed.
- A start screen with the progress in one sentence, today's events, the price of gold, the most important news and a quote about investing from Wikiquote with its source. The full checklist opens with "Details".
- A photo behind the start screen from Unsplash, once you enter a free key of your own in Settings.
- In the desktop app, a "Saving your work" screen on Quit. It never keeps the app open longer than a few seconds. Closing the window with X fades it out, and the app goes on beside the clock.
- A "Welcome back" card after 4 hours or more away: what moved most, urgent news and today's coming events.
- The trading sessions of Sydney, Tokyo, London and New York above the chosen instrument.
- Focus mode (Ctrl+Shift+F): only the screen or the charts.
- Shapes of what is coming while something loads.
- Daily prices for the coming predictions: every share of the Nasdaq 100 since 2007, also those that left the index, 21 stock indices, and what moves them, such as yields, the dollar and expected volatility. They are kept apart from the charts and updated each evening by a task of its own.

### Changed

- Softer colours, rounded panels and soft shadows on every screen, and the Inter font.
- Blue is the new accent. Amber, orange and green stay in Settings.
- The app's icon is blue.
- Charts open faster: the database looks only at the years it needs, and not at every quarter since 1970.

### Fixed

- The app waits while Docker Desktop updates itself. It opened Docker too early before, and then Docker did not start any more.
- An article whose website names an unknown text encoding is read. Before, the app tried it again without end.
- Quit closes MetaTrader 5 for good. When it was slow to close, the app could connect meanwhile and so open it again.
- New candles are saved again after MetaTrader 5 restarts by itself. Before, only live prices came back, and candles stayed behind until the app was restarted.

## [0.5.1] - 2026-12-26

News is read in full and rated from the whole article, and each instrument has a first page of its own.

### Added

- News, All news: every instrument of IC Markets that a headline names, in grey when it is not in the watchlist, with a + to add it. News about no instrument is marked "General", and a list of kinds (shares, metals, currencies and others) can hide or show it.
- "Most talked about": instruments outside the watchlist with at least twice their usual news today.
- The number of new headlines on each tab of the news.
- The same story from several websites is shown once, with the others in its details.
- An alert for very important news that is not about the watchlist, with its own switch in Settings.
- Whole articles: the app reads the page of each news item where the website lets programs do that, with its author and publisher. Many articles behind links of Google News are found too. Other news uses the text of the same story on another website, or is marked "Headline only".
- Names of instruments are underlined with dots in the news. Pointing at one shows its price, day, sentiment and next earnings, and a click opens its page.
- A first page for each instrument of IC Markets: daily chart, figures of the company, sentiment of the last 30 days, coming events and its news. Those outside the watchlist are read from MetaTrader 5 without storing them, and can be added with a click.
- Key numbers of an article above its text, and how often the ratings of a website and an author were right.
- Save for later, with a note of your own, and filters for saved news and news with its full text.
- Settings, System and backup: the folder of the backups with its files, a button that opens it, "Back up now", and a notification when the weekly backup is ready to be copied to a cloud by hand.

### Changed

- The Watchlist tab of the news shows only news about its instruments. "Also what moves them" adds the rest, such as a decision of the Fed for gold.
- The Crypto tab shows all crypto news, with the symbols of the coins that IC Markets has.
- News outside the watchlist gets a comment by an AI model only when it is opened.
- Price tables, live charts and betting pages no longer count as news.
- Sentiment and comments use the whole article instead of its headline. New news waits up to a minute for its text; urgent news is rated at once and again with the text. The last 30 days are read and rated again in the background.
- The Log no longer counts your web browser as a part of the app.

### Fixed

- Summaries in which a heading and the first sentence were joined, such as "Key TakeawaysAnthropic".

## [0.5.0] - 2026-12-26

The economic calendar, macro data, reports by AI models, and more tools on the charts.

### Added

- Calendar: releases, speeches, auctions and holidays of nine currencies, the newest day on top, with actual, forecast and previous. Each event has an explanation in Urdu (English with a click), its last results as a chart, and how the prices of the watchlist moved after them.
- The events of the day as lines in the header of Markets, and marks for important events on the charts.
- Windows notifications 15 minutes before an important event, with its result, and each morning at 8:00 with what the day brings. Others tell of a jump in the chances of the Fed, big traders at an extreme, and stress in the markets.
- Macro: about 40 key figures with their history, the chances of the next Fed decisions from futures, the positions of big traders (COT report), nine countries side by side, and how markets move together, react to American figures and behaved in each month of the year.
- Reports by strong AI models: a long one about the economy and the instruments you choose, which is kept, and "Explain this" for the COT report, the Fed, each figure and each result, with a box for your questions. Urdu, or English with a click. Numbers that are not in the data are marked.
- Anchored VWAP, fixed range volume profile and daily volume profile on the charts, with delta, value area, point of control and many settings.
- Drawings have a settings bar and a window with colours, lines, coordinates and timeframes. They are saved in the database, and looks can be saved as templates.
- Settings, AI models: which model does which job (first, second and third), how much of each free limit is used today, and whether the ratings of the news were right against the prices.
- The name of the model below each comment, explanation, report and answer.
- Top news gets a second, better comment by a strong model.

### Changed

- All requests to AI models go through one queue that stays below their limits a minute and a day. Clicks go first, then new news, then old news.
- A report for which no strong model is free waits by itself, also through a restart, and Windows says when it is ready. A small model can write it at once instead.
- Several websites with the same story get one comment.
- News older than two days is explained when it is opened, and not by itself any more.

## [0.4.2] - 2026-12-25

The app starts, repairs and backs up everything by itself.

### Added

- The app starts everything it needs: Docker, the database and MetaTrader 5. A checklist shows each step, and what to do if one fails.
- It checks its own Python packages at the start, installs what is missing, and starts its backend again if it stops.
- It goes on beside the clock when its window is closed, and starts with Windows (this can be switched off).
- Settings, Tasks: all background tasks with progress, speed, time left, pause and "Run now", with numbers per day and problems for the last 7 days. The bar at the bottom shows what is going on.
- A full backup every Sunday, on this laptop and in Google Drive, OneDrive or Dropbox, and a command that brings it back into a new database. The last two are kept. One more copy is made before a new version changes the database.
- A closed market says why, such as "Closed for Christmas", and when it opens, beside the instrument and in the bar at the bottom.
- A log in the database, with its own tab in Settings: starts and ends, errors, background tasks, actions, and the use of processor and memory. "Copy a report" makes a text to send with a question. Keys, passwords and account numbers are never in it.
- Tasks shows how far each instrument of the watchlist is, and can load one first. The search shows what is loaded already.
- "Update now" takes a newer release from GitHub and builds it. If that fails, everything stays as it was. Missing program files are brought back by themselves.
- Older candles are no longer loaded when less than 20 GB is free on the laptop.
- A Windows notification when a task has stopped for long.
- A daily copy of the company figures of each share in the watchlist, such as ratios, analysts and earnings estimates, from Finnhub. Nothing shows them yet: they are the history that later phases need.
- A daily look for newer versions. They are only shown, never installed by themselves.

### Changed

- The instruments of a news item show their live price and the change of today in points and percent, and not only in percent.
- Settings has tabs.
- News without a clear effect has a grey dash, and news that is not rated yet has dots. Before, both had nothing.
- News about an instrument that was just added is rated and explained first.
- The X hides the window. "Quit", beside the clock, ends the app and closes what it started.

## [0.4.1] - 2026-12-25

Comments from the whole article, and six more news sources.

### Added

- News from Nasdaq, 24/7 Wall St., FXEmpire, Action Forex, Mining.com and Rigzone, with direct links. That makes 32 sources.

### Changed

- The comments are written after reading the whole article, and not only the headline and the start of the text. The tooltip says so, and marks a comment when the article could not be opened. Comments that were stored are written again.
- The news window uses its full width, and the letters of the article grow with it.

## [0.4.0] - 2026-12-25

News: from 26 sources, with its sentiment for every instrument, comments in Urdu and Windows notifications.

### Added

- News from 26 sources: six central banks, the SEC and the CFTC, investingLive, Investing.com, Seeking Alpha, Benzinga, FXStreet, OilPrice.com, the EIA, Finnhub, Marketaux, Google News and eight about crypto. New items appear by themselves, on top.
- The News screen: the headlines, and beside them the item that was clicked, with its instruments and their change today. It can show the watchlist, everything, one instrument, one source or only urgent news, and search the headlines.
- Each item is stored once, with the best text that any source gave, and is tagged with the instruments it is about.
- Crypto news from Cointelegraph, The Block, Decrypt, BeInCrypto, CryptoSlate, Bitcoin.com News, Cryptonews and Bitcoin Magazine, and also from Finnhub (with CoinDesk), Investing.com and Google News. It is kept while no coin is in the watchlist, and has its own filter. The last 30 days are loaded once, in the background.
- The ten newest items about an instrument, below its prices. A click opens them in a window of their own.
- News finds an instrument by the names newspapers use, whatever its symbol is: Google for `GOOG.NAS`, oil for `WTI_H7`, DAX for `DE40`. The names are shown below the news of the instrument, and more can be added there.
- News about American shares also comes by their ticker, from Finnhub.
- News on the charts: a mark at the newest candle opens the latest updates, and dots below older candles show the news of that time. The "News" button hides them.
- Sentiment: a free AI model of Google AI Studio rates what each item means for each of its instruments, from −1 to +1, and a second one at OpenCode Zen takes over while the first is not available. Arrows show it in the lists, on the charts and in the item. Add the API keys in Settings. The stored news is rated in the background, the newest first.
- Comments: free Gemini models explain in simple Urdu why an item may move the prices, in general and for each instrument. Hover over a sentiment to read it. Ratings and comments are kept, so the models are asked only once for each item.
- The sentiment model also decides what is urgent. Before, the word "breaking" in a headline was enough.
- Windows shows urgent news as a notification, with sound. A click opens the item. There is at most one a minute, and both can be switched off in Settings.
- News can be translated: "Translate to" above an item opens Google Translate in a window of the app, with the text in it. It finds the language of the text itself. Long texts go in parts.
- "Sources" shows when each source was asked, and switches it on or off.
- A chart opens in the timeframe that the instrument was last shown in.

## [0.3.0] - 2026-12-24

Charts: every instrument in 15 timeframes, with indicators, drawing tools, tabs and saved layouts.

### Added

- "open chart" next to the instrument name opens its price chart in the chart window: candles and volume, daily at first, and 14 other timeframes from 1 minute to 1 month.
- Tabs in the chart window. Their order and everything in them is remembered. Click the name of an instrument there to show another one.
- Layouts with one, two, three or four charts in a tab. They can share their instrument, timeframe, crosshair and time range.
- Layouts can be saved under a name, and open again with one click.
- The newest candle of a chart moves with the live price, and its volume is updated every few seconds.
- Older candles load while scrolling back. For a new instrument they appear as its history is loaded.
- Charts go on before March 2023 with the older prices from MetaQuotes and Yahoo Finance: gold, silver, oil and gas from 2000, US100 from 1985, US500 from 1970, currencies from 1971 to 2003. A line shows where the source changes.
- "+ Indicator" adds SMA, EMA, Bollinger Bands, VWAP, Ichimoku Cloud, RSI, MACD or ATR to a chart. Click its name to change the inputs and colours. Each chart keeps its own.
- Indicators show their values in their own pane, or on the prices for those drawn there, and on the price axis.
- Drawing tools on the left of a chart: trend line, ray, horizontal and vertical line, parallel channel, rectangle, Fibonacci retracement, text and measure, with a magnet and undo. Drawings are saved for each instrument and show in all its charts, in every timeframe, tab and layout.
- The mouse wheel zooms the prices on the price axis, the time on the time axis, and both on the candles, around the mouse. With Ctrl only the time. "Auto" or a double click on the price axis fits the prices to the candles again.
- Buttons to zoom, scroll and reset the chart (Alt+R), and one to go back to the newest candle.
- The time until the newest candle closes, below its price.
- Open, high, low and close of today, and the previous close, below the price of the selected instrument.

### Changed

- Closing the main window also closes the charts, the backend and MetaTrader 5.

## [0.2.1] - 2026-12-24

### Added

- The gain or loss of today, this week and this month in points and percent, below the price of the selected instrument.
- Today's points in the watchlist.
- The app opens with the instrument that was on screen last.

### Changed

- "late", "idle" and "old" now stand next to the name in the watchlist.

### Fixed

- The change of the US 10-year yield today was measured from the close of two days ago, and could have the wrong sign.
- A double click on a new instrument could give an error.

## [0.2.0] - 2026-12-24

Prices: history for all 15 instruments is stored in the database, and quotes update while the app is open.

### Added

- Price history in 1m, 5m, 15m, 30m, 1h, 4h, 1d and 1w candles from IC Markets, and for DXY and the US 10-year yield from Yahoo Finance.
- 2m, 3m, 10m, 2h, 6h, 12h and monthly candles, calculated by the database.
- Loading works in small steps, can be paused, and continues where it stopped after a restart.
- A gap check that recognises weekends, daily breaks and holidays, asks the source again for anything else, and reports what the source does not have.
- "Click to add" under the watchlist: search everything IC Markets offers by symbol or name and add it. The newest candles of a new instrument load first, then the older ones in the background. Instruments can also be removed; their history stays.
- The history of the instrument on screen loads before the others. The "Price history" details open and close with a click.
- Live quotes in the watchlist with the daily change, and bid, ask, spread and time to the second for the selected instrument.
- Watchlist prices flash green when they rise and red when they fall.
- The command bar searches the same instruments while you type. Enter opens the marked one, and adds it to the watchlist if it is not there yet.
- A thick flashing cursor in the command bar.
- Older history from MetaQuotes and Yahoo Finance is kept in rows of its own, because IC Markets starts on 20 March 2023.
- A live dollar index, calculated from six currency pairs.
- The app opens MetaTrader 5 when it starts and closes it when you leave. If you opened it yourself, it stays open.
- An optional IC Markets login in Settings, kept in Windows Credential Manager. Passwords that can trade are refused.
- Clear states for a price that is late, idle or no longer updating, and for MT5 being closed, busy or downloading.

### Changed

- MetaTrader 5 is read by two separate processes for as long as the app is open: one for live prices, which reach the screen within about 0.1 second, and one for history. Each is stopped and started again if MT5 hangs. If you close MT5 while the app is open, the app does not open it again by itself.

## [0.1.0] - 2026-12-24

The foundation: the app opens, connects to its database and stores its settings and keys.

### Added

- Tauri desktop app for Windows 11 with a terminal theme, command bar and seven screens; Markets and Settings are active.
- Python backend that the app starts and stops itself. It uses a new random access token on every launch.
- PostgreSQL 17 database with TimescaleDB and pgvector, including tables for prices, news, documents, the knowledge graph, calendar and macro data.
- Watchlist of 13 instruments and 2 references.
- Settings for API keys (FRED, Marketaux, Finnhub, OpenCode Zen), timezone, accent colour and text size.
- Read-only MetaTrader 5 connection check, which runs in a separate process so a busy MT5 cannot freeze the app.
- Setup and run scripts, and 43 backend tests.

[0.7.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.7.0
[0.6.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.6.0
[0.5.3]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.5.3
[0.5.2]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.5.2
[0.5.1]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.5.1
[0.5.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.5.0
[0.4.2]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.4.2
[0.4.1]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.4.1
[0.4.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.4.0
[0.3.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.3.0
[0.2.1]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.2.1
[0.2.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.2.0
[0.1.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.1.0
