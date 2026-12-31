"""The Opening Range Breakout, by the rules of the user. Only calculations: no database, no clock.

The box is the high and low of the first 30 minutes of the American session. A 5-minute candle that
closes outside of it is a signal. The stop is the middle of the box. When the price has gone as far
as the risk (1R), a half is closed there, which makes it a won trade, and the stop of the rest goes
to the entry. From 1.5R on a second stop follows the best price at a distance of three usual
candles: a candle that closes beyond it ends the trade, a touch does not. The rest is also closed
when the session ends. When 1.5R comes after the session, that is the end of the next one. A second
signal needs a close back inside the box, or on its other side, before the first one has reached
1.5R.

The same is traded in two other sessions: on gold in the first 30 minutes of the Asian one, and on
six markets in those of London. Both have any number of signals in a session, also after a 1.5R.
"""

from collections import deque
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import NamedTuple
from zoneinfo import ZoneInfo

from .candles import NEW_YORK

STEP = timedelta(minutes=5)
BOX_CANDLES = 6
TARGET = 1.5
TRAIL = 3  # usual candles between the best price and the stop that follows it
RANGE_CANDLES = 14  # that the usual one is the average of
WON = "win", "half"  # the results that count as won


class Rules(NamedTuple):
    """One session in which ORB is traded. The clock is that of its place."""

    key: str
    name: str
    zone: ZoneInfo
    opens: time
    box_ends: time
    last_entry: time  # when the last candle opens that can be a signal
    closes: time
    most: int | None  # signals of one day. None: no limit, also after a 1.5R
    symbols: tuple[str, ...]  # empty: all
    share_days: bool  # only when the American share market opens


ORB_NEW_YORK = Rules(
    "new-york",
    "New York",
    NEW_YORK,
    time(9, 30),
    time(10),
    time(15, 50),
    time(16),
    2,
    (),
    share_days=True,
)
ORB_ASIA = Rules(
    "asia",
    "Asia",
    ZoneInfo("Asia/Tokyo"),
    time(9),
    time(9, 30),
    time(15, 25),
    time(15, 30),
    None,
    ("GOLD",),
    share_days=False,
)
ORB_LONDON = Rules(
    "london",
    "London",
    ZoneInfo("Europe/London"),
    time(8),
    time(8, 30),
    time(15, 55),
    time(16),
    None,
    ("US100", "US500", "GOLD", "SILVER", "WTI", "BRENT"),
    share_days=False,
)
SESSIONS = {rules.key: rules for rules in (ORB_ASIA, ORB_LONDON, ORB_NEW_YORK)}


class Bar(NamedTuple):
    ts: datetime  # when it opened. The prices are those to sell at
    open: float
    high: float
    low: float
    close: float
    spread: float


class Signal(NamedTuple):
    number: int
    side: int  # 1: buy, -1: sell
    at: datetime  # when its candle closed
    entry: float
    stop: float
    target: float
    box_high: float
    box_low: float
    spread: float


class State(NamedTuple):
    """What became of a signal."""

    moved_at: datetime | None = None  # when a half was closed, and the stop went to the entry
    half: float | None = None  # what that half was closed at
    closed_at: datetime | None = None
    exit: float | None = None
    result: str | None = None  # win: 1.5R was reached, half: only 1R, loss or void
    r: float | None = None  # of both halves together
    ran_at: datetime | None = None  # when the stop began to follow the price
    trail: float | None = None  # and where it is. Only a close beyond it counts


def session(day: date, rules: Rules = ORB_NEW_YORK) -> tuple[datetime, datetime]:
    """When a session begins and ends on this day, in UTC."""
    times = rules.opens, rules.closes
    start, end = (datetime.combine(day, t, rules.zone).astimezone(UTC) for t in times)
    return start, end


def usual_range(bars: Sequence[Bar]) -> float:
    """The average true range of the last candles. The first one is only there for its close."""
    ranges = [
        max(b.high, before.close) - min(b.low, before.close)
        for before, b in pairwise(bars[-RANGE_CANDLES - 1 :])
    ]
    return sum(ranges) / len(ranges) if ranges else 0.0


