"""How much was traded at each price, and the average price weighted by volume.

No source tells at which price inside a candle the volume was traded, or whether it was bought or
sold. So the volume of the shortest candles there are is spread evenly from their low to their
high, and counts as bought unless the candle closed lower than it opened. TradingView does the same.

The years before the main source come from another one, which counts volume in another unit. Its
volume is multiplied, so that the days beside the change have the same volume in both.
"""

import asyncio
import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal, NamedTuple
from zoneinfo import ZoneInfo, available_timezones

import asyncpg
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field, model_validator

from .candles import NEW_YORK, STEPS
from .charts import LOADED_AS, OLDER_SOURCES, Timeframe

MOST = 30_000  # candles for one profile: three weeks of minutes, or three years of hours
MOST_ROWS = 3000
FINE = 1500  # rows for the levels, which should not depend on the rows on screen
ENOUGH = 100  # rows, for the full smoothing of the curve
LATE = timedelta(days=1)
BESIDE = 60  # days on both sides of a change of source
STAGES = 300  # places at which a developing line is calculated
DAY_STAGES = 96  # each quarter of an hour
FLAT = 1e-4  # the height of a candle without one, in rows
EXACT = timedelta(minutes=15)  # the longest candles that can be told apart by the hour
DAY_BEGINS = timedelta(hours=17)  # in New York
# A thin place: the curve falls by this part from the lower one of the peaks beside it, which must
# be this part of the highest one. It reaches this far up to that peak.
THIN, BESIDE_THIN, REACH = 0.3, 0.2, 0.5

type Values = NDArray[np.float64]
# The size is a number of rows, or of ticks in each. "Least": more ticks where there are too many.
Layout = Literal["rows", "ticks", "least"]
Price = Literal["open", "high", "low", "close", "hl2", "hlc3", "ohlc4"]


class NoVolume(Exception):
    """The message can be shown."""


class Candles(NamedTuple):
    time: NDArray[np.int64]
    open: Values
    high: Values
    low: Values
    close: Values
    volume: Values


class _Part(NamedTuple):
    """The time in which the candles come from one source."""

    id: int
    start: datetime
    end: datetime
    factor: float


class Wanted(BaseModel):
    """What a profile should show."""

    layout: Layout = "rows"
    size: Annotated[int, Field(ge=1, le=100_000)] = 200
    share: Annotated[float, Field(gt=0, le=100)] = 68  # of the volume, in the value area
    grouped: bool = False  # the levels are taken from the rows on screen
    developing: bool = False
    touched: bool = False
    smooth_high: Annotated[float, Field(ge=0, le=12)] = 4  # rows, where there is much volume
    smooth_low: Annotated[float, Field(ge=0, le=12)] = 4
    sensitivity: Annotated[float, Field(gt=0, le=100)] | None = None  # for peaks and valleys
    zone: str = ""  # only these hours of the day, in minutes after midnight there
    opens: Annotated[int, Field(ge=0, lt=1440)] = 0
    closes: Annotated[int, Field(ge=0, le=1440)] = 1440

    @model_validator(mode="after")
    def _check(self):
        if self.zone and self.zone not in available_timezones():
            raise ValueError("Unknown time zone.")
        if self.layout == "rows" and self.size > 1000:
            raise ValueError("At most 1000 rows.")
        return self


class Touched(BaseModel):
    """When the price came back to a level after the profile ended."""

    poc: int | None
    vah: int | None
    val: int | None
    vwap: int | None


class Stage(NamedTuple):
    """The levels as they were at a time."""

    time: int
    poc: float
    vah: float
    val: float
    vwap: float
    deviation: float


class Profile(BaseModel):
    low: float  # where the lowest row begins
    high: float
    step: float  # the height of a row
    up: list[float]  # the lowest row first
    down: list[float]
    poc: float  # the price with the most volume
    vah: float  # the value area
    val: float
    vwap: float
    deviation: float  # of the prices from it
    candles: int
    timeframe: str  # the shortest candles that were used
    developing: list[Stage]
    curve: list[float]  # the smoothed volume of each row
    thin: list[tuple[int, int]]  # the first and last row of each place with little volume
    peaks: list[float]
    valleys: list[float]
    touched: Touched | None = None


class Day(Profile):
    start: int
    end: int


class Factor(BaseModel):
    """Volume before `until` must be multiplied by this."""

    until: int
    factor: float


