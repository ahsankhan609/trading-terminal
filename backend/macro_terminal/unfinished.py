"""Reports that are not finished yet, so that they go on after a restart of the app."""

import contextlib
from datetime import timedelta
from typing import NamedTuple

import asyncpg

MACRO = "report"  # the topic of the macro report. All others are explained by analyst.py
OLDEST = timedelta(days=3)


class Wanted(NamedTuple):
    topic: str
    title: str
    symbols: list[str]


async def remember(
    db: asyncpg.Pool, topic: str, title: str = "", symbols: list[str] | None = None
) -> None:
    with contextlib.suppress(asyncpg.PostgresError, asyncpg.InterfaceError, OSError):
        await db.execute(
            "INSERT INTO ai_waiting (topic, title, symbols) VALUES ($1, $2, $3)"
            " ON CONFLICT (topic) DO UPDATE SET title = $2, symbols = $3",
            topic,
            title,
            symbols or [],
        )


async def forget(db: asyncpg.Pool, topic: str) -> None:
    with contextlib.suppress(asyncpg.PostgresError, asyncpg.InterfaceError, OSError):
        await db.execute("DELETE FROM ai_waiting WHERE topic = $1", topic)


async def wanted(db: asyncpg.Pool) -> list[Wanted]:
    await db.execute("DELETE FROM ai_waiting WHERE asked_at < now() - $1::interval", OLDEST)
    rows = await db.fetch("SELECT topic, title, symbols FROM ai_waiting ORDER BY asked_at")
    return [Wanted(**r) for r in rows]
