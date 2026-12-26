"""What the app does in the background: its state, its progress, and what happened lately.

The work itself is elsewhere. This only looks at it, every few seconds, and keeps a short history.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Literal

import asyncpg
from pydantic import BaseModel

from .ai import Worker
from .database import Database, DatabaseUnavailable
from .gaps import holidays
from .jobs import Job
from .news import News
from .prices import Prices

log = logging.getLogger(__name__)

LOOK_SECONDS = 3.0
COUNT_EVERY = timedelta(seconds=30)  # counting the news is slow, so less often when nobody looks
KEEP = timedelta(days=7)
WORTH_NOTING = timedelta(seconds=60)  # shorter problems solve themselves
ALERT_AFTER = {"prices": timedelta(minutes=10)}
ALERT_OTHERS = timedelta(minutes=30)
SPEED = timedelta(minutes=10)  # the time over which the speed is measured
DATABASE_ERRORS = (DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError)

State = Literal["working", "idle", "waiting", "paused", "off", "error"]


class Task(BaseModel):
    id: str
    name: str
    about: str
    state: State
    message: str = ""
    done: int | None = None
    total: int | None = None
    unit: str = ""
    per_minute: float | None = None
    seconds_left: int | None = None
    last: datetime | None = None
    next: datetime | None = None
    can_pause: bool = True
    can_run: bool = False


class Day(BaseModel):
    task: str
    day: date
    done: int


class Problem(BaseModel):
    task: str
    message: str
    started_at: datetime
    ended_at: datetime | None


class TaskHistory(BaseModel):
    days: list[Day]
    problems: list[Problem]


class Notice(BaseModel):
    title: str
    message: str
    about: Literal["tasks", "backup"] = "tasks"  # what a click opens


def markets_are_open(now: datetime) -> bool:
    """Roughly: not at the weekend, on a holiday, or in the daily break around 22:00 UTC."""
    if now.date() in holidays(now.year, banks=False) or 20 <= now.hour <= 23:
        return False
    return now.weekday() < 5


class Tasks:
    def __init__(
        self, database: Database, prices: Prices, news: News, workers: list[Worker], jobs: list[Job]
    ) -> None:
        self._database = database
        self._prices = prices
        self._news = news
        self._workers = {w.id: w for w in workers}
        self._jobs = {j.id: j for j in jobs}
        self._failing: dict[str, tuple[datetime, str]] = {}  # since when, and why
        self._noted: dict[str, int] = {}  # the row of each of these problems
        self._states: dict[str, str] = {}
        self._told: set[str] = set()  # and those that Windows has shown
        self._notices: list[Notice] = []
        self.alerts = True
        self.list: list[Task] = []
        self._counts: dict[str, tuple[int, int, float]] = {}  # done, waiting, speed
        self._counted_at = datetime.min.replace(tzinfo=UTC)
        self._seen_at = self._counted_at
        self._older = (0, 0)

    def seen(self) -> list[Task]:
        """The list, for a page that shows it: from now on it is counted each time."""
        self._seen_at = datetime.now(UTC)
        return self.list

    @property
    def waiting(self) -> int:
        """Notices that Windows should show."""
        return len(self._notices)

    def tell(self, notice: Notice) -> None:
        self._notices.append(notice)

    def take_notices(self) -> list[Notice]:
        notices, self._notices = self._notices, []
        return notices

    @property
    def summary(self) -> str:
        """One line for the bar at the bottom."""
        if failing := [t for t in self.list if t.state == "error"]:
            more = f" and {len(failing) - 1} more" if len(failing) > 1 else ""
            return f"Problem: {failing[0].name}{more}"
        for task in self.list:
            if task.state == "working" and task.total and task.done is not None:
                if task.done < task.total:
                    return f"{task.name} {task.done * 100 // task.total}%"
            elif task.state == "working" and task.id in self._jobs:
                return f"{task.name}: {task.message}"
        return ""

    async def run(self) -> None:
        """Run until cancelled."""
        await self._forget_open_problems()
        while True:
            with contextlib.suppress(*DATABASE_ERRORS):
                now = datetime.now(UTC)
                watched = now - self._seen_at < 3 * timedelta(seconds=LOOK_SECONDS)
                await self.look(count=watched or now - self._counted_at >= COUNT_EVERY)
            await asyncio.sleep(LOOK_SECONDS)

    async def look(self, count: bool = True) -> None:
        if count or not self._counts:
            self._counts = {w.id: await self._count(w) for w in self._workers.values()}
            self._older = await self._news.older_progress()
            self._counted_at = datetime.now(UTC)
        self.list = [
            self._live_prices(),
            self._price_history(),
            self._new_news(),
            self._older_news(),
            *[self._worker(w) for w in self._workers.values()],
            *[self._job(j) for j in self._jobs.values()],
        ]
        self._log_changes()
        await self._note_problems(datetime.now(UTC))

    # ------------------------------------------------------------- the tasks
    def _live_prices(self) -> Task:
        snapshot = self._prices.snapshot()
        broker = snapshot.brokers[0]
        state: State = "error"
        if broker.state in ("ok", "downloading"):
            state = "working" if any(q.state == "live" for q in snapshot.quotes) else "idle"
        elif broker.state in ("connecting", "busy"):
            state = "waiting"
        live = sum(q.state in ("live", "delayed") for q in snapshot.quotes)
        message = broker.message
        if state in ("working", "idle"):
            message = f"{live} of {len(snapshot.quotes)} instruments are trading now"
        return Task(
            id="prices",
            name="Live prices",
            about=f"From {broker.name} and Yahoo Finance",
            state=state,
            message=message,
            last=max((q.time for q in snapshot.quotes), default=None),
            can_pause=False,
        )

    def _price_history(self) -> Task:
        snapshot = self._prices.snapshot()
        history, broker = snapshot.history, snapshot.brokers[0]
        complete = history.total > 0 and history.done >= history.total
        state: State = "idle" if complete else "working"
        message = history.current or ("Complete. New candles are added." if complete else "")
        if history.current:
            state = "working"
        if history.paused:
            state, message = "paused", "New candles are still stored."
        elif self._prices.low_space and not complete:
            state = "error"
            message = "Less than 20 GB is free on this laptop, so older candles are not loaded."
        elif broker.state not in ("ok", "downloading"):
            state, message = "waiting", f"Waits for {broker.name}."
        return Task(
            id="history",
            name="Price history",
            about="Older candles for the charts, and a check for gaps",
            state=state,
            message=message,
            done=history.done,
            total=history.total,
            unit="charts complete",
        )

    def _new_news(self) -> Task:
        task = Task(
            id="news",
            name="New news",
            about="Asks each source every few minutes",
            state="working",
            can_run=True,
        )
        sources = [s for s in self._news.status() if s.state not in ("off", "no_key")]
        good = [s for s in sources if s.state == "ok"]
        bad = [s.name for s in sources if s.state == "error"]
        task.last = max((s.checked_at for s in sources if s.checked_at), default=None)
        task.next = self._news.next_check
        if self._news.paused:
            task.state, task.next = "paused", None
        elif not sources:
            task.state, task.message = "off", "All sources are switched off."
        elif bad and len(bad) > len(sources) / 2:
            task.state = "error"
            task.message = f"{len(bad)} of {len(sources)} sources do not answer."
        else:
            task.message = f"{len(good)} of {len(sources)} sources work"
            if bad:
                task.message += f". Not now: {', '.join(bad[:4])}" + ("…" if len(bad) > 4 else "")
            if len(good) + len(bad) >= len(sources):
                task.state = "idle"
        return task

    def _older_news(self) -> Task:
        done, total = self._older
        state: State = "idle" if done >= total else "working"
        if self._news.older_paused and state == "working":
            state = "paused"
        return Task(
            id="older_news",
            name="Older news",
            about="The last 30 days of the sources that offer them",
            state=state,
            message="Complete." if done >= total else "",
            done=done,
            total=total,
            unit="sources complete",
            can_pause=done < total,
        )

    async def _count(self, worker: Worker) -> tuple[int, int, float]:
        done, waiting = await worker.progress()
        speed = await self._database.pool.fetchval(
            f"SELECT count(*) FROM news WHERE {worker.column} > $1",  # noqa: S608
            datetime.now(UTC) - SPEED,
        ) / (SPEED.total_seconds() / 60)
        return done, waiting, speed

    def _worker(self, worker: Worker) -> Task:
        done, waiting, speed = self._counts[worker.id]
        status = worker.status()
        task = Task(
            id=worker.id,
            name=worker.task_name,
            about=worker.about,
            state="working" if waiting else "idle",
            message=status.message or ("" if waiting else "Up to date."),
            done=done,
            total=done + waiting,
            unit="stories",
            per_minute=round(speed, 1),
            last=status.checked_at,
            can_run=waiting > 0 and worker.can_hurry,
        )
        if status.state == "off":
            task.state = "paused"
        elif status.state == "no_key":
            task.state = "off"
        elif status.state == "error":
            task.state, task.next = "error", worker.goes_on_at
        elif status.state == "waiting" and worker.waits_for_limit:
            task.state, task.next = "waiting", worker.goes_on_at
        elif waiting and speed:
            task.seconds_left = round(waiting / speed * 60)
        return task

    @staticmethod
    def _job(job: Job) -> Task:
        state: State = "idle"
        message = job.result.get("message", "")
        if job.running:
            state, message = "working", job.doing
        elif job.error:
            state, message = "error", job.error
        elif not job.wanted():
            state, message = "off", "Not set up yet."
        elif job.paused:
            state = "paused"
        elif job.last is None:
            state, message = "waiting", "It runs for the first time soon after the start."
        return Task(
            id=job.id,
            name=job.name,
            about=job.about,
            state=state,
            message=message,
            last=job.last,
            next=job.next if state in ("idle", "waiting", "error") else None,
            can_run=not job.running,
        )

    def _log_changes(self) -> None:
        """Not from working to idle and back, which happens every few minutes."""
        for task in self.list:
            before = self._states.get(task.id)
            state = "running" if task.state in ("working", "idle") else task.state
            if before != state and (before or state != "running"):
                level = logging.WARNING if state == "error" else logging.INFO
                log.log(level, "%s: %s. %s", task.name, state, task.message)
            self._states[task.id] = state

    # -------------------------------------------------------- what went wrong
    async def _forget_open_problems(self) -> None:
        """Those from before the app was closed. Nobody knows when they ended."""
        while True:
            try:
                await self._database.pool.execute(
                    "UPDATE task_problems SET ended_at = now() WHERE ended_at IS NULL"
                )
                return
            except DATABASE_ERRORS:
                await asyncio.sleep(1)

    async def _note_problems(self, now: datetime) -> None:
        db = self._database.pool
        failing = {t.id: t for t in self.list if t.state == "error"}
        for task_id in self._failing.keys() - failing.keys():
            if row := self._noted.pop(task_id, None):
                await db.execute("UPDATE task_problems SET ended_at = now() WHERE id = $1", row)
            self._told.discard(task_id)
            del self._failing[task_id]
        for task_id, task in failing.items():
            since, message = self._failing.setdefault(task_id, (now, task.message))
            if now - since >= WORTH_NOTING and task_id not in self._noted:
                self._noted[task_id] = await db.fetchval(
                    "INSERT INTO task_problems (task, message, started_at)"
                    " VALUES ($1, $2, $3) RETURNING id",
                    task_id,
                    message,
                    since,
                )
            self._tell(task, now - since, now)
        await db.execute("DELETE FROM task_problems WHERE started_at < $1", now - KEEP)
        await db.execute("DELETE FROM task_counts WHERE hour < $1", now - KEEP)

    def _tell(self, task: Task, lasted: timedelta, now: datetime) -> None:
        if not self.alerts or task.id in self._told:
            return
        if lasted < ALERT_AFTER.get(task.id, ALERT_OTHERS):
            return
        if task.id == "prices" and not markets_are_open(now):
            return
        self._told.add(task.id)
        self._notices.append(Notice(title=f"{task.name} stopped", message=task.message))

    async def history(self, timezone: str) -> TaskHistory:
        """Numbers for each day in the user's time zone, and the problems."""
        db = self._database.pool
        since = datetime.now(UTC) - KEEP
        days = await db.fetch(
            "WITH counted AS ("
            " SELECT 'news' AS task, ingested_at AS at, 1 AS done FROM news WHERE ingested_at > $1"
            " UNION ALL SELECT 'sentiment', rated_at, 1 FROM news WHERE rated_at > $1"
            " UNION ALL SELECT 'comments', commented_at, 1 FROM news WHERE commented_at > $1"
            " UNION ALL SELECT task, hour, done FROM task_counts WHERE hour > $1)"
            " SELECT task, (at AT TIME ZONE $2)::date AS day, sum(done)::int AS done"
            " FROM counted GROUP BY 1, 2 ORDER BY 2 DESC, 1",
            since,
            timezone,
        )
        problems = await db.fetch(
            "SELECT task, message, started_at, ended_at FROM task_problems"
            " WHERE started_at > $1 ORDER BY started_at DESC LIMIT 100",
            since,
        )
        return TaskHistory(days=[Day(**d) for d in days], problems=[Problem(**p) for p in problems])

    # ------------------------------------------------------ what the user does
    def run_now(self, task_id: str) -> bool:
        actions: dict[str, Callable[[], None]] = {
            "news": self._news.check_now,
            **{id: w.run_now for id, w in self._workers.items()},
            **{id: j.run_now for id, j in self._jobs.items()},
        }
        if (action := actions.get(task_id)) is None:
            return False
        action()
        return True

    def set_paused(self, paused: set[str]) -> None:
        self._news.paused = "news" in paused
        self._news.older_paused = "older_news" in paused
        for job in self._jobs.values():
            job.paused = job.id in paused
