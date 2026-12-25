"""What Windows should say about the calendar: before an event, its result, and each morning.

The main window takes the alerts from here and shows them, as it does with urgent news.
"""

import asyncio
import math
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import asyncpg
from pydantic import BaseModel

from . import agenda
from .database import Database, DatabaseUnavailable
from .events import Event, between, details

SECONDS = 5.0
SOON = timedelta(minutes=15)
YOUNG = timedelta(minutes=30)  # an older result is no news any more
TOGETHER = timedelta(seconds=10)  # results of one minute do not all arrive at once
MORNING, NOON = time(8), time(12)
CHANCE = 0.03  # how rarely luck alone may give the same, before it is worth telling
LISTED = 4


class Alert(BaseModel):
    title: str
    lines: list[str]  # Windows shows two
    event_id: str | None = None  # what a click opens; without it, the calendar
    macro: str | None = None  # or this part of the Macro screen


def _now() -> datetime:
    return datetime.now(UTC)


def by_luck(times: int, count: int) -> float:
    """How often a coin lands on one side this many times or more, whichever side it is."""
    return min(1.0, 2 * sum(math.comb(count, k) for k in range(times, count + 1)) / 2**count)


def _names(events: list[Event], most: int = 2) -> str:
    more = f" and {len(events) - most} more" if len(events) > most else ""
    return ", ".join(e.title for e in events[:most]) + more


def _figures(event: Event) -> str:
    parts = [("Forecast", event.forecast), ("Previous", event.previous)]
    return " · ".join(f"{name} {value}" for name, value in parts if value)


