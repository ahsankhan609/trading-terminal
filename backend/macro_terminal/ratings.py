"""Whether the ratings of the news are any good: what the price did in the hour and the day after.

The price just before the news is compared with the ones an hour and a day later, from the
one-minute candles. News that came while the market was closed is left out, and so is an hour or a
day that ends then. Everything is kept, for the models that learn from it later.
"""

import math
from bisect import bisect_right
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import asyncpg
from pydantic import BaseModel

from .calendar_alerts import by_luck
from .jobs import Job

EVERY = timedelta(hours=1)
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
MINUTE = timedelta(minutes=1)
BACK = timedelta(days=9)  # the candles may be loaded some days later, when the app was closed
OLDEST_PRICE = timedelta(minutes=10)  # else the market was closed
CLEAR = 0.2  # a rating that says something, as in Mood.tsx
FEWEST, FEWEST_DAYS = 30, 10  # calls and days, or a percentage says nothing
LUCK = 0.05

Prices = tuple[list[datetime], list[float]]  # when each candle ended, and its close


def price_at(prices: Prices, at: datetime) -> float | None:
    ends, closes = prices
    n = bisect_right(ends, at) - 1
    return closes[n] if n >= 0 and at - ends[n] <= OLDEST_PRICE else None


class RatingCheck(Job):
    id = "ratings"
    name = "Check of the ratings"
    about = "Compares the ratings of the news with what prices did after it, each hour"

    def after(self, last: datetime) -> datetime:
        return last + EVERY

    async def work(self) -> dict[str, Any]:
        db, now = self._database.pool, datetime.now(UTC)
        rows = await db.fetch(
            "SELECT t.news_id, t.instrument_id, n.published_at, m.price,"
            " coalesce(m.model, n.rating_model) AS model, coalesce(m.rating, t.sentiment) AS rating"
            " FROM news n JOIN news_instruments t ON t.news_id = n.id"
            " JOIN instruments i ON i.id = t.instrument_id"
            " LEFT JOIN news_moves m USING (news_id, instrument_id)"
            " WHERE n.published_at BETWEEN $1 AND $2 AND i.in_watchlist"
            " AND t.sentiment IS NOT NULL AND n.rating_model IS NOT NULL"
            " AND (m.after_hour IS NULL OR m.after_day IS NULL)",
            now - BACK,
            now - HOUR,
        )
        if not rows:
            return {"message": "Nothing new to compare"}
        prices = await self._prices(
            {r["instrument_id"] for r in rows},
            min(r["published_at"] for r in rows) - OLDEST_PRICE,
        )
        found = []
        for r in rows:
            at, its = r["published_at"], prices.get(r["instrument_id"], ([], []))
            price = r["price"] or price_at(its, at)
            hour, day = price_at(its, at + HOUR), price_at(its, at + DAY)
            if price and (hour or day):
                key = (r["news_id"], r["instrument_id"])
                found.append((*key, r["model"], r["rating"], at, price, hour, day))
        await db.executemany(
            "INSERT INTO news_moves VALUES ($1, $2, $3, $4, $5, $6, $7, $8)"
            " ON CONFLICT (news_id, instrument_id) DO UPDATE SET"
            " after_hour = coalesce(news_moves.after_hour, $7),"
            " after_day = coalesce(news_moves.after_day, $8)",
            found,
        )
        return {"message": f"{len(found)} ratings compared with prices"}

    async def _prices(self, instruments: set[int], since: datetime) -> dict[int, Prices]:
        found: dict[int, Prices] = defaultdict(lambda: ([], []))
        for row in await self._database.pool.fetch(
            "SELECT instrument_id, ts, bid_close FROM candles WHERE timeframe = '1m'"
            " AND instrument_id = ANY($1) AND ts > $2 ORDER BY ts",
            list(instruments),
            since,
        ):
            ends, closes = found[row["instrument_id"]]
            ends.append(row["ts"] + MINUTE)
            closes.append(row["bid_close"])
        return found


class Record(BaseModel):
    """How often one model, website or author was right."""

    model: str  # or the name of the website or author
    after: Literal["hour", "day"]
    calls: int
    days: int  # different ones
    right: int
    average: float  # percent that the price went the way of the rating
    luck: bool  # could be chance alone
    few: bool


async def records(db: asyncpg.Pool, by: str = "m.model", only: str | None = None) -> list[Record]:
    """`by` is what the ratings belong to, a column. `only` is one of its values.

    Items about the same instrument in the same hour, or day, are one call and not many.

    They share one move of the price, and would make luck look like skill.
    """
    found = []
    for after in ("hour", "day"):
        rows = await db.fetch(
            f"SELECT {by} AS model, m.instrument_id,"  # noqa: S608
            " date_trunc($2, m.published_at) AS span,"
            f" avg(m.rating) AS rating, avg(m.after_{after} / m.price - 1) * 100 AS move"
            " FROM news_moves m JOIN news n ON n.id = m.news_id"
            f" WHERE abs(m.rating) >= $1 AND m.after_{after} IS NOT NULL"
            f" AND {by} IS NOT NULL AND ($3::text IS NULL OR {by} = $3)"
            " GROUP BY 1, 2, 3",
            CLEAR,
            after,
            only,
        )
        calls: dict[str, list[tuple[date, float]]] = defaultdict(list)
        for row in rows:
            # Items that did not agree say nothing, and one that did not move is neither.
            if abs(row["rating"]) >= CLEAR and row["move"]:
                its_way = math.copysign(1, row["rating"]) * row["move"]
                calls[row["model"]].append((row["span"].date(), its_way))
        for model, its in calls.items():
            right, count = sum(move > 0 for _, move in its), len(its)
            days = len({day for day, _ in its})
            found.append(
                Record(
                    model=model,
                    after=after,
                    calls=count,
                    days=days,
                    right=right,
                    average=sum(move for _, move in its) / count,
                    luck=by_luck(max(right, count - right), count) > LUCK,
                    few=count < FEWEST or days < FEWEST_DAYS,
                )
            )
    return sorted(found, key=lambda r: (r.model, r.after == "day"))
