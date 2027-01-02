"""Needs the Docker database. Each test creates and drops its own database."""

import asyncio
from datetime import UTC, datetime

import asyncpg
import httpx
import pytest
from conftest import TOKEN

from macro_terminal.api import create_app
from macro_terminal.database import MigrationError, migrate

AUTH = {"X-MT-Token": TOKEN}


async def test_schema_matches_the_plan(database):
    tables = {
        r["tablename"]
        for r in await database.pool.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    }
    assert tables == {
        "app_log",
        "paper_accounts",
        "paper_trades",
        "signals",
        "trade_candles",
        "trade_markets",
        "trade_openings",
        "instruments",
        "candles",
        "calendar_changes",
        "calendar_events",
        "calendar_files",
        "calendar_fills",
        "calendar_forecasts",
        "calendar_alerts",
        "calendar_notes",
        "calendar_values",
        "company_figures",
        "history",
        "index_members",
        "study_missed",
        "study_moments",
        "study_notes",
        "study_predictions",
        "study_prices",
        "study_results",
        "study_series",
        "study_test_chances",
        "study_test_days",
        "study_versions",
        "weather_forecasts",
        "weather_seen",
        "gaps",
        "news",
        "news_instruments",
        "news_links",
        "news_symbols",
        "news_history",
        "documents",
        "media",
        "kg_entities",
        "kg_relations",
        "econ_events",
        "fomc_meetings",
        "fed_futures",
        "cot_reports",
        "cot_positions",
        "macro_reports",
        "ai_use",
        "ai_limits",
        "backtest_results",
        "backtest_trades",
        "trade_reviews",
        "backtests",
        "strategies",
        "strategy_lines",
        "strategy_versions",
        "strategy_version_results",
        "ai_waiting",
        "news_moves",
        "browser_choices",
        "notifications",
        "macro_series",
        "market_days",
        "macro_observations",
        "fedwatch_snapshots",
        "settings",
        "task_counts",
        "task_problems",
        "task_runs",
        "chart_drawings",
        "chart_layouts",
        "drawing_templates",
        "schema_migrations",
    }
    assert database.status.timescaledb
    assert database.status.pgvector
    assert await database.pool.fetchval("SELECT count(*) FROM instruments WHERE in_watchlist") == 15
    assert await database.pool.fetchval("SELECT count(*) FROM instruments WHERE is_reference") == 2


async def test_icmarkets_took_over_and_the_older_history_stays(database):
    rows = await database.pool.fetch("SELECT symbol, feed, in_watchlist FROM instruments")
    found = {r["symbol"]: (r["feed"], r["in_watchlist"]) for r in rows}
    assert found["GOLD"] == found["BRENT"] == ("icmarkets", True)
    assert found["GOLD.MQ"] == ("mt5", False)
    assert found["BRENT.YAHOO"] == ("yahoo", False)
    assert not any(symbol.endswith(".IC") for symbol in found)


async def test_candles_is_a_compressed_hypertable_and_upserts(database):
    pool = database.pool
    jobs = await pool.fetch(
        "SELECT config FROM timescaledb_information.jobs WHERE hypertable_name = 'candles'"
    )
    assert len(jobs) == 1, "exactly one columnstore policy"

    insert = (
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close)"
        " VALUES (1, '1h', $1, 1, 2, 0.5, $2)"
        " ON CONFLICT (instrument_id, timeframe, ts) DO UPDATE SET bid_close = excluded.bid_close"
    )
    ts = datetime(2020, 1, 1, tzinfo=UTC)
    await pool.execute(insert, ts, 1.1)
    chunk = await pool.fetchval("SELECT show_chunks('candles')::text")
    await pool.execute(f"CALL convert_to_columnstore('{chunk}')")
    await pool.execute(insert, ts, 1.5)  # a correction to history that is already compressed
    assert [r["bid_close"] for r in await pool.fetch("SELECT bid_close FROM candles")] == [1.5]

    with pytest.raises(asyncpg.CheckViolationError):
        await pool.execute(insert.replace("'1h'", "'2m'"), ts, 1.0)


async def test_migrations_run_once_and_detect_edits(database, tmp_path):
    async with database.pool.acquire() as conn:
        assert await migrate(conn) == []

        extra = tmp_path / "9000_extra.sql"
        extra.write_text("CREATE TABLE extra (id int);")
        assert await migrate(conn, tmp_path) == ["9000_extra.sql"]
        extra.write_text("CREATE TABLE extra (id bigint);")
        with pytest.raises(MigrationError):
            await migrate(conn, tmp_path)


async def test_failed_migration_leaves_nothing_behind(database, tmp_path):
    (tmp_path / "9001_bad.sql").write_text("CREATE TABLE half (id int); SELECT nope;")
    async with database.pool.acquire() as conn:
        with pytest.raises(asyncpg.PostgresError):
            await migrate(conn, tmp_path)
        assert await conn.fetchval("SELECT to_regclass('half')") is None


async def test_reconnects_after_the_connection_drops(database, monkeypatch):
    monkeypatch.setattr("macro_terminal.database.PING_SECONDS", 0.05)
    monkeypatch.setattr("macro_terminal.database.RETRY_SECONDS", 0.05)
    old = database.pool
    old.terminate()
    async with asyncio.timeout(20):
        while database.status.state != "connected" or database._pool in (old, None):
            await asyncio.sleep(0.05)
    assert await database.pool.fetchval("SELECT 1") == 1


async def test_settings_round_trip(db_config):
    app = create_app(db_config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://api") as client,
    ):
        async with asyncio.timeout(30):
            while (await client.get("/health", headers=AUTH)).json()["state"] != "connected":
                await asyncio.sleep(0.05)

        assert (await client.get("/settings", headers=AUTH)).json()["timezone"] is None
        r = await client.put("/settings", headers=AUTH, json={"timezone": "Asia/Karachi"})
        assert r.json()["timezone"] == "Asia/Karachi"
        r = await client.put("/settings", headers=AUTH, json={"font_size": 15})
        assert r.json() == {
            "timezone": "Asia/Karachi",
            "accent": "blue",
            "font_size": 15,
            "movement": "calm",
            "history_paused": False,
            "news_off": [],
            "alerts": True,
            "alert_others": True,
            "alert_sound": True,
            "alert_soon": True,
            "alert_results": True,
            "alert_morning": True,
            "alert_macro": True,
            "alert_problems": True,
            "alert_backup": True,
            "ai_models": {},
            "paused_tasks": [],
            "backup_cloud": None,
        }
        for chosen in ({"accent": "amber"}, {"movement": "lively"}):
            assert (await client.put("/settings", headers=AUTH, json=chosen)).status_code == 200
        bad_values = (
            {"timezone": "Mars/Base"},
            {"font_size": 99},
            {"accent": "red"},
            {"movement": "wild"},
        )
        for bad in (*bad_values, {"nope": 1}):
            assert (await client.put("/settings", headers=AUTH, json=bad)).status_code == 422
        assert (await client.get("/settings", headers=AUTH)).json()["font_size"] == 15
        assert len((await client.get("/instruments", headers=AUTH)).json()) == 15
