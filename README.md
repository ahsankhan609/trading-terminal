# Macro Terminal

A desktop terminal for following macro-driven markets on Windows 11. It is being built to bring prices, news, the economic calendar, macro data and a personal research library into one keyboard-driven window, with everything stored in a database on your own computer.

![Macro Terminal showing the watchlist, with the database connected](docs/screenshot.png)

> **Early development.** Version 0.1.0 is the foundation: the app, database and settings work, but there are no prices or charts yet. See the [roadmap](#roadmap) and [changelog](CHANGELOG.md).

## Why

Following gold, oil, indices and currencies usually means a charting site, a news feed, a calendar, a central-bank page and a folder of notes, none of which know about each other. Macro Terminal keeps them in one local database, so a price move can be seen next to the news, data release and research behind it, and later tested against history.

## What works today

- Desktop app with a terminal theme and a command bar: press Ctrl+K, type `GOLD`, `EURUSD` or `SET`, then Enter
- Watchlist of 13 instruments (metals, oil, indices, forex) plus the US dollar index and the US 10-year yield for reference
- Local PostgreSQL database with TimescaleDB for prices and pgvector for semantic search, updated by automatic migrations
- API keys kept in Windows Credential Manager, each with a connection test
- Read-only link to MetaTrader 5, the price source
- Display timezone, accent colour and text size

## Roadmap

| Phase | Adds | Version | Status |
| --- | --- | --- | --- |
| 0 | App, database, settings, keys | 0.1.0 | Done |
| 1 | Price history and live quotes | 0.2.0 | Next |
| 2 | Charts, 1 minute to 1 month, with layouts and indicators | 0.3.0 | Planned |
| 3 | Live news with sentiment and alerts | 0.4.0 | Planned |
| 4 | Economic calendar, macro data, rate probabilities | 0.5.0 | Planned |
| 5 | Article capture, semantic search, knowledge graph | 0.6.0 | Planned |
| 6 | Backtesting, portfolio risk, machine learning | 0.7.0 | Planned |

## Built with

Tauri 2 (Rust) · React, TypeScript and Tailwind CSS · Python 3.14 and FastAPI · PostgreSQL 17, TimescaleDB and pgvector in Docker · MetaTrader 5

## Run it

First time only:

```powershell
.\scripts\setup.ps1
```

Every day:

```powershell
.\scripts\dev.ps1
```

The first launch compiles the Rust shell and takes several minutes. Later launches take seconds. Docker Desktop must be running.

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
| MetaTrader 5 | [Official installer](https://www.metatrader5.com/en/download) (admin) | Supplies prices. Log in to a demo account inside it | Windows Settings > Apps > MetaTrader 5 |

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

- The shell starts the backend on a free local port with a new random token each launch. The backend rejects any request without that token, and it exits by itself when the app closes or crashes.
- The database listens on `127.0.0.1` only, on port 5434 or the next free one. `setup.ps1` writes the port and a random password into `.env`. It is separate from any other PostgreSQL on this laptop.
- If Docker is stopped, the app says so and reconnects when it returns.
- Prices come from the MetaTrader 5 program, which must be open and logged in. The app connects only to the copy in `C:\Program Files\MetaTrader 5` (set `MT_MT5_TERMINAL` in `.env` to change that), and it never places orders.
- To change the schema, add a new numbered file in `migrations`. Never edit one that has already run: the backend checks and refuses to start with it.

## Where your data is

| Data | Location | On GitHub? |
| --- | --- | --- |
| API keys | Windows Credential Manager, entries starting with `MacroTerminal:` | Never |
| Database password | `.env` | Never (ignored) |
| Database | Docker volume `macro-terminal_db-data` | Never |
| Backend log | `%LOCALAPPDATA%\local.macroterminal.app\logs\backend.log` | Never |

`docker compose down` stops the database and keeps the data. **`docker compose down -v` permanently deletes it.** If you delete `.env`, the generated password no longer matches the existing database, so keep a copy of it with your backups.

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
