"""How far each instrument is: its candles, its news, and the ratings and comments of that news."""

import asyncpg
from pydantic import BaseModel

from .candles import STEPS
from .comments import CLEAR
from .comments import OLDEST as COMMENTED
from .news import OLDEST


class Prepared(BaseModel):
    symbol: str
    name: str
    charts: int  # of the timeframes that are loaded, those that are complete
    charts_total: int
    candles: int
    news: int  # of the last 30 days
    rated: int
    important: int  # rated news of the last 7 days with a clear effect, which gets a comment
    explained: int
    first: bool = False  # the user wants it to be loaded first


async def overview(db: asyncpg.Pool, first: str | None) -> list[Prepared]:
    rows = await db.fetch(
        "SELECT i.symbol, i.name, h.charts, h.candles, n.* FROM instruments i"
        " CROSS JOIN LATERAL (SELECT count(*) FILTER (WHERE complete)::int AS charts,"
        "   coalesce(sum(candles), 0)::bigint AS candles FROM history"
        "   WHERE instrument_id = i.id) h"
        " CROSS JOIN LATERAL (SELECT count(*)::int AS news,"
        "   count(t.sentiment)::int AS rated,"
        "   count(*) FILTER (WHERE x.clear)::int AS important,"
        "   count(*) FILTER (WHERE x.clear AND n.commented_at IS NOT NULL)::int AS explained"
        "   FROM news_instruments t JOIN news n ON n.id = t.news_id"
        "   CROSS JOIN LATERAL (SELECT abs(t.sentiment) >= $3::real"
        "     AND n.published_at > now() - $2::interval AS clear) x"
        "   WHERE t.instrument_id = i.id AND n.published_at > now() - $1::interval) n"
        " WHERE i.in_watchlist ORDER BY i.sort_order",
        OLDEST,
        COMMENTED,
        CLEAR,
    )
    return [Prepared(**r, charts_total=len(STEPS), first=r["symbol"] == first) for r in rows]


async def loaded(db: asyncpg.Pool) -> dict[tuple[str, str], int]:
    """How much of the history is loaded, in percent, also after it left the watchlist."""
    rows = await db.fetch(
        "SELECT i.feed, coalesce(CASE i.feed WHEN 'yahoo' THEN i.yfinance_symbol"
        "  ELSE i.broker_symbol END, i.symbol) AS symbol,"
        " (count(*) FILTER (WHERE h.complete) * 100 / $1::int)::int AS share"
        " FROM instruments i JOIN history h ON h.instrument_id = i.id GROUP BY i.id",
        len(STEPS),
    )
    return {(r["feed"], r["symbol"]): min(100, r["share"]) for r in rows}
