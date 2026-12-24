"""Tells missing candles from closed markets.

Trading hours differ per instrument and have changed over the years, so they are not listed here.
A regular closure is recognised because the same hours are missing on the days or weeks around it.
Holidays are the exception: they are calculated.
"""

from bisect import bisect_left
from datetime import date, datetime, time, timedelta
from functools import cache
from statistics import median
from typing import NamedTuple

from .candles import NEW_YORK

DAY = timedelta(days=1)
# Shorter stretches are never a daily closure, only minutes in which nobody traded.
SHORTEST_BREAK = timedelta(minutes=30)
# Up to this long, and confirmed by asking again, a gap is a quiet stretch and not missing data.
QUIET = timedelta(hours=1)
NEARBY = timedelta(days=14)
LONGEST_WEEKEND = timedelta(hours=72)


# Days on which US markets closed once: funerals of presidents (1972, 1973, 1994, 2004, 2007, 2018,
# 2025), the New York blackout (1977), the attacks of 2001 and Hurricane Sandy (2012).
CLOSED_ONCE = frozenset(
    map(
        date.fromisoformat,
        "1972-12-28 1973-01-25 1977-07-14 1994-04-27 2001-09-11 2001-09-12 2001-09-13 2001-09-14"
        " 2004-06-11 2007-01-02 2012-10-29 2012-10-30 2018-12-05 2025-01-09".split(),
    )
)


class Gap(NamedTuple):
    start: datetime  # first missing candle
    end: datetime  # next candle that exists


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    """The nth weekday of a month (Monday is 0), or the last one when n is -1."""
    if n < 0:
        last = date(year + month // 12, month % 12 + 1, 1) - DAY
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _observed(day: date) -> date:
    return day - DAY if day.weekday() == 5 else day + DAY if day.weekday() == 6 else day


@cache
def holidays(year: int, *, banks: bool) -> frozenset[date]:
    """Days on which US-linked markets close, fully or early.

    With `banks`, also the days on which only the bond and currency markets pause.
    """
    easter, thanksgiving = _easter(year), _nth(year, 11, 3, 4)
    fixed = [date(year, 1, 1), date(year, 7, 4), date(year, 12, 25)]
    if year >= 2021:
        fixed.append(date(year, 6, 19))
    if banks:
        fixed.append(date(year, 11, 11))
    days = {
        *fixed,
        *map(_observed, fixed),
        date(year, 1, 2),
        date(year, 7, 3),
        date(year, 12, 24),
        date(year, 12, 26),
        date(year, 12, 31),
        easter - 2 * DAY,
        easter + DAY,
        _nth(year, 1, 0, 3),
        _nth(year, 2, 0, 3),
        _nth(year, 5, 0, -1),
        _nth(year, 9, 0, 1),
        thanksgiving,
        thanksgiving + DAY,
    }
    if banks:
        days.add(_nth(year, 10, 0, 2))
        if year <= 1985:
            days.add(date(year, 2, 12))  # Lincoln's birthday
            days.add(_nth(year, 11, 0, 1) + DAY)  # election day
            days.add(date(year, 5, 30))  # Memorial Day on its old date
    return frozenset(days) | {d for d in CLOSED_ONCE if d.year == year}


def _holidays_in(gap: Gap, *, banks: bool) -> int:
    day, last, count = gap.start.date(), (gap.end - timedelta(seconds=1)).date(), 0
    while day <= last:
        count += day in holidays(day.year, banks=banks)
        day += DAY
    return count


def _has_saturday(gap: Gap) -> bool:
    noon = datetime.combine(gap.start.date(), time(12), gap.start.tzinfo)
    noon += timedelta(days=(5 - noon.weekday()) % 7)
    return gap.start <= noon < gap.end


def _daily_break(
    gap: Gap, breaks: list[Gap], holes: list[Gap], first: datetime, last: datetime
) -> timedelta:
    """How long the market usually closes at this time of day, or zero if it does not."""
    middle = gap.start + (gap.end - gap.start) / 2
    lengths = []
    i = bisect_left(breaks, middle - NEARBY, key=lambda g: g.start)
    while i < len(breaks) and breaks[i].start < middle + NEARBY:
        other = breaks[i]
        i += 1
        apart = round((middle - (other.start + (other.end - other.start) / 2)) / DAY)
        # "<=" because the break doubles, from 17:00-18:00 to 17:00-19:00, in the weeks when
        # America has changed its clocks and Europe has not.
        if apart and other.start <= middle - apart * DAY <= other.end:
            lengths.append(other.end - other.start)
    begin, end = max(first, middle - NEARBY), min(last, middle + NEARBY)
    days = [begin + i * DAY for i in range((end - begin).days + 1)]
    # Days without any candles cannot show when the market usually closes.
    weekdays = sum(
        d.weekday() < 5 and not any(hole.start <= d < hole.end for hole in holes) for d in days
    )
    # A Friday's closure is part of the weekend, so four days in five is the most there can be.
    if len(lengths) < max(2, weekdays * 0.5):
        return timedelta()
    return median(lengths)


def without_closures(
    gaps: list[Gap], step: timedelta, first: datetime, last: datetime, *, banks: bool = False
) -> list[Gap]:
    """The gaps that market closures do not explain. `gaps` holds all gaps of one series, in order.

    `first` and `last` are the first and last candle of the series.
    """

    def local(ts: datetime) -> datetime:
        # Wall-clock time without a zone, so that a day is always 24 hours in the sums below.
        return ts.astimezone(NEW_YORK).replace(tzinfo=None)

    here = [Gap(local(g.start), local(g.end)) for g in gaps]
    weekends = [g for g in here if _has_saturday(g)]
    breaks = [g for g in here if g.end - g.start >= SHORTEST_BREAK and not _has_saturday(g)]
    holes = [g for g in here if g.end - g.start > LONGEST_WEEKEND]
    first, last = local(first), local(last)

    left = []
    weekend_index = 0
    for original, gap in zip(gaps, here, strict=True):
        length = gap.end - gap.start
        closed_days = _holidays_in(gap, banks=banks) if length > QUIET else 0
        if _has_saturday(gap):
            near = weekends[max(0, weekend_index - 4) : weekend_index + 5]
            weekend_index += 1
            usual = min(median(g.end - g.start for g in near), LONGEST_WEEKEND)
        elif length >= SHORTEST_BREAK:
            # Without the holidays, so that what is left can be compared with an ordinary day.
            rest = Gap(gap.start, gap.end - closed_days * DAY)
            usual = _daily_break(rest if rest.start < rest.end else gap, breaks, holes, first, last)
        else:
            usual = timedelta()
        # A market can open a little late, and closes early before a holiday.
        slack = max(step, timedelta(hours=1)) if usual or closed_days else timedelta()
        if length > usual + closed_days * DAY + slack:
            left.append(original)
    return left
