# Macro Terminal

A desktop terminal for following macro-driven markets on Windows 11. It is being built to bring prices, news, the economic calendar, macro data and a personal research library into one keyboard-driven window, with everything stored in a database on your own computer.

![Macro Terminal showing live prices in the watchlist, and the US 500 with its change today, this week and this month](docs/screenshot.png)

![Four linked charts in one tab: gold and the dollar index by day, and gold in 1 hour and 5 minutes](docs/charts.png)

> **Early development.** Version 0.5.1 has price history, live quotes, charts with indicators, drawing tools and saved layouts, news that is read in full, with sentiment, comments and alerts, a first page for each instrument, an economic calendar, macro data and reports by AI models. It starts and backs up everything by itself. See the [roadmap](#roadmap) and [changelog](CHANGELOG.md).

## Why

Following gold, oil, indices and currencies usually means a charting site, a news feed, a calendar, a central-bank page and a folder of notes, none of which know about each other. Macro Terminal keeps them in one local database, so a price move can be seen next to the news, data release and research behind it, and later tested against history.

## What works today

- Desktop app with a terminal theme and a command bar: press Ctrl+K, type an instrument (`GOLD`, `Nvidia`) or a screen (`SET`), then Enter
- Watchlist of 13 instruments (metals, oil, indices, forex) plus the US dollar index and the US 10-year yield for reference. Search in the command bar, or click "+ Click to add…", to add any of the 9,000 currencies, metals, energies, indices, shares and cryptocurrencies that IC Markets offers
- Live quotes for all of them, with open, high, low and close of today, the gain or loss of today, this week and this month in points and percent, and a clear mark when a price is late, idle or no longer updating
- "open chart" next to the instrument opens its price chart with volume in the chart window, in 15 timeframes from 1 minute to 1 month. The newest candle moves with the live price and counts down to its close, and older ones load while scrolling back
- Tabs in the chart window, each with one to four charts. The charts of a tab can share their instrument, timeframe, crosshair and time range. Tabs are remembered, and a layout can be saved under a name and opened again with one click
- Indicators on the charts: SMA, EMA, Bollinger Bands, VWAP, Ichimoku Cloud, RSI, MACD and ATR, each with its own inputs and colours
- Drawing tools: trend line, ray, horizontal and vertical line, parallel channel, rectangle, Fibonacci retracement, anchored VWAP, text and measure, each with its own settings and templates. Drawings are saved for each instrument, and show in all its charts
- Volume profiles on the charts, of a range or of each day, with delta, value area and point of control
- The mouse wheel zooms the prices on the price axis, the time on the time axis, and both on the candles (only the time with Ctrl). "Auto" fits the prices to the candles again
- News from 32 sources, such as central banks, investingLive, Nasdaq, Reuters headlines, Seeking Alpha, Benzinga and eight sites about crypto. Each item is stored once and tagged with the instruments it is about, and new ones appear by themselves
- A News screen with three tabs: only what is about your watchlist, all news with every instrument of the broker it names, and all crypto news. A story from several websites is shown once, and "Most talked about" finds instruments that are suddenly in the news
- Filters by kind, instrument and source, the ten newest items below each instrument, and marks with the news on the charts
- Whole articles with their author, key numbers and the names of instruments in them: point at a name for its price and sentiment, click it for its page
- A page for each instrument of the broker with its daily chart, company figures, sentiment of 30 days, coming events and news, also outside the watchlist
- News can be saved for later with a note
- News found by the names newspapers use, whatever the symbol is, with room for names of your own
- Sentiment of each item for each instrument: a stronger dollar is good for `USDJPY` and bad for gold
- Comments in Urdu that explain why news may move a price: hover over a sentiment
- Windows notifications with sound for urgent news, such as a central bank decision
- Economic calendar of nine currencies with results, forecasts, explanations and how prices moved after earlier results, also in the header, on the charts and as notifications
- A Macro screen: key figures of the American economy, the chances of the next Fed decisions, positions of big traders, a comparison of nine countries, and measured relations between markets
- Reports by AI models about the economy and the instruments you choose, and about a single figure, result or COT report, with your own questions
- A choice of which free AI model does which job, with the use of its daily limit
- Translation of news into over 80 languages, in a window with Google Translate
- One click starts everything: the app checks its own packages, starts Docker, the database and MetaTrader 5, and shows each step until prices are there. It closes again only what it started
- It goes on beside the clock when its window is closed, and can start with Windows
- A list of all background tasks with progress, speed, time left, pause and "Run now", and what they did in the last 7 days. Windows says when one has stopped for long
- A full backup of the database every Sunday, on this laptop and in Google Drive, OneDrive or Dropbox
- A closed market says why and when it opens again
- A log of what the app did, with filters and a report to copy, and without private details
- Newer releases are taken from GitHub with one click
- Price history from 1 minute to 1 month in the database, loaded in small steps that continue after a restart
- Missing candles are found, requested again, and explained; weekends, daily breaks and holidays are not counted
- Local PostgreSQL database with TimescaleDB for prices and pgvector for semantic search, updated by automatic migrations
- API keys kept in Windows Credential Manager, each with a connection test
- A start screen with today's events, gold, the most important news and a quote of an investor from Wikiquote. With your own free [Unsplash](https://unsplash.com/oauth/applications) Access Key it has a photo behind it
- A saving screen on Quit. It never keeps the app open: the app ends after 6 seconds at the latest
- The usual trading sessions of Sydney, Tokyo, London and New York above the chosen instrument, a "Welcome back" card after 4 hours or more away, and a focus mode (Ctrl+Shift+F) that leaves only the screen or the charts
- Prices from IC Markets through MetaTrader 5 (read only), and from Yahoo Finance for what it does not have
- A soft dark look, with a display timezone, accent colour, text size and movement to choose

## Roadmap

| Phase | Adds | Version | Status |
| --- | --- | --- | --- |
| 0 | App, database, settings, keys | 0.1.0 | Done |
| 1 | Price history and live quotes | 0.2.1 | Done |
| 2 | Charts, 1 minute to 1 month, with layouts and indicators | 0.3.0 | Done |
| 3 | Live news with sentiment and alerts | 0.4.0 | Done |
| 4 | Economic calendar, macro data, rate probabilities | 0.5.0 | Done, live speeches in Urdu come later |
| 5 | The complete page for each instrument, with more figures and related instruments (a first one is there) | 0.6.0 | Next |
| 6 | Backtesting, signals with probabilities for the next 1 to 3 days, portfolio risk | 0.7.0 | Planned |
| 7 | Article capture, semantic search, knowledge graph | 0.8.0 | Planned |

Indicators of your own, written in Python, come later.

## Built with

Tauri 2 (Rust) · React, TypeScript and Tailwind CSS · [Lightweight Charts](https://www.tradingview.com/lightweight-charts/) by [TradingView](https://www.tradingview.com/) · Python 3.14 and FastAPI · PostgreSQL 17, TimescaleDB and pgvector in Docker · MetaTrader 5

## Run it

First time only:

```powershell
.\scripts\setup.ps1
```

Every day:

```powershell
.\scripts\dev.ps1
```

The first launch compiles the Rust shell and takes several minutes. Later launches take seconds. The app that you build starts Docker Desktop by itself; `dev.ps1` needs it running.

To build an app you can start from the Start menu:

```powershell
pnpm --dir app tauri build
```

The installer is written to `app\src-tauri\target\release\bundle\nsis`. The installed app still uses the Python backend in this folder, so keep the folder where it is. If you move it, run `setup.ps1` and build again.

## Prerequisites

| Tool | Install | What it changes | Undo |
| --- | --- | --- | --- |
| WSL2 | `wsl --install` (admin, restart) | Turns on a Windows feature that Docker needs | `wsl --uninstall` |
| Docker Desktop | `winget install Docker.DockerDesktop` | Runs the database container | `winget uninstall Docker.DockerDesktop` |
| uv | `winget install astral-sh.uv` | Manages Python 3.14 and its packages | `winget uninstall astral-sh.uv` |
| Node.js LTS | `winget install OpenJS.NodeJS.LTS` | Builds the interface | `winget uninstall OpenJS.NodeJS.LTS` |
| pnpm | `npm install -g pnpm` | Installs interface packages | `npm uninstall -g pnpm` |
| Rust | `winget install Rustlang.Rustup` | Adds `.cargo` and `.rustup` to your user folder | `rustup self uninstall` |
| C++ Build Tools | See below (admin) | Adds the Microsoft linker that Rust needs, about 5–7 GB | `winget uninstall Microsoft.VisualStudio.2022.BuildTools` |
| MetaTrader 5 of IC Markets | [Official installer](https://www.icmarkets.com/global/en/forex-trading-platform-metatrader/metatrader-5) (admin) | Supplies prices. Log in inside it. The investor password is enough, and cannot trade | Windows Settings > Apps |

```powershell
winget install --id Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
```

## Layout

| Folder | Contents |
| --- | --- |
| `app/src` | Interface: React, TypeScript, Tailwind, shadcn/ui conventions |
| `app/src-tauri` | Desktop shell in Rust: opens the window and starts the backend |
| `backend/macro_terminal` | Python backend (FastAPI) |
| `backend/macro_terminal/migrations` | Database schema, applied automatically at startup |
| `scripts` | Setup and run scripts |

## How it fits together

- The shell checks the Python packages against `uv.lock`, installs what is missing, and starts the backend again if it stops.
- The shell starts the backend on a free local port with a new random token each launch. The backend rejects any request without that token, and it exits by itself when the app closes or crashes.
- The database listens on `127.0.0.1` only, on port 5434 or the next free one. `setup.ps1` writes the port and a random password into `.env`. It is separate from any other PostgreSQL on this laptop.
- The charts have a window of their own, which can only talk to the backend. All its charts share one connection for live prices, and a tab that is not on screen loads and draws nothing.
- The X of the main window only hides it. "Quit", with a right click on the icon beside the clock, or `macro-terminal.exe --quit`, ends the app. Only one copy runs at a time: starting it again shows its window.
- If the database cannot be reached, the app starts Docker Desktop and the container, and says so if that is not possible. When it ends, it stops both if it had started them and no other container is running.
- Most prices come from MetaTrader 5. The app opens it at the start and closes it at the end, unless you had opened it yourself. It connects only to the copy in `C:\Program Files\MetaTrader 5 IC Markets Global` (set `MT_ICMARKETS_TERMINAL` in `.env` to change that), and it never places orders.
- An IC Markets login can be saved in Settings for when its MetaTrader 5 is not logged in by itself. It is kept in Windows Credential Manager. A password that can trade is removed again, and a refused login is not tried again by itself.
- To change the schema, add a new numbered file in `migrations`. Never edit one that has already run: the backend checks and refuses to start with it.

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
- The comments come from other free models of Google, with the same key, and each one names its model. Only news with a clear effect on the watchlist gets one, new items first, then slowly those of the last 2 days. Older ones are explained when they are opened. Websites with the same story share a comment. They read the whole article, from the database or from its link. Where there is no text, the comment is marked "Only the headline was read". Google may use what is sent to its free models to improve its products. Ratings and comments are kept in the database, so each item is asked about only once. They can be switched off under "Sources" too.
- "Translate to" sends the headline and text of that item to Google, only when it is clicked.
- News is collected while the app is running, also when its window is hidden. What was published while it was closed is only found if a source still lists it.

## Calendar, macro data and their limits

- The calendar comes from MetaTrader 5. Python cannot read it there, so a small service in `backend/macro_terminal/mql5` writes it into text files. It has to be compiled and added once in MetaTrader, needs no "Algo Trading", and has no trading function. Forex Factory, FRED and the American Treasury fill what is missing there.
- Reactions of prices are measured with the app's own candles, for most instruments since March 2023. That is 30 to 45 results of a monthly figure, so some of what they show can be luck. The app says so where it is likely.
- The key figures come from FRED, which needs its free API key, the Fed futures from Yahoo Finance, and the positions of big traders from the CFTC.
- A volume profile spreads the volume of short candles evenly over their prices, and its delta is an estimate, because no source here tells at which price or by whom was traded.
- Reports are written by free models of Google AI Studio from numbers of this app. Strong models allow about 20 requests a day, and can be busy, so a report may wait. Models can be wrong. Numbers that are not in the data are marked, but a wrong meaning is not found.
- Reports about the economy are kept in the database. Explanations of a single figure or result are gone when the app closes.

## Where your data is

| Data | Location | On GitHub? |
| --- | --- | --- |
| API keys and the optional broker login | Windows Credential Manager, entries starting with `MacroTerminal:` | Never |
| Database password | `.env` | Never (ignored) |
| Database | Docker volume `macro-terminal_db-data` | Never |
| Backups | `Macro Terminal backups` in your user folder, and in the cloud folder you choose in Settings | Never |
| Log of the app | Database, table `app_log`: 30 days, and problems 90 days. While the database is not there, it waits in the folder of the backend log | Never |
| Backend log | `%LOCALAPPDATA%\local.macroterminal.app\logs\backend.log` | Never |

`docker compose down` stops the database and keeps the data. **`docker compose down -v` permanently deletes it.** If you delete `.env`, the generated password no longer matches the existing database, so keep a copy of it with your backups.

### Backups

Everything in the database is saved every Sunday at noon, or at the next start (about 400 MB). The last 2 copies are kept, with a text file that says how to bring them back. Before a new version changes the tables, one more copy is made on this laptop. The program itself is not in them, because it is here on GitHub. The app never signs in to a cloud: it puts the files into the folder of Google Drive, OneDrive or Dropbox, and their own program uploads them. The files have no password. API keys and logins are not in them.

Settings, System and backup, shows this folder and opens it, so that you can also drag the newest file to the website of a cloud. "Back up now" makes a copy at once.

To bring the newest backup back:

```powershell
uv run --project backend --directory backend python -m macro_terminal.restore
```

It makes a new database and never changes the one in use. At the end it says how to let the app use it. For a backup in the cloud, add its folder to the command.

### Updates

When a newer release is on GitHub, "Update now" in Settings, System and backup, moves this folder to it and builds the app. It refuses if the folder has changes or commits of its own. If a step fails, everything is put back.

## Tests

```powershell
uv run --project backend --directory backend pytest
```

The database must be running. Tests create and drop their own temporary databases and use a fake credential store, so your data and keys are not touched.

To see the interface in a normal browser at http://localhost:1420:

```powershell
.\scripts\dev-browser.ps1
```

## Data and disclaimer

Each data source needs your own account and is used under its own terms. This is a personal research tool. It never places orders, and nothing in it is financial advice.
