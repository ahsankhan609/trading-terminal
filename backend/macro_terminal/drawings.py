"""The user's drawings on the charts, and the looks saved for new ones.

Only the interface knows what a shape means, so here it is any JSON.
"""

from typing import Annotated, Any

import asyncpg
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Tool = Annotated[str, StringConstraints(pattern="^[a-z]{1,20}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]


class Drawings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    shapes: Annotated[list[dict[str, Any]], Field(max_length=2000)]


class Template(BaseModel):
    """Without a name, it is what new drawings of this tool look like."""

    model_config = ConfigDict(extra="forbid")

    tool: Tool
    name: Name
    content: dict[str, Any]


async def load(db: asyncpg.Pool, instrument_id: int) -> list[dict[str, Any]] | None:
    """None when none were ever saved, which is not the same as all removed."""
    return await db.fetchval(
        "SELECT shapes FROM chart_drawings WHERE instrument_id = $1", instrument_id
    )


async def save(db: asyncpg.Pool, instrument_id: int, shapes: list[dict[str, Any]]) -> None:
    await db.execute(
        "INSERT INTO chart_drawings (instrument_id, shapes) VALUES ($1, $2)"
        " ON CONFLICT (instrument_id) DO UPDATE SET shapes = $2, updated_at = now()",
        instrument_id,
        shapes,
    )


async def templates(db: asyncpg.Pool) -> list[Template]:
    rows = await db.fetch(
        "SELECT tool, name, content FROM drawing_templates ORDER BY tool, lower(name)"
    )
    return [Template(**row) for row in rows]


async def save_template(db: asyncpg.Pool, template: Template) -> None:
    await db.execute(
        "INSERT INTO drawing_templates (tool, name, content) VALUES ($1, $2, $3)"
        " ON CONFLICT (tool, name) DO UPDATE SET content = $3, updated_at = now()",
        template.tool,
        template.name,
        template.content,
    )


async def delete_template(db: asyncpg.Pool, tool: str, name: str) -> None:
    await db.execute("DELETE FROM drawing_templates WHERE tool = $1 AND name = $2", tool, name)
