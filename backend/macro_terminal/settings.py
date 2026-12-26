"""User preferences, stored in the settings table. API keys are never stored here."""

from typing import Literal
from zoneinfo import available_timezones

import asyncpg
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .ai_models import clean


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timezone: str | None = None  # None until the app detects it from Windows on first run
    accent: Literal["blue", "amber", "orange", "green"] = "blue"
    font_size: int = Field(default=13, ge=11, le=17)
    movement: Literal["off", "calm", "lively"] = "calm"  # of the pages
    history_paused: bool = False  # stops loading older candles; new ones are still stored

    news_off: list[str] = []  # news sources that are switched off
    alerts: bool = True  # Windows shows urgent news
    alert_others: bool = True  # and very important news outside the watchlist
    alert_sound: bool = True
    alert_soon: bool = True  # 15 minutes before an important event
    alert_results: bool = True  # and when its result is there
    alert_morning: bool = True  # and what the day brings, at 8:00
    alert_macro: bool = True  # chances of the Fed, big traders at an extreme, and stress
    alert_problems: bool = True  # and when a background task has stopped for long
    alert_backup: bool = True  # and when the weekly backup is ready to be copied

    ai_models: dict[str, list[str]] = {}  # for each job, when the user chose other ones

    paused_tasks: list[str] = []  # only those without a setting of their own
    backup_cloud: Literal["google", "onedrive", "dropbox"] | None = None

    @field_validator("ai_models")
    @classmethod
    def _models_that_fit(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        return clean(value)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str | None) -> str | None:
        if value is not None and value not in available_timezones():
            raise ValueError("unknown timezone")
        return value


async def load_settings(pool: asyncpg.Pool) -> AppSettings:
    rows = await pool.fetch("SELECT key, value FROM settings")
    known = {r["key"]: r["value"] for r in rows if r["key"] in AppSettings.model_fields}
    return AppSettings.model_validate(known)


async def save_settings(pool: asyncpg.Pool, changes: dict) -> AppSettings:
    """Validate and store only the given keys; other settings keep their values."""
    validated = AppSettings.model_validate(changes).model_dump(include=set(changes))
    async with pool.acquire() as conn:
        await conn.executemany(
            "INSERT INTO settings (key, value) VALUES ($1, $2)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()",
            list(validated.items()),
        )
    return await load_settings(pool)
