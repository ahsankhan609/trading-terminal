"""Chart layouts that the user saved under a name, such as "Gold macro"."""

from typing import Annotated, Literal

import asyncpg
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .charts import Timeframe


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Study(_Strict):
    """An indicator on a chart, with its own inputs and one colour for each line."""

    key: str
    id: str
    inputs: dict[str, float]
    colours: list[str]


class Cell(_Strict):
    symbol: str
    timeframe: Timeframe
    studies: list[Study]


class Sync(_Strict):
    """What all charts of a layout have in common."""

    symbol: bool
    timeframe: bool
    crosshair: bool
    range: bool


class Content(_Strict):
    grid: Literal["1", "2h", "2v", "3", "4", "1+3"]
    cells: Annotated[list[Cell], Field(min_length=1, max_length=4)]
    sync: Sync


class Layout(Content):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class SavedLayout(Layout):
    id: int


def _saved(row: asyncpg.Record) -> SavedLayout:
    return SavedLayout(id=row["id"], name=row["name"], **row["content"])


async def load_all(pool: asyncpg.Pool) -> list[SavedLayout]:
    rows = await pool.fetch("SELECT id, name, content FROM chart_layouts ORDER BY lower(name)")
    return [_saved(r) for r in rows]


async def save(pool: asyncpg.Pool, layout: Layout) -> SavedLayout:
    """A layout with the same name is replaced. Capital letters make no difference."""
    row = await pool.fetchrow(
        "INSERT INTO chart_layouts (name, content) VALUES ($1, $2)"
        " ON CONFLICT (lower(name)) DO UPDATE"
        " SET name = excluded.name, content = excluded.content, updated_at = now()"
        " RETURNING id, name, content",
        layout.name,
        layout.model_dump(exclude={"name"}),
    )
    return _saved(row)


async def delete(pool: asyncpg.Pool, layout_id: int) -> None:
    await pool.execute("DELETE FROM chart_layouts WHERE id = $1", layout_id)
