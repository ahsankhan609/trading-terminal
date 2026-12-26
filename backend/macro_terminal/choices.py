"""The user's choices that the pages keep in the browser: open charts, indicators and the like."""

from datetime import datetime
from typing import Annotated

import asyncpg
from pydantic import BaseModel, Field, StringConstraints

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][\w:.#&+ -]{0,99}$")]
Value = Annotated[str, StringConstraints(max_length=300_000)]


class Choices(BaseModel):
    at: datetime | None  # of the newest change
    values: dict[str, str]


class Changes(BaseModel):
    values: Annotated[dict[Key, Value], Field(max_length=500)]


async def load(pool: asyncpg.Pool) -> Choices:
    rows = await pool.fetch("SELECT key, value, changed_at FROM browser_choices")
    return Choices(
        at=max((r["changed_at"] for r in rows), default=None),
        values={r["key"]: r["value"] for r in rows},
    )


async def save(pool: asyncpg.Pool, changes: Changes) -> datetime:
    return await pool.fetchval(
        "WITH new AS (INSERT INTO browser_choices (key, value)"
        " SELECT * FROM unnest($1::text[], $2::text[])"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value, changed_at = now()"
        " RETURNING changed_at) SELECT coalesce(max(changed_at), now()) FROM new",
        [*changes.values],
        [*changes.values.values()],
    )
