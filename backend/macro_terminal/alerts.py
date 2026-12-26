"""Urgent news that Windows should show. The main window takes it from here and shows it."""

import asyncio
from datetime import UTC, datetime, timedelta

import asyncpg

from macro_terminal.database import Database, DatabaseUnavailable
from macro_terminal.news import Headline, headlines_by_id

SECONDS = 2.0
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
        self.waiting = 0  # items that can be taken now

    async def run(self) -> None:
        """Run until cancelled."""
        while True:
            try:
                await self.look()
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                self.waiting = 0
            await asyncio.sleep(SECONDS)

    async def look(self) -> None:
        if not self.on or asyncio.get_running_loop().time() < self._next:
            self.waiting = 0
        else:
            self.waiting = await self._database.pool.fetchval(
                "SELECT count(*)" + DUE, *self._given()
            )

    async def take(self) -> list[Headline]:
        """The ones to show now, the newest first. Each is given only once."""
        now = asyncio.get_running_loop().time()
        if not self.on or now < self._next:
            return []
        self.waiting = 0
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
