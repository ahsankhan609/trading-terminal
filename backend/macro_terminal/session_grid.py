"""How ORB did on each instrument in each session, for the grid on the Dashboard. Only calculations:
no database, no clock.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from math import sqrt
from typing import Literal, NamedTuple

from pydantic import BaseModel

MOST_DAYS = 120  # longer times are added up by week


class Day(NamedTuple):
    """The signals of one instrument, in one session, on one day."""

    symbol: str
    name: str
    session: str
    day: date
    signals: int
    wins: int  # 1.5R or more
    halves: int  # won, without reaching 1.5R
    losses: int
    earned: float  # all results above zero, in risks
    lost: float  # all below zero, so never positive
    buys: int  # closed ones
    buys_won: int
    buys_r: float


class Part(BaseModel):
    """Some of the closed trades of a box."""

    closed: int = 0
    won: int = 0
    r: float = 0.0

    def add(self, closed: int, won: int, r: float) -> None:
        self.closed += closed
        self.won += won
        self.r += r


class Cell(BaseModel):
    """One instrument in one session."""

    symbol: str
    name: str
    session: str
    signals: int
    wins: int
    halves: int
    losses: int
    open: int  # or cancelled by a share split
    earned: float
    lost: float
    r: float
    buys: Part
    sells: Part
    early: Part  # before the middle of the time of its instrument
    late: Part  # from the middle on
    days: int  # with a closed trade
    # How many times its usual error the average day is away from zero. Days and not trades, because
    # the trades of one day move together.
    sure: float | None
    series: list[float]  # R in each of `starts`


class Grid(BaseModel):
    since: date | None
    until: date | None
    step: Literal["day", "week"]
    starts: list[date]  # days, or the Mondays of weeks
    cells: list[Cell]


def grid(rows: Iterable[Day]) -> Grid:
    boxes: dict[tuple[str, str], list[Day]] = defaultdict(list)
    times: dict[str, list[date]] = {}
    for row in rows:
        boxes[row.symbol, row.session].append(row)
        first, last = times.get(row.symbol, (row.day, row.day))
        times[row.symbol] = [min(first, row.day), max(last, row.day)]
    if not boxes:
        return Grid(since=None, until=None, step="day", starts=[], cells=[])
    since, until = min(t[0] for t in times.values()), max(t[1] for t in times.values())
    step = "week" if (until - since).days >= MOST_DAYS else "day"

    def start(day: date) -> date:
        return day - timedelta(days=day.weekday()) if step == "week" else day

    starts = sorted({start(row.day) for found in boxes.values() for row in found})
    places = {day: n for n, day in enumerate(starts)}
    cells = []
    for (symbol, session), found in sorted(boxes.items()):
        first, last = times[symbol]
        # The same day for all sessions of an instrument, so that they stay comparable.
        middle = first + ((last - first) + timedelta(days=1)) / 2
        parts = {name: Part() for name in ("buys", "sells", "early", "late")}
        series, results = [0.0] * len(starts), []
        for d in found:
            won, r = d.wins + d.halves, d.earned + d.lost
            closed = won + d.losses
            parts["buys"].add(d.buys, d.buys_won, d.buys_r)
            parts["sells"].add(closed - d.buys, won - d.buys_won, r - d.buys_r)
            parts["early" if d.day < middle else "late"].add(closed, won, r)
            series[places[start(d.day)]] += r
            if closed:
                results.append(r)
        wins, halves, losses = (
            sum(getattr(d, k) for d in found) for k in ("wins", "halves", "losses")
        )
        signals = sum(d.signals for d in found)
        cells.append(
            Cell(
                symbol=symbol,
                name=found[0].name,
                session=session,
                signals=signals,
                wins=wins,
                halves=halves,
                losses=losses,
                open=signals - wins - halves - losses,
                earned=sum(d.earned for d in found),
                lost=sum(d.lost for d in found),
                r=sum(results),
                days=len(results),
                sure=_sure(results),
                series=[round(r, 3) for r in series],
                **parts,
            )
        )
    return Grid(since=since, until=until, step=step, starts=starts, cells=cells)


def _sure(results: list[float]) -> float | None:
    n = len(results)
    if n < 2:
        return None
    average = sum(results) / n
    variance = sum((r - average) ** 2 for r in results) / (n - 1)
    return average / sqrt(variance / n) if variance > 1e-12 else None
