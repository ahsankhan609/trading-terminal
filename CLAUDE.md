# Working on Macro Terminal

Personal Windows 11 trading terminal. Read `README.md` first for the layout, roadmap and how to run it.

## Rules

- **This repository is public.** Never commit keys, passwords, account numbers, personal paths or downloaded market data. Stage files by name, not with `git add -A`.
- The app only reads prices. Never call an `mt5.order_*` function.
- API keys live in Windows Credential Manager (`credentials.py`). Never print, log or return one, and never copy a provider's error text into a message: some put the key in the URL.
- Never edit a migration that has been applied. Add a new numbered file.
- Store every time in UTC.

## Checks

- Backend, from `backend/`: `uv run ruff check .`, `uv run ruff format .`, `uv run pytest` (needs the Docker database; tests use their own throwaway databases).
- ORB engine, from `engine/`: `cargo build --release`. It is the only place with the logic of the signals and trades; `orb.py` has the rules in words and their numbers. After a change of a rule: a migration with the new text and a row in `strategy_versions`, then `research/orb/backtest.py`, and `store.py` once the app runs with it.
- Interface, from `app/`: `pnpm build`.
- Desktop app, from `app/`: `pnpm tauri build --no-bundle`. The running app locks its `.exe`, so close it first.

## MetaTrader 5

- Always pass the terminal path to `mt5.initialize`, or it may attach to another broker's MT5.
- The package can hang for minutes and ignore its own timeout. Run it only in a child process that can be stopped, as `mt5.py` does.
- MT5 builds every timeframe from 1-minute data. Large requests (such as 3,000 weekly candles) overrun its 60-second limit, drop the connection and keep it busy for minutes. Request about 1,000 one-minute or 250 daily candles at a time.
- It answers one call at a time. While it downloads old years, live prices wait too, for up to about 40 seconds.
- Only the newest 100,000 candles of a timeframe can be read. A range with no candles returns the nearest older one, so drop anything outside the range asked for.
- Candle and tick times are in the broker's server time, not UTC: UTC+2 in winter and UTC+3 in summer. Convert only with `candles.py`.
- A spread of 0 means it was not recorded. Store it as NULL.
- Prices come from IC Markets (`instruments.feed` is `icmarkets`). It is a live account: read only. Never write its account number anywhere.
- IC Markets changes its clock on the American dates: it is always 7 hours ahead of New York. Many other brokers change on the European ones.
- The IC Markets server has no candles before 20 March 2023 in any timeframe, monthly included (asked directly for 12 symbols).
- Older history is in hidden rows such as `GOLD.MQ` (MetaQuotes-Demo, no longer updated) and `US100.YAHOO` (loaded once, days and weeks only). `charts.py` continues with them. MetaQuotes times are wrong for `XAGUSD` in the weeks between the American and European clock changes (one hour late), and for `USTEC` and `US500` from October 2024 to January 2025.
- Never mix two sources' candles in one series. The one exception is the view `trade_bars`: for the rules of ORB, the 09:30 candle of shares is that of the exchange.
- Names at IC Markets: `XAUUSD`, `XAGUSD`, `US500`, `USTEC` (US100), `XBRUSD` and `XTIUSD` (oil). It has the dollar index only as futures, and no US 10-year yield.
- The saved broker login is used only inside the child process. Never pass it on a command line, and never retry a refused one: that could lock the account.

## Yahoo Finance

- There is no official API. The measured limits are at the top of `yahoo.py`.
- Ask for weekly candles from a Monday, or the weeks start on another day.
- The last row can be the latest trade, with zeros for missing prices, instead of a candle.

## Database

- Refresh continuous aggregates with `buckets_per_batch => 0`. The default works in small batches and takes minutes instead of seconds.

## Releases

After a phase is finished and checked: raise the version in `app/package.json`, `app/src-tauri/tauri.conf.json`, `app/src-tauri/Cargo.toml` and `backend/pyproject.toml`; update `CHANGELOG.md`, the README's status, features and roadmap; commit, tag `vX.Y.Z`, push, and publish a GitHub release with the changelog text.

Commit messages: a plain summary line of what changes for the project, then why if it is not obvious.
