"""The Opening Range Breakout, by the rules of the user: in words, and the numbers and hours of it.

The program that trades by them is the engine in Rust (engine/src/lib.rs), called by orb_engine.py.
It gets all numbers from here.

The box is the high and low of the first 30 minutes of the American session. A 5-minute candle that
closes outside of it is a signal. The stop is the middle of the box. When the price has gone as far
as the risk (1R), a half is closed there, and the stop of the rest goes to the entry. From 1.5R on
that stop follows the best price at a distance of three usual candles, but never back beyond the
entry. All these stops work by close: only a candle that closes at the stop or beyond it ends the
trade, at the price of that close, and a touch does not. So a loss is usually larger than the risk.
An emergency stop limits it: a touch of 1.5 times the risk against the trade ends it at once.
What counts is the price on the chart, also for a sell, and where the stop was before the candle
moved it. 1R and 1.5R are reached by a touch. The end of a session only closes a trade in profit:
one that has reached 1.5R in it, or 1R when it is a share. What is not decided yet goes on in the
next one, where the market can open beyond every stop. A second signal needs a close back inside
the box, or on its other side, before the first one has reached 1.5R.

The same is traded in two other sessions: on gold and ten currency pairs in the first 30 minutes of
the Asian one, and on these and five other markets in those of London. Both have any number of
signals in a session, also after a 1.5R.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from .candles import NEW_YORK

STEP = timedelta(minutes=5)
BOX_CANDLES = 6
TARGET = 1.5
EMERGENCY = 1.5  # risks against the trade, where a touch ends it
TRAIL = 3  # usual candles between the best price and the stop that follows it
RANGE_CANDLES = 14  # that the usual one is the average of
WON = "win", "half"  # the results that count as won


CURRENCIES = (
    *("EURUSD", "GBPUSD", "AUDUSD", "USDCHF", "USDCAD"),
    *("EURJPY", "GBPJPY", "AUDJPY", "CHFJPY", "CADJPY"),
)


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
    ("GOLD", *CURRENCIES),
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
    ("US100", "US500", "GOLD", "SILVER", "WTI", "BRENT", *CURRENCIES),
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
    result: str | None = None  # win: 1.5R was reached, half: less, loss (also 0R) or void
    r: float | None = None  # of both halves together
    ran_at: datetime | None = None  # when the stop began to follow the price
    trail: float | None = None  # where it is for the next candle, or was for the one that ended it
    # stop: the middle of the box, emergency, breakeven: the entry, trail: 3 ATR, session: its end,
    # or split: of the share
    ended_by: str | None = None


def session(day: date, rules: Rules = ORB_NEW_YORK) -> tuple[datetime, datetime]:
    """When a session begins and ends on this day, in UTC."""
    times = rules.opens, rules.closes
    start, end = (datetime.combine(day, t, rules.zone).astimezone(UTC) for t in times)
    return start, end
