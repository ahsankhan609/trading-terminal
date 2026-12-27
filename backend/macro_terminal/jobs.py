"""Work that is done once a day or week, also when the app was closed at the usual time."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg

from .database import Database, DatabaseUnavailable

log = logging.getLogger(__name__)

EVERY = timedelta(days=1)
AFTER_START = 300.0  # seconds, because the start of the app has enough to do
RETRY = 1800.0
DATABASE_ERRORS = (DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError)


class JobFailed(Exception):
    """The message is written for the user."""


class Job:
    id: str
    name: str
    about: str
    after_start = AFTER_START
    quiet = False  # not written into the log each time

    def __init__(self, database: Database) -> None:
        self._database = database
        self._now = asyncio.Event()
        self.paused = False
        self.running = False
        self.doing = ""  # what it does at the moment
        self.error = ""
        self.last: datetime | None = None
        self.next: datetime | None = None
        self.result: dict[str, Any] = {}

    async def work(self) -> dict[str, Any]:
        """Do it, and return what is worth keeping. Raises JobFailed."""
        raise NotImplementedError

    def wanted(self) -> bool:
        """False when there is nothing set up for it."""
        return True

    def after(self, last: datetime) -> datetime:
        """When it is due again."""
        return last + EVERY

    def run_now(self) -> None:
        self._now.set()

    async def run(self) -> None:
        """Run until cancelled."""
        await self._restore()
        self.next = self._due(datetime.now(UTC) + timedelta(seconds=self.after_start))
        while True:
            wait = (self.next - datetime.now(UTC)).total_seconds()
            with contextlib.suppress(TimeoutError):
                # A computer that slept wakes up later than planned, so look at the clock often.
                # A job that is due but paused waits a whole minute too.
                await asyncio.wait_for(self._now.wait(), min(wait, 60.0) if wait > 0 else 60.0)
            asked = self._now.is_set()
            self._now.clear()
            due = datetime.now(UTC) >= self.next and not self.paused and self.wanted()
            if asked or due:
                await self.once()

    async def once(self) -> None:
        self.running, self.error = True, ""
        now = datetime.now(UTC)
        try:
            result = await self.work()
            await self._database.pool.execute(
                "INSERT INTO task_runs (task, last_ok, result) VALUES ($1, $2, $3)"
                " ON CONFLICT (task) DO UPDATE SET last_ok = $2, result = $3",
                self.id,
                now,
                result,
            )
            self.last, self.result = now, result
            self.next = self.after(now)
            if not self.quiet:
                log.info("%s: %s", self.name, result.get("message", "done"))
        except JobFailed as exc:
            self.error = str(exc)
        except DATABASE_ERRORS:
            self.error = "The database was not there."
        except Exception as exc:
            log.exception("%s failed", self.id)
            self.error = f"It failed ({type(exc).__name__}). Details are in the log."
        finally:
            self.running, self.doing = False, ""
        if self.error:
            log.warning("%s: %s", self.id, self.error)
            self.next = datetime.now(UTC) + timedelta(seconds=RETRY)

    def _due(self, earliest: datetime) -> datetime:
        return max(earliest, self.after(self.last)) if self.last else earliest

    async def _restore(self) -> None:
        while True:
            try:
                row = await self._database.pool.fetchrow(
                    "SELECT last_ok, result FROM task_runs WHERE task = $1", self.id
                )
                break
            except DATABASE_ERRORS:
                await asyncio.sleep(1)
        if row:
            self.last, self.result = row["last_ok"], row["result"] or {}