class CalendarAlerts:
    def __init__(self, database: Database, clock: Callable[[], datetime] = _now) -> None:
        self._database = database
        self._clock = clock
        self._given: set[str] | None = None
        self._seen: dict[datetime, datetime] = {}  # when the first result of a minute was there
        self.timezone = "UTC"
        self.soon = self.results = self.morning = True
        self.waiting = 0

    async def run(self) -> None:
        """Run until cancelled."""
        while True:
            try:
                self.waiting = len(await self._due())
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                self.waiting = 0
            await asyncio.sleep(SECONDS)

    async def take(self) -> list[Alert]:
        """The ones to show now. Each is given only once."""
        due = await self._due()
        self.waiting = 0
        if not due:
            return []
        alerts = [await build() for _, build in due]
        keys = [key for found, _ in due for key in found]
        await self._database.pool.executemany(
            "INSERT INTO calendar_alerts VALUES ($1, $2) ON CONFLICT DO NOTHING",
            [(key, self._clock()) for key in keys],
        )
        if self._given is not None:
            self._given.update(keys)
        return alerts

    async def _due(self):  # noqa: ANN202 - pairs of the keys and how to write the alert
        db, now = self._database.pool, self._clock()
        if self._given is None:
            self._given = {r["key"] for r in await db.fetch("SELECT key FROM calendar_alerts")}
        given, due = self._given, []
        watchlist = await agenda.instruments(db)
        currencies = sorted(set().union(*(i.currencies for i in watchlist)))
        if self.soon or self.results:
            events = [
                e
                for e in await between(db, now - YOUNG, now + SOON, currencies)
                if not e.whole_day and any(agenda.moves(i, e) for i in watchlist)
            ]
            for moment in agenda.moments(events):
                at = moment[0].at
                if at > now:
                    key = f"soon:{at:%Y-%m-%dT%H:%M}"
                    if self.soon and key not in given:
                        due.append(([key], lambda m=moment: self._soon(m, watchlist)))
                    continue
                ready = [e for e in moment if e.actual and f"result:{e.id}" not in given]
                if not ready or not self.results:
                    continue
                seen = self._seen.setdefault(at, now)
                missing = any(e.kind == "release" and not e.actual for e in moment)
                if not missing or now - seen >= TOGETHER:
                    keys = [f"result:{e.id}" for e in ready]
                    due.append((keys, lambda m=ready: self._result(m, watchlist)))
        self._seen = {at: seen for at, seen in self._seen.items() if now - at < YOUNG}
        local = now.astimezone(ZoneInfo(self.timezone))
        key = f"morning:{local:%Y-%m-%d}"
        if self.morning and MORNING <= local.time() < NOON and key not in given:
            alert = await self._today(local, watchlist, currencies)
            if alert:
                due.append(([key], lambda: _ready(alert)))
            else:
                given.add(key)
        return due

    async def _soon(self, moment: list[Event], watchlist: list[agenda.Instrument]) -> Alert:
        main, *others = moment
        minutes = max(1, round((main.at - self._clock()).total_seconds() / 60))
        about = "In about" if main.tentative else "In"
        lines = [_figures(main), f"Also: {_names(others)}" if others else ""]
        if not all(lines):
            symbols = [i.symbol for i in watchlist if any(agenda.moves(i, e) for e in moment)]
            more = f" and {len(symbols) - LISTED} more" if len(symbols) > LISTED else ""
            lines.append(f"For {', '.join(symbols[:LISTED])}{more}")
        return Alert(
            title=f"{about} {minutes} min: {main.currency} {main.title}",
            lines=[line for line in lines if line],
            event_id=main.id,
        )

    async def _result(self, moment: list[Event], watchlist: list[agenda.Instrument]) -> Alert:
        main, *others = moment
        first = [_figures(main)]
        if main.effect:
            first.append(f"{'Good' if main.effect == 'positive' else 'Bad'} for {main.currency}")
        symbols = {i.symbol for i in watchlist if agenda.moves(i, main)}
        lines = [" · ".join(part for part in first if part), await self._usual(main, symbols)]
        if others and not lines[1]:
            lines[1] = "Also: " + ", ".join(f"{e.title} {e.actual}" for e in others[:2])
        return Alert(
            title=f"{main.currency} {main.title}: {main.actual}",
            lines=[line for line in lines if line],
            event_id=main.id,
        )

    async def _usual(self, event: Event, symbols: set[str]) -> str:
        """What prices did after most releases with a surprise in the same direction."""
        found = await details(self._database.pool, event.id)
        release = next((p for p in found.past if p.at == event.at), None) if found else None
        if not found or not release or release.forecast is None:
            return ""
        if release.actual == release.forecast:
            return "Exactly as forecast"
        above = release.actual > release.forecast
        clear = []
        for reaction in found.reactions:
            past = reaction.higher if above else reaction.lower
            if reaction.symbol not in symbols or not past:
                continue
            times = max(past.up, past.count - past.up)
            luck = by_luck(times, past.count)
            if luck <= CHANCE:
                way = "rose" if times == past.up else "fell"
                clear.append((luck, f"{reaction.symbol} {way} {times} of {past.count} times"))
        if not clear:
            return ""
        clear.sort()
        side = "above" if above else "below"
        return f"After results {side} the forecast: " + ", ".join(text for _, text in clear[:3])

    async def _today(
        self, local: datetime, watchlist: list[agenda.Instrument], currencies: list[str]
    ) -> Alert | None:
        """What comes until the next morning. Nothing on a weekend without events."""
        end = datetime.combine(local.date() + timedelta(days=1), MORNING, local.tzinfo)
        day = datetime.combine(local.date(), time(), UTC)  # whole days start then
        events = await between(
            self._database.pool, min(day, local), end.astimezone(UTC), currencies
        )
        coming = agenda.moments(
            e
            for e in events
            if not e.whole_day and e.at > local and any(agenda.moves(i, e) for i in watchlist)
        )
        dates = [e for e in events if e.whole_day and e.at == day]
        closed = [
            e
            for e in [*dates, *(e for e in events if e.kind == "market" and not e.whole_day)]
            if any(agenda.closes(i, e) for i in watchlist)
        ]
        earnings = [e for e in dates if any(agenda.moves(i, e) for i in watchlist)]
        if local.weekday() >= 5 and not coming and not earnings:
            return None
        listed = [
            f"{m[0].at.astimezone(local.tzinfo):%H:%M} {m[0].currency} {m[0].title}"
            for m in coming[:LISTED]
        ]
        if len(coming) > LISTED:
            listed.append(f"and {len(coming) - LISTED} more")
        other = [e.title for e in closed if e.kind == "market"]
        if holidays := sorted({e.currency for e in closed if e.kind == "holiday"}):
            other.append(f"Bank holiday: {', '.join(holidays)}")
        other += [e.title for e in earnings]
        count = len(coming) or "No"
        return Alert(
            title=f"{count} important event{'' if count == 1 else 's'} until tomorrow morning",
            lines=[line for line in (" · ".join(listed), " · ".join(other)) if line],
        )


async def _ready(alert: Alert) -> Alert:
    return alert
