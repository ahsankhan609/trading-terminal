"""What the rules did on older prices, in the database: all trades, and what the screens show.

research/orb/backtest.py works it out, and the app comes with the sums that the screens need. They
are stored when those in the database are of other rules. The trades themselves, about half a
million, are only on the laptop that made them: research/orb/store.py stores them.

The sums by session and instrument of every older version of the rules stay in the database too, in
strategy_version_results. A new backtest only replaces those of the version in use.
"""

import asyncio
import gzip
import json
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import asyncpg

HERE = Path(__file__).parent
LOCK = 727_048
BY_MARKET = "by-market"  # the key of the sums by session and instrument


@cache
def by_market() -> dict[str, Any]:
    """Wins, losses and R by session and instrument."""
    return json.loads((HERE / "orb_backtest.json").read_text(encoding="utf-8"))


@cache
def drawn() -> dict[str, str]:
    """What the Dashboard draws, as JSON, by period, session, side and group."""
    return json.loads(gzip.decompress((HERE / "orb_backtest_results.json.gz").read_bytes()))


async def refresh(pool: asyncpg.Pool) -> datetime:
    """Store the results that came with this version, if they are not there. When they were made."""
    views = await asyncio.to_thread(drawn)
    ask = "SELECT tested_at FROM backtests WHERE strategy = 'orb' AND rules = $1 AND tested_at = $2"
    made = views["rules"], datetime.fromisoformat(views["tested_at"])
    if await pool.fetchval(ask, *made):
        return made[1]
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", LOCK)
        if not await conn.fetchval(ask, *made):
            # This also deletes the trades and sums of the older rules.
            await conn.execute("DELETE FROM backtests WHERE strategy = 'orb'")
            await conn.execute("INSERT INTO backtests VALUES ('orb', $1, $2)", *made)
            sums = {key: text for key, text in views.items() if "|" in key}
            sums[BY_MARKET] = json.dumps({k: v for k, v in by_market().items() if k != "rules"})
            await conn.executemany(
                "INSERT INTO backtest_results VALUES ('orb', $1, $2)", list(sums.items())
            )
            await _keep(conn, *made)
    return made[1]


async def _keep(conn: asyncpg.Connection, rules: str, tested_at: datetime) -> None:
    """The sums of the version in use, beside those of the older ones."""
    version = await conn.fetchval(
        "UPDATE strategy_versions SET rules = $1, tested_at = $2 WHERE strategy = 'orb' AND version"
        " = (SELECT max(version) FROM strategy_versions WHERE strategy = 'orb') RETURNING version",
        rules,
        tested_at,
    )
    await conn.execute(
        "DELETE FROM strategy_version_results WHERE strategy = 'orb' AND version = $1", version
    )
    ids = {m["symbol"]: m["id"] for m in await conn.fetch("SELECT id, symbol FROM trade_markets")}
    rows = []
    for session, markets in by_market().items():
        for symbol, tested in markets.items() if session != "rules" else ():
            for side, name in ((1, "buy"), (-1, "sell")):
                s = tested[name]
                if symbol in ids and (trades := s["wins"] + s["losses"]):
                    key = "orb", version, ids[symbol], session, side
                    sums = [s[k] for k in ("wins", "halves", "losses", "r", "worst", "best")]
                    rows.append((*key, date.fromisoformat(tested["since"]), trades, *sums))
    await conn.copy_records_to_table("strategy_version_results", records=rows)


async def versions(pool: asyncpg.Pool) -> list[dict[str, Any]]:
    """Every version of the rules with its sums by session, the newest first.

    `first` are the instruments that the session began with. They are in all versions, so only they
    can be compared.
    """
    await refresh(pool)
    found = await pool.fetch(
        "SELECT version, decided_at, name FROM strategy_versions WHERE strategy = 'orb'"
        " ORDER BY version DESC"
    )
    sums = await pool.fetch("""
        WITH r AS (SELECT * FROM strategy_version_results WHERE strategy = 'orb'),
        begun AS (SELECT session, min(version) AS version FROM r GROUP BY session),
        early AS (SELECT DISTINCT session, market_id FROM r JOIN begun USING (session, version))
        SELECT version, session, e.market_id IS NOT NULL AS first, sum(trades) AS trades,
            sum(won) AS won, sum(r.r) AS r, min(worst) AS worst
        FROM r LEFT JOIN early e USING (session, market_id) GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
    """)
    return [
        {
            **dict(v),
            "results": [
                {k: x for k, x in s.items() if k != "version"}
                for s in sums
                if s["version"] == v["version"]
            ],
        }
        for v in found
    ]


async def results(pool: asyncpg.Pool, key: str) -> str:
    """One of the stored sums, as JSON."""
    await refresh(pool)
    return await pool.fetchval(
        "SELECT results FROM backtest_results WHERE strategy = 'orb' AND key = $1", key
    )
