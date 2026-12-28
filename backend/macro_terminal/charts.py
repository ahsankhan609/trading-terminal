"""Candles for the charts, one page at a time."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, NamedTuple

import asyncpg
from pydantic import BaseModel

from .candles import ICMARKETS_CLOCK, NEW_YORK, STEPS, server_to_utc, utc_to_server

Timeframe = Literal[
    "1m",
    "2m",
    "3m",
    "5m",
    "10m",
    "15m",
    "30m",
    "45m",
    "1h",
    "2h",
    "3h",
    "4h",
    "6h",
    "12h",
    "1d",
    "1w",
    "1mo",
    "3mo",
    "6mo",
    "12mo",
]
# Timeframes that no source supplies. The database builds these from the 1m and daily candles.
VIEWS = {"2m": "candles_2m", "3m": "candles_3m", "1mo": "candles_1mo"}
# These are put together here, from longer candles, because those reach back many more years.
BUILT = {
    "10m": ("5m", 2),
    "45m": ("15m", 3),
    "2h": ("1h", 2),
    "3h": ("1h", 3),
    "6h": ("1h", 6),
    "12h": ("1h", 12),
}
# Put together from the monthly ones by the calendar: quarters, half years and years.
MONTHS = {"3mo": 3, "6mo": 6, "12mo": 12}
LOADED_AS = (
    {tf: base for tf, (base, _) in BUILT.items()}
    | {"2m": "1m", "3m": "1m", "1mo": "1d"}
    | dict.fromkeys(MONTHS, "1d")
)

# Trading days end at 17:00 in New York. The index with the 10-year yield stops earlier.
DAY_ENDS = {"rate": time(15)}

# Rows with candles from other sources for the years before, such as GOLD.MQ. The first one that
# has candles goes first, and the next one continues where that ends.
OLDER_SOURCES = {".MQ": "MetaQuotes", ".YAHOO": "Yahoo Finance"}

# How much longer candles take than their number says: markets close at night and at weekends.
CLOSED = 1.6
LONG_WEEKEND = timedelta(days=10)


class Bar(NamedTuple):
    time: int  # seconds since 1970
    open: float
    high: float
    low: float
    close: float
    volume: float | None


class Older(BaseModel):
    """The candles before `until` come from another source. Sources are never mixed."""

    source: str
    until: int


class Page(BaseModel):
    bars: list[Bar]  # oldest first
    older: list[Older] = []  # where the source changes, newest first
    closes_at: int | None = None  # when the newest candle is finished


async def page(
    db: asyncpg.Pool,
    instrument: asyncpg.Record,
    timeframe: Timeframe,
    before: datetime | None,
    limit: int,
) -> Page:
    """The newest candles that start before `before`."""
    id = instrument["id"]
    rows = await _fetch(db, id, timeframe, before, limit + 1)
    if len(rows) > limit:
        found, older = rows[-limit:], []
    else:  # this is the start of what the source has
        found, older, oldest = await _with_older(db, instrument, timeframe, before, limit, rows)
        if timeframe in MONTHS and found and await _starts_late(db, oldest, found[0], timeframe):
            found = found[1:]
            older = [c for c in older if found and c.until > found[0].time]
    closes_at = None
    if found and before is None:
        # A candle of the older source is never the newest one.
        found[-1] = await _brought_up_to_date(db, id, timeframe, found[-1])
        end = closes(found[-1].time, timeframe, instrument["asset_class"])
        closes_at = int(end.timestamp())
    return Page(bars=found, older=older, closes_at=closes_at)


async def _fetch(
    db: asyncpg.Pool, id: int, timeframe: Timeframe, before: datetime | None, limit: int
) -> list[Bar]:
    """The newest candles of one source, oldest first. There can be a few more than `limit`."""
    if timeframe in BUILT or timeframe in MONTHS:
        base, size = BUILT.get(timeframe) or ("1mo", MONTHS[timeframe])
        asked = (limit + 2) * size  # one more than the page, and one that is left out below
        parts = await _fetch(db, id, base, before, asked)
        if parts and before is None:
            parts[-1] = await _brought_up_to_date(db, id, base, parts[-1])
        built = _put_together(parts, timeframe)
        return built[1:] if len(parts) >= asked else built  # the first one may miss a part
    if timeframe not in STEPS:
        return await _read(db, id, timeframe, None, before, limit)
    # The table has a part for every quarter since 1970, and the database takes long to plan a
    # question about all of them. So it is asked about the time that should be enough first.
    since = (before or datetime.now(UTC)) - STEPS[timeframe] * limit * CLOSED - LONG_WEEKEND
    first = await db.fetchval(
        "SELECT first_candle FROM history WHERE instrument_id = $1 AND timeframe = $2 AND complete",
        id,
        timeframe,
    )
    if first and first >= since:
        return await _read(db, id, timeframe, first, before, limit)
    rows = await _read(db, id, timeframe, since, before, limit)
    if len(rows) >= limit:
        return rows
    return await _read(db, id, timeframe, first, since, limit - len(rows)) + rows


async def _read(
    db: asyncpg.Pool,
    id: int,
    timeframe: Timeframe,
    since: datetime | None,
    before: datetime | None,
    limit: int,
) -> list[Bar]:
    table = VIEWS.get(timeframe, "candles")
    only = f"AND timeframe = '{timeframe}'" if timeframe in STEPS else ""
    rows = await db.fetch(
        "SELECT ts, bid_open, bid_high, bid_low, bid_close, volume"  # noqa: S608
        f" FROM {table} WHERE instrument_id = $1 {only}"
        " AND ts >= coalesce($2, '-infinity'::timestamptz)"
        " AND ts < coalesce($3, 'infinity'::timestamptz) ORDER BY ts DESC LIMIT $4",
        id,
        since,
        before,
        limit,
    )
    return [Bar(int(ts.timestamp()), *prices) for ts, *prices in reversed(rows)]


def step(timeframe: Timeframe) -> timedelta:
    """How long a candle is, for every timeframe shorter than a month."""
    if timeframe in BUILT:
        base, size = BUILT[timeframe]
        return STEPS[base] * size
    return STEPS.get(timeframe) or STEPS["1m"] * int(timeframe.removesuffix("m"))


def _period(start: int, months: int) -> date:
    """The first day of the month, quarter, half year or year of a candle that starts then."""
    # A day opens on the evening before in UTC, so the middle of it has the right date.
    day = (datetime.fromtimestamp(start, UTC) + timedelta(hours=12)).date()
    return date(day.year, (day.month - 1) // months * months + 1, 1)


def _next_period(first: date, months: int) -> date:
    years, month = divmod(first.month - 1 + months, 12)
    return date(first.year + years, month + 1, 1)


def _put_together(parts: list[Bar], timeframe: Timeframe) -> list[Bar]:
    """Longer candles. Those of hours and minutes start at midnight on the broker's clock, like the
    ones it sends. Those of months go by the calendar, and start where their first month does."""
    months = MONTHS.get(timeframe)
    seconds = 0 if months else int(step(timeframe).total_seconds())
    built: list[Bar] = []
    current = None
    for part in parts:
        if months:
            key = _period(part.time, months)
        else:
            wall = utc_to_server(datetime.fromtimestamp(part.time, UTC), ICMARKETS_CLOCK)
            key = wall // seconds
        if key != current:
            current = key
            start = part.time
            if not months:
                start = int(server_to_utc(key * seconds, ICMARKETS_CLOCK).timestamp())
            built.append(part._replace(time=start))
            continue
        last = built[-1]
        volumes = [v for v in (last.volume, part.volume) if v is not None]
        built[-1] = last._replace(
            high=max(last.high, part.high),
            low=min(last.low, part.low),
            close=part.close,
            volume=sum(volumes) if volumes else None,
        )
    return built


async def _with_older(
    db: asyncpg.Pool,
    instrument: asyncpg.Record,
    timeframe: Timeframe,
    before: datetime | None,
    limit: int,
    rows: list[Bar],
) -> tuple[list[Bar], list[Older], int]:
    """Continue with the sources that have the years before, if the main one is fully loaded.
    The last value is the instrument row that the oldest candle comes from."""
    oldest = instrument["id"]
    if not rows and before is None:
        return rows, [], oldest
    others = await db.fetch(
        "SELECT o.id, o.symbol, o.yfinance_symbol FROM instruments o"
        " JOIN history h ON h.instrument_id = $1 AND h.timeframe = $2 AND h.complete"
        " WHERE o.symbol = ANY($3) AND NOT o.in_watchlist ORDER BY array_position($3, o.symbol)",
        instrument["id"],
        LOADED_AS.get(timeframe, timeframe),
        [instrument["symbol"] + end for end in OLDER_SOURCES],
    )
    changes: list[Older] = []
    for other in others:
        # A full page of months is looked at too: its first candle may have to be replaced.
        if len(rows) >= limit + (timeframe in MONTHS):
            break
        # The first calculated candle can miss a part, such as the days before 20 March 2023.
        partial = timeframe not in STEPS and len(rows) > 1
        start = datetime.fromtimestamp(rows[0].time, UTC) if rows else before
        end = start + timedelta(seconds=partial)
        months = MONTHS.get(timeframe)
        if months and rows:
            # The first candle can lack months here, so the older source is asked for all of them.
            following = _next_period(_period(rows[0].time, months), months)
            end = datetime.combine(following, time(), UTC) - timedelta(hours=12)
        earlier = await _fetch(db, other["id"], timeframe, end, limit)
        if months:
            # Both have this candle. Its first month can differ, so the times do not tell.
            if (
                earlier
                and rows
                and _period(earlier[-1].time, months) == _period(rows[0].time, months)
            ):
                if len(rows) > 1 or before:
                    rows = rows[1:]
                else:  # the newest one stays with the main source
                    earlier = earlier[:-1]
        elif partial and earlier and earlier[-1].time == rows[0].time:
            rows = rows[1:]
        if not earlier:
            continue
        oldest = other["id"]
        until = rows[0].time if rows else int(before.timestamp())
        changes.append(Older(source=_source_name(other), until=until))
        rows = earlier + rows
    rows = rows[-limit:]
    # A change is only known here if the candles before it are on this page.
    return rows, [c for c in changes if c.until > rows[0].time] if rows else [], oldest


async def _starts_late(db: asyncpg.Pool, id: int, bar: Bar, timeframe: Timeframe) -> bool:
    """Whether the source begins inside this candle of months, more than a week after its start."""
    first = await db.fetchval(
        "SELECT first_candle FROM history WHERE instrument_id = $1 AND timeframe = '1d'", id
    )
    if not first:
        return False
    late = _period(bar.time, MONTHS[timeframe]) + timedelta(days=7)
    return (first + timedelta(hours=12)).date() >= late


def _source_name(row: asyncpg.Record) -> str:
    name = next(name for end, name in OLDER_SOURCES.items() if row["symbol"].endswith(end))
    futures = name == "Yahoo Finance" and (row["yfinance_symbol"] or "").endswith("=F")
    return f"{name} futures" if futures else name


async def _brought_up_to_date(db: asyncpg.Pool, id: int, timeframe: Timeframe, bar: Bar) -> Bar:
    """The newest candle is only loaded again every hour or so. The 1m ones know what came since."""
    if timeframe in ("1m", "2m", "3m") or timeframe in BUILT or timeframe in MONTHS:
        return bar
    since, step = datetime.fromtimestamp(bar.time, UTC), STEPS.get(timeframe, STEPS["1d"])
    if timeframe == "1mo":  # it is built from the daily candles, so only the newest day is behind
        since = await db.fetchval(
            "SELECT ts FROM candles WHERE instrument_id = $1 AND timeframe = '1d' AND ts >= $2"
            " ORDER BY ts DESC LIMIT 1",
            id,
            since - timedelta(days=2),  # the month has at least one
        )
    new = await db.fetchrow(
        "SELECT max(bid_high) AS high, min(bid_low) AS low, last(bid_close, ts) AS close,"
        " sum(volume) AS volume FROM candles WHERE instrument_id = $1 AND timeframe = '1m'"
        " AND ts >= $2 AND ts < $3",
        id,
        since,
        since + step,
    )
    if new["close"] is None:
        return bar
    volume = bar.volume
    if timeframe != "1mo" and new["volume"] is not None:
        volume = max(volume or 0, new["volume"])
    return bar._replace(
        high=max(bar.high, new["high"]),
        low=min(bar.low, new["low"]),
        close=new["close"],
        volume=volume,
    )


def closes(start: int, timeframe: Timeframe, asset_class: str) -> datetime:
    """When a candle that starts then is finished."""
    ts = datetime.fromtimestamp(start, UTC)
    months = 1 if timeframe == "1mo" else MONTHS.get(timeframe)
    if timeframe not in ("1d", "1w") and not months:
        return ts + step(timeframe)
    # A day opens on the evening before in UTC, so the middle of it has the right date.
    day = (ts + timedelta(hours=12)).date()
    if months:
        day = _next_period(_period(start, months), months) - timedelta(days=1)
    last = 5 if asset_class == "crypto" else 4  # the week of the broker starts on a Sunday
    if timeframe == "1w":
        day += timedelta(days=(last - day.weekday()) % 7)
    elif months and day.weekday() > last:
        day -= timedelta(days=day.weekday() - last)
    return datetime.combine(day, DAY_ENDS.get(asset_class, time(17)), NEW_YORK).astimezone(UTC)
