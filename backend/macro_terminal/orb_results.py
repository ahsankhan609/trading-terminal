"""The Dashboard of ORB: how its signals did, in groups. Every signal counts, also those that no
account traded. Only calculations: no database, no clock.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime, timedelta
from functools import cache
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel

from .orb import BOX_CANDLES, SESSIONS, STEP, session

HOUR = timedelta(hours=1)
BIN = 0.5  # risks, of one bar of the spread of results
LOWEST, HIGHEST = -2.0, 5.0  # the outer bars also have all that is beyond them
MOST_POINTS = 800
MOST_DAYS = 45  # more are shown as weeks
MOST_WEEKS = 110  # and more as months
ENOUGH = 20  # closed trades, before a group can stand out
SIDES = {1: "Buy", -1: "Sell"}
HELD = [
    (0.5, "Under 30 min"),
    (1, "30 to 60 min"),
    (2, "1 to 2 h"),
    (4, "2 to 4 h"),
    (8, "4 to 8 h"),
]


class Signal(NamedTuple):
    symbol: str
    name: str
    session: str
    day: date
    number: int
    side: int
    at: datetime
    closed_at: datetime | None
    result: str | None
    r: float | None
    late: bool
    skipped: bool
    box: float  # its height as a part of the price


class Stat(BaseModel):
    """One group of signals. The four parts after `signals` add up to it."""

    name: str
    title: str = ""  # the long name of an instrument
    signals: int
    wins: int  # 1.5R or more
    halves: int  # won, without reaching 1.5R
    losses: int
    open: int  # or cancelled by a share split
    win_rate: float | None
    average: float | None  # of the closed ones, in risks
    r: float  # the sum


class SessionStat(Stat):
    key: str
    markets: int  # how many it watches
    per_market: float | None  # signals of one instrument on one day


class Bin(BaseModel):
    start: float
    end: float
    count: int


class Standing(BaseModel):
    """A group that did clearly better or worse than the others."""

    about: str
    name: str
    closed: int
    win_rate: float
    average: float


class Results(BaseModel):
    total: Stat
    profit_factor: float | None
    losses_in_a_row: int
    fall: float  # the deepest one of the sum, in risks
    since: date | None
    instruments: list[Stat]  # the most signals first
    sessions: list[SessionStat]
    curve: list[tuple[float, float, float, float, float]]  # seconds, all, and each session
    spread: list[Bin]
    sides: list[Stat]
    entries: list[Stat]
    hours: list[Stat]
    boxes: list[Stat]
    held: list[Stat]
    days: list[Stat]
    step: Literal["day", "week", "month"]  # what the days are: weeks by their Monday
    found: list[Stat]
    best: list[Standing]
    worst: list[Standing]


def stat(name: str, signals: Sequence[Signal], title: str = "") -> Stat:
    kinds = [s.result for s in signals]
    wins, halves, losses = (kinds.count(k) for k in ("win", "half", "loss"))
    closed = wins + halves + losses
    r = sum(s.r or 0 for s in signals)
    return Stat(
        name=name,
        title=title,
        signals=len(signals),
        wins=wins,
        halves=halves,
        losses=losses,
        open=len(signals) - closed,
        win_rate=(wins + halves) / closed if closed else None,
        average=r / closed if closed else None,
        r=r,
    )


def grouped(
    signals: Iterable[Signal], key: Callable[[Signal], str | None], names: Iterable[str] = ()
) -> list[Stat]:
    """In the order of the names, and then in that of the signals. Without a key: left out."""
    found: dict[str, list[Signal]] = {name: [] for name in names}
    for s in signals:
        if (k := key(s)) is not None:
            found.setdefault(k, []).append(s)
    return [stat(name, rows) for name, rows in found.items() if rows]


def results(
    signals: Sequence[Signal], markets: dict[str, int], points: int = MOST_POINTS
) -> Results:
    """The signals have the order of time. `markets` is how many instruments each session has, and
    `points` how many the curve has at most."""
    closed = sorted(
        (s for s in signals if s.closed_at and s.result != "void"), key=lambda s: s.closed_at
    )
    row, longest, total, top, fall = 0, 0, 0.0, 0.0, 0.0
    for s in closed:
        row = row + 1 if s.result == "loss" else 0
        longest = max(longest, row)
        total += s.r
        top = max(top, total)
        fall = max(fall, top - total)
    lost = -sum(min(s.r, 0) for s in closed)

    by_symbol: dict[str, list[Signal]] = defaultdict(list)
    for s in signals:
        by_symbol[s.symbol].append(s)
    instruments = [stat(symbol, rows, rows[0].name) for symbol, rows in by_symbol.items()]
    instruments.sort(key=lambda i: (-i.signals, i.name))

    names = {key: rules.name for key, rules in SESSIONS.items()}
    sessions = []
    for key, name in names.items():
        rows = [s for s in signals if s.session == key]
        possible = markets.get(key, 0) * len({s.day for s in rows})
        sessions.append(
            SessionStat(
                **stat(name, rows).model_dump(),
                key=key,
                markets=markets.get(key, 0),
                per_market=len(rows) / possible if possible else None,
            )
        )

    sides = grouped(
        signals,
        lambda s: f"{names[s.session]} {SIDES[s.side].lower()}",
        [f"{name} {side.lower()}" for name in names.values() for side in SIDES.values()],
    )
    entries = grouped(
        signals,
        lambda s: f"Entry {s.number}" if s.number < 5 else "Entry 5+",
        _numbers("Entry ", 4),
    )
    hours = grouped(signals, lambda s: f"Hour {_hour(s)}", _numbers("Hour ", 8))
    boxes = _by_box(signals)
    days = sorted({s.day for s in signals})
    step = "day"
    if len(days) > MOST_DAYS:
        step = "month" if (days[-1] - days[0]).days > 7 * MOST_WEEKS else "week"

    def day_of(s: Signal) -> str:
        if step == "month":
            return str(s.day.replace(day=1))
        return str(s.day - timedelta(days=s.day.weekday() if step == "week" else 0))

    about = {
        "Session": sessions,
        "Side": grouped(signals, lambda s: SIDES[s.side]),
        "Session and side": sides,
        "Entry": entries,
        "Time": hours,
        "Box": boxes,
    }
    standing = sorted(
        (
            Standing(about=title, name=g.name, closed=n, win_rate=g.win_rate, average=g.average)
            for title, groups in about.items()
            for g in groups
            if (n := g.signals - g.open) >= ENOUGH
        ),
        key=lambda g: -g.average,
    )
    all_of_them = stat("All", signals)
    usual = all_of_them.average or 0
    return Results(
        total=all_of_them,
        profit_factor=sum(max(s.r, 0) for s in closed) / lost if lost else None,
        losses_in_a_row=longest,
        fall=fall,
        since=days[0] if days else None,
        instruments=instruments,
        sessions=sessions,
        curve=_curve(closed, points),
        spread=_spread([s.r for s in closed]),
        sides=sides,
        entries=entries,
        hours=hours,
        boxes=boxes,
        held=grouped(closed, _held, [*(name for _, name in HELD), "Over 8 h"]),
        days=grouped(sorted(signals, key=lambda s: s.day), day_of),
        step=step,
        found=grouped(
            signals,
            lambda s: "Missed" if s.late else "Skipped" if s.skipped else "In time",
            ("In time", "Skipped", "Missed"),
        ),
        best=[g for g in standing if g.average > usual][:4],
        worst=[g for g in reversed(standing) if g.average < usual][:4],
    )


def _numbers(word: str, most: int) -> list[str]:
    return [f"{word}{n + 1}" for n in range(most)]


@cache
def _box_ends(day: date, key: str) -> datetime:
    return session(day, SESSIONS[key])[0] + BOX_CANDLES * STEP


def _hour(s: Signal) -> int:
    """In which hour after the box its candle opened, from 1."""
    return (s.at - STEP - _box_ends(s.day, s.session)) // HOUR + 1


def _held(s: Signal) -> str:
    hours = (s.closed_at - s.at) / HOUR
    return next((name for most, name in HELD if hours < most), "Over 8 h")


def _by_box(signals: Sequence[Signal]) -> list[Stat]:
    """Four groups of the same size, by the height of the box."""
    sizes = sorted(s.box for s in signals)
    if len(sizes) < 4:
        return []
    a, b, c = (sizes[len(sizes) * n // 4] for n in (1, 2, 3))
    texts = [f"{x * 100:.2f}" for x in (a, b, c)]
    names = [
        f"Under {texts[0]}%",
        f"{texts[0]} to {texts[1]}%",
        f"{texts[1]} to {texts[2]}%",
        f"Over {texts[2]}%",
    ]
    return grouped(signals, lambda s: names[(s.box >= a) + (s.box >= b) + (s.box >= c)], names)


def _spread(values: list[float]) -> list[Bin]:
    counts: dict[int, int] = defaultdict(int)
    for r in values:
        # Rounded, so that a loss of 1R is not sometimes a little more.
        counts[int(min(max(round(r, 6), LOWEST), HIGHEST - BIN) // BIN)] += 1
    if not counts:
        return []
    return [
        Bin(start=n * BIN, end=(n + 1) * BIN, count=counts.get(n, 0))
        for n in range(min(counts), max(counts) + 1)
    ]


def _curve(closed: Sequence[Signal], most: int) -> list[tuple[float, float, float, float, float]]:
    """The sum after each time at which trades were closed."""
    if not closed:
        return []
    sums = dict.fromkeys(SESSIONS, 0.0)
    points = [((closed[0].closed_at - STEP).timestamp(), 0.0, 0.0, 0.0, 0.0)]
    for s in closed:
        sums[s.session] += s.r
        point: Any = (s.closed_at.timestamp(), sum(sums.values()), *sums.values())
        if points[-1][0] == point[0]:
            points[-1] = point
        else:
            points.append(point)
    size = max(1, len(points) / most)
    kept = {int(n * size) for n in range(min(len(points), most))} | {len(points) - 1}
    return [points[n] for n in sorted(kept)]
