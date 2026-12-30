"""The Opening Range Breakout, by the rules of the user. Only calculations: no database, no clock.

The box is the high and low of the first 30 minutes of the American session. A 5-minute candle that
closes outside of it is a signal. The stop is the middle of the box, the target 1.5 times the risk,
and the stop goes to the entry when the price has gone as far as the risk. Nothing else closes a
trade. A second signal needs a close back inside the box, or on its other side, before the first
one has reached its target.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple

from .candles import NEW_YORK

STEP = timedelta(minutes=5)
BOX_CANDLES = 6
OPENS, BOX_ENDS, LAST_ENTRY, CLOSES = time(9, 30), time(10), time(15, 50), time(16)
TARGET = 1.5
MOST = 2  # signals of one day
NEARLY_EVEN = -0.25  # a stop at the entry can still be filled lower, by a jump of the price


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

    moved_at: datetime | None = None
    closed_at: datetime | None = None
    exit: float | None = None
    result: str | None = None  # win, loss, even or void
    r: float | None = None


def session(day: date) -> tuple[datetime, datetime]:
    """When the American shares are traded on this day, in UTC."""
    start, end = (datetime.combine(day, t, NEW_YORK).astimezone(UTC) for t in (OPENS, CLOSES))
    return start, end


def follow(signal: Signal, bars: Iterable[Bar], state: State) -> State:
    """Go on with an open signal. A candle that reaches both stop and target counts as the stop."""
    side, entry, target = signal.side, signal.entry, signal.target
    risk = (entry - signal.stop) * side
    moved = state.moved_at
    stop = entry if moved else signal.stop

    def closed(bar: Bar, price: float, *, won: bool) -> State:
        r = (price - entry) * side / risk
        even = moved is not None and not won and r > NEARLY_EVEN
        result = "even" if even else "win" if r > 0 else "loss"
        return State(moved, bar.ts + STEP, price, result, r)

    for bar in bars:
        extra = 0.0 if side > 0 else bar.spread  # a sell is closed at the price to buy
        opened, high, low, close = (p + extra for p in bar[1:5])
        worst, best = (low, high) if side > 0 else (high, low)
        if (worst - stop) * side <= 0:
            return closed(bar, min(opened, stop) if side > 0 else max(opened, stop), won=False)
        if (best - target) * side >= 0:
            return closed(bar, max(opened, target) if side > 0 else min(opened, target), won=True)
        if moved is None and (best - entry) * side >= risk * (1 - 1e-9):
            moved, stop = bar.ts + STEP, entry
            if (close - entry) * side <= 0:
                return closed(bar, entry, won=False)
    return State(moved)


def signals_of(day: date, bars: Sequence[Bar]) -> list[Signal]:
    """The signals of one day so far, from its candles since 09:30 in New York."""

    def at(clock: time) -> datetime:
        return datetime.combine(day, clock, NEW_YORK).astimezone(UTC)

    opens, box_ends, last_entry = at(OPENS), at(BOX_ENDS), at(LAST_ENTRY)
    box = [b for b in bars if opens <= b.ts < box_ends]
    # A quiet candle in the middle can be missing, but not the first or the last one.
    whole = len(box) >= BOX_CANDLES - 1 and (box[0].ts, box[-1].ts) == (opens, box_ends - STEP)
    if not whole:
        return []
    high, low = max(b.high for b in box), min(b.low for b in box)
    middle = (high + low) / 2
    if high <= low:
        return []
    found: list[Signal] = []
    first = State()
    ready, last = True, 0
    for bar in bars:
        if not box_ends <= bar.ts <= last_entry:
            continue
        if found and first.result is None:
            first = follow(found[0], [bar], first)
        side = 1 if bar.close > high else -1 if bar.close < low else 0
        if side == 0:
            ready = True
            continue
        if not ready and side == last:
            continue
        if len(found) == MOST or (first.result == "win"):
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
