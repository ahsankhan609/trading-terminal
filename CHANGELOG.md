# Changelog

Versions follow [Semantic Versioning](https://semver.org). Each roadmap phase raises the minor version; fixes raise the patch version.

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

[0.1.0]: https://github.com/ahsankhan609/trading-terminal/releases/tag/v0.1.0
