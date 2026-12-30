"""The Opening Range Breakout, by the rules of the user. Only calculations: no database, no clock.

The box is the high and low of the first 30 minutes of the American session. A 5-minute candle that
closes outside of it is a signal. The stop is the middle of the box, the target 1.5 times the risk,
and the stop goes to the entry when the price has gone as far as the risk. Nothing else closes a
trade. A second signal needs a close back inside the box, or on its other side, before the first
one has reached its target.

"ORB Asia" is the same on gold in the first 30 minutes of the Asian session, with any number of
signals in a session, also after one has reached its target.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from .candles import NEW_YORK

STEP = timedelta(minutes=5)
BOX_CANDLES = 6
TARGET = 1.5
NEARLY_EVEN = -0.25  # a stop at the entry can still be filled lower, by a jump of the price


class Rules(NamedTuple):
    """When and where a strategy trades. The clock is that of its session."""

    key: str
    name: str
    zone: ZoneInfo
    opens: time
    box_ends: time
    last_entry: time  # when the last candle opens that can be a signal
    closes: time
    most: int | None  # signals of one day. None: no limit, also after a target was reached
    symbols: tuple[str, ...]  # empty: all
    share_days: bool  # only when the American share market opens


ORB = Rules(
    "orb", "ORB", NEW_YORK, time(9, 30), time(10), time(15, 50), time(16), 2, (), share_days=True
)
ORB_ASIA = Rules(
    "orb-asia",
    "ORB Asia",
    ZoneInfo("Asia/Tokyo"),
    time(9),
    time(9, 30),
    time(15, 25),
    time(15, 30),
    None,
    ("GOLD",),
    share_days=False,
)
STRATEGIES = {rules.key: rules for rules in (ORB, ORB_ASIA)}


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


def session(day: date, rules: Rules = ORB) -> tuple[datetime, datetime]:
    """When the session of a strategy begins and ends on this day, in UTC."""
    times = rules.opens, rules.closes
    start, end = (datetime.combine(day, t, rules.zone).astimezone(UTC) for t in times)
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


def signals_of(day: date, bars: Sequence[Bar], rules: Rules = ORB) -> list[Signal]:
    """The signals of one day so far, from its candles since the session opened."""

    def at(clock: time) -> datetime:
        return datetime.combine(day, clock, rules.zone).astimezone(UTC)

    opens, box_ends, last_entry = at(rules.opens), at(rules.box_ends), at(rules.last_entry)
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
        if rules.most and found and first.result is None:
            first = follow(found[0], [bar], first)
        side = 1 if bar.close > high else -1 if bar.close < low else 0
        if side == 0:
            ready = True
            continue
        if not ready and side == last:
            continue
        if rules.most and (len(found) == rules.most or first.result == "win"):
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
