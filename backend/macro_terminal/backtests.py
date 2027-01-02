"""What the rules did on older prices, in the database: all trades, and what the screens show.

research/orb/backtest.py works it out, and the app comes with the sums that the screens need. They
are stored when those in the database are of other rules. The trades themselves, about half a
million, are only on the laptop that made them: research/orb/store.py stores them.
"""

import asyncio
import gzip
import json
from datetime import datetime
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
    return made[1]


async def results(pool: asyncpg.Pool, key: str) -> str:
    """One of the stored sums, as JSON."""
    await refresh(pool)
    return await pool.fetchval(
        "SELECT results FROM backtest_results WHERE strategy = 'orb' AND key = $1", key
    )
