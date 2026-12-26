"""Urgent news to tell the user. The bell takes it from here."""

import asyncio
from datetime import UTC, datetime, timedelta

from macro_terminal.database import Database
from macro_terminal.news import Headline, headlines_by_id

YOUNG = timedelta(minutes=30)  # older news is not urgent any more
ARRIVED = timedelta(minutes=15)  # so that the start of the app does not bring a flood
UNRATED = timedelta(seconds=20)  # how long the model has to say that it is not urgent
VERY = 0.7  # the impact that news outside the watchlist needs: about one item in five days
GAP = 60.0  # seconds between two alerts: many sources write about one event

DUE = (
    " FROM news WHERE urgent AND alerted_at IS NULL AND read_at IS NULL"
    " AND published_at > $1 AND ingested_at > $2 AND (rated_at IS NOT NULL OR ingested_at < $3)"
    " AND (EXISTS (SELECT FROM news_instruments t JOIN instruments i ON i.id = t.instrument_id"
    "   WHERE t.news_id = news.id AND i.in_watchlist) OR ($4 AND impact >= $5::real))"
)


class Alerts:
    def __init__(self, database: Database) -> None:
        self._database = database
        self._next = 0.0
        self.on = True
        self.others = True  # also news outside the watchlist, when it is very important

    async def take(self) -> list[Headline]:
        """The ones to show now, the newest first. Each is given only once."""
        now = asyncio.get_running_loop().time()
        if not self.on or now < self._next:
            return []
        rows = await self._database.pool.fetch(
            "UPDATE news SET alerted_at = now() WHERE id IN (SELECT id" + DUE + ") RETURNING id",  # noqa: S608
            *self._given(),
        )
        if not rows:
            return []
        self._next = now + GAP
        return await headlines_by_id(self._database.pool, [r["id"] for r in rows])

    def _given(self) -> tuple[datetime, datetime, datetime, bool, float]:
        now = datetime.now(UTC)
        return now - YOUNG, now - ARRIVED, now - UNRATED, self.others, VERY
