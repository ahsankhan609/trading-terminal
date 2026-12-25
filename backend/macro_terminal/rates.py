"""What traders expect of the Fed, worked out from Fed funds futures as CME's FedWatch does.

A future says the average rate of its month. A month without a meeting shows the rate between two
meetings, and the months with one are worked out from those. A rate between two steps of 0.25 is
read as a chance for each: 0.10 above now is a chance of 40% for one step up.
"""

from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from math import floor

import asyncpg
from pydantic import BaseModel

STEP = 0.25
TINY = 0.005  # chances below this are only noise
OLD = timedelta(days=5)  # a price from longer ago is not used
HISTORY = timedelta(days=365)


class Chance(BaseModel):
    low: float  # the range of the Fed's rate
    high: float
    chance: float


class Meeting(BaseModel):
    day: date
    rate: float  # expected after it
    change: float  # expected at it
    lower: float  # chances against the rate of now
    same: float
    higher: float
    chances: list[Chance]


class Moment(BaseModel):
    day: date
    lower: float
    same: float
    higher: float
    rate: float


class Fed(BaseModel):
    low: float
    high: float
    effective: float
    day: date  # of the prices
    meetings: list[Meeting]
    past: list[Moment]  # what was expected of the next meeting on each day, oldest first


def _next(month: date) -> date:
    return (month + timedelta(days=31)).replace(day=1)


def rates_after(days: list[date], averages: dict[date, float]) -> list[tuple[date, float]]:
    """The rate after each meeting, as far as there are prices. `days` has only coming ones."""
    by_month = {d.replace(day=1): d for d in days}
    after: dict[date, float] = {}
    for day in sorted(days, reverse=True):
        following = _next(day.replace(day=1))
        average = averages.get(following)
        if average is None:
            continue
        if (other := by_month.get(following)) is None:
            after[day] = average
        elif other in after:
            # The month after has a meeting too: take the days behind it out of its average.
            length = monthrange(other.year, other.month)[1]
            after[day] = (average * length - after[other] * (length - other.day)) / other.day
    found = []
    for day in sorted(days):
        if day not in after:
            break  # without this one, the change at the next one is not known
        found.append((day, after[day]))
    return found


def expect(
    days: list[date], averages: dict[date, float], effective: float, low: float
) -> list[Meeting]:
    before = effective
    spread: dict[int, float] = {0: 1.0}  # steps from the range of now, and their chance
    found = []
    for day, rate in rates_after(days, averages):
        steps = (rate - before) / STEP
        whole = floor(steps)
        part = steps - whole
        following: dict[int, float] = defaultdict(float)
        for step, chance in spread.items():
            following[step + whole] += chance * (1 - part)
            following[step + whole + 1] += chance * part
        spread = {s: c for s, c in following.items() if c >= TINY}
        total = sum(spread.values())
        spread = {s: c / total for s, c in spread.items()}
        found.append(
            Meeting(
                day=day,
                rate=rate,
                change=rate - before,
                lower=sum(c for s, c in spread.items() if s < 0),
                same=spread.get(0, 0),
                higher=sum(c for s, c in spread.items() if s > 0),
                chances=[
                    Chance(low=low + s * STEP, high=low + (s + 1) * STEP, chance=c)
                    for s, c in sorted(spread.items())
                ],
            )
        )
        before = rate
    return found


def _known(values: list[tuple[date, float]], day: date) -> float | None:
    """The last value of a list with the oldest first that was there on this day."""
    found = None
    for at, value in values:
        if at > day:
            break
        found = value
    return found


async def _series(db: asyncpg.Pool, code: str, since: date) -> list[tuple[date, float]]:
    rows = await db.fetch(
        "SELECT DISTINCT ON (o.obs_date) o.obs_date, o.value FROM macro_observations o"
        " JOIN macro_series s ON s.id = o.series_id WHERE s.provider = 'fred' AND s.code = $1"
        " AND o.obs_date >= $2 ORDER BY o.obs_date, o.released_on DESC",
        code,
        since,
    )
    return [(r["obs_date"], r["value"]) for r in rows]


async def fed(db: asyncpg.Pool) -> Fed | None:
    """None until the prices and rates are loaded."""
    newest = await db.fetchval("SELECT max(day) FROM fed_futures")
    if newest is None:
        return None
    since = newest - HISTORY
    effective = await _series(db, "EFFR", since - OLD * 3)
    lows = await _series(db, "DFEDTARL", since - OLD * 3)
    if not effective or not lows:
        return None
    all_days = [r["day"] for r in await db.fetch("SELECT day FROM fomc_meetings ORDER BY day")]
    prices: dict[date, list[tuple[date, float]]] = defaultdict(list)
    rows = await db.fetch(
        "SELECT month, day, price FROM fed_futures WHERE day >= $1 ORDER BY month, day", since - OLD
    )
    for month, day, price in rows:
        prices[month].append((day, 100 - price))

    def on(day: date) -> tuple[list[Meeting], float, float] | None:
        averages = {}
        for month, values in prices.items():
            recent = [(d, v) for d, v in values if day - OLD <= d <= day]
            if recent:
                averages[month] = recent[-1][1]
        rate, low = _known(effective, day), _known(lows, day)
        if rate is None or low is None:
            return None
        # The day after a decision, the effective rate is still that of the day before.
        last = effective[-1][0] if effective[-1][0] <= day else day
        rate += low - (_known(lows, last) or low)
        return expect([d for d in all_days if d > day], averages, rate, low), rate, low

    now = on(newest)
    if now is None:
        return None
    meetings, rate, low = now
    past = []
    for day in sorted({d for values in prices.values() for d, _ in values if d >= since}):
        found = on(day)
        if not found or not meetings:
            continue
        same = next((m for m in found[0] if m.day == meetings[0].day), None)
        if same:
            past.append(
                Moment(
                    day=day,
                    # Against the range of now, or a decision would look like a jump.
                    lower=sum(c.chance for c in same.chances if c.low < low - TINY),
                    same=sum(c.chance for c in same.chances if abs(c.low - low) < TINY),
                    higher=sum(c.chance for c in same.chances if c.low > low + TINY),
                    rate=same.rate,
                )
            )
    return Fed(low=low, high=low + STEP, effective=rate, day=newest, meetings=meetings, past=past)


async def keep(db: asyncpg.Pool, found: Fed) -> None:
    """What was expected on this day, for the models: later prices do not change it."""
    await db.execute("DELETE FROM fedwatch_snapshots WHERE snapshot_date = $1", found.day)
    await db.executemany(
        "INSERT INTO fedwatch_snapshots VALUES ($1, $2, $3, $4, $5, 'fed funds futures')",
        [
            (found.day, m.day, round(c.low * 100), round(c.high * 100), min(1.0, c.chance))
            for m in found.meetings
            for c in m.chances
        ],
    )