class Sums(BaseModel):
    """What the average needs to know of the candles before those on screen."""

    volume: float
    money: float  # price times volume
    squares: float  # price times price times volume
    factors: list[Factor]  # newest first


async def _parts(
    db: asyncpg.Pool, instrument: asyncpg.Record, start: datetime, end: datetime
) -> tuple[list[_Part], list[Factor]]:
    """The sources of this time, oldest first, and all changes of source after `start`."""
    names = [instrument["symbol"], *(instrument["symbol"] + tail for tail in OLDER_SOURCES)]
    rows = await db.fetch(
        "SELECT i.id, (SELECT min(ts) FROM candles c WHERE c.instrument_id = i.id"
        " AND c.timeframe = '1d') AS first FROM instruments i"
        " WHERE i.symbol = ANY($1) AND (i.id = $2 OR NOT i.in_watchlist)"
        " ORDER BY array_position($1, i.symbol)",
        names,
        instrument["id"],
    )
    parts, factors = [], []
    until, factor, newer = end, 1.0, None
    for row in rows:
        if row["first"] is None or (newer and row["first"] >= newer["first"]):
            continue
        if newer:
            until = newer["first"]
            factor *= await _factor(db, newer["id"], row["id"], until)
            factors.append(Factor(until=int(until.timestamp()), factor=factor))
        begins = max(start, row["first"])
        if begins < min(until, end):
            parts.append(_Part(row["id"], begins, min(until, end), factor))
        newer = row
        if row["first"] <= start:
            break
    return parts[::-1], factors


async def _factor(db: asyncpg.Pool, newer: int, older: int, at: datetime) -> float:
    days = (
        "SELECT avg(volume)::float8 FROM (SELECT volume FROM candles"
        " WHERE instrument_id = $1 AND timeframe = '1d' AND "
    )
    after = await db.fetchval(days + "ts >= $2 ORDER BY ts LIMIT $3) d", newer, at, BESIDE)
    before = await db.fetchval(days + "ts < $2 ORDER BY ts DESC LIMIT $3) d", older, at, BESIDE)
    return after / before if after and before else 0.0


async def _shortest(db: asyncpg.Pool, part: _Part, most: int, wanted: str | None) -> str:
    """The shortest candles that reach back to the start and are not too many."""
    rows = await db.fetch(
        "SELECT t AS timeframe, (SELECT min(ts) FROM candles WHERE instrument_id = $1"
        " AND timeframe = t) AS first FROM unnest($2::text[]) t",
        part.id,
        list(STEPS),
    )
    first = {r["timeframe"]: r["first"] for r in rows if r["first"]}
    now = datetime.now(UTC)
    # Where the source itself begins, short candles can begin a little later than the daily ones.
    late = LATE if part.start == first.get("1d") else timedelta(0)
    fits = [
        t
        for t, step in STEPS.items()
        if t in first
        and first[t] <= part.start + late
        and (min(part.end, now) - part.start) / step <= most
    ]
    if wanted in fits:
        return wanted
    return next((t for t in fits if t != "1w"), "1d")


async def _load(
    db: asyncpg.Pool, parts: list[_Part], most: int, wanted: str | None = None
) -> tuple[Candles, str]:
    found: list[asyncpg.Record] = []
    used = []
    for part in parts:
        timeframe = await _shortest(db, part, most, wanted)
        used.append(timeframe)
        rows = await _read(db, part, timeframe, part.start)
        # Longer candles are only loaded again every hour or so. The minutes know what came since.
        if rows and timeframe != "1m":
            minutes = await _read(db, part, "1m", rows[-1]["ts"])
            if minutes and minutes[0]["ts"] - rows[-1]["ts"] < STEPS["5m"]:
                rows = rows[:-1] + minutes
        found += rows
    columns = np.array([tuple(r)[1:] for r in found], dtype=float).reshape(-1, 5).T
    times = np.array([int(r["ts"].timestamp()) for r in found], dtype=np.int64)
    shortest = min(used, key=lambda t: STEPS[t], default="1d")
    return Candles(times, *columns), shortest


async def _read(
    db: asyncpg.Pool, part: _Part, timeframe: str, start: datetime
) -> list[asyncpg.Record]:
    return await db.fetch(
        "SELECT ts, bid_open::float8, bid_high::float8, bid_low::float8, bid_close::float8,"
        " coalesce(volume, 0)::float8 * $5 AS volume FROM candles WHERE instrument_id = $1"
        " AND timeframe = $2 AND ts >= $3 AND ts < $4 ORDER BY ts",
        part.id,
        timeframe,
        start,
        part.end,
        part.factor,
    )


