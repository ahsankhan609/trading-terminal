"""The queue for the free AI models: it asks each one only as often as its limits allow.

Every request of the app waits here for its turn: first what the user has clicked, then new news,
then old news. Requests of a minute are counted over the last minute, and those of a day as Google
does: also the ones that got no answer, and from midnight in California. A model that was busy is
left alone for a while. Requests of other programs with the same key are not counted.
"""

import asyncio
import itertools
from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from enum import IntEnum
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

import asyncpg
from pydantic import BaseModel

from .ai_models import JOBS, MODELS, PLAN, Model
from .database import Database, DatabaseUnavailable

CALIFORNIA = ZoneInfo("America/Los_Angeles")
SAVE_EVERY = 5.0  # seconds
MINUTE = 63.0  # seconds, because requests can arrive a little earlier or later than they were sent
# After "busy", the longer the more often it happens. Each try costs one request of the day.
REST = (45, 90, 180, 300)  # seconds
SCARCE_REST = (120, 600, 1800, 3600)
CLICKED_AGAIN = 120  # a click asks a scarce model after this time at the latest
State = Literal["ok", "busy", "limit", "error", "stopped"]


class Rank(IntEnum):
    CLICK = 0  # somebody waits for it on the screen
    WAITING = 1  # and waited so long that it is tried again by itself
    NEW = 2
    OLD = 3


# How much of a day each may use, so that something is left for what is more important.
SHARES = {Rank.NEW: 0.95, Rank.OLD: 0.7}
BESIDE_REPORTS = 0.5  # for the other jobs of a scarce model that writes reports


