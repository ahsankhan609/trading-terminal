"""The grid of the Dashboard: which session suits which instrument.

It reads the trades themselves, so a new signal or a new backtest shows without any other step.
"""

import asyncio
from datetime import date
from typing import Annotated, Literal

from fastapi import FastAPI, Query

from . import session_grid
from .database import Database
from .trading_page import GROUP, Group, Period

SHARES = 0  # no instrument has this number
NEW = date(2025, 9, 1)  # from here on the currencies have candles of IC Markets
TABLES = {"live": "signals", "backtest": "backtest_trades"}
CLOSED = "t.result IN ('win', 'half', 'loss')"  # not open, and not cancelled by a share split
WON = "t.result IN ('win', 'half')"


def add_routes(app: FastAPI, database: Database) -> None:
    # Half a million trades take some seconds to add up, and change only with a new backtest.
    known: dict[tuple, session_grid.Grid] = {}

    @app.get("/strategies/orb/grid")
    async def strategy_grid(
        source: Literal["live", "backtest"] = "live",
        days: Annotated[int, Query(ge=0, le=3650)] = 0,  # 0: all. Only of live signals
        period: Period = "",  # only of the backtest
        session: Literal["", "asia", "london", "new-york"] = "",
        side: Literal["", "buy", "sell"] = "",
        kind: Group = "",
    ) -> session_grid.Grid:
        """All shares are one instrument, unless only shares are asked for."""
        live = source == "live"
        key = ()
        if not live:
            tested = await database.pool.fetchval(
                "SELECT tested_at FROM backtests WHERE strategy = 'orb'"
            )
            key = tested, period, session, side, kind
            if key in known:
                return known[key]
        found = await database.pool.fetch(
            "SELECT id, symbol, name, kind FROM trade_markets m"  # noqa: S608
            f" WHERE $1 = '' OR {GROUP} = $1",
            kind,
        )
        names = {m["id"]: (m["symbol"], m["name"]) for m in found}
        together = [m["id"] for m in found if m["kind"] == "share"] if kind != "share" else []
        names[SHARES] = "Shares", "All shares together"
        rows = await database.pool.fetch(
            # Without a join: on half a million trades that is much quicker.
            f"SELECT CASE WHEN t.market_id = ANY($4::int[]) THEN {SHARES} ELSE t.market_id END"  # noqa: S608
            " AS market, t.session, t.day, count(*) AS signals,"
            " count(*) FILTER (WHERE t.result = 'win') AS wins,"
            " count(*) FILTER (WHERE t.result = 'half') AS halves,"
            " count(*) FILTER (WHERE t.result = 'loss') AS losses,"
            f" coalesce(sum(t.r) FILTER (WHERE {CLOSED} AND t.r > 0), 0) AS earned,"
            f" coalesce(sum(t.r) FILTER (WHERE {CLOSED} AND t.r < 0), 0) AS lost,"
            f" count(*) FILTER (WHERE {CLOSED} AND t.side = 1) AS buys,"
            f" count(*) FILTER (WHERE {WON} AND t.side = 1) AS buys_won,"
            f" coalesce(sum(t.r) FILTER (WHERE {CLOSED} AND t.side = 1), 0) AS buys_r"
            f" FROM {TABLES[source]} t"
            " WHERE ($1 = 0 OR t.at >= now() - make_interval(days => $1))"
            " AND ($2 = '' OR t.session = $2) AND ($3 = 0 OR t.side = $3)"
            " AND t.market_id = ANY($7::int[])"
            " AND ($5 = '' OR (t.day < $6) = ($5 = 'old'))"
            " GROUP BY 1, 2, 3",
            days if live else 0,
            session,
            {"": 0, "buy": 1, "sell": -1}[side],
            together,
            "" if live else period,
            NEW,
            [m["id"] for m in found],
        )
        grid = await asyncio.to_thread(
            lambda: session_grid.grid([session_grid.Day(*names[row[0]], *row[1:]) for row in rows])
        )
        # Empty: the trades of this backtest are not stored yet, and can come at any moment.
        if not live and grid.cells:
            if any(old[0] != key[0] for old in known):
                known.clear()
            known[key] = grid
        return grid