async def profile(
    db: asyncpg.Pool, instrument: asyncpg.Record, start: datetime, end: datetime, wanted: Wanted
) -> Profile:
    parts, _ = await _parts(db, instrument, start, end)
    candles, timeframe = await _load(db, parts, MOST)
    chosen = _chosen(candles, timeframe, wanted)
    if not _has_volume(chosen):
        raise NoVolume(f"No volume is known for {instrument['symbol']} in this time.")
    tick = await _tick(db, instrument)
    found = await asyncio.to_thread(calculate, chosen, timeframe, tick, wanted)
    if wanted.touched and end < datetime.now(UTC):
        parts, _ = await _parts(db, instrument, end, datetime.now(UTC) + timedelta(days=1))
        later, _ = await _load(db, parts, MOST)
        found.touched = _touched(later, found)
    return found


async def days(
    db: asyncpg.Pool, instrument: asyncpg.Record, count: int, newest: bool, wanted: Wanted
) -> list[Day]:
    """A profile for each of the last trading days, oldest first: only the newest, or the others.

    A day begins at 17:00 in New York, like the daily candles of IC Markets.
    """
    now = datetime.now(UTC)
    back = 5 if newest else count * 7 / 5 + 6  # with weekends and a holiday
    parts, _ = await _parts(db, instrument, now - timedelta(days=back), now + timedelta(days=1))
    candles, timeframe = await _load(db, parts, MOST)
    if not len(candles.time):
        raise NoVolume(f"There are no candles of {instrument['symbol']} for this.")
    shifted = _local(candles.time, NEW_YORK) + 86400 - int(DAY_BEGINS.total_seconds())
    numbers = shifted // 86400
    # The first day is not complete.
    every = np.unique(numbers)[1:]
    chosen = every[-1:] if newest else every[:-1][-count:]
    tick = await _tick(db, instrument)
    found = []
    for number in chosen.tolist():
        inside = numbers == number
        own = _chosen(_only(candles, inside), timeframe, wanted)
        if not _has_volume(own):
            continue
        day = date(1970, 1, 1) + timedelta(days=number)
        start, end = (
            int(datetime.combine(d, time(), NEW_YORK).timestamp() + DAY_BEGINS.total_seconds())
            for d in (day - timedelta(days=1), day)
        )
        made = await asyncio.to_thread(calculate, own, timeframe, tick, wanted, DAY_STAGES)
        if wanted.touched and not newest:
            made.touched = _touched(_only(candles, numbers > number), made)
        found.append(Day(**dict(made), start=start, end=end))
    if not found:
        raise NoVolume(f"No volume is known for {instrument['symbol']} in these days.")
    return found


async def _tick(db: asyncpg.Pool, instrument: asyncpg.Record) -> float:
    decimals = await db.fetchval(
        "SELECT price_decimals FROM instruments WHERE id = $1", instrument["id"]
    )
    return 10**-decimals


def _only(c: Candles, which: NDArray[np.bool_]) -> Candles:
    return Candles(*(column[which] for column in c))


def _has_volume(c: Candles) -> bool:
    """The reference rates have a volume on a handful of days, which would mislead."""
    return bool(np.count_nonzero(c.volume) > len(c.volume) / 2)