def follow(
    signal: Signal,
    bars: Iterable[Bar],
    state: State,
    ends: Callable[[datetime], datetime],
    before: Sequence[Bar] = (),
) -> State:
    """Go on with an open signal. A candle that reaches both stop and target counts as the stop.

    `ends` gives the first end of its session after a time, and `before` are the candles just before
    these. A trade whose stop follows the price already cannot be continued: begin again at the
    signal.
    """
    side, entry, target = signal.side, signal.entry, signal.target
    risk = (entry - signal.stop) * side
    one = entry + side * risk
    moved, half = state.moved_at, state.half
    stop = entry if moved else signal.stop
    ran = until = None
    top = trail = entry
    seen = deque(before, RANGE_CANDLES + 1)
    better, worse = (max, min) if side > 0 else (min, max)

    def closed(bar: Bar, price: float) -> State:
        r = (price - entry) * side / risk
        if half is not None:
            r = (r + (half - entry) * side / risk) / 2
        # A jump of the price far beyond the entry can still take more than the first half earned.
        result = "win" if ran and r > 0 else "half" if r > 0 else "loss"
        return State(moved, half, bar.ts + STEP, price, result, r, ran, trail if ran else None)

    for bar in bars:
        seen.append(bar)
        extra = 0.0 if side > 0 else bar.spread  # a sell is closed at the price to buy
        opened, high, low, close = (p + extra for p in bar[1:5])
        worst, best = (low, high) if side > 0 else (high, low)
        if until and bar.ts >= until:  # the last candles of the session are missing
            return closed(bar, opened)
        if (worst - stop) * side <= 0:
            return closed(bar, worse(opened, stop))
        first = moved is None and (best - entry) * side >= risk * (1 - 1e-9)
        if first:
            moved, stop = bar.ts + STEP, entry
            half = better(opened, one)
        if ran is None and (best - target) * side >= 0:
            ran, until = bar.ts + STEP, ends(bar.ts)
        if first and (close - entry) * side <= 0:
            return closed(bar, entry)
        if until:
            if bar.ts + STEP >= until:
                return closed(bar, close)
            top = better(top, best)
            trail = better(trail, top - side * TRAIL * usual_range(tuple(seen)))
            if (close - trail) * side <= 0:
                return closed(bar, close)
    return State(moved, half, ran_at=ran, trail=trail if ran else None)


def signals_of(
    day: date,
    bars: Sequence[Bar],
    rules: Rules = ORB_NEW_YORK,
    edges: tuple[float, float] | None = None,
) -> list[Signal]:
    """The signals of one day so far, from its candles since the session opened.

    `edges` are the high and low of the box when they are known from elsewhere.
    """

    def at(clock: time) -> datetime:
        return datetime.combine(day, clock, rules.zone).astimezone(UTC)

    opens, box_ends, last_entry = at(rules.opens), at(rules.box_ends), at(rules.last_entry)
    box = [b for b in bars if opens <= b.ts < box_ends]
    # A quiet candle in the middle can be missing, but not the first or the last one.
    whole = len(box) >= BOX_CANDLES - 1 and (box[0].ts, box[-1].ts) == (opens, box_ends - STEP)
    if not whole and edges is None:
        return []
    high, low = edges or (max(b.high for b in box), min(b.low for b in box))
    middle = (high + low) / 2
    if high <= low:
        return []
    found: list[Signal] = []
    first = State()
    ready, last = True, 0
    for bar in bars:
        if not box_ends <= bar.ts <= last_entry:
            continue
        if rules.most and found and first.result is None and not first.ran_at:
            first = follow(found[0], [bar], first, lambda _: at(rules.closes))
        side = 1 if bar.close > high else -1 if bar.close < low else 0
        if side == 0:
            ready = True
            continue
        if not ready and side == last:
            continue
        if rules.most and (len(found) == rules.most or first.ran_at):
            break
        ready, last = False, side
        entry = bar.close + (bar.spread if side > 0 else 0)
        risk = (entry - middle) * side
        target = entry + side * TARGET * risk
        found.append(
            Signal(
                len(found) + 1, side, bar.ts + STEP, entry, middle, target, high, low, bar.spread
            )
        )
    return found
