"""The Sentiment screen: how good or bad each news item is, and what the price did after it."""

from datetime import UTC, datetime, timedelta

import asyncpg
from pydantic import BaseModel

from .news import Filter, Headline, headlines
from .prices import Quote
from .ratings import CLEAR

# A price that moved less than this since the news, as a part of it, did not really move. 0.05 %.
STILL = 0.0005

MINUTE = timedelta(minutes=1)
BACK = timedelta(days=4)  # covers a weekend with a holiday
DAY = timedelta(hours=24)


def _price_before(instrument: str, at: str, first: str, last: str) -> str:
    """The close of the last candle that had ended at a time, and when it ended.

    Minutes can still be missing for some hours after the computer was off, when the candles of five
    minutes are there already. Without them a price of days ago would count as the last one.

    The limits on ts let the index do all the work. `first` and `last` are one span for the whole
    query, given as values: only then are the months of candles outside it left out before the query
    is planned, which is what makes it fast.
    """
    candles = " UNION ALL ".join(
        f"(SELECT c.bid_close AS price, c.ts + interval '{minutes} minutes' AS ended"  # noqa: S608
        f" FROM candles c WHERE c.instrument_id = {instrument} AND c.timeframe = '{minutes}m'"
        f" AND c.ts >= {first} AND c.ts <= {last}"
        f" AND c.ts <= {at} - interval '{minutes} minutes'"
        f" AND c.ts >= {at} - interval '4 days 1 minute'"
        " ORDER BY c.ts DESC LIMIT 1)"
        for minutes in (1, 5)
    )
    return f"SELECT price, ended FROM ({candles}) b ORDER BY ended DESC LIMIT 1"  # noqa: S608


class Rated(Headline):
    # The price before the news, and its time, one for each of the symbols.
    prices: list[float | None]
    price_times: list[datetime | None]


class Mood(BaseModel):
    """How many different stories of the last 24 hours were good, bad or neither."""

    symbol: str
    good: int
    bad: int
    neutral: int


async def rated(
    pool: asyncpg.Pool,
    *,
    everything: bool = False,
    symbol: str | None = None,
    against: list[Quote] | None = None,
    before: int | None = None,
    limit: int = 50,
) -> list[Rated]:
    """The newest first. With `against`, the quotes of now: only news the price did not follow."""
    if symbol:
        wanted = Filter(symbol=symbol, moves=False)
    else:
        wanted = Filter() if everything else Filter(watchlist=True, moves=False)
    if against is not None:
        wanted.ids = await _other_way(pool, against, symbol)
    found = await headlines(pool, wanted, before=before, limit=limit)
    prices = await _prices_before(pool, found)
    return [
        Rated(
            **item.model_dump(),
            prices=[prices.get((item.id, s), (None, None))[0] for s in item.symbols],
            price_times=[prices.get((item.id, s), (None, None))[1] for s in item.symbols],
        )
        for item in found
    ]


async def _prices_before(
    pool: asyncpg.Pool, items: list[Headline]
) -> dict[tuple[int, str], tuple[float, datetime]]:
    """For all items of a page at once."""
    asked = [(item.id, symbol, item.published_at) for item in items for symbol in item.symbols]
    if not asked:
        return {}
    ids, symbols, times = map(list, zip(*asked, strict=True))
    before = _price_before("i.id", "a.at", "$4", "$5")
    rows = await pool.fetch(
        "SELECT a.id, a.symbol, p.price, p.ended"  # noqa: S608 - only our own words
        " FROM unnest($1::bigint[], $2::text[], $3::timestamptz[]) a(id, symbol, at)"
        " JOIN instruments i ON i.symbol = a.symbol AND i.in_watchlist"
        f" CROSS JOIN LATERAL ({before}) p",
        ids,
        symbols,
        times,
        min(times) - BACK - MINUTE,
        max(times),
    )
    return {(r["id"], r["symbol"]): (r["price"], r["ended"]) for r in rows}


async def _other_way(pool: asyncpg.Pool, quotes: list[Quote], symbol: str | None) -> list[int]:
    """News of the last 24 hours with a clear rating, after which the price went the other way.

    A price from before the news says nothing about it, such as that of a closed market.
    """
    now = datetime.now(UTC)
    before = _price_before("i.id", "n.published_at", "$8", "$9")
    rows = await pool.fetch(
        "SELECT DISTINCT n.id FROM news n"  # noqa: S608 - only our own words
        " JOIN news_instruments t ON t.news_id = n.id AND t.direct"
        " JOIN instruments i ON i.id = t.instrument_id AND i.in_watchlist"
        " JOIN unnest($1::text[], $2::float8[], $3::timestamptz[]) q(symbol, bid, at)"
        "  ON q.symbol = i.symbol AND q.at > n.published_at"
        f" CROSS JOIN LATERAL ({before}) p"
        " WHERE n.published_at > $7"
        " AND ($4::text IS NULL OR i.symbol = $4) AND abs(t.sentiment) >= $5::real"
        " AND sign(t.sentiment) * (q.bid / p.price - 1) <= -$6::float8",
        [q.symbol for q in quotes],
        [q.bid for q in quotes],
        [q.time for q in quotes],
        symbol,
        CLEAR,
        STILL,
        now - DAY,
        now - DAY - BACK - MINUTE,
        now,
    )
    return [r["id"] for r in rows]


async def moods(pool: asyncpg.Pool) -> list[Mood]:
    """One for each instrument of the watchlist, in its order.

    Several items of one story count as one, with their average rating.
    """
    rows = await pool.fetch(
        "WITH stories AS ("
        " SELECT t.instrument_id, avg(t.sentiment) AS mood FROM news n"
        " JOIN news_instruments t ON t.news_id = n.id"
        " WHERE n.published_at > now() - interval '24 hours' AND t.direct"
        " AND t.sentiment IS NOT NULL"
        " GROUP BY t.instrument_id, coalesce(n.story, n.id))"
        " SELECT i.symbol, count(*) FILTER (WHERE s.mood >= $1::real)::int AS good,"
        " count(*) FILTER (WHERE s.mood <= -$1::real)::int AS bad,"
        " count(*) FILTER (WHERE abs(s.mood) < $1::real)::int AS neutral"
        " FROM instruments i LEFT JOIN stories s ON s.instrument_id = i.id"
        " WHERE i.in_watchlist GROUP BY i.id ORDER BY i.sort_order",
        CLEAR,
    )
    return [Mood(**r) for r in rows]