def _local(times: NDArray[np.int64], zone: ZoneInfo) -> NDArray[np.int64]:
    """What the clock there shows, as seconds since 1970."""
    hours, places = np.unique(times // 3600, return_inverse=True)
    offsets = [
        int(datetime.fromtimestamp(h * 3600, zone).utcoffset().total_seconds())
        for h in hours.tolist()
    ]
    return times + np.array(offsets, dtype=np.int64)[places]


def _chosen(c: Candles, timeframe: str, wanted: Wanted) -> Candles:
    """Only the candles in the hours that count."""
    if not wanted.zone or not len(c.time):
        return c
    if STEPS[timeframe] > EXACT:
        raise NoVolume("This is too long to count only some hours. Choose less than a year.")
    minutes = _local(c.time, ZoneInfo(wanted.zone)) % 86400 // 60
    after, before = minutes >= wanted.opens, minutes < wanted.closes
    # Hours such as 22:00 to 6:00 go over midnight.
    return _only(c, after & before if wanted.opens < wanted.closes else after | before)


def _touched(c: Candles, found: Profile) -> Touched:
    def first(price: float) -> int | None:
        at = np.flatnonzero((c.low <= price) & (c.high >= price))
        return int(c.time[at[0]]) if len(at) else None

    return Touched(**{id: first(getattr(found, id)) for id in Touched.model_fields})


def calculate(
    c: Candles, timeframe: str, tick: float, wanted: Wanted, most_stages: int = STAGES
) -> Profile:
    low, high = float(c.low.min()), float(c.high.max())
    span = max(high - low, tick)

    def rows_of(ticks: int) -> tuple[float, int]:
        return ticks * tick, max(1, math.ceil(span / (ticks * tick) - 1e-6))

    finest = math.ceil(span / tick / FINE)
    size = {
        "rows": max(1, round(span / wanted.size / tick)),
        "ticks": wanted.size,
        "least": max(wanted.size, finest),
    }[wanted.layout]
    step, rows = rows_of(size)
    if rows > MOST_ROWS:
        raise NoVolume(f"That makes {rows:,} rows. Choose more ticks per row.")
    rising = c.close >= c.open
    up = _spread(_only(c, rising), low, step, rows)
    down = _spread(_only(c, ~rising), low, step, rows)

    # The levels stay where they are when only the rows on screen get higher or lower.
    fine, count = (step, rows) if wanted.grouped else rows_of(finest)
    share = wanted.share / 100
    typical = (c.high + c.low + c.close) / 3
    weights = np.cumsum(c.volume)
    money, squares = np.cumsum(typical * c.volume), np.cumsum(typical**2 * c.volume)

    def average(i: int) -> tuple[float, float]:
        mean = money[i] / weights[i]
        return float(mean), float(math.sqrt(max(0.0, squares[i] / weights[i] - mean * mean)))

    stages = min(len(c.time), most_stages) if wanted.developing else 1
    total, developing = np.zeros(count), []
    for group in np.array_split(np.arange(len(c.time)), stages):
        total += _spread(Candles(*(column[group] for column in c)), low, fine, count)
        last = int(group[-1])
        if wanted.developing and weights[last] > 0:
            levels = _levels(total, low, fine, share)
            developing.append(Stage(int(c.time[last]), *levels, *average(last)))
    poc, vah, val = _levels(total, low, fine, share)
    vwap, deviation = average(-1)
    # Four rows are little of 200, but would leave nothing of a shape with 20.
    softer = min(1, rows / ENOUGH)
    curve = _curve(up + down, wanted.smooth_high * softer, wanted.smooth_low * softer)
    peaks, valleys = _nodes(total, wanted.sensitivity) if wanted.sensitivity else ([], [])
    return Profile(
        low=low,
        high=high,
        step=step,
        up=up.tolist(),
        down=down.tolist(),
        poc=poc,
        vah=vah,
        val=val,
        vwap=vwap,
        deviation=deviation,
        candles=len(c.time),
        timeframe=timeframe,
        developing=developing,
        curve=curve.tolist(),
        thin=_thin(curve),
        peaks=[low + (i + 0.5) * fine for i in peaks],
        valleys=[low + (i + 0.5) * fine for i in valleys],
    )


def _spread(c: Candles, low: float, step: float, rows: int) -> Values:
    """The volume in each row, when that of a candle is spread evenly from its low to its high.

    Below an edge there is from each candle nothing, then a part that grows evenly, then all. The
    sum of such lines needs only the places where they begin and end, which is much faster than
    looking at every candle in every row.
    """
    begin = np.round((c.low - low) / step, 6)
    height = np.maximum(np.round((c.high - c.low) / step, 6), FLAT)
    slope, moved = np.zeros(rows + 2), np.zeros(rows + 2)
    for at, steep in ((begin, c.volume / height), (begin + height, -c.volume / height)):
        edge = np.minimum(np.floor(at).astype(int) + 1, rows + 1)
        slope += np.bincount(edge, steep, rows + 2)
        moved += np.bincount(edge, steep * at, rows + 2)
    below = np.arange(rows + 1) * np.cumsum(slope)[:-1] - np.cumsum(moved)[:-1]
    below[-1] = c.volume.sum()  # the highest price belongs to the last row
    return np.maximum(np.diff(below), 0)


def _smooth(values: Values, rows: float) -> Values:
    if rows <= 0:
        return values
    reach = math.ceil(rows * 3)
    bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) / rows) ** 2)
    whole = np.convolve(np.ones(len(values)), bell)[reach : reach + len(values)]
    return np.convolve(values, bell)[reach : reach + len(values)] / whole


