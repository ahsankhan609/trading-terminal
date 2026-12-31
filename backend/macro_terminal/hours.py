"""Why a market is closed, and when it opens again.

MetaTrader 5 does not tell its trading hours to other programs, so they are learned from the
instrument's own candles of the last weeks. Only the holidays are calculated.
Checked against the closures of Christmas 2025 and New Year 2026 at IC Markets.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from typing import NamedTuple

import asyncpg

from .candles import NEW_YORK
from .gaps import DAY, _easter, _nth, _observed, holidays

SLOT = 5  # minutes: hours are learned from the 5m candles
WEEK = 7 * 24 * 60
LEARNED_FROM = timedelta(days=36)
USUAL = 0.4  # of the weeks: a holiday or a quiet moment does not change the usual hours
NIGHT = timedelta(hours=30)  # a longer closure is a weekend
AHEAD = timedelta(days=8)

# Minutes since Monday 00:00 in New York at which the market usually trades.
Hours = frozenset[int]


class Closure(NamedTuple):
    reason: str
    opens_at: datetime | None


async def learn(db: asyncpg.Pool) -> dict[str, Hours]:
    """The usual hours of everything in the watchlist."""
    rows = await db.fetch(
        "WITH c AS (SELECT i.symbol, c.ts AT TIME ZONE 'America/New_York' AS ny"
        "  FROM candles c JOIN instruments i ON i.id = c.instrument_id"
        "  WHERE i.in_watchlist AND c.timeframe = '5m' AND c.ts > now() - $1::interval)"
        " SELECT symbol, ((extract(isodow FROM ny) - 1) * 1440 + extract(hour FROM ny) * 60"
        "  + extract(minute FROM ny))::int AS slot, count(DISTINCT ny::date)::int AS weeks"
        " FROM c GROUP BY 1, 2",
        LEARNED_FROM,
    )
    found: dict[str, dict[int, int]] = {}
    for symbol, slot, weeks in rows:
        found.setdefault(symbol, {})[slot // SLOT * SLOT] = weeks
    return {symbol: usual(slots) for symbol, slots in found.items()}


def usual(slots: dict[int, int]) -> Hours:
    most = max(slots.values(), default=0)
    if most < 2:
        return frozenset()  # a single week can be a holiday week
    return frozenset(slot for slot, weeks in slots.items() if weeks >= most * USUAL)


def _slot(ny: datetime) -> int:
    return ny.weekday() * 1440 + (ny.hour * 60 + ny.minute) // SLOT * SLOT


def _trading_day(ny: datetime) -> date:
    """It starts at 17:00 in New York."""
    return (ny + timedelta(hours=7)).date()


def holiday(day: date, asset_class: str) -> str | None:
    """The holiday on which this kind of market does not open at all."""
    if asset_class == "crypto":
        return None
    if (day.month, day.day) == (12, 25):
        return "Christmas"
    if (day.month, day.day) == (1, 1):
        return "New Year"
    if asset_class != "fx" and day == _easter(day.year) - 2 * DAY:
        return "Good Friday"
    if asset_class not in ("stock", "fund", "rate"):
        return None  # the others only close early on the American holidays
    names = {
        _observed(date(day.year, 12, 25)): "Christmas",
        _observed(date(day.year, 6, 19)): "Juneteenth",
        _observed(date(day.year, 7, 4)): "Independence Day",
        _nth(day.year, 1, 0, 3): "Martin Luther King Day",
        _nth(day.year, 2, 0, 3): "Presidents' Day",
        _nth(day.year, 5, 0, -1): "Memorial Day",
        _nth(day.year, 9, 0, 1): "Labor Day",
        _nth(day.year, 11, 3, 4): "Thanksgiving",
    }
    return names.get(day)


@cache
def share_hours(day: date) -> tuple[datetime, datetime] | None:
    """When American shares open and close on this day, in UTC. None: not at all."""
    if day.weekday() >= 5 or holiday(day, "stock"):
        return None
    thanksgiving = _nth(day.year, 11, 3, 4)
    # The day before Independence Day is a short one only when that is a weekday too.
    july = day == date(day.year, 7, 3) and date(day.year, 7, 4).weekday() < 5
    early = july or day in (thanksgiving + DAY, date(day.year, 12, 24))
    opens, closes = (
        datetime.combine(day, t, NEW_YORK).astimezone(UTC)
        for t in (time(9, 30), time(13) if early else time(16))
    )
    return opens, closes


def _is_open(ny: datetime, hours: Hours, asset_class: str) -> bool:
    # Shares close at 16:00, so their day is the date itself.
    day = ny.date() if asset_class in ("stock", "fund", "rate") else _trading_day(ny)
    return _slot(ny) in hours and holiday(day, asset_class) is None


def _steps(start: datetime) -> Iterable[datetime]:
    """Every 5 minutes from the next full one, in UTC."""
    minutes = start.minute // SLOT * SLOT
    at = start.replace(minute=minutes, second=0, microsecond=0)
    while (at := at + timedelta(minutes=SLOT)) <= start + AHEAD:
        yield at


def why_closed(now: datetime, last: datetime, hours: Hours, asset_class: str) -> Closure | None:
    """For an instrument without a new price since `last`. None when it should be trading."""
    if not hours:
        return None
    ny = now.astimezone(NEW_YORK)
    trades = _is_open(ny, hours, asset_class)
    opens = next(
        (t for t in _steps(now) if _is_open(t.astimezone(NEW_YORK), hours, asset_class)), None
    )
    if trades:
        day = _trading_day(ny)
        if asset_class in ("crypto", "fx") or day not in holidays(day.year, banks=False):
            return None
        # It closed early, so the next opening is that of the next trading day.
        start = datetime.combine(day, time(17), NEW_YORK).astimezone(UTC) - timedelta(minutes=SLOT)
        after = (
            t
            for t in _steps(max(now, start))
            if _is_open(t.astimezone(NEW_YORK), hours, asset_class)
        )
        name = holiday(day, asset_class) or holiday(day + DAY, asset_class)
        return Closure(f"Closed early before {name}" if name else "Closed early", next(after, None))
    # Where it is now, or where the closure began: a weekend can follow a holiday.
    day = ny.date() if asset_class in ("stock", "fund", "rate") else _trading_day(ny)
    if name := holiday(day, asset_class):
        return Closure(f"Closed for {name}", opens)
    if day.weekday() >= 5 or (opens and opens - max(last, now - NIGHT) > NIGHT):
        return Closure("Closed for the weekend", opens)
    if asset_class in ("stock", "fund", "rate"):
        return Closure("Closed until the next session", opens)
    return Closure("Closed for the daily break", opens)
