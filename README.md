# Macro Terminal

**Prices, charts, news, the economic calendar, macro data and predictions, in one place in your browser, on your own Windows computer.**

Following gold, oil, indices, currencies and shares usually takes a charting site, a news feed, a calendar, the page of a central bank and a folder of notes, and none of them knows about the others. Macro Terminal keeps it all in one local database, so that a move in the price stands next to the news and the figures behind it.

![Markets: the watchlist, the US 500 with its change today, this week and this month, and its news](docs/markets.png)

> **Version 0.7.0.** A personal project for one user. It only reads prices and never places an order. Nothing in it is financial advice.

**[Set it up](docs/SET-UP.md)** · [The data and its limits](docs/DATA.md) · [How the predictions work](docs/MODELS.md) · [What changed](CHANGELOG.md) · [Roadmap](#roadmap)

## What it does

### Markets

- Live prices from IC Markets through MetaTrader 5, with the change today, this week and this month. Any of its 9,000 instruments can be added to the watchlist.
- Press Ctrl+K and type `GOLD`, `Nvidia` or `NEWS` to go there.
- A closed market says why it is closed, and when it opens.

### Charts

![Charts: four linked charts in one tab](docs/charts.png)

- 20 timeframes from 1 minute to 12 months in a menu with search and favourites, with up to four linked charts in a tab, and layouts that can be saved.
- Indicators: SMA, EMA, Bollinger Bands, VWAP, Ichimoku Cloud, RSI, MACD and ATR.
- Drawings: trend lines, channels, Fibonacci, anchored VWAP, text, measure, and volume profiles with delta, value area and point of control.
- News and economic results are marked on the candles.

### News

![News about the watchlist, with sentiment and a comment](docs/news.png)

- 32 free sources, stored once and tagged with the instruments they are about. A story from several websites is shown once.
- Whole articles, with a sentiment for each instrument: a stronger dollar is good for `USDJPY` and bad for gold.
- What the news means: how good or bad the event is, and what the price may do, in one sentence. Bad news can lift a price.
- What the price did since each news item, whether it went as expected, and the good and bad stories of 24 hours for each instrument.
- Short comments in Urdu that explain why news may move a price, translation into over 80 languages, and an alert with sound for urgent news.

### Instruments

![The page of an instrument with its daily chart, figures and coming events](docs/instrument.png)

- Point at any name for its price, day, 52 weeks and sentiment. Click it for its page with chart, company figures, events and news.

<img src="docs/card.png" width="380" alt="The card of an instrument: price, day, and where it stands between the low and the high of 52 weeks">

### Calendar and macro

![Macro: key figures of the American economy](docs/macro.png)

- Economic calendar of nine currencies with forecasts, results, explanations, and how prices moved after earlier results.
- Key figures of the American economy, the chances of the next Fed decisions, positions of big traders, a comparison of nine countries, and relations between markets.
- Reports written by free AI models of Google from the app's own numbers, with your own questions.

### Predictions (trial)

![Predictions: the likely range of each share after 1, 2 and 3 days, by three models](docs/predictions.png)

- After each close, three models say where the shares of the Nasdaq 100, 21 stock indices, gold, silver, oil and natural gas may be after 1, 2 and 3 trading days, with their reasons in English or Urdu.
- On the charts, triangles show where a model said Buy or Sell. Point at one to see what each model said, why, and what came.
- Every prediction is kept and can never be changed. The models compete, and only live results count.
- **Honest result so far:** in tests on 14 years, the likely range held as it should, but no model found the direction more often than the simple rule "the usual direction". [All details](docs/MODELS.md).

### Signals and paper trading (trial)

- Live signals of the Opening Range Breakout on 137 instruments, among them ten currency pairs, each on a chart with its box, entry, stop and target, a page with the exact rules, and a dashboard of all results, live and on older prices.
- Accounts with play money trade them by themselves, with the instruments and costs you choose. Nothing is ever sent to a broker.
- Each account shows its balance and equity, deepest fall, results by month, instrument, weekday and hour, and every trade.
- **Honest result so far:** on older prices the strategy ended close to zero after costs. [More](docs/DATA.md#signals-and-paper-accounts)

### Working by itself

- One double-click starts Docker, the database and MetaTrader 5, and shows each step. Prices and news of days on which the computer was off are loaded afterwards.
- A checked backup of everything as one file, made with a button or every Sunday, also into Google Drive, OneDrive or Dropbox. Another button brings it back.
- A list of all background tasks, a log without private details, and updates from GitHub with one click.

## Run it

You need Windows 11, 8 GB of memory (16 is better), 25 GB of free space, and an account at IC Markets, a free demo one is enough.

**[The step-by-step guide](docs/SET-UP.md)** needs no experience. In short: install Docker Desktop, uv, Git and the MetaTrader 5 of IC Markets, clone this repository, and double-click `Start Macro Terminal.cmd`. The app is then at **http://localhost:8420**, which only your computer can open.

It runs on Windows only, because MetaTrader 5 does. API keys are free, optional, and entered on the Settings screen:

| Key | Gives |
| --- | --- |
| Google AI Studio | Sentiment, comments and reports |
| FRED | Key figures of the American economy |
| Finnhub, Marketaux | More news and company figures |
| Unsplash | A photo on the start screen |

| Address | Shows |
| --- | --- |
| `/` | The markets |
| `/charts` | The charts as a screen, at first with Nvidia, and then with the last tabs |
| `/news`, `/calendar`, `/macro`, `/predictions`, `/signals`, `/paper`, `/settings` | The other screens. Their tabs have addresses too, such as `/settings/system` |
| `/chart/GOLD` | The same charts in a browser tab of their own, with gold on top |
| `/instrument/GOLD` | The page of an instrument. `?broker` is added when it is not in the watchlist |

## Privacy and security

- Everything runs and stays on your computer. The app is not reachable from other computers or websites.
- API keys and the broker login are kept in Windows Credential Manager, never in the database, a backup or GitHub.
- What leaves the computer: questions to the data sources, and the text of news to Google's models if you enter a key.

### Where your data is

| Data | Location | On GitHub? |
| --- | --- | --- |
| API keys and the optional broker login | Windows Credential Manager, entries starting with `MacroTerminal:` | Never |
| Database password | `.env` | Never (ignored) |
| Database | Docker volume `macro-terminal_db-data` | Never |
| Backups | `Macro Terminal backups` in your user folder, and in the cloud folder you choose in Settings | Never |
| Log of the app | Database, table `app_log`: 30 days, and problems 90 days. While the database is not there, it waits in the Docker volume `macro-terminal_app-data` | Never |
| Log of the start window | `data\helper.log` in this folder | Never |

`docker compose down` stops the database and keeps the data. **`docker compose down -v` permanently deletes it.** If you delete `.env`, the generated password no longer matches the existing database, so keep a copy of it with your backups.

### Backups

Settings > System and backup > **Download a new backup** saves the whole database as it is at that moment, reads the file again from the first to the last byte, and gives it to the browser as one zip (about 430 MB). It has everything: prices, news, ratings, comments, drawings, charts, settings and the log, a list of how many rows each table had, and a text that says how to bring it back. It has no password. API keys and logins are not in it.

**Bring back a backup** loads such a file into a new database beside the present one, counts every table again, and uses it only when you agree. The data from before is kept until you delete it, and you can go back to it.

A copy is also made every Sunday at noon, or at the next start, in `Macro Terminal backups` in your user folder. The last 2 are kept. With OneDrive, Dropbox or Google Drive for desktop it can also go to their folder. Before a new version changes the tables, one more copy is made.

Without the page: `uv run --project backend --directory backend python -m macro_terminal.restore FILE`, while the app is stopped.

### Updates

When a newer release is on GitHub, "Update now" in Settings > System and backup moves this folder to it and builds the app. It refuses if the folder has changes or commits of its own. If a step fails, everything is put back.

## Roadmap

| Phase | Adds | Version | Status |
| --- | --- | --- | --- |
| 0 | App, database, settings, keys | 0.1.0 | Done |
| 1 | Price history and live quotes | 0.2.1 | Done |
| 2 | Charts with layouts, indicators and drawings | 0.3.0 | Done |
| 3 | Live news with sentiment and alerts | 0.4.0 | Done |
| 4 | Economic calendar, macro data, chances of rate decisions | 0.5.0 | Done. Live speeches in Urdu moved to Planned for Future |
| | The app in the browser, in Docker | 0.5.2 | Done |
| | First predictions, as a trial, also on the charts | 0.5.3 | Done |
| | Signals, paper accounts, sentiment and charts pages, dashboard (trial) | 0.6.0 | Done |
| | ORB on currency pairs, its engine in Rust, a page to review trades (trial) | 0.7.0 | Done |

The current plan was finished with version 0.6.0. Everything still to be built is listed below.

### Planned for Future

**Instruments and charts**
- A complete page for each instrument, with more company figures and related instruments. A first page exists.
- More indicators: Stochastic, ADX, Supertrend, OBV, CCI, WMA and HMA, Parabolic SAR, Keltner and Donchian channels. Later: MFI, Williams %R, ROC and momentum, pivot points.
- More drawing tools: horizontal ray, extended line, arrow, ellipse, triangle, brush, long and short position, Fibonacci extension, price and date range. Later: cross line, polyline, pitchfork, Fibonacci fan, callouts, icons.
- Price alerts.

**Predictions**
- Narrower likely ranges: the tests held 69 to 76 % of outcomes, against a target of 80 %. The rest of version 2 of the share models.
- Models for currencies (with the dollar index and the US 10-year yield), crypto, and two more shares. Each one only as a trial first.
- Monthly renewal of the models, where a new version must prove itself before it replaces the old one. The models should also learn from the stored IC Markets prices, not only the older history.
- A weather test for natural gas.
- A live record of the Buy and Exit signals of the prediction line, kept in a file outside the app.
- Names for the models: not decided.

**Signals and paper trading**
- Signals with probabilities, backtesting and portfolio risk. Open question: should a signal appear only when its corrected chance is 65 % or more?
- A demo account on IC Markets that trades the signals, tracked on Myfxbook. An idea only, nothing built.

**Articles and knowledge**
- Article capture, semantic search and a knowledge graph.

**News and calendar**
- Live speeches translated into Urdu, with a test on a recorded press conference first.
- News for the UK and Europe.
- The app's own Python indicators.

**Quality**
- Automated tests for the interface. There are none yet.
- One database test sometimes loses its connection when the whole suite runs. The cause is not proven; run it with `--tb=long` to see the error.

## For developers

React, TypeScript and Tailwind CSS · [Lightweight Charts](https://www.tradingview.com/lightweight-charts/) by [TradingView](https://www.tradingview.com/) · Python 3.14 and FastAPI · LightGBM · PostgreSQL 17 with TimescaleDB and pgvector · Docker · MetaTrader 5

```text
Browser ──> macro-terminal-app (Docker) ──> macro-terminal-db (Docker)
                      │
                      └──> Start Macro Terminal (Windows) ──> MetaTrader 5, saved keys, cloud folders
```

### What runs where

| Part | Where | Memory, measured |
| --- | --- | --- |
| The app: interface, API, news, models | Docker, container `macro-terminal-app` | About 160 MB, and for about 2 hours up to 1.3 GB while the models learn the first time. About 0.5 GB more for moments, while FinBERT reads headlines |
| The database | Docker, container `macro-terminal-db` | About 0.4 GB, and up to about 1.5 GB of stored prices kept ready. Linux uses free memory on top of that as a cache and gives it back |
| The connection to MetaTrader 5, the saved keys, the cloud folders | Windows, `Start Macro Terminal.cmd` | About 60 MB |

The limit that Docker shows (half of the memory of the computer) is what it may use at most, not what it uses.

### Layout

| Folder | Contents |
| --- | --- |
| `app/src` | Interface: React, TypeScript, Tailwind, shadcn/ui conventions |
| `app/src-tauri` | Desktop shell in Rust: opens the window and starts the backend |
| `backend/macro_terminal` | Python backend (FastAPI) |
| `engine` | The ORB engine in Rust: signals, exits, and which trades to check. `orb.py` explains the rules and holds their numbers |
| `backend/macro_terminal/migrations` | Database schema, applied automatically at startup |
| `research` | Programs, rules and results of the tests behind the signals and the prediction line, without prices |
| `docs` | The set-up guide, the data and its limits, how the predictions work, and pictures |
| `scripts` | Scripts of the desktop app |

### How it fits together

- The app in Docker serves the interface and, below `/api`, its API. The page carries a random token, new at each start, and the API rejects every request without it. Other websites cannot read it.
- The app in Docker has no rights in the system, a read-only file system, and no way to the other files of the computer except the folder of the backups.
- `Start Macro Terminal.cmd` runs `backend/macro_terminal/helper.py` on Windows. The app asks it for what only Windows can do: MetaTrader 5, the keys in Windows Credential Manager, the calendar files and the cloud folders. It listens on this computer only and answers only with the token in `.env`. The login of the broker never leaves Windows.
- The database listens on `127.0.0.1` only, on port 5434 or the next free one. `.env` has the port and a random password. It is separate from any other PostgreSQL on the computer.
- Most prices come from MetaTrader 5. It connects only to the copy in `C:\Program Files\MetaTrader 5 IC Markets Global` (set `MT_ICMARKETS_TERMINAL` in `.env` to change that), and never places orders.
- An IC Markets login can be saved in Settings for when its MetaTrader 5 is not logged in by itself. It is kept in Windows Credential Manager. A password that can trade is removed again, and a refused login is not tried again by itself.
- Open charts, their indicators and similar choices are kept in the browser and copied into the database, so another browser and a restored backup show the same.
- To change the schema, add a new numbered file in `migrations`. Never edit one that has already run: the backend checks and refuses to start with it.

### Tests

```powershell
uv run --project backend --directory backend pytest
```

The database must be running. Tests create and drop their own temporary databases and use a fake credential store, so your data and keys are not touched.

To work on the interface with live reload at http://localhost:1420, stop the web app first and run `scripts/dev-browser.ps1`.

### The desktop app

The Tauri app in `app/src-tauri` still works, but it is not developed any further. It needs Node.js, pnpm, Rust and the C++ Build Tools, `scripts/setup.ps1` once, and `scripts/dev.ps1`. Never run it together with the web app: both would write into the same database.

## Data and disclaimer

Each data source needs your own account and is used under its own terms. Weather data by [Open-Meteo.com](https://open-meteo.com) (CC BY 4.0). This is a personal research tool. It never places orders, and nothing in it is financial advice.
