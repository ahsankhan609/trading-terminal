"""Collects the alerts of all parts of the app, and keeps them for the bell of the page.

The server takes them itself, because no page may be open when they come.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from pydantic import BaseModel

from .calendar_alerts import Alert
from .database import Database
from .jobs import DATABASE_ERRORS
from .news import Headline
from .tasks import Notice

log = logging.getLogger(__name__)

SECONDS = 2.0
KEPT = timedelta(days=90)
LISTED = 100
CLEAR = 0.2  # less than this says nothing about the direction, as in Mood.tsx
SYMBOLS = 4


class Note(BaseModel):
    title: str
    lines: list[str]
    about: str


class Notification(Note):
    id: int
    at: datetime
    seen: bool


def of_news(items: list[Headline]) -> list[Note]:
    """One for all: what the most important says, and how many more there are."""
    if not items:
        return []
    first, *rest = sorted(items, key=lambda item: item.impact or 0, reverse=True)
    moods = [
        f"{symbol} {'▲ +' if mood > 0 else '▼ −'}{abs(mood):.2f}"
        for symbol, mood in zip(first.symbols, first.moods, strict=True)
        if mood is not None and abs(mood) >= CLEAR
    ][:SYMBOLS]
    if not moods and first.others:
        moods = [*first.others[:SYMBOLS], "not in your watchlist"]
    more = f"{len(rest)} more urgent {'item' if len(rest) == 1 else 'items'}" if rest else ""
    lines = ["   ".join(moods), " · ".join(part for part in (first.publisher, more) if part)]
    return [
        Note(title=first.title, lines=[line for line in lines if line], about=f"news:{first.id}")
    ]


def of_alert(alert: Alert) -> Note:
    about = "calendar"
    if alert.event_id:
        about = f"event:{alert.event_id}"
    elif alert.macro:
        about = f"macro:{alert.macro}"
    return Note(title=alert.title, lines=alert.lines, about=about)


def of_notice(notice: Notice) -> Note:
    return Note(title=notice.title, lines=[notice.message], about=notice.about)


class Bell:
    def __init__(
        self, database: Database, sources: list[Callable[[], Awaitable[list[Note]]]]
    ) -> None:
        self._database = database
        self._sources = sources
        self._held: list[Note] = []  # taken, and not written down yet
        self.newest = 0  # the id of the last one
        self.unseen = 0

    async def run(self) -> None:
        """Run until cancelled."""
        while True:
            try:
                await self.look()
            except DATABASE_ERRORS:
                pass  # what was taken is held until the database is back
            except Exception:
                log.exception("An alert could not be made")
            await asyncio.sleep(SECONDS)

    async def look(self) -> None:
        try:
            for take in self._sources:
                self._held += await take()
        finally:
            await self._write()

    async def _write(self) -> None:
        db = self._database.pool
        if self._held:
            async with db.acquire() as conn, conn.transaction():
                for note in self._held:
                    await conn.execute(
                        "INSERT INTO notifications (title, lines, about) VALUES ($1, $2, $3)",
                        note.title,
                        note.lines,
                        note.about,
                    )
                await conn.execute(
                    "DELETE FROM notifications WHERE at < now() - $1::interval", KEPT
                )
            self._held = []
        row = await db.fetchrow(
            "SELECT coalesce(max(id), 0) AS newest, count(*) FILTER (WHERE NOT seen) AS unseen"
            " FROM notifications"
        )
        self.newest, self.unseen = row["newest"], row["unseen"]

    async def list(self) -> list[Notification]:
        """The newest first."""
        rows = await self._database.pool.fetch(
            "SELECT id, at, title, lines, about, seen FROM notifications ORDER BY id DESC LIMIT $1",
            LISTED,
        )
        return [Notification(**row) for row in rows]

    async def mark_seen(self, last: int) -> None:
        """All until this one: a newer one may have come while the list was open."""
        await self._database.pool.execute(
            "UPDATE notifications SET seen = true WHERE id <= $1 AND NOT seen", last
        )
        await self._write()