class Refused(Exception):
    """The message is shown to the user, and never has the key in it."""

    def __init__(self, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.wait = wait


class LimitReached(Refused):
    def __init__(self, message: str, wait: float | None = None, *, day: bool = False) -> None:
        super().__init__(message, wait)
        self.day = day  # nothing more until tomorrow


class Busy(Refused):
    pass


class Unreadable(Refused):
    """One of the items in the request is the reason, not the model, the key or the connection."""


def day_of(at: datetime) -> date:
    return at.astimezone(CALIFORNIA).date()


def next_day(at: datetime) -> datetime:
    """When the limits of the day start again."""
    return datetime.combine(day_of(at) + timedelta(days=1), time(), CALIFORNIA).astimezone(UTC)


class Seen(NamedTuple):
    state: State
    at: datetime


class Rest(NamedTuple):
    times: int
    since: datetime
    until: datetime
    for_all: bool  # also for what was clicked


class Closed(NamedTuple):
    until: datetime
    day: bool  # the limit of the day is used up


class Use:
    def __init__(self) -> None:
        self._new: defaultdict[tuple[date, str, str], list[int]] = defaultdict(lambda: [0, 0])
        self._new_limits: dict[str, tuple[int | None, datetime]] = {}
        self.seen: dict[str, Seen] = {}  # the last answer of each model
        self._used: Counter[tuple[date, str]] = Counter()
        self._limits: dict[str, int] = {}  # of a day, when Google told another one than we know
        self._full: dict[str, date] = {}  # Google said that nothing is left on this day
        self._rests: dict[str, Rest] = {}
        self._sent: defaultdict[str, deque[list[float]]] = defaultdict(deque)  # when, and tokens
        self._queues: defaultdict[str, list[tuple[Rank, int]]] = defaultdict(list)
        self._numbers = itertools.count()

    # ------------------------------------------------------------------ the queue
    def a_day(self, model: Model) -> int | None:
        return self._limits.get(model.id) or model.a_day

    def used(self, model: Model) -> int:
        return self._used[day_of(datetime.now(UTC)), model.id]

    def _share(self, model: Model, rank: Rank) -> int | None:
        """How many requests of the day are for this rank."""
        most = self.a_day(model)
        if most is None:
            return None
        if rank >= Rank.NEW and model.scarce and PLAN.writes_reports(model.id):
            return int(most * BESIDE_REPORTS)
        return int(most * SHARES[rank]) if rank in SHARES else most - most // 100

    def closed(self, model: Model, rank: Rank) -> Closed | None:
        """Why the model cannot be asked now, apart from the limits of a minute."""
        now = datetime.now(UTC)
        share = self._share(model, rank)
        if self._full.get(model.id) == day_of(now) or (
            share is not None and self.used(model) >= share
        ):
            return Closed(next_day(now), True)
        if rest := self._rests.get(model.id):
            until = rest.until
            if rank is Rank.CLICK and not rest.for_all:
                until = min(until, rest.since + timedelta(seconds=CLICKED_AGAIN))
            if now < until:
                return Closed(until, False)
        return None

    def _until_free(self, model: Model, tokens: int) -> float:
        """Seconds until one more request fits into the last minute."""
        now, sent = asyncio.get_running_loop().time(), self._sent[model.id]
        while sent and sent[0][0] <= now - MINUTE:
            sent.popleft()
        wait = 0.0
        if len(sent) >= model.a_minute:
            wait = sent[-model.a_minute][0] + MINUTE - now
        total = sum(t for _, t in sent) + tokens
        for at, count in sent:  # one that is larger than the limit goes alone
            if total <= model.tokens:
                break
            total -= count
            wait = max(wait, at + MINUTE - now)
        return wait

    async def turn(self, model: Model, rank: Rank, tokens: int) -> list[float]:
        """Wait until the model may be asked. Raises when that is not possible for longer."""
        queue, mine = self._queues[model.id], (rank, next(self._numbers))
        queue.append(mine)
        try:
            while True:
                if closed := self.closed(model, rank):
                    wait = (closed.until - datetime.now(UTC)).total_seconds()
                    if closed.day:
                        raise LimitReached("Today's free requests are used up.", wait, day=True)
                    raise Busy("The free model is busy.", wait)
                left = self._until_free(model, tokens)
                if left <= 0 and min(queue) == mine:
                    break
                await asyncio.sleep(min(max(left, 0.05), 0.5))
        finally:
            queue.remove(mine)
        self._used[day_of(datetime.now(UTC)), model.id] += 1
        entry = [asyncio.get_running_loop().time(), float(tokens)]
        self._sent[model.id].append(entry)
        return entry

    def not_sent(self, model: Model) -> None:
        """There was no connection, so Google has not counted it."""
        self._used[day_of(datetime.now(UTC)), model.id] -= 1

    def answer(
        self,
        model: Model,
        job: str,
        state: State,
        *,
        a_day: int | None = None,
        wait: float | None = None,
    ) -> None:
        """What came of a request. `wait` is for a limit of the minute, which counts for all."""
        now = datetime.now(UTC)
        self._new[day_of(now), model.id, job][state != "ok"] += 1
        if state == "stopped":
            return
        self.seen[model.id] = Seen(state, now)
        if state == "ok":
            self._rests.pop(model.id, None)
        elif state == "limit":
            self._full[model.id] = day_of(now)
            self._new_limits[model.id] = (a_day, now)
            if a_day:
                self._limits[model.id] = a_day
        elif state == "busy":
            before = self._rests.get(model.id)
            if before and now < before.until and wait is None:
                return  # one of several that were sent together
            times = before.times + 1 if before else 1
            steps = SCARCE_REST if model.scarce else REST
            seconds = wait or steps[min(times, len(steps)) - 1]
            self._rests[model.id] = Rest(
                times, now, now + timedelta(seconds=seconds), wait is not None
            )

    # ------------------------------------------------------------------ the database
    async def load(self, db: asyncpg.Pool) -> None:
        """What was used today before the app started."""
        day = day_of(datetime.now(UTC))
        for row in await db.fetch(
            "SELECT model, sum(answered + refused)::int AS used FROM ai_use"
            " WHERE day = $1 GROUP BY model",
            day,
        ):
            self._used[day, row["model"]] = max(self._used[day, row["model"]], row["used"])
        for row in await db.fetch("SELECT * FROM ai_limits"):
            self._full[row["model"]] = day_of(row["reached_at"])
            if row["a_day"]:
                self._limits[row["model"]] = row["a_day"]

    async def save(self, db: asyncpg.Pool) -> None:
        new, self._new = self._new, defaultdict(lambda: [0, 0])
        limits, self._new_limits = self._new_limits, {}
        if not new:
            return
        try:
            async with db.acquire() as connection, connection.transaction():
                await connection.executemany(
                    "INSERT INTO ai_use VALUES ($1, $2, $3, $4, $5)"
                    " ON CONFLICT (day, model, job) DO UPDATE SET"
                    " answered = ai_use.answered + $4, refused = ai_use.refused + $5",
                    [(*key, *numbers) for key, numbers in new.items()],
                )
                await connection.executemany(
                    "INSERT INTO ai_limits VALUES ($1, $2, $3) ON CONFLICT (model) DO UPDATE SET"
                    " a_day = coalesce($2, ai_limits.a_day), reached_at = $3",
                    [(model, *limit) for model, limit in limits.items()],
                )
        except BaseException:  # nothing was saved, so it is tried again
            for key, numbers in new.items():
                for n, number in enumerate(numbers):
                    self._new[key][n] += number
            self._new_limits = limits | self._new_limits
            raise

    async def run(self, database: Database) -> None:
        """Run until cancelled."""
        while True:
            await asyncio.sleep(SAVE_EVERY)
            try:
                await self.save(database.pool)
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                pass  # the database supervisor reports and repairs this


USE = Use()


class ModelUse(BaseModel):
    """What one model can do, and what it did today."""

    model: str
    name: str
    about: str
    kind: Literal["text", "rating"]
    jobs: list[str]  # their names
    answered: int
    refused: int
    a_minute: int
    a_day: int | None  # the limit
    used: int  # of this limit
    limit_reached: bool  # and it lasts until the day ends
    rests_until: datetime | None  # it was busy
    last: State | None
    last_at: datetime | None


async def today(db: asyncpg.Pool, models: Iterable[Model] = MODELS.values()) -> list[ModelUse]:
    await USE.save(db)
    counted = {
        r["model"]: r
        for r in await db.fetch(
            "SELECT model, sum(answered)::int AS answered, sum(refused)::int AS refused"
            " FROM ai_use WHERE day = $1 GROUP BY model",
            day_of(datetime.now(UTC)),
        )
    }
    found = []
    for model in models:
        row, last = counted.get(model.id), USE.seen.get(model.id)
        closed = USE.closed(model, Rank.WAITING)
        found.append(
            ModelUse(
                model=model.id,
                name=model.name,
                about=model.about,
                kind=model.kind,
                jobs=[j.name for j in JOBS.values() if model in PLAN.models(j.id)],
                answered=row["answered"] if row else 0,
                refused=row["refused"] if row else 0,
                a_minute=model.a_minute,
                a_day=USE.a_day(model),
                used=USE.used(model),
                limit_reached=bool(closed and closed.day),
                rests_until=closed.until if closed and not closed.day else None,
                last=last.state if last else None,
                last_at=last.at if last else None,
            )
        )
    return found
