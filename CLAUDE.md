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
- Interface, from `app/`: `pnpm build`.
- Desktop app, from `app/`: `pnpm tauri build --no-bundle`. The running app locks its `.exe`, so close it first.

## MetaTrader 5

- Always pass the terminal path to `mt5.initialize`, or it may attach to another broker's MT5.
- The package can hang for minutes and ignore its own timeout. Run it only in a child process that can be stopped, as `mt5.py` does.
- MT5 builds every timeframe from 1-minute data. Large requests (such as 3,000 weekly candles) overrun its 60-second limit, drop the connection and keep it busy for minutes. Request about 1,000 one-minute or 250 daily candles at a time.
- Candle and tick times are in the broker's server time, not UTC. MetaQuotes-Demo was UTC+2 in December; check for daylight saving before converting history.
- Symbols on MetaQuotes-Demo: `XAUUSD`, `XAGUSD`, `US500`, `USTEC` (US100) and the forex pairs by name. `GOLD`, `WTI` and `BRN` there are company shares. It has no Brent, WTI, dollar index or US 10-year yield: those come from Yahoo Finance (`instruments.yfinance_symbol`).

## Releases

After a phase is finished and checked: raise the version in `app/package.json`, `app/src-tauri/tauri.conf.json`, `app/src-tauri/Cargo.toml` and `backend/pyproject.toml`; update `CHANGELOG.md`, the README's status, features and roadmap; commit, tag `vX.Y.Z`, push, and publish a GitHub release with the changelog text.

Commit messages: a plain summary line of what changes for the project, then why if it is not obvious.