def _curve(volume: Values, high: float, low: float) -> Values:
    """The edge of the profile as a smooth line. Two kinds of smoothing go over into each other."""
    much = _smooth(volume, high)
    if high == low:
        return much
    part = much / (much.max() or 1)
    return much * part + _smooth(volume, low) * (1 - part)


def _dips(values: Values) -> list[tuple[int, float]]:
    """Every place lower than both sides, and the lower one of the peaks beside it.

    A side ends where it gets lower than the place itself.
    """
    v = values.tolist()
    found = []
    for i in range(1, len(v) - 1):
        if not (v[i] < v[i - 1] and v[i] <= v[i + 1]):
            continue
        sides = []
        for step in (-1, 1):
            k, most = i + step, v[i]
            while 0 <= k < len(v) and v[k] >= v[i]:
                most = max(most, v[k])
                k += step
            sides.append(most)
        if min(sides) > v[i]:
            found.append((i, min(sides)))
    return found


def _thin(curve: Values) -> list[tuple[int, int]]:
    most = float(curve.max())
    found: list[tuple[int, int]] = []
    for i, peak in _dips(curve):
        lowest = float(curve[i])
        if peak < most * BESIDE_THIN or lowest > peak * (1 - THIN):
            continue
        limit = lowest + (peak - lowest) * REACH
        first = last = i
        while first > 0 and curve[first - 1] <= limit:
            first -= 1
        while last < len(curve) - 1 and curve[last + 1] <= limit:
            last += 1
        if not found or first > found[-1][1]:
            found.append((first, last))
    return found


def _nodes(volume: Values, sensitivity: float) -> tuple[list[int], list[int]]:
    """The rows that stand out with much or little volume.

    By how much is told by the sensitivity: a percentage of the most volume in one row.
    """
    smooth = _smooth(volume, len(volume) / 150)
    least = float(smooth.max()) * sensitivity / 100
    valleys = [i for i, peak in _dips(smooth) if peak - smooth[i] >= least]
    # Upside down, with nothing traded beyond the ends, a peak is a valley.
    turned = -np.concatenate(([0.0], smooth, [0.0]))
    peaks = [i - 1 for i, side in _dips(turned) if side - turned[i] >= least]
    return peaks, valleys


def _levels(volume: Values, low: float, step: float, share: float) -> tuple[float, float, float]:
    """The price with the most volume, and the area around it that has `share` of all volume.

    The area grows by the row above or below it, whichever has more, and stops before it would
    pass the share. Of two equal rows it takes the one nearer to the most traded, then the upper.
    TradingView describes it like this.
    """
    top = bottom = poc = int(volume.argmax())
    values = volume.tolist()
    end = len(values)
    values += (-1.0, -1.0)  # beyond both ends: the last one is also the one before the first
    left = sum(values[:end]) * share * (1 + 1e-9) - values[poc]
    above, below = values[top + 1], values[bottom - 1]
    while True:
        higher = above > below or (above == below and top - poc <= poc - bottom)
        more = above if higher else below
        if more < 0 or more > left:
            break
        left -= more
        if higher:
            top += 1
            above = values[top + 1]
        else:
            bottom -= 1
            below = values[bottom - 1]
    return low + (poc + 0.5) * step, low + (top + 1) * step, low + bottom * step


async def sums(
    db: asyncpg.Pool,
    instrument: asyncpg.Record,
    timeframe: Timeframe,
    start: datetime,
    end: datetime,
    price: Price,
) -> Sums:
    """For an average that starts at `start`, everything before the candle at `end`."""
    _, factors = await _parts(db, instrument, start, datetime.max.replace(tzinfo=UTC))
    if end <= start:
        return Sums(volume=0, money=0, squares=0, factors=factors)
    parts, _ = await _parts(db, instrument, start, end)
    wanted = LOADED_AS.get(timeframe, timeframe)
    c, _ = await _load(db, parts, 4 * MOST, wanted)
    prices = {
        "open": c.open,
        "high": c.high,
        "low": c.low,
        "close": c.close,
        "hl2": (c.high + c.low) / 2,
        "hlc3": (c.high + c.low + c.close) / 3,
        "ohlc4": (c.open + c.high + c.low + c.close) / 4,
    }[price]
    money = prices * c.volume
    return Sums(
        volume=float(c.volume.sum()),
        money=float(money.sum()),
        squares=float((money * prices).sum()),
        factors=factors,
    )
